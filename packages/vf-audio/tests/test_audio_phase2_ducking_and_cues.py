from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pytest
from vf_core.contracts import (
    AssetEntry,
    EditedSentence,
    EditedTranscript,
    EditedWord,
    StageManifest,
)
from vf_core.envelope import base_timeline_from_video
from vf_core.ffmpeg import find_ffmpeg, run_ffmpeg_safe
from vf_core.kdenlive import KdenliveClipItem, KdenliveTrackSpec

from vf_audio.cues import SFX_TAXONOMY, suggest_audio_cues
from vf_audio.dialogue import (
    build_normalized_dialogue_wav,
    measure_dialogue_gain_db,
)
from vf_audio.ducking import (
    build_ducking_keyframes,
    build_looped_music_segments,
    build_multi_track_music_segments,
    build_speech_intervals,
)


def _make_video(
    path: Path,
    *,
    seconds: float = 4.0,
    volume_db: int,
    silent: bool = False,
) -> Path:
    ffmpeg = find_ffmpeg()
    path.parent.mkdir(parents=True, exist_ok=True)
    if silent:
        audio_filter = "anullsrc=channel_layout=mono:sample_rate=48000"
        audio_input = [
            "-f",
            "lavfi",
            "-i",
            audio_filter,
        ]
        extra_audio_args: list[str] = []
    else:
        audio_input = [
            "-f",
            "lavfi",
            "-i",
            f"sine=frequency=440:sample_rate=48000:duration={seconds}",
        ]
        extra_audio_args = ["-af", f"volume={volume_db}dB"]
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"color=c=blue:s=320x180:d={seconds}:r=30",
            *audio_input,
            *extra_audio_args,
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
        stage="audio_dialogue_test_video",
    )
    return path


def _sentence(
    sentence_id: int,
    start: float,
    end: float,
    text: str,
) -> EditedSentence:
    tokens = text.split() or ["palavra"]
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


def _transcript(
    sentences: list[EditedSentence],
    *,
    duration: float = 60.0,
) -> EditedTranscript:
    return EditedTranscript(
        source_video="/tmp/source.mp4",
        width=640,
        height=360,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=duration,
        sentences=sentences,
    )


def test_dialogue_gain_quiet_video_boosts_toward_target(
    tmp_path: Path,
) -> None:
    video = _make_video(tmp_path / "quiet.mp4", volume_db=-7)
    result = measure_dialogue_gain_db(base_timeline_from_video(video))
    assert result["skipped"] is False
    assert -31.0 <= result["measured_lufs"] <= -25.0
    assert result["dialogue_gain_db"] > 5.0
    projected = result["measured_lufs"] + result["dialogue_gain_db"]
    assert abs(projected - (-16.0)) <= 3.0
    assert result["true_peak_dbtp"] + result["dialogue_gain_db"] <= -1.4


def test_dialogue_gain_loud_video_attenuates(tmp_path: Path) -> None:
    video = _make_video(tmp_path / "loud.mp4", volume_db=12)
    result = measure_dialogue_gain_db(base_timeline_from_video(video))
    assert result["skipped"] is False
    assert result["measured_lufs"] >= -14.0
    assert result["dialogue_gain_db"] < 0.0


def test_dialogue_gain_silence_and_no_audio_are_skipped(
    tmp_path: Path,
) -> None:
    silence = _make_video(
        tmp_path / "silence.mp4",
        seconds=2.0,
        volume_db=0,
        silent=True,
    )
    result = measure_dialogue_gain_db(base_timeline_from_video(silence))
    assert result == {
        "measured_lufs": None,
        "true_peak_dbtp": None,
        "dialogue_gain_db": 0.0,
        "skipped": True,
    }
    for value in result.values():
        if isinstance(value, float):
            assert math.isfinite(value)


def test_speech_intervals_merge_short_pauses() -> None:
    transcript = _transcript(
        [
            _sentence(0, 0.0, 2.0, "frase um aqui"),
            _sentence(1, 2.3, 4.0, "frase dois aqui"),
            _sentence(2, 6.5, 8.0, "frase tres aqui"),
        ]
    )
    # default merge_pause_sec=0.40: gap of 0.3 merges, gap of 2.5 stays
    assert build_speech_intervals(transcript) == [
        (0.0, 4.0),
        (6.5, 8.0),
    ]
    # a 0.6 s pause is NOT merged at the default threshold, so ducking
    # can recover to base level between the sentences
    spaced = _transcript(
        [
            _sentence(0, 1.0, 2.0, "frase um aqui"),
            _sentence(1, 2.6, 3.6, "frase dois aqui"),
        ]
    )
    assert build_speech_intervals(spaced) == [
        (1.0, 2.0),
        (2.6, 3.6),
    ]
    keyframes = build_ducking_keyframes(
        0.0,
        6.0,
        build_speech_intervals(spaced),
        fps_num=30,
        fps_den=1,
        base_gain_db=0.0,
        duck_gain_db=-12.0,
    )
    keyframe_dbs = [float(item["db"]) for item in keyframes]  # type: ignore[arg-type]
    assert 0.0 in keyframe_dbs
    assert -12.0 in keyframe_dbs
    empty = _transcript([])
    assert build_speech_intervals(empty) == []


def _offsets(keyframes: list[dict[str, object]]) -> list[int]:
    return [int(item["frame_offset"]) for item in keyframes]


def test_ducking_keyframes_ramp_and_strict_offsets() -> None:
    keyframes = build_ducking_keyframes(
        0.0,
        10.0,
        [(3.0, 6.0)],
        fps_num=30,
        fps_den=1,
    )
    offsets = _offsets(keyframes)
    assert offsets == sorted(set(offsets))
    assert offsets[0] == 0
    assert keyframes[0]["db"] == -18.0
    by_offset = {
        int(item["frame_offset"]): float(item["db"])  # type: ignore[arg-type]
        for item in keyframes
    }
    # default ramps: down 0.18 s (2.82s) and up 0.45 s (6.45s)
    assert by_offset[round(2.82 * 30)] == -18.0
    assert by_offset[90] == -30.0
    assert by_offset[round(6.45 * 30)] == -18.0
    assert max(offsets) <= 299


def test_ducking_keyframes_speech_at_start_and_clamp() -> None:
    at_start = build_ducking_keyframes(
        0.0,
        10.0,
        [(0.0, 3.0)],
        fps_num=30,
        fps_den=1,
    )
    assert at_start[0] == {"frame_offset": 0, "db": -30.0}

    early = build_ducking_keyframes(
        0.0,
        10.0,
        [(0.05, 2.0)],
        fps_num=30,
        fps_den=1,
    )
    offsets = _offsets(early)
    assert offsets[0] == 0
    assert offsets == sorted(set(offsets))
    assert early[0]["db"] == -30.0

    silent = build_ducking_keyframes(
        0.0,
        10.0,
        [],
        fps_num=30,
        fps_den=1,
    )
    assert silent == [{"frame_offset": 0, "db": -18.0}]


def test_looped_music_segments_cover_without_overlap() -> None:
    segments = build_looped_music_segments(0.0, 120.0, 45.0)
    assert len(segments) == 3
    assert segments[0][:2] == (0.0, 45.0)
    assert segments[1][:2] == (45.0, 90.0)
    assert segments[2][:2] == (90.0, 120.0)
    for start, end, _fade_in, _fade_out in segments:
        assert end - start <= 45.0
    for previous, following in zip(segments, segments[1:], strict=False):
        assert previous[1] == following[0]

    single = build_looped_music_segments(5.0, 25.0, 45.0)
    assert single == [(5.0, 25.0, 0.0, 0.0)]

    no_loop = build_looped_music_segments(
        0.0,
        120.0,
        45.0,
        loop=False,
    )
    assert no_loop == [(0.0, 45.0, 0.0, 0.0)]

    with pytest.raises(ValueError, match="audio_track_too_short"):
        build_looped_music_segments(0.0, 10.0, 0.2)


