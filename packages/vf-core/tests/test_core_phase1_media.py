from __future__ import annotations

import ast
import math
import os
import wave
from pathlib import Path

import numpy as np
import pytest
from pydantic import ValidationError

import vf_core
import vf_core.ffmpeg as ffmpeg_module
from vf_core.audio import (
    measure_loudness,
    normalize_loudness_2pass,
    read_wav_mono_float32,
)
from vf_core.browser import find_windows_browser
from vf_core.contracts import (
    AssetEntry,
    EditedSentence,
    EditedTranscript,
    EditedWord,
    JobState,
    ReviewItem,
    StageManifest,
    read_json_model,
    write_json_atomic,
)
from vf_core.ffmpeg import (
    CoreMediaError,
    atomic_replace_with_lock_fallback,
    build_filter_complex_args,
    decode_video_frame_rgb,
    find_ffmpeg,
    probe_media,
    run_ffmpeg_safe,
)
from vf_core.fonts import prepare_isolated_fonts_dir
from vf_core.nvenc import nvenc_args, probe_nvenc


def _transcript() -> EditedTranscript:
    word = EditedWord(
        word="ola",
        edited_start_sec=0.0,
        edited_end_sec=0.5,
        source_start_sec=1.0,
        source_end_sec=1.5,
        clip_id="1",
        prob=0.9,
    )
    sentence = EditedSentence(
        id=0,
        clip_id="1",
        edited_start_sec=0.0,
        edited_end_sec=0.5,
        source_start_sec=1.0,
        source_end_sec=1.5,
        text="ola",
        words=[word],
    )
    return EditedTranscript(
        source_video="/tmp/source.mp4",
        fps_num=30,
        fps_den=1,
        width=1920,
        height=1080,
        edited_duration_sec=0.5,
        sentences=[sentence],
    )


def test_vf_core_does_not_import_vf_cut() -> None:
    source_dir = Path(vf_core.__file__).parent
    for path in sorted(source_dir.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            modules: list[str] = []
            if isinstance(node, ast.Import):
                modules = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                modules = [node.module]
            for module in modules:
                assert module != "vf_cut"
                assert not module.startswith("vf_cut.")


def test_contracts_are_strict_and_roundtrip(tmp_path: Path) -> None:
    transcript = _transcript()
    assert transcript.schema_version == 1
    assert transcript.sentences[0].words[0].word == "ola"

    with pytest.raises(ValidationError):
        EditedWord(
            word="x",
            edited_start_sec=2.0,
            edited_end_sec=1.5,
            source_start_sec=0.0,
            source_end_sec=1.0,
        )
    with pytest.raises(ValidationError):
        EditedWord(
            word="x",
            edited_start_sec=0.0,
            edited_end_sec=1.0,
            source_start_sec=0.0,
            source_end_sec=1.0,
            unexpected=True,
        )
    with pytest.raises(ValidationError):
        AssetEntry(
            asset_id="../evil",
            stage="broll",
            kind="video",
            path="x.mp4",
            start_sec=0.0,
            end_sec=1.0,
            duration_sec=1.0,
        )
    with pytest.raises(ValidationError):
        AssetEntry(
            asset_id="ok",
            stage="broll",
            kind="video",
            path="x.mp4",
            start_sec=1.0,
            end_sec=1.0,
            duration_sec=1.0,
        )
    with pytest.raises(ValidationError):
        ReviewItem(
            asset_id="bad id",
            kind="video",
            local_path="x.mp4",
            start_sec=0.0,
            end_sec=1.0,
        )

    target = tmp_path / "nested" / "edited_transcript.json"
    write_json_atomic(target, transcript)
    assert target.is_file()
    assert not list(target.parent.glob("*.tmp"))
    assert read_json_model(target, EditedTranscript) == transcript

    bom_path = target.parent / "bom.json"
    bom_path.write_text(
        "\ufeff" + target.read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    assert read_json_model(bom_path, EditedTranscript) == transcript

    manifest = StageManifest(
        stage="captions",
        base_video="/tmp/base.mp4",
        kdenlive_path="/tmp/base.kdenlive",
        created_at_utc="2026-12-08T00:00:00Z",
    )
    write_json_atomic(tmp_path / "manifest.json", manifest)
    loaded_manifest = read_json_model(
        tmp_path / "manifest.json",
        StageManifest,
    )
    assert loaded_manifest.kdenlive_path == "/tmp/base.kdenlive"

    job = JobState(
        job_id="job-1",
        project_dir=str(tmp_path),
        source_video="/tmp/source.mp4",
        kdenlive_path="/tmp/source.kdenlive",
        completed_stages=["cut"],
    )
    write_json_atomic(tmp_path / "job_state.json", job)
    loaded_job = read_json_model(tmp_path / "job_state.json", JobState)
    assert loaded_job.kdenlive_path == "/tmp/source.kdenlive"


def _make_mp4(tmp_path: Path) -> Path:
    ffmpeg = find_ffmpeg()
    output = tmp_path / "sample.mp4"
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=320x180:rate=30:duration=1",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=48000:duration=1",
            "-t",
            "1",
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
            str(output),
        ],
        timeout=60.0,
        stage="test_mp4",
    )
    return output


