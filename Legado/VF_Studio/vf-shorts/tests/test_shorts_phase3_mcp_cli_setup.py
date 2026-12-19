from __future__ import annotations

import asyncio
import json
import subprocess
from pathlib import Path

import pytest
from fastmcp import Client
from vf_core.contracts import (
    EditedSentence,
    EditedTranscript,
    EditedWord,
    JobState,
    write_json_atomic,
)
from vf_core.envelope import BaseTimeline
from vf_core.kdenlive import (
    KdenliveAsset,
    KdenliveClipItem,
    KdenliveProfile,
    KdenliveTrackSpec,
    validate_kdenlive_file,
)

from vf_shorts import mcp_server, setup_local

ROOT = Path(__file__).resolve().parents[1]


def _sentence(
    sentence_id: int,
    start: float,
    end: float,
    text: str,
) -> EditedSentence:
    tokens = text.split()
    share = (end - start) / len(tokens)
    words = [
        EditedWord(
            word=token,
            edited_start_sec=start + index * share,
            edited_end_sec=start + (index + 1) * share,
            source_start_sec=start + index * share,
            source_end_sec=start + (index + 1) * share,
        )
        for index, token in enumerate(tokens)
    ]
    return EditedSentence(
        id=sentence_id,
        edited_start_sec=start,
        edited_end_sec=end,
        source_start_sec=start,
        source_end_sec=end,
        text=text,
        words=words,
    )


def _shorts_job(tmp_path: Path) -> tuple[Path, Path]:
    source = tmp_path / "source.mp4"
    source.write_bytes(b"vf-shorts source")
    texts = [
        "cidade à noite com 3 carros",
        "linha calma do roteiro aqui",
        "Atenção: segredo importante!",
        "o projeto segue em linha reta",
        "mais 42 resultados finais agora",
        "fechamento calmo do vídeo aqui",
    ]
    sentences = [
        _sentence(index, index * 10.0, index * 10.0 + 6.0, texts[index])
        for index in range(6)
    ]
    transcript = EditedTranscript(
        source_video=str(source.resolve()),
        width=1280,
        height=720,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=60.0,
        sentences=sentences,
    )
    transcript_path = tmp_path / "edited_transcript.json"
    write_json_atomic(transcript_path, transcript)
    clip = KdenliveClipItem(
        asset_id="source",
        timeline_in_frame=0,
        source_in_frame=0,
        duration_frames=1800,
        av_group_key="cut-1",
    )
    base = BaseTimeline(
        source_video=str(source.resolve()),
        edited_duration_sec=60.0,
        profile=KdenliveProfile(
            width=1280,
            height=720,
            fps_num=30,
            fps_den=1,
        ),
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(source.resolve()),
                kind="video",
                duration_frames=1800,
                width=1280,
                height=720,
                fps_num=30,
                fps_den=1,
            )
        ],
        tracks=[
            KdenliveTrackSpec(name="A1", kind="audio", clips=[clip]),
            KdenliveTrackSpec(name="V1", kind="video", clips=[clip]),
        ],
    )
    base_path = tmp_path / "base_timeline.json"
    write_json_atomic(base_path, base)
    job = JobState(
        job_id="shorts-job",
        project_dir=str(tmp_path),
        source_video=str(source.resolve()),
        base_video="",
        base_timeline_path=str(base_path.resolve()),
        edited_transcript_path=str(transcript_path.resolve()),
        completed_stages=["cut"],
        manifests={},
    )
    job_path = tmp_path / "job_state.json"
    write_json_atomic(job_path, job)
    return job_path, transcript_path


def test_mcp_tools_registered_and_full_flow(tmp_path: Path) -> None:
    job_path, _transcript_path = _shorts_job(tmp_path)
    output = tmp_path / "out"

    async def _run() -> tuple[dict, dict, dict]:
        async with Client(mcp_server.mcp) as client:
            tools = await client.list_tools()
            assert {tool.name for tool in tools} == {
                "shorts_health",
                "shorts_suggest_hooks",
                "shorts_create",
                "shorts_locate_phrase",
                "shorts_render",
            }
            health = await client.call_tool("shorts_health", {})
            hooks = await client.call_tool(
                "shorts_suggest_hooks",
                {
                    "job_state_path": str(job_path),
                    "max_hooks": 3,
                },
            )
            created = await client.call_tool(
                "shorts_create",
                {
                    "output_dir": str(output),
                    "start_sec": 1.0,
                    "end_sec": 7.0,
                    "job_state_path": str(job_path),
                    "layout": "full_face",
                    "track_face": False,
                    "short_name": "short_01",
                },
            )
            return health.data, hooks.data, created.data

    health, hooks, created = asyncio.run(_run())
    assert health["ok"] is True
    assert health["version"] == "1.18.0"
    assert health["opencv_version"]
    assert hooks["ok"] is True
    assert hooks["hook_count"] >= 1
    assert hooks["hooks"][0]["recommended_layout"] in {
        "full_face",
        "split_screen",
    }
    assert created["ok"] is True
    assert created["layout"] == "full_face"
    assert created["tracking_method"] == "centered_fallback"
    assert "face_tracking_fallback_centered" in created["warnings"]
    assert (created["width"], created["height"]) == (1080, 1920)
    assert created["adapted_non_screen_segments_count"] == 0
    assert created["pip_segments_count"] == 0
    assert Path(created["kdenlive_path"]).is_file()
    assert Path(created["job_state_path"]).is_file()
    assert Path(created["base_timeline_path"]).is_file()
    assert Path(created["edited_transcript_path"]).is_file()
    assert not list((output).rglob("*.mp4"))
    report = validate_kdenlive_file(Path(created["kdenlive_path"]))
    assert report["ok"] is True
    assert report["video_tracks"] >= 1