def test_looped_music_segments_internal_fades_are_micro_crossfade() -> None:
    segments = build_looped_music_segments(0.0, 180.0, 60.0)
    assert len(segments) == 3
    # Opening/closing fades remain owned by the MusicPlacement.
    assert segments[0][2] == 0.0
    assert segments[-1][3] == 0.0
    for previous, following in zip(segments, segments[1:], strict=False):
        assert previous[3] == pytest.approx(0.05, abs=1e-6)
        assert following[2] == pytest.approx(0.05, abs=1e-6)
        assert previous[3] <= 0.06
        assert following[2] <= 0.06


def test_multi_track_music_segments_split_600s_equally() -> None:
    segments = build_multi_track_music_segments([60.0, 60.0], 0.0, 600.0)
    track_totals = {0: 0.0, 1: 0.0}
    for track_index, start, end, _fade_in, _fade_out in segments:
        track_totals[track_index] += end - start
    assert track_totals[0] == pytest.approx(300.0, abs=1e-6)
    assert track_totals[1] == pytest.approx(300.0, abs=1e-6)
    track0 = [segment for segment in segments if segment[0] == 0]
    track1 = [segment for segment in segments if segment[0] == 1]
    assert track0 and track1
    assert track0[0][1] == pytest.approx(0.0)
    assert track0[-1][2] == pytest.approx(300.0)
    assert track1[0][1] == pytest.approx(300.0)
    assert track1[-1][2] == pytest.approx(600.0)
    # Opening 1.0 s, closing 1.5 s and 0.35 s track switch.
    assert track0[0][3] == pytest.approx(1.0)
    assert track1[-1][4] == pytest.approx(1.5)
    assert track0[-1][4] == pytest.approx(0.35)
    assert track1[0][3] == pytest.approx(0.35)
    for segment in [*track0[1:-1], *track1[1:-1]]:
        assert segment[3] <= 0.06
        assert segment[4] <= 0.06
    assert track0[-1][3] <= 0.06
    assert track1[0][4] <= 0.06


def test_suggest_audio_cues_music_broll_and_gaps(tmp_path: Path) -> None:
    transcript = _transcript(
        [
            _sentence(0, 2.0, 5.0, "são 3 erros graves"),
            _sentence(1, 12.0, 15.0, "Atenção: segredo importante!"),
            _sentence(2, 30.0, 33.0, "linha calma do roteiro"),
            _sentence(3, 44.0, 47.0, "mais 42 resultados finais"),
        ],
        duration=60.0,
    )
    broll_manifest = StageManifest(
        stage="broll",
        base_video="/tmp/source.mp4",
        assets=[
            AssetEntry(
                asset_id="broll_one",
                stage="broll",
                kind="video",
                path="/tmp/broll.mp4",
                start_sec=20.0,
                end_sec=24.0,
                duration_sec=4.0,
            )
        ],
        created_at_utc="2026-12-10T00:00:00Z",
    )
    plan_path = tmp_path / "captions_plan.json"
    plan_path.write_text(
        json.dumps(
            {
                "selected_moments": [{"start_sec": 38.0, "is_hook": True}],
                "chunks": [{"start_sec": 38.0}],
            }
        ),
        encoding="utf-8",
    )
    cues = suggest_audio_cues(
        transcript,
        broll_manifest=broll_manifest,
        captions_plan_path=plan_path,
        max_sfx=5,
        min_sfx_gap_sec=6.0,
    )
    music = [cue for cue in cues if cue.kind == "music"]
    sfx = [cue for cue in cues if cue.kind == "sfx"]
    assert len(music) == 1
    assert music[0].start_sec == 0.0
    assert music[0].end_sec == 60.0
    assert "ambient instrumental" in music[0].suggested_queries
    # B-roll manifest present: only real visual-change anchors cue,
    # never invented midpoints (buckets 24-36 and 48-60 stay empty).
    assert len(sfx) == 1
    assert sfx[0].start_sec == 20.0
    assert sfx[0].category == "whoosh"
    assert all(cue.category in {"whoosh", "click", "pop", "hit"} for cue in sfx)
    assert {query for cue in sfx for query in cue.suggested_queries} <= {
        query for spec in SFX_TAXONOMY.values() for query in spec["queries"]
    }
    for previous, following in zip(sfx, sfx[1:], strict=False):
        assert following.start_sec - previous.start_sec >= 6.0

    only_music = suggest_audio_cues(transcript, max_sfx=0)
    assert [cue.kind for cue in only_music] == ["music"]


def test_build_normalized_dialogue_wav_batches_twenty_clips(
    tmp_path: Path,
) -> None:
    video = _make_video(
        tmp_path / "batch20.mp4",
        seconds=20.0,
        volume_db=-10,
    )
    base = base_timeline_from_video(video)
    clips = [
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=index * 15,
            source_in_frame=index * 15,
            duration_frames=15,
            av_group_key=f"cut-{index}",
        )
        for index in range(20)
    ]
    batched = base.model_copy(
        update={
            "tracks": [
                KdenliveTrackSpec(
                    name="A1",
                    kind="audio",
                    clips=clips,
                )
            ]
        }
    )

    built = build_normalized_dialogue_wav(
        batched,
        tmp_path / "dialogue_batch20.wav",
    )

    assert abs(built["duration_sec"] - 10.0) <= 0.25
    assert built["measured_lufs"] is not None
    assert built["channels"] == 2


def test_build_normalized_dialogue_wav_uses_single_source_extraction(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import subprocess

    from vf_audio import dialogue as dialogue_module

    video = _make_video(
        tmp_path / "single_extract20.mp4",
        seconds=20.0,
        volume_db=-10,
    )
    base = base_timeline_from_video(video)
    clips = [
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=index * 15,
            source_in_frame=index * 15,
            duration_frames=15,
            av_group_key=f"cut-{index}",
        )
        for index in range(20)
    ]
    timeline = base.model_copy(
        update={
            "tracks": [
                KdenliveTrackSpec(
                    name="A1",
                    kind="audio",
                    clips=clips,
                )
            ]
        }
    )
    commands: list[list[str]] = []
    real_run = dialogue_module.run_ffmpeg_safe

    def counting_run(command, **kwargs):
        commands.append([str(part) for part in command])
        return real_run(command, **kwargs)

    monkeypatch.setattr(dialogue_module, "run_ffmpeg_safe", counting_run)
    dest = tmp_path / "dialogue_single_extract.wav"
    built = build_normalized_dialogue_wav(timeline, dest, voice_polish="off")
    assert len(commands) == 1
    assert "filter_complex" not in " ".join(commands[0])
    decoded = subprocess.run(
        [
            find_ffmpeg(),
            "-v",
            "error",
            "-i",
            str(dest),
            "-f",
            "f32le",
            "-ac",
            "1",
            "-ar",
            "48000",
            "pipe:1",
        ],
        capture_output=True,
        check=False,
        timeout=60,
    )
    assert decoded.returncode == 0, decoded.stderr
    output_samples = np.frombuffer(decoded.stdout, dtype="<f4").size
    expected_samples = round(300 * 48000 / 30.0)
    assert abs(output_samples - expected_samples) <= 1600
    assert abs(built["duration_sec"] - 10.0) <= 0.25


