from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest
from fastmcp import Client
from pydantic import ValidationError
from vf_core.contracts import (
    AssetEntry,
    AudioEnvelope,
    EditedTranscript,
    JobState,
    StageManifest,
)

from vf_audio import cli, ducking, mcp_server
from vf_audio.cues import (
    _captions_plan_anchors,
    _v3_suppression_windows,
    suggest_audio_cues,
)
from vf_audio.ducking import (
    build_audio_envelope_from_wav,
    build_ducking_keyframes,
    build_looped_music_segments,
    build_multi_track_music_segments,
)
from vf_audio.models import (
    AudioApplyResult,
    AudioCandidate,
    AudioCueSuggestion,
    MusicPlacement,
    SfxPlacement,
)


def _transcript(duration: float) -> EditedTranscript:
    return EditedTranscript(
        source_video="/tmp/source.mp4",
        width=640,
        height=360,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=duration,
        sentences=[],
    )


def test_ducking_same_frame_collision_prefers_attenuation() -> None:
    for points in (
        [(0.0, -18.0), (0.0001, -28.0)],
        [(0.0001, -28.0), (0.0, -18.0)],
    ):
        keyframes = ducking._sanitize_ducking_keyframes(
            points,
            duration_frames=30,
            fps=30.0,
            base_gain_db=-18.0,
            close_last=False,
        )
        assert keyframes[0] == {"frame_offset": 0, "db": -28.0}

    keyframes = build_ducking_keyframes(
        0.0,
        10.0,
        [(0.3, 5.0)],
        fps_num=1,
        fps_den=1,
        base_gain_db=-18.0,
        duck_gain_db=-28.0,
    )
    assert keyframes[0] == {"frame_offset": 0, "db": -28.0}


def test_ducking_tight_adaptive_no_ramp_collision() -> None:
    # Clip at 10..16 s: 0.50 s low-energy prefix right before speech,
    # so the breathing window overlaps the main down-ramp [0.32, 0.50].
    bins = [-60.0] * 1050 + [-20.0] * 550
    envelope = AudioEnvelope(noise_floor_db=-55.0, rms_db_10ms=bins)
    keyframes = build_ducking_keyframes(
        10.0,
        6.0,
        [(10.5, 16.0)],
        fps_num=30,
        fps_den=1,
        base_gain_db=-18.0,
        duck_gain_db=-28.0,
        ducking_mode="tight_adaptive",
        audio_envelope=envelope,
    )
    assert keyframes
    dbs = [float(item["db"]) for item in keyframes]  # type: ignore[arg-type]
    assert -23.5 not in dbs
    for previous, current in zip(keyframes, keyframes[1:], strict=False):
        frame_gap = int(current["frame_offset"]) - int(previous["frame_offset"])  # type: ignore[arg-type]
        assert frame_gap > 0
        if frame_gap <= 1:
            assert abs(
                float(current["db"]) - float(previous["db"])  # type: ignore[arg-type]
            ) <= 3.0 + 1e-9


def test_ducking_rejects_invalid_and_nonfinite_params(tmp_path: Path) -> None:
    for hop_ms in (0, -10):
        with pytest.raises(ValueError, match="invalid_hop_ms"):
            build_audio_envelope_from_wav(
                tmp_path / "missing.wav",
                hop_ms=hop_ms,
            )

    invalid_cases = (
        {"clip_timeline_start_sec": float("nan")},
        {"clip_duration_sec": float("inf")},
        {"base_gain_db": float("nan")},
        {"duck_gain_db": float("-inf")},
        {"ramp_down_sec": float("nan")},
        {"ramp_up_sec": float("inf")},
        {"ramp_down_sec": -0.1},
        {"ramp_up_sec": -0.5},
    )
    for override in invalid_cases:
        kwargs = {
            "clip_timeline_start_sec": 0.0,
            "clip_duration_sec": 10.0,
            "speech_intervals": [(1.0, 2.0)],
            "fps_num": 30,
            "fps_den": 1,
            **override,
        }
        with pytest.raises(ValueError, match="invalid_ducking_params"):
            build_ducking_keyframes(**kwargs)

    with pytest.raises(ValueError, match="duck_gain_db_must_not_exceed_base_gain_db"):
        build_ducking_keyframes(
            0.0,
            10.0,
            [(1.0, 2.0)],
            fps_num=30,
            fps_den=1,
            base_gain_db=-24.0,
            duck_gain_db=-18.0,
        )

    for durations in (
        [0.2, 60.0],
        [0.1, 60.0],
        [float("nan"), 60.0],
        [float("inf"), 60.0],
    ):
        with pytest.raises(ValueError, match="audio_track_too_short"):
            build_multi_track_music_segments(durations, 0.0, 30.0)
    with pytest.raises(ValueError, match="audio_track_too_short"):
        build_looped_music_segments(0.0, 10.0, float("nan"))


