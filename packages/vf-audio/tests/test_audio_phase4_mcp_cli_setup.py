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
from vf_core.mcp_protocol import decode_mcp_tool_result

from vf_audio import mcp_server, setup_local

ROOT = Path(__file__).resolve().parents[1]


def _tone_wav(
    path: Path,
    *,
    seconds: float,
    freq: int,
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
            f"sine=frequency={freq}:sample_rate=44100:duration={seconds}",
            "-ac",
            "1",
            "-ar",
            "44100",
            "-c:a",
            "pcm_s16le",
            str(path),
        ],
        timeout=120.0,
        stage="audio_mcp_test_tone",
    )
    return path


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


def _audio_job(tmp_path: Path) -> tuple[Path, Path]:
    source = tmp_path / "source.mp4"
    source.write_bytes(b"vf-audio source")
    transcript = EditedTranscript(
        source_video=str(source.resolve()),
        width=640,
        height=360,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=2.0,
        sentences=[
            _sentence(0, 0.2, 0.8, "são 3 erros graves"),
            _sentence(1, 1.2, 1.8, "atenção importante agora"),
        ],
    )
    transcript_path = tmp_path / "edited_transcript.json"
    write_json_atomic(transcript_path, transcript)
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
        profile=KdenliveProfile(
            width=640,
            height=360,
            fps_num=30,
            fps_den=1,
        ),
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
        job_id="audio-job",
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
    job_path, _transcript_path = _audio_job(tmp_path)
    media = tmp_path / "media"
    sfx_file = _tone_wav(media / "sfx" / "whoosh.wav", seconds=1.0, freq=880)
    music_file = _tone_wav(
        media / "music" / "bed.wav",
        seconds=11.0,
        freq=220,
    )
    output = tmp_path / "out"

    async def _run() -> tuple[dict, dict, dict, dict]:
        async with Client(mcp_server.mcp) as client:
            tools = await client.list_tools()
            assert {tool.name for tool in tools} == {
                "audio_health",
                "audio_suggest_cues",
                "audio_search",
                "audio_search_batch",
                "audio_apply",
                "audio_render",
                "audio_cleanup_unused",
            }
            health = await client.call_tool("audio_health", {})
            suggestions = await client.call_tool(
                "audio_suggest_cues",
                {
                    "job_state_path": str(job_path),
                    "max_sfx": 4,
                    "min_sfx_gap_sec": 0.5,
                },
            )
            search = await client.call_tool(
                "audio_search",
                {
                    "query": "whoosh",
                    "output_dir": str(output / "search"),
                    "kind": "sfx",
                    "limit": 1,
                    "local_audio_dir": str(media),
                    "providers": ["local"],
                    "source_mode": "online_only",
                },
            )
            candidate = search.data["candidates"][0]
            applied = await client.call_tool(
                "audio_apply",
                {
                    "output_dir": str(output / "apply"),
                    "job_state_path": str(job_path),
                    "music": [
                        {
                            "asset_id": "music_bed",
                            "local_path": str(music_file),
                            "title": "Cama",
                            "fade_in_sec": 0.1,
                            "fade_out_sec": 0.1,
                        }
                    ],
                    "sfx": [
                        {
                            "asset_id": "whoosh_sfx",
                            "local_path": candidate["local_path"],
                            "at_sec": 0.3,
                            "gain_db": -10.0,
                            "reason": "whoosh soft",
                        }
                    ],
                    "dialogue_mode": "track_gain",
                },
            )
            return (
                health.data,
                suggestions.data,
                search.data,
                applied.data,
            )

    health, suggestions, search, applied = asyncio.run(_run())
    assert health["ok"] is True
    assert health["version"] == "1.19.0"
    assert health["providers"]["openverse"]["configured"] is True
    assert health["providers"]["freesound"]["requires_key"] is True
    assert suggestions["ok"] is True
    assert suggestions["music_count"] == 1
    assert suggestions["sfx_count"] >= 1
    assert search["ok"] is True
    assert search["count"] == 1
    assert search["candidates"][0]["local_path"] == str(sfx_file.resolve())
    assert applied["ok"] is True
    assert applied["music_count"] == 1
    assert applied["sfx_count"] == 1
    assert applied["approved_count"] == 2
    assert applied["dialogue_mode_used"] == "track_gain"
    assert Path(applied["kdenlive_path"]).is_file()
    assert Path(applied["manifest_path"]).is_file()
    assert Path(applied["review_html_path"]).is_file()
    assert not list((output / "apply").rglob("*.mp4"))
    report = validate_kdenlive_file(Path(applied["kdenlive_path"]))
    assert report["ok"] is True
    assert report["audio_tracks"] >= 3
    manifest = read_json_model(
        Path(applied["manifest_path"]),
        StageManifest,
    )
    assert manifest.stage == "audio"
    assert {asset.kind for asset in manifest.assets} == {"music", "sfx"}