def test_build_normalized_dialogue_wav_reuses_source_48k_cache(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_audio import dialogue as dialogue_module

    video = _make_video(tmp_path / "source_cache.mp4", seconds=6.0, volume_db=-7)
    base = base_timeline_from_video(video)
    first_clips = [
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=0,
            source_in_frame=0,
            duration_frames=30,
            av_group_key="cut-a",
        ),
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=30,
            source_in_frame=30,
            duration_frames=30,
            av_group_key="cut-b",
        ),
    ]
    second_clips = [
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=0,
            source_in_frame=15,
            duration_frames=30,
            av_group_key="cut-c",
        ),
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=30,
            source_in_frame=45,
            duration_frames=30,
            av_group_key="cut-d",
        ),
    ]
    timeline_a = base.model_copy(
        update={"tracks": [KdenliveTrackSpec(name="A1", kind="audio", clips=first_clips)]}
    )
    timeline_b = base.model_copy(
        update={"tracks": [KdenliveTrackSpec(name="A1", kind="audio", clips=second_clips)]}
    )
    commands: list[list[str]] = []
    real_run = dialogue_module.run_ffmpeg_safe

    def counting_run(command, **kwargs):
        commands.append([str(part) for part in command])
        return real_run(command, **kwargs)

    monkeypatch.setattr(dialogue_module, "run_ffmpeg_safe", counting_run)
    build_normalized_dialogue_wav(
        timeline_a,
        tmp_path / "one" / "dialogue.wav",
        voice_polish="off",
    )
    assert len(commands) == 1
    build_normalized_dialogue_wav(
        timeline_b,
        tmp_path / "two" / "dialogue.wav",
        voice_polish="off",
    )
    assert len(commands) == 1
    source_cache_files = list(tmp_path.rglob("*_48k.wav"))
    assert source_cache_files
    assert all(path.parent.name == "source_audio" for path in source_cache_files)


def test_build_normalized_dialogue_wav(tmp_path: Path) -> None:
    video = _make_video(tmp_path / "quiet_norm.mp4", volume_db=-7)
    dest = tmp_path / "dialogue_a1_norm.wav"
    built = build_normalized_dialogue_wav(
        base_timeline_from_video(video),
        dest,
    )
    assert Path(built["path"]) == dest.resolve()
    assert abs(built["duration_sec"] - 4.0) <= 0.25
    assert built["sample_rate"] == 48000
    assert built["channels"] == 2
    assert built["measured_lufs"] is not None
    assert abs(built["measured_lufs"] - (-16.0)) <= 2.5


def test_suggest_audio_cues_uniform_distribution_900s() -> None:
    transcript = _transcript(
        [
            _sentence(0, 0.0, 4.0, "gancho inicial forte aqui"),
            _sentence(1, 450.0, 454.0, "Atenção: segredo importante!"),
            _sentence(2, 890.0, 894.0, "fechamento calmo final agora"),
        ],
        duration=900.0,
    )

    cues = suggest_audio_cues(
        transcript,
        max_sfx=10,
        min_sfx_gap_sec=6.0,
    )

    music = [cue for cue in cues if cue.kind == "music"]
    sfx = [cue for cue in cues if cue.kind == "sfx"]
    assert len(music) == 1
    assert music[0].suggested_queries == [
        "ambient instrumental",
        "electronic instrumental",
        "piano instrumental",
    ]
    assert len(sfx) == 10
    starts = [cue.start_sec for cue in sfx]
    assert starts[0] < 90.0
    assert starts[-1] >= 810.0
    for bucket in range(10):
        assert any(bucket * 90.0 <= start < (bucket + 1) * 90.0 for start in starts), (
            f"bucket {bucket} sem SFX: {starts}"
        )
    for previous, following in zip(sfx, sfx[1:], strict=False):
        assert following.start_sec - previous.start_sec >= 6.0
    assert {query for cue in sfx for query in cue.suggested_queries} <= {
        query for spec in SFX_TAXONOMY.values() for query in spec["queries"]
    }


def test_sfx_placement_aliases_and_defaults() -> None:
    from vf_audio.models import SfxPlacement

    aliased = SfxPlacement(
        asset_id="s1",
        local_path="/tmp/x.wav",
        start_sec=2.0,
        duration_sec=1.0,
    )
    assert aliased.at_sec == 2.0
    assert aliased.max_duration_sec == 1.0
    assert aliased.gain_db == -18.0
    assert aliased.category == "whoosh"

    both = SfxPlacement(
        asset_id="s2",
        local_path="/tmp/x.wav",
        at_sec=2.0,
        start_sec=9.0,
        end_sec=3.5,
    )
    assert both.at_sec == 2.0
    assert both.max_duration_sec == 1.5


def test_suggest_cues_anchored_to_visual_changes() -> None:
    from vf_audio.cues import SFX_TAXONOMY, suggest_audio_cues

    assert all(-28.0 <= spec["gain_db"] <= -14.0 for spec in SFX_TAXONOMY.values())

    def _sentence(sid: int, start: float, end: float, text: str):
        return EditedSentence(
            id=sid,
            edited_start_sec=start,
            edited_end_sec=end,
            source_start_sec=start,
            source_end_sec=end,
            text=text,
            words=[
                EditedWord(
                    word=word,
                    edited_start_sec=start,
                    edited_end_sec=end,
                    source_start_sec=start,
                    source_end_sec=end,
                )
                for word in text.split()
            ],
        )

    transcript = EditedTranscript(
        source_video="/tmp/x.mp4",
        width=1920,
        height=1080,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=30.0,
        sentences=[
            _sentence(0, 0.0, 3.0, "ola mundo"),
            _sentence(1, 10.0, 13.0, "numero 42 aqui"),
        ],
    )
    broll = StageManifest(
        stage="broll",
        base_video="/tmp/x.mp4",
        assets=[
            AssetEntry(
                asset_id="b1",
                stage="broll",
                kind="video",
                path="/tmp/b.mp4",
                start_sec=5.0,
                end_sec=9.0,
                duration_sec=4.0,
                z_hint=10,
                approved=True,
            )
        ],
        kdenlive_path="",
        created_at_utc="2026-01-01T00:00:00Z",
    )
    motion = StageManifest(
        stage="motion",
        base_video="/tmp/x.mp4",
        assets=[
            AssetEntry(
                asset_id="m1",
                stage="motion",
                kind="video",
                path="/tmp/m1.webm",
                start_sec=15.0,
                end_sec=19.0,
                duration_sec=4.0,
                z_hint=20,
                approved=True,
                meta={"template": "kpi_counter"},
            ),
            AssetEntry(
                asset_id="m2",
                stage="motion",
                kind="video",
                path="/tmp/m2.mp4",
                start_sec=22.0,
                end_sec=26.0,
                duration_sec=4.0,
                z_hint=15,
                approved=True,
                meta={"corners": {"tl_x": 0.1}},
            ),
        ],
        kdenlive_path="",
        created_at_utc="2026-01-01T00:00:00Z",
        meta={
            "v1_camera_fx": [
                {
                    "asset_id": "fx",
                    "start_sec": 27.0,
                    "end_sec": 28.0,
                    "effect": "snap_zoom_in",
                }
            ]
        },
    )
    cues = suggest_audio_cues(
        transcript,
        broll_manifest=broll,
        motion_manifest=motion,
        max_sfx=10,
        min_sfx_gap_sec=1.0,
    )
    by_start = {round(cue.start_sec, 1): cue for cue in cues if cue.kind == "sfx"}
    assert by_start[5.0].category == "whoosh"
    assert by_start[5.0].reason == "broll_transition"
    assert by_start[15.0].category == "hit"
    assert by_start[22.0].category == "whoosh"  # basic_only: perspective
    assert by_start[27.0].category == "whoosh"
    assert by_start[27.0].reason == "motion_camera_fx"
    for cue in cues:
        if cue.kind == "sfx":
            assert -20.0 <= cue.gain_db <= -14.0


