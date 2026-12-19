from __future__ import annotations

import numpy as np

from vf_cut import asr, models, planner, verify


def _clip(
    clip_id: int,
    text: str,
    *,
    start: float = 0.0,
    end: float | None = None,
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
    if end is None:
        end = start + max(1.0, len(words) * 0.2 + 0.6)
    return models.AtomicClip(
        clip_id=clip_id,
        start_sample=models.seconds_to_samples(start),
        end_sample=models.seconds_to_samples(end),
        text=text,
        words=words,
    )


def _junction_mapping(
    left: models.AtomicClip,
    right: models.AtomicClip,
) -> list[dict[str, object]]:
    return [
        {
            "edit_start_sample": 0,
            "edit_end_sample": 16000,
            "source_start_sample": int(
                left.start_sample
                * verify.VERIFY_SAMPLE_RATE
                / models.SAMPLE_RATE
            ),
            "source_end_sample": int(
                left.end_sample
                * verify.VERIFY_SAMPLE_RATE
                / models.SAMPLE_RATE
            ),
            "clip_ids": [left.clip_id],
        },
        {
            "edit_start_sample": 16000,
            "edit_end_sample": 32000,
            "source_start_sample": int(
                right.start_sample
                * verify.VERIFY_SAMPLE_RATE
                / models.SAMPLE_RATE
            ),
            "source_end_sample": int(
                right.end_sample
                * verify.VERIFY_SAMPLE_RATE
                / models.SAMPLE_RATE
            ),
            "clip_ids": [right.clip_id],
        },
    ]


def _heard(text: str) -> list[dict[str, object]]:
    return [
        {"word": token, "start_sec": index * 0.20}
        for index, token in enumerate(text.split())
    ]


def _mapping() -> list[dict[str, object]]:
    return [
        {
            "edit_start_sample": 0,
            "edit_end_sample": 20 * 16000,
            "source_start_sample": 100 * 16000,
            "source_end_sample": 120 * 16000,
            "clip_ids": [81],
        }
    ]


def test_asr_finds_fuzzy_restart_without_punctuation() -> None:
    text = (
        "cuidando para que ninguém precisasse "
        "cuidando para ninguém usar"
    )

    span = asr._find_unpunctuated_repeat_span(
        asr._normalize_tokens(text)
    )

    assert span == (0, 5)
    assert asr._detect_internal_restart(text)


def test_asr_rejects_unrelated_and_contrast_restarts() -> None:
    assert not asr._detect_internal_restart(
        "uma frase completamente diferente sem repeticao"
    )
    assert not asr._detect_internal_restart(
        "um agente nao um agente trabalha"
    )


def test_verify_fuzzy_restart_keeps_second_take() -> None:
    text = (
        "cuidando para que ninguém precisasse "
        "cuidando para ninguém usar"
    )
    clip = _clip(81, text)

    repetitions = verify._heard_repetitions(
        _heard(text),
        _mapping(),
        [clip],
    )

    fuzzy = next(
        item
        for item in repetitions
        if item["kind"] == "fuzzy_restart"
    )
    suggestion = fuzzy["discard_range_suggestion"]
    assert suggestion["reason"] == "verify_heard_repetition"
    assert suggestion["start_sec"] == 100.0
    assert suggestion["end_sec"] == 101.0


def test_verify_junction_blocks_short_prefix_subsequence() -> None:
    left = _clip(56, "O que faz?")
    right = _clip(57, "O que faz tudo isso funcionar...", start=2.0)

    items = verify._junction_text_repetitions(
        [left, right],
        _junction_mapping(left, right),
    )

    assert any(
        item.get("kind") == "junction_retake"
        and item.get("clip_ids") == [56, 57]
        for item in items
    )


def test_verify_junction_blocks_article_echo() -> None:
    left = _clip(88, "você pode instalar o N8N")
    right = _clip(90, "um N8N e criar agentes", start=2.0)

    items = verify._junction_text_repetitions(
        [left, right],
        _junction_mapping(left, right),
    )

    assert any(
        item.get("kind") == "junction_echo"
        and item.get("clip_ids") == [88, 90]
        for item in items
    )


def test_verify_junction_blocks_content_overlap_with_number() -> None:
    left = _clip(
        98,
        "ele entende o treino das 7 da manhã, tá ligado?",
    )
    right = _clip(
        101,
        "Ele entende que o treino ali que você fez às 7 horas "
        "da manhã tá ligado ao cansaço",
        start=2.0,
    )

    items = verify._junction_text_repetitions(
        [left, right],
        _junction_mapping(left, right),
    )

    assert any(
        item.get("kind") == "junction_retake"
        and item.get("clip_ids") == [98, 101]
        for item in items
    )


def test_verify_junction_tail_echo_long_clip_suggests_trim() -> None:
    left = _clip(
        97,
        "alpha bravo charlie delta echo foxtrot "
        "golf hotel india juliet kilo lima",
    )
    right = _clip(
        98,
        "juliet kilo lima mike november oscar papa",
        start=4.0,
    )

    items = verify._junction_text_repetitions(
        [left, right],
        _junction_mapping(left, right),
    )

    assert items
    action = items[0]["suggested_action"]
    assert "drop_clip_ids" not in action
    assert action["clip_id"] == 97
    assert action["trim_end_before_word_index"] == 9
    assert action["expected_end_before_word"] == "juliet"


def test_verify_junction_tail_echo_short_clip_keeps_drop() -> None:
    left = _clip(61, "gato preto dorme")
    right = _clip(
        62, "gato preto dorme tranquilo agora", start=2.0
    )

    items = verify._junction_text_repetitions(
        [left, right],
        _junction_mapping(left, right),
    )

    assert items
    assert items[0]["suggested_action"] == {
        "drop_clip_ids": [61]
    }


def test_verify_junction_tail_echo_five_word_clip_suggests_trim() -> None:
    left = _clip(70, "alpha bravo charlie delta echo")
    right = _clip(
        71,
        "delta echo foxtrot golf hotel",
        start=2.0,
    )

    items = verify._junction_text_repetitions(
        [left, right],
        _junction_mapping(left, right),
    )

    assert items
    action = items[0]["suggested_action"]
    assert "drop_clip_ids" not in action
    assert action["clip_id"] == 70
    assert action["trim_end_before_word_index"] == 3
    assert action["expected_end_before_word"] == "delta"


def test_verify_heard_boundary_long_clip_suggests_trim() -> None:
    left = _clip(
        97,
        "alpha bravo charlie delta echo foxtrot",
    )
    right = _clip(
        98,
        "delta echo foxtrot golf hotel india juliet",
        start=2.0,
    )
    mapping = [
        {
            "edit_start_sample": 0,
            "edit_end_sample": 16000,
            "source_start_sample": int(
                left.start_sample
                * verify.VERIFY_SAMPLE_RATE
                / models.SAMPLE_RATE
            ),
            "source_end_sample": int(
                left.end_sample
                * verify.VERIFY_SAMPLE_RATE
                / models.SAMPLE_RATE
            ),
            "clip_ids": [97],
        },
        {
            "edit_start_sample": 16000,
            "edit_end_sample": 48000,
            "source_start_sample": int(
                right.start_sample
                * verify.VERIFY_SAMPLE_RATE
                / models.SAMPLE_RATE
            ),
            "source_end_sample": int(
                right.end_sample
                * verify.VERIFY_SAMPLE_RATE
                / models.SAMPLE_RATE
            ),
            "clip_ids": [98],
        },
    ]
    heard = _heard(
        "alpha bravo charlie delta echo foxtrot "
        "delta echo foxtrot golf hotel india juliet"
    )

    items = verify._heard_repetitions(heard, mapping, [left, right])

    repeated = next(
        item
        for item in items
        if item.get("kind") == "ngram_repeat"
        and "delta echo foxtrot" in str(item.get("words"))
    )
    action = repeated["suggested_action"]
    assert "drop_clip_ids" not in action
    assert action["clip_id"] == 97
    assert action["trim_end_before_word_index"] == 3
    assert action["expected_end_before_word"] == "delta"


def test_aligned_tail_uses_shallow_valley_and_stops_before_peak() -> None:
    clip = _clip(80, "palpiteiro novo", end=1.5)
    lower = models.seconds_to_samples(0.8)
    upper = models.seconds_to_samples(0.9)
    rms = np.full(200, -20.0, dtype=np.float64)
    rms[82:86] = -22.5
    rms[86:90] = -12.0

    result = planner._tail_protected_cut(
        clip,
        lower,
        lower,
        upper,
        rms,
        None,
        noise_floor_db=-60.0,
        hf_floor_db=-75.0,
        aligned=True,
    )

    assert result >= lower + models.seconds_to_samples(0.02)
    assert result < models.seconds_to_samples(0.86)
    assert result <= upper


def test_internal_restart_chain_tail_uses_single_trim_end() -> None:
    from vf_cut import planner_gates

    text = (
        "abertura longa com contexto suficiente, "
        "repeticao final clara, "
        "repeticao final clara, "
        "repeticao final clara"
    )
    clip = _clip(114, text).model_copy(
        update={"flags": ["INTERNAL_RESTART"]}
    )

    residuals = planner_gates._internal_restart_residuals([clip], set())

    assert len(residuals) == 1
    action = residuals[0].suggested_action or {}
    assert "excise_ranges" not in action
    assert action["trim_end_before_word_index"] == 5
    assert action["expected_end_before_word"] == "repeticao"
