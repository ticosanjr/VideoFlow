from __future__ import annotations

from types import SimpleNamespace

import numpy as np

from vf_cut import asr, models


def _clip(
    clip_id: int,
    start: float,
    end: float,
    *,
    kind: str = "speech",
) -> models.AtomicClip:
    return models.AtomicClip(
        clip_id=clip_id,
        kind=kind,  # type: ignore[arg-type]
        start_sample=models.seconds_to_samples(start),
        end_sample=models.seconds_to_samples(end),
        flags=["NON_SPEECH_AUDIO"] if kind == "non_speech_audio" else [],
    )


def _audio(seconds: float) -> np.ndarray:
    return np.zeros(int(round(seconds * 16000)), dtype=np.float32)


class _Word:
    def __init__(self, word: str, start: float, end: float) -> None:
        self.word = word
        self.start = start
        self.end = end
        self.probability = 0.9


class _Segment:
    def __init__(
        self,
        text: str,
        words: list[_Word],
    ) -> None:
        self.text = text
        self.start = words[0].start if words else 0.0
        self.end = words[-1].end if words else 0.0
        self.words = words
        self.no_speech_prob = 0.0
        self.compression_ratio = 1.0


class _FakeIsolatedModel:
    def __init__(self, segments_per_call: list[list[_Segment]]) -> None:
        self.segments_per_call = list(segments_per_call)
        self.calls: list[tuple[np.ndarray, dict[str, object]]] = []

    def transcribe(self, audio: np.ndarray, **kwargs: object):
        self.calls.append((audio.copy(), dict(kwargs)))
        segments = self.segments_per_call.pop(0)
        return iter(segments), SimpleNamespace(
            language="pt",
            language_probability=0.9,
            duration=audio.size / 16000.0,
        )


def _isolated_segment(text: str, start: float = 0.30) -> _Segment:
    words = []
    for index, token in enumerate(text.split()):
        word_start = start + index * 0.20
        words.append(_Word(token, word_start, word_start + 0.12))
    return _Segment(text, words)


def test_isolate_clips_calls_model_once_per_speech_clip() -> None:
    clips = [
        _clip(0, 0.0, 1.0),
        _clip(1, 2.0, 3.0),
        _clip(2, 4.0, 5.0),
    ]
    model = _FakeIsolatedModel(
        [
            [_isolated_segment("um dois")],
            [_isolated_segment("tres quatro")],
            [_isolated_segment("cinco seis")],
        ]
    )

    result = asr.transcribe_clips(
        clips,
        _audio(6.0),
        isolate_clips=True,
        model_factory=lambda *args, **kwargs: model,
    )

    assert len(model.calls) == 3
    assert result.batch_count == 3
    assert [clip.text for clip in result.clips] == [
        "um dois",
        "tres quatro",
        "cinco seis",
    ]
    assert all(
        audio.size == int(round(1.5 * 16000))
        for audio, _ in model.calls
    )
    for clip in result.clips:
        assert clip.words
        assert all(
            clip.start_sample <= word.start_sample < word.end_sample
            <= clip.end_sample
            for word in clip.words
        )


def test_isolate_clips_splits_long_clip_at_rms_valley(
    monkeypatch,
) -> None:
    clip = _clip(0, 0.0, 38.0)
    model = _FakeIsolatedModel(
        [
            [_isolated_segment("alfa bravo charlie")],
            [_isolated_segment("delta echo foxtrot")],
        ]
    )
    monkeypatch.setattr(
        asr,
        "_rescue_undertranscribed_clips",
        lambda *args, **kwargs: None,
    )

    result = asr.transcribe_clips(
        [clip],
        _audio(38.0),
        isolate_clips=True,
        model_factory=lambda *args, **kwargs: model,
    )

    assert len(model.calls) == 2
    assert result.batch_count == 2
    assert all(
        audio.size <= int(round(25.5 * 16000))
        for audio, _ in model.calls
    )
    assert (
        sum(audio.size for audio, _ in model.calls)
        == 38 * 16000 + 2 * 8000
    )
    assert [word.text for word in result.clips[0].words] == [
        "alfa",
        "bravo",
        "charlie",
        "delta",
        "echo",
        "foxtrot",
    ]