def test_loop_segments_minus_one_frame_margin() -> None:
    import math

    segments = build_looped_music_segments(
        0.0,
        12.0,
        3.355,
        loop=True,
        fps_num=60,
        fps_den=1,
    )
    usable_frames = math.floor(3.355 * 60)
    assert usable_frames == 201
    for seg_start, seg_end, _fi, _fo in segments:
        assert round((seg_end - seg_start) * 60) <= usable_frames + 1
    assert segments[0][1] == pytest.approx(201 / 60, abs=0.01)


def test_measure_dialogue_gain_db_batched_extraction(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_core.envelope import BaseTimeline
    from vf_core.kdenlive import (
        KdenliveAsset,
        KdenliveClipItem,
        KdenliveProfile,
        KdenliveTrackSpec,
    )

    import vf_audio.dialogue as dialogue_module

    source = tmp_path / "tone.wav"
    run_ffmpeg_safe(
        [
            find_ffmpeg(),
            "-y",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=48000:duration=20",
            "-c:a",
            "pcm_s16le",
            str(source),
        ],
        timeout=120.0,
        stage="audio_batch_measure_src",
    )
    clips = [
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=index * 30,
            source_in_frame=index * 60,
            duration_frames=30,
            av_group_key=f"c{index}",
        )
        for index in range(5)
    ]
    timeline = BaseTimeline(
        source_video=str(source),
        edited_duration_sec=5.0,
        profile=KdenliveProfile(width=1280, height=720, fps_num=30, fps_den=1),
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(source),
                kind="video",
                duration_frames=600,
                width=1280,
                height=720,
                fps_num=30,
                fps_den=1,
                audio_index=0,
            )
        ],
        tracks=[KdenliveTrackSpec(name="A1", kind="audio", clips=clips)],
    )
    baseline = dialogue_module.measure_dialogue_gain_db(timeline)

    original_run = dialogue_module.run_ffmpeg_safe
    extract_calls = {"count": 0}

    def counting_run(argv, **kwargs):
        if kwargs.get("stage") == "vf_audio_dialogue_batch_extract":
            extract_calls["count"] += 1
        return original_run(argv, **kwargs)

    monkeypatch.setattr(dialogue_module, "run_ffmpeg_safe", counting_run)
    measured = dialogue_module.measure_dialogue_gain_db(timeline)
    assert extract_calls["count"] == 1
    assert measured["skipped"] is False
    assert measured["dialogue_gain_db"] == baseline["dialogue_gain_db"]
    assert measured["measured_lufs"] == baseline["measured_lufs"]


def test_voice_polish_clean_and_broadcast_loudness(
    tmp_path: Path,
) -> None:
    video = _make_video(tmp_path / "polish.mp4", volume_db=-7)
    base = base_timeline_from_video(video)
    for preset in ("clean", "broadcast"):
        built = build_normalized_dialogue_wav(
            base,
            tmp_path / f"polished_{preset}.wav",
            voice_polish=preset,
        )
        assert built["voice_polish"] == preset
        assert built["measured_lufs"] is not None
        assert -17.5 <= built["measured_lufs"] <= -14.5
        assert built["true_peak_dbtp"] is not None
        assert built["true_peak_dbtp"] <= -1.0