def test_mcp_structured_errors(tmp_path: Path) -> None:
    job_path, _transcript_path = _shorts_job(tmp_path)

    async def _run() -> tuple[dict, dict, dict]:
        async with Client(mcp_server.mcp) as client:
            no_input = await client.call_tool(
                "shorts_create",
                {
                    "output_dir": str(tmp_path / "no-input"),
                    "start_sec": 1.0,
                    "end_sec": 5.0,
                },
            )
            no_hooks_input = await client.call_tool(
                "shorts_suggest_hooks",
                {},
            )
            bad_bounds = await client.call_tool(
                "shorts_create",
                {
                    "output_dir": str(tmp_path / "bad-bounds"),
                    "start_sec": 5.0,
                    "end_sec": 5.0,
                    "job_state_path": str(job_path),
                },
            )
            return no_input.data, no_hooks_input.data, bad_bounds.data

    no_input, no_hooks_input, bad_bounds = asyncio.run(_run())
    for payload in (no_input, no_hooks_input):
        assert payload["ok"] is False
        assert payload["error_code"] == "missing_short_input"
        assert payload["fix_hint"]
    assert bad_bounds["ok"] is False
    assert bad_bounds["error_code"] == "invalid_short_bounds"


def test_cli_health_and_suggest_subprocess(tmp_path: Path) -> None:
    job_path, _transcript_path = _shorts_job(tmp_path)
    health = subprocess.run(
        ["uv", "run", "vf-shorts", "health"],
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
    assert "opencv_version" in health_payload
    assert "melt_ok" in health_payload

    suggest = subprocess.run(
        [
            "uv",
            "run",
            "vf-shorts",
            "suggest-hooks",
            "--job-state",
            str(job_path),
            "--max-hooks",
            "3",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert suggest.returncode == 0, suggest.stderr
    suggest_payload = json.loads(suggest.stdout)
    assert suggest_payload["ok"] is True
    assert suggest_payload["hook_count"] >= 1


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
    entry = persisted["mcp"]["vf-shorts"]
    assert entry["type"] == "local"
    assert entry["enabled"] is True
    assert entry["command"][0] == "uv"
    assert entry["environment"]["PYTHONUTF8"] == "1"
    assert entry["environment"]["PYTHONIOENCODING"] == "utf-8"
    assert (target / "AGENTS.md").read_text(encoding="utf-8") == (
        original_agents
    )
    assert (target / "VF_SHORTS_GUIDE.md").is_file()
    assert summary["vf_shorts_guide"]
    assert not (target / "opencode.json").read_bytes().startswith(
        b"\xef\xbb\xbf"
    )

    global_dir = home / ".config" / "opencode"
    global_dir.mkdir(parents=True)
    with pytest.raises(
        setup_local.SetupError,
        match="global_config_forbidden",
    ):
        setup_local.run(global_dir, create=True, self_check=False)


def test_wrappers_agents_and_readme_contract() -> None:
    install_wrapper = (ROOT / "instalar_vf_shorts.bat").read_text(
        encoding="utf-8"
    )
    prepare_wrapper = (
        ROOT / "preparar_pasta_vf_shorts.bat"
    ).read_text(encoding="utf-8")
    agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    for wrapper in (install_wrapper, prepare_wrapper):
        assert "v1.18.0" in wrapper
        assert "call" in wrapper.lower()
        assert "instalar_vf_studio.bat" in wrapper.lower() or (
            "preparar_pasta_vf_studio.bat" in wrapper.lower()
        )
    assert len(agents.splitlines()) <= 60
    for tool in (
        "shorts_health",
        "shorts_suggest_hooks",
        "shorts_create",
        "shorts_render",
    ):
        assert tool in agents
        assert tool in readme
    assert "2b" in agents
    assert "MP4" in agents or "mp4" in agents
    assert "full_face" in agents and "split_screen" in agents
    assert "face" in agents.lower()
    assert "melt" in readme.lower()


def test_shorts_locate_phrase_and_guard_fix_hint(
    tmp_path: Path,
) -> None:
    job_path, _transcript_path = _shorts_job(tmp_path)
    payload = mcp_server.shorts_locate_phrase_impl(
        str(job_path), "carros"
    )
    assert payload["ok"] is True
    assert payload["count"] >= 1
    assert payload["which"] == "edited"
    missing = mcp_server.shorts_locate_phrase_impl(
        str(tmp_path / "nope.json"), "carros"
    )
    assert missing["ok"] is False
    assert "error_code" in missing
    assert "fix_hint" in missing
