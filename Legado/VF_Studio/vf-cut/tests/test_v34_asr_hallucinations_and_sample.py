from __future__ import annotations

from types import SimpleNamespace

import numpy as np

from vf_cut import asr, models


def _clip(
    clip_id: int,
    start_sec: float,
    end_sec: float,
    text: str,
    *,
    vad: float = 1.0,
) -> models.AtomicClip:
    return models.AtomicClip(
        clip_id=clip_id,
        start_sample=models.seconds_to_samples(start_sec),
        end_sample=models.seconds_to_samples(end_sec),
        text=text,
        vad_speech_prob=vad,
    )


def _words(count: int, *, start_sec: float = 0.3) -> list[SimpleNamespace]:
    words: list[SimpleNamespace] = []
    for index in range(count):
        start = start_sec + index * 0.03
        words.append(
            SimpleNamespace(
                word=f"w{index}",
                start=start,
                end=start + 0.02,
                probability=0.9,
            )
        )
    return words


class _FakeSegmentModel:
    def __init__(
        self,
        words: list[SimpleNamespace] | None = None,
        *,
        compression_ratio: float = 1.0,
    ) -> None:
        self.words = words or []
        self.compression_ratio = compression_ratio
        self.calls: list[dict[str, object]] = []

    def transcribe(self, audio: np.ndarray, **kwargs: object):
        self.calls.append(kwargs)
        segment = SimpleNamespace(
            start=0.0,
            end=audio.size / asr.ASR_SAMPLE_RATE,
            text=" ".join(word.word for word in self.words),
            words=self.words,
            compression_ratio=self.compression_ratio,
            no_speech_prob=0.0,
        )
        info = SimpleNamespace(
            language="pt",
            language_probability=0.9,
            duration=audio.size / asr.ASR_SAMPLE_RATE,
        )
        return iter([segment]), info


def test_impossible_speech_rate_is_hallucination() -> None:
    rapid_22 = _clip(
        0,
        0.0,
        0.8,
        "Acesse o nosso site www.openai.com .br agora e confira "
        "as novidades do canal com a gente hoje mesmo sem falta",
    )
    rapid_14 = _clip(
        1,
        1.0,
        1.5,
        "Acesse o nosso site e confira o link na descrição agora",
    )

    asr._mark_clip_flags([rapid_22, rapid_14])

    assert "HALLUCINATION" in rapid_22.flags
    assert "HALLUCINATION" in rapid_14.flags


def test_short_credit_and_noise_tokens_are_hallucinations() -> None:
    clips = [
        _clip(0, 0.0, 0.5, "Ahem."),
        _clip(1, 0.6, 1.1, "Waits"),
        _clip(2, 1.2, 1.7, "3."),
        _clip(
            3,
            2.0,
            2.3,
            "Transcrição e Legendas Pedro Ribeiro Carta",
        ),
    ]

    asr._mark_clip_flags(clips)

    assert all("HALLUCINATION" in clip.flags for clip in clips)


def test_um_and_e_isso_are_not_hallucinations() -> None:
    clips = [
        _clip(0, 0.0, 1.0, "Um"),
        _clip(1, 1.5, 2.5, "É isso."),
    ]

    asr._mark_clip_flags(clips)

    assert "HALLUCINATION" not in clips[0].flags
    assert "HALLUCINATION" not in clips[1].flags


def test_rescue_rejects_impossible_speech_rate() -> None:
    clip = _clip(0, 0.0, 0.5, "")
    model = _FakeSegmentModel(_words(6))
    audio = np.zeros(int(0.5 * asr.ASR_SAMPLE_RATE), dtype=np.float32)

    asr._rescue_undertranscribed_clips(
        model,
        [clip],
        audio,
        language="pt",
        hotwords="OpenAI",
        use_hotwords=True,
    )

    assert clip.words == []
    assert clip.text == ""


def test_rescue_disables_hotwords_for_short_clips() -> None:
    short = _clip(0, 0.0, 0.8, "")
    long = _clip(1, 0.0, 1.5, "")
    short_model = _FakeSegmentModel([])
    long_model = _FakeSegmentModel([])
    short_audio = np.zeros(int(0.8 * asr.ASR_SAMPLE_RATE), dtype=np.float32)
    long_audio = np.zeros(int(1.5 * asr.ASR_SAMPLE_RATE), dtype=np.float32)

    asr._rescue_undertranscribed_clips(
        short_model,
        [short],
        short_audio,
        language="pt",
        hotwords="OpenAI",
        use_hotwords=True,
    )
    asr._rescue_undertranscribed_clips(
        long_model,
        [long],
        long_audio,
        language="pt",
        hotwords="OpenAI",
        use_hotwords=True,
    )

    assert "hotwords" not in short_model.calls[0]
    assert long_model.calls[0]["hotwords"] == "OpenAI"


