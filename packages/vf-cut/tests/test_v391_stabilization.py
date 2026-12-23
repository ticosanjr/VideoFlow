from __future__ import annotations

import numpy as np

from vf_cut import asr, models, planner, verify


def _words(text: str, start: float) -> list[models.Word]:
    return [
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
        for index, token in enumerate(text.split())
    ]


def _clip(
    clip_id: int,
    start: float,
    end: float,
    text: str,
    *,
    words: list[models.Word] | None = None,
) -> models.AtomicClip:
    return models.AtomicClip(
        clip_id=clip_id,
        start_sample=models.seconds_to_samples(start),
        end_sample=models.seconds_to_samples(end),
        text=text,
        words=words or [],
    )


def _planner_clip(
    clip_id: int,
    text: str,
    start: float = 0.0,
) -> models.AtomicClip:
    words = _words(text, start)
    return _clip(
        clip_id,
        start,
        start + max(1.0, len(words) * 0.2 + 0.6),
        text,
        words=words,
    )


def _gate(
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


def test_junction_lines_convert_16k_mapping_to_48k_words() -> None:
    left = _clip(
        1,
        100.0,
        101.0,
        "um dois tres",
        words=_words("um dois tres", 100.0),
    )
    right = _clip(
        2,
        200.0,
        201.0,
        "quatro cinco seis",
        words=_words("quatro cinco seis", 200.0),
    )
    mapping = [
        {
            "edit_start_sample": 0,
            "edit_end_sample": 16000,
            "source_start_sample": int(
                100.0 * verify.VERIFY_SAMPLE_RATE
            ),
            "source_end_sample": int(
                101.0 * verify.VERIFY_SAMPLE_RATE
            ),
            "clip_ids": [1],
        },
        {
            "edit_start_sample": 16000,
            "edit_end_sample": 32000,
            "source_start_sample": int(
                200.0 * verify.VERIFY_SAMPLE_RATE
            ),
            "source_end_sample": int(
                201.0 * verify.VERIFY_SAMPLE_RATE
            ),
            "clip_ids": [2],
        },
    ]

    lines = verify._junction_lines([left, right], mapping)

    assert len(lines) == 1
    assert "um dois tres" in lines[0]
    assert "quatro cinco seis" in lines[0]
    assert "[sem texto]" not in lines[0]


def test_repeated_ahem_is_hallucination() -> None:
    clip = _clip(0, 0.0, 0.8, "Ahem, ahem.")

    asr._mark_clip_flags([clip])

    assert "HALLUCINATION" in clip.flags


def test_e_ai_isolated_by_one_second_is_hallucination() -> None:
    previous = _clip(0, 0.0, 1.0, "fala anterior")
    target = _clip(1, 2.0, 4.0, "E aí")

    asr._mark_clip_flags([previous, target])

    assert "HALLUCINATION" in target.flags


def test_e_ai_in_continuous_dialogue_is_not_hallucination() -> None:
    previous = _clip(0, 0.0, 1.0, "fala anterior")
    target = _clip(1, 1.2, 3.2, "E aí")

    asr._mark_clip_flags([previous, target])

    assert "HALLUCINATION" not in target.flags


def test_tail_peak_to_peak_ignores_early_whisper_end() -> None:
    clip = _clip(1, 0.5, 1.2, "x")
    rms = np.full(120, -60.0, dtype=np.float64)
    rms[55:78] = -25.0
    rms[75] = -10.0
    rms[78:82] = -25.0
    rms[82:88] = -55.0
    rms[84] = -65.0
    rms[88:100] = -25.0
    rms[90] = -10.0
    hf = np.full(120, -75.0, dtype=np.float64)

    candidate = planner._tail_protected_cut(
        clip,
        models.seconds_to_samples(0.78),
        models.seconds_to_samples(0.78),
        models.seconds_to_samples(0.80),
        rms,
        hf,
        noise_floor_db=-60.0,
        hf_floor_db=-75.0,
        previous_start_sample=models.seconds_to_samples(0.55),
        previous_end_sample=models.seconds_to_samples(0.78),
        dropped_start_sample=models.seconds_to_samples(0.80),
        dropped_end_sample=models.seconds_to_samples(1.00),
    )

    assert (
        models.seconds_to_samples(0.83)
        <= candidate
        <= models.seconds_to_samples(0.85)
    )


def test_c17_c18_stopword_echo_does_not_block() -> None:
    left = _planner_clip(
        17,
        "Uma pessoa corta 10 segundos de uma fala",
    )
    right = _planner_clip(
        18,
        "De uma hora, joga no X",
        start=3.0,
    )

    residuals = _gate([left, right])

    assert not any(
        residual.kind == "short_boundary_echo"
        and residual.sentence_ids == [17, 18]
        for residual in residuals
    )


def test_c82_c83_terminal_period_blocks_offset_echo() -> None:
    left = _planner_clip(
        82,
        "Acabou o discurso de proteção.",
    )
    right = _planner_clip(
        83,
        "Agora o discurso é basicamente esse",
        start=3.0,
    )

    residuals = _gate([left, right])

    assert not any(
        residual.kind == "short_boundary_echo"
        and residual.sentence_ids == [82, 83]
        for residual in residuals
    )


def test_c40_c41_phonetic_stumble_never_trims_right() -> None:
    left = _planner_clip(
        40,
        "Pode esquecer o nome tecto.",
    )
    right = _planner_clip(
        41,
        "Técnico, tá? Esses testes",
        start=3.0,
    )
    rms = np.full(400, -60.0, dtype=np.float64)
    rms[300:320] = -20.0
    rms[318:320] = -60.0
    rms[320:325] = -20.0

    residuals = _gate([left, right], rms_db_10ms=rms)
    echo = next(
        residual
        for residual in residuals
        if residual.kind == "short_boundary_echo"
        and residual.sentence_ids == [40, 41]
    )

    assert echo.suggested_action == {
        "clip_id": 40,
        "trim_end_before_word_index": 4,
        "expected_end_before_word": "tecto.",
        "force": True,
    }


def _working_clip(
    source: models.AtomicClip,
    start_word: int,
) -> models.AtomicClip:
    words = source.words[start_word:]
    return models.AtomicClip(
        clip_id=source.clip_id,
        start_sample=source.words[start_word].start_sample,
        end_sample=source.end_sample,
        text=" ".join(word.text for word in words),
        words=words,
    )


def test_excise_ranges_unique_content_warns() -> None:
    source = _planner_clip(
        81,
        "cuidando para ninguém usar essas ferramentas como arma "
        "contra a gente",
    )
    working = _working_clip(source, 8)
    trim = models.ClipTrim(
        clip_id=81,
        excise_ranges=[
            models.ClipExcision(
                start_word_index=0,
                end_before_word_index=8,
            )
        ],
    )

    warnings = planner._destructive_drop_warnings(
        [working],
        set(),
        {81},
        set(),
        applied_trims=[trim],
        source_clips=[source],
    )

    assert any(
        warning.clip_id == 81
        and "Excise removeu" in warning.note
        and warning.unique_content_words >= 6
        for warning in warnings
    )


def test_discard_range_unique_content_warns() -> None:
    source = _planner_clip(
        63,
        "primeiro jeito devin desktop cria agentes autonomos "
        "tarefas longas e mais palavras",
    )
    working = _working_clip(source, 8)
    discard = models.DiscardRange(
        start_sample=source.words[0].start_sample,
        end_sample=source.words[8].start_sample,
        reason="test",
    )

    warnings = planner._destructive_drop_warnings(
        [working],
        set(),
        {63},
        set(),
        source_clips=[source],
        discard_ranges=[discard],
    )

    assert any(
        warning.clip_id == 63
        and "Discard range" in warning.note
        and warning.unique_content_words >= 6
        for warning in warnings
    )


def test_confirmed_unique_cta_stays_blocked() -> None:
    cta = _planner_clip(
        88,
        "inscreva no canal deixa o like compartilha com seus amigos "
        "e ativa o sininho para nao perder nenhum conteudo novo",
    )

    warnings = planner._destructive_drop_warnings(
        [cta],
        {88},
        set(),
        {88},
        source_clips=[cta],
    )

    assert any(
        warning.clip_id == 88 and "Bloqueado" in warning.note
        for warning in warnings
    )


def test_confirmed_cta_group_stays_blocked() -> None:
    first = _planner_clip(
        88,
        "inscreva no canal deixa o like compartilha com seus amigos",
    )
    second = _planner_clip(
        89,
        "e ativa o sininho para nao perder nenhum conteudo novo",
        start=3.0,
    )

    warnings = planner._destructive_drop_warnings(
        [first, second],
        {88, 89},
        set(),
        {88, 89},
        source_clips=[first, second],
    )

    assert any(
        warning.clip_id == 88 and "Bloqueado" in warning.note
        for warning in warnings
    )


def test_tail_peak_fallback_does_not_crash() -> None:
    clip = _clip(1, 0.0, 1.0, "x")
    rms = np.full(100, -20.0, dtype=np.float64)
    hf = np.full(100, -75.0, dtype=np.float64)

    candidate = planner._tail_protected_cut(
        clip,
        models.seconds_to_samples(0.4),
        models.seconds_to_samples(0.4),
        models.seconds_to_samples(0.4),
        rms,
        hf,
        noise_floor_db=-60.0,
        hf_floor_db=-75.0,
        previous_start_sample=models.seconds_to_samples(0.3),
        previous_end_sample=models.seconds_to_samples(0.4),
        dropped_start_sample=models.seconds_to_samples(0.4),
        dropped_end_sample=models.seconds_to_samples(0.5),
    )

    assert 0 < candidate < clip.end_sample


def test_confirmed_sponsor_block_is_released() -> None:
    sponsor = _planner_clip(
        89,
        "vps da hostgator apoiadora desse video link na descricao "
        "com cupom de desconto e hospedagem barata",
    )

    warnings = planner._destructive_drop_warnings(
        [sponsor],
        {89},
        set(),
        {89},
        source_clips=[sponsor],
    )

    assert not any(
        "Bloqueado" in warning.note
        for warning in warnings
    )


def test_excise_covered_retake_does_not_warn() -> None:
    source = _planner_clip(
        81,
        "alfa bravo charlie delta echo foxtrot "
        "alfa bravo charlie delta echo foxtrot",
    )
    working = _working_clip(source, 6)
    trim = models.ClipTrim(
        clip_id=81,
        excise_ranges=[
            models.ClipExcision(
                start_word_index=0,
                end_before_word_index=6,
            )
        ],
    )

    warnings = planner._destructive_drop_warnings(
        [working],
        set(),
        {81},
        set(),
        applied_trims=[trim],
        source_clips=[source],
    )

    assert not any(
        warning.clip_id == 81
        and "Excise removeu" in warning.note
        for warning in warnings
    )


def test_broken_decimal_versions_do_not_trigger_internal_stutter() -> None:
    for text in ("DeepSWE 1 .1", "terminal bench 4 .1"):
        clip = _clip(0, 0.0, 2.0, text)

        asr._mark_clip_flags([clip])

        assert "INTERNAL_STUTTER" not in clip.flags, text


def test_real_word_stutter_still_triggers_internal_stutter() -> None:
    clip = _clip(0, 0.0, 2.0, "a gente falou do do modelo")

    asr._mark_clip_flags([clip])

    assert "INTERNAL_STUTTER" in clip.flags


def test_review_flag_notes_do_not_mention_legacy_recut() -> None:
    media = models.MediaInfo(
        path="/tmp/source.mp4",
        duration_sec=8.0,
        width=640,
        height=360,
        fps_num=30,
        fps_den=1,
        sample_rate=48000,
        channels=2,
        total_frames=240,
        has_audio=True,
    )
    clips = [
        _clip(
            0,
            1.0,
            2.0,
            "a gente falou do do modelo",
            words=_words("a gente falou do do modelo", 1.0),
        ),
        _clip(
            1,
            4.0,
            6.0,
            "Quando der... Quando der problema",
            words=_words("Quando der Quando der problema", 4.0),
        ),
    ]
    clips[0].flags = ["INTERNAL_STUTTER"]  # type: ignore[assignment]
    clips[1].flags = ["INTERNAL_RESTART"]  # type: ignore[assignment]

    plan = planner.build_plan(
        media=media,
        clips=clips,
        rms_db_10ms=np.full(800, -60.0, dtype=np.float64),
    )

    notes = [flag.note for flag in plan.review_flags]
    assert any(flag.kind == "internal_stutter" for flag in plan.review_flags)
    assert any(flag.kind == "internal_restart" for flag in plan.review_flags)
    assert all("Recut" not in note for note in notes)
