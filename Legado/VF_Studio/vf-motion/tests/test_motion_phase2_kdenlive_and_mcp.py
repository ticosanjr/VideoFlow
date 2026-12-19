from __future__ import annotations

import asyncio
import json
import subprocess
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pytest
from fastmcp import Client
from PIL import Image
from vf_core.browser import find_windows_browser
from vf_core.contracts import (
    AssetEntry,
    EditedSentence,
    EditedTranscript,
    EditedWord,
    JobState,
    StageManifest,
    read_json_model,
    write_json_atomic,
)
from vf_core.envelope import BaseTimeline
from vf_core.ffmpeg import find_ffmpeg, run_ffmpeg_safe
from vf_core.kdenlive import (
    KdenliveAsset,
    KdenliveClipItem,
    KdenliveProfile,
    KdenliveTrackSpec,
    validate_kdenlive_file,
)
from vf_core.melt import find_melt

from vf_motion import mcp_server, setup_local
from vf_motion.pipeline import apply_motion_project, render_motion_kdenlive
from vf_motion.subject_matte import matte_model_cached

ROOT = Path(__file__).resolve().parents[1]
WIDTH = 1280
HEIGHT = 720
FPS = 30


def _make_video(
    path: Path,
    *,
    seconds: float = 6.0,
    color: str = "blue",
) -> Path:
    ffmpeg = find_ffmpeg()
    path.parent.mkdir(parents=True, exist_ok=True)
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"color=c={color}:s={WIDTH}x{HEIGHT}:d={seconds}:r={FPS}",
            "-f",
            "lavfi",
            "-i",
            f"sine=frequency=440:sample_rate=48000:duration={seconds}",
            "-shortest",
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
            str(path),
        ],
        timeout=120.0,
        stage="motion_e2e_video",
    )
    return path


def _write_ass(path: Path) -> Path:
    path.write_text(
        "\n".join(
            [
                "[Script Info]",
                "ScriptType: v4.00+",
                f"PlayResX: {WIDTH}",
                f"PlayResY: {HEIGHT}",
                "",
                "[Kdenlive Extradata]",
                "MaxLayer: 0",
                "DefaultStyles: Test",
                "",
                "[V4+ Styles]",
                (
                    "Format: Name, Fontname, Fontsize, PrimaryColour, "
                    "SecondaryColour, OutlineColour, BackColour, Bold, "
                    "Italic, Underline, StrikeOut, ScaleX, ScaleY, "
                    "Spacing, Angle, BorderStyle, Outline, Shadow, "
                    "Alignment, MarginL, MarginR, MarginV, Encoding"
                ),
                (
                    "Style: Test,Arial,52,&H00FFFFFF,&H00FFFFFF,"
                    "&H00000000,&H00000000,-1,0,0,0,100,100,0,0,1,"
                    "3,1,2,40,40,40,1"
                ),
                "",
                "[Events]",
                (
                    "Format: Layer, Start, End, Style, Name, MarginL, "
                    "MarginR, MarginV, Effect, Text"
                ),
                (
                    "Dialogue: 0,0:00:02.00,0:00:04.00,Test,,0,0,0,,"
                    "LEGENDA"
                ),
                "",
            ]
        ),
        encoding="utf-8",
    )
    return path


def _job(tmp_path: Path, video: Path) -> Path:
    work = tmp_path / "job"
    work.mkdir(parents=True, exist_ok=True)
    clip = KdenliveClipItem(
        asset_id="source",
        timeline_in_frame=0,
        source_in_frame=0,
        duration_frames=180,
        av_group_key="cut-1",
    )
    base = BaseTimeline(
        source_video=str(video.resolve()),
        edited_duration_sec=6.0,
        profile=KdenliveProfile(
            width=WIDTH,
            height=HEIGHT,
            fps_num=FPS,
            fps_den=1,
        ),
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(video.resolve()),
                kind="video",
                duration_frames=180,
                width=WIDTH,
                height=HEIGHT,
                fps_num=FPS,
                fps_den=1,
            )
        ],
        tracks=[
            KdenliveTrackSpec(name="A1", kind="audio", clips=[clip]),
            KdenliveTrackSpec(name="V1", kind="video", clips=[clip]),
        ],
    )
    base_path = work / "base_timeline.json"
    write_json_atomic(base_path, base)
    words = [
        EditedWord(
            word=token,
            edited_start_sec=2.0 + index,
            edited_end_sec=3.0 + index,
            source_start_sec=2.0 + index,
            source_end_sec=3.0 + index,
        )
        for index, token in enumerate(["fala", "simulada"])
    ]
    transcript = EditedTranscript(
        source_video=str(video.resolve()),
        width=WIDTH,
        height=HEIGHT,
        fps_num=FPS,
        fps_den=1,
        edited_duration_sec=6.0,
        sentences=[
            EditedSentence(
                id=0,
                edited_start_sec=2.0,
                edited_end_sec=4.0,
                source_start_sec=2.0,
                source_end_sec=4.0,
                text="fala simulada",
                words=words,
            )
        ],
    )
    transcript_path = work / "edited_transcript.json"
    write_json_atomic(transcript_path, transcript)

    ass = _write_ass(work / "captions.ass")
    captions = StageManifest(
        stage="captions",
        base_video=str(video.resolve()),
        assets=[
            AssetEntry(
                asset_id="captions_ass",
                stage="captions",
                kind="subtitle",
                path=str(ass.resolve()),
                start_sec=2.0,
                end_sec=4.0,
                duration_sec=2.0,
                z_hint=40,
            )
        ],
        created_at_utc=datetime.now(UTC).isoformat(),
    )
    captions_path = work / "manifests" / "captions.json"
    write_json_atomic(captions_path, captions)

    broll_file = _make_video(
        work / "broll_real.mp4",
        seconds=2.0,
        color="green",
    )
    broll = StageManifest(
        stage="broll",
        base_video=str(video.resolve()),
        assets=[
            AssetEntry(
                asset_id="broll_one",
                stage="broll",
                kind="video",
                path=str(broll_file.resolve()),
                start_sec=3.0,
                end_sec=4.0,
                duration_sec=1.0,
                z_hint=10,
                meta={"asset_duration_frames": 90},
            )
        ],
        created_at_utc=datetime.now(UTC).isoformat(),
    )
    broll_path = work / "manifests" / "broll.json"
    write_json_atomic(broll_path, broll)

    audio_file = work / "music_dummy.wav"
    audio_file.write_bytes(b"dummy music")
    audio_manifest = StageManifest(
        stage="audio",
        base_video=str(video.resolve()),
        assets=[
            AssetEntry(
                asset_id="music_bed",
                stage="audio",
                kind="music",
                path=str(audio_file.resolve()),
                start_sec=0.0,
                end_sec=6.0,
                duration_sec=6.0,
            )
        ],
        created_at_utc=datetime.now(UTC).isoformat(),
        meta={"dialogue_gain_db": 0.0},
    )
    audio_path = work / "manifests" / "audio.json"
    write_json_atomic(audio_path, audio_manifest)

    job = JobState(
        job_id="motion-job",
        project_dir=str(work),
        source_video=str(video.resolve()),
        base_video="",
        base_timeline_path=str(base_path.resolve()),
        edited_transcript_path=str(transcript_path.resolve()),
        completed_stages=["cut", "captions", "broll", "audio"],
        manifests={
            "captions": str(captions_path.resolve()),
            "broll": str(broll_path.resolve()),
            "audio": str(audio_path.resolve()),
        },
    )
    job_path = work / "job_state.json"
    write_json_atomic(job_path, job)
    return job_path


