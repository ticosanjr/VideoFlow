from __future__ import annotations

import json
import math
import subprocess
import wave
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pytest
from vf_core.audio import measure_loudness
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

from vf_audio.pipeline import apply_audio_project, render_audio_kdenlive

WIDTH = 1280
HEIGHT = 720
FPS = 30


def _make_video(
    path: Path,
    *,
    seconds: float = 6.0,
    speech: bool = True,
) -> Path:
    ffmpeg = find_ffmpeg()
    path.parent.mkdir(parents=True, exist_ok=True)
    if speech:
        audio_input = [
            "-f",
            "lavfi",
            "-i",
            f"sine=frequency=440:sample_rate=48000:duration={seconds}",
        ]
        audio_filter = [
            "-af",
            "volume=-7dB,volume=enable='between(t,2,4)':eval=frame",
        ]
    else:
        audio_input = [
            "-f",
            "lavfi",
            "-i",
            "anullsrc=channel_layout=mono:sample_rate=48000",
        ]
        audio_filter = []
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"color=c=blue:s={WIDTH}x{HEIGHT}:d={seconds}:r={FPS}",
            *audio_input,
            *audio_filter,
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
        stage="audio_e2e_video",
    )
    return path


def _make_tone_wav(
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
        stage="audio_e2e_tone",
    )
    return path


def _transcript(video: Path) -> EditedTranscript:
    words = [
        EditedWord(
            word="fala",
            edited_start_sec=2.0,
            edited_end_sec=3.0,
            source_start_sec=2.0,
            source_end_sec=3.0,
        ),
        EditedWord(
            word="simulada",
            edited_start_sec=3.0,
            edited_end_sec=4.0,
            source_start_sec=3.0,
            source_end_sec=4.0,
        ),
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
                edited_end_sec=4.0,
                source_start_sec=2.0,
                source_end_sec=4.0,
                text="fala simulada",
                words=words,
            )
        ],
    )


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
                ("Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"),
                ("Dialogue: 0,0:00:02.00,0:00:04.00,Test,,0,0,0,,FALA SIMULADA"),
                "",
            ]
        ),
        encoding="utf-8",
    )
    return path


