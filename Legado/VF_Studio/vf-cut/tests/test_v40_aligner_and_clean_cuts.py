from __future__ import annotations

from types import SimpleNamespace

import numpy as np

from vf_cut import aligner, models


def _vocab() -> dict[str, int]:
    characters = "abcdefghijklmnopqrstuvwxyz"
    return {
        "<pad>": 0,
        **{
            character: index
            for index, character in enumerate(characters, start=1)
        },
    }


class _Tokenizer:
    def __init__(self, vocab: dict[str, int]) -> None:
        self._vocab = vocab
        self.pad_token_id = 0

    def get_vocab(self) -> dict[str, int]:
        return self._vocab


class _Processor:
    def __init__(self, vocab: dict[str, int]) -> None:
        self.tokenizer = _Tokenizer(vocab)

    def __call__(self, audio: np.ndarray, **kwargs: object):
        return {
            "input_values": np.asarray(
                audio,
                dtype=np.float32,
            )[None, :]
        }


class _Model:
    def __init__(self, logits: np.ndarray) -> None:
        self.logits = np.asarray(logits, dtype=np.float32)

    def __call__(self, **kwargs: object):
        return SimpleNamespace(logits=self.logits[None, :, :])


def _logits_from_path(
    token_ids: list[int],
    frames: int,
    vocab_size: int,
    *,
    blank_id: int = 0,
) -> np.ndarray:
    logits = np.full((frames, vocab_size), -10.0, dtype=np.float32)
    path = [blank_id]
    for token in token_ids:
        path.extend([token, blank_id])
    for frame in range(frames):
        token = path[frame] if frame < len(path) else blank_id
        logits[frame, token] = 10.0
    return logits


def _tokens_for(text: str, vocab: dict[str, int]) -> list[int]:
    normalized = aligner._normalize_word_for_ctc(text)
    return [
        vocab[character]
        for character in normalized
        if character in vocab
    ]


def _loader(
    model: _Model,
    processor: _Processor,
):
    def load(model_id: str, device: str):
        return model, processor

    return load


def test_viterbi_align_tokens_finds_exact_frames() -> None:
    vocab = _vocab()
    token_ids = [vocab["a"], vocab["b"]]
    logits = _logits_from_path(token_ids, 7, len(vocab))
    log_probs = logits - np.logaddexp.reduce(
        logits,
        axis=-1,
        keepdims=True,
    )

    spans = aligner._viterbi_align_tokens(
        log_probs,
        token_ids,
        0,
    )

    assert spans == [(1, 2), (3, 4)]


def test_align_clip_words_corrects_120ms_shift() -> None:
    vocab = _vocab()
    token_ids = _tokens_for("teste", vocab)
    logits = _logits_from_path(token_ids, 21, len(vocab))
    processor = _Processor(vocab)
    model = _Model(logits)
    expected_start = int(round(1 * (16000 / 21) * 3))
    expected_end = int(round(10 * (16000 / 21) * 3))
    shift = models.seconds_to_samples(0.12)
    word = models.Word(
        index=0,
        text="teste",
        start_sample=expected_start + shift,
        end_sample=expected_end + shift,
    )
    clip = models.AtomicClip(
        clip_id=1,
        start_sample=0,
        end_sample=models.seconds_to_samples(1.0),
        text="teste",
        words=[word],
    )

    aligned = aligner.align_clip_words(
        clip,
        np.zeros(16000, dtype=np.float32),
        model_loader=_loader(model, processor),
    )

    assert len(aligned) == 1
    assert aligned[0].index == 0
    assert aligned[0].text == "teste"
    assert aligned[0].start_sample == expected_start
    assert aligned[0].end_sample == expected_end
    assert clip.start_sample <= aligned[0].start_sample
    assert aligned[0].end_sample <= clip.end_sample