def test_analyze_sfx_envelope_leading_silence_and_peak(
    tmp_path: Path,
) -> None:
    import wave as wav_module

    from vf_audio.ducking import analyze_sfx_envelope

    sample_rate = 48000
    samples = np.zeros(int(1.5 * sample_rate), dtype=np.float64)
    burst_start = int(0.55 * sample_rate)
    burst_end = int(0.75 * sample_rate)
    samples[burst_start:burst_end] = (
        np.sin(2 * np.pi * 880 * np.arange(burst_end - burst_start) / sample_rate) * 0.8
    )
    path = tmp_path / "whoosh.wav"
    with wav_module.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(sample_rate)
        handle.writeframes((samples * 32767).astype("<i2").tobytes())
    leading, peak_offset = analyze_sfx_envelope(path)
    assert leading == pytest.approx(0.55, abs=0.03)
    assert peak_offset == pytest.approx(0.035, abs=0.03)

    silent = tmp_path / "silent.wav"
    with wav_module.open(str(silent), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(sample_rate)
        handle.writeframes(np.zeros(4800, dtype="<i2").tobytes())
    assert analyze_sfx_envelope(silent) == (0.0, 0.0)


def test_suggest_cues_visual_manifests_only_basic_at_visual_starts() -> None:
    from vf_audio.cues import BASIC_SFX_CATEGORIES, suggest_audio_cues

    transcript = _transcript(
        [
            _sentence(0, 0.0, 3.0, "gancho inicial generico"),
            _sentence(1, 50.0, 54.0, "numero 42 importante aqui"),
            _sentence(2, 80.0, 84.0, "atencao segredo final"),
        ],
        duration=100.0,
    )
    broll = StageManifest(
        stage="broll",
        base_video="/tmp/x.mp4",
        assets=[
            AssetEntry(
                asset_id="b1",
                stage="broll",
                kind="video",
                path="/tmp/b.mp4",
                start_sec=10.0,
                end_sec=14.0,
                duration_sec=4.0,
                z_hint=10,
                approved=True,
            )
        ],
        created_at_utc="2026-01-01T00:00:00Z",
    )
    motion = StageManifest(
        stage="motion",
        base_video="/tmp/x.mp4",
        assets=[
            AssetEntry(
                asset_id="m1",
                stage="motion",
                kind="video",
                path="/tmp/m.webm",
                start_sec=60.0,
                end_sec=64.0,
                duration_sec=4.0,
                z_hint=20,
                approved=True,
                meta={"template": "kpi_counter"},
            )
        ],
        created_at_utc="2026-01-01T00:00:00Z",
    )
    cues = suggest_audio_cues(
        transcript,
        broll_manifest=broll,
        motion_manifest=motion,
        max_sfx=10,
        min_sfx_gap_sec=1.0,
    )
    sfx = [cue for cue in cues if cue.kind == "sfx"]
    assert {cue.category for cue in sfx} <= set(BASIC_SFX_CATEGORIES)
    starts = {cue.start_sec for cue in sfx}
    # Visual starts (10, 60) remain; large gaps (> 28 s) may be
    # filled by chapter markers or controlled visual gap fillers.
    assert {10.0, 60.0} <= starts
    assert all(
        cue.reason
        in {
            "broll_transition",
            "motion_kpi",
            "motion_block_end",
            "chapter_marker",
            "visual_gap_fill",
        }
        for cue in sfx
    )
    assert all(cue.start_sec >= 0.5 for cue in sfx)
    assert all(cue.reason != "uniform_distribution" for cue in sfx)


def test_tight_adaptive_no_pumping_on_short_pauses() -> None:
    keyframes = build_ducking_keyframes(
        0.0,
        12.0,
        [(0.0, 3.0), (3.25, 6.0), (6.25, 9.0)],
        fps_num=30,
        fps_den=1,
        ducking_mode="tight_adaptive",
    )
    # Pauses of 0.25 s never rise back to base gain (-18 dB).
    between = [
        item
        for item in keyframes
        if 90 < int(item["frame_offset"]) < 270  # type: ignore[arg-type]
    ]
    assert all(float(item["db"]) == -30.0 for item in between)  # type: ignore[arg-type]
    base_frames = [
        int(item["frame_offset"])  # type: ignore[arg-type]
        for item in keyframes
        if float(item["db"]) == -18.0  # type: ignore[arg-type]
    ]
    assert base_frames == [284]  # only after the final interval


def test_tight_adaptive_breath_point_does_not_pump_active_speech() -> None:
    keyframes = build_ducking_keyframes(
        0.0,
        30.0,
        [(0.0, 25.0)],
        fps_num=30,
        fps_den=1,
        ducking_mode="tight_adaptive",
        breath_points_sec=[10.0],
    )
    dbs = {float(item["db"]) for item in keyframes}  # type: ignore[arg-type]
    # Synthetic periodic/grid points never lift the bed during speech.
    assert -25.5 not in dbs
    assert all(
        float(item["db"]) == -30.0  # type: ignore[arg-type]
        for item in keyframes
        if int(item["frame_offset"]) <= 750  # type: ignore[arg-type]
    )


def test_cues_skip_broll_suppressed_by_motion_v3() -> None:
    from vf_audio.cues import suggest_audio_cues

    transcript = _transcript(
        [_sentence(0, 0.0, 4.0, "frase generica inicial aqui")],
        duration=100.0,
    )
    broll = StageManifest(
        stage="broll",
        base_video="/tmp/x.mp4",
        assets=[
            AssetEntry(
                asset_id="b_suppressed",
                stage="broll",
                kind="video",
                path="/tmp/b.mp4",
                start_sec=10.0,
                end_sec=13.0,
                duration_sec=3.0,
                z_hint=10,
                approved=True,
            ),
            AssetEntry(
                asset_id="b_kept",
                stage="broll",
                kind="video",
                path="/tmp/b2.mp4",
                start_sec=30.0,
                end_sec=34.0,
                duration_sec=4.0,
                z_hint=10,
                approved=True,
            ),
        ],
        created_at_utc="2026-01-01T00:00:00Z",
    )
    motion = StageManifest(
        stage="motion",
        base_video="/tmp/x.mp4",
        assets=[
            AssetEntry(
                asset_id="m1",
                stage="motion",
                kind="video",
                path="/tmp/m.webm",
                start_sec=9.0,
                end_sec=15.0,
                duration_sec=6.0,
                z_hint=20,
                approved=True,
                meta={"template": "kpi_counter"},
            )
        ],
        created_at_utc="2026-01-01T00:00:00Z",
    )
    cues = suggest_audio_cues(
        transcript,
        broll_manifest=broll,
        motion_manifest=motion,
        max_sfx=10,
        min_sfx_gap_sec=1.0,
    )
    sfx_starts = {cue.start_sec for cue in cues if cue.kind == "sfx"}
    assert 10.0 not in sfx_starts
    assert 30.0 in sfx_starts
    assert 9.0 in sfx_starts


def test_cues_bucket_tie_prefers_motion_over_broll() -> None:
    from vf_audio.cues import suggest_audio_cues

    transcript = _transcript(
        [_sentence(0, 0.0, 4.0, "frase generica inicial aqui")],
        duration=100.0,
    )
    broll = StageManifest(
        stage="broll",
        base_video="/tmp/x.mp4",
        assets=[
            AssetEntry(
                asset_id="b1",
                stage="broll",
                kind="video",
                path="/tmp/b.mp4",
                start_sec=10.0,
                end_sec=12.0,
                duration_sec=2.0,
                z_hint=10,
                approved=True,
            )
        ],
        created_at_utc="2026-01-01T00:00:00Z",
    )
    motion = StageManifest(
        stage="motion",
        base_video="/tmp/x.mp4",
        assets=[
            AssetEntry(
                asset_id="m1",
                stage="motion",
                kind="video",
                path="/tmp/m.webm",
                start_sec=13.0,
                end_sec=15.0,
                duration_sec=2.0,
                z_hint=20,
                approved=True,
                meta={"template": "kpi_counter"},
            )
        ],
        created_at_utc="2026-01-01T00:00:00Z",
    )
    cues = suggest_audio_cues(
        transcript,
        broll_manifest=broll,
        motion_manifest=motion,
        max_sfx=10,
        min_sfx_gap_sec=1.0,
    )
    in_bucket = [cue for cue in cues if cue.kind == "sfx" and 10.0 <= cue.start_sec < 20.0]
    assert len(in_bucket) == 1
    assert in_bucket[0].start_sec == 13.0
    assert in_bucket[0].category == "hit"


def test_ducking_keyframes_use_audio_envelope_pauses() -> None:
    from vf_core.contracts import AudioEnvelope

    bins = [-20.0] * 200 + [-60.0] * 200 + [-20.0] * 200
    envelope = AudioEnvelope(noise_floor_db=-55.0, rms_db_10ms=bins)
    with_envelope = build_ducking_keyframes(
        0.0,
        6.0,
        [(0.0, 6.0)],
        fps_num=30,
        fps_den=1,
        audio_envelope=envelope,
    )
    by_offset = {int(item["frame_offset"]): float(item["db"]) for item in with_envelope}
    assert any(db == -18.0 and offset >= 75 for offset, db in by_offset.items())
    without = build_ducking_keyframes(0.0, 6.0, [(0.0, 6.0)], fps_num=30, fps_den=1)
    assert all(float(item["db"]) == -30.0 for item in without[1:])


def test_build_speech_intervals_from_envelope() -> None:
    from vf_core.contracts import AudioEnvelope

    transcript = EditedTranscript(
        source_video="/tmp/source.mp4",
        width=640,
        height=360,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=6.0,
        sentences=[
            EditedSentence(
                id=0,
                edited_start_sec=0.0,
                edited_end_sec=6.0,
                source_start_sec=0.0,
                source_end_sec=6.0,
                text="fala continua",
                words=[
                    EditedWord(
                        word="fala",
                        edited_start_sec=0.0,
                        edited_end_sec=6.0,
                        source_start_sec=0.0,
                        source_end_sec=6.0,
                    )
                ],
            )
        ],
    )
    envelope = AudioEnvelope(
        noise_floor_db=-55.0,
        rms_db_10ms=([-20.0] * 200 + [-60.0] * 200 + [-20.0] * 200),
    )
    intervals = build_speech_intervals(transcript, audio_envelope=envelope)
    assert len(intervals) == 2
    assert intervals[0][0] == pytest.approx(0.0)
    assert intervals[0][1] == pytest.approx(2.0, abs=0.05)
    assert intervals[1][0] == pytest.approx(4.0, abs=0.05)
    empty = AudioEnvelope(noise_floor_db=-55.0, rms_db_10ms=[])
    fallback = build_speech_intervals(transcript, audio_envelope=empty)
    assert fallback == [(0.0, 6.0)]


def test_ducking_envelope_short_pause_no_pumping() -> None:
    from vf_core.contracts import AudioEnvelope

    # Speech 0-2s, short pause 0.6s, speech 2.6-5.7s, tail pause 0.3s.
    bins = [-20.0] * 200 + [-60.0] * 60 + [-20.0] * 310 + [-60.0] * 30
    envelope = AudioEnvelope(noise_floor_db=-55.0, rms_db_10ms=bins)
    keyframes = build_ducking_keyframes(
        0.0,
        6.0,
        [(0.0, 6.0)],
        fps_num=30,
        fps_den=1,
        audio_envelope=envelope,
    )
    by_offset = {int(item["frame_offset"]): float(item["db"]) for item in keyframes}
    # No return to base gain during the 0.6 s pause (frames 60-78).
    for offset in range(60, 79):
        if offset in by_offset:
            assert by_offset[offset] == -30.0
    # No rise in the last 0.40 s (frames >= 168).
    for offset, db in by_offset.items():
        if offset >= 168:
            assert db == -30.0


def test_ducking_sentence_path_unified_anti_pumping() -> None:
    # Pause of 0.55 s between sentences: stays ducked (no rise).
    keyframes = build_ducking_keyframes(
        0.0,
        6.0,
        [(1.0, 3.0), (3.55, 5.0)],
        fps_num=30,
        fps_den=1,
    )
    by_offset = {int(item["frame_offset"]): float(item["db"]) for item in keyframes}
    for offset in range(90, 107):
        if offset in by_offset:
            assert by_offset[offset] == -30.0

    # Tail pause of 0.30 s: never rises in the final 0.50 s.
    tail = build_ducking_keyframes(
        0.0,
        2.4,
        [(1.0, 2.1)],
        fps_num=30,
        fps_den=1,
    )
    tail_by_offset = {int(item["frame_offset"]): float(item["db"]) for item in tail}
    for offset, db in tail_by_offset.items():
        if offset >= 57:
            assert db == -30.0


def test_suggest_audio_cues_preserves_late_motion_sfx_with_hide_v1() -> None:
    transcript = _transcript(
        [
            _sentence(0, 0.0, 4.0, "abertura do video"),
            _sentence(1, 390.0, 396.0, "fechamento final"),
        ],
        duration=400.0,
    )
    broll = StageManifest(
        stage="broll",
        base_video="/tmp/source.mp4",
        assets=[
            AssetEntry(
                asset_id="broll_late",
                stage="broll",
                kind="video",
                path="/tmp/broll.mp4",
                start_sec=180.0,
                end_sec=200.0,
                duration_sec=20.0,
            )
        ],
        created_at_utc="2026-12-10T00:00:00Z",
    )
    motion = StageManifest(
        stage="motion",
        base_video="/tmp/source.mp4",
        assets=[
            AssetEntry(
                asset_id="motion_late",
                stage="motion",
                kind="card",
                path="/tmp/card.webm",
                start_sec=320.0,
                end_sec=324.0,
                duration_sec=4.0,
            )
        ],
        created_at_utc="2026-12-10T00:00:00Z",
    )
    cues = suggest_audio_cues(
        transcript,
        broll_manifest=broll,
        motion_manifest=motion,
        hide_v1=True,
        max_sfx=10,
        min_sfx_gap_sec=6.0,
    )
    sfx = [cue for cue in cues if cue.kind == "sfx"]
    assert any(320.0 <= cue.start_sec <= 324.0 for cue in sfx)


def test_build_normalized_dialogue_wav_cache_reuse(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_audio import dialogue as dialogue_module

    monkeypatch.setenv("VF_STUDIO_VIDEO_CACHE_DIR", str(tmp_path / "sharedcache"))
    video = _make_video(tmp_path / "quiet_cache.mp4", volume_db=-7)
    base = base_timeline_from_video(video)
    dest1 = tmp_path / "one" / "dialogue_a1_norm.wav"
    dest2 = tmp_path / "two" / "dialogue_a1_norm.wav"
    calls = {"count": 0}
    real_run = dialogue_module.run_ffmpeg_safe

    def counting_run(*args, **kwargs):
        calls["count"] += 1
        return real_run(*args, **kwargs)

    monkeypatch.setattr(dialogue_module, "run_ffmpeg_safe", counting_run)
    first = build_normalized_dialogue_wav(base, dest1)
    assert dest1.is_file()
    assert calls["count"] > 0
    after_first = calls["count"]
    second = build_normalized_dialogue_wav(base, dest2)
    assert dest2.is_file()
    assert calls["count"] == after_first
    assert second["measured_lufs"] == first["measured_lufs"]


def test_build_normalized_dialogue_wav_microfades_seam_edges(
    tmp_path: Path,
) -> None:
    import subprocess

    video = _make_video(tmp_path / "seam.mp4", seconds=2.0, volume_db=0)
    base = base_timeline_from_video(video)
    clips = [
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=0,
            source_in_frame=0,
            duration_frames=15,
            av_group_key="cut-1",
        ),
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=15,
            source_in_frame=16,
            duration_frames=15,
            av_group_key="cut-2",
        ),
    ]
    timeline = base.model_copy(
        update={
            "edited_duration_sec": 1.0,
            "tracks": [
                KdenliveTrackSpec(
                    name="A1",
                    kind="audio",
                    clips=clips,
                )
            ],
        }
    )
    dest = tmp_path / "dialogue_a1_norm.wav"
    built = build_normalized_dialogue_wav(
        timeline,
        dest,
        voice_polish="off",
    )
    assert Path(built["path"]) == dest.resolve()
    decoded = subprocess.run(
        [
            find_ffmpeg(),
            "-v",
            "error",
            "-i",
            str(dest),
            "-f",
            "f32le",
            "-ac",
            "1",
            "-ar",
            "48000",
            "pipe:1",
        ],
        capture_output=True,
        check=False,
        timeout=60,
    )
    assert decoded.returncode == 0, decoded.stderr
    samples = np.frombuffer(decoded.stdout, dtype="<f4").astype(np.float64)
    rate = 48000
    # Seam at 0.5 s (frame 15 at 30 fps) = sample 24000 per channel.
    seam_index = int(round(0.5 * rate))
    window = samples[max(0, seam_index - 8) : seam_index + 8]
    assert float(np.max(np.abs(window))) < 0.08
    assert abs(float(samples[seam_index])) < 0.03
    assert samples.size >= int(0.95 * rate)


