from __future__ import annotations

import hashlib
import json
import wave
from pathlib import Path

import numpy as np

from vf_cut import __version__, asr, mcp_server, media, models


def _write_synthetic_wav(path: Path, *, seconds: float = 4.0) -> None:
    rate = 16000
    samples = int(rate * seconds)
    time_axis = np.arange(samples) / rate
    signal = 0.04 * np.sin(2 * np.pi * 440 * time_axis)
    half = samples // 2
    signal[:half] = 0.0005 * np.sin(2 * np.pi * 100 * time_axis[:half])
    pcm = (np.clip(signal, -1.0, 1.0) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(pcm.tobytes())


def _read_wav_float32(path: Path) -> np.ndarray:
    with wave.open(str(path), "rb") as handle:
        raw = handle.readframes(handle.getnframes())
    return np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0


def _rms_db(samples: np.ndarray) -> float:
    return 20.0 * float(np.log10(max(float(np.sqrt(np.mean(samples**2))), 1e-9)))


def test_normalize_analysis_wav_linear_preserves_snr(tmp_path: Path) -> None:
    raw = tmp_path / "raw.wav"
    output = tmp_path / "analysis_16k.wav"
    _write_synthetic_wav(raw)

    metrics = media.normalize_analysis_wav_linear(raw, output)

    assert output.is_file()
    assert abs(metrics["output_lufs"] - (-16.0)) <= 1.5
    assert -12.0 <= metrics["applied_gain_db"] <= 20.0

    before = _read_wav_float32(raw)
    after = _read_wav_float32(output)
    half = min(before.size, after.size) // 2
    before_snr = _rms_db(before[:half]) - _rms_db(before[half:])
    after_snr = _rms_db(after[:half]) - _rms_db(after[half:])
    assert abs(before_snr - after_snr) <= 0.5


def test_build_initial_prompt_prioritizes_and_deduplicates() -> None:
    prompt = asr.build_initial_prompt(
        "pt",
        ["NVIDIA", "Howard Lutnick", "nvidia", "Blackwell"],
        "guerra dos chips",
    )

    assert prompt.startswith("Assunto e termos deste vídeo:")
    assert "NVIDIA" in prompt
    assert prompt.casefold().count("nvidia") == 1
    assert "Howard Lutnick" in prompt
    assert "Blackwell" in prompt
    assert len(prompt) <= 850


def test_build_initial_prompt_respects_char_limit() -> None:
    terms = [f"termo_incomum_{index}" for index in range(200)]
    prompt = asr.build_initial_prompt("en", terms, "semiconductors")
    assert len(prompt) <= 850
    assert prompt.startswith("Topic and terms in this video:")


def test_ensure_analysis_assets_uses_linear_norm(
    make_mp4,
    tmp_path: Path,
) -> None:
    video = make_mp4("norm.mp4", seconds=2.0, size="320x180")
    work = tmp_path / "work"

    assets = media.ensure_analysis_assets(video, work)

    assert assets.cached is False
    assert assets.norm_version == media.NORM_VERSION
    assert assets.input_lufs != 0.0
    assert assets.applied_gain_db != 0.0
    assert assets.output_lufs != 0.0
    assert (work / "analysis_16k.wav").is_file()

    payload = json.loads(
        (work / "analysis.json").read_text(encoding="utf-8")
    )
    assert payload["norm_version"] == media.NORM_VERSION
    assert payload["input_lufs"] == assets.input_lufs
    assert payload["applied_gain_db"] == assets.applied_gain_db

    cached = media.ensure_analysis_assets(video, work)
    assert cached.cached is True
    assert cached.input_lufs == assets.input_lufs


def test_manifest_cache_invalidates_when_prompt_changes(tmp_path: Path) -> None:
    video = tmp_path / "source.mp4"
    video.write_bytes(b"not-a-real-video")
    work = tmp_path / "work"
    work.mkdir()
    for name in (
        "media.json",
        "analysis.json",
        "analysis_16k.wav",
        "rms_10ms.npy",
        "transcript.json",
        "clips.json",
    ):
        (work / name).write_text("{}", encoding="utf-8")

    prompt = "Assunto e termos deste vídeo: NVIDIA"
    prompt_hash = hashlib.sha256(prompt.encode("utf-8")).hexdigest()
    stat = video.stat()
    manifest = {
        "version": __version__,
        "source_path": str(video),
        "source_mtime_ns": stat.st_mtime_ns,
        "source_size": stat.st_size,
        "language": "pt",
        "model_size": "large-v3-turbo",
        "model_used": "large-v3-turbo",
        "device_used": "cuda",
        "compute_type": "float16",
        "min_silence_ms": 150,
        "silence_threshold_db": None,
        "non_speech_min_sec": 1.2,
        "non_speech_min_db": -24.0,
        "vad_threshold": 0.3,
        "initial_prompt": prompt,
        "prompt_sha256": prompt_hash,
        "norm_version": media.NORM_VERSION,
    }
    manifest_path = work / "manifest.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    assert mcp_server._manifest_matches(
        work,
        video,
        "pt",
        "large-v3-turbo",
        150,
        None,
        1.2,
        -24.0,
        0.3,
        prompt,
        prompt_hash,
        media.NORM_VERSION,
    )

    manifest["prompt_sha256"] = hashlib.sha256(b"other").hexdigest()
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    assert not mcp_server._manifest_matches(
        work,
        video,
        "pt",
        "large-v3-turbo",
        150,
        None,
        1.2,
        -24.0,
        0.3,
        prompt,
        prompt_hash,
        media.NORM_VERSION,
    )