def test_isolate_clips_skips_non_speech_clips() -> None:
    def _unexpected_factory(*args: object, **kwargs: object) -> None:
        raise AssertionError("model must not be built for non-speech")

    result = asr.transcribe_clips(
        [_clip(0, 0.0, 2.0, kind="non_speech_audio")],
        _audio(2.0),
        isolate_clips=True,
        model_factory=_unexpected_factory,
    )

    assert result.batch_count == 0
    assert result.clips[0].kind == "non_speech_audio"


def test_hotwords_echo_does_not_delete_real_speech() -> None:
    clip = models.AtomicClip(
        clip_id=10,
        start_sample=0,
        end_sample=models.seconds_to_samples(3.4),
        text="e numa entrevista para o podcast Decoded do",
        vad_speech_prob=0.95,
        no_speech_prob=0.01,
    )

    asr._mark_clip_flags(
        [clip],
        hotwords="podcast, Decoded, OpenAI, Sam Altman",
    )

    assert "HALLUCINATION" not in clip.flags


def test_pure_hotwords_dump_is_still_hallucination() -> None:
    text = (
        "Cognition, Devin, SWE 2 .1, CLI, refatorar, "
        "aprendizado por reforço"
    )
    clip = models.AtomicClip(
        clip_id=11,
        start_sample=0,
        end_sample=models.seconds_to_samples(1.4),
        text=text,
        vad_speech_prob=0.2,
        no_speech_prob=0.6,
    )

    asr._mark_clip_flags(
        [clip],
        hotwords=(
            "Cognition, Devin, SWE 2.1, CLI, refatorar, "
            "aprendizado por reforço"
        ),
    )

    assert "HALLUCINATION" in clip.flags


def test_hotwords_echo_respects_duration_limit() -> None:
    assert not asr._is_hotwords_echo(
        "podcast Decoded",
        "podcast, Decoded",
        duration_sec=3.4,
        vad_speech_prob=0.1,
        no_speech_prob=0.9,
    )
    assert not asr._is_hotwords_echo(
        "podcast para Decoded",
        "podcast, Decoded",
        duration_sec=1.0,
        vad_speech_prob=0.1,
        no_speech_prob=0.9,
    )


def test_detect_internal_restart_mid_clause() -> None:
    assert asr._detect_internal_restart(
        "indispensável. Vamos debater aqui embaixo, "
        "vamos debater aqui nos comentários"
    )
    assert asr._detect_internal_restart(
        "desenvolvimento de software ou programado, ou programadores"
    )


def test_detect_internal_restart_keeps_classic_prefix() -> None:
    assert asr._detect_internal_restart(
        "como se você estivesse trabalhando, "
        "como se você estivesse olhando"
    )


def test_detect_internal_restart_does_not_flag_new_sentence() -> None:
    assert not asr._detect_internal_restart(
        "começou do zero e é praticamente tudo novo"
    )


def test_isolate_clips_false_keeps_batch_mode(monkeypatch) -> None:
    clips = [
        _clip(0, 0.0, 1.0),
        _clip(1, 2.0, 3.0),
        _clip(2, 4.0, 5.0),
    ]
    words = [
        _Word("um", 0.10, 0.20),
        _Word("dois", 0.30, 0.40),
        _Word("tres", 1.60, 1.70),
        _Word("quatro", 1.80, 1.90),
        _Word("cinco", 3.10, 3.20),
        _Word("seis", 3.30, 3.40),
    ]
    model = _FakeIsolatedModel([[_Segment("um dois tres quatro cinco seis", words)]])
    monkeypatch.setattr(
        asr,
        "_rescue_undertranscribed_clips",
        lambda *args, **kwargs: None,
    )

    result = asr.transcribe_clips(
        clips,
        _audio(6.0),
        isolate_clips=False,
        model_factory=lambda *args, **kwargs: model,
    )

    assert len(model.calls) == 1
    assert result.batch_count == 1
    assert result.clips[0].text == "um dois"
    assert result.clips[1].text == "tres quatro"
    assert result.clips[2].text == "cinco seis"
