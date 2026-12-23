from __future__ import annotations

import numpy as np

from vf_cut import models, planner


def _media(duration: float = 20.0) -> models.MediaInfo:
    return models.MediaInfo(
        path="/tmp/source.mp4",
        duration_sec=duration,
        width=640,
        height=360,
        fps_num=30,
        fps_den=1,
        sample_rate=48000,
        channels=2,
        total_frames=int(round(duration * 30)),
        has_audio=True,
    )


def _clip(clip_id: int, start: float, text: str) -> models.AtomicClip:
    return models.AtomicClip(
        clip_id=clip_id,
        start_sample=models.seconds_to_samples(start),
        end_sample=models.seconds_to_samples(start + 4.0),
        text=text,
    )


def _clip_with_words(
    clip_id: int,
    start: float,
    text: str,
) -> models.AtomicClip:
    words = [
        models.Word(
            index=index,
            text=token,
            start_sample=models.seconds_to_samples(start + index * 0.2),
            end_sample=models.seconds_to_samples(start + index * 0.2 + 0.15),
        )
        for index, token in enumerate(text.split())
    ]
    return models.AtomicClip(
        clip_id=clip_id,
        start_sample=models.seconds_to_samples(start),
        end_sample=models.seconds_to_samples(start + 4.0),
        text=text,
        words=words,
    )


def _gate(clips: list[models.AtomicClip]) -> list[models.ResidualRepetition]:
    residuals, _ = planner._clip_gate(
        clips,
        {clip.clip_id for clip in clips},
        set(),
    )
    return residuals


def test_number_tokens_are_compared_as_subsets() -> None:
    assert planner._clip_numbers_subset(
        ["7", "2"],
        ["sete", "duas", "quatro"],
    )
    assert not planner._clip_numbers_subset(
        ["7", "2"],
        ["sete"],
    )


def test_um_and_uma_are_not_numbers() -> None:
    assert not planner._clip_numbers_match(["uma", "vez"], ["1"])
    assert not planner._clip_numbers_match(["um", "treino"], ["1"])


def test_fragmented_numbers_catch_decimal_retake() -> None:
    right = _clip(
        90,
        10.0,
        "sete horas da manha duas horas de trabalho quatro horas "
        "de descanso e mais um pouco",
    )
    fragments = [
        _clip(87, 0.0, "7 horas da manha"),
        _clip(88, 3.0, "2 horas de trabalho 4 horas"),
    ]

    residuals = _gate([*fragments, right])

    assert any(
        residual.kind == "fragmented_retake"
        and residual.sentence_ids[-1] == 90
        for residual in residuals
    )


def test_containment_ignores_article_uma() -> None:
    left = _clip(
        73,
        0.0,
        "voce so precisa de uma vez por semana o que precisa para "
        "bater com o seu treino",
    )
    right = _clip(
        74,
        5.0,
        "o que precisa para bater com o seu treino?",
    )

    residuals = _gate([left, right])

    assert any(
        residual.kind == "containment_retake"
        and set(residual.sentence_ids) == {73, 74}
        for residual in residuals
    )


def test_boundary_numbers_only_use_the_edge_window() -> None:
    left = _clip(
        80,
        0.0,
        "sete anos atras o time lancou o produto que mudou tudo",
    )
    right = _clip(
        81,
        5.0,
        "o produto que mudou tudo e trouxe resultado",
    )

    residuals = _gate([left, right])

    assert any(
        residual.kind == "boundary_overlap"
        and set(residual.sentence_ids) == {80, 81}
        for residual in residuals
    )


def test_universal_one_word_echo_preserves_accents() -> None:
    cases = [
        ("liberou o novo Devin, já", "já rodando no terminal", "já", 4),
        ("para te ajudar, ele", "Ele não tem dedo", "ele", 3),
        ("entregou de graça, já", "Já deixa no canal", "já", 3),
    ]
    for left_text, right_text, expected, index in cases:
        left = _clip_with_words(1, 0.0, left_text)
        right = _clip(2, 5.0, right_text)

        residuals = _gate([left, right])
        echo = next(
            (
                item
                for item in residuals
                if item.kind == "short_boundary_echo"
                and item.sentence_ids == [1, 2]
            ),
            None,
        )

        assert echo is not None
        assert echo.suggested_action is not None
        assert echo.suggested_action["trim_end_before_word_index"] == index
        assert echo.suggested_action["expected_end_before_word"] == expected


def test_accent_difference_does_not_trigger_echo() -> None:
    left = _clip(1, 0.0, "comecou do zero e")
    right = _clip(2, 5.0, "é praticamente tudo novo")

    residuals = _gate([left, right])

    assert not any(
        item.kind == "short_boundary_echo"
        for item in residuals
    )


