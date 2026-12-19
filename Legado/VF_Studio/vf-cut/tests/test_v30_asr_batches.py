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
    text: str = "",
) -> models.AtomicClip:
    return models.AtomicClip(
        clip_id=clip_id,
        kind=kind,  # type: ignore[arg-type]
        start_sample=models.seconds_to_samples(start),
        end_sample=models.seconds_to_samples(end),
        text=text,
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
        start: float,
        end: float,
        words: list[_Word] | None = None,
        *,
        no_speech_prob: float = 0.0,
    ) -> None:
        self.text = text
        self.start = start
        self.end = end
        self.words = words or []
        self.no_speech_prob = no_speech_prob
        self.compression_ratio = 1.0


class _FakeModel:
    def __init__(self, batches: list[list[_Segment]]) -> None:
        self.batches = list(batches)
        self.calls: list[dict[str, object]] = []

    def transcribe(self, audio: np.ndarray, **kwargs: object):
        self.calls.append(dict(kwargs))
        return iter(self.batches.pop(0)), SimpleNamespace(
            language="pt",
            language_probability=0.9,
            duration=audio.size / 16000.0,
        )


def _segments_for_batches(
    batches: list[tuple[np.ndarray, list[tuple[int, float, float]]]],
) -> list[list[_Segment]]:
    result: list[list[_Segment]] = []
    for batch_audio, windows in batches:
        words: list[_Word] = []
        for clip_id, start, _end in windows:
            for index in range(3):
                word_start = start + 0.10 + index * 0.12
                words.append(
                    _Word(
                        f"C{clip_id}W{index}",
                        word_start,
                        word_start + 0.08,
                    )
                )
        result.append(
            [
                _Segment(
                    " ".join(word.word for word in words),
                    0.0,
                    batch_audio.size / 16000.0,
                    words,
                )
            ]
        )
    return result


def _transcribe_text(
    text: str,
    *,
    seconds: float = 2.0,
    no_speech_prob: float = 0.0,
    clip_id: int = 0,
) -> models.AtomicClip:
    clip = _clip(clip_id, 0.0, seconds)
    audio = _audio(seconds)
    asr.pack_clip_batches([clip], audio)
    tokens = text.split()
    step = seconds / max(1, len(tokens))
    words = [
        _Word(token, index * step, index * step + step * 0.7)
        for index, token in enumerate(tokens)
    ]
    model = _FakeModel(
        [
            [
                _Segment(
                    text,
                    0.0,
                    seconds,
                    words,
                    no_speech_prob=no_speech_prob,
                )
            ]
        ]
    )
    result = asr.transcribe_clips(
        [clip],
        audio,
        isolate_clips=False,
        model_factory=lambda *args, **kwargs: model,
    )
    return result.clips[0]


def test_pack_clip_batches_limits_and_anchor_windows() -> None:
    clips = [
        _clip(index, index * 4.0, index * 4.0 + 3.0)
        for index in range(10)
    ]
    audio = _audio(45.0)

    batches = asr.pack_clip_batches(
        clips,
        audio,
        max_speech_sec=25.0,
    )
    windows = [window for _, batch in batches for window in batch]

    assert len(batches) == 2
    assert [item[0] for item in windows] == list(range(10))
    assert all(
        left[0] < right[0]
        for left, right in zip(windows, windows[1:], strict=False)
    )
    assert all(
        start <= end
        for _, start, end in windows
    )


