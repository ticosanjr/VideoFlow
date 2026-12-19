from __future__ import annotations

from types import SimpleNamespace

import numpy as np

from vf_cut import asr, models


def _clip(
    clip_id: int,
    start: float,
    end: float,
    text: str,
    *,
    vad: float = 1.0,
    no_speech: float = 0.0,
) -> models.AtomicClip:
    return models.AtomicClip(
        clip_id=clip_id,
        start_sample=models.seconds_to_samples(start),
        end_sample=models.seconds_to_samples(end),
        text=text,
        vad_speech_prob=vad,
        no_speech_prob=no_speech,
    )


def test_isolated_hallucination_phrases_are_flagged() -> None:
    clips = [
        _clip(0, 0.0, 0.8, "Tchau."),
        _clip(1, 2.0, 2.8, "Aham."),
        _clip(2, 4.0, 4.8, "Obrigada."),
        _clip(3, 6.0, 6.8, "Cof, cof."),
        _clip(4, 8.0, 9.8, "Legenda por Sônia Ruberti"),
        _clip(
            5,
            11.0,
            13.0,
            "A empresa não sabia do problema",
        ),
    ]

    asr._mark_clip_flags(clips)

    for clip in clips[:5]:
        assert "HALLUCINATION" in clip.flags
    assert "HALLUCINATION" not in clips[5].flags
    assert sum("HALLUCINATION" in clip.flags for clip in clips) == 5


def test_non_isolated_short_phrase_is_not_a_hallucination() -> None:
    clips = [
        _clip(0, 0.0, 0.8, "Tchau."),
        _clip(1, 0.9, 2.0, "Agora vamos ao conteúdo"),
    ]

    asr._mark_clip_flags(clips)

    assert "HALLUCINATION" not in clips[0].flags


def test_short_real_word_is_not_a_hallucination() -> None:
    clips = [_clip(0, 0.0, 0.6, "Hoje")]

    asr._mark_clip_flags(clips)

    assert "HALLUCINATION" not in clips[0].flags


def test_long_real_phrase_is_protected_from_hallucination() -> None:
    clips = [
        _clip(
            0,
            0.0,
            2.0,
            "A empresa não sabia do problema",
            no_speech=0.95,
        )
    ]

    asr._mark_clip_flags(clips)

    assert "HALLUCINATION" not in clips[0].flags


class _GlossaryModel:
    def __init__(self) -> None:
        self.samples = 0

    def transcribe(self, audio: np.ndarray, **kwargs: object):
        self.samples = audio.size
        return iter(
            [
                SimpleNamespace(
                    text="Sam Altman e Anthropic",
                    words=[],
                    start=0.0,
                    end=audio.size / 16000.0,
                    no_speech_prob=0.0,
                )
            ]
        ), SimpleNamespace(
            language="pt",
            language_probability=0.9,
            duration=audio.size / 16000.0,
        )


def test_sample_clips_for_glossary_caps_audio() -> None:
    audio = np.zeros(200 * 16000, dtype=np.float32)
    clips = [
        _clip(0, 0.0, 25.0, "início"),
        _clip(1, 90.0, 115.0, "meio"),
        _clip(2, 170.0, 195.0, "fim"),
    ]
    model = _GlossaryModel()

    result = asr.sample_clips_for_glossary(
        clips,
        audio,
        language="pt",
        model_size="tiny",
        asr_backend="faster_whisper",
        model_factory=lambda *args, **kwargs: model,
    )

    assert result["sample_only"] is True
    assert result["clip_count"] == 3
    assert result["sample_sec"] <= 90.0
    assert model.samples <= 90 * 16000
    assert result["sample_text"] == "Sam Altman e Anthropic"


def test_sample_clips_for_glossary_without_speech() -> None:
    clips = [
        models.AtomicClip(
            clip_id=0,
            kind="non_speech_audio",
            start_sample=0,
            end_sample=48000,
            flags=["NON_SPEECH_AUDIO"],
        )
    ]

    result = asr.sample_clips_for_glossary(
        clips,
        np.zeros(48000, dtype=np.float32),
        language="pt",
        model_size="tiny",
        asr_backend="faster_whisper",
    )

    assert result["clip_count"] == 0
    assert result["sample_sec"] == 0.0
    assert result["sample_text"] == ""
