from __future__ import annotations

import math
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from vf_decup import asr, nle, verify
from vf_decup.models import (
    SAMPLE_RATE,
    AtomicClip,
    CutPlan,
    CutSegment,
    MediaInfo,
    frame_to_sample,
    resolve_spacing,
)


class _FakeTranscribeModel:
    def transcribe(self, _audio: np.ndarray, **_kwargs: object):
        segment = SimpleNamespace(
            start=0.0,
            end=0.4,
            text="ok",
            words=[
                SimpleNamespace(
                    word="ok",
                    start=0.1,
                    end=0.3,
                    probability=0.9,
                )
            ],
            compression_ratio=1.0,
            no_speech_prob=0.0,
        )
        return [segment], SimpleNamespace(
            language="pt",
            language_probability=0.9,
        )


def test_asr_rejects_nonfinite_and_out_of_range_params(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with pytest.raises(ValueError, match="max_slice_sec"):
        asr.sample_audio_for_glossary(
            [],
            np.zeros(1600, dtype=np.float32),
            max_slice_sec=float("nan"),
        )
    with pytest.raises(ValueError, match="max_slice_sec"):
        asr.sample_audio_for_glossary(
            [],
            np.zeros(1600, dtype=np.float32),
            max_slice_sec=0.0,
        )
    audio = np.zeros(1600, dtype=np.float32)
    for overrides in (
        {"vad_threshold": 1.5},
        {"vad_threshold": float("nan")},
        {"non_speech_min_sec": -0.1},
        {"non_speech_min_db": float("nan")},
    ):
        with pytest.raises(ValueError, match="invalid_macro_chunk_params"):
            asr.build_macro_chunks(
                audio,
                np.ones(1),
                np.zeros(1),
                noise_floor_db=-60.0,
                **overrides,
            )

    monkeypatch.setattr(asr, "MACRO_CHUNK_MAX_SEC", 1.0)
    monkeypatch.setattr(asr, "MACRO_CHUNK_OVERLAP_SEC", 5.0)
    chunks = asr._split_long_region(
        0,
        150,
        np.ones(200, dtype=np.float64),
        np.zeros(200, dtype=np.float64),
        total_samples_16k=150 * asr.BIN_SAMPLES_16K,
    )
    assert chunks
    assert all(chunk.end_sample_16k > chunk.start_sample_16k for chunk in chunks)


def test_consume_transcription_handles_nan_word_timestamps() -> None:
    segment = SimpleNamespace(
        start=float("nan"),
        end=float("nan"),
        text="ola",
        words=[
            SimpleNamespace(
                word="ola",
                start=float("nan"),
                end=float("nan"),
                probability=0.9,
            )
        ],
        no_speech_prob=0.0,
    )
    words, language, probability = asr._consume_transcription(
        [segment],
        None,
        chunk_offset_sec=0.0,
        vad_probs_10ms=np.zeros(10, dtype=np.float64),
        total_samples=SAMPLE_RATE,
    )
    assert language is None and probability is None
    assert len(words) == 1
    assert words[0].text == "ola"
    assert isinstance(words[0].start_sample, int)
    assert isinstance(words[0].end_sample, int)
    assert words[0].end_sample > words[0].start_sample
    assert math.isfinite(words[0].start_sample)

    nan_compression = SimpleNamespace(
        start=0.0,
        end=1.0,
        text="ola",
        words=[SimpleNamespace(word="ola", start=0.0, end=0.5)],
        compression_ratio=float("nan"),
    )
    discarded, _lang, _prob = asr._consume_transcription(
        [nan_compression],
        None,
        chunk_offset_sec=0.0,
        vad_probs_10ms=np.zeros(10, dtype=np.float64),
        total_samples=SAMPLE_RATE,
    )
    assert discarded == []


def test_transcribe_unloads_cuda_before_cpu_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(asr, "detect_cuda_available", lambda: True)
    events: list[str] = []
    model = _FakeTranscribeModel()

    def factory(
        _size: str,
        *,
        device: str,
        compute_type: str,
    ) -> _FakeTranscribeModel:
        del compute_type
        events.append(f"factory:{device}")
        if device == "cuda":
            raise RuntimeError("CUDA OOM")
        return model

    def unload() -> None:
        events.append("unload")

    monkeypatch.setattr(asr, "unload_asr_models", unload)
    audio = np.zeros(asr.ASR_SAMPLE_RATE * 2, dtype=np.float32)
    rms = np.full(200, -20.0, dtype=np.float64)
    result = asr.transcribe_audio_batched(
        audio,
        rms,
        vad_probs_fn=lambda _audio: np.ones(200),
        model_factory=factory,
    )
    assert result.device_used == "cpu"
    assert result.cuda_fallback_reason is not None
    assert events == ["factory:cuda", "unload", "factory:cpu"]

    sample_events: list[str] = []

    def sample_factory(
        _size: str,
        *,
        device: str,
        compute_type: str,
    ) -> SimpleNamespace:
        del compute_type
        sample_events.append(f"factory:{device}")
        if device == "cuda":
            raise RuntimeError("CUDA OOM")
        return SimpleNamespace(
            transcribe=lambda *_args, **_kwargs: (
                iter([SimpleNamespace(text="amostra")]),
                None,
            )
        )

    monkeypatch.setattr(
        asr,
        "unload_asr_models",
        lambda: sample_events.append("unload"),
    )
    clip = AtomicClip(
        clip_id=1,
        kind="speech",
        start_sample=0,
        end_sample=16000,
        words=[],
    )
    sampled = asr.sample_audio_for_glossary(
        [clip],
        np.zeros(16000, dtype=np.float32),
        model_factory=sample_factory,
    )
    assert sampled["sample_text"] == "amostra"
    assert sample_events == ["factory:cuda", "unload", "factory:cpu"]


def test_verify_model_cache_is_thread_safe(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(verify, "detect_cuda_available", lambda: False)
    model = _FakeTranscribeModel()
    monkeypatch.setattr(
        asr,
        "_transcription_model",
        lambda *_args, **_kwargs: model,
    )
    rendered = np.zeros(1600, dtype=np.float32)

    def worker(index: int) -> bool:
        for iteration in range(12):
            keep = (index + iteration) % 2 == 0
            verify.set_model_keep_loaded(keep)
            heard, texts = verify._transcribe_windows(
                [(0, 1600)],
                rendered,
                plan=None,
                language="pt",
                model_size="tiny",
                hotwords=None,
                model_factory=None,
                keep_model_loaded=True,
            )
            assert texts == ["ok"]
            assert len(heard) == 1
        return True

    with ThreadPoolExecutor(max_workers=4) as executor:
        assert all(executor.map(worker, range(4)))
    verify.set_model_keep_loaded(False)


def test_verify_dead_silences_bounds_and_nan_audio(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with pytest.raises(ValueError, match="max_allowed_silence_ms must be positive"):
        verify.detect_dead_silences(
            np.zeros(1600, dtype=np.float32),
            noise_floor_db=-60.0,
            hf_floor_db=-70.0,
            max_allowed_silence_ms=0,
        )
    bad_audio = np.full(16000, np.nan, dtype=np.float32)
    bad_audio[::2] = np.inf
    dead = verify.detect_dead_silences(
        bad_audio,
        noise_floor_db=-60.0,
        hf_floor_db=-70.0,
        max_allowed_silence_ms=500,
    )
    assert dead
    assert all(
        math.isfinite(float(item["start_sec"]))
        and math.isfinite(float(item["end_sec"]))
        for item in dead
    )

    class _NanWordModel:
        def transcribe(self, _audio: np.ndarray, **_kwargs: object):
            return [
                SimpleNamespace(
                    start=float("nan"),
                    text="ola",
                    words=[
                        SimpleNamespace(
                            word="ola",
                            start=float("inf"),
                            end=float("nan"),
                        )
                    ],
                )
            ], None

    monkeypatch.setattr(verify, "detect_cuda_available", lambda: False)
    monkeypatch.setattr(
        asr,
        "_transcription_model",
        lambda *_args, **_kwargs: _NanWordModel(),
    )
    heard, texts = verify._transcribe_windows(
        [(0, 1600)],
        np.zeros(1600, dtype=np.float32),
        plan=None,
        language="pt",
        model_size="tiny",
        hotwords=None,
        model_factory=None,
    )
    assert texts == ["ola"]
    assert len(heard) == 1
    assert math.isfinite(float(heard[0]["start_sec"]))
    assert math.isfinite(float(heard[0]["end_sec"]))


def _nle_media(tmp_path: Path, total_frames: int = 30) -> MediaInfo:
    source = tmp_path / "source.mp4"
    source.write_bytes(b"source")
    return MediaInfo(
        path=str(source),
        duration_sec=total_frames / 30.0,
        width=1280,
        height=720,
        fps_num=30,
        fps_den=1,
        total_frames=total_frames,
        has_audio=True,
    )


def _single_segment_plan(
    media: MediaInfo,
    *,
    source_in_frame: int,
    source_out_frame: int,
    timeline_in_frame: int,
    timeline_out_frame: int,
) -> CutPlan:
    source_in = frame_to_sample(source_in_frame, media.fps_num, media.fps_den)
    source_out = frame_to_sample(source_out_frame, media.fps_num, media.fps_den)
    timeline_in = frame_to_sample(
        timeline_in_frame,
        media.fps_num,
        media.fps_den,
    )
    timeline_out = frame_to_sample(
        timeline_out_frame,
        media.fps_num,
        media.fps_den,
    )
    segment = CutSegment(
        clip_id="s1",
        source_in_frame=source_in_frame,
        source_out_frame=source_out_frame,
        timeline_in_frame=timeline_in_frame,
        timeline_out_frame=timeline_out_frame,
        audio_source_in_sample=source_in,
        audio_source_out_sample=source_out,
        audio_timeline_in_sample=timeline_in,
        audio_timeline_out_sample=timeline_out,
        fade_in_samples=0,
        fade_out_samples=0,
        first_word_start_sample=source_in,
        last_word_end_sample=source_out,
    )
    return CutPlan(
        source_path=media.path,
        media=media,
        aggressiveness="tight",
        spacing=resolve_spacing("tight"),
        cut_mode="hard",
        segments=[segment],
        removed_segments=[],
        total_timeline_samples=timeline_out,
        edited_duration_sec=timeline_out / SAMPLE_RATE,
    )


def test_validate_nle_wraps_bad_fps_and_timecode_as_nle_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    media = _nle_media(tmp_path)
    plan = _single_segment_plan(
        media,
        source_in_frame=0,
        source_out_frame=30,
        timeline_in_frame=0,
        timeline_out_frame=30,
    )
    output = tmp_path / "project.kdenlive"
    nle.write_kdenlive(plan, output)
    tree = ET.parse(output)
    root = tree.getroot()
    profile = root.find("profile")
    assert profile is not None
    profile.set("frame_rate_num", "0")
    bad_fps = tmp_path / "bad_fps.kdenlive"
    tree.write(bad_fps, encoding="utf-8", xml_declaration=True)
    monkeypatch.setattr(
        nle,
        "validate_kdenlive_file",
        lambda _path: {"video_clips": 1, "audio_clips": 1},
    )
    with pytest.raises(
        nle.NleError,
        match="Kdenlive profile has invalid frame rate",
    ):
        nle.validate_nle_file(bad_fps)

    root.find("profile").set("frame_rate_num", "30")
    audio_entries = nle._kdenlive_track_entries(root, audio=True)
    assert audio_entries
    audio_entries[0].set("in", "not-a-time")
    bad_tc = tmp_path / "bad_tc.kdenlive"
    tree.write(bad_tc, encoding="utf-8", xml_declaration=True)
    with pytest.raises(nle.NleError, match="invalid MLT timecode"):
        nle._validate_kdenlive(bad_tc, root, None)


def test_kdenlive_audio_clips_never_exceed_total_frames(tmp_path: Path) -> None:
    media = _nle_media(tmp_path, total_frames=30)
    plan = _single_segment_plan(
        media,
        source_in_frame=29,
        source_out_frame=30,
        timeline_in_frame=0,
        timeline_out_frame=2,
    )
    clips = nle._kdenlive_audio_clips(plan)
    assert len(clips) == 1
    clip = clips[0]
    assert clip.source_in_frame == 28
    assert clip.source_in_frame + clip.duration_frames <= media.total_frames
    assert clip.duration_frames == 2
