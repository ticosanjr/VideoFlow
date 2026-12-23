from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest

from vf_cut import asr, models, planner, verify


def _clip(
    clip_id: int,
    start: float,
    end: float,
    text: str,
    *,
    peak_db: float = -20.0,
    vad: float = 1.0,
    no_speech: float = 0.0,
) -> models.AtomicClip:
    return models.AtomicClip(
        clip_id=clip_id,
        start_sample=models.seconds_to_samples(start),
        end_sample=models.seconds_to_samples(end),
        text=text,
        peak_db=peak_db,
        vad_speech_prob=vad,
        no_speech_prob=no_speech,
    )


def test_punctuation_only_low_vad_is_hallucination() -> None:
    clip = _clip(0, 0.0, 2.0, ".", vad=0.10)

    asr._mark_clip_flags([clip])

    assert "HALLUCINATION" in clip.flags
    assert "EMPTY_ASR_CHECK" not in clip.flags


def test_punctuation_only_high_vad_is_empty_check() -> None:
    clip = _clip(0, 0.0, 2.0, ".", vad=0.80)

    asr._mark_clip_flags([clip])

    assert "EMPTY_ASR_CHECK" in clip.flags
    assert "HALLUCINATION" not in clip.flags


def test_empty_text_long_low_vad_remains_empty_check() -> None:
    clip = _clip(0, 0.0, 2.0, "", vad=0.10)

    asr._mark_clip_flags([clip])

    assert "EMPTY_ASR_CHECK" in clip.flags
    assert "HALLUCINATION" not in clip.flags


@pytest.mark.parametrize(
    ("text", "duration"),
    [
        ("Teste.", 0.60),
        ("De acordo.", 0.80),
        ("Ah, ah, ah.", 1.0),
    ],
)
def test_isolated_mic_check_phrases_are_hallucinations(
    text: str,
    duration: float,
) -> None:
    clip = _clip(0, 0.0, duration, text)

    asr._mark_clip_flags([clip])

    assert "HALLUCINATION" in clip.flags


def _normal_speech_clips() -> list[models.AtomicClip]:
    return [
        _clip(
            index,
            index * 4.0,
            index * 4.0 + 2.0,
            "fala normal aqui",
            peak_db=-8.0,
        )
        for index in range(5)
    ]


def test_isolated_whisper_below_median_is_hallucination() -> None:
    whisper = _clip(5, 20.0, 21.0, "Controle", peak_db=-26.0)

    asr._mark_clip_flags([*_normal_speech_clips(), whisper])

    assert "HALLUCINATION" in whisper.flags


def test_loud_punchline_is_not_whisper_hallucination() -> None:
    punchline = _clip(5, 20.0, 20.8, "Absurdo!", peak_db=-7.0, vad=0.95)

    asr._mark_clip_flags([*_normal_speech_clips(), punchline])

    assert "HALLUCINATION" not in punchline.flags


def test_whisper_filter_requires_five_speech_clips() -> None:
    whisper = _clip(0, 0.0, 1.0, "Controle", peak_db=-26.0)

    asr._mark_clip_flags([whisper])

    assert "HALLUCINATION" not in whisper.flags


def test_unpunctuated_repeat_span_is_detected() -> None:
    tokens = asr._normalize_tokens(
        "e o negócio escreve e o negócio escreve e testa"
    )

    assert asr._find_unpunctuated_repeat_span(tokens) == (0, 4)
    assert asr._detect_internal_restart(
        "...e o negócio escreve e o negócio escreve e testa..."
    )


def test_unpunctuated_new_sentence_is_not_restart() -> None:
    assert not asr._detect_internal_restart(
        "começou do zero e é praticamente tudo novo"
    )


def _word(
    index: int,
    text: str,
    start: float,
    end: float,
) -> models.Word:
    return models.Word(
        index=index,
        text=text,
        start_sample=models.seconds_to_samples(start),
        end_sample=models.seconds_to_samples(end),
    )


