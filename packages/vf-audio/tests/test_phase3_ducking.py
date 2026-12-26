from __future__ import annotations

import wave
from pathlib import Path

import numpy as np
import pytest
from vf_core.contracts import (
    AudioEnvelope,
    EditedSentence,
    EditedTranscript,
    EditedWord,
)

from vf_audio.ducking import (
    build_audio_envelope_from_wav,
    build_ducking_keyframes,
    build_speech_intervals,
)


def _sentence(
    sentence_id: int,
    start: float,
    end: float,
    text: str,
) -> EditedSentence:
    tokens = text.split()
    share = (end - start) / max(1, len(tokens))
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


def test_build_audio_envelope_from_wav_and_ducking_pauses(
    tmp_path: Path,
) -> None:
    path = tmp_path / "dialogue.wav"
    rate = 48000
    duration = 2.4
    total = int(duration * rate)
    samples = np.zeros(total, dtype=np.float64)
    t = np.arange(int(0.5 * rate), dtype=np.float64) / rate
    tone = 0.4 * np.sin(2.0 * np.pi * 220.0 * t)
    samples[: len(tone)] = tone
    start = int(1.7 * rate)
    samples[start : start + len(tone)] = tone
    with wave.open(str(path), "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(2)
        writer.setframerate(rate)
        writer.writeframes(
            np.rint(samples * 32767.0).astype("<i2").tobytes()
        )
    envelope = build_audio_envelope_from_wav(path)
    assert envelope.hop_ms == 10
    assert len(envelope.rms_db_10ms) == pytest.approx(240, abs=1)
    assert envelope.noise_floor_db < -40.0
    transcript = EditedTranscript(
        source_video="/tmp/source.mp4",
        width=1280,
        height=720,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=duration,
        sentences=[_sentence(0, 0.0, duration, "fala continua")],
    )
    intervals = build_speech_intervals(
        transcript,
        audio_envelope=envelope,
    )
    assert len(intervals) >= 2
    keyframes = build_ducking_keyframes(
        0.0,
        duration,
        [(0.0, duration)],
        fps_num=30,
        fps_den=1,
        base_gain_db=-18.0,
        duck_gain_db=-28.0,
        audio_envelope=envelope,
    )
    assert len(keyframes) >= 3
    dbs = {float(item["db"]) for item in keyframes}  # type: ignore[arg-type]
    assert -18.0 in dbs
    assert -28.0 in dbs


def test_long_music_tiles_get_local_ducking_from_global_envelope() -> None:
    total_sec = 580.0
    hop_sec = 0.01
    bins = [-20.0] * int(total_sec * 100)
    pause_windows = [
        (50.0, 55.0),
        (150.0, 155.0),
        (300.0, 305.0),
        (420.0, 425.0),
        (560.0, 565.0),
    ]
    for start, end in pause_windows:
        for index in range(int(start / hop_sec), int(end / hop_sec)):
            bins[index] = -80.0
    envelope = AudioEnvelope(
        sample_rate=16000,
        hop_ms=10,
        noise_floor_db=-70.0,
        rms_db_10ms=bins,
    )
    for tile_start, tile_duration, pause_start, pause_end in (
        (0.0, 290.0, 50.0, 55.0),
        (290.0, 290.0, 300.0, 305.0),
    ):
        keyframes = build_ducking_keyframes(
            tile_start,
            tile_duration,
            [(0.0, total_sec)],
            fps_num=30,
            fps_den=1,
            base_gain_db=-18.0,
            duck_gain_db=-28.0,
            audio_envelope=envelope,
        )
        assert len(keyframes) > 2
        offsets = [int(item["frame_offset"]) for item in keyframes]  # type: ignore[arg-type]
        assert offsets[0] == 0
        assert offsets == sorted(set(offsets))
        assert max(offsets) <= round(tile_duration * 30) - 1
        dbs = [float(item["db"]) for item in keyframes]  # type: ignore[arg-type]
        assert -28.0 in dbs
        assert -18.0 in dbs
        start_frame = int(
            round((pause_start - tile_start) * 30)
        )
        end_frame = int(round((pause_end - tile_start) * 30))
        pause_dbs = [
            float(item["db"])  # type: ignore[arg-type]
            for item in keyframes
            if start_frame <= int(item["frame_offset"]) <= end_frame  # type: ignore[arg-type]
        ]
        assert any(db >= -18.0 - 1e-6 for db in pause_dbs)


def test_ducking_falls_back_to_transcript_when_envelope_has_no_pauses() -> None:
    bins = [-20.0] * 2000
    envelope = AudioEnvelope(
        sample_rate=16000,
        hop_ms=10,
        noise_floor_db=-30.0,
        rms_db_10ms=bins,
    )
    transcript = EditedTranscript(
        source_video="/tmp/source.mp4",
        width=1280,
        height=720,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=20.0,
        sentences=[
            _sentence(0, 0.0, 4.0, "primeira fala"),
            _sentence(1, 8.0, 12.0, "segunda fala"),
            _sentence(2, 16.0, 19.0, "terceira fala"),
        ],
    )
    intervals = build_speech_intervals(
        transcript,
        audio_envelope=envelope,
    )
    assert intervals == [(0.0, 4.0), (8.0, 12.0), (16.0, 19.0)]
    keyframes = build_ducking_keyframes(
        0.0,
        20.0,
        intervals,
        fps_num=30,
        fps_den=1,
        base_gain_db=-18.0,
        duck_gain_db=-28.0,
        audio_envelope=envelope,
    )
    dbs = [float(item["db"]) for item in keyframes]  # type: ignore[arg-type]
    assert -18.0 in dbs
    assert -28.0 in dbs
    assert len(keyframes) > 2


def _write_test_wav(
    path: Path,
    *,
    seconds: float,
    freq: float = 440.0,
    amplitude: float = 0.2,
    sample_rate: int = 48000,
    channels: int = 2,
) -> Path:
    frames = max(1, int(round(seconds * sample_rate)))
    t = np.arange(frames, dtype=np.float64) / sample_rate
    signal = amplitude * np.sin(2.0 * np.pi * freq * t)
    data = np.repeat(signal[:, None], channels, axis=1)
    pcm = np.rint(np.clip(data, -1.0, 1.0) * 32767.0).astype("<i2")
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as writer:
        writer.setnchannels(channels)
        writer.setsampwidth(2)
        writer.setframerate(sample_rate)
        writer.writeframes(pcm.tobytes())
    return path


def _long_audio_job(
    tmp_path: Path,
    *,
    duration: float,
    name: str = "job",
    channel_profile: str = "",
) -> Path:
    from vf_core.contracts import JobState, write_json_atomic
    from vf_core.envelope import BaseTimeline
    from vf_core.kdenlive import (
        KdenliveAsset,
        KdenliveClipItem,
        KdenliveProfile,
        KdenliveTrackSpec,
    )

    work = tmp_path / name
    work.mkdir(parents=True, exist_ok=True)
    video = work / "source.mp4"
    video.write_bytes(b"fake audio source video")
    frames = max(1, int(round(duration * 30)))
    clip = KdenliveClipItem(
        asset_id="source",
        timeline_in_frame=0,
        source_in_frame=0,
        duration_frames=frames,
        av_group_key="cut-1",
    )
    base = BaseTimeline(
        source_video=str(video.resolve()),
        edited_duration_sec=duration,
        profile=KdenliveProfile(
            width=320,
            height=180,
            fps_num=30,
            fps_den=1,
        ),
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(video.resolve()),
                kind="video",
                duration_frames=frames,
                width=320,
                height=180,
                fps_num=30,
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
    transcript = EditedTranscript(
        source_video=str(video.resolve()),
        width=320,
        height=180,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=duration,
        sentences=[_sentence(0, 2.0, 4.0, "fala de teste")],
    )
    transcript_path = work / "edited_transcript.json"
    write_json_atomic(transcript_path, transcript)
    job = JobState(
        job_id=name,
        project_dir=str(work),
        source_video=str(video.resolve()),
        base_video="",
        base_timeline_path=str(base_path.resolve()),
        edited_transcript_path=str(transcript_path.resolve()),
        channel_profile=channel_profile,
        completed_stages=["cut"],
        manifests={},
    )
    job_path = work / "job_state.json"
    write_json_atomic(job_path, job)
    return job_path


def test_long_video_auto_rotates_catalog_music_with_2s_crossfade(
    tmp_path: Path,
) -> None:
    import json

    from vf_core.contracts import StageManifest, read_json_model

    from vf_audio.pipeline import apply_audio_project

    job_path = _long_audio_job(tmp_path, duration=300.0, name="long_music_job")
    work = job_path.parent
    tone_a = _write_test_wav(work / "music_a.wav", seconds=2.0, freq=220.0)
    tone_b = _write_test_wav(work / "music_b.wav", seconds=2.0, freq=330.0)
    catalog = {
        "mus-a": {
            "candidate_id": "mus-a",
            "kind": "music",
            "provider": "local",
            "title": "Trilha A",
            "creator": "Estudio",
            "license": "local_curated",
            "license_safe": True,
            "approved": True,
            "local_path": str(tone_a.resolve()),
            "duration_sec": 2.0,
        },
        "mus-b": {
            "candidate_id": "mus-b",
            "kind": "music",
            "provider": "local",
            "title": "Trilha B",
            "creator": "Estudio",
            "license": "local_curated",
            "license_safe": True,
            "approved": True,
            "local_path": str(tone_b.resolve()),
            "duration_sec": 2.0,
        },
    }
    (work / "audio_catalog.json").write_text(
        json.dumps(catalog),
        encoding="utf-8",
    )
    result = apply_audio_project(
        output_dir=tmp_path / "long_rotation_out",
        job_state_path=job_path,
        normalize_dialogue=False,
        generate_review_html=False,
        record_vault_use=False,
    )
    assert result.music_count >= 2
    assert result.ducking_mode == "tight_adaptive"
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    replay = manifest.meta["replay_spec"]
    assert replay["crossfade_sec"] == pytest.approx(2.0)
    tracks = replay["music_tracks"]
    assert isinstance(tracks, list) and len(tracks) >= 2
    candidate_ids = [str(item["candidate_id"]) for item in tracks]
    assert len(set(candidate_ids)) >= 2
    assert candidate_ids[0] != candidate_ids[1]
    music_assets = sorted(
        (asset for asset in manifest.assets if asset.kind == "music"),
        key=lambda asset: float(asset.start_sec),
    )
    assert len(music_assets) >= 2
    assert len({asset.path for asset in music_assets}) >= 2
    overlap = float(music_assets[0].end_sec) - float(music_assets[1].start_sec)
    assert overlap == pytest.approx(2.0, abs=0.05)
    assert int(music_assets[0].meta["fade_out_frames"]) == 60
    assert int(music_assets[1].meta["fade_in_frames"]) == 60
    for asset in music_assets:
        assert asset.meta["volume_keyframes"]


def test_long_video_single_catalog_music_keeps_smooth_loop(
    tmp_path: Path,
) -> None:
    import json

    from vf_core.contracts import StageManifest, read_json_model

    from vf_audio.pipeline import apply_audio_project

    job_path = _long_audio_job(tmp_path, duration=300.0, name="single_music_job")
    work = job_path.parent
    tone = _write_test_wav(work / "only.wav", seconds=2.0, freq=220.0)
    (work / "audio_catalog.json").write_text(
        json.dumps(
            {
                "only": {
                    "candidate_id": "only",
                    "kind": "music",
                    "provider": "vf_vault",
                    "title": "Unica",
                    "license": "local_curated",
                    "license_safe": True,
                    "approved": True,
                    "local_path": str(tone.resolve()),
                    "duration_sec": 2.0,
                    "asset_id": 7,
                }
            }
        ),
        encoding="utf-8",
    )
    result = apply_audio_project(
        output_dir=tmp_path / "long_single_out",
        job_state_path=job_path,
        normalize_dialogue=False,
        generate_review_html=False,
        record_vault_use=False,
    )
    assert result.music_count == 1
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    music_assets = [asset for asset in manifest.assets if asset.kind == "music"]
    assert len(music_assets) == 1
    assert Path(music_assets[0].path).name.endswith("_tiled.wav")
    assert float(music_assets[0].end_sec) == pytest.approx(300.0, abs=0.5)


def test_dialogue_loudness_guard_adjusts_out_of_range_wav(
    tmp_path: Path,
) -> None:
    from vf_audio.pipeline import (
        _adjust_dialogue_wav_loudness,
        _dialogue_loudness_conforms,
        _measure_dialogue_wav_fast,
    )

    quiet = _write_test_wav(
        tmp_path / "quiet.wav",
        seconds=2.0,
        freq=440.0,
        amplitude=0.08,
    )
    quiet_lufs, quiet_peak = _measure_dialogue_wav_fast(quiet)
    assert quiet_lufs is not None and quiet_lufs < -18.0
    assert quiet_peak is not None
    assert _dialogue_loudness_conforms(quiet_lufs, quiet_peak) is False
    fixed_lufs, fixed_peak = _adjust_dialogue_wav_loudness(
        quiet,
        measured_lufs=quiet_lufs,
        target_lufs=-16.0,
    )
    assert fixed_lufs is not None and fixed_peak is not None
    assert -18.0 <= fixed_lufs <= -14.0
    assert fixed_peak <= -1.0
    assert _dialogue_loudness_conforms(fixed_lufs, fixed_peak) is True

    loud = _write_test_wav(
        tmp_path / "loud.wav",
        seconds=2.0,
        freq=440.0,
        amplitude=0.95,
    )
    loud_lufs, loud_peak = _measure_dialogue_wav_fast(loud)
    assert loud_lufs is not None and loud_lufs > -14.0
    assert loud_peak is not None and loud_peak > -1.0
    fixed_loud_lufs, fixed_loud_peak = _adjust_dialogue_wav_loudness(
        loud,
        measured_lufs=loud_lufs,
        target_lufs=-16.0,
    )
    assert fixed_loud_lufs is not None and fixed_loud_peak is not None
    assert -18.0 <= fixed_loud_lufs <= -14.0
    assert fixed_loud_peak <= -1.0


def test_silent_dialogue_marks_target_not_reached_with_warning(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_audio import pipeline as audio_pipeline

    job_path = _long_audio_job(tmp_path, duration=2.0, name="silent_job")

    def fake_build(base, dest, **_kwargs):
        _ = base
        _write_test_wav(dest, seconds=2.0, amplitude=0.0, channels=2)
        return {
            "path": str(Path(dest).resolve()),
            "measured_lufs": None,
            "true_peak_dbtp": None,
        }

    monkeypatch.setattr(
        audio_pipeline,
        "build_normalized_dialogue_wav",
        fake_build,
    )
    result = audio_pipeline.apply_audio_project(
        output_dir=tmp_path / "silent_out",
        job_state_path=job_path,
        normalize_dialogue=True,
        dialogue_mode="normalized_wav",
        generate_review_html=False,
        record_vault_use=False,
    )
    assert result.dialogue_gain_db == 0.0
    assert result.target_reached is False
    assert "dialogue_lufs_target_not_reached" in result.warnings
    manifest = __import__("json").loads(
        Path(result.manifest_path).read_text(encoding="utf-8")
    )
    assert manifest["meta"]["target_reached"] is False
