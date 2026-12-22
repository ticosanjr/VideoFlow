from __future__ import annotations

import json
import subprocess
import wave
from pathlib import Path

import numpy as np
import pytest
from pydantic import ValidationError

from vf_cut import asr, media, models


def _media() -> models.MediaInfo:
    return models.MediaInfo(
        path="/tmp/source.mp4",
        duration_sec=10.0,
        width=320,
        height=180,
        fps_num=30,
        fps_den=1,
        sample_rate=48000,
        channels=2,
        total_frames=300,
        has_audio=True,
    )


def _segment(
    *,
    src_in: int = 0,
    src_out: int = 90,
    tl_in: int = 0,
    tl_out: int = 90,
    audio_src_in: int = 0,
    audio_tl_in: int = 0,
    applied_join_in: models.CutMode = "hard",
) -> models.CutSegment:
    duration_samples = models.frame_to_sample(tl_out, 30, 1) - models.frame_to_sample(
        tl_in, 30, 1
    )
    return models.CutSegment(
        clip_id=f"clip-{src_in}",
        source_in_frame=src_in,
        source_out_frame=src_out,
        timeline_in_frame=tl_in,
        timeline_out_frame=tl_out,
        audio_source_in_sample=audio_src_in,
        audio_source_out_sample=audio_src_in + duration_samples,
        audio_timeline_in_sample=audio_tl_in,
        audio_timeline_out_sample=audio_tl_in + duration_samples,
        fade_in_samples=480,
        fade_out_samples=480,
        first_word_start_sample=audio_src_in,
        last_word_end_sample=audio_src_in + duration_samples - 960,
        applied_join_in=applied_join_in,
    )


def _plan(
    segments: list[models.CutSegment], *, cut_mode: models.CutMode = "hard"
) -> models.CutPlan:
    total = models.frame_to_sample(segments[-1].timeline_out_frame, 30, 1)
    return models.CutPlan(
        source_path="/tmp/source.mp4",
        media=_media(),
        aggressiveness="balanced",
        profile=models.resolve_profile("balanced"),
        cut_mode=cut_mode,
        cut_offset_ms=120,
        handle_check=True,
        segments=segments,
        total_timeline_samples=total,
        edited_duration_sec=total / models.SAMPLE_RATE,
    )


def test_profiles_match_spec_table() -> None:
    expected = {
        "relaxed": {
            "min_silence_ms": 420,
            "max_pause_ms": 240,
            "pad_before_ms": 90,
            "pad_after_ms": 160,
            "crossfade_ms": 15,
        },
        "balanced": {
            "min_silence_ms": 300,
            "max_pause_ms": 140,
            "pad_before_ms": 80,
            "pad_after_ms": 140,
            "crossfade_ms": 12,
        },
        "tight": {
            "min_silence_ms": 220,
            "max_pause_ms": 60,
            "pad_before_ms": 60,
            "pad_after_ms": 130,
            "crossfade_ms": 5,
        },
    }
    assert set(models.AGGRESSIVENESS_PROFILES) == set(expected)
    for name, values in expected.items():
        assert models.AGGRESSIVENESS_PROFILES[name].model_dump() == values


def test_resolve_profile_overrides_and_pad_floor() -> None:
    profile = models.resolve_profile(
        "balanced",
        pad_before_ms=55,
        pad_after_ms=80,
        max_pause_ms=280,
        crossfade_ms=8,
    )
    assert profile.pad_before_ms == 55
    assert profile.pad_after_ms == 80
    assert profile.max_pause_ms == 280
    assert profile.crossfade_ms == 8

    with pytest.raises(ValidationError):
        models.resolve_profile("balanced", pad_before_ms=9)
    with pytest.raises(ValidationError):
        models.resolve_profile("balanced", pad_after_ms=14)


def test_frame_to_sample_2997_is_exact_and_monotonic() -> None:
    assert models.frame_to_sample(1, 30000, 1001) == 1602
    assert models.frame_to_sample(30000, 30000, 1001) == 48_048_000
    assert models.frame_to_sample(90, 30, 1) == 144_000

    previous = -1
    for frame in range(0, 300, 7):
        sample = models.frame_to_sample(frame, 30000, 1001)
        assert sample > previous
        previous = sample
        assert models.sample_to_frame(sample, 30000, 1001) == frame