def _words_at(text: str, start: float = 0.0) -> list[models.Word]:
    return [
        _word(
            index,
            token,
            start + index * 0.2,
            start + index * 0.2 + 0.18,
        )
        for index, token in enumerate(text.split())
    ]


def _planner_clip(
    clip_id: int,
    text: str,
    *,
    start: float = 0.0,
    words: list[models.Word] | None = None,
    flags: list[str] | None = None,
) -> models.AtomicClip:
    word_list = words if words is not None else _words_at(text, start)
    duration = max(1.0, len(word_list) * 0.2 + 0.5)
    return models.AtomicClip(
        clip_id=clip_id,
        start_sample=models.seconds_to_samples(start),
        end_sample=models.seconds_to_samples(start + duration),
        text=text,
        words=word_list,
        flags=flags or [],
    )


def _residuals(
    clips: list[models.AtomicClip],
    *,
    rms_db_10ms: np.ndarray | None = None,
) -> list[models.ResidualRepetition]:
    residuals, _ = planner._clip_gate(
        clips,
        {clip.clip_id for clip in clips},
        set(),
        rms_db_10ms=rms_db_10ms,
    )
    return residuals


def test_tail_protected_cut_does_not_add_breath_when_rms_rises() -> None:
    clip = models.AtomicClip(
        clip_id=1,
        start_sample=0,
        end_sample=models.seconds_to_samples(2.0),
        text="x",
    )
    rms = np.full(200, -60.0, dtype=np.float64)
    rms[101:110] = -20.0
    hf = np.full(200, -75.0, dtype=np.float64)

    candidate = planner._tail_protected_cut(
        clip,
        models.seconds_to_samples(1.0),
        models.seconds_to_samples(1.0),
        models.seconds_to_samples(1.10),
        rms,
        hf,
        noise_floor_db=-60.0,
        hf_floor_db=-75.0,
    )

    assert candidate == models.seconds_to_samples(1.0)


def test_tail_protected_cut_uses_syllable_valley_without_pause() -> None:
    clip = models.AtomicClip(
        clip_id=1,
        start_sample=0,
        end_sample=models.seconds_to_samples(2.0),
        text="x",
    )
    rms = np.full(200, -20.0, dtype=np.float64)
    rms[103] = -45.0
    hf = np.full(200, -75.0, dtype=np.float64)

    candidate = planner._tail_protected_cut(
        clip,
        models.seconds_to_samples(1.0),
        models.seconds_to_samples(1.0),
        models.seconds_to_samples(1.005),
        rms,
        hf,
        noise_floor_db=-60.0,
        hf_floor_db=-75.0,
        dropped_end_sample=models.seconds_to_samples(1.2),
    )

    assert (
        models.seconds_to_samples(1.03)
        <= candidate
        <= models.seconds_to_samples(1.04)
    )


def test_short_boundary_echo_prefers_trimming_right_start() -> None:
    left = _planner_clip(
        91,
        "vai a público e",
        words=[
            _word(0, "vai", 0.0, 0.18),
            _word(1, "a", 0.2, 0.38),
            _word(2, "público", 0.4, 0.58),
            _word(3, "e", 0.58, 0.78),
        ],
    )
    right = _planner_clip(
        92,
        "e fala agora",
        start=1.0,
        words=[
            _word(0, "e", 1.0, 1.18),
            _word(1, "fala", 1.4, 1.58),
            _word(2, "agora", 1.6, 1.78),
        ],
    )
    rms = np.full(300, -20.0, dtype=np.float64)
    rms[118:140] = -60.0

    residuals = _residuals([left, right], rms_db_10ms=rms)
    echo = next(
        residual
        for residual in residuals
        if residual.kind == "short_boundary_echo"
        and residual.sentence_ids == [91, 92]
    )

    assert echo.suggested_action == {
        "clip_id": 92,
        "trim_start_at_word_index": 1,
        "expected_start_word": "fala",
        "force": True,
    }