def test_mcp_structured_errors(tmp_path: Path) -> None:
    job_path, _transcript_path = _audio_job(tmp_path)
    tone = _tone_wav(tmp_path / "tone.wav", seconds=1.0, freq=440)

    async def _run() -> tuple[dict, dict, dict]:
        async with Client(mcp_server.mcp) as client:
            no_input = await client.call_tool(
                "audio_apply",
                {
                    "output_dir": str(tmp_path / "no-input"),
                    "music": [
                        {
                            "asset_id": "music_bed",
                            "local_path": str(tone),
                        }
                    ],
                },
                raise_on_error=False,
            )
            empty = await client.call_tool(
                "audio_apply",
                {
                    "output_dir": str(tmp_path / "empty"),
                    "job_state_path": str(job_path),
                    "music": [],
                    "sfx": [],
                    "normalize_dialogue": False,
                },
                raise_on_error=False,
            )
            empty_query = await client.call_tool(
                "audio_search",
                {
                    "query": "  ",
                    "output_dir": str(tmp_path / "search"),
                    "kind": "sfx",
                    "providers": ["local"],
                },
                raise_on_error=False,
            )
            for result in (no_input, empty, empty_query):
                assert result.is_error is True
            return (
                decode_mcp_tool_result(no_input),
                decode_mcp_tool_result(empty),
                decode_mcp_tool_result(empty_query),
            )

    no_input, empty, empty_query = asyncio.run(_run())
    assert no_input["code"] == "missing_audio_input"
    assert no_input["details"]["fix_hint"]
    assert empty["code"] == "empty_audio_plan"
    assert empty_query["code"] == "missing_audio_query"