def test_cut_segment_forbids_extra_fields() -> None:
    with pytest.raises(ValidationError):
        models.CutSegment(**_segment().model_dump(), unexpected=1)


def test_cut_plan_accepts_contiguous_hard_cut() -> None:
    plan = _plan(
        [
            _segment(src_in=0, src_out=90, tl_in=0, tl_out=90),
            _segment(
                src_in=120,
                src_out=210,
                tl_in=90,
                tl_out=180,
                audio_src_in=models.frame_to_sample(120, 30, 1),
                audio_tl_in=models.frame_to_sample(90, 30, 1),
            ),
        ]
    )
    assert len(plan.segments) == 2
    assert plan.segments[0].audio_timeline_in_sample == 0
    assert plan.segments[-1].audio_timeline_out_sample == plan.total_timeline_samples


def test_cut_plan_rejects_lipsync_drift() -> None:
    with pytest.raises(ValidationError, match="lip-sync"):
        _plan(
            [
                _segment(
                    src_in=30,
                    src_out=120,
                    tl_in=0,
                    tl_out=90,
                    audio_src_in=models.frame_to_sample(30, 30, 1) + 1,
                    audio_tl_in=0,
                )
            ]
        )


def test_cut_plan_rejects_video_gap_between_segments() -> None:
    with pytest.raises(ValidationError, match="video timeline"):
        _plan(
            [
                _segment(src_in=0, src_out=90, tl_in=0, tl_out=90),
                _segment(
                    src_in=120,
                    src_out=210,
                    tl_in=91,
                    tl_out=181,
                    audio_src_in=models.frame_to_sample(120, 30, 1),
                    audio_tl_in=models.frame_to_sample(91, 30, 1),
                ),
            ]
        )


def test_cut_plan_rejects_offset_flag_with_hard_mode() -> None:
    with pytest.raises(ValidationError, match="hard cut"):
        _plan(
            [
                _segment(src_in=0, src_out=90, tl_in=0, tl_out=90),
                _segment(
                    src_in=120,
                    src_out=210,
                    tl_in=90,
                    tl_out=180,
                    audio_src_in=models.frame_to_sample(120, 30, 1),
                    audio_tl_in=models.frame_to_sample(90, 30, 1),
                    applied_join_in="j_cut",
                ),
            ]
        )


def _write_wav(
    path: Path,
    samples: np.ndarray,
    *,
    sample_rate: int = 16000,
) -> Path:
    pcm = np.clip(samples, -32768, 32767).astype("<i2")
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(sample_rate)
        handle.writeframes(pcm.tobytes())
    return path


def test_probe_media_reads_real_mp4(make_mp4) -> None:
    path = make_mp4(seconds=2.0, size="320x180", fps=30, audio="sine")
    info = media.probe_media(path)
    assert info.path == str(path.resolve())
    assert (info.width, info.height) == (320, 180)
    assert (info.fps_num, info.fps_den) == (30, 1)
    assert abs(info.duration_sec - 2.0) <= 0.1
    assert 58 <= info.total_frames <= 62
    assert info.has_audio is True
    assert info.sample_rate == 48000
    assert info.channels == 2


def test_probe_media_without_audio(make_mp4) -> None:
    path = make_mp4(seconds=1.0, audio="none")
    info = media.probe_media(path)
    assert info.has_audio is False
    assert info.channels == 0
    assert info.sample_rate == 48000


def test_extract_analysis_wav_is_16k_mono_s16(make_mp4, tmp_path: Path) -> None:
    video = make_mp4(seconds=1.0)
    output = tmp_path / "analysis_16k.wav"
    result = media.extract_analysis_wav(video, output)
    assert result == output
    with wave.open(str(output), "rb") as handle:
        assert handle.getframerate() == 16000
        assert handle.getnchannels() == 1
        assert handle.getsampwidth() == 2
        assert handle.getnframes() > 0