def test_decode_video_frame_rgb_binary_and_spaces_path(tmp_path: Path) -> None:
    directory = tmp_path / "pasta com espacos"
    directory.mkdir()
    source = _make_mp4(directory)
    frame = decode_video_frame_rgb(source, 0.5)
    assert frame is not None
    assert frame.shape == (180, 320, 3)
    assert frame.dtype == np.uint8
    assert frame.size > 0
    assert int(frame.max()) >= int(frame.min())
    clamped = decode_video_frame_rgb(source, 999.0)
    assert clamped is not None
    assert clamped.shape == (180, 320, 3)
    assert clamped.dtype == np.uint8
    invalid = tmp_path / "invalid.mp4"
    invalid.write_bytes(b"not a video")
    assert decode_video_frame_rgb(invalid, 0.1) is None
    assert decode_video_frame_rgb(tmp_path / "missing.mp4", 0.1) is None


def test_probe_media_reports_full_metadata(tmp_path: Path) -> None:
    source = _make_mp4(tmp_path)
    probe = probe_media(source)
    assert probe.path == str(source.resolve())
    assert abs(probe.duration_sec - 1.0) <= 0.1
    assert (probe.width, probe.height) == (320, 180)
    assert (probe.fps_num, probe.fps_den) == (30, 1)
    assert 28 <= probe.total_frames <= 32
    assert probe.has_video is True
    assert probe.has_audio is True
    assert probe.sample_rate == 48000
    assert probe.channels == 2
    assert probe.bit_rate > 0
    assert probe.audio_bit_rate > 0
    assert probe.video_stream_index == 0
    assert probe.audio_stream_index == 1
    assert probe.video_codec == "h264"
    assert probe.audio_codec == "aac"
    assert probe.pix_fmt == "yuv420p"
    assert probe.file_size == source.stat().st_size


