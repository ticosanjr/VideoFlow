from __future__ import annotations

import json
import math
import sys
import types
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from pydantic import ValidationError

from vf_decup import acoustic, aligner, media, models


def _media_info() -> models.MediaInfo:
    return models.MediaInfo(
        path="/tmp/source.mp4",
        duration_sec=1.0,
        width=1280,
        height=720,
        fps_num=30,
        fps_den=1,
        total_frames=30,
        has_audio=True,
    )


def _write_wav_16k(path: Path, samples: np.ndarray | None = None) -> Path:
    data = samples
    if data is None:
        count = 16000
        data = 0.1 * np.sin(np.linspace(0.0, 20.0 * math.pi, count))
    pcm = np.clip(np.round(data * 32767.0), -32768, 32767).astype("<i2")
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(16000)
        handle.writeframes(pcm.tobytes())
    return path


def test_models_reject_nan_and_infinity() -> None:
    with pytest.raises(ValidationError):
        models.MediaInfo(
            path="/tmp/source.mp4",
            duration_sec=float("nan"),
            width=1280,
            height=720,
            fps_num=30,
            fps_den=1,
            total_frames=30,
        )
    with pytest.raises(ValidationError):
        models.RiskyCut(
            clip_id="s1",
            edge="start",
            edit_sec=0.0,
            source_sec=0.0,
            edge_db=float("inf"),
            margin_above_floor_db=1.0,
        )
    with pytest.raises(ValidationError):
        models.CutPlan(
            source_path="/tmp/source.mp4",
            media=_media_info(),
            aggressiveness="tight",
            spacing=models.resolve_spacing("tight"),
            cut_mode="hard",
            total_timeline_samples=0,
            edited_duration_sec=float("nan"),
        )


def test_review_flag_rejects_inverted_bounds() -> None:
    with pytest.raises(
        ValidationError,
        match="source_end_sec must be greater than source_start_sec",
    ):
        models.ReviewFlag(
            kind="internal_stutter",
            source_start_sec=5.0,
            source_end_sec=2.0,
        )
    with pytest.raises(ValidationError):
        models.ReviewFlag(
            kind="internal_stutter",
            source_start_sec=2.0,
            source_end_sec=2.0,
        )


def test_load_wav_16k_corrupt_raises_media_error(tmp_path: Path) -> None:
    corrupt = tmp_path / "corrupt.wav"
    corrupt.write_bytes(b"not-a-wav")
    with pytest.raises(media.MediaError) as exc_info:
        media.load_wav_16k_float32(corrupt)
    assert exc_info.value.code == "invalid_wav"


def test_probe_and_loudness_malformed_payload_raise_media_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = tmp_path / "source.mp4"
    source.write_bytes(b"media")
    monkeypatch.setattr(media, "find_ffprobe", lambda: "/bin/ffprobe")
    monkeypatch.setattr(
        media,
        "_run",
        lambda *_args, **_kwargs: SimpleNamespace(stdout="{broken"),
    )
    with pytest.raises(media.MediaError) as probe_error:
        media._probe_stream_extras(
            source,
            SimpleNamespace(video_stream_index=0, audio_stream_index=1),
        )
    assert probe_error.value.code == "ffprobe_invalid_json"
    assert probe_error.value.stage == "ffprobe"

    for payload in ({}, {"input_i": "nan", "input_tp": -1.0}):
        monkeypatch.setattr(
            media,
            "_measure_loudness_payload",
            lambda *_args, _payload=payload, **_kwargs: _payload,
        )
        with pytest.raises(media.MediaError) as loud_error:
            media.measure_loudness_details(source)
        assert loud_error.value.code == "loudnorm_failed"