def test_short_boundary_echo_keeps_tail_guard_protection() -> None:
    left = _planner_clip(
        93,
        "vamos fazer para o",
        words=[
            _word(0, "vamos", 0.0, 0.18),
            _word(1, "fazer", 0.2, 0.38),
            _word(2, "para", 0.4, 0.58),
            _word(3, "o", 0.58, 0.78),
        ],
    )
    right = _planner_clip(
        94,
        "o teste agora",
        start=1.0,
        words=[
            _word(0, "o", 1.0, 1.18),
            _word(1, "teste", 1.4, 1.58),
            _word(2, "agora", 1.6, 1.78),
        ],
    )

    residuals = _residuals([left, right])
    echo = next(
        residual
        for residual in residuals
        if residual.kind == "short_boundary_echo"
        and residual.sentence_ids == [93, 94]
    )

    assert echo.suggested_action is not None
    assert echo.suggested_action["clip_id"] == 93
    assert echo.suggested_action["trim_end_before_word_index"] == 2
    assert echo.suggested_action["expected_end_before_word"] == "para"


def _right_side_action(
    left: models.AtomicClip,
    right: models.AtomicClip,
) -> dict[str, object] | None:
    rms = np.full(300, -20.0, dtype=np.float64)
    rms[118:140] = -60.0
    residuals = _residuals([left, right], rms_db_10ms=rms)
    echo = next(
        (
            residual
            for residual in residuals
            if residual.kind == "short_boundary_echo"
            and residual.sentence_ids == [left.clip_id, right.clip_id]
        ),
        None,
    )
    return echo.suggested_action if echo is not None else None


def _control_words() -> list[models.Word]:
    return [
        _word(0, "Controle", 1.0, 1.18),
        _word(1, "da", 1.4, 1.58),
        _word(2, "IA", 1.6, 1.78),
        _word(3, "muda", 1.8, 1.98),
        _word(4, "tudo", 2.0, 2.18),
        _word(5, "agora", 2.2, 2.38),
    ]


def test_content_echo_after_terminal_is_allowed() -> None:
    left = _planner_clip(
        72,
        "de controle.",
        words=[
            _word(0, "de", 0.0, 0.18),
            _word(1, "controle.", 0.18, 0.38),
        ],
    )
    right = _planner_clip(
        73,
        "Controle da IA muda tudo agora",
        start=1.0,
        words=_control_words(),
    )

    assert _right_side_action(left, right) is None


def test_single_word_question_echo_blocks() -> None:
    left = _planner_clip(
        73,
        "entendeu?",
        words=[_word(0, "entendeu?", 0.0, 0.2)],
    )
    right = _planner_clip(
        74,
        "Entendeu a diferença agora",
        start=1.0,
        words=[
            _word(0, "Entendeu", 1.0, 1.18),
            _word(1, "a", 1.4, 1.58),
            _word(2, "diferença", 1.6, 1.78),
            _word(3, "agora", 1.8, 1.98),
        ],
    )

    assert _right_side_action(left, right) == {"drop_clip_ids": [73]}


def test_long_sentence_content_echo_after_terminal_is_allowed() -> None:
    left = _planner_clip(
        72,
        "a gente de controle.",
        words=[
            _word(0, "a", 0.0, 0.18),
            _word(1, "gente", 0.2, 0.38),
            _word(2, "de", 0.4, 0.58),
            _word(3, "controle.", 0.58, 0.78),
        ],
    )
    right = _planner_clip(
        73,
        "Controle da IA muda tudo agora",
        start=1.0,
        words=_control_words(),
    )

    assert _right_side_action(left, right) is None