def test_build_normalized_dialogue_wav_short_clip_microfade_clamp(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_audio import dialogue as dialogue_module

    captured: list[list[str]] = []

    def capture_run(command, **kwargs):
        _ = kwargs
        captured.append([str(part) for part in command])
        return None

    monkeypatch.setattr(dialogue_module, "run_ffmpeg_safe", capture_run)
    dest = tmp_path / "short.wav"
    dialogue_module._extract_segment(
        find_ffmpeg(),
        tmp_path / "missing-not-used.mp4",
        dest,
        start_sec=0.0,
        duration_sec=0.015,
        channels=2,
    )
    assert captured
    command_text = " ".join(captured[-1])
    assert "afade=t=in:st=0:d=0.003750" in command_text
    assert "afade=t=out:st=0.011250:d=0.003750" in command_text


def test_multi_track_seam_fades_and_short_pause_breath() -> None:
    segments = build_multi_track_music_segments(
        [60.0, 60.0],
        0.0,
        120.0,
        loop_fade_sec=0.05,
        crossfade_sec=0.35,
        fade_in_sec=1.0,
        fade_out_sec=1.5,
    )
    track0 = sorted(
        (item for item in segments if item[0] == 0),
        key=lambda item: item[1],
    )
    track1 = sorted(
        (item for item in segments if item[0] == 1),
        key=lambda item: item[1],
    )
    assert track0 and track1
    assert track0[0][3] == pytest.approx(1.0)
    assert track1[-1][4] == pytest.approx(1.5)
    assert track0[-1][4] <= 0.35 + 1e-9
    assert track1[0][3] <= 0.35 + 1e-9
    assert track0[-1][4] + track1[0][3] <= 0.70 + 1e-9

    clamped = build_multi_track_music_segments(
        [30.0, 60.0],
        0.0,
        60.5,
        loop_fade_sec=0.05,
        crossfade_sec=0.35,
        fade_in_sec=1.0,
        fade_out_sec=1.5,
    )
    clamped_track0 = [item for item in clamped if item[0] == 0]
    clamped_track1 = [item for item in clamped if item[0] == 1]
    assert clamped_track0[-1][2] - clamped_track0[-1][1] == pytest.approx(0.25)
    assert clamped_track0[-1][4] <= 0.25 + 1e-9
    assert clamped_track1[0][3] <= 0.35 + 1e-9

    short_pause = build_ducking_keyframes(
        0.0,
        30.0,
        [(0.0, 10.0), (10.6, 30.0)],
        fps_num=30,
        fps_den=1,
        base_gain_db=-18.0,
        duck_gain_db=-28.0,
        ducking_mode="tight_adaptive",
    )
    dbs = [float(item["db"]) for item in short_pause]  # type: ignore[arg-type]
    assert len(short_pause) > 2
    assert -28.0 in dbs
    assert max(dbs) == pytest.approx(-23.5)
    assert len(set(dbs)) >= 2

    continuous = build_ducking_keyframes(
        0.0,
        8.0,
        [(0.0, 8.0)],
        fps_num=30,
        fps_den=1,
        base_gain_db=-18.0,
        duck_gain_db=-28.0,
        ducking_mode="tight_adaptive",
    )
    continuous_dbs = {float(item["db"]) for item in continuous}  # type: ignore[arg-type]
    assert continuous_dbs == {-28.0}


def test_ducking_short_24s_breath_pause_and_continuous_edge() -> None:
    from vf_core.contracts import AudioEnvelope

    pausy = build_ducking_keyframes(
        0.0,
        24.0,
        [(0.0, 10.0), (10.32, 24.0)],
        fps_num=30,
        fps_den=1,
        base_gain_db=-18.0,
        duck_gain_db=-28.0,
        ducking_mode="tight_adaptive",
    )
    dbs = [float(item["db"]) for item in pausy]  # type: ignore[arg-type]
    assert len(pausy) >= 3
    assert len(set(dbs)) >= 2
    assert -28.0 in dbs
    assert any(value > -28.0 for value in dbs)

    bins = [-20.0] * 1000 + [-60.0] * 32 + [-20.0] * 1368
    envelope = AudioEnvelope(noise_floor_db=-55.0, rms_db_10ms=bins)
    with_envelope = build_ducking_keyframes(
        0.0,
        24.0,
        [(0.0, 24.0)],
        fps_num=30,
        fps_den=1,
        base_gain_db=-18.0,
        duck_gain_db=-28.0,
        ducking_mode="tight_adaptive",
        audio_envelope=envelope,
    )
    envelope_dbs = {
        float(item["db"]) for item in with_envelope  # type: ignore[arg-type]
    }
    assert len(with_envelope) >= 3
    assert -28.0 in envelope_dbs
    assert any(value > -28.0 for value in envelope_dbs)

    continuous_bins = [-20.0] * 2400
    continuous_envelope = AudioEnvelope(
        noise_floor_db=-55.0,
        rms_db_10ms=continuous_bins,
    )
    continuous = build_ducking_keyframes(
        0.0,
        24.0,
        [(0.0, 24.0)],
        fps_num=30,
        fps_den=1,
        base_gain_db=-18.0,
        duck_gain_db=-28.0,
        ducking_mode="tight_adaptive",
        audio_envelope=continuous_envelope,
    )
    assert {float(item["db"]) for item in continuous} == {-28.0}  # type: ignore[arg-type]


def test_suggest_audio_cues_covers_all_visual_entries_without_large_gaps() -> None:
    transcript = _transcript(
        [_sentence(0, 0.0, 4.0, "abertura do video completa")],
        duration=180.0,
    )
    broll = StageManifest(
        stage="broll",
        base_video="/tmp/x.mp4",
        assets=[
            AssetEntry(
                asset_id=f"b{index}",
                stage="broll",
                kind="video",
                path=f"/tmp/b{index}.mp4",
                start_sec=start,
                end_sec=start + 4.0,
                duration_sec=4.0,
                z_hint=10,
                approved=True,
            )
            for index, start in enumerate((10.0, 50.0))
        ],
        created_at_utc="2026-01-01T00:00:00Z",
    )
    motion = StageManifest(
        stage="motion",
        base_video="/tmp/x.mp4",
        assets=[
            AssetEntry(
                asset_id=f"m{index}",
                stage="motion",
                kind="video",
                path=f"/tmp/m{index}.webm",
                start_sec=start,
                end_sec=start + 4.0,
                duration_sec=4.0,
                z_hint=20,
                approved=True,
                meta={"template": "kpi_counter"},
            )
            for index, start in enumerate((90.0, 130.0))
        ],
        created_at_utc="2026-01-01T00:00:00Z",
    )
    cues = suggest_audio_cues(
        transcript,
        broll_manifest=broll,
        motion_manifest=motion,
        max_sfx=12,
        min_sfx_gap_sec=6.0,
    )
    sfx = sorted(
        (cue for cue in cues if cue.kind == "sfx"),
        key=lambda cue: cue.start_sec,
    )
    starts = [cue.start_sec for cue in sfx]
    assert {10.0, 50.0, 90.0, 130.0} <= set(starts)
    for previous, following in zip(starts, starts[1:], strict=False):
        assert following - previous >= 4.0 - 1e-6
        assert following - previous <= 35.0 + 1e-6


def test_ducking_continuous_90s_has_zero_periodic_bumps() -> None:
    from vf_core.contracts import AudioEnvelope

    envelope = AudioEnvelope(
        noise_floor_db=-55.0,
        rms_db_10ms=[-20.0] * 9000,
    )
    keyframes = build_ducking_keyframes(
        0.0,
        90.0,
        [(0.0, 90.0)],
        fps_num=30,
        fps_den=1,
        base_gain_db=-18.0,
        duck_gain_db=-30.0,
        ducking_mode="tight_adaptive",
        breath_points_sec=[30.0, 60.0],
        audio_envelope=envelope,
    )
    assert keyframes
    assert {float(item["db"]) for item in keyframes} == {-30.0}  # type: ignore[arg-type]
    for forbidden in (30.0, 60.0):
        frame = int(round(forbidden * 30.0))
        nearby = [
            float(item["db"])  # type: ignore[arg-type]
            for item in keyframes
            if abs(int(item["frame_offset"]) - frame) <= 30  # type: ignore[arg-type]
        ]
        assert not nearby or all(db == -30.0 for db in nearby)


def test_ducking_loop_segment_start_clamps_to_active_envelope() -> None:
    from vf_core.contracts import AudioEnvelope

    envelope = AudioEnvelope(
        noise_floor_db=-55.0,
        rms_db_10ms=[-20.0] * 6000,
    )
    keyframes = build_ducking_keyframes(
        30.0,
        30.0,
        [(0.0, 90.0)],
        fps_num=30,
        fps_den=1,
        base_gain_db=-18.0,
        duck_gain_db=-28.0,
        ducking_mode="tight_adaptive",
        audio_envelope=envelope,
    )
    assert keyframes
    assert keyframes[0]["frame_offset"] == 0
    assert float(keyframes[0]["db"]) == -28.0  # type: ignore[arg-type]
    assert float(keyframes[-1]["db"]) == -28.0  # type: ignore[arg-type]


def test_ducking_short_real_envelope_breath_lifts_smoothly_only_in_pause() -> None:
    from vf_core.contracts import AudioEnvelope

    # 0-10 s speech, 0.30 s real breath, 10.3-20 s speech.
    bins = [-20.0] * 1000 + [-60.0] * 30 + [-20.0] * 970
    envelope = AudioEnvelope(noise_floor_db=-55.0, rms_db_10ms=bins)
    keyframes = build_ducking_keyframes(
        0.0,
        20.0,
        [(0.0, 20.0)],
        fps_num=30,
        fps_den=1,
        base_gain_db=-18.0,
        duck_gain_db=-28.0,
        ducking_mode="tight_adaptive",
        audio_envelope=envelope,
    )
    dbs = [float(item["db"]) for item in keyframes]  # type: ignore[arg-type]
    assert -28.0 in dbs
    assert max(dbs) == pytest.approx(-23.5)
    for item in keyframes:
        frame = int(item["frame_offset"])  # type: ignore[arg-type]
        db = float(item["db"])  # type: ignore[arg-type]
        if db > -28.0:
            assert 300 <= frame <= 309  # inside the 10.0-10.3 s breath


def test_continuous_music_wav_150s_has_no_microfade_stutter(tmp_path: Path) -> None:
    import wave as wav_module

    from vf_audio.pipeline import (
        _clean_music_fade_seconds,
        _render_continuous_music_wav,
    )

    source = tmp_path / "music_60s.wav"
    rate = 48000
    frames = 60 * rate
    t = np.arange(frames, dtype=np.float64) / rate
    tone = (0.25 * np.sin(2.0 * np.pi * 220.0 * t) * 32767.0).astype("<i2")
    stereo = np.repeat(tone.reshape(-1, 1), 2, axis=1)
    with wav_module.open(str(source), "wb") as writer:
        writer.setnchannels(2)
        writer.setsampwidth(2)
        writer.setframerate(rate)
        writer.writeframes(stereo.tobytes())
    dest = tmp_path / "music_continuous.wav"
    rendered = _render_continuous_music_wav(
        source,
        dest,
        duration_sec=150.0,
        crossfade_sec=1.5,
    )
    with wav_module.open(str(rendered), "rb") as reader:
        duration = reader.getnframes() / float(reader.getframerate())
        raw = reader.readframes(reader.getnframes())
    assert duration >= 150.0
    pcm = np.frombuffer(raw, dtype="<i2").reshape(-1, 2).astype(np.float64)
    # Energy stays continuous in the crossfaded seam zone (no 33 ms hole).
    seam_start = int(round(58.5 * rate))
    window = pcm[seam_start : seam_start + int(0.10 * rate), 0]
    assert float(np.sqrt(np.mean(window * window))) > 1000.0
    assert _clean_music_fade_seconds(0.033) == 0.0
    assert _clean_music_fade_seconds(0.35) == pytest.approx(0.35)


def test_suggest_audio_cues_gap_gt28_uses_camera_fx_events() -> None:
    transcript = _transcript(
        [_sentence(0, 0.0, 4.0, "abertura do video completa")],
        duration=180.0,
    )
    broll = StageManifest(
        stage="broll",
        base_video="/tmp/x.mp4",
        assets=[
            AssetEntry(
                asset_id=f"b{index}",
                stage="broll",
                kind="video",
                path=f"/tmp/b{index}.mp4",
                start_sec=start,
                end_sec=start + 4.0,
                duration_sec=4.0,
                z_hint=10,
                approved=True,
            )
            for index, start in enumerate((10.0, 50.0))
        ],
        created_at_utc="2026-01-01T00:00:00Z",
    )
    motion = StageManifest(
        stage="motion",
        base_video="/tmp/x.mp4",
        assets=[
            AssetEntry(
                asset_id=f"m{index}",
                stage="motion",
                kind="video",
                path=f"/tmp/m{index}.webm",
                start_sec=start,
                end_sec=start + 4.0,
                duration_sec=4.0,
                z_hint=20,
                approved=True,
                meta={"template": "kpi_counter"},
            )
            for index, start in enumerate((90.0, 130.0))
        ],
        created_at_utc="2026-01-01T00:00:00Z",
        meta={
            "v1_camera_fx": [
                {
                    "start_sec": 70.0,
                    "end_sec": 72.0,
                    "effect": "drop_in",
                },
                {
                    "start_sec": 110.0,
                    "end_sec": 112.0,
                    "effect": "punch_in",
                },
            ]
        },
    )
    cues = suggest_audio_cues(
        transcript,
        broll_manifest=broll,
        motion_manifest=motion,
        max_sfx=12,
        min_sfx_gap_sec=6.0,
    )
    sfx = sorted(
        (cue for cue in cues if cue.kind == "sfx"),
        key=lambda cue: cue.start_sec,
    )
    starts = [cue.start_sec for cue in sfx]
    assert 70.0 in starts
    assert 110.0 in starts
    assert all(
        cue.reason == "motion_camera_fx"
        for cue in sfx
        if abs(cue.start_sec - 70.0) < 1e-6
        or abs(cue.start_sec - 110.0) < 1e-6
    )
    assert all(
        following - previous >= 4.0 - 1e-6
        for previous, following in zip(starts, starts[1:], strict=False)
    )
    assert all(
        following - previous <= 32.0 + 1e-6
        for previous, following in zip(starts, starts[1:], strict=False)
    )



def test_stitch_clips_wav_overlap_uses_exact_sample_trim(tmp_path: Path) -> None:
    import wave

    from vf_audio import dialogue as dialogue_module

    source = tmp_path / "source_48k.wav"
    sample_rate = 48000
    source_frames = sample_rate * 2
    frames = np.arange(source_frames, dtype=np.int64)
    left = (frames % 30000).astype("<i2")
    right = ((frames * 3) % 30000).astype("<i2")
    stereo = np.column_stack([left, right]).astype("<i2").reshape(-1)
    with wave.open(str(source), "wb") as writer:
        writer.setnchannels(2)
        writer.setsampwidth(2)
        writer.setframerate(sample_rate)
        writer.writeframes(stereo.tobytes())
    clips = [
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=0,
            source_in_frame=0,
            duration_frames=15,
        ),
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=14,
            source_in_frame=30,
            duration_frames=15,
        ),
    ]
    dest = tmp_path / "stitched.wav"
    expected_samples = dialogue_module._stitch_clips_wav(
        source,
        clips,
        dest,
        fps_num=30,
        fps_den=1,
    )
    assert expected_samples == 29 * 1600
    with wave.open(str(dest), "rb") as reader:
        data = np.frombuffer(
            reader.readframes(reader.getnframes()),
            dtype="<i2",
        ).reshape(-1, 2)
    check_position = 15 * 1600 + 500
    expected_source_frame = 30 * 1600 + 1600 + 500
    assert int(data[check_position, 0]) == expected_source_frame % 30000
    assert int(data[check_position, 1]) == (expected_source_frame * 3) % 30000


def test_build_normalized_dialogue_wav_calls_measure_loudness_once(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_audio import dialogue as dialogue_module

    monkeypatch.setenv("VF_STUDIO_VIDEO_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.delenv("VF_STUDIO_DISABLE_SHARED_CACHE", raising=False)
    video = _make_video(tmp_path / "measure_once.mp4", seconds=2.0, volume_db=-7)
    base = base_timeline_from_video(video)
    dest = tmp_path / "measure_once.wav"
    calls = {"measure": 0}
    original_measure = dialogue_module.measure_loudness

    def counting_measure(path: Path) -> tuple[float, float]:
        calls["measure"] += 1
        return original_measure(path)

    monkeypatch.setattr(dialogue_module, "measure_loudness", counting_measure)
    built = build_normalized_dialogue_wav(base, dest, voice_polish="off")

    assert dest.is_file()
    assert calls["measure"] == 1
    assert built["measured_lufs"] is not None
