from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from vf_cut import asr as cut_asr
from vf_cut import models as cut_models
from vf_decup import asr as decup_asr

from vf_core.video_cache import (
    compute_video_fingerprint,
    load_shared_asr_cache,
    save_shared_asr_cache,
    shared_asr_cache_path,
)


def _video(tmp_path: Path, name: str = "video.mp4") -> Path:
    video = tmp_path / name
    video.write_bytes(f"video bytes {name}".encode())
    return video


def test_shared_asr_cache_helpers_roundtrip_and_misses(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("VF_STUDIO_DISABLE_SHARED_CACHE", raising=False)
    cache_root = tmp_path / "vf_cache"
    monkeypatch.setenv("VF_STUDIO_VIDEO_CACHE_DIR", str(cache_root))
    video = _video(tmp_path)
    path = shared_asr_cache_path(video, "tiny", "pt")
    assert path.parent.name == "asr_shared"
    assert path.name == "asr_tiny_pt.json"

    payload = {
        "words": [
            {
                "text": "ola",
                "start_sample": 0,
                "end_sample": 16000,
                "probability": 0.9,
            }
        ],
        "segments": [
            {
                "kind": "speech",
                "clip_id": 1,
                "start_sample": 0,
                "end_sample": 32000,
                "text": "ola",
            }
        ],
    }
    saved = save_shared_asr_cache(
        video,
        "tiny",
        "pt",
        payload,
        glossary=["OpenCode"],
    )
    assert saved == path
    assert path.is_file()
    stored = json.loads(path.read_text(encoding="utf-8"))
    assert stored["words"] == payload["words"]
    assert stored["segments"] == payload["segments"]
    assert stored["video_fingerprint"] == compute_video_fingerprint(video)
    assert stored["glossary_hash"]

    loaded = load_shared_asr_cache(
        video,
        "tiny",
        "pt",
        glossary=["OpenCode"],
    )
    assert loaded is not None
    assert loaded["words"] == payload["words"]
    assert loaded["segments"] == payload["segments"]
    assert (
        load_shared_asr_cache(video, "tiny", "pt", glossary=["Outro"])
        is None
    )
    assert load_shared_asr_cache(video, "tiny", "pt") is None
    assert load_shared_asr_cache(video, "base", "pt") is None

    path.write_text("{broken", encoding="utf-8")
    assert (
        load_shared_asr_cache(
            video,
            "tiny",
            "pt",
            glossary=["OpenCode"],
        )
        is None
    )
    save_shared_asr_cache(
        video,
        "tiny",
        "pt",
        payload,
        glossary=["OpenCode"],
    )
    divergent = json.loads(path.read_text(encoding="utf-8"))
    divergent["video_fingerprint"] = "0" * 64
    path.write_text(json.dumps(divergent), encoding="utf-8")
    assert (
        load_shared_asr_cache(
            video,
            "tiny",
            "pt",
            glossary=["OpenCode"],
        )
        is None
    )
    save_shared_asr_cache(
        video,
        "tiny",
        "pt",
        payload,
        glossary=["OpenCode"],
    )
    assert (
        load_shared_asr_cache(
            video,
            "tiny",
            "pt",
            glossary=["OpenCode"],
        )
        is not None
    )


def test_shared_asr_cache_misses_when_one_video_byte_changes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("VF_STUDIO_DISABLE_SHARED_CACHE", raising=False)
    monkeypatch.setenv(
        "VF_STUDIO_VIDEO_CACHE_DIR",
        str(tmp_path / "one_byte_cache"),
    )
    video = _video(tmp_path, "mutable.mp4")
    payload = {"words": [{"text": "ola"}], "segments": []}
    save_shared_asr_cache(
        video,
        "tiny",
        "pt",
        payload,
        glossary=["OpenCode"],
    )
    original_fingerprint = compute_video_fingerprint(video)
    first_path = shared_asr_cache_path(video, "tiny", "pt")
    assert (
        load_shared_asr_cache(
            video,
            "tiny",
            "pt",
            glossary=["OpenCode"],
        )
        is not None
    )

    raw = bytearray(video.read_bytes())
    raw[-1] ^= 0x01
    video.write_bytes(bytes(raw))
    changed_fingerprint = compute_video_fingerprint(video)
    assert changed_fingerprint != original_fingerprint
    assert (
        load_shared_asr_cache(
            video,
            "tiny",
            "pt",
            glossary=["OpenCode"],
        )
        is None
    )

    new_payload = {"words": [{"text": "novo"}], "segments": []}
    saved = save_shared_asr_cache(
        video,
        "tiny",
        "pt",
        new_payload,
        glossary=["OpenCode"],
    )
    assert saved is not None
    assert saved != first_path
    reloaded = load_shared_asr_cache(
        video,
        "tiny",
        "pt",
        glossary=["OpenCode"],
    )
    assert reloaded is not None
    assert reloaded["video_fingerprint"] == changed_fingerprint
    assert reloaded["words"] == new_payload["words"]


def test_shared_asr_cache_opt_out_disables_read_and_write(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cache_root = tmp_path / "disabled_cache"
    monkeypatch.setenv("VF_STUDIO_VIDEO_CACHE_DIR", str(cache_root))
    monkeypatch.setenv("VF_STUDIO_DISABLE_SHARED_CACHE", "1")
    video = _video(tmp_path, "disabled.mp4")
    path = shared_asr_cache_path(video, "tiny", "pt")
    payload = {"words": [], "segments": []}

    assert load_shared_asr_cache(video, "tiny", "pt") is None
    assert save_shared_asr_cache(video, "tiny", "pt", payload) is None
    assert not path.exists()
    assert not cache_root.exists()


class _CutFakeModel:
    def __init__(self) -> None:
        self.calls = 0

    def transcribe(self, audio: np.ndarray, **kwargs: object):
        del kwargs
        self.calls += 1
        words = [
            SimpleNamespace(
                word="ola",
                start=0.30,
                end=0.60,
                probability=0.9,
            ),
            SimpleNamespace(
                word="mundo",
                start=0.70,
                end=1.00,
                probability=0.9,
            ),
        ]
        segment = SimpleNamespace(
            start=0.0,
            end=1.2,
            text="ola mundo",
            words=words,
            compression_ratio=1.0,
            no_speech_prob=0.0,
        )
        info = SimpleNamespace(
            language="pt",
            language_probability=0.9,
            duration=audio.size / 16000.0,
        )
        return [segment], info


class _DecupFakeModel:
    def __init__(self) -> None:
        self.calls = 0

    def transcribe(self, audio: np.ndarray, **kwargs: object):
        del kwargs
        self.calls += 1
        words = [
            SimpleNamespace(
                word="alpha",
                start=0.10,
                end=0.50,
                probability=0.9,
            ),
            SimpleNamespace(
                word="beta",
                start=0.60,
                end=1.00,
                probability=0.9,
            ),
        ]
        segment = SimpleNamespace(
            start=0.0,
            end=1.2,
            text="alpha beta",
            words=words,
            compression_ratio=1.0,
            no_speech_prob=0.0,
        )
        info = SimpleNamespace(
            language="pt",
            language_probability=0.95,
            duration=audio.size / 16000.0,
        )
        return [segment], info


def test_shared_asr_cache_reused_across_vf_cut_and_vf_decup(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("VF_STUDIO_DISABLE_SHARED_CACHE", raising=False)
    monkeypatch.setenv(
        "VF_STUDIO_VIDEO_CACHE_DIR",
        str(tmp_path / "shared_cache"),
    )
    sample_rate = cut_asr.ASR_SAMPLE_RATE
    audio = np.zeros(sample_rate * 2, dtype=np.float32)
    rms = np.full(200, -20.0, dtype=np.float64)

    video_cut = _video(tmp_path, "from_cut.mp4")
    cut_model = _CutFakeModel()
    cut_factory_calls: list[object] = []

    def cut_factory(*args: object, **kwargs: object) -> _CutFakeModel:
        cut_factory_calls.append((args, kwargs))
        return cut_model

    clip = cut_models.AtomicClip(
        clip_id=1,
        start_sample=0,
        end_sample=2 * cut_models.SAMPLE_RATE,
        text="",
        words=[],
        vad_speech_prob=1.0,
        peak_db=-20.0,
    )
    cut_result = cut_asr.transcribe_clips(
        [clip],
        audio,
        language="pt",
        model_size="tiny",
        glossary=["OpenCode"],
        topic="",
        video_path=str(video_cut),
        model_factory=cut_factory,
    )
    assert cut_factory_calls
    assert cut_model.calls >= 1
    assert [word.text for word in cut_result.clips[0].words] == [
        "ola",
        "mundo",
    ]
    cut_cache_path = shared_asr_cache_path(video_cut, "tiny", "pt")
    assert cut_cache_path.is_file()

    def fail_factory(*args: object, **kwargs: object) -> object:
        raise AssertionError("Whisper must not be loaded on cache hit")

    def fail_vad(*args: object, **kwargs: object) -> object:
        raise AssertionError("VAD must not run on cache hit")

    decup_result = decup_asr.transcribe_audio_batched(
        audio,
        rms,
        language="pt",
        model_size="tiny",
        glossary=["OpenCode"],
        topic="",
        vad_probs_fn=fail_vad,
        model_factory=fail_factory,
        video_path=str(video_cut),
    )
    assert [word.text for word in decup_result.words] == [
        "ola",
        "mundo",
    ]

    video_decup = _video(tmp_path, "from_decup.mp4")
    decup_model = _DecupFakeModel()
    decup_factory_calls: list[object] = []

    def decup_factory(
        *args: object,
        **kwargs: object,
    ) -> _DecupFakeModel:
        decup_factory_calls.append((args, kwargs))
        return decup_model

    decup_first = decup_asr.transcribe_audio_batched(
        audio,
        rms,
        language="pt",
        model_size="tiny",
        glossary=[],
        topic="",
        vad_probs_fn=lambda _audio: np.ones(200),
        model_factory=decup_factory,
        video_path=str(video_decup),
    )
    assert decup_factory_calls
    assert [word.text for word in decup_first.words] == [
        "alpha",
        "beta",
    ]
    decup_cache_path = shared_asr_cache_path(video_decup, "tiny", "pt")
    assert decup_cache_path.is_file()

    def fail_cut_factory(*args: object, **kwargs: object) -> object:
        raise AssertionError("Whisper must not be loaded on cache hit")

    cut_from_decup = cut_asr.transcribe_clips(
        [clip],
        audio,
        language="pt",
        model_size="tiny",
        glossary=[],
        topic="",
        video_path=str(video_decup),
        model_factory=fail_cut_factory,
    )
    assert [word.text for word in cut_from_decup.clips[0].words] == [
        "alpha",
        "beta",
    ]
