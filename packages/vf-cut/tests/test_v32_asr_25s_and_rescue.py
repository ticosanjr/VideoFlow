from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest

from vf_cut import asr, models


def _clip(clip_id: int, start: float, end: float) -> models.AtomicClip:
    return models.AtomicClip(
        clip_id=clip_id,
        start_sample=models.seconds_to_samples(start),
        end_sample=models.seconds_to_samples(end),
    )


def _audio(seconds: float) -> np.ndarray:
    return np.zeros(int(round(seconds * 16000)), dtype=np.float32)


class _Word:
    def __init__(
        self,
        word: str,
        start: float,
        end: float,
        probability: float = 0.9,
    ) -> None:
        self.word = word
        self.start = start
        self.end = end
        self.probability = probability


class _Segment:
    def __init__(
        self,
        text: str,
        start: float,
        end: float,
        words: list[_Word] | None = None,
    ) -> None:
        self.text = text
        self.start = start
        self.end = end
        self.words = words or []
        self.no_speech_prob = 0.0
        self.compression_ratio = 1.0


class _FakeModel:
    def __init__(self, segments: list[_Segment]) -> None:
        self.segments = list(segments)

    def transcribe(self, audio: np.ndarray, **kwargs: object):
        return iter([self.segments.pop(0)]), SimpleNamespace(
            language="pt",
            language_probability=0.9,
            duration=audio.size / 16000.0,
        )


def test_default_batches_stay_within_25_seconds() -> None:
    clips = [
        _clip(index, index * 4.0, index * 4.0 + 4.0)
        for index in range(12)
    ]

    batches = asr.pack_clip_batches(clips, _audio(48.0))

    assert len(batches) >= 2
    assert all(
        batch_audio.size / 16000.0 <= 25.0
        for batch_audio, _ in batches
    )
    windows = [window for _, batch in batches for window in batch]
    assert [window[0] for window in windows] == list(range(12))


def test_single_clip_longer_than_limit_goes_alone() -> None:
    clips = [
        _clip(0, 0.0, 35.0),
        _clip(1, 36.0, 37.0),
    ]

    batches = asr.pack_clip_batches(clips, _audio(37.0))

    assert len(batches) == 2
    assert batches[0][0].size / 16000.0 == pytest.approx(35.0)
    assert batches[1][0].size / 16000.0 == pytest.approx(1.0)


def test_words_are_stored_with_absolute_timestamps() -> None:
    clips = [_clip(0, 0.0, 1.0), _clip(1, 2.0, 3.0)]
    model = _FakeModel(
        [
            _Segment(
                "alpha beta gamma delta",
                0.0,
                2.5,
                [
                    _Word("alpha", 0.1, 0.3),
                    _Word("beta", 0.4, 0.6),
                    _Word("gamma", 1.6, 1.8),
                    _Word("delta", 1.9, 2.1),
                ],
            )
        ]
    )

    result = asr.transcribe_clips(
        clips,
        _audio(3.0),
        isolate_clips=False,
        model_factory=lambda *args, **kwargs: model,
    )

    first = result.clips[0]
    second = result.clips[1]
    assert first.text == "alpha beta"
    assert second.text == "gamma delta"
    assert [word.text for word in first.words] == ["alpha", "beta"]
    assert [word.text for word in second.words] == ["gamma", "delta"]
    assert [word.index for word in first.words] == [0, 1]
    assert [word.index for word in second.words] == [0, 1]
    assert first.words[0].start_sample == models.seconds_to_samples(0.1)
    assert first.words[1].end_sample == models.seconds_to_samples(0.6)
    assert second.words[0].start_sample == models.seconds_to_samples(2.1)
    assert second.words[1].end_sample == models.seconds_to_samples(2.6)
    assert first.words[0].probability == pytest.approx(0.9)


def test_rescue_recovers_under_transcribed_clip() -> None:
    clip = _clip(0, 1.0, 4.4)
    model = _FakeModel(
        [
            _Segment(
                "da",
                0.0,
                3.4,
                [_Word("da", 0.0, 0.2)],
            ),
            _Segment(
                "numa entrevista para o podcast Decoded da",
                0.3,
                2.2,
                [
                    _Word("numa", 0.3, 0.5),
                    _Word("entrevista", 0.5, 0.9),
                    _Word("para", 0.9, 1.1),
                    _Word("o", 1.1, 1.2),
                    _Word("podcast", 1.2, 1.6),
                    _Word("Decoded", 1.6, 2.0),
                    _Word("da", 2.0, 2.2),
                ],
            ),
        ]
    )

    result = asr.transcribe_clips(
        [clip],
        _audio(4.4),
        isolate_clips=False,
        model_factory=lambda *args, **kwargs: model,
    )

    rescued = result.clips[0]
    assert rescued.text == "numa entrevista para o podcast Decoded da"
    assert [word.text for word in rescued.words] == [
        "numa",
        "entrevista",
        "para",
        "o",
        "podcast",
        "Decoded",
        "da",
    ]
    assert rescued.words[0].start_sample == models.seconds_to_samples(1.0)
    assert rescued.words[-1].end_sample <= clip.end_sample


def test_rescue_recovers_empty_short_clip() -> None:
    clip = _clip(0, 0.0, 0.6)
    model = _FakeModel(
        [
            _Segment("", 0.0, 0.6, []),
            _Segment(
                "Hoje",
                0.35,
                0.55,
                [_Word("Hoje", 0.35, 0.55)],
            ),
        ]
    )

    result = asr.transcribe_clips(
        [clip],
        _audio(0.6),
        isolate_clips=False,
        model_factory=lambda *args, **kwargs: model,
    )

    rescued = result.clips[0]
    assert rescued.text == "Hoje"
    assert [word.text for word in rescued.words] == ["Hoje"]
    assert "EMPTY_ASR_CHECK" not in rescued.flags


def test_rescue_is_not_called_when_word_density_is_sufficient() -> None:
    clip = _clip(0, 0.0, 2.0)
    model = _FakeModel(
        [
            _Segment(
                "uma frase com quatro",
                0.0,
                2.0,
                [
                    _Word("uma", 0.1, 0.3),
                    _Word("frase", 0.4, 0.7),
                    _Word("com", 0.8, 1.0),
                    _Word("quatro", 1.1, 1.4),
                ],
            )
        ]
    )

    result = asr.transcribe_clips(
        [clip],
        _audio(2.0),
        isolate_clips=False,
        model_factory=lambda *args, **kwargs: model,
    )

    assert len(result.clips[0].words) == 4
    assert result.clips[0].text == "uma frase com quatro"


def test_rescue_keeps_empty_clip_when_nothing_is_recovered() -> None:
    clip = _clip(0, 0.0, 2.0)
    model = _FakeModel(
        [
            _Segment("", 0.0, 2.0, []),
            _Segment("", 0.0, 2.6, []),
        ]
    )

    result = asr.transcribe_clips(
        [clip],
        _audio(2.0),
        isolate_clips=False,
        model_factory=lambda *args, **kwargs: model,
    )

    assert result.clips[0].words == []
    assert result.clips[0].text == ""
    assert "EMPTY_ASR_CHECK" in result.clips[0].flags