def test_ffmpeg_timeout_and_cache_handle_nonfinite_values(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("VF_DECUP_FFMPEG_TIMEOUT", raising=False)
    monkeypatch.delenv("VF_CUT_FFMPEG_TIMEOUT", raising=False)
    assert media._ffmpeg_timeout(None) == 600
    assert media._ffmpeg_timeout(float("nan")) == 600
    assert media._ffmpeg_timeout(float("inf")) == 600
    assert media._ffmpeg_timeout(-5.0) == 600

    source = tmp_path / "source.mp4"
    source.write_bytes(b"fake media payload")
    work = tmp_path / "work"
    media_info = models.MediaInfo(
        path=str(source.resolve()),
        duration_sec=0.5,
        width=1280,
        height=720,
        fps_num=30,
        fps_den=1,
        total_frames=15,
        has_audio=True,
    )
    probe_calls: list[int] = []

    def fake_probe(_path: object) -> models.MediaInfo:
        probe_calls.append(1)
        return media_info

    def fake_extract(
        _source: object,
        output: object,
        *,
        duration_sec: float | None = None,
    ) -> Path:
        del duration_sec
        return _write_wav_16k(Path(output))

    monkeypatch.setattr(media, "probe_media", fake_probe)
    monkeypatch.setattr(media, "extract_analysis_wav", fake_extract)
    first = media.ensure_analysis_assets(source, work)
    assert first.cached is False
    assert len(probe_calls) == 1
    payload = json.loads((work / "analysis.json").read_text(encoding="utf-8"))
    payload["applied_gain_db"] = float("nan")
    (work / "analysis.json").write_text(json.dumps(payload), encoding="utf-8")
    refreshed = media.ensure_analysis_assets(source, work)
    assert refreshed.cached is False
    assert len(probe_calls) == 2


def test_acoustic_and_aligner_sanitize_nonfinite_audio(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bad_audio = np.full(1600, np.nan, dtype=np.float32)
    bad_audio[::3] = np.inf
    bad_audio[1::3] = -np.inf
    rms, hf = acoustic.compute_rms_and_hf_10ms(bad_audio)
    assert np.all(np.isfinite(rms))
    assert np.all(np.isfinite(hf))
    assert np.all(rms == -80.0)
    assert np.all(hf == -80.0)
    with pytest.raises(ValueError, match="invalid_band_limits"):
        acoustic.compute_rms_and_hf_10ms(
            np.zeros(1600),
            low_hz=float("nan"),
        )
    with pytest.raises(ValueError, match="invalid_band_limits"):
        acoustic.compute_rms_and_hf_10ms(np.zeros(1600), high_hz=-1.0)

    word = models.WordNode(
        word_id=0,
        clip_id=0,
        index_in_clip=0,
        text="casa",
        norm_text="casa",
        phonetic_start_sample=4800,
        phonetic_end_sample=9600,
        acoustic_start_sample=4800,
        acoustic_end_sample=9600,
    )
    with pytest.raises(ValueError):
        acoustic.expand_word_acoustic_bounds(
            [word],
            np.zeros(10),
            np.zeros(10),
            noise_floor_db=-60.0,
            hf_noise_floor_db=-70.0,
            media_samples=-1,
        )
    with pytest.raises(ValueError):
        acoustic.clamp_stretched_word_bounds(
            [word],
            np.full(10, -20.0),
            tail_silence_threshold_ms=0,
        )
    with pytest.raises(ValueError):
        acoustic.clamp_stretched_word_bounds(
            [word],
            np.full(10, -20.0),
            release_margin_sec=float("nan"),
        )
    with pytest.raises(ValueError):
        acoustic.trim_dead_tail_bounds(
            0,
            48000,
            np.full(10, -20.0),
            dead_tail_threshold_ms=0,
        )
    with pytest.raises(ValueError):
        acoustic.trim_dead_tail_bounds(
            0,
            48000,
            np.full(10, -20.0),
            fade_ms=-1,
        )

    captured: list[np.ndarray] = []

    def fake_forward(
        _model: object,
        waveform: np.ndarray,
        _device: str,
    ) -> np.ndarray:
        captured.append(np.asarray(waveform, dtype=np.float64).copy())
        return np.zeros((5, 4), dtype=np.float64)

    monkeypatch.setattr(aligner, "_forward_emissions", fake_forward)
    bad_align_audio = np.full(16000, np.nan, dtype=np.float32)
    bad_align_audio[1::2] = np.inf
    bundle = aligner._Bundle(model=object(), tokenizer={"-": 0, "a": 1})
    raw_word = SimpleNamespace(
        text="a",
        start_sample=0,
        end_sample=48000,
        probability=0.9,
        clip_id=0,
    )
    nodes, error = aligner.align_words_global(
        [raw_word],
        bad_align_audio,
        language="pt",
        device="cpu",
        bundle_loader=lambda _device: bundle,
    )
    assert error is None
    assert len(nodes) == 1
    assert captured and all(np.all(np.isfinite(item)) for item in captured)
    assert all(np.all(item == 0.0) for item in captured)
    for node in nodes:
        assert node.phonetic_start_sample >= 0
        assert node.phonetic_end_sample > node.phonetic_start_sample
        assert node.acoustic_end_sample > node.acoustic_start_sample


def test_aligner_bundle_cache_thread_safe_and_signature_resilient(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _FakeModel:
        def to(self, _target: str) -> _FakeModel:
            return self

        def eval(self) -> None:
            return None

    class _FakeMMS:
        @staticmethod
        def get_model() -> _FakeModel:
            return _FakeModel()

        @staticmethod
        def get_tokenizer() -> dict[str, int]:
            return {"-": 0, "a": 1}

        @staticmethod
        def get_aligner() -> None:
            return None

    torchaudio_module = types.ModuleType("torchaudio")
    pipelines_module = types.ModuleType("torchaudio.pipelines")
    pipelines_module.MMS_FA = _FakeMMS
    torchaudio_module.pipelines = pipelines_module
    monkeypatch.setitem(sys.modules, "torchaudio", torchaudio_module)
    monkeypatch.setitem(sys.modules, "torchaudio.pipelines", pipelines_module)
    monkeypatch.setattr(aligner, "_resolve_device", lambda _device: "cpu")
    monkeypatch.setattr(aligner, "aligner_status", lambda: {"ok": True})

    def worker(_index: int) -> str:
        bundle = aligner._load_bundle(None, "cpu")
        aligner.unload_aligner_models()
        return type(bundle.model).__name__

    with ThreadPoolExecutor(max_workers=4) as executor:
        results = list(executor.map(worker, range(4)))
    assert results == ["_FakeModel"] * 4

    audio = np.zeros(16000, dtype=np.float32)
    malformed = SimpleNamespace(
        text="abc",
        start_sample="bad",
        end_sample=None,
        probability=object(),
        clip_id="bad",
    )
    signature = aligner._cache_signature([malformed], audio, "pt")
    assert isinstance(signature, str) and len(signature) == 64
    assert signature == aligner._cache_signature([malformed], audio, "pt")
    start, end = aligner._anchor_bounds(malformed, 48000)
    assert start >= 0 and end > start
    node = aligner._word_to_node(
        malformed,
        0,
        norm_text="abc",
        start_sample=start,
        end_sample=end,
        align_score=0.0,
        align_source="whisper_fallback",
    )
    assert node.asr_prob is None
    assert node.clip_id == 0