def _fake_segment(frame: np.ndarray) -> np.ndarray:
    height, width = frame.shape[:2]
    mask = np.zeros((height, width), dtype=np.uint8)
    mask[height // 4 : 3 * height // 4, int(width * 0.4) : int(width * 0.6)] = 255
    return mask


def _raising_segment(frame: np.ndarray) -> np.ndarray:
    raise RuntimeError("matte_dependency_missing")


def _invalid_matte_segment(frame: np.ndarray) -> np.ndarray:
    raise ValueError("invalid_matte_source")


def _extract_rgb(
    path: Path,
    seconds: float,
    tmp_path: Path,
) -> np.ndarray:
    ffmpeg = find_ffmpeg()
    raw = tmp_path / f"frame-{seconds:.2f}.rgb"
    subprocess.run(
        [
            ffmpeg,
            "-y",
            "-i",
            str(path),
            "-ss",
            str(seconds),
            "-frames:v",
            "1",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            str(raw),
        ],
        check=True,
        capture_output=True,
        timeout=60,
    )
    data = np.frombuffer(raw.read_bytes(), dtype=np.uint8)
    return data.reshape(HEIGHT, WIDTH, 3)


@pytest.mark.integration
def test_motion_cumulative_e2e_and_melt_transparency(
    tmp_path: Path,
) -> None:
    if find_windows_browser() is None:
        pytest.skip("no local Edge/Chrome browser found")
    video = _make_video(tmp_path / "base.mp4")
    green_image = tmp_path / "green.png"
    Image.new("RGB", (800, 600), (20, 220, 20)).save(
        green_image, format="PNG"
    )
    job_path = _job(tmp_path, video)
    output = tmp_path / "motion out"
    result = apply_motion_project(
        output_dir=output,
        job_state_path=job_path,
        items=[
            {
                "asset_id": "kpi_main",
                "kind": "graphic",
                "start_sec": 0.5,
                "end_sec": 2.0,
                "template": "kpi_counter",
                "params": {
                    "value_from": 0,
                    "value_to": 42,
                    "label": "receita",
                    "accent_color": "#FFD60A",
                },
                "title": "KPI principal",
            },
            {
                "asset_id": "persp_main",
                "kind": "perspective_25d",
                "start_sec": 2.5,
                "end_sec": 4.0,
                "local_path": str(green_image),
                "preset": "tilt_left",
                "title": "Perspectiva 2.5D",
            },
            {
                "asset_id": "behind_main",
                "kind": "text_behind",
                "start_sec": 4.5,
                "end_sec": 6.0,
                "text": "TEXTO ATRAS",
                "title": "Texto atrás",
            },
        ],
        matte_segment_fn=_fake_segment,
    )
    assert not list(output.rglob("*.mp4"))
    assert result.placement_count == 3
    assert Path(result.review_html_path).is_file()
    review = Path(result.review_html_path).read_text(encoding="utf-8")
    assert "KPI principal" in review
    assert "TEXTO ATRAS" in review

    job = read_json_model(Path(result.job_state_path), JobState)
    assert set(job.manifests) == {
        "captions",
        "broll",
        "audio",
        "motion",
    }
    assert "motion" in job.completed_stages
    for stage in ("captions", "broll", "audio"):
        preserved = read_json_model(
            Path(job.manifests[stage]),
            StageManifest,
        )
        assert preserved.stage == stage

    manifest = read_json_model(
        Path(result.manifest_path),
        StageManifest,
    )
    assert manifest.stage == "motion"
    by_z = {}
    for asset in manifest.assets:
        by_z.setdefault(asset.z_hint, []).append(asset.asset_id)
    assert 15 in by_z and 20 in by_z and 30 in by_z
    assert len(manifest.assets) == 4
    for asset in manifest.assets:
        assert Path(asset.path).is_file()

    root = ET.parse(result.kdenlive_path).getroot()
    services = {
        prop.text
        for prop in root.findall(
            ".//filter/property[@name='mlt_service']"
        )
    }
    assert "frei0r.c0rners" in services

    report = validate_kdenlive_file(Path(result.kdenlive_path))
    assert report["ok"] is True
    assert report["video_tracks"] >= 3
    assert report["subtitle_file"]

    if find_melt() is None:
        return
    rendered = render_motion_kdenlive(
        Path(result.kdenlive_path),
        tmp_path / "motion_render.mp4",
        mode="preview",
        use_nvenc=False,
    )
    graphic_frame = _extract_rgb(
        Path(rendered.output_path), 1.0, tmp_path
    )
    # v1.15.0 face-safe dock: with no scene_map the KPI docks to
    # the right (index 0) instead of the old bottom-left corner.
    kpi_asset = next(
        asset for asset in manifest.assets
        if asset.asset_id == "kpi_main"
    )
    assert kpi_asset.meta.get("dock") == "right"
    card_region = graphic_frame[310:410, 950:1230].astype(float)
    assert float(card_region[:, :, 0].mean()) > 8.0
    outside_card = graphic_frame[10, 640].astype(int)
    assert outside_card[2] > outside_card[0] + 20

    perspective_frame = _extract_rgb(
        Path(rendered.output_path), 3.2, tmp_path
    )
    center = perspective_frame[360, 640].astype(int)
    assert center[1] > center[0] + 20

    behind_frame = _extract_rgb(
        Path(rendered.output_path), 5.2, tmp_path
    )
    presenter_center = behind_frame[360, 640].astype(int)
    assert presenter_center[2] > presenter_center[0] + 20
    yellow = (
        (behind_frame[:, :, 0] > 150)
        & (behind_frame[:, :, 1] > 150)
        & (behind_frame[:, :, 2] < 120)
    )
    assert int(yellow.sum()) > 50


def test_mcp_tools_templates_render_and_errors(tmp_path: Path) -> None:
    async def _run() -> tuple[dict, dict, dict, dict]:
        async with Client(mcp_server.mcp) as client:
            tools = await client.list_tools()
            assert {tool.name for tool in tools} == {
                "motion_health",
                "motion_templates",
                "motion_render_graphic",
                "motion_capture_web_scroll",
                "motion_apply",
                "motion_render",
                "motion_suggest_camera_fx",
                "motion_locate_phrase",
                "motion_status",
                "motion_cancel",
                "motion_apply_review",
            }
            templates = await client.call_tool("motion_templates", {})
            unknown = await client.call_tool(
                "motion_render_graphic",
                {
                    "output_dir": str(tmp_path / "unknown"),
                    "template": "nope",
                    "params": {},
                },
            )
            health = await client.call_tool("motion_health", {})
            return templates.data, unknown.data, health.data, {}

    templates, unknown, health, _extra = asyncio.run(_run())
    assert templates["ok"] is True
    assert templates["count"] == 16
    assert {item["name"] for item in templates["templates"]} == {
        "kpi_counter",
        "bar_chart",
        "lower_third",
        "news_card",
        "kinetic_title",
        "callout_box",
        "line_chart",
        "donut_chart",
        "comparison_table",
        "timeline_steps",
        "quote_card",
        "bullet_checklist",
        "code_block",
        "terminal_command",
        "architecture_flow",
        "prompt_card",
    }
    assert unknown["ok"] is False
    assert unknown["error_code"] == "unknown_motion_template"
    assert health["ok"] is True
    assert "browser_path" in health
    assert "playwright_ok" in health
    assert "matte_ok" in health
    assert health["matte_ok"] is bool(health["matte_health"]["ok"])
    assert "matte_installed" in health
    assert "matte_health" in health
    assert "model_cached" in health["matte_health"]
    assert "frei0r_corners_ok" in health

    if find_windows_browser() is not None:

        async def _render() -> dict:
            async with Client(mcp_server.mcp) as client:
                rendered = await client.call_tool(
                    "motion_render_graphic",
                    {
                        "output_dir": str(tmp_path / "graphic"),
                        "template": "kpi_counter",
                        "params": {
                            "value_to": 7,
                            "label": "testes",
                        },
                        "duration_sec": 1.0,
                        "width": 640,
                        "height": 360,
                        "fps": 10,
                        "name": "sample",
                    },
                )
                return rendered.data

        rendered = asyncio.run(_render())
        assert rendered["ok"] is True
        assert Path(rendered["path"]).is_file()


def test_mcp_apply_structured_errors(tmp_path: Path) -> None:
    video = _make_video(tmp_path / "base.mp4", seconds=6.0)
    job_path = _job(tmp_path, video)

    async def _run() -> tuple[dict, dict]:
        async with Client(mcp_server.mcp) as client:
            empty = await client.call_tool(
                "motion_apply",
                {
                    "output_dir": str(tmp_path / "empty"),
                    "items": [],
                    "job_state_path": str(job_path),
                },
            )
            out_of_bounds = await client.call_tool(
                "motion_apply",
                {
                    "output_dir": str(tmp_path / "oob"),
                    "job_state_path": str(job_path),
                    "items": [
                        {
                            "asset_id": "behind_late",
                            "kind": "text_behind",
                            "start_sec": 5.0,
                            "end_sec": 9.0,
                            "text": "Tarde demais",
                        }
                    ],
                },
            )
            return empty.data, out_of_bounds.data

    empty, out_of_bounds = asyncio.run(_run())
    assert empty["ok"] is False
    assert empty["error_code"] == "empty_motion_items"
    # duration 4s window itself is within matte limit; timeline bounds
    # (end 9 > edited 6) must be reported as out of bounds by pipeline
    assert out_of_bounds["ok"] is False
    assert out_of_bounds["error_code"] == "motion_out_of_bounds"


def test_cli_health_templates_subprocess() -> None:
    health = subprocess.run(
        ["uv", "run", "vf-motion", "health"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert health.returncode == 0, health.stderr
    health_payload = json.loads(health.stdout)
    assert health_payload["ok"] is True
    assert health_payload["version"] == "1.18.0"
    assert "browser_path" in health_payload

    templates = subprocess.run(
        ["uv", "run", "vf-motion", "templates"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert templates.returncode == 0, templates.stderr
    templates_payload = json.loads(templates.stdout)
    assert templates_payload["count"] == 16


def test_setup_local_preserves_vf_cut_and_agents(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("APPDATA", str(home / "AppData" / "Roaming"))
    target = tmp_path / "project"
    target.mkdir()
    original_agents = "# existing vf-cut guide\n"
    (target / "AGENTS.md").write_text(
        original_agents,
        encoding="utf-8",
    )
    config = {
        "mcp": {
            "vf-cut": {
                "type": "local",
                "command": ["vf-cut-mcp"],
            }
        }
    }
    (target / "opencode.json").write_text(
        "\ufeff" + json.dumps(config),
        encoding="utf-8",
    )

    summary = setup_local.run(
        target,
        create=True,
        self_check=False,
    )
    assert summary["ok"] is True
    assert summary["backup"]
    persisted = json.loads(
        (target / "opencode.json").read_text(encoding="utf-8-sig")
    )
    assert "vf-cut" in persisted["mcp"]
    entry = persisted["mcp"]["vf-motion"]
    assert entry["type"] == "local"
    assert entry["enabled"] is True
    assert entry["command"][0] == "uv"
    assert entry["environment"]["PYTHONUTF8"] == "1"
    assert (target / "AGENTS.md").read_text(encoding="utf-8") == (
        original_agents
    )
    assert (target / "VF_MOTION_GUIDE.md").is_file()
    assert summary["vf_motion_guide"]

    global_dir = home / ".config" / "opencode"
    global_dir.mkdir(parents=True)
    with pytest.raises(
        setup_local.SetupError,
        match="global_config_forbidden",
    ):
        setup_local.run(global_dir, create=True, self_check=False)


def test_wrappers_agents_and_readme_contract() -> None:
    install_wrapper = (ROOT / "instalar_vf_motion.bat").read_text(
        encoding="utf-8"
    )
    prepare_wrapper = (
        ROOT / "preparar_pasta_vf_motion.bat"
    ).read_text(encoding="utf-8")
    agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    for wrapper in (install_wrapper, prepare_wrapper):
        assert "v1.18.0" in wrapper
        assert "call" in wrapper.lower()
    assert "instalar_vf_studio.bat" in install_wrapper.lower()
    assert "preparar_pasta_vf_studio.bat" in prepare_wrapper.lower()
    assert len(agents.splitlines()) <= 60
    for tool in (
        "motion_health",
        "motion_templates",
        "motion_render_graphic",
        "motion_apply",
        "motion_render",
        "motion_suggest_camera_fx",
    ):
        assert tool in agents
        assert tool in readme
    assert "2b" in agents
    assert "MP4" in agents or "mp4" in agents
    assert "review_motion.html" in agents
    assert "text_behind" in agents.lower()
    assert "melt" in readme.lower()
    assert "motion_capture_web_scroll" in agents


def _make_red_blue_video(path: Path) -> Path:
    ffmpeg = find_ffmpeg()
    path.parent.mkdir(parents=True, exist_ok=True)
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"color=c=red:s={WIDTH}x{HEIGHT}:d=4:r={FPS}",
            "-f",
            "lavfi",
            "-i",
            f"color=c=blue:s={WIDTH}x{HEIGHT}:d=4:r={FPS}",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=48000:duration=8",
            "-filter_complex",
            "[0:v][1:v]concat=n=2:v=1:a=0[v]",
            "-map",
            "[v]",
            "-map",
            "2:a",
            "-shortest",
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
            str(path),
        ],
        timeout=120.0,
        stage="motion_2b_video",
    )
    return path


def _job_2b(tmp_path: Path, video: Path) -> Path:
    work = tmp_path / "job2b"
    work.mkdir(parents=True, exist_ok=True)
    # Edited: [0,2) shows source red [0,2); [2,6) shows source blue
    # [4,8). Edited-as-source sampling of [2,4] would be red.
    clips = [
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=0,
            source_in_frame=0,
            duration_frames=60,
            av_group_key="cut-red",
        ),
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=60,
            source_in_frame=120,
            duration_frames=120,
            av_group_key="cut-blue",
        ),
    ]
    base = BaseTimeline(
        source_video=str(video.resolve()),
        edited_duration_sec=6.0,
        profile=KdenliveProfile(
            width=WIDTH,
            height=HEIGHT,
            fps_num=FPS,
            fps_den=1,
        ),
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(video.resolve()),
                kind="video",
                duration_frames=240,
                width=WIDTH,
                height=HEIGHT,
                fps_num=FPS,
                fps_den=1,
            )
        ],
        tracks=[
            KdenliveTrackSpec(name="A1", kind="audio", clips=clips),
            KdenliveTrackSpec(name="V1", kind="video", clips=clips),
        ],
    )
    base_path = work / "base_timeline.json"
    write_json_atomic(base_path, base)
    transcript = EditedTranscript(
        source_video=str(video.resolve()),
        width=WIDTH,
        height=HEIGHT,
        fps_num=FPS,
        fps_den=1,
        edited_duration_sec=6.0,
        sentences=[
            EditedSentence(
                id=0,
                edited_start_sec=2.0,
                edited_end_sec=4.0,
                source_start_sec=4.0,
                source_end_sec=6.0,
                text="fala simulada",
                words=[
                    EditedWord(
                        word="fala",
                        edited_start_sec=2.0,
                        edited_end_sec=3.0,
                        source_start_sec=4.0,
                        source_end_sec=5.0,
                    )
                ],
            )
        ],
    )
    transcript_path = work / "edited_transcript.json"
    write_json_atomic(transcript_path, transcript)
    job = JobState(
        job_id="motion-2b",
        project_dir=str(work),
        source_video=str(video.resolve()),
        base_video="",
        base_timeline_path=str(base_path.resolve()),
        edited_transcript_path=str(transcript_path.resolve()),
        completed_stages=["cut"],
        manifests={},
    )
    job_path = work / "job_state.json"
    write_json_atomic(job_path, job)
    return job_path