def _job(
    tmp_path: Path,
    video: Path,
    *,
    with_layers: bool,
) -> tuple[Path, Path]:
    work = tmp_path / "job"
    work.mkdir(parents=True, exist_ok=True)
    frames = 180
    clip = KdenliveClipItem(
        asset_id="source",
        timeline_in_frame=0,
        source_in_frame=0,
        duration_frames=frames,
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
                duration_frames=frames,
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
    transcript_path = work / "edited_transcript.json"
    write_json_atomic(transcript_path, _transcript(video))
    manifests: dict[str, str] = {}
    completed = ["cut"]
    if with_layers:
        ass_path = _write_ass(work / "captions.ass")
        captions = StageManifest(
            stage="captions",
            base_video=str(video.resolve()),
            assets=[
                AssetEntry(
                    asset_id="captions_ass",
                    stage="captions",
                    kind="subtitle",
                    path=str(ass_path.resolve()),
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
        broll_file = work / "broll_dummy.mp4"
        broll_file.write_bytes(b"dummy broll")
        broll = StageManifest(
            stage="broll",
            base_video=str(video.resolve()),
            assets=[
                AssetEntry(
                    asset_id="broll_one",
                    stage="broll",
                    kind="video",
                    path=str(broll_file.resolve()),
                    start_sec=0.5,
                    end_sec=2.0,
                    duration_sec=1.5,
                    meta={"asset_duration_frames": 90},
                )
            ],
            created_at_utc=datetime.now(UTC).isoformat(),
        )
        broll_path = work / "manifests" / "broll.json"
        write_json_atomic(broll_path, broll)
        manifests = {
            "captions": str(captions_path.resolve()),
            "broll": str(broll_path.resolve()),
        }
        completed.extend(["captions", "broll"])
    job = JobState(
        job_id="audio-job",
        project_dir=str(work),
        source_video=str(video.resolve()),
        base_video="",
        base_timeline_path=str(base_path.resolve()),
        edited_transcript_path=str(transcript_path.resolve()),
        completed_stages=completed,
        manifests=manifests,
    )
    job_path = work / "job_state.json"
    write_json_atomic(job_path, job)
    return job_path, ass_path if with_layers else work / "captions.ass"


def _xml_property(element: ET.Element, name: str) -> str:
    prop = element.find(f"property[@name='{name}']")
    return prop.text if prop is not None and prop.text is not None else ""


def _extract_audio(path: Path) -> np.ndarray:
    ffmpeg = find_ffmpeg()
    completed = subprocess.run(
        [
            ffmpeg,
            "-v",
            "error",
            "-i",
            str(path),
            "-vn",
            "-ac",
            "1",
            "-ar",
            "48000",
            "-f",
            "f32le",
            "-",
        ],
        check=True,
        capture_output=True,
        timeout=120,
    )
    return np.frombuffer(completed.stdout, dtype=np.float32).copy()


def _rms_db_between(
    samples: np.ndarray,
    start_sec: float,
    end_sec: float,
) -> float:
    start = int(start_sec * 48000)
    end = int(end_sec * 48000)
    window = samples[start:end]
    rms = float(np.sqrt(np.mean(np.square(window))))
    return 20.0 * math.log10(max(rms, 1e-12))


@pytest.mark.integration
def test_apply_audio_cumulative_envelope_no_mp4(
    tmp_path: Path,
) -> None:
    video = _make_video(tmp_path / "base.mp4", speech=True)
    music_wav = _make_tone_wav(
        tmp_path / "music.wav",
        seconds=3.0,
        freq=220,
    )
    sfx_wav = _make_tone_wav(
        tmp_path / "whoosh.wav",
        seconds=0.5,
        freq=880,
    )
    job_path, ass_path = _job(tmp_path, video, with_layers=True)
    output = tmp_path / "audio out"
    result = apply_audio_project(
        output_dir=output,
        job_state_path=job_path,
        music=[
            {
                "asset_id": "music_bed",
                "local_path": str(music_wav),
                "loop": True,
                "base_gain_db": -18.0,
                "duck_gain_db": -30.0,
                "fade_in_sec": 0.2,
                "fade_out_sec": 0.2,
                "title": "Cama musical",
            }
        ],
        sfx=[
            {
                "asset_id": "whoosh_sfx",
                "local_path": str(sfx_wav),
                "at_sec": 1.5,
                "gain_db": -10.0,
                "reason": "whoosh soft",
            }
        ],
        normalize_dialogue=True,
    )
    assert not list(output.rglob("*.mp4"))
    assert result.music_count == 1
    assert result.sfx_count == 1
    assert result.approved_count == 2
    assert result.dialogue_gain_db is not None
    assert result.dialogue_mode_used in {"track_gain", "normalized_wav"}
    assert result.measured_lufs is not None
    assert Path(result.review_html_path).is_file()
    review = Path(result.review_html_path).read_text(encoding="utf-8")
    assert "Cama musical" in review
    assert "whoosh soft" in review

    job = read_json_model(Path(result.job_state_path), JobState)
    assert job.completed_stages == ["cut", "captions", "broll", "audio"]
    assert set(job.manifests) == {"captions", "broll", "audio"}
    for stage in ("captions", "broll"):
        manifest = read_json_model(
            Path(job.manifests[stage]),
            StageManifest,
        )
        assert manifest.stage == stage

    manifest = read_json_model(
        Path(result.manifest_path),
        StageManifest,
    )
    assert manifest.stage == "audio"
    assert manifest.meta["dialogue_gain_db"] == result.dialogue_gain_db
    assert manifest.meta["dialogue_mode"] == result.dialogue_mode_used
    assert manifest.meta["dialogue_wav_path"] == result.dialogue_wav_path
    assert manifest.meta["target_lufs"] == -16.0
    music_entries = [asset for asset in manifest.assets if asset.kind == "music"]
    sfx_entries = [asset for asset in manifest.assets if asset.kind == "sfx"]
    assert len(music_entries) == 1
    assert len(sfx_entries) == 1
    for entry in music_entries:
        assert Path(entry.path).is_file()
        assert Path(entry.path).name.endswith("_tiled.wav")
        assert entry.meta["volume_keyframes"]
        assert entry.meta["asset_duration_frames"] >= 180
    assert sfx_entries[0].meta["gain_db"] == -10.0
    for entry in music_entries:
        prepared_lufs, _tp = measure_loudness(Path(entry.path))
        # Bed is normalized to the dialogue target; placement gains
        # live in the absolute volume keyframes.
        assert prepared_lufs == pytest.approx(-16.0, abs=2.0)
        for frame in entry.meta["volume_keyframes"]:
            assert -30.0 <= float(frame["db"]) <= -18.0
    prepared = list((output / "assets" / "audio").glob("*.wav"))
    assert len(prepared) >= 2

    report = validate_kdenlive_file(Path(result.kdenlive_path))
    assert report["ok"] is True
    assert report["audio_tracks"] == 3
    assert report["video_tracks"] == 2
    assert report["subtitle_file"] == (f"{Path(result.kdenlive_path).name}.ass")

    root = ET.parse(result.kdenlive_path).getroot()
    gain_levels = {
        _xml_property(item, "level")
        for item in root.findall(".//tractor/filter")
        if _xml_property(item, "mlt_service") == "volume"
    }
    if result.dialogue_mode_used == "track_gain":
        assert f"{result.dialogue_gain_db:.2f}" in gain_levels
    else:
        assert result.dialogue_wav_path
        assert Path(result.dialogue_wav_path).is_file()

    # music loop segments share a single Project Bin asset
    producers = {element.get("id") or "": element for element in root if element.get("id")}
    main_bin = root.find("playlist[@id='main_bin']")
    assert main_bin is not None
    music_filename = Path(music_entries[0].path).name
    bin_hits = 0
    for entry in main_bin.findall("entry"):
        producer = producers.get(entry.get("producer") or "")
        if producer is not None and _xml_property(producer, "resource").endswith(music_filename):
            bin_hits += 1
    assert bin_hits == 1

    original = read_json_model(job_path, JobState)
    assert original.completed_stages == ["cut", "captions", "broll"]


@pytest.mark.integration
def test_ducking_rms_real_melt(tmp_path: Path) -> None:
    if find_melt() is None:
        pytest.skip(
            "melt executable not found; set VF_MELT_PATH or install "
            "Kdenlive to run the ducking render test"
        )
    video = _make_video(tmp_path / "silent.mp4", speech=False)
    music_wav = _make_tone_wav(
        tmp_path / "music.wav",
        seconds=6.0,
        freq=220,
    )
    job_path, _ass = _job(tmp_path, video, with_layers=False)
    output = tmp_path / "duck out"
    result = apply_audio_project(
        output_dir=output,
        job_state_path=job_path,
        music=[
            {
                "asset_id": "music_bed",
                "local_path": str(music_wav),
                "loop": True,
                "base_gain_db": -18.0,
                "duck_gain_db": -30.0,
                "fade_in_sec": 0.05,
                "fade_out_sec": 0.05,
            }
        ],
        normalize_dialogue=False,
        generate_review_html=False,
    )
    assert not list(output.rglob("*.mp4"))
    rendered = render_audio_kdenlive(
        Path(result.kdenlive_path),
        tmp_path / "ducked.mp4",
        mode="preview",
        use_nvenc=False,
    )
    samples = _extract_audio(Path(rendered.output_path))
    outside_db = _rms_db_between(samples, 0.3, 1.3)
    inside_db = _rms_db_between(samples, 2.5, 3.5)
    assert inside_db - outside_db <= -6.0


def test_apply_audio_validation_errors(tmp_path: Path) -> None:
    video = _make_video(tmp_path / "base.mp4", speech=True)
    tone = _make_tone_wav(tmp_path / "tone.wav", seconds=3.0, freq=220)
    job_path, _ass = _job(tmp_path, video, with_layers=False)

    with pytest.raises(ValueError, match="missing_audio_input"):
        apply_audio_project(
            output_dir=tmp_path / "missing-input",
            music=[
                {
                    "asset_id": "music_bed",
                    "local_path": str(tone),
                }
            ],
        )
    with pytest.raises(ValueError, match="empty_audio_plan"):
        apply_audio_project(
            output_dir=tmp_path / "empty",
            job_state_path=job_path,
            normalize_dialogue=False,
        )
    missing_output = tmp_path / "missing-asset"
    with pytest.raises(FileNotFoundError, match="audio_asset_missing"):
        apply_audio_project(
            output_dir=missing_output,
            job_state_path=job_path,
            music=[
                {
                    "asset_id": "music_bed",
                    "local_path": str(tmp_path / "missing.wav"),
                }
            ],
        )
    assert not missing_output.exists()
    with pytest.raises(ValueError, match="sfx_out_of_bounds"):
        apply_audio_project(
            output_dir=tmp_path / "sfx-out",
            job_state_path=job_path,
            sfx=[
                {
                    "asset_id": "whoosh_sfx",
                    "local_path": str(tone),
                    "at_sec": 6.0,
                }
            ],
            normalize_dialogue=False,
        )


def test_apply_audio_unapproved_music_and_long_track(
    tmp_path: Path,
) -> None:
    video = _make_video(tmp_path / "base.mp4", speech=False)
    long_tone = _make_tone_wav(
        tmp_path / "long.wav",
        seconds=8.0,
        freq=220,
    )
    job_path, _ass = _job(tmp_path, video, with_layers=False)
    rejected = apply_audio_project(
        output_dir=tmp_path / "rejected out",
        job_state_path=job_path,
        music=[
            {
                "asset_id": "music_bed",
                "local_path": str(long_tone),
                "approved": False,
                "title": "Musica rejeitada",
            }
        ],
        normalize_dialogue=False,
    )
    manifest = read_json_model(
        Path(rejected.manifest_path),
        StageManifest,
    )
    assert manifest.assets
    assert all(not asset.approved for asset in manifest.assets)
    assert len(manifest.assets) == 1
    assert manifest.assets[0].end_sec == 6.0
    report = validate_kdenlive_file(Path(rejected.kdenlive_path))
    assert report["ok"] is True
    assert report["audio_tracks"] == 1
    review = Path(rejected.review_html_path).read_text(encoding="utf-8")
    assert "Musica rejeitada" in review


def _make_crest_video(path: Path) -> Path:
    # Quiet continuous tone (about -29 LUFS) plus short full-scale
    # impulses every 0.5 s: integrated loudness stays low while the
    # true peak sits near -2 dBTP, so linear gain cannot reach -16 LUFS.
    import wave

    ffmpeg = find_ffmpeg()
    path.parent.mkdir(parents=True, exist_ok=True)
    sample_rate = 48000
    total_samples = sample_rate * 6
    moments = np.arange(total_samples) / sample_rate
    samples = 0.05 * np.sin(2 * np.pi * 440 * moments)
    impulse = 0.79 * np.exp(-np.arange(3) * 1.5)
    for start in range(0, total_samples, sample_rate // 2):
        samples[start : start + 3] += impulse
    samples = np.clip(samples, -1.0, 1.0)
    wav_path = path.with_suffix(".wav")
    with wave.open(str(wav_path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(sample_rate)
        handle.writeframes((samples * 32767).astype(np.int16).tobytes())
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=blue:s=320x180:d=6:r=30",
            "-i",
            str(wav_path),
            "-map",
            "0:v",
            "-map",
            "1:a",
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
        stage="audio_crest_video",
    )
    return path


def test_dialogue_auto_uses_normalized_wav_when_peak_limited(
    tmp_path: Path,
) -> None:
    video = _make_crest_video(tmp_path / "crest.mp4")
    job_path, _ass = _job(tmp_path, video, with_layers=False)
    output = tmp_path / "auto norm out"
    result = apply_audio_project(
        output_dir=output,
        job_state_path=job_path,
        normalize_dialogue=True,
        dialogue_mode="auto",
    )
    assert result.dialogue_mode_used == "normalized_wav"
    assert result.dialogue_gain_db == 0.0
    assert result.dialogue_wav_path.endswith("dialogue_a1_norm.wav")
    wav_path = Path(result.dialogue_wav_path)
    assert wav_path.is_file()
    measured_lufs, true_peak = measure_loudness(wav_path)
    assert -19.0 <= measured_lufs <= -13.0
    assert true_peak <= -1.0
    assert not list(output.rglob("*.mp4"))
    report = validate_kdenlive_file(Path(result.kdenlive_path))
    assert report["ok"] is True
    assert report["audio_clips"] == 1
    assert report["video_clips"] == 1


def test_normalized_and_voice_polish_skip_redundant_dialogue_measure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import vf_audio.pipeline as pipeline_module

    video = _make_video(tmp_path / "base.mp4", speech=True)
    job_path, _ass = _job(tmp_path, video, with_layers=False)
    measure_calls: list[object] = []
    build_calls: list[dict[str, object]] = []
    original_build = pipeline_module.build_normalized_dialogue_wav

    def fail_measure(*args: object, **kwargs: object) -> object:
        measure_calls.append((args, kwargs))
        raise AssertionError("measure_dialogue_gain_db should be skipped")

    def spy_build(*args: object, **kwargs: object) -> dict[str, object]:
        build_calls.append(dict(kwargs))
        return original_build(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(
        pipeline_module,
        "measure_dialogue_gain_db",
        fail_measure,
    )
    monkeypatch.setattr(
        pipeline_module,
        "build_normalized_dialogue_wav",
        spy_build,
    )
    explicit = apply_audio_project(
        output_dir=tmp_path / "normalized out",
        job_state_path=job_path,
        normalize_dialogue=True,
        dialogue_mode="normalized_wav",
        generate_review_html=False,
    )
    assert explicit.dialogue_mode_used == "normalized_wav"
    assert explicit.dialogue_gain_db == 0.0
    assert explicit.measured_lufs is not None
    assert explicit.true_peak_dbtp is not None
    assert explicit.dialogue_wav_path.endswith("dialogue_a1_norm.wav")
    assert len(build_calls) == 1
    assert measure_calls == []

    build_calls.clear()
    polished = apply_audio_project(
        output_dir=tmp_path / "voice polish out",
        job_state_path=job_path,
        normalize_dialogue=True,
        dialogue_mode="auto",
        voice_polish="broadcast",
        generate_review_html=False,
    )
    assert polished.dialogue_mode_used == "normalized_wav"
    assert polished.voice_polish == "broadcast"
    assert polished.measured_lufs is not None
    assert polished.true_peak_dbtp is not None
    assert polished.dialogue_wav_path.endswith("dialogue_a1_norm.wav")
    assert len(build_calls) == 1
    assert build_calls[0].get("voice_polish") == "broadcast"
    assert measure_calls == []


def test_dialogue_track_gain_peak_limited_misses_target(
    tmp_path: Path,
) -> None:
    video = _make_crest_video(tmp_path / "crest_track.mp4")
    job_path, _ass = _job(tmp_path, video, with_layers=False)
    output = tmp_path / "track gain out"

    result = apply_audio_project(
        output_dir=output,
        job_state_path=job_path,
        normalize_dialogue=True,
        dialogue_mode="track_gain",
    )

    assert result.dialogue_mode_used == "track_gain"
    assert result.measured_lufs is not None
    assert result.true_peak_dbtp is not None
    assert result.effective_lufs is not None
    assert result.effective_lufs <= -17.5
    assert result.target_reached is False
    assert "dialogue_lufs_target_not_reached" in result.warnings
    manifest = json.loads(Path(result.manifest_path).read_text(encoding="utf-8"))
    assert manifest["meta"]["target_reached"] is False
    assert manifest["meta"]["true_peak_dbtp"] is not None
    assert manifest["meta"]["effective_lufs"] is not None
    assert Path(result.kdenlive_path).name == "crest_track_final.kdenlive"
    assert (output / "stages" / "crest_track_audio.kdenlive").is_file()


def test_apply_audio_by_candidate_id(tmp_path: Path) -> None:
    video = _make_video(tmp_path / "base.mp4", speech=True)
    tone = _make_tone_wav(tmp_path / "tone.wav", seconds=1.5, freq=880)
    job_path, _ass = _job(tmp_path, video, with_layers=False)
    output = tmp_path / "candidate out"
    output.mkdir(parents=True)
    (output / "audio_catalog.json").write_text(
        json.dumps(
            {
                "sfx-whoosh-1": {
                    "local_path": str(tone.resolve()),
                    "kind": "sfx",
                    "provider": "openverse",
                    "title": "Whoosh transition",
                    "creator": "Ada Lovelace",
                    "license": "CC0",
                    "license_version": "",
                    "source_url": "https://ov.test/whoosh",
                    "duration_sec": 1.5,
                }
            }
        ),
        encoding="utf-8",
    )

    result = apply_audio_project(
        output_dir=output,
        job_state_path=job_path,
        sfx=[
            {
                "asset_id": "whoosh_sfx",
                "candidate_id": "sfx-whoosh-1",
                "at_sec": 0.5,
            }
        ],
        normalize_dialogue=False,
    )

    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    assert len(manifest.assets) == 1
    asset = manifest.assets[0]
    assert asset.kind == "sfx"
    assert asset.creator == "Ada Lovelace"
    assert asset.provider == "openverse"
    assert asset.license == "CC0"
    assert Path(asset.path).is_file()

    with pytest.raises(ValueError, match="audio_candidate_not_found"):
        apply_audio_project(
            output_dir=tmp_path / "candidate missing out",
            job_state_path=job_path,
            sfx=[
                {
                    "asset_id": "whoosh_sfx",
                    "candidate_id": "sfx-nao-existe",
                    "at_sec": 0.5,
                }
            ],
            normalize_dialogue=False,
        )


def test_music_loop_ducking_absolute_envelope(tmp_path: Path) -> None:
    video = _make_video(tmp_path / "base.mp4", speech=True)
    tone = _make_tone_wav(tmp_path / "tone.wav", seconds=0.8, freq=440)
    job_path, _ass = _job(tmp_path, video, with_layers=False)

    result = apply_audio_project(
        output_dir=tmp_path / "loops out",
        job_state_path=job_path,
        music=[
            {
                "asset_id": "music_bed",
                "local_path": str(tone),
                "loop": True,
                "base_gain_db": -18.0,
                "duck_gain_db": -30.0,
                "fade_in_sec": 0.05,
                "fade_out_sec": 0.05,
            }
        ],
        normalize_dialogue=False,
        generate_review_html=False,
    )

    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    music_assets = [asset for asset in manifest.assets if asset.kind == "music"]
    assert len(music_assets) == 1
    assert Path(music_assets[0].path).name.endswith("_tiled.wav")
    all_dbs = [
        float(frame["db"]) for asset in music_assets for frame in asset.meta["volume_keyframes"]
    ]
    assert all_dbs
    assert all(-30.0 <= db <= -18.0 for db in all_dbs)
    assert any(db == -30.0 for db in all_dbs)
    last_keyframes = music_assets[-1].meta["volume_keyframes"]
    assert float(last_keyframes[-1]["db"]) <= -18.0
    assert "music_ducking_no_speech_intervals" not in result.warnings


def test_apply_music_license_from_catalog_never_downgraded(
    tmp_path: Path,
) -> None:
    video = _make_video(tmp_path / "base.mp4", speech=True)
    tone = _make_tone_wav(tmp_path / "bed.wav", seconds=8.0, freq=220)
    job_path, _ass = _job(tmp_path, video, with_layers=False)
    output = tmp_path / "license out"
    output.mkdir(parents=True)
    (output / "audio_catalog.json").write_text(
        json.dumps(
            {
                "mus-1": {
                    "local_path": str(tone.resolve()),
                    "kind": "music",
                    "provider": "freesound",
                    "title": "Bed One",
                    "creator": "Ada Lovelace",
                    "license": "CC-BY",
                    "license_version": "4.0",
                    "source_url": "https://example.test/bed1",
                    "duration_sec": 8.0,
                },
                "mus-2": {
                    "local_path": str(tone.resolve()),
                    "kind": "music",
                    "provider": "local",
                    "title": "Bed Two",
                    "creator": "",
                    "license": "local_curated",
                    "license_version": "",
                    "source_url": "",
                    "duration_sec": 8.0,
                },
            }
        ),
        encoding="utf-8",
    )
    result = apply_audio_project(
        output_dir=output,
        job_state_path=job_path,
        music=[
            {
                "asset_id": "bed_one",
                "candidate_id": "mus-1",
                "local_path": str(tone),
                "start_sec": 0.0,
                "end_sec": 3.0,
            },
            {
                "asset_id": "bed_two",
                "candidate_id": "mus-2",
                "local_path": str(tone),
                "start_sec": 3.5,
                "end_sec": 5.5,
                "license": "CC-BY",
                "creator": "Explicit Creator",
            },
        ],
        normalize_dialogue=False,
    )
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    by_id = {asset.asset_id: asset for asset in manifest.assets}
    assert by_id["bed_one"].license == "CC-BY"
    assert by_id["bed_one"].creator == "Ada Lovelace"
    assert by_id["bed_one"].provider == "freesound"
    assert by_id["bed_one"].source_url == "https://example.test/bed1"
    assert by_id["bed_two"].license == "CC-BY"
    assert by_id["bed_two"].license != "local_curated"


def test_apply_sfx_dedup_prepares_reused_sound_once(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import vf_audio.pipeline as audio_pipeline

    video = _make_video(tmp_path / "base.mp4", speech=True)
    tone = _make_tone_wav(tmp_path / "whoosh.wav", seconds=1.5, freq=880)
    job_path, _ass = _job(tmp_path, video, with_layers=False)
    original_prepare = audio_pipeline.prepare_audio_wav
    prepare_calls = {"count": 0}

    def counting_prepare(*args, **kwargs):
        prepare_calls["count"] += 1
        return original_prepare(*args, **kwargs)

    monkeypatch.setattr(audio_pipeline, "prepare_audio_wav", counting_prepare)
    result = apply_audio_project(
        output_dir=tmp_path / "sfx dedup out",
        job_state_path=job_path,
        sfx=[
            {
                "asset_id": f"s{index}",
                "local_path": str(tone),
                "at_sec": at_sec,
            }
            for index, at_sec in enumerate((0.5, 2.0, 3.5))
        ],
        normalize_dialogue=False,
    )
    assert prepare_calls["count"] == 1
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    paths = [asset.path for asset in manifest.assets if asset.kind == "sfx"]
    assert len(paths) == 3
    assert len(set(paths)) == 1


def test_apply_sfx_dedup_project_bin_single_chain(tmp_path: Path) -> None:
    video = _make_video(tmp_path / "base.mp4", speech=True)
    tone = _make_tone_wav(tmp_path / "whoosh.wav", seconds=1.5, freq=880)
    job_path, _ass = _job(tmp_path, video, with_layers=False)
    output = tmp_path / "sfx bin dedup out"
    result = apply_audio_project(
        output_dir=output,
        job_state_path=job_path,
        sfx=[
            {
                "asset_id": "sfx_01",
                "local_path": str(tone),
                "at_sec": 0.5,
                "gain_db": -16.0,
                "max_duration_sec": 1.0,
            },
            {
                "asset_id": "sfx_09",
                "local_path": str(tone),
                "at_sec": 3.0,
                "gain_db": -20.0,
                "max_duration_sec": 2.0,
            },
        ],
        normalize_dialogue=False,
        generate_review_html=False,
    )
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    sfx_assets = [asset for asset in manifest.assets if asset.kind == "sfx"]
    assert len(sfx_assets) == 2
    paths = {Path(asset.path).resolve() for asset in sfx_assets}
    assert len(paths) == 1
    prepared_name = next(iter(paths)).name
    # Exactly one prepared SFX WAV exists (no sfx_09 copy with same hash).
    assert len(list(output.rglob("*.wav"))) == 1

    root = ET.parse(result.kdenlive_path).getroot()
    main_bin = root.find("playlist[@id='main_bin']")
    assert main_bin is not None
    chains = {
        element.get("id") or "": element
        for element in root
        if element.tag in {"chain", "producer"}
    }
    bin_sfx_chains = []
    for entry in main_bin.findall("entry"):
        producer = chains.get(entry.get("producer") or "")
        if producer is None:
            continue
        resource = _xml_property(producer, "resource")
        if resource.endswith(".wav"):
            bin_sfx_chains.append(resource)
    assert len(bin_sfx_chains) == 1
    assert bin_sfx_chains[0].endswith(prepared_name)


def test_apply_music_tracks_auto_balances_and_microfades(tmp_path: Path) -> None:
    video = _make_video(tmp_path / "base.mp4", speech=True)
    tone_a = _make_tone_wav(tmp_path / "bed_a.wav", seconds=2.0, freq=220)
    tone_b = _make_tone_wav(tmp_path / "bed_b.wav", seconds=2.0, freq=330)
    job_path, _ass = _job(tmp_path, video, with_layers=False)
    result = apply_audio_project(
        output_dir=tmp_path / "auto music tracks out",
        job_state_path=job_path,
        music_tracks=[
            {
                "asset_id": "music_01",
                "local_path": str(tone_a),
                "start_sec": 0.0,
                "end_sec": 0.0,
            },
            {
                "asset_id": "music_02",
                "local_path": str(tone_b),
                "start_sec": 0.0,
                "end_sec": 0.0,
            },
        ],
        normalize_dialogue=False,
    )
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    music_assets = [asset for asset in manifest.assets if asset.kind == "music"]
    assert music_assets
    spans: dict[str, float] = {}
    for asset in music_assets:
        base_id = asset.asset_id.rsplit("_s", 1)[0]
        spans[base_id] = spans.get(base_id, 0.0) + float(asset.duration_sec)
    assert spans["music_01"] == pytest.approx(3.0, abs=0.08)
    assert spans["music_02"] == pytest.approx(3.0, abs=0.08)
    track0_assets = sorted(
        (
            asset
            for asset in music_assets
            if asset.asset_id.startswith("music_01")
        ),
        key=lambda asset: float(asset.start_sec),
    )
    track1_assets = sorted(
        (
            asset
            for asset in music_assets
            if asset.asset_id.startswith("music_02")
        ),
        key=lambda asset: float(asset.start_sec),
    )
    assert len(track0_assets) == 1
    assert len(track1_assets) == 1
    assert track0_assets[0].start_sec == pytest.approx(0.0)
    assert track0_assets[0].meta["fade_in_frames"] == 30
    assert int(track0_assets[0].meta["fade_out_frames"]) <= 11
    assert int(track1_assets[0].meta["fade_in_frames"]) <= 11
    assert track1_assets[-1].end_sec == pytest.approx(6.0, abs=0.05)
    assert track1_assets[-1].meta["fade_out_frames"] == 45
    for asset in [*track0_assets, *track1_assets]:
        assert int(asset.meta["fade_in_frames"]) != 1
        assert int(asset.meta["fade_out_frames"]) != 1


def test_apply_playlist_tight_ducking_breathes(tmp_path: Path) -> None:
    video = _make_video(tmp_path / "base.mp4", speech=True)
    tone_a = _make_tone_wav(tmp_path / "bed_a.wav", seconds=8.0, freq=220)
    tone_b = _make_tone_wav(tmp_path / "bed_b.wav", seconds=8.0, freq=330)
    job_path, _ass = _job(tmp_path, video, with_layers=False)
    result = apply_audio_project(
        output_dir=tmp_path / "playlist out",
        job_state_path=job_path,
        music_tracks=[
            {
                "asset_id": "track_a",
                "local_path": str(tone_a),
                "start_sec": 0.0,
                "end_sec": 6.0,
            },
            {
                "asset_id": "track_b",
                "local_path": str(tone_b),
                "start_sec": 0.0,
                "end_sec": 6.0,
            },
        ],
        ducking_mode="tight_adaptive",
        normalize_dialogue=False,
    )
    assert result.ducking_mode == "tight_adaptive"
    assert result.voice_polish == "clean"
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    music_assets = [asset for asset in manifest.assets if asset.kind == "music"]
    assert music_assets
    paths = {asset.path for asset in music_assets}
    assert len(paths) == 2
    keyframe_dbs = {
        float(entry["db"])
        for asset in music_assets
        for entry in asset.meta.get("volume_keyframes", [])
    }
    assert keyframe_dbs
    assert max(keyframe_dbs) > -30.0
    assert len(keyframe_dbs) > 1


def test_apply_sfx_peak_alignment_trims_silence(
    tmp_path: Path,
) -> None:
    import wave as wav_module

    video = _make_video(tmp_path / "base.mp4", speech=True)
    job_path, _ass = _job(tmp_path, video, with_layers=False)
    sample_rate = 48000
    samples = np.zeros(int(1.5 * sample_rate), dtype=np.float64)
    burst_start = int(0.55 * sample_rate)
    burst_end = int(0.75 * sample_rate)
    samples[burst_start:burst_end] = (
        np.sin(2 * np.pi * 880 * np.arange(burst_end - burst_start) / sample_rate) * 0.8
    )
    sfx_wav = tmp_path / "whoosh_peak.wav"
    with wav_module.open(str(sfx_wav), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(sample_rate)
        handle.writeframes((samples * 32767).astype("<i2").tobytes())

    result = apply_audio_project(
        output_dir=tmp_path / "peak out",
        job_state_path=job_path,
        sfx=[
            {
                "asset_id": "whoosh_peak",
                "local_path": str(sfx_wav),
                "at_sec": 2.0,
                "category": "whoosh",
            }
        ],
        normalize_dialogue=False,
    )
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    asset = manifest.assets[0]
    assert asset.meta["leading_silence_trimmed_sec"] > 0.30
    assert asset.meta["peak_offset_sec"] == pytest.approx(0.035, abs=0.03)
    assert asset.start_sec == pytest.approx(2.0 - asset.meta["peak_offset_sec"], abs=0.03)


def test_apply_music_without_asset_id_by_local_path(
    tmp_path: Path,
) -> None:
    video = _make_video(tmp_path / "base.mp4", speech=True)
    job_path, _ass = _job(tmp_path, video, with_layers=True)
    bed = _make_tone_wav(tmp_path / "bed_tone.wav", seconds=3.0, freq=220)
    result = apply_audio_project(
        output_dir=tmp_path / "noasset out",
        job_state_path=job_path,
        music=[{"local_path": str(bed), "title": "Sem asset id"}],
        normalize_dialogue=False,
    )
    assert result.music_count == 1
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    music_assets = [a for a in manifest.assets if a.kind == "music"]
    assert music_assets
    # Derived from the local file stem (loop segments append _s1/_s2).
    bases = {a.asset_id.rsplit("_s", 1)[0] for a in music_assets}
    assert bases == {"bed_tone"}


def test_apply_music_candidate_id_pure_without_asset_id(
    tmp_path: Path,
) -> None:
    video = _make_video(tmp_path / "base.mp4", speech=True)
    job_path, _ass = _job(tmp_path, video, with_layers=True)
    bed = _make_tone_wav(tmp_path / "bed_cand.wav", seconds=3.0, freq=220)
    output = tmp_path / "cand out"
    output.mkdir(parents=True)
    (output / "audio_catalog.json").write_text(
        json.dumps(
            {
                "cand-99": {
                    "candidate_id": "cand-99",
                    "local_path": str(bed),
                    "kind": "music",
                    "provider": "local",
                    "title": "Cama catalogada",
                    "creator": "Studio",
                    "license": "local_curated",
                    "license_version": "",
                    "license_safe": True,
                    "attribution_required": False,
                    "source_url": "",
                    "download_url": "",
                    "duration_sec": 3.0,
                    "sample_rate": 48000,
                    "channels": 1,
                }
            }
        ),
        encoding="utf-8",
    )
    result = apply_audio_project(
        output_dir=output,
        job_state_path=job_path,
        music=[{"candidate_id": "cand-99"}],
        normalize_dialogue=False,
    )
    assert result.music_count == 1
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    music_assets = [a for a in manifest.assets if a.kind == "music"]
    assert music_assets
    # Derived from candidate_id; local_path resolved via catalog.
    bases = {a.asset_id.rsplit("_s", 1)[0] for a in music_assets}
    assert bases == {"cand-99"}
    assert music_assets[0].creator == "Studio"


def test_apply_sfx_long_trimmed_to_peak_window(
    tmp_path: Path,
) -> None:
    import wave as wav_module

    from vf_core.ffmpeg import probe_media

    video = _make_video(tmp_path / "base.mp4", speech=True)
    job_path, _ass = _job(tmp_path, video, with_layers=True)
    long_sfx = tmp_path / "whoosh_long.wav"
    sample_rate = 48000
    total = 6 * sample_rate
    samples = bytearray(total * 2)
    for index in range(int(2.8 * sample_rate), int(3.2 * sample_rate)):
        value = int(16000 * (1 if index % 2 == 0 else -1))
        samples[index * 2 : index * 2 + 2] = value.to_bytes(2, "little", signed=True)
    with wav_module.open(str(long_sfx), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(sample_rate)
        handle.writeframes(bytes(samples))

    result = apply_audio_project(
        output_dir=tmp_path / "trim out",
        job_state_path=job_path,
        sfx=[
            {
                "asset_id": "whoosh_long",
                "local_path": str(long_sfx),
                "at_sec": 1.0,
                "max_duration_sec": 1.5,
                "category": "whoosh",
                "align_peak": True,
            }
        ],
        normalize_dialogue=False,
    )
    assert result.sfx_count == 1
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    asset = manifest.assets[0]
    assert asset.duration_sec <= 1.5
    prepared_probe = probe_media(asset.path)
    assert prepared_probe.duration_sec <= 1.6


def test_apply_inherits_profile_and_envelope_ducking(
    tmp_path: Path,
) -> None:
    from vf_core.contracts import AudioEnvelope

    video = _make_video(tmp_path / "base.mp4", speech=True)
    job_path, _ass = _job(tmp_path, video, with_layers=True)
    job = read_json_model(job_path, JobState)
    envelope = AudioEnvelope(
        noise_floor_db=-55.0,
        rms_db_10ms=([-20.0] * 200 + [-60.0] * 200 + [-20.0] * 200),
    )
    env_path = Path(job.project_dir) / "edited_audio_envelope.json"
    write_json_atomic(env_path, envelope)
    job = job.model_copy(
        update={
            "channel_profile": "bernardes_ai",
            "audio_envelope_path": str(env_path.resolve()),
        }
    )
    write_json_atomic(job_path, job)
    music_wav = _make_tone_wav(tmp_path / "music.wav", seconds=8.0, freq=220)
    result = apply_audio_project(
        output_dir=tmp_path / "out",
        job_state_path=job_path,
        music=[
            {
                "local_path": str(music_wav),
                "start_sec": 0.0,
                "end_sec": 6.0,
                "loop": False,
            }
        ],
        normalize_dialogue=False,
    )
    assert result.music_count == 1
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    music_assets = [a for a in manifest.assets if a.kind == "music"]
    assert music_assets
    gains = {
        float(kf["db"])
        for kf in music_assets[0].meta["volume_keyframes"]
        if isinstance(kf, dict) and "db" in kf
    }
    assert -18.0 in gains


def test_apply_voice_only_profile_normalizes_a1(
    tmp_path: Path,
) -> None:
    video = _make_video(tmp_path / "base.mp4", speech=True)
    job_path, _ass = _job(tmp_path, video, with_layers=True)
    job = read_json_model(job_path, JobState)
    job = job.model_copy(update={"channel_profile": "paula_simples"})
    write_json_atomic(job_path, job)
    result = apply_audio_project(
        output_dir=tmp_path / "voice out",
        job_state_path=job_path,
        normalize_dialogue=True,
    )
    assert result.music_count == 0
    assert result.sfx_count == 0
    assert Path(result.kdenlive_path).is_file()
    assert Path(result.manifest_path).is_file()


@pytest.mark.integration
def test_replay_audio_project_realines_sfx(tmp_path: Path) -> None:
    from vf_audio.cues import suggest_audio_cues
    from vf_audio.pipeline import replay_audio_project

    video = _make_video(tmp_path / "base.mp4", speech=True)
    music_wav = _make_tone_wav(tmp_path / "music.wav", seconds=3.0, freq=220)
    sfx_wav = _make_tone_wav(tmp_path / "whoosh.wav", seconds=0.5, freq=880)
    job_path, _ass = _job(tmp_path, video, with_layers=True)
    output = tmp_path / "audio replay out"
    result = apply_audio_project(
        output_dir=output,
        job_state_path=job_path,
        music=[
            {
                "asset_id": "music_bed",
                "local_path": str(music_wav),
                "loop": True,
                "base_gain_db": -18.0,
                "duck_gain_db": -30.0,
                "fade_in_sec": 0.2,
                "fade_out_sec": 0.2,
            }
        ],
        sfx=[
            {
                "asset_id": "whoosh_sfx",
                "local_path": str(sfx_wav),
                "at_sec": 0.5,
                "gain_db": -10.0,
                "category": "whoosh",
            }
        ],
        normalize_dialogue=True,
    )
    first_manifest = read_json_model(Path(result.manifest_path), StageManifest)
    assert first_manifest.meta["replay_spec"]["sfx"][0]["at_sec"] == pytest.approx(0.5)

    job = read_json_model(Path(result.job_state_path), JobState)
    broll_path = Path(job.manifests["broll"])
    broll = read_json_model(broll_path, StageManifest)
    moved = broll.assets[0].model_copy(
        update={
            "start_sec": 3.0,
            "end_sec": 5.5,
            "duration_sec": 2.5,
        }
    )
    moved_broll = broll.model_copy(update={"assets": [moved]})
    write_json_atomic(broll_path, moved_broll)
    expected_cues = suggest_audio_cues(_transcript(video), broll_manifest=moved_broll, max_sfx=1)
    expected_start = [cue for cue in expected_cues if cue.kind == "sfx"][0].start_sec
    assert expected_start != pytest.approx(0.5)

    replayed = replay_audio_project(Path(result.job_state_path))
    replay_manifest = read_json_model(Path(replayed.manifest_path), StageManifest)
    sfx_assets = [asset for asset in replay_manifest.assets if asset.kind == "sfx"]
    assert sfx_assets
    assert sfx_assets[0].start_sec == pytest.approx(expected_start)

    bare_job, _unused = _job(tmp_path / "bare", video, with_layers=False)
    with pytest.raises(ValueError, match="audio_replay_spec_missing"):
        replay_audio_project(bare_job)


def test_dialogue_broadcast_loudness_via_core_and_cache_disabled(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_core.envelope import base_timeline_from_video

    from vf_audio.dialogue import build_normalized_dialogue_wav

    shared_root = tmp_path / "sharedcache"
    monkeypatch.setenv("VF_STUDIO_VIDEO_CACHE_DIR", str(shared_root))
    video = _make_video(tmp_path / "broadcast.mp4", speech=True)
    base = base_timeline_from_video(video)

    dest = tmp_path / "broadcast_norm.wav"
    built = build_normalized_dialogue_wav(base, dest, voice_polish="broadcast")
    assert dest.is_file()
    lufs, _true_peak = measure_loudness(dest)
    assert abs(lufs - (-16.0)) <= 0.5
    assert built["measured_lufs"] is not None
    assert abs(float(built["measured_lufs"]) - (-16.0)) <= 0.5
    assert shared_root.exists()

    # Cache removed + disabled: the rebuild must neither read nor
    # recreate anything under _vf_cache/.
    import shutil as _shutil

    _shutil.rmtree(shared_root)
    monkeypatch.setenv("VF_STUDIO_DISABLE_SHARED_CACHE", "1")
    dest2 = tmp_path / "broadcast_norm2.wav"
    build_normalized_dialogue_wav(base, dest2, voice_polish="broadcast")
    assert dest2.is_file()
    lufs2, _tp2 = measure_loudness(dest2)
    assert abs(lufs2 - (-16.0)) <= 0.5
    assert not shared_root.exists()


def test_apply_audio_short_job_naming_and_review_dados(
    tmp_path: Path,
) -> None:
    video = _make_video(tmp_path / "base.mp4", speech=True)
    music_wav = _make_tone_wav(tmp_path / "music.wav", seconds=3.0, freq=220)
    job_path, _ass = _job(tmp_path, video, with_layers=False)
    output = tmp_path / "short proj"
    state_dir = output / "_dados" / "state"
    state_dir.mkdir(parents=True)
    short_kdenlive = output / "short_01.kdenlive"
    short_kdenlive.write_text("<mlt/>", encoding="utf-8")
    job = read_json_model(job_path, JobState).model_copy(
        update={
            "project_dir": str(output),
            "layout_version": 2,
            "kdenlive_path": str(short_kdenlive.resolve()),
        }
    )
    short_job_path = state_dir / "short_01_job_state.json"
    write_json_atomic(short_job_path, job)

    result = apply_audio_project(
        output_dir=output,
        job_state_path=short_job_path,
        music=[
            {
                "asset_id": "music_bed",
                "local_path": str(music_wav),
                "loop": True,
                "base_gain_db": -18.0,
                "duck_gain_db": -30.0,
                "title": "Cama musical",
            }
        ],
        normalize_dialogue=True,
    )

    assert result.kdenlive_path == str(short_kdenlive.resolve())
    assert not list(output.glob("*_final.kdenlive"))
    assert not (output / "job_state.json").exists()
    assert not (output / "short_01_job_state.json").exists()
    review_path = output / "_dados" / "revisao" / "review_audio.html"
    assert result.review_html_path == str(review_path.resolve())
    assert review_path.is_file()
    review_text = review_path.read_text(encoding="utf-8")
    import re as _re

    relative_links = _re.findall(r'(?:src|href)="(\.\./[^"]+)"', review_text)
    assert relative_links
    for link in relative_links:
        assert (review_path.parent / link).resolve().is_file()


def test_cleanup_unused_audio_in_dados_layout(
    tmp_path: Path,
) -> None:
    from vf_audio.providers import cleanup_unused_audio_pool

    output = tmp_path / "proj"
    manifests_dir = output / "_dados" / "manifests"
    assets_dir = output / "_dados" / "assets" / "audio"
    manifests_dir.mkdir(parents=True)
    assets_dir.mkdir(parents=True)
    used = assets_dir / "used.wav"
    used.write_bytes(b"used")
    unused = assets_dir / "unused.wav"
    unused.write_bytes(b"unused!")
    catalog = assets_dir / "audio_catalog.json"
    catalog.write_text("{}", encoding="utf-8")
    (manifests_dir / "audio.json").write_text(
        json.dumps({"assets": [{"path": str(used), "asset_id": "used-1"}]}),
        encoding="utf-8",
    )

    result = cleanup_unused_audio_pool(output)

    assert result["ok"] is True
    assert used.is_file()
    assert catalog.is_file()
    assert not unused.exists()


def test_apply_sfx_round_robin_four_files_eight_cues(
    tmp_path: Path,
) -> None:
    video = _make_video(tmp_path / "round_robin_base.mp4", seconds=25.0)
    transcript = _transcript(video).model_copy(
        update={"edited_duration_sec": 25.0}
    )
    transcript_path = tmp_path / "round_robin_transcript.json"
    write_json_atomic(transcript_path, transcript)
    output = tmp_path / "round_robin_out"
    pool_dir = output / "audio_pool"
    pool_dir.mkdir(parents=True)
    files = [
        _make_tone_wav(
            pool_dir / f"whoosh_{index}.wav",
            seconds=0.8,
            freq=760 + index * 130,
        )
        for index in range(1, 5)
    ]
    placements = [
        {
            "asset_id": f"whoosh_{index}",
            "local_path": str(files[0]),
            "at_sec": 0.5 + index * 3.0,
            "max_duration_sec": 0.5,
            "category": "whoosh",
        }
        for index in range(8)
    ]
    result = apply_audio_project(
        output_dir=output,
        video_path=video,
        transcript_path=transcript_path,
        sfx=placements,
        normalize_dialogue=False,
        generate_review_html=False,
    )
    assert not any(
        "audio_sfx_repeated_same_file" in warning
        for warning in result.warnings
    )
    manifest = json.loads(Path(result.manifest_path).read_text(encoding="utf-8"))
    replay_sfx = manifest["meta"]["replay_spec"]["sfx"]
    selected_paths = [
        str(Path(item["local_path"]).resolve()) for item in replay_sfx
    ]
    assert len(selected_paths) == 8
    for file_path in files:
        assert selected_paths.count(str(file_path.resolve())) == 2


def test_sfx_repeated_warning_rule_ignores_small_library_long_video() -> None:
    from vf_audio.models import SfxPlacement
    from vf_audio.pipeline import _sfx_repeated_file_warnings

    tone = Path("/tmp/vf_audio_unique_long_clip.wav")
    three = [
        (
            SfxPlacement(
                asset_id=f"s{index}",
                local_path=str(tone),
                at_sec=float(index * 5),
                category="whoosh",
            ),
            tone,
        )
        for index in range(3)
    ]
    five = [
        *three,
        *[
            (
                SfxPlacement(
                    asset_id=f"s{index}",
                    local_path=str(tone),
                    at_sec=float(index * 5),
                    category="whoosh",
                ),
                tone,
            )
            for index in range(3, 5)
        ],
    ]
    assert (
        _sfx_repeated_file_warnings(
            three,
            catalog={},
            output=Path("/tmp"),
            bases=(),
            edited_duration=400.0,
        )
        == []
    )
    warnings = _sfx_repeated_file_warnings(
        five,
        catalog={},
        output=Path("/tmp"),
        bases=(),
        edited_duration=400.0,
    )
    assert any(
        warning.startswith("audio_sfx_repeated_same_file:")
        and warning.endswith(":5x")
        for warning in warnings
    )


def test_dialogue_numpy_source_cache_and_single_pass_normalization(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import time

    from vf_core.video_cache import compute_video_fingerprint

    from vf_audio import dialogue as dialogue_module

    sample_rate = 48000
    seconds = 122.0
    frames = int(round(seconds * sample_rate))
    t = np.arange(frames, dtype=np.float32) / sample_rate
    signal = (
        0.15 * np.sin(2.0 * np.pi * 220.0 * t)
        + 0.08 * np.sin(2.0 * np.pi * 440.0 * t)
    ).astype(np.float32)
    signal *= (0.5 + 0.5 * np.sin(2.0 * np.pi * 0.05 * t)).astype(
        np.float32
    )
    pcm = np.clip(np.rint(signal * 32767.0), -32768.0, 32767.0).astype(
        "<i2"
    )
    stereo = np.stack([pcm, pcm], axis=1).reshape(-1)
    source = tmp_path / "long_numpy_dialogue.wav"
    with wave.open(str(source), "wb") as writer:
        writer.setnchannels(2)
        writer.setsampwidth(2)
        writer.setframerate(sample_rate)
        writer.writeframes(stereo.tobytes())
    total_edit_frames = int(round(seconds * 30.0))
    clip_frames = total_edit_frames // 4

    def _timeline(source_offset: int) -> BaseTimeline:
        clips = [
            KdenliveClipItem(
                asset_id="source",
                timeline_in_frame=index * clip_frames,
                source_in_frame=index * clip_frames + source_offset,
                duration_frames=(
                    total_edit_frames - index * clip_frames
                    if index == 3
                    else clip_frames
                ),
                av_group_key=f"cut-{index}",
            )
            for index in range(4)
        ]
        return BaseTimeline(
            source_video=str(source.resolve()),
            edited_duration_sec=seconds,
            profile=KdenliveProfile(
                width=1280,
                height=720,
                fps_num=30,
                fps_den=1,
            ),
            assets=[],
            tracks=[
                KdenliveTrackSpec(
                    name="A1",
                    kind="audio",
                    clips=clips,
                )
            ],
        )

    def _forbid_2pass(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("normalize_loudness_2pass must not run")

    monkeypatch.setattr(
        dialogue_module,
        "normalize_loudness_2pass",
        _forbid_2pass,
    )
    commands: list[str] = []
    stages: list[str] = []
    original_run = dialogue_module.run_ffmpeg_safe

    def counting_run(command, **kwargs):
        commands.append(" ".join(str(part) for part in command))
        stages.append(str(kwargs.get("stage") or ""))
        return original_run(command, **kwargs)

    monkeypatch.setattr(dialogue_module, "run_ffmpeg_safe", counting_run)
    shared_cache = tmp_path / "shared_audio"
    dest = tmp_path / "dialogue_numpy_norm.wav"
    started = time.perf_counter()
    built = dialogue_module.build_normalized_dialogue_wav(
        _timeline(0),
        dest,
        target_lufs=-16.0,
        true_peak_dbtp=-1.5,
        voice_polish="clean",
        shared_cache_dir=shared_cache,
    )
    elapsed = time.perf_counter() - started
    assert elapsed < 15.0
    with wave.open(str(dest), "rb") as reader:
        assert reader.getnframes() == frames
    assert stages.count("vf_audio_dialogue_source_extract") == 1
    assert (
        sum("alimiter=" in command for command in commands) == 1
    )
    assert all("loudnorm" not in command for command in commands)
    lufs, true_peak = measure_loudness(dest)
    assert abs(lufs - (-16.0)) <= 1.0
    assert true_peak <= -1.0
    assert built["measured_lufs"] is not None
    assert abs(float(built["measured_lufs"]) - (-16.0)) <= 0.8
    assert built["true_peak_dbtp"] is not None
    assert float(built["true_peak_dbtp"]) <= -1.0
    expected_source = (
        shared_cache
        / "source_audio"
        / f"{compute_video_fingerprint(source)}_48k.wav"
    )
    assert expected_source.is_file()
    source_files = list((shared_cache / "source_audio").glob("*_48k.wav"))
    assert source_files == [expected_source]

    commands.clear()
    stages.clear()
    dest_second = tmp_path / "dialogue_numpy_second.wav"
    second = dialogue_module.build_normalized_dialogue_wav(
        _timeline(12),
        dest_second,
        target_lufs=-16.0,
        true_peak_dbtp=-1.5,
        voice_polish="clean",
        shared_cache_dir=shared_cache,
    )
    assert dest_second.is_file()
    assert second["measured_lufs"] is not None
    assert "vf_audio_dialogue_source_extract" not in stages
    assert list((shared_cache / "source_audio").glob("*_48k.wav")) == [
        expected_source
    ]


def test_apply_sfx_repeated_same_file_warns(tmp_path: Path) -> None:
    video = _make_video(tmp_path / "base.mp4", speech=True)
    tone = _make_tone_wav(tmp_path / "click.wav", seconds=1.5, freq=880)
    job_path, _ass = _job(tmp_path, video, with_layers=False)
    result = apply_audio_project(
        output_dir=tmp_path / "sfx repeat out",
        job_state_path=job_path,
        sfx=[
            {
                "asset_id": f"s{index}",
                "local_path": str(tone),
                "at_sec": at_sec,
                "max_duration_sec": 0.5,
            }
            for index, at_sec in enumerate((0.5, 2.0, 3.5, 4.5))
        ],
        normalize_dialogue=False,
    )
    assert not any(
        "audio_sfx_repeated_same_file" in warning
        for warning in result.warnings
    )
    manifest = json.loads(
        Path(result.manifest_path).read_text(encoding="utf-8")
    )
    sfx_assets = [
        asset for asset in manifest["assets"] if asset["kind"] == "sfx"
    ]
    assert len(sfx_assets) == 4
    assert max(
        sum(
            1
            for other in sfx_assets
            if other["path"] == asset["path"]
        )
        for asset in sfx_assets
    ) <= 3


def test_apply_sfx_rotates_catalog_same_category_zeroing_warning(
    tmp_path: Path,
) -> None:
    video = _make_video(tmp_path / "base.mp4", speech=True)
    whoosh_a = _make_tone_wav(tmp_path / "whoosh_a.wav", seconds=0.8, freq=880)
    whoosh_b = _make_tone_wav(tmp_path / "whoosh_b.wav", seconds=0.8, freq=1040)
    job_path, _ass = _job(tmp_path, video, with_layers=False)
    output = tmp_path / "sfx rotation out"
    output.mkdir(parents=True)
    (output / "audio_catalog.json").write_text(
        json.dumps(
            {
                "whoosh-a": {
                    "candidate_id": "whoosh-a",
                    "kind": "sfx",
                    "provider": "local",
                    "title": "Whoosh A",
                    "license": "local_curated",
                    "local_path": str(whoosh_a.resolve()),
                    "duration_sec": 0.8,
                    "tags": ["sfx:whoosh"],
                },
                "whoosh-b": {
                    "candidate_id": "whoosh-b",
                    "kind": "sfx",
                    "provider": "local",
                    "title": "Whoosh B",
                    "license": "local_curated",
                    "local_path": str(whoosh_b.resolve()),
                    "duration_sec": 0.8,
                    "tags": ["sfx:whoosh"],
                },
                "whoosh-c": {
                    "candidate_id": "whoosh-c",
                    "kind": "sfx",
                    "provider": "local",
                    "title": "Whoosh C",
                    "license": "local_curated",
                    "local_path": str(whoosh_a.resolve()),
                    "duration_sec": 0.8,
                    "tags": ["sfx:whoosh"],
                },
            }
        ),
        encoding="utf-8",
    )
    placements = [
        {
            "asset_id": f"whoosh_{index}",
            "candidate_id": "whoosh-a",
            "at_sec": at_sec,
            "max_duration_sec": 0.5,
            "category": "whoosh",
        }
        for index, at_sec in enumerate((0.5, 2.0, 3.5, 5.0))
    ]
    result = apply_audio_project(
        output_dir=output,
        job_state_path=job_path,
        sfx=placements,
        normalize_dialogue=False,
        generate_review_html=False,
    )
    assert not any(
        "audio_sfx_repeated_same_file" in warning
        for warning in result.warnings
    )
    manifest = json.loads(Path(result.manifest_path).read_text(encoding="utf-8"))
    replay_sfx = manifest["meta"]["replay_spec"]["sfx"]
    selected_paths = [
        str(Path(item["local_path"]).resolve()) for item in replay_sfx
    ]
    assert set(selected_paths) == {
        str(whoosh_a.resolve()),
        str(whoosh_b.resolve()),
    }
    assert selected_paths.count(str(whoosh_a.resolve())) <= 2
    assert selected_paths.count(str(whoosh_b.resolve())) <= 2
    sfx_assets = [
        asset for asset in manifest["assets"] if asset["kind"] == "sfx"
    ]
    assert len(sfx_assets) == 4


def test_apply_sfx_single_catalog_file_keeps_repeated_warning(
    tmp_path: Path,
) -> None:
    video = _make_video(tmp_path / "base.mp4", speech=True)
    whoosh = _make_tone_wav(tmp_path / "only.wav", seconds=0.8, freq=880)
    job_path, _ass = _job(tmp_path, video, with_layers=False)
    output = tmp_path / "sfx single out"
    output.mkdir(parents=True)
    (output / "audio_catalog.json").write_text(
        json.dumps(
            {
                "only": {
                    "candidate_id": "only",
                    "kind": "sfx",
                    "provider": "local",
                    "title": "Only Whoosh",
                    "license": "local_curated",
                    "local_path": str(whoosh.resolve()),
                    "duration_sec": 0.8,
                    "tags": ["sfx:whoosh"],
                }
            }
        ),
        encoding="utf-8",
    )
    result = apply_audio_project(
        output_dir=output,
        job_state_path=job_path,
        sfx=[
            {
                "asset_id": f"whoosh_{index}",
                "candidate_id": "only",
                "at_sec": at_sec,
                "max_duration_sec": 0.5,
                "category": "whoosh",
            }
            for index, at_sec in enumerate((0.5, 2.0, 3.5, 4.5))
        ],
        normalize_dialogue=False,
        generate_review_html=False,
    )
    assert not any(
        warning.startswith("audio_sfx_repeated_same_file:")
        for warning in result.warnings
    )
    manifest = json.loads(
        Path(result.manifest_path).read_text(encoding="utf-8")
    )
    sfx_assets = [
        asset for asset in manifest["assets"] if asset["kind"] == "sfx"
    ]
    assert len(sfx_assets) == 4
    assert max(
        sum(
            1
            for other in sfx_assets
            if other["path"] == asset["path"]
        )
        for asset in sfx_assets
    ) <= 3


def test_replay_sfx_remap_rotates_files_per_category() -> None:
    from types import SimpleNamespace

    from vf_audio.models import SfxPlacement
    from vf_audio.pipeline import _remap_replay_sfx

    spec = [
        SfxPlacement(
            asset_id=f"s{index}",
            local_path=f"/tmp/{name}.wav",
            at_sec=float(index),
            category="click",
        )
        for index, name in enumerate(("a", "a", "b", "a"))
    ]
    cues = [
        SimpleNamespace(
            category="click",
            start_sec=float(index * 2),
            gain_db=-18.0,
            reason="",
        )
        for index in range(4)
    ]
    remapped = _remap_replay_sfx(spec, cues)
    files = [Path(item.local_path).name for item in remapped]
    assert files[0] == "a.wav"
    assert files[1] == "b.wav"
    assert files[2] == "a.wav"
    assert [item.at_sec for item in remapped] == [0.0, 2.0, 4.0, 6.0]


def test_short_music_bed_is_tiled_on_long_timeline(
    tmp_path: Path,
) -> None:
    video = _make_video(tmp_path / "base.mp4", speech=True)
    bed = _make_tone_wav(tmp_path / "bed.wav", seconds=8.0, freq=220)
    job_path, _ass = _job(tmp_path, video, with_layers=False)
    job = read_json_model(job_path, JobState)
    base_path = Path(job.base_timeline_path)
    base = read_json_model(base_path, BaseTimeline)
    duration_sec = 180.0
    frames = int(round(duration_sec * FPS))
    updated_tracks = [
        track.model_copy(
            update={
                "clips": [
                    clip.model_copy(
                        update={"duration_frames": frames}
                    )
                    for clip in track.clips
                ]
            }
        )
        for track in base.tracks
    ]
    updated_assets = [
        asset.model_copy(update={"duration_frames": frames})
        for asset in base.assets
    ]
    base = base.model_copy(
        update={
            "edited_duration_sec": duration_sec,
            "tracks": updated_tracks,
            "assets": updated_assets,
        }
    )
    write_json_atomic(base_path, base)
    transcript_path = Path(job.edited_transcript_path)
    transcript = read_json_model(transcript_path, EditedTranscript)
    transcript = transcript.model_copy(
        update={"edited_duration_sec": duration_sec}
    )
    write_json_atomic(transcript_path, transcript)

    output = tmp_path / "tiled out"
    result = apply_audio_project(
        output_dir=output,
        job_state_path=job_path,
        music=[
            {
                "asset_id": "music_bed",
                "local_path": str(bed),
                "loop": True,
                "base_gain_db": -18.0,
                "duck_gain_db": -30.0,
                "fade_in_sec": 0.05,
                "fade_out_sec": 0.05,
            }
        ],
        normalize_dialogue=False,
        generate_review_html=False,
    )
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    music_assets = [
        asset for asset in manifest.assets if asset.kind == "music"
    ]
    assert 1 <= len(music_assets) <= 4
    assert len({asset.path for asset in music_assets}) == 1
    tiled_path = Path(music_assets[0].path)
    assert tiled_path.name.endswith("_tiled.wav")
    assert tiled_path.is_file()
    with wave.open(str(tiled_path), "rb") as reader:
        assert reader.getnchannels() == 2
        assert reader.getsampwidth() == 2
        assert reader.getframerate() == 48000
        tiled_duration = reader.getnframes() / float(
            reader.getframerate()
        )
    assert tiled_duration >= 60.0
    all_dbs = [
        float(frame["db"])
        for asset in music_assets
        for frame in asset.meta["volume_keyframes"]
    ]
    assert all_dbs
    assert all(-30.0 <= db <= -18.0 for db in all_dbs)
    assert not list(tiled_path.parent.glob("*.tmp.*.wav"))


def test_apply_audio_reuses_dialogue_cache_across_output_dirs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import vf_core.audio as core_audio

    video = _make_video(tmp_path / "cache_video.mp4", speech=True)
    job_path, _ass = _job(tmp_path, video, with_layers=False)
    shared_cache = tmp_path / "shared_audio_cache"
    loudnorm_commands: list[list[str]] = []
    real_run = core_audio.run_ffmpeg_safe

    def counting_run(
        command: list[str],
        **kwargs: object,
    ) -> object:
        command_text = " ".join(str(part) for part in command)
        if "loudnorm" in command_text:
            loudnorm_commands.append(list(command))
        return real_run(command, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(core_audio, "run_ffmpeg_safe", counting_run)

    first = apply_audio_project(
        output_dir=tmp_path / "cache_out_one",
        job_state_path=job_path,
        normalize_dialogue=True,
        dialogue_mode="normalized_wav",
        generate_review_html=False,
        shared_cache_dir=shared_cache,
    )
    first_calls = len(loudnorm_commands)
    assert first_calls >= 1
    assert Path(first.dialogue_wav_path).is_file()

    second = apply_audio_project(
        output_dir=tmp_path / "cache_out_two",
        job_state_path=job_path,
        normalize_dialogue=True,
        dialogue_mode="normalized_wav",
        generate_review_html=False,
        shared_cache_dir=shared_cache,
    )
    assert Path(second.dialogue_wav_path).is_file()
    assert len(loudnorm_commands) == first_calls
    assert second.dialogue_mode_used == "normalized_wav"
    assert second.measured_lufs == first.measured_lufs
    cached_dialogue = list(
        (shared_cache / "audio_cache").glob("dialogue_*.wav")
    )
    assert len(cached_dialogue) == 1

    third = apply_audio_project(
        output_dir=tmp_path / "cache_out_three",
        job_state_path=job_path,
        normalize_dialogue=True,
        dialogue_mode="normalized_wav",
        generate_review_html=False,
    )
    assert Path(third.dialogue_wav_path).is_file()
    assert third.measured_lufs == first.measured_lufs


def test_apply_audio_parallel_music_and_sfx_deterministic(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import threading
    import time

    import vf_audio.pipeline as audio_pipeline

    video = _make_video(tmp_path / "parallel_audio_base.mp4", speech=True)
    job_path, _ass = _job(tmp_path, video, with_layers=False)
    music_a = _make_tone_wav(tmp_path / "bed_a.wav", seconds=2.0, freq=220)
    music_b = _make_tone_wav(tmp_path / "bed_b.wav", seconds=2.0, freq=330)
    sfx_a = _make_tone_wav(tmp_path / "sfx_a.wav", seconds=1.0, freq=880)
    sfx_b = _make_tone_wav(tmp_path / "sfx_b.wav", seconds=1.0, freq=1100)
    original_prepare = audio_pipeline.prepare_audio_wav
    lock = threading.Lock()
    state = {"active": 0, "peak": 0}

    def tracked_prepare(*args, **kwargs):
        with lock:
            state["active"] += 1
            state["peak"] = max(state["peak"], state["active"])
        try:
            time.sleep(0.05)
            return original_prepare(*args, **kwargs)
        finally:
            with lock:
                state["active"] -= 1

    monkeypatch.setattr(audio_pipeline, "prepare_audio_wav", tracked_prepare)

    def run_audio(name: str):
        output = tmp_path / name
        result = apply_audio_project(
            output_dir=output,
            job_state_path=job_path,
            music=[
                {
                    "asset_id": "bed_a",
                    "local_path": str(music_a),
                    "start_sec": 0.0,
                    "end_sec": 2.0,
                    "loop": True,
                    "fade_in_sec": 0.1,
                    "fade_out_sec": 0.1,
                },
                {
                    "asset_id": "bed_b",
                    "local_path": str(music_b),
                    "start_sec": 3.0,
                    "end_sec": 5.5,
                    "loop": True,
                    "fade_in_sec": 0.1,
                    "fade_out_sec": 0.1,
                },
            ],
            sfx=[
                {
                    "asset_id": "sfx_a",
                    "local_path": str(sfx_a),
                    "at_sec": 0.5,
                },
                {
                    "asset_id": "sfx_b",
                    "local_path": str(sfx_b),
                    "at_sec": 2.4,
                },
            ],
            normalize_dialogue=False,
            generate_review_html=False,
        )
        manifest = read_json_model(Path(result.manifest_path), StageManifest)
        ids = [
            asset.asset_id
            for asset in manifest.assets
            if asset.kind in {"music", "sfx"}
        ]
        import re as _re

        normalized_xml = _re.sub(
            r"\{[0-9a-fA-F-]{36}\}",
            "{UUID}",
            _re.sub(
                r'(<property name="[^"]*(?:uuid|file_hash)[^"]*">)[^<]*(</property>)',
                r"\1HASH_OR_UUID\2",
                Path(result.kdenlive_path)
                .read_text(encoding="utf-8")
                .replace(str(output), "<OUT>"),
            ),
        )
        return result, ids, normalized_xml

    first_result, first_ids, first_xml = run_audio("audio_parallel_out_1")
    second_result, second_ids, second_xml = run_audio("audio_parallel_out_2")

    assert state["peak"] >= 2
    assert first_result.kdenlive_path
    assert second_result.kdenlive_path
    assert validate_kdenlive_file(Path(first_result.kdenlive_path))["ok"] is True
    assert first_ids == second_ids
    assert len([item for item in first_ids if item.startswith("bed_")]) >= 2
    assert len([item for item in first_ids if item.startswith("sfx_")]) >= 2
    assert first_xml == second_xml


def _level_span_seconds(level: str) -> float:
    stamps: list[float] = []
    for part in str(level or "").split(";"):
        if "=" not in part:
            continue
        stamp = part.split("=", 1)[0].strip()
        fields = stamp.split(":")
        if len(fields) != 3:
            continue
        try:
            stamps.append(
                int(fields[0]) * 3600.0
                + int(fields[1]) * 60.0
                + float(fields[2])
            )
        except ValueError:
            continue
    if len(stamps) < 2:
        return 0.0
    return max(stamps) - min(stamps)


def test_apply_music_tracks_seam_fades_and_short_sfx_gain_xml(
    tmp_path: Path,
) -> None:
    video = _make_video(tmp_path / "base.mp4", speech=True)
    tone_a = _make_tone_wav(tmp_path / "bed_a.wav", seconds=8.0, freq=220)
    tone_b = _make_tone_wav(tmp_path / "bed_b.wav", seconds=8.0, freq=330)
    job_path, _ass = _job(tmp_path, video, with_layers=False)
    result = apply_audio_project(
        output_dir=tmp_path / "music seam out",
        job_state_path=job_path,
        music_tracks=[
            {
                "asset_id": "music_01",
                "local_path": str(tone_a),
                "start_sec": 0.0,
                "end_sec": 3.0,
                "loop": True,
                "base_gain_db": -18.0,
                "duck_gain_db": -28.0,
                "fade_in_sec": 1.0,
                "fade_out_sec": 1.5,
            },
            {
                "asset_id": "music_02",
                "local_path": str(tone_b),
                "start_sec": 3.0,
                "end_sec": 6.0,
                "loop": True,
                "base_gain_db": -18.0,
                "duck_gain_db": -28.0,
                "fade_in_sec": 1.0,
                "fade_out_sec": 1.5,
            },
        ],
        normalize_dialogue=False,
        generate_review_html=False,
    )
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    music_assets = [asset for asset in manifest.assets if asset.kind == "music"]
    track0 = sorted(
        (
            asset
            for asset in music_assets
            if asset.asset_id.startswith("music_01")
        ),
        key=lambda asset: float(asset.start_sec),
    )
    track1 = sorted(
        (
            asset
            for asset in music_assets
            if asset.asset_id.startswith("music_02")
        ),
        key=lambda asset: float(asset.start_sec),
    )
    assert track0 and track1
    assert int(track0[0].meta["fade_in_frames"]) / FPS == pytest.approx(
        1.0,
        abs=0.04,
    )
    assert int(track1[-1].meta["fade_out_frames"]) / FPS == pytest.approx(
        1.5,
        abs=0.04,
    )
    assert int(track0[-1].meta["fade_out_frames"]) / FPS <= 0.35 + 1e-6
    assert int(track1[0].meta["fade_in_frames"]) / FPS <= 0.35 + 1e-6
    root = ET.parse(result.kdenlive_path).getroot()
    wav_chains = {
        str(element.get("id") or "")
        for element in root
        if element.tag in {"chain", "producer"}
        and _xml_property(element, "resource").endswith(".wav")
    }
    fade_in_spans: list[float] = []
    fade_out_spans: list[float] = []
    for playlist in root.findall("playlist"):
        if playlist.get("id") == "main_bin":
            continue
        for entry in playlist.findall("entry"):
            if str(entry.get("producer") or "") not in wav_chains:
                continue
            for filter_element in entry.findall("filter"):
                if _xml_property(filter_element, "mlt_service") != "volume":
                    continue
                filter_id = _xml_property(filter_element, "kdenlive_id")
                span = _level_span_seconds(
                    _xml_property(filter_element, "level")
                )
                if filter_id == "fadein":
                    fade_in_spans.append(span)
                elif filter_id == "fadeout":
                    fade_out_spans.append(span)
    assert fade_in_spans
    assert fade_out_spans
    assert any(span <= 0.35 + 1e-6 for span in fade_in_spans)
    assert any(span <= 0.35 + 1e-6 for span in fade_out_spans)
    assert max(fade_in_spans) >= 0.90
    assert max(fade_out_spans) >= 1.35

    short_job = read_json_model(job_path, JobState).model_copy(
        update={"aspect_preset": "portrait_9_16"}
    )
    short_job_path = job_path.with_name("short_audio_job_state.json")
    write_json_atomic(short_job_path, short_job)
    sfx_items = [
        {
            "asset_id": f"short_{category}",
            "local_path": str(tone_a),
            "at_sec": 0.2 + index * 1.8,
            "max_duration_sec": 0.4,
            "category": category,
            "gain_db": -18.0,
            "title": category,
            "align_peak": False,
        }
        for index, category in enumerate(("whoosh", "click", "pop", "hit"))
    ]
    short_result = apply_audio_project(
        output_dir=tmp_path / "short sfx gain out",
        job_state_path=short_job_path,
        sfx=sfx_items,
        normalize_dialogue=False,
        generate_review_html=False,
    )
    short_manifest = read_json_model(
        Path(short_result.manifest_path),
        StageManifest,
    )
    sfx_assets = [
        asset for asset in short_manifest.assets if asset.kind == "sfx"
    ]
    assert len(sfx_assets) == 4
    gains = [float(asset.meta["gain_db"]) for asset in sfx_assets]
    assert all(-21.0 - 1e-6 <= gain <= -14.0 + 1e-6 for gain in gains)
    assert len({round(gain, 2) for gain in gains}) >= 3
    assert max(gains) - min(gains) >= 1.0
    short_root = ET.parse(short_result.kdenlive_path).getroot()
    xml_gains: list[float] = []
    for playlist in short_root.findall("playlist"):
        if playlist.get("id") == "main_bin":
            continue
        for entry in playlist.findall("entry"):
            for filter_element in entry.findall("filter"):
                if _xml_property(filter_element, "kdenlive_id") != "volume":
                    continue
                level = _xml_property(filter_element, "level").strip()
                if not level or "=" in level:
                    continue
                try:
                    xml_gains.append(float(level))
                except ValueError:
                    continue
    assert xml_gains
    assert all(-21.0 - 1e-6 <= gain <= -14.0 + 1e-6 for gain in xml_gains)
    assert len({round(gain, 2) for gain in xml_gains}) >= 3

def test_normalized_dialogue_long_uses_fast_single_pass_and_cache(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import time

    from vf_audio import dialogue as dialogue_module

    sample_rate = 48000
    seconds = 122.0
    frames = int(round(seconds * sample_rate))
    t = np.arange(frames, dtype=np.float32) / sample_rate
    signal = (
        0.15 * np.sin(2.0 * np.pi * 220.0 * t)
        + 0.08 * np.sin(2.0 * np.pi * 440.0 * t)
    ).astype(np.float32)
    signal *= (0.5 + 0.5 * np.sin(2.0 * np.pi * 0.05 * t)).astype(
        np.float32
    )
    pcm = np.clip(np.rint(signal * 32767.0), -32768.0, 32767.0).astype(
        "<i2"
    )
    stereo = np.stack([pcm, pcm], axis=1).reshape(-1)
    source = tmp_path / "long_dialogue.wav"
    with wave.open(str(source), "wb") as writer:
        writer.setnchannels(2)
        writer.setsampwidth(2)
        writer.setframerate(sample_rate)
        writer.writeframes(stereo.tobytes())
    timeline = BaseTimeline(
        source_video=str(source.resolve()),
        edited_duration_sec=seconds,
        profile=KdenliveProfile(
            width=1280,
            height=720,
            fps_num=30,
            fps_den=1,
        ),
        assets=[],
        tracks=[
            KdenliveTrackSpec(
                name="A1",
                kind="audio",
                clips=[
                    KdenliveClipItem(
                        asset_id="source",
                        timeline_in_frame=0,
                        source_in_frame=0,
                        duration_frames=int(round(seconds * 30.0)),
                        av_group_key="cut-long",
                    )
                ],
            )
        ],
    )

    def _forbid_2pass(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("normalize_loudness_2pass must not run")

    monkeypatch.setattr(
        dialogue_module,
        "normalize_loudness_2pass",
        _forbid_2pass,
    )
    commands: list[str] = []
    original_run = dialogue_module.run_ffmpeg_safe

    def counting_run(command, **kwargs):
        commands.append(" ".join(str(part) for part in command))
        return original_run(command, **kwargs)

    monkeypatch.setattr(dialogue_module, "run_ffmpeg_safe", counting_run)
    shared_cache = tmp_path / "shared_audio_cache"
    dest = tmp_path / "long_norm.wav"
    started = time.perf_counter()
    built = dialogue_module.build_normalized_dialogue_wav(
        timeline,
        dest,
        target_lufs=-16.0,
        true_peak_dbtp=-1.5,
        voice_polish="clean",
        shared_cache_dir=shared_cache,
    )
    elapsed = time.perf_counter() - started
    assert elapsed < 15.0
    assert dest.is_file()
    with wave.open(str(dest), "rb") as reader:
        assert reader.getnframes() == frames
    assert any("alimiter=" in command for command in commands)
    assert all("loudnorm" not in command for command in commands)
    lufs, true_peak = measure_loudness(dest)
    assert abs(lufs - (-16.0)) <= 1.0
    assert true_peak <= -1.0
    assert built["measured_lufs"] is not None
    assert abs(float(built["measured_lufs"]) - (-16.0)) <= 1.0
    assert built["true_peak_dbtp"] is not None
    assert float(built["true_peak_dbtp"]) <= -1.0

    def _forbid_ffmpeg(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("cache hit must not spawn ffmpeg")

    monkeypatch.setattr(
        dialogue_module,
        "run_ffmpeg_safe",
        _forbid_ffmpeg,
    )
    dest2 = tmp_path / "long_norm_cached.wav"
    started_hit = time.perf_counter()
    second = dialogue_module.build_normalized_dialogue_wav(
        timeline,
        dest2,
        target_lufs=-16.0,
        true_peak_dbtp=-1.5,
        voice_polish="clean",
        shared_cache_dir=shared_cache,
    )
    hit_elapsed = time.perf_counter() - started_hit
    assert hit_elapsed < 0.5
    assert dest2.is_file()
    assert second["measured_lufs"] == built["measured_lufs"]
    cached = list((shared_cache / "audio_cache").glob("dialogue_*.wav"))
    assert len(cached) == 1