def test_short_aborted_clip_with_comma() -> None:
    left = _clip(112, 0.0, "enquanto a IA,")
    right = _clip(113, 5.0, "agora quando a IA ganha escala")

    residuals = _gate([left, right])

    assert any(
        item.kind == "aborted_clip"
        and item.sentence_ids == [112, 113]
        for item in residuals
    )


def test_consecutive_drop_group_triggers_warning() -> None:
    dropped = [
        _clip(4, 0.0, "alfa bravo charlie"),
        _clip(5, 1.0, "delta echo foxtrot"),
        _clip(6, 2.0, "golf hotel india"),
    ]
    keeper = _clip(100, 10.0, "conteudo principal do episodio")

    warnings = planner._destructive_drop_warnings(
        [*dropped, keeper],
        {4, 5, 6},
        {100},
        set(),
        source_clips=[*dropped, keeper],
    )

    assert any(
        warning.clip_id == 4
        and warning.note.startswith("Grupo consecutivo descartado")
        and all(str(clip_id) in warning.note for clip_id in (4, 5, 6))
        for warning in warnings
    )


def test_take_order_inversion_triggers_warning() -> None:
    earlier = _clip(
        41,
        0.0,
        "a empresa nao sabia do problema",
    )
    later = _clip(
        43,
        5.0,
        "a empresa nao sabia do problema e o advogado respondeu "
        "que o contrato tinha sido assinado",
    )

    warnings = planner._destructive_drop_warnings(
        [earlier, later],
        {43},
        {41},
        set(),
        source_clips=[earlier, later],
    )

    assert any(
        warning.clip_id == 43
        and "Inversão de take" in warning.note
        for warning in warnings
    )


def test_take_order_inversion_is_inviolable() -> None:
    earlier = _clip(
        41,
        0.0,
        "a empresa nao sabia do problema",
    )
    later = _clip(
        43,
        5.0,
        "a empresa nao sabia do problema e o advogado respondeu "
        "que o contrato tinha sido assinado",
    )

    warnings = planner._destructive_drop_warnings(
        [earlier, later],
        {43},
        {41},
        {43},
        source_clips=[earlier, later],
    )

    assert any(
        warning.clip_id == 43
        and "Inversão de take" in warning.note
        and "mantenha C43" in warning.note
        for warning in warnings
    )


def test_build_plan_take_order_inversion_is_inviolable() -> None:
    earlier = _clip(
        41,
        0.0,
        "a empresa nao sabia do problema",
    )
    later = _clip(
        43,
        5.0,
        "a empresa nao sabia do problema e o advogado respondeu "
        "que o contrato tinha sido assinado",
    )

    unconfirmed = planner.build_plan(
        media=_media(),
        clips=[earlier, later],
        rms_db_10ms=np.full(2000, -20.0, dtype=np.float64),
        discard_clip_ids=[43],
    )
    assert any(
        warning.clip_id == 43
        and "Inversão de take" in warning.note
        for warning in unconfirmed.destructive_drop_warnings
    )

    plan = planner.build_plan(
        media=_media(),
        clips=[earlier, later],
        rms_db_10ms=np.full(2000, -20.0, dtype=np.float64),
        discard_clip_ids=[43],
        confirm_drop_clip_ids=[43],
    )

    assert any(
        warning.clip_id == 43
        and "Inversão de take" in warning.note
        and "mantenha C43" in warning.note
        for warning in plan.destructive_drop_warnings
    )


def test_audit_and_review_show_confirmation_ids(tmp_path) -> None:
    clips = [
        _clip(1, 0.0, "primeiro clipe mantido"),
        _clip(2, 5.0, "segundo clipe descartado e confirmado"),
    ]
    plan = planner.build_plan(
        media=_media(),
        clips=clips,
        rms_db_10ms=np.full(2000, -20.0, dtype=np.float64),
        confirm_keep_clip_ids=[1],
        discard_clip_ids=[2],
        confirm_drop_clip_ids=[2],
    )

    audit = planner._render_audit(
        planner.PlanBuild(plan=plan, decisions=[])
    )
    planner._write_clip_review_artifacts(tmp_path, plan, clips)
    review = (tmp_path / "review_script.md").read_text(encoding="utf-8")

    assert "confirmed_keep_clip_ids" in audit
    assert "[1]" in audit
    assert "confirm_drop_clip_ids" in audit
    assert "[2]" in audit
    assert "confirmed_keep_clip_ids" in review
    assert "confirm_drop_clip_ids" in review