def test_models_reject_nan_and_bad_peak_offset_alias() -> None:
    with pytest.raises(ValidationError):
        AudioCueSuggestion(
            start_sec=0.0,
            end_sec=1.0,
            kind="sfx",
            suggested_queries=["whoosh"],
            score=float("nan"),
        )
    with pytest.raises(ValidationError):
        AudioCandidate(
            candidate_id="nan-candidate",
            kind="sfx",
            provider="local",
            license_safe=True,
            duration_sec=float("inf"),
        )
    with pytest.raises(ValidationError):
        AudioApplyResult(measured_lufs=float("nan"))
    with pytest.raises(ValidationError):
        MusicPlacement(
            asset_id="nan-music",
            local_path="/tmp/music.wav",
            base_gain_db=float("-inf"),
        )

    for bad_peak in ("abc", float("nan"), float("inf")):
        with pytest.raises(ValidationError):
            SfxPlacement(
                asset_id="bad-peak",
                local_path="/tmp/sfx.wav",
                at_sec=0.0,
                peak_offset_sec=bad_peak,
            )
    for bad_time in ("abc", float("nan"), float("inf")):
        with pytest.raises(ValidationError):
            SfxPlacement(
                asset_id="bad-start",
                local_path="/tmp/sfx.wav",
                at_sec=bad_time,
            )
        with pytest.raises(ValidationError):
            SfxPlacement(
                asset_id="bad-end",
                local_path="/tmp/sfx.wav",
                at_sec=1.0,
                end_sec=bad_time,
            )
    valid = SfxPlacement(
        asset_id="valid-peak",
        local_path="/tmp/sfx.wav",
        at_sec=1.0,
        peak_offset_sec="0.25",
    )
    assert valid.peak_frame_ms == 250