def test_compute_rms_db_10ms_tone_and_silence(tmp_path: Path) -> None:
    sample_rate = 16000
    t = np.arange(sample_rate, dtype=np.float64) / sample_rate
    samples = np.zeros(sample_rate, dtype=np.float64)
    tone = 0.5 * 32767.0 * np.sin(2.0 * np.pi * 1000.0 * t[sample_rate // 2 :])
    samples[sample_rate // 2 :] = tone
    wav = _write_wav(tmp_path / "tone.wav", samples, sample_rate=sample_rate)

    rms = media.compute_rms_db_10ms(wav)
    assert len(rms) == 100
    assert np.all(rms[5:40] == -80.0)
    assert abs(float(np.mean(rms[60:95])) - (-9.03)) <= 1.0


def test_compute_rms_db_10ms_truncates_partial_window(tmp_path: Path) -> None:
    samples = np.zeros(16000 + 37, dtype=np.float64)
    wav = _write_wav(tmp_path / "partial.wav", samples)
    rms = media.compute_rms_db_10ms(wav)
    assert len(rms) == 100


def test_probe_media_single_ffprobe_and_cached_second_call(
    make_mp4,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import vf_core.ffmpeg as core_ffmpeg

    path = make_mp4(seconds=1.0, size="320x180", fps=30, audio="sine")
    core_ffmpeg.clear_probe_cache()
    ffprobe_spawns: list[list[str]] = []
    media_spawns: list[list[str]] = []
    original_core_run = core_ffmpeg.run_ffmpeg_safe
    original_cut_run = media._run

    def counting_core_run(argv: list[str], **kwargs: object) -> object:
        if argv and "ffprobe" in Path(str(argv[0])).name:
            ffprobe_spawns.append(list(argv))
        return original_core_run(argv, **kwargs)  # type: ignore[arg-type]

    def counting_cut_run(argv: list[str], **kwargs: object) -> object:
        if argv and "ffprobe" in Path(str(argv[0])).name:
            media_spawns.append(list(argv))
        return original_cut_run(argv, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(core_ffmpeg, "run_ffmpeg_safe", counting_core_run)
    monkeypatch.setattr(media, "_run", counting_cut_run)
    first = media.probe_media(path)
    assert len(ffprobe_spawns) + len(media_spawns) == 1
    assert first.has_audio is True
    assert first.audio_duration_samples > 0
    assert first.audio_nb_frames > 0
    assert first.video_start_time_sec == pytest.approx(0.0, abs=0.1)
    assert first.audio_start_time_sec == pytest.approx(0.0, abs=0.1)
    second = media.probe_media(path)
    assert len(ffprobe_spawns) == 1
    assert len(media_spawns) == 0
    assert second.audio_duration_samples == first.audio_duration_samples
    core_ffmpeg.clear_probe_cache()


def test_probe_nvenc_contract() -> None:
    probe = media.probe_nvenc()
    assert probe.encoder in {"h264_nvenc", "libx264"}
    if probe.available:
        assert probe.encoder == "h264_nvenc"
    else:
        assert probe.encoder == "libx264"
        assert probe.aq is False

    args = media.nvenc_args(probe, quality="preview")
    assert "-c:v" in args
    assert ("h264_nvenc" in args) or ("libx264" in args)
    assert "-spatial_aq" not in args


def test_source_avoids_forbidden_ffmpeg_flags() -> None:
    source = Path(__file__).resolve().parents[1] / "src"
    text = "\n".join(path.read_text(encoding="utf-8") for path in source.rglob("*.py"))
    assert "-spatial_aq" not in text
    assert "filter_complex_script" not in text


def test_normalize_loudness_2pass_hits_target(tmp_path: Path, ffprobe: str) -> None:
    sample_rate = 16000
    t = np.arange(sample_rate * 5, dtype=np.float64) / sample_rate
    samples = 0.1 * 32767.0 * np.sin(2.0 * np.pi * 440.0 * t)
    source = _write_wav(tmp_path / "quiet.wav", samples, sample_rate=sample_rate)
    output = tmp_path / "normalized.wav"

    measured = media.normalize_loudness_2pass(source, output, target_lufs=-16.0)
    assert output.is_file()
    assert abs(measured - (-16.0)) <= 1.0

    completed = subprocess.run(
        [
            ffprobe,
            "-v",
            "error",
            "-select_streams",
            "a:0",
            "-show_entries",
            "stream=sample_rate,codec_name",
            "-of",
            "json",
            str(output),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    stream = json.loads(completed.stdout)["streams"][0]
    assert stream["sample_rate"] == "48000"
    assert stream["codec_name"] == "pcm_s24le"


def test_detect_cuda_returns_bool() -> None:
    assert isinstance(asr.detect_cuda_available(), bool)