def test_filter_args_and_atomic_replace(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    short_args = build_filter_complex_args(
        "null",
        tmp_path / "work",
    )
    assert short_args == ["-filter_complex", "null"]

    long_graph = "null," * 1300
    long_args = build_filter_complex_args(
        long_graph,
        tmp_path / "work",
        name="long_filter.txt",
    )
    assert long_args[0] in {
        "-/filter_complex",
        "-filter_complex_script",
    }
    assert Path(long_args[1]).read_text(encoding="utf-8") == long_graph

    temporary = tmp_path / "temporary.mp4"
    target = tmp_path / "target.mp4"
    temporary.write_bytes(b"new")
    target.write_bytes(b"old")
    actual, warning = atomic_replace_with_lock_fallback(
        temporary,
        target,
    )
    assert actual == target
    assert warning is None
    assert target.read_bytes() == b"new"

    original_replace = os.replace

    def locked_replace(source_path: object, target_path: object) -> None:
        if Path(target_path) == target:
            raise PermissionError("locked")
        original_replace(source_path, target_path)

    monkeypatch.setattr(ffmpeg_module.os, "replace", locked_replace)
    temporary = tmp_path / "temporary_2.mp4"
    temporary.write_bytes(b"new2")
    actual, warning = atomic_replace_with_lock_fallback(
        temporary,
        target,
    )
    assert actual == tmp_path / "target_2.mp4"
    assert warning == "output_file_locked_used_suffix"
    assert actual.read_bytes() == b"new2"

    temporary = tmp_path / "temporary_3.mp4"
    temporary.write_bytes(b"new3")
    with pytest.raises(CoreMediaError) as error:
        atomic_replace_with_lock_fallback(
            temporary,
            target,
            auto_suffix_if_locked=False,
        )
    assert error.value.code == "output_file_locked"


def test_run_ffmpeg_safe_timeout() -> None:
    ffmpeg = find_ffmpeg()
    with pytest.raises(CoreMediaError) as error:
        run_ffmpeg_safe(
            [
                ffmpeg,
                "-y",
                "-f",
                "lavfi",
                "-i",
                "testsrc2=size=1920x1080:rate=60:duration=60",
                "-c:v",
                "libx264",
                "-preset",
                "veryslow",
                "-f",
                "null",
                "-",
            ],
            timeout=0.2,
            stage="timeout_test",
        )
    assert error.value.code == "ffmpeg_timeout"


def test_nvenc_probe_and_args() -> None:
    probe = probe_nvenc()
    assert probe.encoder in {"h264_nvenc", "libx264"}

    preview = nvenc_args(probe, quality="preview", preset="p1", cq=28)
    final = nvenc_args(probe, quality="final", preset="p4", cq=19)
    assert "-spatial_aq" not in " ".join(preview)
    assert "-spatial_aq" not in " ".join(final)

    if probe.available:
        assert "h264_nvenc" in preview
        assert "-preset" in preview and "p1" in preview
        assert "-preset" in final and "p4" in final
        assert "-cq" in preview and "28" in preview
        assert "-cq" in final and "19" in final
    else:
        assert "libx264" in preview
        assert "-crf" in preview and "28" in preview
        assert "-crf" in final and "19" in final


def test_source_avoids_forbidden_flags_and_procedural_audio() -> None:
    source_dir = Path(vf_core.__file__).parent
    text = "\n".join(path.read_text(encoding="utf-8") for path in sorted(source_dir.glob("*.py")))
    assert "-spatial_aq" not in text
    for synthesized in ("sine=", "aevalsrc", "anoisesrc"):
        assert synthesized not in text


def _write_wav(
    path: Path,
    *,
    sample_width: int = 2,
    amplitude: float = 0.05,
    seconds: float = 2.0,
    sample_rate: int = 48000,
    frequency: float = 440.0,
) -> None:
    time = np.arange(int(seconds * sample_rate), dtype=np.float64)
    signal = amplitude * np.sin(2.0 * np.pi * frequency * time / sample_rate)
    if sample_width == 2:
        raw = (signal * 32767.0).astype("<i2").tobytes()
    elif sample_width == 3:
        values = np.clip(
            (signal * 8388607.0).astype(np.int32),
            -8388608,
            8388607,
        )
        raw = b"".join((int(value) & 0xFFFFFF).to_bytes(3, "little") for value in values)
    else:
        raise ValueError("unsupported test sample width")
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(sample_width)
        handle.setframerate(sample_rate)
        handle.writeframes(raw)


def test_loudness_and_wav_readers(tmp_path: Path) -> None:
    source = tmp_path / "source.wav"
    normalized = tmp_path / "normalized.wav"
    _write_wav(source, amplitude=0.077)

    measured, _ = measure_loudness(source)
    assert -27.0 <= measured <= -25.0

    result = normalize_loudness_2pass(
        source,
        normalized,
        target_lufs=-16.0,
        true_peak_dbtp=-1.5,
    )
    assert normalized.is_file()
    assert set(result) == {
        "input_lufs",
        "output_lufs",
        "applied_gain_db",
    }
    output_lufs, output_tp = measure_loudness(normalized)
    assert abs(output_lufs - (-16.0)) <= 0.8
    assert output_tp <= -1.5

    samples, rate = read_wav_mono_float32(source)
    assert rate == 48000
    assert samples.dtype == np.float32
    assert samples.size == 2 * 48000
    assert 0.06 <= float(np.max(np.abs(samples))) <= 0.09

    wav24 = tmp_path / "source24.wav"
    _write_wav(wav24, sample_width=3, amplitude=0.5)
    samples24, rate24 = read_wav_mono_float32(wav24)
    assert rate24 == 48000
    assert samples24.size == 2 * 48000
    assert 0.45 <= float(np.max(np.abs(samples24))) <= 0.55
    assert samples24.dtype == np.float32

    same_path = tmp_path / "same.wav"
    same_path.write_bytes(source.read_bytes())
    normalize_loudness_2pass(same_path, same_path)
    same_lufs, _ = measure_loudness(same_path)
    assert abs(same_lufs - (-16.0)) <= 0.8


def test_fonts_and_browser(tmp_path: Path) -> None:
    fonts_dir = prepare_isolated_fonts_dir(tmp_path / "work")
    fonts = list(fonts_dir.glob("*.ttf"))
    assert 1 <= len(fonts) <= 3
    for font in fonts:
        assert font.stat().st_size > 0

    with pytest.raises(CoreMediaError) as error:
        prepare_isolated_fonts_dir(
            tmp_path / "missing",
            font_names=("__missing_font__.ttf",),
        )
    assert error.value.code == "font_not_found"

    browser = find_windows_browser()
    assert browser is None or isinstance(browser, Path)


def test_read_wav_zero_frames_returns_empty(tmp_path: Path) -> None:
    import wave as wav_module

    target = tmp_path / "empty.wav"
    with wav_module.open(str(target), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(16000)
        handle.writeframes(b"")
    samples, rate = read_wav_mono_float32(target)
    assert rate == 16000
    assert samples.dtype == np.float32
    assert samples.size == 0


def test_atomic_replace_retries_permission_error_on_target(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import os as _os

    from vf_core.ffmpeg import atomic_replace_with_lock_fallback

    source = tmp_path / "render.tmp.mp4"
    source.write_bytes(b"video")
    target = tmp_path / "final.mp4"
    original_replace = _os.replace
    attempts = {"count": 0}

    def flaky_replace(src, dst):
        attempts["count"] += 1
        if attempts["count"] <= 2 and str(dst) == str(target):
            raise PermissionError(5, "Access is denied")
        return original_replace(src, dst)

    monkeypatch.setattr(_os, "replace", flaky_replace)
    actual, warning = atomic_replace_with_lock_fallback(source, target, auto_suffix_if_locked=True)
    assert actual == target
    assert warning is None
    assert target.read_bytes() == b"video"
    assert attempts["count"] == 3


def test_job_state_bus_fields_default_retrocompat(
    tmp_path: Path,
) -> None:
    from vf_core.contracts import JobState as _JobState

    legacy = {
        "schema_version": 1,
        "job_id": "legacy",
        "project_dir": str(tmp_path),
        "source_video": "/tmp/source.mp4",
        "base_video": "",
        "base_timeline_path": "",
        "edited_transcript_path": "",
        "cut_aligned_words_path": "",
        "kdenlive_path": "",
        "completed_stages": ["cut"],
        "skipped_stages": [],
        "manifests": {},
    }
    job = _JobState.model_validate(legacy)
    assert job.channel_profile == ""
    assert job.source_transcript_path == ""
    assert job.audio_envelope_path == ""
    assert job.scene_map_path == ""
    assert job.glossary == []
    word = EditedWord(
        word="ola",
        edited_start_sec=0.0,
        edited_end_sec=0.5,
        source_start_sec=0.0,
        source_end_sec=0.5,
    )
    assert word.timing_source == "whisper"


def test_load_audio_envelope_roundtrip_and_none(
    tmp_path: Path,
) -> None:
    from vf_core.contracts import (
        AudioEnvelope as _AudioEnvelope,
    )
    from vf_core.contracts import (
        load_audio_envelope as _load_env,
    )

    envelope = _AudioEnvelope(
        rms_db_10ms=[-40.0, -30.0, -20.0],
        noise_floor_db=-50.0,
    )
    env_path = tmp_path / "edited_audio_envelope.json"
    write_json_atomic(env_path, envelope)
    assert _load_env(env_path) == envelope
    job = JobState(
        job_id="job-env",
        project_dir=str(tmp_path),
        source_video="/tmp/source.mp4",
        audio_envelope_path="edited_audio_envelope.json",
    )
    assert _load_env(job) == envelope
    job_path = tmp_path / "job_state.json"
    write_json_atomic(job_path, job)
    assert _load_env(job_path) == envelope
    empty = JobState(
        job_id="job-empty",
        project_dir=str(tmp_path),
        source_video="/tmp/source.mp4",
    )
    assert _load_env(empty) is None
    missing = JobState(
        job_id="job-missing",
        project_dir=str(tmp_path),
        source_video="/tmp/source.mp4",
        audio_envelope_path="nope.json",
    )
    assert _load_env(missing) is None


def test_wrap_audio_to_black_mkv_real(tmp_path: Path) -> None:
    from vf_core.ffmpeg import (
        find_ffmpeg as _find_ffmpeg,
    )
    from vf_core.ffmpeg import (
        probe_media as _probe,
    )
    from vf_core.ffmpeg import (
        run_ffmpeg_safe as _run,
    )
    from vf_core.ffmpeg import (
        wrap_audio_to_black_mkv,
    )

    wav = tmp_path / "voice.wav"
    _run(
        [
            _find_ffmpeg(),
            "-y",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=48000:duration=2",
            "-c:a",
            "pcm_s16le",
            str(wav),
        ],
        timeout=60.0,
        stage="wrap_test_tone",
    )
    dest = tmp_path / "canvas.mkv"
    result = wrap_audio_to_black_mkv(wav, dest)
    assert result == dest.resolve()
    assert dest.is_file()
    probe = _probe(dest)
    assert probe.has_video is True
    assert probe.has_audio is True
    assert abs(probe.duration_sec - 2.0) <= 0.35
    assert not list(tmp_path.glob("*.mp4"))
    with pytest.raises(ValueError, match="output_must_be_mkv"):
        wrap_audio_to_black_mkv(wav, tmp_path / "bad.mp4")


def test_job_state_hide_v1_default(tmp_path: Path) -> None:
    job = JobState(
        job_id="j",
        project_dir=str(tmp_path),
        source_video="/tmp/source.mp4",
    )
    assert job.hide_v1 is False


def test_normalize_loudness_2pass_with_pre_filter(
    tmp_path: Path,
) -> None:
    source = tmp_path / "prefilter_source.wav"
    normalized = tmp_path / "prefilter_normalized.wav"
    _write_wav(source, amplitude=0.077)

    result = normalize_loudness_2pass(
        source,
        normalized,
        target_lufs=-16.0,
        true_peak_dbtp=-1.5,
        pre_filter="highpass=f=80",
    )
    assert normalized.is_file()
    output_lufs, output_tp = measure_loudness(normalized)
    assert abs(output_lufs - (-16.0)) <= 0.5
    assert output_tp <= -1.5
    assert abs(result["output_lufs"] - output_lufs) <= 0.05


def test_probe_media_rotation_display_dimensions(
    tmp_path: Path,
) -> None:
    import struct as _struct

    from vf_core.ffmpeg import find_ffmpeg as _find_ffmpeg
    from vf_core.ffmpeg import probe_media as _probe_media
    from vf_core.ffmpeg import run_ffmpeg_safe as _run

    source = tmp_path / "rotated.mp4"
    _run(
        [
            _find_ffmpeg(),
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=blue:s=640x360:d=1:r=30",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=48000:d=1",
            "-shortest",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            str(source),
        ],
        timeout=120.0,
        stage="rotation_probe_fixture",
    )
    # ffmpeg 6.1 ignores rotate=90 metadata on encode; patch the
    # first tkhd display matrix to a 90-degree rotation instead
    # (what real phones/Pixabay files carry).
    payload = bytearray(source.read_bytes())
    tkhd_at = payload.find(b"tkhd")
    assert tkhd_at > 0
    version = payload[tkhd_at + 4]
    matrix_at = (tkhd_at - 4) + (56 if version == 1 else 48)
    payload[matrix_at : matrix_at + 36] = _struct.pack(
        ">9i",
        0,
        0x00010000,
        0,
        -0x00010000,
        0,
        0,
        0,
        0,
        0x40000000,
    )
    source.write_bytes(bytes(payload))

    probe = _probe_media(source)

    assert probe.rotation in (90, 270)
    assert probe.display_width == probe.height
    assert probe.display_height == probe.width



def test_load_audio_envelope_corrupt_json_returns_none(tmp_path: Path) -> None:
    from vf_core.contracts import load_audio_envelope as _load_env

    envelope_path = tmp_path / "edited_audio_envelope.json"
    envelope_path.write_text("{broken", encoding="utf-8")
    job = JobState(
        job_id="job-corrupt",
        project_dir=str(tmp_path),
        source_video="/tmp/source.mp4",
        audio_envelope_path="edited_audio_envelope.json",
    )
    assert _load_env(job) is None
    assert _load_env(envelope_path) is None
    job_path = tmp_path / "job_state.json"
    write_json_atomic(job_path, job)
    assert _load_env(job_path) is None


def test_normalize_loudness_2pass_handles_silent_wav(tmp_path: Path) -> None:
    source = tmp_path / "silent.wav"
    output = tmp_path / "silent_normalized.wav"
    _write_wav(source, amplitude=0.0, seconds=1.0)
    result = normalize_loudness_2pass(
        source,
        output,
        target_lufs=-16.0,
        true_peak_dbtp=-1.5,
    )
    assert output.is_file()
    assert result["applied_gain_db"] == 0.0
    assert not math.isfinite(result["output_lufs"])


def test_normalize_loudness_2pass_adds_true_peak_limiter(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import vf_core.audio as audio_module

    source = tmp_path / "source.wav"
    normalized = tmp_path / "normalized.wav"
    _write_wav(source, amplitude=0.077)
    recorded_commands: list[list[str]] = []
    original_run = audio_module.run_ffmpeg_safe

    def _recording_run(command, **kwargs):
        recorded_commands.append([str(item) for item in command])
        return original_run(command, **kwargs)

    original_measure = audio_module.measure_loudness
    measured_once = {"done": False}

    def _fake_measure(path: Path) -> tuple[float, float]:
        if not measured_once["done"]:
            measured_once["done"] = True
            return -30.0, -10.0
        return original_measure(path)

    monkeypatch.setattr(audio_module, "run_ffmpeg_safe", _recording_run)
    monkeypatch.setattr(audio_module, "measure_loudness", _fake_measure)

    result = normalize_loudness_2pass(
        source,
        normalized,
        target_lufs=-16.0,
        true_peak_dbtp=-1.5,
    )
    assert result["applied_gain_db"] == pytest.approx(14.0)
    assert normalized.is_file()
    assert any(
        "alimiter=limit=-1.500dB:level=false" in part
        for command in recorded_commands
        for part in command
    )