def test_words_are_anchored_in_order_and_non_speech_is_not_sent() -> None:
    clips = [
        _clip(0, 0.0, 3.0),
        _clip(1, 4.0, 7.0),
        _clip(2, 8.0, 11.0),
        _clip(3, 12.0, 15.0),
        _clip(4, 16.0, 19.0),
        _clip(5, 20.0, 23.0),
        _clip(6, 24.0, 27.0),
        _clip(7, 28.0, 31.0),
        _clip(8, 32.0, 35.0),
        _clip(9, 36.0, 39.0),
        _clip(10, 40.0, 42.0, kind="non_speech_audio"),
    ]
    audio = _audio(43.0)
    batches = asr.pack_clip_batches(clips, audio)
    model = _FakeModel(_segments_for_batches(batches))

    result = asr.transcribe_clips(
        clips,
        audio,
        glossary=["NVIDIA"],
        initial_prompt="prompt",
        isolate_clips=False,
        model_factory=lambda *args, **kwargs: model,
    )

    assert len(model.calls) == 2
    assert model.calls[0]["initial_prompt"] == "prompt"
    assert model.calls[1]["initial_prompt"] is None
    assert model.calls[0]["hotwords"] == "NVIDIA"
    assert result.clips[10].text == ""
    assert result.clips[10].flags == ["NON_SPEECH_AUDIO"]
    for clip_id in range(10):
        assert result.clips[clip_id].text == " ".join(
            f"C{clip_id}W{index}" for index in range(3)
        )


def test_hallucination_and_filler_flags() -> None:
    hallucination = _transcribe_text(
        "E aí",
        seconds=0.6,
        no_speech_prob=0.8,
    )
    assert "HALLUCINATION" in hallucination.flags

    filler = _transcribe_text("né gente")
    assert "FILLER" in filler.flags


def test_internal_stutter_is_informative_and_never_deletes_text() -> None:
    stutter = _transcribe_text("do do Zuckerberg")
    assert "INTERNAL_STUTTER" in stutter.flags

    for text in ("do zero e é", "já já", "sem acesso"):
        clip = _transcribe_text(text)
        assert "INTERNAL_STUTTER" not in clip.flags


def test_retake_candidate_groups_and_numbered_lists_do_not() -> None:
    clips = [
        _clip(0, 0.0, 2.0),
        _clip(1, 14.0, 16.0),
    ]
    audio = _audio(17.0)
    batches = asr.pack_clip_batches(clips, audio)
    windows = batches[0][1]
    words: list[_Word] = []
    for _clip_id, start, _end in windows:
        for offset, token in enumerate(("mesmo", "texto", "aqui")):
            word_start = start + 0.1 + offset * 0.2
            words.append(_Word(token, word_start, word_start + 0.12))
    model = _FakeModel(
        [
            [
                _Segment(
                    "mesmo texto aqui",
                    0.0,
                    4.0,
                    words,
                )
            ]
        ]
    )

    result = asr.transcribe_clips(
        clips,
        audio,
        isolate_clips=False,
        model_factory=lambda *args, **kwargs: model,
    )

    assert result.clips[0].retake_group is not None
    assert result.clips[0].retake_group == result.clips[1].retake_group
    assert "RETAKE_CANDIDATE" in result.clips[1].flags

    numbered = [
        _clip(0, 0.0, 2.0),
        _clip(1, 14.0, 16.0),
    ]
    numbered_windows = asr.pack_clip_batches(numbered, audio)[0][1]
    numbered_words: list[_Word] = []
    for clip_id, start, _end in numbered_windows:
        tokens = ("1", "comprar", "leite") if clip_id == 0 else ("2", "comprar", "leite")
        for offset, token in enumerate(tokens):
            word_start = start + 0.1 + offset * 0.2
            numbered_words.append(
                _Word(token, word_start, word_start + 0.12)
            )
    numbered_model = _FakeModel(
        [
            [
                _Segment(
                    "1 comprar leite",
                    0.0,
                    4.0,
                    numbered_words,
                )
            ]
        ]
    )
    numbered_result = asr.transcribe_clips(
        numbered,
        audio,
        isolate_clips=False,
        model_factory=lambda *args, **kwargs: numbered_model,
    )
    assert all(
        "RETAKE_CANDIDATE" not in clip.flags
        for clip in numbered_result.clips
    )

