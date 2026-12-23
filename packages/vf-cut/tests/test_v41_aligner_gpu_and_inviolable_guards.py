from __future__ import annotations

from types import SimpleNamespace

import numpy as np

from vf_cut import __version__, aligner, asr, models, planner, setup_local


def _vocab() -> dict[str, int]:
    characters = "abcdefghijklmnopqrstuvwxyz"
    return {
        "<pad>": 0,
        **{
            character: index
            for index, character in enumerate(characters, start=1)
        },
    }


def _accent_vocab() -> dict[str, int]:
    return {
        "<pad>": 0,
        "a": 1,
        "c": 2,
        "o": 3,
        "|": 4,
        "ã": 5,
        "ç": 6,
        "p": 7,
        "ú": 8,
        "b": 9,
        "l": 10,
        "i": 11,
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


class _MoveTensor:
    def __init__(self, value: np.ndarray) -> None:
        self.value = np.asarray(value, dtype=np.float32)
        self.device = "cpu"
        self.moves: list[str] = []

    def to(self, device: object):
        self.device = str(device)
        self.moves.append(str(device))
        return self


class _DeviceProcessor:
    def __init__(self, vocab: dict[str, int]) -> None:
        self.tokenizer = _Tokenizer(vocab)
        self.last_input: _MoveTensor | None = None

    def __call__(self, audio: np.ndarray, **kwargs: object):
        tensor = _MoveTensor(
            np.asarray(audio, dtype=np.float32)[None, :]
        )
        self.last_input = tensor
        return {"input_values": tensor}


class _DeviceModel:
    def __init__(self, logits: np.ndarray) -> None:
        self.logits = np.asarray(logits, dtype=np.float32)
        self.seen_devices: list[str] = []

    def parameters(self):
        return iter([SimpleNamespace(device="cuda:0")])

    def __call__(self, **inputs: object):
        self.seen_devices = [
            str(getattr(value, "device", "cpu"))
            for value in inputs.values()
        ]
        return SimpleNamespace(logits=self.logits[None, :, :])


class _FailingModel:
    def parameters(self):
        return iter([SimpleNamespace(device="cuda:0")])

    def __call__(self, **inputs: object):
        raise RuntimeError("cuda boom")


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


def _reference_viterbi(
    log_probs: np.ndarray,
    token_ids: list[int],
    blank_id: int,
) -> list[tuple[int, int]]:
    probs = np.asarray(log_probs, dtype=np.float64)
    tokens = list(token_ids)
    if probs.ndim != 2 or probs.shape[0] == 0 or not tokens:
        return []
    frames, vocab_size = probs.shape
    states = [blank_id]
    for token in tokens:
        states.extend([token, blank_id])
    state_count = len(states)
    if state_count > frames:
        return []

    score = np.full((frames, state_count), -np.inf, dtype=np.float64)
    back = np.full((frames, state_count), -1, dtype=np.int16)
    if 0 <= blank_id < vocab_size:
        score[0, 0] = probs[0, blank_id]
    if state_count > 1 and 0 <= tokens[0] < vocab_size:
        score[0, 1] = probs[0, tokens[0]]

    for frame in range(1, frames):
        for state in range(state_count):
            best = score[frame - 1, state]
            previous = state
            if state > 0 and score[frame - 1, state - 1] > best:
                best = score[frame - 1, state - 1]
                previous = state - 1
            if (
                state > 1
                and states[state] != states[state - 2]
                and score[frame - 1, state - 2] > best
            ):
                best = score[frame - 1, state - 2]
                previous = state - 2
            token = states[state]
            if np.isfinite(best) and 0 <= token < vocab_size:
                score[frame, state] = best + probs[frame, token]
                back[frame, state] = previous

    end_candidates = [state_count - 1]
    if state_count > 1:
        end_candidates.append(state_count - 2)
    end_state = max(
        end_candidates,
        key=lambda state: score[frames - 1, state],
    )
    if not np.isfinite(score[frames - 1, end_state]):
        return []

    path = [0] * frames
    path[-1] = end_state
    for frame in range(frames - 1, 0, -1):
        previous = int(back[frame, path[frame]])
        if previous < 0:
            return []
        path[frame - 1] = previous

    spans: list[tuple[int, int]] = []
    for token_index in range(len(tokens)):
        token_state = 2 * token_index + 1
        token_frames = [
            frame
            for frame, state in enumerate(path)
            if state == token_state
        ]
        if not token_frames:
            return []
        spans.append((token_frames[0], token_frames[-1] + 1))
    return spans


def _tokens_for(text: str, vocab: dict[str, int]) -> list[int]:
    normalized = aligner._normalize_word_for_ctc(text)
    return [
        vocab[character]
        for character in normalized
        if character in vocab
    ]


def _clip(
    clip_id: int = 1,
    text: str = "teste",
    start: float = 0.0,
) -> models.AtomicClip:
    tokens = text.split()
    words = [
        models.Word(
            index=index,
            text=token,
            start_sample=models.seconds_to_samples(
                start + index * 0.2
            ),
            end_sample=models.seconds_to_samples(
                start + index * 0.2 + 0.18
            ),
        )
        for index, token in enumerate(tokens)
    ]
    return models.AtomicClip(
        clip_id=clip_id,
        start_sample=models.seconds_to_samples(start),
        end_sample=models.seconds_to_samples(
            start + max(1.0, len(words) * 0.2 + 0.6)
        ),
        text=text,
        words=words,
    )


def _audio(seconds: float = 1.0) -> np.ndarray:
    return np.zeros(int(seconds * 16000), dtype=np.float32)


def _asr_clip(
    clip_id: int,
    text: str,
    start: float,
    end: float,
    *,
    low_confidence: bool = False,
    no_speech_prob: float = 0.0,
) -> models.AtomicClip:
    tokens = text.split()
    words = [
        models.Word(
            index=index,
            text=token,
            start_sample=models.seconds_to_samples(start),
            end_sample=models.seconds_to_samples(end),
            low_confidence=low_confidence,
        )
        for index, token in enumerate(tokens)
    ]
    return models.AtomicClip(
        clip_id=clip_id,
        start_sample=models.seconds_to_samples(start),
        end_sample=models.seconds_to_samples(end),
        text=text,
        words=words,
        no_speech_prob=no_speech_prob,
    )


def test_v41_package_version() -> None:
    assert __version__ == "5.5.0"


def test_v41_cut_plan_keeps_version_4_and_adds_aligner_error() -> None:
    fields = models.CutPlan.model_fields

    assert fields["version"].default == "4.0"
    assert fields["aligner_error"].default is None


def test_v41_project_root_finds_source_checkout() -> None:
    root = setup_local._project_root()

    assert root is not None
    assert (root / "pyproject.toml").is_file()


def test_v41_isolated_low_confidence_clip_becomes_hallucination() -> None:
    clips = [
        _asr_clip(1, "antes", 0.0, 0.5),
        _asr_clip(
            2,
            "Ei, Gripó!",
            3.0,
            3.77,
            low_confidence=True,
            no_speech_prob=0.35,
        ),
        _asr_clip(3, "depois", 6.0, 6.5),
    ]

    asr._mark_clip_flags(clips)

    assert "HALLUCINATION" in clips[1].flags


def test_v41_isolated_clip_without_low_confidence_stays_clean() -> None:
    clips = [
        _asr_clip(1, "antes", 0.0, 0.5),
        _asr_clip(
            2,
            "Ei, Gripó!",
            3.0,
            3.77,
            low_confidence=False,
            no_speech_prob=0.35,
        ),
        _asr_clip(3, "depois", 6.0, 6.5),
    ]

    asr._mark_clip_flags(clips)

    assert "HALLUCINATION" not in clips[1].flags


def test_v41_low_confidence_clip_without_gap_stays_clean() -> None:
    clips = [
        _asr_clip(1, "antes", 0.0, 0.5),
        _asr_clip(
            2,
            "Ei, Gripó!",
            1.0,
            1.77,
            low_confidence=True,
            no_speech_prob=0.35,
        ),
        _asr_clip(3, "depois", 2.0, 2.5),
    ]

    asr._mark_clip_flags(clips)

    assert "HALLUCINATION" not in clips[1].flags


def test_v41_take_order_inversion_survives_confirmation() -> None:
    cases = [
        (
            27,
            "a gente vai depender dos programadores",
            28,
            "a gente vai depender muito dos programadores",
        ),
        (
            29,
            "ele vai comparar a openai com a rival",
            30,
            "ele vai comparar a openai com a maior rival deles",
        ),
        (
            7,
            "a gente ainda vai depender muito dos programadores",
            10,
            "ou que a gente ainda vai depender muito dos programadores",
        ),
        (
            41,
            "a empresa nao sabia do problema",
            44,
            "a empresa nao sabia do problema e o advogado respondeu",
        ),
    ]
    for earlier_id, earlier_text, later_id, later_text in cases:
        earlier = _clip(earlier_id, earlier_text, start=0.0)
        later = _clip(later_id, later_text, start=5.0)

        unconfirmed = planner._destructive_drop_warnings(
            [earlier, later],
            {later_id},
            {earlier_id},
            set(),
            source_clips=[earlier, later],
        )
        assert any(
            warning.clip_id == later_id
            and "Inversão de take" in warning.note
            and f"mantenha C{later_id}" in warning.note
            for warning in unconfirmed
        ), (earlier_id, later_id)

        warnings = planner._destructive_drop_warnings(
            [earlier, later],
            {later_id},
            {earlier_id},
            {later_id},
            source_clips=[earlier, later],
        )

        assert any(
            warning.clip_id == later_id
            and "Inversão de take" in warning.note
            and f"mantenha C{later_id}" in warning.note
            for warning in warnings
        ), (earlier_id, later_id)


def test_v41_complete_earlier_take_exempts_later_fragment() -> None:
    earlier = _clip(
        105,
        "A empresa não sabia do problema e o advogado respondeu "
        "que o contrato foi assinado.",
        start=0.0,
    )
    later = _clip(
        106,
        "A empresa não sabia do problema",
        start=6.2,
    )

    for confirmed in (set(), {106}):
        warnings = planner._destructive_drop_warnings(
            [earlier, later],
            {106},
            {105},
            confirmed,
            source_clips=[earlier, later],
        )
        assert not any(
            warning.clip_id == 106
            and "Inversão de take" in warning.note
            for warning in warnings
        )


def test_v41_trim_start_inversion_is_detected() -> None:
    cases = [
        (
            21,
            "inventa modos de fazer",
            22,
            "inventa modos de fazer diferente",
            2,
        ),
        (
            40,
            "Pode esquecer o nome tecto",
            41,
            "Tecto, tá? Esses testes",
            1,
        ),
    ]
    for (
        earlier_id,
        earlier_text,
        later_id,
        later_text,
        trim_index,
    ) in cases:
        earlier = _clip(earlier_id, earlier_text, start=0.0)
        later = _clip(later_id, later_text, start=5.0)
        trim = models.ClipTrim(
            clip_id=later_id,
            trim_start_at_word_index=trim_index,
        )

        warnings = planner._destructive_drop_warnings(
            [earlier, later],
            set(),
            {earlier_id, later_id},
            set(),
            applied_trims=[trim],
            source_clips=[earlier, later],
        )

        assert any(
            warning.clip_id == later_id
            and "Inversão via trim_start" in warning.note
            for warning in warnings
        ), (earlier_id, later_id)


def test_v41_trim_start_stopword_echo_is_ignored() -> None:
    earlier = _clip(31, "vai a público e", start=0.0)
    later = _clip(32, "e fala", start=5.0)
    trim = models.ClipTrim(
        clip_id=32,
        trim_start_at_word_index=1,
    )

    warnings = planner._destructive_drop_warnings(
        [earlier, later],
        set(),
        {31, 32},
        set(),
        applied_trims=[trim],
        source_clips=[earlier, later],
    )

    assert not any(
        warning.clip_id == 32
        and "Inversão via trim_start" in warning.note
        for warning in warnings
    )


def test_v41_confirmed_unique_content_blocks_at_five_words() -> None:
    cases = [
        (
            33,
            "Que é quando ele compara a OpenAI com a maior rival deles",
        ),
        (
            87,
            "Ou que a gente ainda vai depender muito dos programadores? "
            "Comenta aí!",
        ),
        (
            90,
            "alfa bravo charlie delta echo",
        ),
    ]
    for clip_id, text in cases:
        clip = _clip(clip_id, text)

        warnings = planner._destructive_drop_warnings(
            [clip],
            {clip_id},
            set(),
            {clip_id},
            source_clips=[clip],
        )

        assert any(
            warning.clip_id == clip_id
            and ">= 5 palavras" in warning.note
            for warning in warnings
        ), clip_id


def test_v41_confirmed_unique_content_four_words_is_released() -> None:
    clip = _clip(91, "alfa bravo charlie delta")

    warnings = planner._destructive_drop_warnings(
        [clip],
        {91},
        set(),
        {91},
        source_clips=[clip],
    )

    assert not any(
        warning.clip_id == 91
        and ">= 5 palavras" in warning.note
        for warning in warnings
    )


def test_v41_single_word_terminal_echo_c3_blocks() -> None:
    residuals, _warnings = planner._clip_gate(
        [
            _clip(3, "Absurdo."),
            _clip(4, "Absurdo, né gente?", start=3.0),
        ],
        {3, 4},
        set(),
    )

    assert any(
        residual.kind == "short_boundary_echo"
        and residual.sentence_ids == [3, 4]
        and residual.suggested_action == {"drop_clip_ids": [3]}
        for residual in residuals
    )


def test_v41_aligner_moves_inputs_to_model_device() -> None:
    vocab = _vocab()
    logits = _logits_from_path(
        _tokens_for("teste", vocab),
        21,
        len(vocab),
    )
    processor = _DeviceProcessor(vocab)
    model = _DeviceModel(logits)

    aligned = aligner.align_clip_words(
        _clip(),
        _audio(),
        model_loader=lambda _mid, _dev: (model, processor),
    )

    assert aligned
    assert model.seen_devices == ["cuda:0"]
    assert processor.last_input is not None
    assert processor.last_input.moves == ["cuda:0"]


def test_v41_aligner_accepts_model_without_parameters() -> None:
    vocab = _vocab()
    logits = _logits_from_path(
        _tokens_for("teste", vocab),
        21,
        len(vocab),
    )
    processor = _DeviceProcessor(vocab)

    aligned = aligner.align_clip_words(
        _clip(),
        _audio(),
        model_loader=lambda _mid, _dev: (_Model(logits), processor),
    )

    assert aligned
    assert processor.last_input is not None
    assert processor.last_input.moves == []


def test_v41_ctc_tokens_use_delimiter_and_native_accents() -> None:
    vocab = _accent_vocab()
    words = [
        models.Word(
            index=0,
            text="ação",
            start_sample=0,
            end_sample=1600,
        ),
        models.Word(
            index=1,
            text="público",
            start_sample=1600,
            end_sample=3200,
        ),
    ]

    token_ids, specs = aligner._ctc_tokens_for_words(
        words,
        vocab,
        0,
    )

    assert token_ids == [
        1,
        6,
        5,
        3,
        4,
        7,
        8,
        9,
        10,
        11,
        2,
        3,
    ]
    assert specs == [(0, 4), (5, 7)]


def test_v41_ctc_tokens_fold_accents_when_native_missing() -> None:
    vocab = {
        "<pad>": 0,
        "a": 1,
        "c": 2,
        "o": 3,
        "|": 4,
        "p": 5,
        "u": 6,
        "b": 7,
        "l": 8,
        "i": 9,
    }
    words = [
        models.Word(
            index=0,
            text="ação",
            start_sample=0,
            end_sample=1600,
        ),
        models.Word(
            index=1,
            text="público",
            start_sample=1600,
            end_sample=3200,
        ),
    ]

    token_ids, specs = aligner._ctc_tokens_for_words(
        words,
        vocab,
        0,
    )

    assert token_ids == [
        1,
        2,
        1,
        3,
        4,
        5,
        6,
        7,
        8,
        9,
        2,
        3,
    ]
    assert specs == [(0, 4), (5, 7)]


def test_v41_align_clip_words_uses_accented_ctc_and_delimiter() -> None:
    vocab = _accent_vocab()
    clip = _clip(text="ação público")
    token_ids, _ = aligner._ctc_tokens_for_words(
        clip.words,
        vocab,
        0,
    )
    logits = _logits_from_path(
        token_ids,
        len(token_ids) * 2 + 6,
        len(vocab),
    )
    processor = _Processor(vocab)
    model = _Model(logits)

    aligned = aligner.align_clip_words(
        clip,
        _audio(),
        model_loader=lambda _mid, _dev: (model, processor),
    )

    assert [word.text for word in aligned] == ["ação", "público"]
    assert aligned[0].end_sample <= aligned[1].start_sample
    assert all(
        clip.start_sample <= word.start_sample
        and word.end_sample <= clip.end_sample
        for word in aligned
    )


def test_v41_vectorized_viterbi_matches_reference() -> None:
    rng = np.random.default_rng(20261205)
    token_ids = [1, 1, 2, 2, 3]

    for _ in range(20):
        logits = rng.normal(size=(16, 8))
        log_probs = logits - np.logaddexp.reduce(
            logits,
            axis=-1,
            keepdims=True,
        )

        assert aligner._viterbi_align_tokens(
            log_probs,
            token_ids,
            0,
        ) == _reference_viterbi(
            log_probs,
            token_ids,
            0,
        )


def test_v41_probe_aligner_runs_forward_on_model_device() -> None:
    vocab = _vocab()
    logits = _logits_from_path(
        _tokens_for("teste", vocab),
        21,
        len(vocab),
    )
    processor = _DeviceProcessor(vocab)
    model = _DeviceModel(logits)

    probe = aligner.probe_aligner(
        model_loader=lambda _mid, _dev: (model, processor),
    )

    assert probe["ok"] is True
    assert probe["attempted"] is True
    assert probe["device_used"] == "cuda:0"
    assert probe["logits_shape"]
    assert processor.last_input is not None
    assert processor.last_input.moves == ["cuda:0"]


def test_v41_probe_aligner_reports_missing_extra(
    monkeypatch,
) -> None:
    monkeypatch.setattr(
        aligner,
        "aligner_status",
        lambda: {
            "ok": False,
            "reason": "optional_extra_align_not_installed",
        },
    )

    probe = aligner.probe_aligner()

    assert probe["attempted"] is False
    assert probe["ok"] is False
    assert probe["reason"] == "optional_extra_align_not_installed"


def test_v41_aligner_falls_back_to_cpu_once() -> None:
    vocab = _vocab()
    logits = _logits_from_path(
        _tokens_for("teste", vocab),
        21,
        len(vocab),
    )
    processor = _Processor(vocab)
    calls: list[str] = []

    def loader(model_id: str, device: str):
        calls.append(device)
        if device == "cuda":
            return _FailingModel(), processor
        return _Model(logits), processor

    result, aligned_ids, error = aligner.align_clips_for_trims(
        [_clip()],
        {1},
        _audio(),
        model_loader=loader,
        device="cuda",
    )

    assert calls == ["cuda", "cpu"]
    assert error is None
    assert aligned_ids == [1]
    assert result[0].words[0].start_sample >= 0


def test_v41_aligner_fail_closed_rolls_back_and_reports_error() -> None:
    vocab = _vocab()
    processor = _Processor(vocab)
    clip = _clip()
    calls: list[str] = []

    def loader(model_id: str, device: str):
        calls.append(device)
        if device == "cuda":
            return _FailingModel(), processor
        raise RuntimeError("cpu boom")

    result, aligned_ids, error = aligner.align_clips_for_trims(
        [clip],
        {1},
        _audio(),
        model_loader=loader,
        device="cuda",
    )

    assert calls == ["cuda", "cpu"]
    assert aligned_ids == []
    assert error == "RuntimeError: cpu boom"
    assert result == [clip]


def test_v41_aligner_empty_trims_is_noop() -> None:
    clip = _clip()

    def fail_loader(model_id: str, device: str):
        raise AssertionError("empty trim ids must not load the model")

    result, aligned_ids, error = aligner.align_clips_for_trims(
        [clip],
        set(),
        _audio(),
        model_loader=fail_loader,
    )

    assert result == [clip]
    assert aligned_ids == []
    assert error is None


def test_v41_aligner_reports_missing_extra(
    monkeypatch,
) -> None:
    clip = _clip()
    monkeypatch.setattr(
        aligner,
        "aligner_status",
        lambda: {"ok": False},
    )

    result, aligned_ids, error = aligner.align_clips_for_trims(
        [clip],
        {1},
        _audio(),
    )

    assert result == [clip]
    assert aligned_ids == []
    assert error == "optional_extra_align_not_installed"


def test_v41_unload_aligner_models_clears_cache() -> None:
    aligner._ALIGNER_CACHE[("model", "cpu")] = (object(), object())

    aligner.unload_aligner_models()

    assert aligner._ALIGNER_CACHE == {}


def test_align_clips_skips_tokenless_clip() -> None:
    vocab = _vocab()
    logits = _logits_from_path(_tokens_for("teste", vocab), 21, len(vocab))
    processor = _Processor(vocab)

    def loader(model_id: str, device: str):
        return _Model(logits), processor

    skipped: list[int] = []
    result, aligned_ids, error = aligner.align_clips_for_trims(
        [_clip(1, "teste"), _clip(2, ".", start=2.0)],
        {1, 2},
        _audio(3.0),
        model_loader=loader,
        device="cpu",
        skipped_out=skipped,
    )
    assert error is None
    assert aligned_ids == [1]
    assert skipped == [2]
    assert len(result) == 2