@pytest.mark.parametrize(
    ("left_text", "right_text", "expected_clip_id"),
    [
        (
            "a gente precisa entender o que acontece",
            "então o que acontece de verdade",
            32,
        ),
        (
            "ou que a gente faz agora",
            "então a gente faz diferente",
            86,
        ),
        (
            "na prática ele tentou outra coisa",
            "então agora ele tentou outra coisa",
            99,
        ),
    ],
)
def test_boundary_echo_offsets_one_and_two_are_detected(
    left_text: str,
    right_text: str,
    expected_clip_id: int,
) -> None:
    left = _planner_clip(expected_clip_id, left_text)
    right = _planner_clip(
        expected_clip_id + 1,
        right_text,
        start=3.0,
    )

    residuals = _residuals([left, right])
    echo = next(
        (
            residual
            for residual in residuals
            if residual.kind == "short_boundary_echo"
            and residual.sentence_ids
            == [expected_clip_id, expected_clip_id + 1]
        ),
        None,
    )

    assert echo is not None
    assert echo.suggested_action is not None
    assert echo.suggested_action.get("clip_id") == expected_clip_id


def test_content_tail_head_match_accepts_two_content_plus_phonetic_third() -> None:
    left = _planner_clip(71, "velocidade na resposta na página")
    right = _planner_clip(
        72,
        "Velocidade de resposta na prática",
        start=3.0,
    )

    residuals = _residuals([left, right])
    overlap = next(
        residual
        for residual in residuals
        if residual.kind == "boundary_overlap"
        and residual.sentence_ids == [71, 72]
    )

    assert overlap.suggested_action == {"drop_clip_ids": [71]}


def test_planner_detects_unpunctuated_internal_restart() -> None:
    text = "e o negócio escreve e o negócio escreve e testa"
    clip = _planner_clip(9, text, flags=["INTERNAL_RESTART"])

    residuals = _residuals([clip])
    internal = next(
        residual
        for residual in residuals
        if residual.kind == "internal_restart"
    )

    assert internal.suggested_action is not None
    assert internal.suggested_action["trim_start_at_word_index"] == 4
    assert planner._has_internal_restart(text)

    trim = models.ClipTrim(
        clip_id=9,
        trim_start_at_word_index=4,
        expected_start_word="e",
        force=True,
    )
    fixed, applied, reverted, _, _ = planner._apply_clip_trims_ex(
        [clip],
        [trim],
        rms_db_10ms=np.full(300, -20.0, dtype=np.float64),
    )

    assert reverted == []
    assert applied
    assert fixed[0].text == "e o negócio escreve e testa"
    assert "INTERNAL_RESTART" not in fixed[0].flags


def test_aborted_clip_trims_trailing_preposition() -> None:
    c10 = _planner_clip(
        10,
        "e numa entrevista para o podcast Decoded do...",
    )
    following = _planner_clip(
        11,
        "fala seguinte sem relacao",
        start=3.0,
    )

    residuals = _residuals([c10, following])
    item = next(
        residual
        for residual in residuals
        if residual.kind == "aborted_clip"
        and residual.sentence_ids[0] == 10
    )

    assert item.suggested_action == {
        "clip_id": 10,
        "trim_end_before_word_index": len(c10.words) - 1,
        "expected_end_before_word": "do...",
        "prefer_trim_tail": True,
    }


def test_take_order_inversion_includes_aborted_later_take() -> None:
    earlier = _planner_clip(
        7,
        "e numa entrevista para o podcast Decoded do programa",
    )
    later = _planner_clip(
        10,
        "e numa entrevista para o podcast Decoded do programa "
        "com o Sam Altman",
        start=3.0,
        flags=["ABORTED"],
    )

    warnings = planner._destructive_drop_warnings(
        [earlier, later],
        {10},
        {7},
        set(),
        source_clips=[earlier, later],
    )

    assert any(
        warning.clip_id == 10
        and "Inversão de take" in warning.note
        for warning in warnings
    )


def _split_media() -> models.MediaInfo:
    return models.MediaInfo(
        path="/tmp/source.mp4",
        duration_sec=1.3,
        width=640,
        height=360,
        fps_num=30,
        fps_den=1,
        sample_rate=48000,
        channels=2,
        total_frames=39,
        has_audio=True,
    )