@pytest.mark.integration
def test_text_behind_uses_source_segments_2b_melt(
    tmp_path: Path,
) -> None:
    if find_windows_browser() is None:
        pytest.skip("no local Edge/Chrome browser found")
    video = _make_red_blue_video(tmp_path / "base2b.mp4")
    job_path = _job_2b(tmp_path, video)

    result = apply_motion_project(
        output_dir=tmp_path / "motion 2b out",
        job_state_path=job_path,
        items=[
            {
                "asset_id": "sign1",
                "kind": "text_behind",
                "start_sec": 2.0,
                "end_sec": 4.0,
                "text": "OI",
                "creator": "Ada Lovelace",
                "license": "CC-BY",
                "license_version": "4.0",
            }
        ],
        matte_segment_fn=_fake_segment,
    )

    assert Path(result.kdenlive_path).name == "base2b_final.kdenlive"
    assert (
        tmp_path
        / "motion 2b out"
        / "stages"
        / "base2b_motion.kdenlive"
    ).is_file()
    manifest = read_json_model(
        Path(result.manifest_path),
        StageManifest,
    )
    sign_asset = manifest.assets[0]
    assert sign_asset.creator == "Ada Lovelace"
    assert sign_asset.license_version == "4.0"

    if find_melt() is None:
        return
    rendered = render_motion_kdenlive(
        Path(result.kdenlive_path),
        tmp_path / "motion2b.mp4",
        mode="preview",
        use_nvenc=False,
    )
    frame = _extract_rgb(Path(rendered.output_path), 3.0, tmp_path)
    center = frame[HEIGHT // 2, WIDTH // 2].astype(int)
    # Presenter matte at edited t=1.0 local must come from the blue
    # source segment [4,6], not the red edited-as-source [2,4].
    assert center[2] > center[0] + 30


def test_web_scroll_invalid_url_fails_closed(tmp_path: Path) -> None:
    for bad_url in ("ftp://example.com/page", ""):
        payload = mcp_server.motion_capture_web_scroll_impl(
            str(tmp_path / "scroll"),
            bad_url,
        )
        assert payload["ok"] is False
        assert payload["error_code"] == "validation_error"


def _write_tall_page(path: Path) -> Path:
    path.write_text(
        "<!doctype html><html><body style='margin:0'>"
        "<div style='height:3000px;background:linear-gradient(#ffffff,#3366ff)'>"
        "pagina longa para rolagem</div></body></html>",
        encoding="utf-8",
    )
    return path


def _serve_page(tmp_path: Path) -> tuple[object, str]:
    import http.server
    import threading
    from functools import partial

    _write_tall_page(tmp_path / "page.html")
    server = http.server.ThreadingHTTPServer(
        ("127.0.0.1", 0),
        partial(
            http.server.SimpleHTTPRequestHandler,
            directory=str(tmp_path),
        ),
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{server.server_address[1]}/page.html"
    return server, url


def test_web_scroll_capture_real_browser(tmp_path: Path) -> None:
    if find_windows_browser() is None:
        pytest.skip("no local Edge/Chrome browser found")
    server, url = _serve_page(tmp_path)
    try:
        payload = mcp_server.motion_capture_web_scroll_impl(
            str(tmp_path / "scroll"),
            url,
            duration_sec=1.0,
            width=640,
            height=360,
            fps=10,
            scroll_speed_px_s=600.0,
            name="page_scroll",
        )
    finally:
        server.shutdown()  # type: ignore[attr-defined]

    assert payload["ok"] is True
    assert Path(payload["path"]).is_file()
    assert payload["width"] == 640


@pytest.mark.integration
def test_pipeline_web_scroll_kind(tmp_path: Path) -> None:
    if find_windows_browser() is None:
        pytest.skip("no local Edge/Chrome browser found")
    video = _make_video(tmp_path / "base.mp4", seconds=6.0)
    job_path = _job(tmp_path, video)
    server, url = _serve_page(tmp_path)
    try:
        result = apply_motion_project(
            output_dir=tmp_path / "motion scroll out",
            job_state_path=job_path,
            items=[
                {
                    "asset_id": "scroll1",
                    "kind": "web_scroll",
                    "start_sec": 0.0,
                    "end_sec": 2.0,
                    "url": url,
                    "scroll_speed_px_s": 600.0,
                }
            ],
        )
    finally:
        server.shutdown()  # type: ignore[attr-defined]

    manifest = read_json_model(
        Path(result.manifest_path),
        StageManifest,
    )
    assert len(manifest.assets) == 1
    asset = manifest.assets[0]
    assert asset.meta.get("web_scroll") is True
    assert asset.source_url == url
    report = validate_kdenlive_file(Path(result.kdenlive_path))
    assert report["ok"] is True


@pytest.mark.integration
def test_camera_fx_zoom_and_punch_melt_on_v1(tmp_path: Path) -> None:
    # Static white bar on black: zooming V1 moves the bar outward.
    patterned = tmp_path / "pattern.mp4"
    run_ffmpeg_safe(
        [
            find_ffmpeg(),
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"color=c=black:s={WIDTH}x{HEIGHT}:d=6:r={FPS}",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=48000:duration=6",
            "-vf",
            "drawbox=x=1150:y=0:w=40:h=720:color=white:t=fill",
            "-shortest",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            str(patterned),
        ],
        timeout=120.0,
        stage="motion_camera_fx_video",
    )
    job_path = _job(tmp_path, patterned)
    output = tmp_path / "camera fx out"
    result = apply_motion_project(
        output_dir=output,
        job_state_path=job_path,
        items=[
            {
                "asset_id": "fx_zoom",
                "kind": "camera_fx",
                "effect": "zoom_in",
                "start_sec": 0.5,
                "end_sec": 2.5,
            },
            {
                "asset_id": "fx_punch",
                "kind": "camera_fx",
                "effect": "punch_in",
                "start_sec": 3.0,
                "end_sec": 5.0,
            },
            {
                "asset_id": "fx_tiny",
                "kind": "camera_fx",
                "effect": "zoom_out",
                "start_sec": 5.5,
                "end_sec": 5.8,
            },
        ],
    )
    assert result.warnings == ["camera_fx_clip_too_short:fx_tiny"]
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    fx_items = manifest.meta["v1_camera_fx"]
    assert [item["effect"] for item in fx_items] == [
        "zoom_in",
        "punch_in",
    ]
    punch_widths = [int(kf["width"]) for kf in fx_items[1]["keyframes"]]
    assert max(punch_widths) == int(round(WIDTH * 1.14))
    assert Path(result.kdenlive_path).is_file()

    root = ET.parse(result.kdenlive_path).getroot()
    rects = []
    for item in root.findall(".//playlist/entry/filter"):
        service_el = item.find("property[@name='mlt_service']")
        rect_el = item.find("property[@name='rect']")
        if (
            service_el is not None
            and service_el.text == "qtblend"
            and rect_el is not None
            and rect_el.text
        ):
            rects.append(rect_el.text)
    assert any(str(int(round(WIDTH * 1.14))) in rect for rect in rects)

    if find_melt() is None:
        return
    rendered = render_motion_kdenlive(
        Path(result.kdenlive_path),
        tmp_path / "camera_fx.mp4",
        mode="preview",
        use_nvenc=False,
    )

    def bar_centroid(seconds: float) -> float:
        frame = _extract_rgb(Path(rendered.output_path), seconds, tmp_path)
        band = frame[300:420].astype(int)
        white = (
            (band[:, :, 0] > 200)
            & (band[:, :, 1] > 200)
            & (band[:, :, 2] > 200)
        )
        _ys, xs = np.nonzero(white)
        assert len(xs) > 100
        return float(xs.mean())

    early = bar_centroid(0.6)
    late = bar_centroid(2.4)
    assert late > early + 20.0


def test_perspective_blur_bg_prepares_divergent_aspect(
    tmp_path: Path,
) -> None:
    video = _make_video(tmp_path / "base.mp4")
    portrait = tmp_path / "portrait.png"
    Image.new("RGB", (600, 900), (220, 30, 30)).save(portrait)
    job_path = _job(tmp_path, video)

    result = apply_motion_project(
        output_dir=tmp_path / "persp blur out",
        job_state_path=job_path,
        items=[
            {
                "asset_id": "persp_blur",
                "kind": "perspective_25d",
                "start_sec": 0.5,
                "end_sec": 2.0,
                "local_path": str(portrait),
                "preset": "tilt_left",
            }
        ],
    )

    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    assert len(manifest.assets) == 1
    asset = manifest.assets[0]
    assert asset.path.endswith("_polished.png")
    assert Path(asset.path).is_file()
    assert asset.meta["blur_bg"] is True
    assert asset.meta["width"] > WIDTH
    assert asset.meta["height"] > HEIGHT


@pytest.mark.integration
def test_text_behind_matte_fallback_keeps_sign(tmp_path: Path) -> None:
    if find_windows_browser() is None:
        pytest.skip("no local Edge/Chrome browser found")
    video = _make_video(tmp_path / "base.mp4")
    job_path = _job(tmp_path, video)
    item = {
        "asset_id": "behind_fb",
        "kind": "text_behind",
        "start_sec": 4.5,
        "end_sec": 6.0,
        "text": "SINAL QUE FICA",
    }

    with pytest.raises(RuntimeError, match="matte_dependency_missing"):
        apply_motion_project(
            output_dir=tmp_path / "behind strict out",
            job_state_path=job_path,
            items=[item],
            matte_segment_fn=_raising_segment,
        )

    result = apply_motion_project(
        output_dir=tmp_path / "behind fallback out",
        job_state_path=job_path,
        items=[item],
        matte_segment_fn=_raising_segment,
        fallback_on_matte_error=True,
    )
    assert result.warnings == [
        "text_behind_matte_failed_sign_only_fallback:"
        "matte_dependency_missing"
    ]
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    assert len(manifest.assets) == 1
    sign = manifest.assets[0]
    assert sign.meta.get("text_behind") is True
    assert sign.z_hint == 20
    assert Path(sign.path).is_file()
    assert Path(result.kdenlive_path).is_file()


@pytest.mark.integration
def test_text_behind_invalid_matte_valueerror_fallback_continues_batch(
    tmp_path: Path,
) -> None:
    if find_windows_browser() is None:
        pytest.skip("no local Edge/Chrome browser found")
    video = _make_video(tmp_path / "base.mp4")
    job_path = _job(tmp_path, video)
    portrait = tmp_path / "portrait.png"
    Image.new("RGB", (800, 600), (220, 30, 30)).save(portrait)
    result = apply_motion_project(
        output_dir=tmp_path / "invalid matte out",
        job_state_path=job_path,
        items=[
            {
                "asset_id": "behind_err",
                "kind": "text_behind",
                "start_sec": 0.5,
                "end_sec": 2.0,
                "text": "SINAL FALHA",
                "fallback_on_matte_error": True,
            },
            {
                "asset_id": "persp_next",
                "kind": "perspective_25d",
                "start_sec": 2.5,
                "end_sec": 4.0,
                "local_path": str(portrait),
                "preset": "tilt_left",
            },
            {
                "asset_id": "fx_next",
                "kind": "camera_fx",
                "effect": "zoom_in",
                "start_sec": 4.5,
                "end_sec": 5.5,
            },
        ],
        matte_segment_fn=_invalid_matte_segment,
    )
    assert result.status == "completed"
    assert result.items_total == 3
    assert result.items_completed == 3
    assert [entry["status"] for entry in result.items_status] == [
        "ok",
        "ok",
        "ok",
    ]
    assert any(
        warning.startswith(
            "text_behind_matte_failed_sign_only_fallback"
        )
        for warning in result.warnings
    )
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    by_id = {asset.asset_id: asset for asset in manifest.assets}
    assert "behind_err" in by_id
    assert "behind_err_fg" not in by_id
    assert by_id["behind_err"].meta.get("text_behind") is True
    assert by_id["behind_err"].meta.get("has_alpha") is True
    assert Path(by_id["behind_err"].path).is_file()
    assert "persp_next" in by_id
    fx_items = manifest.meta.get("v1_camera_fx") or []
    assert [item["asset_id"] for item in fx_items] == ["fx_next"]
    persisted = json.loads(
        Path(result.result_json_path).read_text(encoding="utf-8")
    )
    assert persisted["status"] == "completed"
    assert all(
        entry["status"] == "ok"
        for entry in persisted["items_status"]
    )


def test_apply_writes_intermediate_snapshots_for_non_html_items(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import vf_motion.pipeline as pipeline_module

    video = _make_video(tmp_path / "base.mp4")
    job_path = _job(tmp_path, video)
    portrait = tmp_path / "portrait.png"
    Image.new("RGB", (800, 600), (220, 30, 30)).save(portrait)
    snapshots: list[tuple[int, list[str]]] = []
    original_write = pipeline_module.write_json_atomic

    def recording_write(path, payload, *args, **kwargs):
        if (
            Path(path).name == "motion_apply_result.json"
            and isinstance(payload, dict)
            and payload.get("status") == "running"
        ):
            snapshots.append(
                (
                    int(payload.get("items_completed") or 0),
                    [
                        str(entry.get("asset_id") or "")
                        for entry in payload.get("items_status") or []
                    ],
                )
            )
        return original_write(path, payload, *args, **kwargs)

    monkeypatch.setattr(
        pipeline_module, "write_json_atomic", recording_write
    )
    result = apply_motion_project(
        output_dir=tmp_path / "snapshot out",
        job_state_path=job_path,
        items=[
            {
                "asset_id": "persp_snap",
                "kind": "perspective_25d",
                "start_sec": 0.5,
                "end_sec": 2.0,
                "local_path": str(portrait),
                "preset": "tilt_left",
            },
            {
                "asset_id": "fx_snap",
                "kind": "camera_fx",
                "effect": "zoom_in",
                "start_sec": 2.5,
                "end_sec": 4.0,
            },
            {
                "asset_id": "persp_snap2",
                "kind": "perspective_25d",
                "start_sec": 4.5,
                "end_sec": 5.5,
                "local_path": str(portrait),
                "preset": "tilt_right",
            },
        ],
    )
    assert result.status == "completed"
    assert result.items_total == 3
    assert result.items_completed == 3
    progress = [
        (completed, ids)
        for completed, ids in snapshots
        if completed > 0
    ]
    assert list(dict.fromkeys(completed for completed, _ids in progress)) == [
        1,
        2,
        3,
    ]
    latest_by_completed: dict[int, list[str]] = {}
    for completed, ids in progress:
        latest_by_completed[completed] = ids
    assert latest_by_completed[1] == ["persp_snap"]
    assert latest_by_completed[2] == ["persp_snap", "fx_snap"]
    assert latest_by_completed[3] == [
        "persp_snap",
        "fx_snap",
        "persp_snap2",
    ]


def test_apply_matte_timeout_sec_and_live_snapshot(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_core.ffmpeg import probe_media

    import vf_motion.pipeline as pipeline_module

    video = _make_video(tmp_path / "base.mp4")
    job_path = _job(tmp_path, video)
    fixture = _make_webm_fixture(tmp_path / "sign_fixture.webm", alpha=True)
    output = tmp_path / "matte live out"

    def fake_render_graphic(*, dest, **kwargs):
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(fixture.read_bytes())
        return probe_media(dest)

    seen: dict = {}

    def fake_matte(source_video, source_segments, output_webm, **kwargs):
        seen["timeout_sec"] = kwargs.get("timeout_sec")
        seen["progress_callback"] = callable(kwargs.get("progress_callback"))
        snap_path = pipeline_module._motion_result_path(output)
        snapshot = json.loads(snap_path.read_text(encoding="utf-8"))
        seen["current_item"] = snapshot.get("current_item")
        seen["eta_present"] = "eta_sec" in snapshot
        callback = kwargs.get("progress_callback")
        if callback is not None:
            callback(1, 15, "matte frame 2")
            updated = json.loads(snap_path.read_text(encoding="utf-8"))
            seen["post_callback_current_item"] = updated.get("current_item")
        output_webm.write_bytes(fixture.read_bytes())
        return probe_media(output_webm)

    monkeypatch.setattr(
        pipeline_module, "_render_graphic", fake_render_graphic
    )
    monkeypatch.setattr(
        pipeline_module, "render_foreground_alpha_webm_from_segments", fake_matte
    )
    result = apply_motion_project(
        output_dir=output,
        job_state_path=job_path,
        items=[
            {
                "asset_id": "tb01",
                "kind": "text_behind",
                "start_sec": 4.0,
                "end_sec": 6.0,
                "text": "SINAL",
            }
        ],
        matte_timeout_sec=240.0,
        per_item_timeout_sec=45.0,
        matte_segment_fn=_fake_segment,
    )
    assert result.status == "completed"
    assert seen["timeout_sec"] == 240.0
    assert seen["current_item"] == "tb01"
    assert seen["post_callback_current_item"] == "tb01"
    assert seen["progress_callback"] is True
    assert seen["eta_present"] is True


def test_apply_invalid_matte_timeout_sec_fails_closed(
    tmp_path: Path,
) -> None:
    video = _make_video(tmp_path / "base.mp4")
    job_path = _job(tmp_path, video)
    item = {
        "asset_id": "fx_valid",
        "kind": "camera_fx",
        "effect": "zoom_in",
        "start_sec": 0.5,
        "end_sec": 1.5,
    }
    for index, bad_value in enumerate((0.0, -5.0)):
        with pytest.raises(
            ValueError, match="invalid_matte_timeout_sec"
        ):
            apply_motion_project(
                output_dir=tmp_path / f"invalid matte {index}",
                job_state_path=job_path,
                items=[item],
                matte_timeout_sec=bad_value,
            )
    payload = mcp_server.motion_apply_impl(
        output_dir=str(tmp_path / "invalid matte mcp"),
        items=[item],
        job_state_path=str(job_path),
        matte_timeout_sec=0.0,
    )
    assert payload["ok"] is False
    assert payload["error_code"] == "invalid_matte_timeout_sec"


def test_perspective_inherits_creator_from_broll_catalog(
    tmp_path: Path,
) -> None:
    video = _make_video(tmp_path / "base.mp4")
    portrait = tmp_path / "portrait.png"
    Image.new("RGB", (800, 600), (220, 30, 30)).save(portrait)
    job_path = _job(tmp_path, video)
    output = tmp_path / "persp catalog out"
    output.mkdir(parents=True)
    (output / "broll_catalog.json").write_text(
        json.dumps(
            {
                "cand-1": {
                    "local_path": str(portrait.resolve()),
                    "kind": "image",
                    "title": "Portrait",
                    "creator": "Ada Lovelace",
                    "license": "CC-BY",
                    "license_version": "4.0",
                    "provider": "openverse",
                    "source_url": "https://example.test/portrait",
                    "width": 800,
                    "height": 600,
                    "duration_sec": 0.0,
                }
            }
        ),
        encoding="utf-8",
    )

    result = apply_motion_project(
        output_dir=output,
        job_state_path=job_path,
        items=[
            {
                "asset_id": "persp_cat",
                "kind": "perspective_25d",
                "start_sec": 0.5,
                "end_sec": 2.0,
                "local_path": str(portrait),
                "preset": "tilt_left",
            }
        ],
    )

    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    assert len(manifest.assets) == 1
    asset = manifest.assets[0]
    assert asset.creator == "Ada Lovelace"
    assert asset.license == "CC-BY"
    assert asset.license_version == "4.0"
    assert asset.provider == "openverse"
    assert asset.source_url == "https://example.test/portrait"
    assert Path(result.result_json_path).is_file()


@pytest.mark.integration
def test_text_behind_preflight_not_cached_fallback_and_persistence(
    tmp_path: Path,
) -> None:
    if find_windows_browser() is None:
        pytest.skip("no local Edge/Chrome browser found")
    if matte_model_cached():
        pytest.skip("matte model cached; preflight path not active")
    video = _make_video(tmp_path / "base.mp4")
    job_path = _job(tmp_path, video)

    result = apply_motion_project(
        output_dir=tmp_path / "preflight out",
        job_state_path=job_path,
        items=[
            {
                "asset_id": "behind_pre",
                "kind": "text_behind",
                "start_sec": 4.5,
                "end_sec": 6.0,
                "text": "SINAL PREFLIGHT",
            }
        ],
        fallback_on_matte_error=True,
    )

    assert any(
        "matte_model_not_cached" in warning
        for warning in result.warnings
    )
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    assert len(manifest.assets) == 1
    assert manifest.assets[0].meta.get("text_behind") is True
    assert manifest.assets[0].meta.get("has_alpha") is True
    assert manifest.meta["warnings"] == result.warnings
    result_path = Path(result.result_json_path)
    assert result_path.is_file()
    persisted = json.loads(result_path.read_text(encoding="utf-8"))
    assert persisted["warnings"] == result.warnings
    assert persisted["placement_count"] == 1


@pytest.mark.integration
def test_camera_fx_new_effects_melt(tmp_path: Path) -> None:
    video = _make_video(tmp_path / "base.mp4")
    job_path = _job(tmp_path, video)

    result = apply_motion_project(
        output_dir=tmp_path / "newfx out",
        job_state_path=job_path,
        items=[
            {
                "asset_id": "fx_snap",
                "kind": "camera_fx",
                "effect": "snap_zoom_in",
                "start_sec": 0.5,
                "end_sec": 2.5,
            },
            {
                "asset_id": "fx_micro",
                "kind": "camera_fx",
                "effect": "micro_drift",
                "start_sec": 3.0,
                "end_sec": 5.5,
            },
        ],
    )
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    fx_items = manifest.meta["v1_camera_fx"]
    assert [item["effect"] for item in fx_items] == [
        "snap_zoom_in",
        "micro_drift",
    ]
    micro_frames = fx_items[1]["keyframes"]
    assert any(
        abs(float(frame["rotation"])) > 0.05 for frame in micro_frames
    )
    assert all(
        abs(float(frame["rotation"])) <= 0.3 for frame in micro_frames
    )

    if find_melt() is None:
        return
    rendered = render_motion_kdenlive(
        Path(result.kdenlive_path),
        tmp_path / "newfx.mp4",
        mode="preview",
        use_nvenc=False,
    )
    frame = _extract_rgb(
        Path(rendered.output_path), 4.0, tmp_path=tmp_path
    )
    center = frame[HEIGHT // 2, WIDTH // 2].astype(int)
    assert center[2] > center[0] + 20


def test_apply_three_graphics_isolated_completed(tmp_path: Path) -> None:
    if find_windows_browser() is None:
        pytest.skip("no local Edge/Chrome browser found")
    video = _make_video(tmp_path / "base.mp4")
    job_path = _job(tmp_path, video)
    items = [
        {
            "asset_id": "g_kpi",
            "kind": "graphic",
            "start_sec": 0.3,
            "end_sec": 1.3,
            "template": "kpi_counter",
            "params": {"value_to": 42, "label": "receita"},
        },
        {
            "asset_id": "g_title",
            "kind": "graphic",
            "start_sec": 1.6,
            "end_sec": 2.6,
            "template": "kinetic_title",
            "params": {"title": "Titulo"},
        },
        {
            "asset_id": "g_lower",
            "kind": "graphic",
            "start_sec": 2.9,
            "end_sec": 3.9,
            "template": "lower_third",
            "params": {"name": "Ana", "role": "fundadora"},
        },
    ]
    result = apply_motion_project(
        output_dir=tmp_path / "isolated apply out",
        job_state_path=job_path,
        items=items,
    )
    assert result.status == "completed"
    assert [entry["status"] for entry in result.items_status] == [
        "ok",
        "ok",
        "ok",
    ]
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    assert len(manifest.assets) == 3
    for asset in manifest.assets:
        assert asset.meta.get("has_alpha") is True
        assert Path(asset.path).is_file()
    persisted = json.loads(
        Path(result.result_json_path).read_text(encoding="utf-8")
    )
    assert persisted["status"] == "completed"
    assert persisted["items_status"] == result.items_status


def test_apply_failure_persists_failed_snapshot(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    if find_windows_browser() is None:
        pytest.skip("no local Edge/Chrome browser found")
    import vf_motion.pipeline as pipeline_module

    video = _make_video(tmp_path / "base.mp4")
    job_path = _job(tmp_path, video)
    calls = {"count": 0}
    original_batch = pipeline_module.render_html_alpha_webm_batch

    def failing_batch(jobs, **kwargs):
        calls["count"] += 1
        probes, errors = original_batch(jobs, **kwargs)
        probes = dict(probes)
        errors = dict(errors)
        probes.pop("1", None)
        errors["1"] = RuntimeError("boom_second_graphic")
        return probes, errors

    monkeypatch.setattr(
        pipeline_module, "render_html_alpha_webm_batch", failing_batch
    )
    output_dir = tmp_path / "failing apply out"
    with pytest.raises(RuntimeError, match="boom_second_graphic"):
        apply_motion_project(
            output_dir=output_dir,
            job_state_path=job_path,
            items=[
                {
                    "asset_id": "g_one",
                    "kind": "graphic",
                    "start_sec": 0.3,
                    "end_sec": 1.3,
                    "template": "kinetic_title",
                    "params": {"title": "Um"},
                },
                {
                    "asset_id": "g_two",
                    "kind": "graphic",
                    "start_sec": 1.6,
                    "end_sec": 2.6,
                    "template": "kinetic_title",
                    "params": {"title": "Dois"},
                },
                {
                    "asset_id": "g_three",
                    "kind": "graphic",
                    "start_sec": 2.9,
                    "end_sec": 3.9,
                    "template": "kinetic_title",
                    "params": {"title": "Tres"},
                },
            ],
        )
    persisted = json.loads(
        (output_dir / "motion_apply_result.json").read_text(
            encoding="utf-8"
        )
    )
    assert persisted["status"] in {"failed", "partial"}
    statuses = {
        entry["asset_id"]: entry["status"]
        for entry in persisted["items_status"]
    }
    assert statuses["g_one"] == "ok"
    assert statuses["g_two"] == "failed"


def test_text_behind_not_cached_exact_sign_fallback_warning(
    tmp_path: Path,
) -> None:
    if find_windows_browser() is None:
        pytest.skip("no local Edge/Chrome browser found")
    if matte_model_cached():
        pytest.skip("matte model cached; preflight path not active")
    video = _make_video(tmp_path / "base.mp4")
    job_path = _job(tmp_path, video)
    result = apply_motion_project(
        output_dir=tmp_path / "sign fallback out",
        job_state_path=job_path,
        items=[
            {
                "asset_id": "behind_sign",
                "kind": "text_behind",
                "start_sec": 4.5,
                "end_sec": 6.0,
                "text": "SINAL QUE FICA",
            }
        ],
        fallback_on_matte_error=True,
    )
    assert (
        "text_behind_matte_failed_sign_only_fallback:"
        "matte_model_not_cached"
    ) in result.warnings
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    assert len(manifest.assets) == 1
    sign = manifest.assets[0]
    assert sign.path.endswith("_sign.webm")
    assert sign.z_hint == 20
    assert sign.meta.get("text_behind") is True
    assert Path(result.kdenlive_path).is_file()


def test_lower_third_caption_collision_raises_bottom_safe(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    if find_windows_browser() is None:
        pytest.skip("no local Edge/Chrome browser found")
    import vf_motion.pipeline as pipeline_module

    video = _make_video(tmp_path / "base.mp4")
    job_path = _job(tmp_path, video)
    output_dir = tmp_path / "collision out"
    output_dir.mkdir(parents=True)
    (output_dir / "captions_plan.json").write_text(
        json.dumps(
            {"chunks": [{"start_sec": 0.0, "end_sec": 5.0}]}
        ),
        encoding="utf-8",
    )
    captured: list[int] = []
    original_template = pipeline_module.render_template

    def capturing_template(*args, **kwargs):
        captured.append(int(kwargs.get("bottom_safe_px", 72)))
        return original_template(*args, **kwargs)

    monkeypatch.setattr(
        pipeline_module, "render_template", capturing_template
    )
    result = apply_motion_project(
        output_dir=output_dir,
        job_state_path=job_path,
        items=[
            {
                "asset_id": "lower_collide",
                "kind": "graphic",
                "start_sec": 0.5,
                "end_sec": 2.5,
                "template": "lower_third",
                "params": {"name": "Ana", "role": "fundadora"},
            }
        ],
    )
    assert captured and all(value == 210 for value in captured)
    assert result.caption_collisions_avoided == 1
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    asset = manifest.assets[0]
    assert asset.screen_zone == "bottom"
    assert asset.meta.get("caption_collision_avoided") is True


def test_perspective_polished_png_and_ramp(tmp_path: Path) -> None:
    video = _make_video(tmp_path / "base.mp4")
    job_path = _job(tmp_path, video)
    image_path = tmp_path / "portrait.png"
    Image.new("RGB", (800, 600), (30, 200, 30)).save(image_path)
    result = apply_motion_project(
        output_dir=tmp_path / "polish out",
        job_state_path=job_path,
        items=[
            {
                "asset_id": "persp_polish",
                "kind": "perspective_25d",
                "start_sec": 0.5,
                "end_sec": 2.5,
                "local_path": str(image_path),
                "preset": "tilt_left",
            }
        ],
    )
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    assert len(manifest.assets) == 1
    asset = manifest.assets[0]
    assert asset.path.endswith("_polished.png")
    assert Path(asset.path).is_file()
    assert asset.meta["corners"]
    assert asset.meta["polished"] is True
    ramp = asset.meta["transform_keyframes"]
    assert ramp[0]["opacity"] == 0.0
    assert ramp[-1]["opacity"] == 0.0
    assert any(frame["opacity"] == 1.0 for frame in ramp)
    assert asset.screen_zone == "center"
    report = validate_kdenlive_file(Path(result.kdenlive_path))
    assert report["ok"] is True
    if find_melt() is not None:
        rendered = render_motion_kdenlive(
            Path(result.kdenlive_path),
            tmp_path / "polish_preview.mp4",
            mode="preview",
            use_nvenc=False,
        )
        assert Path(rendered.output_path).is_file()


def _make_webm_fixture(path: Path, *, alpha: bool) -> Path:
    ffmpeg = find_ffmpeg()
    if alpha:
        source = "color=c=red@0.5:s=1280x720:d=2:r=30,format=yuva420p"
        pix_fmt = "yuva420p"
    else:
        source = "color=c=blue:s=1280x720:d=1:r=30"
        pix_fmt = "yuv420p"
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            source,
            "-pix_fmt",
            pix_fmt,
            "-c:v",
            "libvpx-vp9",
            "-b:v",
            "200k",
            str(path),
        ],
        timeout=120.0,
        stage="motion_prerendered_fixture",
    )
    return path


def test_apply_anchor_text_aligns_and_missing_warns(tmp_path: Path) -> None:
    if find_windows_browser() is None:
        pytest.skip("no local Edge/Chrome browser found")
    video = _make_video(tmp_path / "base.mp4")
    job_path = _job(tmp_path, video)
    result = apply_motion_project(
        output_dir=tmp_path / "anchor out",
        job_state_path=job_path,
        items=[
            {
                "kind": "graphic",
                "start_sec": 0.5,
                "end_sec": 1.5,
                "template": "kinetic_title",
                "params": {"title": "Titulo"},
                "anchor_text": "simulada",
                "enforce_reading_time": False,
                "allow_broll_overlap": True,
            },
            {
                "kind": "graphic",
                "start_sec": 4.5,
                "end_sec": 5.5,
                "template": "kinetic_title",
                "params": {"title": "Outro"},
                "anchor_text": "palavra ausente",
                "enforce_reading_time": False,
            },
        ],
    )
    assert "motion_anchor_text_not_found" in result.warnings
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    by_id = {asset.asset_id: asset for asset in manifest.assets}
    assert set(by_id) == {"g01", "g02"}
    anchored = by_id["g01"]
    # "simulada" is spoken at edited t=3.0; never start before it.
    assert anchored.start_sec == pytest.approx(3.0)
    assert anchored.start_sec >= 2.0
    assert anchored.end_sec == pytest.approx(4.0)
    assert anchored.meta.get("allow_broll_overlap") is True
    assert by_id["g02"].start_sec == pytest.approx(4.5)


def test_apply_enforces_reading_time(tmp_path: Path) -> None:
    if find_windows_browser() is None:
        pytest.skip("no local Edge/Chrome browser found")
    video = _make_video(tmp_path / "base.mp4")
    job_path = _job(tmp_path, video)
    result = apply_motion_project(
        output_dir=tmp_path / "reading out",
        job_state_path=job_path,
        items=[
            {
                "asset_id": "kpi_read",
                "kind": "graphic",
                "start_sec": 0.5,
                "end_sec": 1.5,
                "template": "kpi_counter",
                "params": {"value_to": 42, "label": "receita"},
            }
        ],
    )
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    asset = manifest.assets[0]
    # The fixture has a V2 B-roll starting at 3.0 s; the reading-time
    # extension stops at 2.9 s instead of invading it.
    assert asset.duration_sec == pytest.approx(2.4)
    assert asset.end_sec == pytest.approx(2.9)
    assert asset.meta.get("allow_broll_overlap") is False
    assert (
        "motion_reading_time_extended:kpi_read:1.50->2.90"
        in result.warnings
    )


def test_normalize_clamps_reading_extension_before_next_v3_item() -> None:
    from vf_motion.models import MotionPlacement
    from vf_motion.pipeline import _normalize_placements

    transcript = EditedTranscript(
        source_video="/tmp/source.mp4",
        width=WIDTH,
        height=HEIGHT,
        fps_num=FPS,
        fps_den=1,
        edited_duration_sec=6.0,
        sentences=[
            EditedSentence(
                id=0,
                edited_start_sec=0.0,
                edited_end_sec=1.0,
                source_start_sec=0.0,
                source_end_sec=1.0,
                text="fala",
                words=[
                    EditedWord(
                        word="fala",
                        edited_start_sec=0.0,
                        edited_end_sec=1.0,
                        source_start_sec=0.0,
                        source_end_sec=1.0,
                    )
                ],
            )
        ],
    )
    items = [
        MotionPlacement(
            asset_id="kpi_first",
            kind="graphic",
            start_sec=0.5,
            end_sec=1.5,
            template="kpi_counter",
            params={"value_to": 42, "label": "receita"},
        ),
        MotionPlacement(
            asset_id="next_one",
            kind="graphic",
            start_sec=2.0,
            end_sec=3.0,
            template="kinetic_title",
            params={"title": "Depois"},
            enforce_reading_time=False,
        ),
    ]
    normalized, warnings = _normalize_placements(items, transcript, 6.0)
    assert warnings == []
    assert normalized[0].end_sec == pytest.approx(1.85)
    assert normalized[0].duration_sec == pytest.approx(1.35)


def test_apply_reuses_prerendered_alpha_webm_without_rerender(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import vf_motion.pipeline as pipeline_module

    video = _make_video(tmp_path / "base.mp4")
    job_path = _job(tmp_path, video)
    fixture = _make_webm_fixture(
        tmp_path / "prerendered_g01.webm", alpha=True
    )
    calls = {"count": 0}

    def counting_render(**kwargs):
        calls["count"] += 1
        raise AssertionError("pre-rendered webm must not re-render")

    monkeypatch.setattr(pipeline_module, "_render_graphic", counting_render)
    output_dir = tmp_path / "reuse out"
    result = apply_motion_project(
        output_dir=output_dir,
        job_state_path=job_path,
        items=[
            {
                "kind": "graphic",
                "start_sec": 0.5,
                "end_sec": 2.5,
                "local_path": str(fixture),
                "allow_broll_overlap": True,
            }
        ],
    )
    assert calls["count"] == 0
    dest = output_dir / "assets" / "motion" / "g01.webm"
    assert dest.is_file()
    assert dest.read_bytes() == fixture.read_bytes()
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    asset = manifest.assets[0]
    assert asset.asset_id == "g01"
    assert asset.path == str(dest.resolve())
    assert asset.meta.get("has_alpha") is True
    assert asset.meta.get("pre_rendered_webm") is True
    assert asset.meta.get("allow_broll_overlap") is True
    report = validate_kdenlive_file(Path(result.kdenlive_path))
    assert report["ok"] is True


def test_apply_prerendered_opaque_webm_fails_closed(tmp_path: Path) -> None:
    video = _make_video(tmp_path / "base.mp4")
    job_path = _job(tmp_path, video)
    fixture = _make_webm_fixture(tmp_path / "opaque.webm", alpha=False)
    with pytest.raises(ValueError, match="motion_webm_missing_alpha"):
        apply_motion_project(
            output_dir=tmp_path / "opaque out",
            job_state_path=job_path,
            items=[
                {
                    "kind": "graphic",
                    "start_sec": 0.5,
                    "end_sec": 1.5,
                    "local_path": str(fixture),
                }
            ],
        )


def test_apply_webm_cache_hit_skips_rerender(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    if find_windows_browser() is None:
        pytest.skip("no local Edge/Chrome browser found")
    import vf_motion.pipeline as pipeline_module

    video = _make_video(tmp_path / "base.mp4")
    job_path = _job(tmp_path, video)
    calls = {"count": 0}
    original_batch = pipeline_module.render_html_alpha_webm_batch

    def counting_batch(jobs, **kwargs):
        calls["count"] += len(jobs)
        return original_batch(jobs, **kwargs)

    monkeypatch.setattr(
        pipeline_module,
        "render_html_alpha_webm_batch",
        counting_batch,
    )
    output_dir = tmp_path / "cache out"
    item = {
        "asset_id": "cache_gfx",
        "kind": "graphic",
        "start_sec": 0.5,
        "end_sec": 1.5,
        "template": "kinetic_title",
        "params": {"title": "Titulo"},
        "enforce_reading_time": False,
    }
    first = apply_motion_project(
        output_dir=output_dir, job_state_path=job_path, items=[item]
    )
    assert first.status == "completed"
    assert calls["count"] == 1
    hash_path = output_dir / "assets" / "motion" / ".cache_gfx.hash"
    assert hash_path.is_file()

    second = apply_motion_project(
        output_dir=output_dir, job_state_path=job_path, items=[item]
    )
    assert second.status == "completed"
    assert calls["count"] == 1
    manifest = read_json_model(Path(second.manifest_path), StageManifest)
    asset = manifest.assets[0]
    assert asset.meta.get("cached") is True
    assert asset.meta.get("has_alpha") is True

    changed = dict(item)
    changed["params"] = {"title": "Outro titulo"}
    third = apply_motion_project(
        output_dir=output_dir, job_state_path=job_path, items=[changed]
    )
    assert third.status == "completed"
    assert calls["count"] == 2
    manifest3 = read_json_model(
        Path(third.manifest_path), StageManifest
    )
    assert manifest3.assets[0].meta.get("cached") is False


def test_text_behind_fallback_sign_positions_bottom(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    if find_windows_browser() is None:
        pytest.skip("no local Edge/Chrome browser found")
    import vf_motion.pipeline as pipeline_module

    monkeypatch.setattr(
        pipeline_module,
        "detect_face_band_y",
        lambda *_args, **_kwargs: (0.05, 0.35),
    )
    video = _make_video(tmp_path / "base.mp4")
    job_path = _job(tmp_path, video)
    result = apply_motion_project(
        output_dir=tmp_path / "fallback band out",
        job_state_path=job_path,
        items=[
            {
                "asset_id": "behind_fb",
                "kind": "text_behind",
                "start_sec": 4.5,
                "end_sec": 6.0,
                "text": "SINAL SEGURO",
            }
        ],
        fallback_on_matte_error=True,
    )
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    sign = manifest.assets[0]
    assert sign.meta.get("fallback_band") == "bottom"
    assert sign.meta.get("has_alpha") is True


def test_apply_graphics_zero_overlap_and_item_fields(
    tmp_path: Path,
) -> None:
    if find_windows_browser() is None:
        pytest.skip("no local Edge/Chrome browser found")
    video = _make_video(tmp_path / "base.mp4")
    job_path = _job(tmp_path, video)
    result = apply_motion_project(
        output_dir=tmp_path / "overlap out",
        job_state_path=job_path,
        items=[
            {
                "asset_id": "gfx_a",
                "kind": "graphic",
                "start_sec": 0.5,
                "end_sec": 1.5,
                "template": "kinetic_title",
                "params": {"title": "Titulo A"},
                "anchor_text": "simulada",
                "enforce_reading_time": False,
            },
            {
                "asset_id": "gfx_b",
                "kind": "graphic",
                "start_sec": 3.5,
                "end_sec": 6.0,
                "template": "kinetic_title",
                "params": {"title": "Titulo B"},
                "enforce_reading_time": False,
            },
        ],
    )
    assert result.status == "completed"
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    graphics = sorted(
        manifest.assets, key=lambda asset: asset.start_sec
    )
    assert len(graphics) == 2
    assert all(asset.z_hint == 20 for asset in graphics)
    first, second = graphics
    assert second.start_sec >= first.end_sec + 0.30 - 1e-9

    persisted = json.loads(
        Path(result.result_json_path).read_text(encoding="utf-8")
    )
    by_id = {
        entry["asset_id"]: entry
        for entry in persisted["items_status"]
    }
    for asset_id in ("gfx_a", "gfx_b"):
        entry = by_id[asset_id]
        assert "planned_start_sec" in entry
        assert "applied_start_sec" in entry
        assert "anchor_shift_sec" in entry
        assert entry["has_alpha"] is True
    assert by_id["gfx_b"]["applied_start_sec"] >= (
        by_id["gfx_a"]["applied_start_sec"] + 0.30
    )


def _normalize_transcript(video: Path) -> EditedTranscript:
    words = [
        EditedWord(
            word=token,
            edited_start_sec=2.0 + index,
            edited_end_sec=3.0 + index,
            source_start_sec=2.0 + index,
            source_end_sec=3.0 + index,
        )
        for index, token in enumerate(["fala", "simulada", "agora"])
    ]
    return EditedTranscript(
        source_video=str(video.resolve()),
        width=WIDTH,
        height=HEIGHT,
        fps_num=FPS,
        fps_den=1,
        edited_duration_sec=6.0,
        sentences=[
            EditedSentence(
                id=0,
                edited_start_sec=2.0,
                edited_end_sec=5.0,
                source_start_sec=2.0,
                source_end_sec=5.0,
                text="fala simulada agora",
                words=words,
            )
        ],
    )


def test_normalize_anchor_derives_bounds_and_side(
    tmp_path: Path,
) -> None:
    from vf_core.scene_map import SceneMap, SceneSegment

    from vf_motion.models import MotionPlacement as _MP
    from vf_motion.pipeline import _normalize_placements

    video = tmp_path / "source.mp4"
    video.write_bytes(b"x")
    transcript = _normalize_transcript(video)
    scene_map = SceneMap(
        source_video=str(video.resolve()),
        segments=[
            SceneSegment(
                start_sec=0.0,
                end_sec=6.0,
                cx=0.25,
                cy=0.4,
                bw=0.2,
                bh=0.3,
                has_face=True,
            )
        ],
    )
    placement = _MP(
        kind="graphic",
        template="bullet_checklist",
        anchor_text="simulada",
        params={"title": "Check", "items": ["um"]},
    )
    normalized, warnings = _normalize_placements(
        [placement],
        transcript,
        6.0,
        profile_theme="bernardes_ai",
        scene_map=scene_map,
    )
    assert warnings == []
    item = normalized[0]
    assert item.start_sec == 3.0
    assert item.end_sec > item.start_sec
    assert item.params["position"] == "right"
    assert item.theme == "bernardes_ai"
    explicit = _MP(
        kind="graphic",
        start_sec=1.0,
        end_sec=3.0,
        template="bullet_checklist",
        theme="canal_principal",
        params={
            "title": "Check",
            "items": ["um"],
            "position": "left",
        },
    )
    normalized2, _w2 = _normalize_placements(
        [explicit],
        transcript,
        6.0,
        profile_theme="bernardes_ai",
        scene_map=scene_map,
    )
    assert normalized2[0].params["position"] == "left"
    assert normalized2[0].theme == "canal_principal"


def test_motion_locate_phrase_impl(tmp_path: Path) -> None:
    video = _make_video(tmp_path / "base.mp4")
    job_path = _job(tmp_path, video)
    payload = mcp_server.motion_locate_phrase_impl(
        str(job_path), "simulada"
    )
    assert payload["ok"] is True
    assert payload["count"] >= 1
    assert payload["matches"][0]["start_sec"] == pytest.approx(3.0)


@pytest.mark.integration
def test_apply_prompt_card_anchor_e2e(tmp_path: Path) -> None:
    if find_windows_browser() is None:
        pytest.skip("no local Edge/Chrome browser found")
    video = _make_video(tmp_path / "base.mp4")
    job_path = _job(tmp_path, video)
    output = tmp_path / "motion out"
    result = apply_motion_project(
        output_dir=output,
        job_state_path=job_path,
        items=[
            {
                "asset_id": "prompt_main",
                "kind": "graphic",
                "template": "prompt_card",
                "anchor_text": "simulada",
                "params": {
                    "prompt": "Resuma em uma frase.",
                    "model": "modelo-x",
                },
            }
        ],
    )
    assert result.placement_count == 1
    manifest = read_json_model(
        Path(result.manifest_path), StageManifest
    )
    asset = manifest.assets[0]
    assert asset.start_sec == pytest.approx(3.0)
    assert asset.end_sec > asset.start_sec


def test_suggest_camera_fx_dark_channel_disabled(
    tmp_path: Path,
) -> None:
    video = _make_video(tmp_path / "base.mp4")
    job_path = _job(tmp_path, video)
    job = read_json_model(job_path, JobState)
    job = job.model_copy(update={"channel_profile": "dark_channel"})
    write_json_atomic(job_path, job)
    payload = mcp_server.motion_suggest_camera_fx_impl(
        job_state_path=str(job_path),
    )
    assert payload["ok"] is True
    assert payload["suggestions"] == []
    assert payload["count"] == 0


@pytest.mark.integration
def test_apply_camera_fx_drop_in_on_v1(tmp_path: Path) -> None:
    if find_windows_browser() is None:
        pytest.skip("no local Edge/Chrome browser found")
    video = _make_video(tmp_path / "base.mp4")
    job_path = _job(tmp_path, video)
    result = apply_motion_project(
        output_dir=tmp_path / "drop out",
        job_state_path=job_path,
        items=[
            {
                "asset_id": "drop_main",
                "kind": "camera_fx",
                "start_sec": 1.0,
                "end_sec": 3.0,
                "effect": "drop_in",
            }
        ],
    )
    assert result.placement_count == 1
    manifest = read_json_model(
        Path(result.manifest_path), StageManifest
    )
    fx = manifest.meta.get("v1_camera_fx") or []
    assert fx
    assert fx[0]["effect"] == "drop_in"


@pytest.mark.integration
def test_apply_background_status_and_cancel(tmp_path: Path) -> None:
    import time as _time

    if find_windows_browser() is None:
        pytest.skip("no local Edge/Chrome browser found")
    video = _make_video(tmp_path / "base.mp4")
    job_path = _job(tmp_path, video)
    output = tmp_path / "bg out"
    items = [
        {
            "asset_id": f"g{index}",
            "kind": "graphic",
            "start_sec": 0.5 + index,
            "duration_sec": 1.5,
            "template": "terminal_command",
            "params": {"command": f"echo {index}"},
        }
        for index in range(3)
    ]
    result = apply_motion_project(
        output_dir=output,
        job_state_path=job_path,
        items=items,
        background=True,
    )
    assert result.status == "running"
    seen_running: dict | None = None
    deadline = _time.monotonic() + 120.0
    final: dict = {}
    while _time.monotonic() < deadline:
        final = mcp_server.motion_status_impl(str(output))
        if final.get("running"):
            seen_running = final
            break
        _time.sleep(0.2)
    assert seen_running is not None
    assert seen_running.get("job_id")
    assert "eta_sec" in seen_running
    cancelled = mcp_server.motion_cancel_impl(str(output))
    assert cancelled.get("status") == "cancelled"


@pytest.mark.integration
def test_apply_background_completes(tmp_path: Path) -> None:
    import time as _time

    if find_windows_browser() is None:
        pytest.skip("no local Edge/Chrome browser found")
    video = _make_video(tmp_path / "base.mp4")
    job_path = _job(tmp_path, video)
    output = tmp_path / "bg done"
    result = apply_motion_project(
        output_dir=output,
        job_state_path=job_path,
        items=[
            {
                "asset_id": "g_done",
                "kind": "graphic",
                "start_sec": 0.5,
                "duration_sec": 1.5,
                "template": "lower_third",
                "params": {"name": "Ana"},
            }
        ],
        background=True,
    )
    assert result.status == "running"
    deadline = _time.monotonic() + 180.0
    final: dict = {}
    while _time.monotonic() < deadline:
        final = mcp_server.motion_status_impl(str(output))
        if not final.get("running"):
            break
        _time.sleep(0.3)
    assert final.get("status") == "completed"
    assert len(final.get("items_status") or []) == 1


def test_text_behind_missing_matte_warns_fetch_hint(
    tmp_path: Path,
) -> None:
    from vf_motion.subject_matte import matte_model_cached

    if matte_model_cached():
        pytest.skip("matte model cached in this environment")
    if find_windows_browser() is None:
        pytest.skip("no local Edge/Chrome browser found")
    video = _make_video(tmp_path / "base.mp4")
    job_path = _job(tmp_path, video)
    result = apply_motion_project(
        output_dir=tmp_path / "behind matte warn out",
        job_state_path=job_path,
        items=[
            {
                "asset_id": "behind_warn",
                "kind": "text_behind",
                "start_sec": 4.5,
                "end_sec": 6.0,
                "text": "SINAL QUE FICA",
            }
        ],
        fallback_on_matte_error=True,
    )
    assert (
        "text_behind_matte_missing_run_baixar_assets_fetch_matte"
        in result.warnings
    )


def test_motion_apply_review_refreshes_downstream(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_motion import pipeline as motion_pipeline
    from vf_motion.pipeline import apply_motion_review

    video = _make_video(tmp_path / "base.mp4")
    job_path = _job(tmp_path, video)
    work = job_path.parent
    manifests = work / "manifests"
    manifests.mkdir(exist_ok=True)
    extra: dict[str, str] = {}
    for stage in ("audio", "captions"):
        path = manifests / f"{stage}.json"
        write_json_atomic(
            path,
            StageManifest(
                stage=stage,  # type: ignore[arg-type]
                base_video=str(video.resolve()),
                assets=[],
                created_at_utc=datetime.now(UTC).isoformat(),
            ),
        )
        extra[stage] = str(path)
    job = read_json_model(job_path, JobState).model_copy(
        update={"manifests": extra}
    )
    write_json_atomic(job_path, job)
    overrides = tmp_path / "motion_overrides.json"
    overrides.write_text(
        json.dumps(
            {
                "items": [
                    {
                        "kind": "camera_fx",
                        "effect": "zoom_in",
                        "start_sec": 1.0,
                        "end_sec": 3.0,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    seen_stale: list[list[str]] = []

    def fake_refresh(path: Path) -> dict:
        current = read_json_model(Path(path), JobState)
        seen_stale.append(list(current.stale_stages or []))
        return {
            "ok": True,
            "refreshed": list(current.stale_stages or []),
            "skipped": [],
            "remaining_stale": [],
        }

    monkeypatch.setattr(
        motion_pipeline, "refresh_downstream_stages", fake_refresh
    )
    outcome = apply_motion_review(
        job_path,
        overrides,
        tmp_path / "review out",
        refresh_downstream=True,
    )
    assert outcome["ok"] is True
    assert seen_stale == [["audio", "captions"]]
    assert outcome["downstream_refresh"]["refreshed"] == [
        "audio",
        "captions",
    ]


@pytest.mark.integration
def test_motion_status_live_elapsed_and_items(tmp_path: Path) -> None:
    import time as _time

    if find_windows_browser() is None:
        pytest.skip("no local Edge/Chrome browser found")
    video = _make_video(tmp_path / "base.mp4")
    job_path = _job(tmp_path, video)
    output = tmp_path / "live out"
    result = apply_motion_project(
        output_dir=output,
        job_state_path=job_path,
        items=[
            {
                "asset_id": f"live{index}",
                "kind": "graphic",
                "start_sec": 0.5 + index,
                "duration_sec": 1.5,
                "template": "terminal_command",
                "params": {"command": f"echo {index}"},
            }
            for index in range(2)
        ],
        background=True,
    )
    assert result.status == "running"

    first = mcp_server.motion_status_impl(str(output))
    assert first["ok"] is True
    assert first["running"] is True
    assert first["status"] == "running"
    assert float(first["elapsed_sec"]) >= 0.0
    assert isinstance(first.get("items_status"), list)

    _time.sleep(0.5)
    second = mcp_server.motion_status_impl(str(output))
    assert float(second["elapsed_sec"]) > float(first["elapsed_sec"])
    seen_items: list = list(second.get("items_status") or [])
    deadline = _time.monotonic() + 180.0
    while not seen_items and _time.monotonic() < deadline:
        _time.sleep(0.4)
        current = mcp_server.motion_status_impl(str(output))
        seen_items = list(current.get("items_status") or [])
        if not current.get("running"):
            break
    assert seen_items
    mcp_server.motion_cancel_impl(str(output))


@pytest.mark.integration
def test_apply_motion_short_job_naming_and_review_links(
    tmp_path: Path,
) -> None:
    import re as _re

    if find_windows_browser() is None:
        pytest.skip("no local Edge/Chrome browser found")
    video = _make_video(tmp_path / "base.mp4")
    input_job_path = _job(tmp_path, video)
    output = tmp_path / "short proj"
    state_dir = output / "_dados" / "state"
    state_dir.mkdir(parents=True)
    short_kdenlive = output / "short_01.kdenlive"
    short_kdenlive.write_text("<mlt/>", encoding="utf-8")
    job = read_json_model(input_job_path, JobState).model_copy(
        update={
            "project_dir": str(output),
            "layout_version": 2,
            "kdenlive_path": str(short_kdenlive.resolve()),
        }
    )
    short_job_path = state_dir / "short_01_job_state.json"
    write_json_atomic(short_job_path, job)

    result = apply_motion_project(
        output_dir=output,
        job_state_path=short_job_path,
        items=[
            {
                "asset_id": "g_short",
                "kind": "graphic",
                "start_sec": 0.5,
                "duration_sec": 1.5,
                "template": "lower_third",
                "params": {"name": "Ana"},
            }
        ],
    )

    assert result.kdenlive_path == str(short_kdenlive.resolve())
    assert not list(output.glob("*_final.kdenlive"))
    assert not (output / "job_state.json").exists()
    review_path = output / "_dados" / "revisao" / "review_motion.html"
    assert result.review_html_path == str(review_path.resolve())
    assert review_path.is_file()
    review_text = review_path.read_text(encoding="utf-8")
    relative_links = _re.findall(
        r'(?:src|href)="(\.\./[^"]+)"', review_text
    )
    assert relative_links
    for link in relative_links:
        assert (review_path.parent / link).resolve().is_file()


def _dock_segment(
    *,
    cx: float = 0.52,
    has_face: bool = True,
    is_screen_recording: bool = False,
    in_corner: bool = False,
):
    from vf_core.scene_map import SceneSegment

    return SceneSegment(
        start_sec=0.0,
        end_sec=10.0,
        cx=cx,
        cy=0.4,
        bw=0.2,
        bh=0.3,
        has_face=has_face,
        in_corner=in_corner,
        is_screen_recording=is_screen_recording,
    )


def test_resolve_face_safe_dock_sides_and_center_never_auto() -> None:
    from vf_core.scene_map import SceneMap

    from vf_motion.models import MotionPlacement as _MP
    from vf_motion.pipeline import _resolve_face_safe_dock

    valid_params = {
        "quote_card": {"quote": "oi", "author": "eu"},
        "kpi_counter": {"value_to": 42},
        "bar_chart": {"bars": [{"label": "Jan", "value": 1}]},
        "lower_third": {"name": "Ana"},
        "callout_box": {"text": "oi"},
    }

    def placement(template: str, **kwargs):
        kwargs.setdefault("params", dict(valid_params[template]))
        return _MP(
            kind="graphic",
            asset_id="g01",
            template=template,  # type: ignore[arg-type]
            start_sec=1.0,
            end_sec=3.0,
            **kwargs,
        )

    central = SceneMap(segments=[_dock_segment(cx=0.52)])
    assert _resolve_face_safe_dock(
        placement("quote_card"), central, 0
    ) == "right"
    assert _resolve_face_safe_dock(
        placement("quote_card"), central, 1
    ) == "left"
    assert _resolve_face_safe_dock(
        placement("kpi_counter"), central, 2
    ) == "right"
    assert _resolve_face_safe_dock(
        placement("bar_chart"), central, 3
    ) == "left"
    assert _resolve_face_safe_dock(
        placement("quote_card"),
        SceneMap(segments=[_dock_segment(cx=0.72)]),
        0,
    ) == "left"
    assert _resolve_face_safe_dock(
        placement("quote_card"),
        SceneMap(segments=[_dock_segment(cx=0.28)]),
        0,
    ) == "right"
    assert _resolve_face_safe_dock(
        placement("quote_card"), None, 0
    ) == "right"
    assert _resolve_face_safe_dock(
        placement("lower_third"), central, 0
    ) == "bottom"
    assert _resolve_face_safe_dock(
        placement("quote_card", dock="center"), central, 0
    ) == "center"
    assert _resolve_face_safe_dock(
        placement("quote_card", dock="left"), central, 0
    ) == "left"
    assert _resolve_face_safe_dock(
        placement(
            "callout_box",
            params={"position": "top_left", "text": "oi"},
        ),
        central,
        0,
    ) == "top_left"
    assert _resolve_face_safe_dock(
        _MP(kind="text_behind", asset_id="tb01", start_sec=1.0,
            end_sec=3.0, text="oi"),
        central,
        0,
    ) == "bottom"


def test_resolve_face_safe_dock_screen_recording_edges_no_warning() -> None:
    from vf_core.scene_map import SceneMap

    from vf_motion.models import MotionPlacement as _MP
    from vf_motion.pipeline import _resolve_face_safe_dock

    screen = SceneMap(
        segments=[
            _dock_segment(
                has_face=False, is_screen_recording=True
            )
        ]
    )
    warnings: list[str] = []
    graphic = _MP(
        kind="graphic",
        asset_id="g_screen",
        template="quote_card",
        start_sec=1.0,
        end_sec=3.0,
        params={"quote": "oi", "author": "eu"},
    )
    assert _resolve_face_safe_dock(
        graphic, screen, 0, warnings
    ) == "top_left"
    assert warnings == []
    footer = _MP(
        kind="graphic",
        asset_id="g_screen2",
        template="lower_third",
        start_sec=1.0,
        end_sec=3.0,
        params={"name": "Ana"},
    )
    warnings2: list[str] = []
    assert _resolve_face_safe_dock(
        footer, screen, 0, warnings2
    ) == "bottom"
    assert warnings2 == []


def test_webm_cache_digest_includes_dock() -> None:
    from vf_motion.models import MotionPlacement as _MP
    from vf_motion.pipeline import _webm_cache_digest

    profile = KdenliveProfile(
        width=1920, height=1080, fps_num=30, fps_den=1
    )
    base = _MP(
        kind="graphic",
        asset_id="g01",
        template="quote_card",
        start_sec=0.0,
        end_sec=3.0,
        params={"quote": "oi", "author": "eu"},
    )
    docked = base.model_copy(update={"dock": "right"})
    digest_auto = _webm_cache_digest(
        base, duration_sec=3.0, bottom_safe_px=72,
        profile=profile,
    )
    digest_right = _webm_cache_digest(
        docked, duration_sec=3.0, bottom_safe_px=72,
        profile=profile,
    )
    assert digest_auto != digest_right
    assert digest_auto == _webm_cache_digest(
        base, duration_sec=3.0, bottom_safe_px=72,
        profile=profile, dock="auto",
    )


def test_text_behind_screen_segment_warns_and_falls_back(
    tmp_path: Path,
) -> None:
    if find_windows_browser() is None:
        pytest.skip("no local Edge/Chrome browser found")
    from vf_core.scene_map import SceneMap

    video = _make_video(tmp_path / "base.mp4")
    job_path = _job(tmp_path, video)
    scene_map = SceneMap(
        source_video=str(video.resolve()),
        segments=[
            _dock_segment(
                has_face=False, is_screen_recording=True
            )
        ],
    )
    scene_path = job_path.parent / "scene_map.json"
    write_json_atomic(scene_path, scene_map)
    job = read_json_model(job_path, JobState).model_copy(
        update={"scene_map_path": str(scene_path.resolve())}
    )
    write_json_atomic(job_path, job)
    result = apply_motion_project(
        output_dir=tmp_path / "behind screen out",
        job_state_path=job_path,
        items=[
            {
                "asset_id": "behind_safe",
                "kind": "text_behind",
                "start_sec": 4.5,
                "end_sec": 6.0,
                "text": "SINAL SEGURO",
            }
        ],
        matte_segment_fn=_raising_segment,
        fallback_on_matte_error=True,
    )
    assert any(
        warning.startswith(
            "text_behind_segment_not_presenter_face:behind_safe"
        )
        for warning in result.warnings
    )
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    assert len(manifest.assets) == 1
    assert Path(manifest.assets[0].path).is_file()


def test_motion_status_camera_fx_only_completed_eta_zero(
    tmp_path: Path,
) -> None:
    video = _make_video(tmp_path / "base.mp4")
    job_path = _job(tmp_path, video)
    output = tmp_path / "fx only out"
    result = apply_motion_project(
        output_dir=output,
        job_state_path=job_path,
        items=[
            {
                "asset_id": "fx_zoom",
                "kind": "camera_fx",
                "effect": "zoom_in",
                "start_sec": 0.5,
                "end_sec": 2.5,
            },
            {
                "asset_id": "fx_punch",
                "kind": "camera_fx",
                "effect": "punch_in",
                "start_sec": 3.0,
                "end_sec": 5.0,
            },
        ],
    )
    persisted = json.loads(
        Path(result.result_json_path).read_text(encoding="utf-8")
    )
    assert persisted["items_total"] == 2
    assert persisted["items_completed"] == 2
    assert persisted["eta_sec"] == 0.0
    status = mcp_server.motion_status_impl(str(output))
    assert status["items_completed"] == 2
    assert status["items_total"] == 2
    assert status["running"] is False


def test_caption_windows_reads_dados_legendas(
    tmp_path: Path,
) -> None:
    from vf_motion.pipeline import _caption_windows

    video = _make_video(tmp_path / "base.mp4")
    job_path = _job(tmp_path, video)
    job = read_json_model(job_path, JobState)
    work = job_path.parent
    legendas = work / "_dados" / "legendas"
    legendas.mkdir(parents=True)
    payload = {
        "chunks": [{"start_sec": 1.0, "end_sec": 2.5}]
    }
    (legendas / "captions_plan.json").write_text(
        json.dumps(payload), encoding="utf-8"
    )
    assert _caption_windows(job, job_path, tmp_path / "out") == [
        (1.0, 2.5)
    ]

    (legendas / "captions_plan.json").unlink()
    (legendas / "caption_plan.json").write_text(
        json.dumps(payload), encoding="utf-8"
    )
    assert _caption_windows(job, job_path, tmp_path / "out") == [
        (1.0, 2.5)
    ]


def test_effective_screen_zone_follows_resolved_dock() -> None:
    from vf_motion.models import MotionPlacement as _MP
    from vf_motion.pipeline import _effective_screen_zone

    graphic = _MP(
        kind="graphic",
        asset_id="g01",
        template="comparison_table",
        start_sec=0.0,
        end_sec=3.0,
        params={
            "title": "t",
            "left_header": "a",
            "right_header": "b",
            "rows": [{"criterion": "x", "left": "1", "right": "2"}],
        },
    )
    assert _effective_screen_zone(graphic, "bottom") == "bottom"
    assert _effective_screen_zone(graphic, "right") == "right"
    assert _effective_screen_zone(graphic, "left") == "left"
    assert _effective_screen_zone(graphic, "top_right") == "top"
    assert _effective_screen_zone(graphic, "top") == "top"
    explicit = graphic.model_copy(
        update={"screen_zone": "top"}
    )
    assert _effective_screen_zone(explicit, "bottom") == "top"


def test_apply_bottom_dock_records_screen_zone_and_avoids_caption(
    tmp_path: Path,
) -> None:
    if find_windows_browser() is None:
        pytest.skip("no local Edge/Chrome browser found")
    video = _make_video(tmp_path / "base.mp4")
    job_path = _job(tmp_path, video)
    job = read_json_model(job_path, JobState).model_copy(
        update={"layout_version": 2}
    )
    write_json_atomic(job_path, job)
    legendas = job_path.parent / "_dados" / "legendas"
    legendas.mkdir(parents=True, exist_ok=True)
    (legendas / "captions_plan.json").write_text(
        json.dumps(
            {"chunks": [{"start_sec": 1.0, "end_sec": 3.0}]}
        ),
        encoding="utf-8",
    )
    output = tmp_path / "dock out"
    out_legendas = output / "_dados" / "legendas"
    out_legendas.mkdir(parents=True, exist_ok=True)
    (out_legendas / "captions_plan.json").write_text(
        json.dumps(
            {"chunks": [{"start_sec": 1.0, "end_sec": 3.0}]}
        ),
        encoding="utf-8",
    )
    result = apply_motion_project(
        output_dir=output,
        job_state_path=job_path,
        items=[
            {
                "asset_id": "table_main",
                "kind": "graphic",
                "start_sec": 0.5,
                "end_sec": 4.5,
                "template": "comparison_table",
                "params": {
                    "title": "Antes x depois",
                    "left_header": "Antes",
                    "right_header": "Depois",
                    "rows": [
                        {
                            "criterion": "Tempo",
                            "left": "2h",
                            "right": "20min",
                        }
                    ],
                },
                "enforce_reading_time": False,
            }
        ],
    )
    assert result.caption_collisions_avoided >= 1
    manifest = read_json_model(
        Path(result.manifest_path), StageManifest
    )
    asset = next(
        item
        for item in manifest.assets
        if item.asset_id == "table_main"
    )
    assert asset.screen_zone == "bottom"
    assert asset.meta.get("dock") == "bottom"
    assert asset.meta.get("caption_collision_avoided") is True


def test_motion_render_graphic_impl_dock_right_face_free(
    tmp_path: Path,
) -> None:
    if find_windows_browser() is None:
        pytest.skip("no local Edge/Chrome browser found")
    result = mcp_server.motion_render_graphic_impl(
        output_dir=str(tmp_path / "graphic out"),
        template="quote_card",
        params={
            "quote": "Menos, mas melhor.",
            "author": "Dieter Rams",
        },
        duration_sec=1.0,
        width=1920,
        height=1080,
        fps=10,
        name="quote_dock",
        dock="right",
    )
    assert result["ok"] is True
    webm = Path(result["path"])
    raw = tmp_path / "frame.png"
    subprocess.run(
        [
            find_ffmpeg(),
            "-y",
            "-c:v",
            "libvpx-vp9",
            "-i",
            str(webm),
            "-ss",
            "0.5",
            "-frames:v",
            "1",
            str(raw),
        ],
        check=True,
        capture_output=True,
        timeout=60,
    )
    with Image.open(raw) as image:
        frame = np.asarray(image.convert("RGBA"))
    alpha = frame[:, :, 3]
    assert int(alpha.max()) > 0
    assert int(alpha[180:680, 720:1140].max()) == 0


def test_load_broll_catalogs_finds_state_after_tidy(
    tmp_path: Path,
) -> None:
    from vf_motion.pipeline import _load_broll_catalogs

    out = tmp_path / "proj"
    state = out / "_dados" / "state"
    state.mkdir(parents=True)
    media = tmp_path / "media.mp4"
    media.write_bytes(b"x")
    (state / "broll_catalog.json").write_text(
        json.dumps(
            {
                "cand-1": {
                    "local_path": str(media.resolve()),
                    "creator": "Ada",
                    "license": "CC0",
                }
            }
        ),
        encoding="utf-8",
    )
    by_path, loaded = _load_broll_catalogs([out])
    assert loaded is True
    assert str(media.resolve()) in by_path


def test_apply_runs_matte_parallel_with_html_batch_and_progress(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import threading

    from vf_core.ffmpeg import probe_media

    import vf_motion.pipeline as pipeline_module

    if find_windows_browser() is None:
        pytest.skip("no local Edge/Chrome browser found")
    video = _make_video(tmp_path / "base.mp4")
    job_path = _job(tmp_path, video)
    fixture = _make_webm_fixture(
        tmp_path / "parallel_fixture.webm", alpha=True
    )
    output = tmp_path / "parallel out"
    matte_started = threading.Event()
    batch_started = threading.Event()
    overlap = {"value": False}
    seen_snapshots: list[dict] = []

    def fake_matte(source_video, source_segments, output_webm, **kwargs):
        matte_started.set()
        if batch_started.is_set():
            overlap["value"] = True
        callback = kwargs.get("progress_callback")
        if callback is not None:
            callback(1, 2, "matte frame 2")
        snapshot_path = pipeline_module._motion_result_path(output)
        seen_snapshots.append(
            json.loads(snapshot_path.read_text(encoding="utf-8"))
        )
        output_webm.write_bytes(fixture.read_bytes())
        return probe_media(output_webm)

    def fake_batch(jobs, **kwargs):
        batch_started.set()
        if matte_started.wait(timeout=5.0):
            overlap["value"] = True
        probes = {}
        for index, job in enumerate(jobs):
            job.output_webm.write_bytes(fixture.read_bytes())
            probes[str(index)] = probe_media(job.output_webm)
        return probes, {}

    monkeypatch.setattr(
        pipeline_module,
        "render_foreground_alpha_webm_from_segments",
        fake_matte,
    )
    monkeypatch.setattr(
        pipeline_module,
        "render_html_alpha_webm_batch",
        fake_batch,
    )
    result = apply_motion_project(
        output_dir=output,
        job_state_path=job_path,
        items=[
            {
                "asset_id": "tb_parallel",
                "kind": "text_behind",
                "start_sec": 4.0,
                "end_sec": 6.0,
                "text": "SINAL PARALELO",
            }
        ],
        matte_segment_fn=_fake_segment,
    )
    assert result.status == "completed"
    assert overlap["value"] is True
    assert seen_snapshots
    during = seen_snapshots[0]
    assert during["matte_progress"]["current_item"] == "tb_parallel"
    assert during["matte_progress"]["current"] == 1
    assert during["matte_progress"]["total"] == 2
    assert during["matte_progress"]["message"] == "matte frame 2"
    persisted = json.loads(
        Path(result.result_json_path).read_text(encoding="utf-8")
    )
    assert persisted["matte_progress"]["items_total"] == 1
    assert persisted["matte_progress"]["items_completed"] == 1
    assert persisted["matte_progress"]["active"] is False
    assert result.matte_progress["items_completed"] == 1


def test_normalize_reading_time_warns_and_clamps_before_v2_without_broll(
    tmp_path: Path,
) -> None:
    from vf_core.timeline_occupancy import (
        OccupancyInterval,
        TimelineOccupancy,
    )

    from vf_motion.models import MotionPlacement
    from vf_motion.pipeline import _normalize_placements

    video = _make_video(tmp_path / "base.mp4")
    job_path = _job(tmp_path, video)
    job = read_json_model(job_path, JobState)
    transcript = read_json_model(
        Path(job.edited_transcript_path), EditedTranscript
    )
    items = [
        MotionPlacement(
            asset_id="kpi_room",
            kind="graphic",
            start_sec=0.5,
            end_sec=1.5,
            template="kpi_counter",
            params={"value_to": 42, "label": "receita"},
        )
    ]
    empty = TimelineOccupancy(windows=[])
    normalized, warnings = _normalize_placements(
        items,
        transcript,
        8.0,
        occupancy=empty,
    )
    assert normalized[0].end_sec == pytest.approx(5.0)
    assert (
        "motion_reading_time_extended:kpi_room:1.50->5.00"
        in warnings
    )
    occupied = TimelineOccupancy(
        windows=[
            OccupancyInterval(
                track="V2", start_sec=3.0, end_sec=4.0
            )
        ]
    )
    clamped, clamped_warnings = _normalize_placements(
        items,
        transcript,
        8.0,
        occupancy=occupied,
    )
    assert clamped[0].end_sec == pytest.approx(2.9)
    assert (
        "motion_reading_time_extended:kpi_room:1.50->2.90"
        in clamped_warnings
    )