def test_cli_health_and_suggest_subprocess(tmp_path: Path) -> None:
    job_path, _transcript_path = _audio_job(tmp_path)
    health = subprocess.run(
        ["uv", "run", "vf-audio", "health"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert health.returncode == 0, health.stderr
    health_payload = json.loads(health.stdout)
    assert health_payload["ok"] is True
    assert health_payload["version"] == "1.19.0"
    assert "providers" in health_payload
    assert "melt_ok" in health_payload

    suggest = subprocess.run(
        [
            "uv",
            "run",
            "vf-audio",
            "suggest-cues",
            "--job-state",
            str(job_path),
            "--max-sfx",
            "4",
            "--min-gap",
            "0.5",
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
    assert suggest_payload["music_count"] == 1
    assert suggest_payload["sfx_count"] >= 1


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
    entry = persisted["mcp"]["vf-audio"]
    assert entry["type"] == "local"
    assert entry["enabled"] is True
    assert entry["command"][0] == "uv"
    assert entry["environment"]["PYTHONUTF8"] == "1"
    assert entry["environment"]["PYTHONIOENCODING"] == "utf-8"
    assert (target / "AGENTS.md").read_text(encoding="utf-8") == (original_agents)
    assert (target / "VF_AUDIO_GUIDE.md").is_file()
    assert summary["vf_audio_guide"]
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
        "audio_health",
        "audio_suggest_cues",
        "audio_search",
        "audio_apply",
        "audio_render",
    ):
        assert tool in agents
        assert tool in readme
    assert "2b" in agents
    assert "MP4" in agents or "mp4" in agents
    assert "review_audio.html" in agents
    assert "ducking" in agents.lower()
    assert "-16 LUFS" in agents
    assert "openverse" in agents and "wikimedia" in agents
    assert "FREESOUND_API_KEY" in agents
    assert "JAMENDO_CLIENT_ID" in agents
    assert "keyless" in readme.lower()
    assert "FREESOUND_API_KEY" in readme
    assert "JAMENDO_CLIENT_ID" in readme


def test_mcp_candidate_not_found_error_code(tmp_path: Path) -> None:
    job_path, _transcript_path = _audio_job(tmp_path)

    async def _run() -> dict:
        async with Client(mcp_server.mcp) as client:
            applied = await client.call_tool(
                "audio_apply",
                {
                    "output_dir": str(tmp_path / "candidate-missing"),
                    "job_state_path": str(job_path),
                    "sfx": [
                        {
                            "asset_id": "whoosh_sfx",
                            "candidate_id": "sfx-nao-existe",
                            "at_sec": 0.3,
                        }
                    ],
                    "normalize_dialogue": False,
                },
                raise_on_error=False,
            )
            assert applied.is_error is True
            return decode_mcp_tool_result(applied)

    payload = asyncio.run(_run())
    assert payload["code"] == "audio_candidate_not_found"
    assert payload["details"]["fix_hint"]


def test_health_capability_summary_keyless(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for key in ("FREESOUND_API_KEY", "JAMENDO_CLIENT_ID", "COVERR_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    payload = mcp_server.audio_health_impl("")
    summary = payload["capability_summary"]
    assert summary["keyed_providers"] == []
    assert summary["degraded_keyless"] is True
    assert "FREESOUND" in summary["hint"]
    monkeypatch.setenv("FREESOUND_API_KEY", "test-key")
    payload = mcp_server.audio_health_impl("")
    assert payload["capability_summary"]["keyed_providers"] == ["freesound"]
    assert payload["capability_summary"]["degraded_keyless"] is False


def test_search_inherits_profile_min_duration_and_local_dir(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_core.profiles import ChannelProfile

    captured: dict[str, object] = {}
    profile = ChannelProfile(
        name="custom",
        music_min_duration_sec=42.0,
        local_music_dir=str(tmp_path / "music_local"),
        local_sfx_dir=str(tmp_path / "sfx_local"),
    )
    monkeypatch.setattr(
        mcp_server,
        "resolve_job_profile",
        lambda _src=None: profile,
    )

    def fake_search(_query, _out, **kwargs):
        captured.update(kwargs)
        return [], []

    monkeypatch.setattr(mcp_server, "search_audio", fake_search)
    job_path = tmp_path / "job_state.json"
    job_path.write_text("{}", encoding="utf-8")
    payload = mcp_server.audio_search_impl(
        "ambient",
        str(tmp_path / "out"),
        kind="music",
        job_state_path=str(job_path),
        source_mode="online_only",
    )
    assert payload["ok"] is True
    assert captured["min_duration_sec"] == 42.0
    assert captured["local_audio_dir"] == str(tmp_path / "music_local")


def test_find_captions_plan_dados_legendas(tmp_path: Path) -> None:
    from vf_core.contracts import JobState as _JobState

    from vf_audio.mcp_server import _find_captions_plan

    work = tmp_path / "proj"
    legendas = work / "_dados" / "legendas"
    legendas.mkdir(parents=True)
    job = _JobState(
        job_id="audio-job",
        project_dir=str(work),
        source_video="/tmp/source.mp4",
        manifests={},
    )
    job_path = work / "_dados" / "state" / "job_state.json"
    job_path.parent.mkdir(parents=True, exist_ok=True)
    job_path.write_text("{}", encoding="utf-8")

    (legendas / "captions_plan.json").write_text("{}", encoding="utf-8")
    assert _find_captions_plan(job, job_path) == (legendas / "captions_plan.json")

    (legendas / "captions_plan.json").unlink()
    (legendas / "caption_plan.json").write_text("{}", encoding="utf-8")
    assert _find_captions_plan(job, job_path) == (legendas / "caption_plan.json")


def test_audio_search_batch_mcp_and_cli(tmp_path: Path) -> None:
    media = tmp_path / "media"
    music_file = _tone_wav(media / "music" / "bed.wav", seconds=11.0, freq=220)
    whoosh_file = _tone_wav(media / "sfx" / "whoosh.wav", seconds=1.0, freq=880)
    queries = [
        {"query": "bed", "kind": "music", "limit": 1},
        {"query": "whoosh", "kind": "sfx", "limit": 1},
    ]
    output = tmp_path / "mcp batch out"
    payload = mcp_server.audio_search_batch_impl(
        queries=queries,
        output_dir=str(output),
        local_audio_dir=str(media),
        providers=["local"],
        min_duration_sec=10.0,
        use_cache=False,
        max_workers=2,
        source_mode="online_only",
    )
    assert payload["ok"] is True
    assert payload["query_count"] == 2
    assert [entry["kind"] for entry in payload["results"]] == [
        "music",
        "sfx",
    ]
    assert payload["results"][0]["candidates"][0]["local_path"] == str(music_file.resolve())
    assert payload["results"][1]["candidates"][0]["local_path"] == str(whoosh_file.resolve())
    catalog_path = output / "audio_catalog.json"
    assert catalog_path.is_file()
    assert payload["catalog_path"] == str(catalog_path.resolve())
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    assert len(catalog) == 2

    queries_file = tmp_path / "queries.json"
    queries_file.write_text(json.dumps(queries), encoding="utf-8")
    cli_output = tmp_path / "cli batch out"
    completed = subprocess.run(
        [
            "uv",
            "run",
            "vf-audio",
            "search-batch",
            "--queries-file",
            str(queries_file),
            "--output-dir",
            str(cli_output),
            "--local-audio-dir",
            str(media),
            "--providers",
            "local",
            "--min-duration",
            "10",
            "--no-cache",
            "--source-mode",
            "online_only",
            "--max-workers",
            "2",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    cli_payload = json.loads(completed.stdout)
    assert cli_payload["ok"] is True
    assert cli_payload["query_count"] == 2
    assert (cli_output / "audio_catalog.json").is_file()



def test_audio_search_batch_inherits_profile_dirs_per_kind(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_core.profiles import ChannelProfile

    profile = ChannelProfile(
        name="custom-batch",
        music_min_duration_sec=42.0,
        local_music_dir=str(tmp_path / "music_local"),
        local_sfx_dir=str(tmp_path / "sfx_local"),
    )
    monkeypatch.setattr(
        mcp_server,
        "resolve_job_profile",
        lambda _src=None: profile,
    )
    captured: dict[str, object] = {}

    def fake_batch(queries, output_dir, **kwargs):
        captured["queries"] = queries
        captured["kwargs"] = kwargs
        _ = output_dir
        return [], []

    monkeypatch.setattr(mcp_server, "search_audio_batch", fake_batch)
    job_path = tmp_path / "_dados" / "state" / "job_state.json"
    job_path.parent.mkdir(parents=True)
    job_path.write_text("{}", encoding="utf-8")
    payload = mcp_server.audio_search_batch_impl(
        queries=[
            {"query": "bed", "kind": "music"},
            {"query": "whoosh", "kind": "sfx"},
        ],
        output_dir=str(tmp_path / "out"),
        kind="music",
        job_state_path=str(job_path),
        source_mode="online_only",
    )

    assert payload["ok"] is True
    forwarded = captured["queries"]
    assert isinstance(forwarded, list)
    assert forwarded[0]["local_audio_dir"] == profile.local_music_dir
    assert forwarded[1]["local_audio_dir"] == profile.local_sfx_dir
    assert forwarded[0]["min_duration_sec"] == 42.0
    assert forwarded[1].get("min_duration_sec") is None


def test_load_transcript_v2_state_falls_back_to_project_dir(
    tmp_path: Path,
) -> None:
    project = tmp_path / "v2_project"
    state = project / "_dados" / "state"
    state.mkdir(parents=True)
    transcript_dir = project / "assets" / "transcripts"
    transcript_dir.mkdir(parents=True)
    video = project / "source.mp4"
    video.write_bytes(b"video")
    transcript = EditedTranscript(
        source_video=str(video.resolve()),
        width=640,
        height=360,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=2.0,
        sentences=[_sentence(0, 0.0, 1.0, "ola mundo")],
    )
    transcript_path = transcript_dir / "edited_transcript.json"
    write_json_atomic(transcript_path, transcript)
    job = JobState(
        job_id="v2-audio-job",
        project_dir=str(project.resolve()),
        source_video=str(video.resolve()),
        edited_transcript_path="assets/transcripts/edited_transcript.json",
    )
    job_path = state / "job_state.json"
    write_json_atomic(job_path, job)

    loaded, loaded_job, loaded_path = mcp_server._load_transcript(
        str(job_path),
        "",
        "",
    )

    assert loaded.sentences[0].text == "ola mundo"
    assert loaded_job is not None
    assert loaded_job.job_id == "v2-audio-job"
    assert loaded_path == job_path