def test_align_clip_words_preserves_numbers_and_symbols() -> None:
    vocab = _vocab()
    texts = ["2.1", "N8N", "100%"]
    token_ids: list[int] = []
    for text in texts:
        token_ids.extend(_tokens_for(text, vocab))
    logits = _logits_from_path(
        token_ids,
        len(token_ids) * 2 + 10,
        len(vocab),
    )
    processor = _Processor(vocab)
    model = _Model(logits)
    words = [
        models.Word(
            index=index,
            text=text,
            start_sample=models.seconds_to_samples(index * 0.2),
            end_sample=models.seconds_to_samples(index * 0.2 + 0.15),
        )
        for index, text in enumerate(texts)
    ]
    clip = models.AtomicClip(
        clip_id=2,
        start_sample=0,
        end_sample=models.seconds_to_samples(1.0),
        text=" ".join(texts),
        words=words,
    )

    aligned = aligner.align_clip_words(
        clip,
        np.zeros(16000, dtype=np.float32),
        model_loader=_loader(model, processor),
    )

    assert len(aligned) == len(words)
    assert [word.text for word in aligned] == texts
    assert [word.index for word in aligned] == [0, 1, 2]
    assert all(
        word.start_sample >= clip.start_sample
        and word.end_sample <= clip.end_sample
        for word in aligned
    )
    assert all(
        left.end_sample <= right.start_sample
        for left, right in zip(aligned, aligned[1:], strict=False)
    )


def test_align_clips_for_trims_only_selected_and_cache_hit(tmp_path) -> None:
    vocab = _vocab()
    token_ids = _tokens_for("teste", vocab)
    logits = _logits_from_path(token_ids, 21, len(vocab))
    processor = _Processor(vocab)
    model = _Model(logits)
    calls = {"count": 0}

    def loader(model_id: str, device: str):
        calls["count"] += 1
        return model, processor

    first = models.AtomicClip(
        clip_id=1,
        start_sample=0,
        end_sample=models.seconds_to_samples(1.0),
        text="teste",
        words=[
            models.Word(
                index=0,
                text="teste",
                start_sample=models.seconds_to_samples(0.1),
                end_sample=models.seconds_to_samples(0.9),
            )
        ],
    )
    second = models.AtomicClip(
        clip_id=2,
        start_sample=models.seconds_to_samples(1.0),
        end_sample=models.seconds_to_samples(2.0),
        text="teste",
        words=[
            models.Word(
                index=0,
                text="teste",
                start_sample=models.seconds_to_samples(1.1),
                end_sample=models.seconds_to_samples(1.9),
            )
        ],
    )
    audio = np.zeros(2 * 16000, dtype=np.float32)

    result, aligned_ids, error = aligner.align_clips_for_trims(
        [first, second],
        {1},
        audio,
        tmp_path,
        model_loader=loader,
    )

    assert calls["count"] == 1
    assert aligned_ids == [1]
    assert error is None
    assert result[0].words != first.words
    assert result[1].words == second.words
    assert (tmp_path / "aligned_words.json").is_file()

    def fail_loader(model_id: str, device: str):
        raise AssertionError("cache hit must not load the model")

    cached, cached_ids, cached_error = aligner.align_clips_for_trims(
        [first, second],
        {1},
        audio,
        tmp_path,
        model_loader=fail_loader,
    )

    assert cached_ids == [1]
    assert cached_error is None
    assert cached[0].words == result[0].words
    assert cached[1].words == second.words


def test_align_clips_for_trims_empty_ids_is_noop(tmp_path) -> None:
    clip = models.AtomicClip(
        clip_id=5,
        start_sample=0,
        end_sample=models.seconds_to_samples(1.0),
        text="teste",
        words=[
            models.Word(
                index=0,
                text="teste",
                start_sample=0,
                end_sample=models.seconds_to_samples(0.5),
            )
        ],
    )

    def fail_loader(model_id: str, device: str):
        raise AssertionError("empty trim ids must not load the model")

    result, aligned_ids, error = aligner.align_clips_for_trims(
        [clip],
        set(),
        np.zeros(16000, dtype=np.float32),
        tmp_path,
        model_loader=fail_loader,
    )

    assert result == [clip]
    assert aligned_ids == []
    assert error is None
    assert not (tmp_path / "aligned_words.json").exists()


def test_align_clip_words_edge_cases() -> None:
    empty = models.AtomicClip(
        clip_id=3,
        start_sample=0,
        end_sample=models.seconds_to_samples(1.0),
        text="",
    )

    assert aligner.align_clip_words(empty, np.zeros(1600)) == []

    short_audio = models.AtomicClip(
        clip_id=4,
        start_sample=0,
        end_sample=models.seconds_to_samples(1.0),
        text="teste",
        words=[
            models.Word(
                index=0,
                text="teste",
                start_sample=0,
                end_sample=models.seconds_to_samples(0.5),
            )
        ],
    )

    assert (
        aligner.align_clip_words(
            short_audio,
            np.zeros(100, dtype=np.float32),
        )
        == short_audio.words
    )