def test_rescue_skips_crisper_backend() -> None:
    class _BoomModel:
        def transcribe(self, *args: object, **kwargs: object):
            raise AssertionError("rescue must not run for crisper")

    clip = _clip(0, 0.0, 1.5, "")
    asr._rescue_undertranscribed_clips(
        _BoomModel(),
        [clip],
        np.zeros(int(1.5 * asr.ASR_SAMPLE_RATE), dtype=np.float32),
        language="pt",
        hotwords="OpenAI",
        use_hotwords=True,
        asr_backend="crisper_whisper",
    )


def test_rescue_rejects_high_compression_segment() -> None:
    clip = _clip(0, 0.0, 1.5, "")
    model = _FakeSegmentModel(
        _words(3, start_sec=0.3),
        compression_ratio=3.1,
    )

    asr._rescue_undertranscribed_clips(
        model,
        [clip],
        np.zeros(int(1.5 * asr.ASR_SAMPLE_RATE), dtype=np.float32),
        language="pt",
        hotwords=None,
        use_hotwords=False,
    )

    assert clip.words == []


def test_isolated_clip_at_end_is_isolated() -> None:
    previous = _clip(0, 0.0, 1.0, "frase anterior completa")
    last = _clip(1, 1.05, 1.6, "Tchau.")

    assert asr._is_isolated_clip(last, previous, None) is True


class _SampleModel:
    def __init__(self, text: str = "Sam Altman e Anthropic") -> None:
        self.text = text
        self.audios: list[np.ndarray] = []

    def transcribe(self, audio: np.ndarray, **kwargs: object):
        self.audios.append(np.asarray(audio, dtype=np.float32).copy())
        return iter([SimpleNamespace(text=self.text)]), SimpleNamespace(
            language="pt",
            language_probability=0.9,
            duration=audio.size / asr.ASR_SAMPLE_RATE,
        )


def _sample_clips(
    count: int,
    *,
    duration: float = 5.0,
    first_duration: float = 0.3,
) -> list[models.AtomicClip]:
    clips: list[models.AtomicClip] = []
    cursor = 0.0
    for index in range(count):
        clip_duration = first_duration if index == 0 else duration
        clips.append(
            _clip(
                index,
                cursor,
                cursor + clip_duration,
                f"conteudo {index}",
            )
        )
        cursor += clip_duration
    return clips


def test_sample_glossary_uses_three_real_windows_and_skips_cta() -> None:
    clips = _sample_clips(30)
    audio = np.zeros(
        int((29 * 5.0 + 0.3) * asr.ASR_SAMPLE_RATE),
        dtype=np.float32,
    )
    for index, clip in enumerate(clips):
        start = (clip.start_sample * asr.ASR_SAMPLE_RATE) // models.SAMPLE_RATE
        end = (clip.end_sample * asr.ASR_SAMPLE_RATE) // models.SAMPLE_RATE
        audio[start:end] = (index + 1) / 100.0
    model = _SampleModel()

    result = asr.sample_clips_for_glossary(
        clips,
        audio,
        model_size="tiny",
        model_factory=lambda *args, **kwargs: model,
    )

    assert result["sample_only"] is True
    assert result["clip_count"] == 30
    assert result["sample_sec"] >= 60.0
    assert result["sample_text"] == "Sam Altman e Anthropic"
    assert model.audios
    assert float(np.max(model.audios[0])) < 0.29


def test_sample_glossary_short_video_does_not_duplicate_clips() -> None:
    clips = _sample_clips(2, duration=5.0, first_duration=5.0)
    audio = np.zeros(
        int(10.0 * asr.ASR_SAMPLE_RATE),
        dtype=np.float32,
    )
    model = _SampleModel()

    result = asr.sample_clips_for_glossary(
        clips,
        audio,
        model_size="tiny",
        model_factory=lambda *args, **kwargs: model,
    )

    assert result["clip_count"] == 2
    assert result["sample_sec"] == 10.0
    assert len(model.audios) == 1
    assert model.audios[0].size == audio.size


def test_sample_glossary_falls_back_to_cpu(
    monkeypatch,
) -> None:
    clips = _sample_clips(1)
    audio = np.zeros(
        int(5.0 * asr.ASR_SAMPLE_RATE),
        dtype=np.float32,
    )
    model = _SampleModel()

    def _factory(model_size: str, *, device: str, compute_type: str):
        if device == "cuda":
            raise RuntimeError("cuda unavailable")
        return model

    monkeypatch.setattr(asr, "detect_cuda_available", lambda: True)

    result = asr.sample_clips_for_glossary(
        clips,
        audio,
        model_size="tiny",
        model_factory=_factory,
    )

    assert result["sample_text"] == "Sam Altman e Anthropic"
    assert "cuda unavailable" in str(result["cuda_fallback_reason"])
