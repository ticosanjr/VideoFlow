from __future__ import annotations

import asyncio
import json
import subprocess
from pathlib import Path

import pytest
from fastmcp import Client
from PIL import Image
from vf_core.contracts import (
    EditedSentence,
    EditedTranscript,
    EditedWord,
    JobState,
    StageManifest,
    read_json_model,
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
from vf_core.mcp_protocol import decode_mcp_tool_result

from vf_broll import mcp_server, setup_local

ROOT = Path(__file__).resolve().parents[1]


def _broll_job(tmp_path: Path) -> tuple[Path, Path]:
    source = tmp_path / "source.mp4"
    source.write_bytes(b"vf-broll source")
    transcript = EditedTranscript(
        source_video=str(source.resolve()),
        width=640,
        height=360,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=20.0,
        sentences=[
            EditedSentence(
                id=0,
                edited_start_sec=3.0,
                edited_end_sec=6.0,
                source_start_sec=3.0,
                source_end_sec=6.0,
                text="cidade à noite com 3 carros",
                words=[
                    EditedWord(
                        word=word,
                        edited_start_sec=3.0 + index * 0.75,
                        edited_end_sec=3.0 + (index + 1) * 0.75,
                        source_start_sec=3.0 + index * 0.75,
                        source_end_sec=3.0 + (index + 1) * 0.75,
                    )
                    for index, word in enumerate("cidade à noite com 3 carros".split())
                ],
            ),
            EditedSentence(
                id=1,
                edited_start_sec=8.0,
                edited_end_sec=11.0,
                source_start_sec=8.0,
                source_end_sec=11.0,
                text="o projeto segue em linha reta",
                words=[
                    EditedWord(
                        word=word,
                        edited_start_sec=8.0 + index * 0.75,
                        edited_end_sec=8.0 + (index + 1) * 0.75,
                        source_start_sec=8.0 + index * 0.75,
                        source_end_sec=8.0 + (index + 1) * 0.75,
                    )
                    for index, word in enumerate("o projeto segue em linha reta".split())
                ],
            ),
        ],
    )
    transcript_path = tmp_path / "edited_transcript.json"
    write_json_atomic(transcript_path, transcript)
    profile = KdenliveProfile(
        width=640,
        height=360,
        fps_num=30,
        fps_den=1,
    )
    clip = KdenliveClipItem(
        asset_id="source",
        timeline_in_frame=0,
        source_in_frame=0,
        duration_frames=60,
        av_group_key="cut-1",
    )
    base = BaseTimeline(
        source_video=str(source.resolve()),
        edited_duration_sec=2.0,
        profile=profile,
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(source.resolve()),
                kind="video",
                duration_frames=60,
                width=640,
                height=360,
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
        job_id="broll-job",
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


def _write_png(path: Path) -> Path:
    from PIL import ImageDraw

    image = Image.new("RGB", (800, 600), (180, 40, 40))
    draw = ImageDraw.Draw(image)
    for y in range(0, 600, 32):
        for x in range(0, 800, 32):
            if (x // 32 + y // 32) % 2 == 0:
                draw.rectangle((x, y, x + 15, y + 15), fill=(145, 25, 25))
    image.save(path, format="PNG")
    return path


def test_mcp_tools_registered_and_full_flow(tmp_path: Path) -> None:
    job_path, _transcript_path = _broll_job(tmp_path)
    media = tmp_path / "media"
    media.mkdir()
    _write_png(media / "cidade.png")
    output = tmp_path / "out"

    async def _run() -> tuple[dict, dict, dict, dict]:
        async with Client(mcp_server.mcp) as client:
            tools = await client.list_tools()
            assert {tool.name for tool in tools} == {
                "broll_health",
                "broll_suggest_slots",
                "broll_locate_phrase",
                "broll_search",
                "broll_search_batch",
                "broll_apply",
                "broll_apply_review",
                "broll_render",
                "broll_cleanup_unused",
            }
            health = await client.call_tool("broll_health", {})
            slots = await client.call_tool(
                "broll_suggest_slots",
                {
                    "job_state_path": str(job_path),
                    "max_slots": 2,
                    "min_gap_sec": 1.0,
                },
            )
            search = await client.call_tool(
                "broll_search",
                {
                    "query": "cidade",
                    "output_dir": str(output / "search"),
                    "kind": "image",
                    "orientation": "landscape",
                    "limit": 1,
                    "local_media_dir": str(media),
                    "providers": ["local"],
                    "source_mode": "online_only",
                },
            )
            candidate = search.data["candidates"][0]
            applied = await client.call_tool(
                "broll_apply",
                {
                    "output_dir": str(output / "apply"),
                    "job_state_path": str(job_path),
                    "items": [
                        {
                            "asset_id": "broll_cidade",
                            "local_path": candidate["local_path"],
                            "kind": "image",
                            "start_sec": 0.3,
                            "end_sec": 1.3,
                            "motion": "pan_left",
                            "spoken_context": "cidade à noite",
                            "title": "Cidade",
                            "provider": "local",
                            "license": "local",
                        }
                    ],
                },
            )
            return (
                health.data,
                slots.data,
                search.data,
                applied.data,
            )

    health, slots, search, applied = asyncio.run(_run())
    assert health["ok"] is True
    assert health["version"] == "1.20.0"
    assert health["providers"]["openverse"]["configured"] is True
    assert health["providers"]["wikimedia"]["configured"] is True
    assert slots["ok"] is True
    assert slots["slot_count"] == len(slots["slots"])
    assert slots["slot_count"] >= 1
    assert slots["slots"][0]["suggested_queries"]
    assert search["ok"] is True
    assert search["count"] == 1
    assert search["candidates"][0]["provider"] == "local"
    assert Path(search["candidates"][0]["local_path"]).is_file()
    assert applied["ok"] is True
    assert applied["placement_count"] == 1
    assert applied["approved_count"] == 1
    assert Path(applied["kdenlive_path"]).is_file()
    assert Path(applied["manifest_path"]).is_file()
    assert Path(applied["review_html_path"]).is_file()
    assert not list((output / "apply").rglob("*.mp4"))
    report = validate_kdenlive_file(Path(applied["kdenlive_path"]))
    assert report["ok"] is True
    assert report["video_tracks"] >= 2
    manifest = read_json_model(
        Path(applied["manifest_path"]),
        StageManifest,
    )
    assert manifest.stage == "broll"
    assert len(manifest.assets) == 1


def test_mcp_structured_errors(tmp_path: Path) -> None:
    job_path, _transcript_path = _broll_job(tmp_path)
    image = _write_png(tmp_path / "ok.png")
    missing = tmp_path / "missing.png"

    async def _run() -> tuple[dict, dict, dict]:
        async with Client(mcp_server.mcp) as client:
            no_input = await client.call_tool(
                "broll_apply",
                {
                    "output_dir": str(tmp_path / "no-input"),
                    "items": [
                        {
                            "asset_id": "x",
                            "local_path": str(image),
                            "kind": "image",
                            "start_sec": 0.1,
                            "end_sec": 0.9,
                        }
                    ],
                },
                raise_on_error=False,
            )
            missing_asset = await client.call_tool(
                "broll_apply",
                {
                    "output_dir": str(tmp_path / "missing"),
                    "job_state_path": str(job_path),
                    "items": [
                        {
                            "asset_id": "x",
                            "local_path": str(missing),
                            "kind": "image",
                            "start_sec": 0.1,
                            "end_sec": 0.9,
                        }
                    ],
                },
                raise_on_error=False,
            )
            empty_query = await client.call_tool(
                "broll_search",
                {
                    "query": "  ",
                    "output_dir": str(tmp_path / "search"),
                    "providers": ["local"],
                },
                raise_on_error=False,
            )
            for result in (no_input, missing_asset, empty_query):
                assert result.is_error is True
            return (
                decode_mcp_tool_result(no_input),
                decode_mcp_tool_result(missing_asset),
                decode_mcp_tool_result(empty_query),
            )

    no_input, missing_asset, empty_query = asyncio.run(_run())
    assert no_input["code"] == "missing_broll_input"
    assert no_input["details"]["fix_hint"]
    assert missing_asset["code"] == "broll_asset_missing"
    assert empty_query["code"] == "missing_broll_query"


def test_cli_health_subprocess() -> None:
    result = subprocess.run(
        ["uv", "run", "vf-broll", "health"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    assert payload["version"] == "1.20.0"
    assert "providers" in payload
    assert "melt_ok" in payload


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
    persisted = json.loads((target / "opencode.json").read_text(encoding="utf-8-sig"))
    assert "vf-cut" in persisted["mcp"]
    entry = persisted["mcp"]["vf-broll"]
    assert entry["type"] == "local"
    assert entry["enabled"] is True
    assert entry["command"][0] == "uv"
    assert entry["environment"]["PYTHONUTF8"] == "1"
    assert entry["environment"]["PYTHONIOENCODING"] == "utf-8"
    assert (target / "AGENTS.md").read_text(encoding="utf-8") == (original_agents)
    assert (target / "VF_BROLL_GUIDE.md").is_file()
    assert summary["vf_broll_guide"]
    assert not (target / "opencode.json").read_bytes().startswith(b"\xef\xbb\xbf")

    global_dir = home / ".config" / "opencode"
    global_dir.mkdir(parents=True)
    with pytest.raises(
        setup_local.SetupError,
        match="global_config_forbidden",
    ):
        setup_local.run(global_dir, create=True, self_check=False)


def test_wrappers_agents_and_readme_contract() -> None:
    agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert len(agents.splitlines()) <= 60
    for tool in (
        "broll_health",
        "broll_suggest_slots",
        "broll_search",
        "broll_apply",
        "broll_render",
        "broll_cleanup_unused",
    ):
        assert tool in agents
        assert tool in readme
    assert "2b" in agents
    assert "MP4" in agents or "mp4" in agents
    assert "review.html" in agents
    assert "qtblend" in agents or "Ken Burns" in agents
    assert "openverse" in agents and "wikimedia" in agents
    assert "PEXELS_API_KEY" in agents
    assert "PIXABAY_API_KEY" in agents
    assert "keyless" in readme.lower()
    assert "openverse" in readme and "wikimedia" in readme


def test_health_capability_summary_keyless_degradation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for key in (
        "PEXELS_API_KEY",
        "PIXABAY_API_KEY",
        "UNSPLASH_ACCESS_KEY",
        "COVERR_API_KEY",
    ):
        monkeypatch.delenv(key, raising=False)
    payload = mcp_server.broll_health_impl("")
    summary = payload["capability_summary"]
    assert summary["video_keyed_providers"] == []
    assert summary["video_degraded_keyless"] is True
    assert "PEXELS" in summary["hint"]
    monkeypatch.setenv("PEXELS_API_KEY", "test-key")
    payload = mcp_server.broll_health_impl("")
    summary = payload["capability_summary"]
    assert summary["video_keyed_providers"] == ["pexels"]
    assert summary["video_degraded_keyless"] is False


def test_broll_locate_phrase_impl(tmp_path: Path) -> None:
    job_path, _transcript_path = _broll_job(tmp_path)
    payload = mcp_server.broll_locate_phrase_impl(str(job_path), "carros", max_matches=3)
    assert payload["ok"] is True
    assert payload["count"] >= 1
    assert payload["matches"][0]["start_sec"] == pytest.approx(6.75)


def test_suggest_slots_inherits_profile_durations(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_core.profiles import ChannelProfile

    job_path, _transcript_path = _broll_job(tmp_path)
    profile = ChannelProfile(
        name="custom",
        broll_min_duration_sec=9.0,
        broll_max_duration_sec=10.0,
    )
    monkeypatch.setattr(mcp_server, "resolve_job_profile", lambda _src=None: profile)
    payload = mcp_server.broll_suggest_slots_impl(
        job_state_path=str(job_path),
    )
    assert payload["ok"] is True
    durations = [slot["end_sec"] - slot["start_sec"] for slot in payload["slots"]]
    assert durations
    # Profile bounds (9-10 s) exceed the old 5.5 s ceiling.
    assert max(durations) > 5.5


def test_search_impl_inherits_profile_local_dir(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_core.profiles import ChannelProfile

    captured: dict[str, object] = {}
    profile = ChannelProfile(name="custom", local_broll_dir=str(tmp_path / "approved"))
    monkeypatch.setattr(mcp_server, "resolve_job_profile", lambda _src=None: profile)

    def fake_search(_query, _out, **kwargs):
        captured.update(kwargs)
        return [], []

    monkeypatch.setattr(mcp_server, "search_broll", fake_search)
    payload = mcp_server.broll_search_impl(
        "cidade",
        str(tmp_path / "out"),
        job_state_path=str(tmp_path / "job_state.json"),
        source_mode="online_only",
    )
    assert payload["ok"] is True
    assert captured["approved_dir"] == str(tmp_path / "approved")