def test_review_and_verify_slice_text_for_split_clip(tmp_path) -> None:
    words = [
        _word(0, "um", 0.0, 0.2),
        _word(1, "dois", 0.25, 0.45),
        _word(2, "tres", 0.5, 0.7),
        _word(3, "quatro", 0.75, 0.95),
    ]
    clip = _planner_clip(
        1,
        "um dois tres quatro",
        words=words,
    )
    plan = planner.build_plan(
        media=_split_media(),
        clips=[clip],
        rms_db_10ms=np.full(130, -20.0, dtype=np.float64),
        discard_ranges=[
            models.DiscardRange(
                start_sample=models.seconds_to_samples(0.5),
                end_sample=models.seconds_to_samples(0.75),
                reason="test",
            )
        ],
    )

    planner._write_clip_review_artifacts(tmp_path, plan, [clip])
    review = (tmp_path / "review_script.md").read_text(encoding="utf-8")

    assert "C1: um dois" in review
    assert "C1: quatro" in review
    assert "um dois tres quatro" not in review

    mapping = [
        {
            "edit_start_sample": 0,
            "edit_end_sample": 8000,
            "source_start_sample": 0,
            "source_end_sample": int(0.5 * verify.VERIFY_SAMPLE_RATE),
            "clip_ids": [1],
        },
        {
            "edit_start_sample": 8000,
            "edit_end_sample": 16000,
            "source_start_sample": int(0.75 * verify.VERIFY_SAMPLE_RATE),
            "source_end_sample": int(1.3 * verify.VERIFY_SAMPLE_RATE),
            "clip_ids": [1],
        },
    ]
    lines = verify._junction_lines([clip], mapping)

    assert "um dois" in lines[0]
    assert "quatro" in lines[0]
    assert "um dois tres quatro" not in lines[0]


def test_clip_text_in_range_falls_back_without_words() -> None:
    clip = _clip(1, 0.0, 1.0, "texto")

    assert planner._clip_text_in_range(clip, 0, 16000) == "texto"
    assert verify._clip_text_in_range(clip, 0, 16000) == "texto"


def test_verify_skips_credit_segment(monkeypatch) -> None:
    class CreditModel:
        def transcribe(self, chunk: np.ndarray, **kwargs: object):
            segments = [
                SimpleNamespace(
                    text="Acesse o site www.swe2.com.br",
                    words=[
                        SimpleNamespace(
                            word="Acesse",
                            start=0.0,
                            end=0.1,
                        )
                    ],
                    start=0.0,
                    end=0.2,
                    no_speech_prob=0.0,
                    compression_ratio=1.0,
                ),
                SimpleNamespace(
                    text="fala real",
                    words=[
                        SimpleNamespace(
                            word="fala",
                            start=1.0,
                            end=1.1,
                        ),
                        SimpleNamespace(
                            word="real",
                            start=1.1,
                            end=1.2,
                        ),
                    ],
                    start=1.0,
                    end=1.2,
                    no_speech_prob=0.0,
                    compression_ratio=1.0,
                ),
            ]
            return iter(segments), SimpleNamespace(
                language="pt",
                language_probability=0.9,
                duration=chunk.size / 16000.0,
            )

    monkeypatch.setattr(verify, "detect_cuda_available", lambda: False)
    audio = np.zeros(2 * 16000, dtype=np.float32)
    mapping = [
        {
            "edit_start_sample": 0,
            "edit_end_sample": 2 * 16000,
            "source_start_sample": 0,
            "source_end_sample": 2 * 16000,
            "clip_ids": [1],
        }
    ]

    heard, texts = verify._transcribe_stitched(
        audio,
        mapping,
        language="pt",
        model_size="tiny",
        asr_backend="faster_whisper",
        hotwords=None,
        model_factory=lambda *args, **kwargs: CreditModel(),
    )

    assert texts == ["fala real"]
    assert all(item["word"] != "Acesse" for item in heard)
