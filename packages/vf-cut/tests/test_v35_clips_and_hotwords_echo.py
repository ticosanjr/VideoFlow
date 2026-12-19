from __future__ import annotations

import numpy as np

from vf_cut import asr, clips, models

SAMPLE_RATE_16K = 16000


def _audio(seconds: float) -> np.ndarray:
    return np.zeros(int(round(seconds * SAMPLE_RATE_16K)), dtype=np.float32)


def _rms(seconds: float, value: float) -> np.ndarray:
    return np.full(int(round(seconds * 100)), value, dtype=np.float64)


def _probs(seconds: float, value: float) -> np.ndarray:
    return np.full(int(round(seconds * 100)), value, dtype=np.float64)


def test_hard_low_vad_is_discarded_not_promoted_to_speech() -> None:
    result = clips.detect_atomic_clips(
        _audio(1.4),
        _rms(1.4, -28.0),
        vad_probs_fn=lambda _: _probs(1.4, 0.05),
        non_speech_min_sec=1.2,
        non_speech_min_db=-24.0,
    )

    assert result == []


def test_loud_low_vad_is_non_speech_audio() -> None:
    result = clips.detect_atomic_clips(
        _audio(2.0),
        _rms(2.0, -12.0),
        vad_probs_fn=lambda _: _probs(2.0, 0.05),
        non_speech_min_sec=1.2,
        non_speech_min_db=-24.0,
    )

    assert len(result) == 1
    assert result[0].kind == "non_speech_audio"
    assert "NON_SPEECH_AUDIO" in result[0].flags


def test_normal_vad_stays_speech() -> None:
    result = clips.detect_atomic_clips(
        _audio(1.4),
        _rms(1.4, -20.0),
        vad_probs_fn=lambda _: _probs(1.4, 1.0),
    )

    assert len(result) == 1
    assert result[0].kind == "speech"


def _clip(
    clip_id: int,
    seconds: float,
    text: str,
    *,
    vad: float = 1.0,
    no_speech: float = 0.0,
) -> models.AtomicClip:
    return models.AtomicClip(
        clip_id=clip_id,
        start_sample=0,
        end_sample=models.seconds_to_samples(seconds),
        text=text,
        vad_speech_prob=vad,
        no_speech_prob=no_speech,
    )


def test_hotwords_echo_is_hallucination() -> None:
    hotwords = (
        "Cognition, Devin, SWE 2.1, CLI, refatorar, "
        "aprendizado por reforço"
    )
    clip = _clip(
        0,
        1.4,
        "Cognition, Devin, SWE 2 .1, CLI, refatorar, "
        "aprendizado por reforço",
        vad=0.2,
        no_speech=0.6,
    )

    asr._mark_clip_flags([clip], hotwords=hotwords)

    assert "HALLUCINATION" in clip.flags


def test_real_sentence_with_hotwords_is_not_echo() -> None:
    hotwords = (
        "Cognition, Devin, SWE 2.1, CLI, refatorar, "
        "aprendizado por reforço"
    )
    clip = _clip(
        0,
        2.5,
        "O time da Cognition liberou o Devin hoje no terminal",
        vad=0.95,
        no_speech=0.01,
    )

    asr._mark_clip_flags([clip], hotwords=hotwords)

    assert "HALLUCINATION" not in clip.flags


def test_short_impossible_phrases_are_hallucinations() -> None:
    clips = [
        _clip(0, 0.3, "Jornal Brasil Atual."),
        _clip(1, 0.3, "Espera aí."),
    ]

    asr._mark_clip_flags(clips, hotwords=None)

    assert all("HALLUCINATION" in clip.flags for clip in clips)


def test_two_fast_real_words_are_not_hallucination() -> None:
    clip = _clip(0, 0.4, "Muito bom")

    asr._mark_clip_flags([clip], hotwords=None)

    assert "HALLUCINATION" not in clip.flags


def test_hotwords_echo_none_is_false() -> None:
    assert (
        asr._is_hotwords_echo(
            "Cognition Devin CLI",
            None,
            vad_speech_prob=0.1,
            no_speech_prob=0.9,
        )
        is False
    )