def test_mcp_and_cli_reject_invalid_polish_and_ducking_mode(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    for flag in ("--voice-polish", "--ducking-mode"):
        with pytest.raises(SystemExit) as exc_info:
            cli.main(
                [
                    "apply",
                    "--output-dir",
                    str(tmp_path / "cli-out"),
                    flag,
                    "turbo",
                ]
            )
        assert exc_info.value.code == 2
        assert "invalid choice" in capsys.readouterr().err

    direct = mcp_server.audio_apply_impl(
        output_dir=str(tmp_path / "direct-out"),
        voice_polish="turbo",
    )
    assert direct["ok"] is False
    assert direct["error_code"] == "validation_error"
    direct_ducking = mcp_server.audio_apply_impl(
        output_dir=str(tmp_path / "direct-out"),
        ducking_mode="turbo",
    )
    assert direct_ducking["ok"] is False
    assert direct_ducking["error_code"] == "validation_error"

    async def _call_invalid_polish():
        async with Client(mcp_server.mcp) as client:
            return await client.call_tool(
                "audio_apply",
                {
                    "output_dir": str(tmp_path / "mcp-out"),
                    "voice_polish": "turbo",
                },
                raise_on_error=False,
            )

    result = asyncio.run(_call_invalid_polish())
    assert result.is_error is True


def test_mcp_and_cues_reject_out_of_range_numeric_inputs(
    tmp_path: Path,
) -> None:
    transcript = _transcript(30.0)
    for bad_gap in (float("inf"), float("nan"), -0.1):
        with pytest.raises(ValueError, match="invalid_min_gap"):
            suggest_audio_cues(transcript, min_sfx_gap_sec=bad_gap)
    nan_transcript = transcript.model_copy(
        update={"edited_duration_sec": float("nan")}
    )
    inf_transcript = transcript.model_copy(
        update={"edited_duration_sec": float("inf")}
    )
    assert suggest_audio_cues(nan_transcript) == []
    assert suggest_audio_cues(inf_transcript) == []
    assert suggest_audio_cues(_transcript(0.0)) == []

    output = tmp_path / "out"
    search_invalid = (
        {"min_score": 1.5},
        {"min_score": -0.1},
        {"min_score": float("nan")},
        {"cooldown_window": -1},
        {"limit": -1},
        {"min_duration_sec": float("nan")},
        {"max_duration_sec": float("inf")},
    )
    for override in search_invalid:
        payload = mcp_server.audio_search_impl(
            query="whoosh",
            output_dir=str(output),
            kind="sfx",
            source_mode="online_only",
            providers=["local"],
            **override,
        )
        assert payload["ok"] is False
        assert payload["error_code"] == "validation_error"

    batch_invalid = (
        {"limit": -1},
        {"min_score": 1.5},
        {"cooldown_window": -1},
        {"max_workers": 0},
        {"min_duration_sec": float("nan")},
        {"max_duration_sec": float("inf")},
    )
    for override in batch_invalid:
        payload = mcp_server.audio_search_batch_impl(
            queries=["whoosh"],
            output_dir=str(output),
            kind="sfx",
            source_mode="online_only",
            providers=["local"],
            **override,
        )
        assert payload["ok"] is False
        assert payload["error_code"] == "validation_error"
    bad_entry = mcp_server.audio_search_batch_impl(
        queries=[{"query": "whoosh", "min_duration_sec": float("nan")}],
        output_dir=str(output),
        kind="sfx",
        source_mode="online_only",
        providers=["local"],
    )
    assert bad_entry["ok"] is False
    assert bad_entry["error_code"] == "validation_error"


def test_cues_limits_and_ignores_malformed_visual_timestamps(
    tmp_path: Path,
) -> None:
    cues = suggest_audio_cues(
        _transcript(4000.0),
        max_sfx=500,
        min_sfx_gap_sec=0.0,
    )
    sfx_cues = [cue for cue in cues if cue.kind == "sfx"]
    assert len(sfx_cues) == 200

    valid_asset = AssetEntry(
        asset_id="motion-valid",
        stage="motion",
        kind="video",
        path="/tmp/motion.webm",
        start_sec=10.0,
        end_sec=15.0,
        duration_sec=5.0,
        z_hint=20,
        approved=True,
    )
    bad_range = valid_asset.model_copy(
        update={"start_sec": 20.0, "end_sec": 15.0}
    )
    bad_nan = valid_asset.model_copy(
        update={"start_sec": float("nan"), "end_sec": 15.0}
    )
    manifest = StageManifest(
        stage="motion",
        base_video="/tmp/source.mp4",
        assets=[valid_asset],
        created_at_utc="2026-01-01T00:00:00Z",
    ).model_copy(update={"assets": [bad_range, bad_nan, valid_asset]})
    assert _v3_suppression_windows(manifest) == [(10.0, 15.0)]

    plan_path = tmp_path / "captions_plan.json"
    plan_path.write_text(
        json.dumps(
            {
                "selected_moments": [
                    {"start_sec": float("nan"), "is_hook": True},
                    {"start_sec": 5.0, "end_sec": 5.0, "is_hook": True},
                    {"start_sec": 7.0, "end_sec": 9.0, "is_hook": True},
                ],
                "chunks": [],
            }
        ),
        encoding="utf-8",
    )
    anchors = _captions_plan_anchors(plan_path)
    assert [anchor[0] for anchor in anchors] == [7.0]


def test_optional_json_loads_warn_structured_and_skip(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    bad_base = tmp_path / "base_timeline.json"
    bad_base.write_text("{not json", encoding="utf-8")
    bad_manifest = tmp_path / "broll.json"
    bad_manifest.write_text("{not json", encoding="utf-8")
    job = JobState(
        job_id="warn-job",
        project_dir=str(tmp_path),
        source_video=str(tmp_path / "source.mp4"),
        base_video="",
        base_timeline_path=str(bad_base),
        edited_transcript_path="",
        completed_stages=[],
        manifests={"broll": str(bad_manifest)},
    )
    job_path = tmp_path / "job_state.json"

    assert mcp_server._load_base_timeline(job, job_path, "") is None
    base_warning = json.loads(capsys.readouterr().err.strip().splitlines()[-1])
    assert base_warning["warning"] == "base_timeline_load_failed"
    assert base_warning["path"] == str(bad_base)

    assert mcp_server._load_manifest(job, job_path, "broll") is None
    manifest_warning = json.loads(capsys.readouterr().err.strip().splitlines()[-1])
    assert manifest_warning["warning"] == "manifest_load_failed"
    assert manifest_warning["stage"] == "broll"
    assert manifest_warning["path"] == str(bad_manifest)

    missing_job = job.model_copy(
        update={
            "base_timeline_path": str(tmp_path / "missing.json"),
            "manifests": {"broll": str(tmp_path / "missing-manifest.json")},
        }
    )
    assert mcp_server._load_base_timeline(missing_job, job_path, "") is None
    assert mcp_server._load_manifest(missing_job, job_path, "broll") is None
    assert capsys.readouterr().err == ""