def test_analyze_impl_passes_glossary_and_reports_norm(
    make_mp4,
    tmp_path: Path,
    monkeypatch,
) -> None:
    video = make_mp4("analyze.mp4", seconds=1.5, size="320x180")
    work = tmp_path / "work"
    captured: dict[str, object] = {}
    clip = models.AtomicClip(
        clip_id=0,
        start_sample=0,
        end_sample=48000,
        text="NVIDIA e Blackwell",
    )

    def fake_transcribe(clips, audio, **kwargs):
        captured.update(kwargs)
        return asr.ClipTranscriptionResult(
            clips=list(clips),
            language="pt",
            language_probability=0.99,
            duration_sec=1.5,
            model_size="large-v3-turbo",
            device="cpu",
            compute_type="int8",
            device_used="cpu",
            device_requested="cpu",
            batch_count=1,
            editorial_counts={},
        )

    monkeypatch.setattr(
        mcp_server,
        "detect_atomic_clips",
        lambda *args, **kwargs: [clip],
    )
    monkeypatch.setattr(mcp_server, "transcribe_clips", fake_transcribe)
    result = mcp_server._analyze_impl(
        str(video),
        str(work),
        "pt",
        "large-v3-turbo",
        False,
        glossary=["NVIDIA", "Blackwell"],
        topic="chips de IA",
    )

    prompt = str(captured["initial_prompt"])
    assert prompt == ""
    assert "NVIDIA" in str(result["hotwords_used"])
    assert "Blackwell" in str(result["hotwords_used"])
    assert captured["glossary"] == ["NVIDIA", "Blackwell"]
    assert result["initial_prompt_used"] == ""
    assert result["norm_version"] == media.NORM_VERSION
    assert result["input_lufs"] != 0.0
    assert result["applied_gain_db"] != 0.0
    assert result["prompt_sha256"] == hashlib.sha256(
        f"\0{result['hotwords_used']}".encode()
    ).hexdigest()

    transcript = json.loads(
        (work / "transcript.json").read_text(encoding="utf-8")
    )
    assert transcript["prompt_sha256"] == result["prompt_sha256"]
    assert transcript["norm_version"] == media.NORM_VERSION
    assert transcript["clips"][0]["text"] == "NVIDIA e Blackwell"
