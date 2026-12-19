from __future__ import annotations

from vf_cut import models, planner


def _clip(
    clip_id: int,
    text: str,
    *,
    start: float = 0.0,
    flags: list[str] | None = None,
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
        flags=flags or [],
    )


def _gate(clips: list[models.AtomicClip]):
    residuals, _warnings = planner._clip_gate(
        clips,
        {clip.clip_id for clip in clips},
        set(),
    )
    return residuals


def test_c56_containment_any_position_blocks() -> None:
    left = _clip(56, "O que faz?")
    right = _clip(
        57,
        "Mas a voz é só a parte mais fácil de mostrar para o público, "
        "o que faz tudo isso funcionar...",
        start=2.0,
    )

    residuals = _gate([left, right])

    assert any(
        residual.kind == "containment_retake"
        and residual.sentence_ids == [56, 57]
        and residual.suggested_action == {"drop_clip_ids": [56]}
        for residual in residuals
    )


def test_c88_short_alphanumeric_article_echo_blocks() -> None:
    left = _clip(88, "você pode instalar o N8N")
    right = _clip(90, "um N8N e criar agentes", start=2.0)

    residuals = _gate([left, right])

    echo = next(
        residual
        for residual in residuals
        if residual.kind == "short_boundary_echo"
        and residual.sentence_ids == [88, 90]
    )
    assert "drop_clip_ids" not in echo.suggested_action


def test_c90_ellipsis_restart_trims_left_tail() -> None:
    left = _clip(90, "24 horas por dia, até quando...")
    right = _clip(91, "até enquanto você dorme...", start=2.0)

    residuals = _gate([left, right])

    aborted = next(
        residual
        for residual in residuals
        if residual.kind == "aborted_clip"
        and residual.sentence_ids[0] == 90
    )
    assert aborted.suggested_action["trim_end_before_word_index"] == 4
    assert "drop_clip_ids" not in aborted.suggested_action


def test_c98_boundary_overlap_with_number_blocks() -> None:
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

    residuals = _gate([left, right])

    assert any(
        residual.kind == "boundary_overlap"
        and residual.sentence_ids == [98, 101]
        for residual in residuals
    )


def test_c61_ellipsis_conjunction_trims_left_tail() -> None:
    left = _clip(61, "sem encostar num teclado nenhum e...")
    right = _clip(
        63,
        "Enquanto você vai...",
        start=left.end_sample / models.SAMPLE_RATE + 1.4,
    )

    residuals = _gate([left, right])

    aborted = next(
        residual
        for residual in residuals
        if residual.kind == "aborted_clip"
        and residual.sentence_ids[0] == 61
    )
    assert aborted.suggested_action["trim_end_before_word_index"] == 5
    assert "drop_clip_ids" not in aborted.suggested_action


def test_c89_unique_content_drop_blocks() -> None:
    left = _clip(88, "contexto anterior", start=0.0)
    dropped = _clip(
        89,
        "Ou programadores, se você acha que o conhecimento técnico "
        "ainda vai ser indispensável. Vamos debater aqui embaixo.",
        start=2.0,
    )
    right = _clip(90, "contexto posterior", start=4.0)

    warnings = planner._destructive_drop_warnings(
        [left, dropped, right],
        {89},
        {88, 90},
        set(),
        source_clips=[left, dropped, right],
    )

    assert any(
        warning.clip_id == 89
        and "Descarte manual" in warning.note
        for warning in warnings
    )


def test_c34_unique_content_drop_blocks() -> None:
    left = _clip(33, "contexto anterior", start=0.0)
    dropped = _clip(
        34,
        "com a maior rival deles, Anthropic, que entrega o jogo todo.",
        start=2.0,
    )
    right = _clip(35, "contexto posterior", start=4.0)

    warnings = planner._destructive_drop_warnings(
        [left, dropped, right],
        {34},
        {33, 35},
        set(),
        source_clips=[left, dropped, right],
    )

    assert any(
        warning.clip_id == 34
        and "Descarte manual" in warning.note
        for warning in warnings
    )


def test_c69_aborted_trim_blocks_even_when_confirmed() -> None:
    source = _clip(
        69,
        "fazendo pergunta besta que qualquer chat grátis responde, faz",
        flags=["ABORTED"],
    )
    trim = models.ClipTrim(
        clip_id=69,
        trim_end_before_word_index=2,
        force=True,
    )

    warnings = planner._destructive_drop_warnings(
        [source],
        {69},
        set(),
        {69},
        applied_trims=[trim],
        source_clips=[source],
    )

    assert any(
        warning.clip_id == 69
        and "Trim removeu" in warning.note
        for warning in warnings
    )


def test_c10_aborted_zero_coverage_blocks() -> None:
    clip = _clip(
        10,
        "e numa entrevista para o podcast Decoded do...",
        flags=["ABORTED"],
    )

    warnings = planner._destructive_drop_warnings(
        [clip],
        {10},
        set(),
        set(),
        source_clips=[clip],
    )

    assert any(
        warning.clip_id == 10
        and "sem cobertura" in warning.note
        for warning in warnings
    )


def test_c58_aborted_date_retake_is_exempt() -> None:
    dropped = _clip(58, "O fim de novembro e...")
    kept = _clip(
        62,
        "...dia 8 de dezembro acaba essa festa...",
        start=10.0,
    )

    warnings = planner._destructive_drop_warnings(
        [dropped, kept],
        {58},
        {62},
        set(),
        source_clips=[dropped, kept],
    )

    assert not any(
        warning.clip_id == 58
        and "dado numérico/data exclusivo" in warning.note
        for warning in warnings
    )


def test_c120_lowercase_continuity_blocks_without_terminal() -> None:
    previous = _clip(120, "Aquele chatbot numa tela branca ou preta")
    dropped = [
        _clip(121, "primeiro trecho", start=1.0),
        _clip(122, "segundo trecho", start=2.0),
        _clip(123, "terceiro trecho", start=3.0),
    ]
    current = _clip(124, "etapa dessa evolução,", start=4.0)

    warnings = planner._broken_continuity_warnings(
        [previous, *dropped, current],
        {121, 122, 123},
    )

    assert any(
        warning.clip_id == 124
        and warning.previous_kept_clip_id == 120
        for warning in warnings
    )


def test_aborted_residual_without_words_does_not_raise() -> None:
    clip = models.AtomicClip(
        clip_id=97,
        start_sample=0,
        end_sample=models.seconds_to_samples(2.0),
        text="conteudo longo sem palavras alinhadas...",
        words=[],
        flags=["ABORTED"],
    )

    residuals = planner._aborted_clip_residuals([clip], set())

    assert residuals
