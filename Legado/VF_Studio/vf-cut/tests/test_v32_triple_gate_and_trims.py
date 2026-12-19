from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from vf_cut import models, planner


def _words(text: str, start_sec: float) -> list[models.Word]:
    words: list[models.Word] = []
    cursor = start_sec
    for index, token in enumerate(text.split()):
        words.append(
            models.Word(
                index=index,
                text=token,
                start_sample=models.seconds_to_samples(cursor),
                end_sample=models.seconds_to_samples(cursor + 0.18),
                probability=0.9,
            )
        )
        cursor += 0.2
    return words


def _words_with_gap(
    text: str,
    start_sec: float,
    *,
    gap_before_index: int,
    gap_sec: float = 0.4,
) -> list[models.Word]:
    words: list[models.Word] = []
    cursor = start_sec
    for index, token in enumerate(text.split()):
        if index == gap_before_index:
            cursor += gap_sec
        words.append(
            models.Word(
                index=index,
                text=token,
                start_sample=models.seconds_to_samples(cursor),
                end_sample=models.seconds_to_samples(cursor + 0.18),
                probability=0.9,
            )
        )
        cursor += 0.2
    return words


def _clip(clip_id: int, start_sec: float, text: str) -> models.AtomicClip:
    words = _words(text, start_sec)
    end_sec = start_sec + max(0.5, len(words) * 0.2)
    return models.AtomicClip(
        clip_id=clip_id,
        start_sample=models.seconds_to_samples(start_sec),
        end_sample=models.seconds_to_samples(end_sec),
        text=text,
        words=words,
    )


def _clip_with_gap(
    clip_id: int,
    start_sec: float,
    text: str,
    *,
    gap_before_index: int,
) -> models.AtomicClip:
    words = _words_with_gap(
        text,
        start_sec,
        gap_before_index=gap_before_index,
    )
    end_sec = start_sec + max(0.5, len(words) * 0.2 + 0.4)
    return models.AtomicClip(
        clip_id=clip_id,
        start_sample=models.seconds_to_samples(start_sec),
        end_sample=models.seconds_to_samples(end_sec),
        text=text,
        words=words,
    )


def _gate(
    clips: list[models.AtomicClip],
) -> list[models.ResidualRepetition]:
    residuals, _warnings = planner._clip_gate(
        clips,
        {clip.clip_id for clip in clips},
        set(),
    )
    return residuals


def test_fragmented_retake_groups_aborted_takes_before_full_take() -> None:
    fragments = [
        _clip(31, 0.0, "o advogado da companhia aérea disse"),
        _clip(32, 2.0, "que a empresa não sabia"),
        _clip(33, 4.0, "do problema"),
        _clip(34, 6.0, "e que o contrato"),
        _clip(35, 8.0, "tinha sido assinado"),
        _clip(36, 10.0, "sem revisão"),
        _clip(37, 12.0, "pelo diretor"),
        _clip(38, 14.0, "financeiro"),
        _clip(39, 16.0, "naquele dia"),
    ]
    full = _clip(
        40,
        18.0,
        "o advogado da companhia aérea disse que a empresa não sabia "
        "do problema e que o contrato tinha sido assinado sem revisão "
        "pelo diretor financeiro naquele dia e ainda falou sobre o processo",
    )

    residuals = _gate([*fragments, full])

    kinds = {residual.kind for residual in residuals}
    assert "fragmented_retake" in kinds
    assert "containment_retake" in kinds
    covered = {
        clip_id
        for residual in residuals
        for clip_id in residual.sentence_ids
    }
    assert set(range(31, 41)) <= covered


def test_containment_retake_catches_short_aborted_take() -> None:
    clips = [
        _clip(22, 0.0, "a empresa não sabia"),
        _clip(23, 2.0, "do problema"),
        _clip(
            24,
            4.0,
            "a empresa não sabia do problema e o advogado respondeu "
            "que o contrato tinha sido assinado sem revisão",
        ),
    ]

    residuals = _gate(clips)

    assert any(
        residual.kind == "containment_retake"
        and set(residual.sentence_ids) == {22, 24}
        for residual in residuals
    )


def test_boundary_overlap_suggests_exact_trim_index() -> None:
    left = _clip(
        45,
        0.0,
        "o avião da companhia aérea Nenhuma companhia aérea Coloca um já",
    )
    right = _clip(
        48,
        5.0,
        "Nenhuma companhia aérea vai colocar o preço certo",
    )

    residuals = _gate([left, right])

    boundary = [
        residual
        for residual in residuals
        if residual.kind == "boundary_overlap"
    ]
    assert boundary
    action = boundary[0].suggested_action
    assert action == {
        "clip_id": 45,
        "trim_end_before_word_index": 5,
        "expected_end_before_word": "Nenhuma",
    }


def test_boundary_overlap_uses_trim_when_left_has_context() -> None:
    left = _clip(
        80,
        0.0,
        "o diretor disse que vamos pagar a indenização não tem recall",
    )
    right = _clip(
        81,
        4.0,
        "pagar a indenização não tem recall e vamos seguir",
    )

    residuals = _gate([left, right])

    boundary = [
        residual
        for residual in residuals
        if residual.kind == "boundary_overlap"
    ]
    assert boundary
    assert boundary[0].suggested_action == {
        "clip_id": 80,
        "trim_end_before_word_index": 5,
        "expected_end_before_word": "pagar",
    }


def test_gate_triple_ignores_functional_short_clips_and_ordinals() -> None:
    clips = [
        _clip(1, 0.0, "O"),
        _clip(2, 1.0, "agente da polícia federal chegou ao local"),
        _clip(3, 2.0, "Só"),
        _clip(4, 3.0, "que dessa vez o resultado seria diferente"),
        _clip(5, 4.0, "primeira peça"),
        _clip(6, 5.0, "segunda peça"),
    ]

    residuals = _gate(clips)

    assert all(
        residual.kind
        not in {
            "containment_retake",
            "fragmented_retake",
            "boundary_overlap",
        }
        for residual in residuals
    )


def test_gate_triple_respects_ninety_second_window() -> None:
    text = "o governo bloqueou a venda do produto sem explicação"
    clips = [
        _clip(1, 0.0, text),
        _clip(2, 300.0, text),
    ]

    residuals = _gate(clips)

    assert all(
        residual.kind
        not in {
            "containment_retake",
            "fragmented_retake",
            "boundary_overlap",
        }
        for residual in residuals
    )


def test_apply_clip_trims_uses_safe_valley() -> None:
    text = (
        "o avião da companhia aérea Nenhuma companhia aérea "
        "Coloca um já"
    )
    clip = _clip_with_gap(
        45,
        0.0,
        text,
        gap_before_index=5,
    )
    rms = np.full(400, -20.0, dtype=np.float64)
    rms[100:140] = -60.0

    trimmed, applied, reverted = planner._apply_clip_trims(
        [clip],
        [
            models.ClipTrim(
                clip_id=45,
                trim_end_before_word_index=5,
            )
        ],
        rms_db_10ms=rms,
    )

    assert reverted == []
    assert len(applied) == 1
    assert trimmed[0].text == "o avião da companhia aérea"
    assert len(trimmed[0].words) == 5
    assert (
        models.seconds_to_samples(0.98)
        <= trimmed[0].end_sample
        <= models.seconds_to_samples(1.4)
    )


def test_apply_clip_trims_reverts_without_safe_valley() -> None:
    text = "o avião da companhia aérea Nenhuma companhia aérea"
    clip = _clip_with_gap(
        45,
        0.0,
        text,
        gap_before_index=5,
    )
    rms = np.full(400, -20.0, dtype=np.float64)

    trimmed, applied, reverted = planner._apply_clip_trims(
        [clip],
        [
            models.ClipTrim(
                clip_id=45,
                trim_end_before_word_index=5,
            )
        ],
        rms_db_10ms=rms,
    )

    assert applied == []
    assert reverted
    assert trimmed[0].text == text
    assert trimmed[0].end_sample == clip.end_sample


def test_apply_clip_trims_force_cuts_flat_valley() -> None:
    text = "o avião da companhia aérea Nenhuma companhia aérea"
    clip = _clip_with_gap(
        45,
        0.0,
        text,
        gap_before_index=5,
    )
    rms = np.full(400, -20.0, dtype=np.float64)

    trimmed, applied, reverted = planner._apply_clip_trims(
        [clip],
        [
            models.ClipTrim(
                clip_id=45,
                trim_end_before_word_index=5,
                force=True,
            )
        ],
        rms_db_10ms=rms,
    )

    assert reverted == []
    assert len(applied) == 1
    assert trimmed[0].text == "o avião da companhia aérea"


def test_clip_trim_requires_words_and_valid_index() -> None:
    no_words = models.AtomicClip(
        clip_id=1,
        start_sample=0,
        end_sample=48000,
        text="texto",
    )
    with pytest.raises(planner.PlannerError):
        planner._apply_clip_trims(
            [no_words],
            [
                models.ClipTrim(
                    clip_id=1,
                    trim_end_before_word_index=1,
                )
            ],
            rms_db_10ms=np.full(100, -20.0),
        )

    clip = _clip(2, 0.0, "uma duas tres")
    for index in (0, 3):
        with pytest.raises(planner.PlannerError):
            planner._apply_clip_trims(
                [clip],
                [
                    models.ClipTrim(
                        clip_id=2,
                        trim_end_before_word_index=index,
                    )
                ],
                rms_db_10ms=np.full(200, -20.0),
            )


def test_long_silent_gap_is_reported_in_plan_and_review(
    tmp_path: Path,
) -> None:
    media = models.MediaInfo(
        path="/tmp/source.mp4",
        duration_sec=100.0,
        width=640,
        height=360,
        fps_num=30,
        fps_den=1,
        sample_rate=48000,
        channels=2,
        total_frames=3000,
        has_audio=True,
    )
    clips = [
        _clip(0, 1.0, "primeiro trecho"),
        _clip(1, 80.0, "segundo trecho"),
    ]

    plan = planner.build_plan(
        media=media,
        clips=clips,
        rms_db_10ms=np.full(10000, -80.0, dtype=np.float64),
    )

    assert plan.long_silent_gaps
    assert plan.long_silent_gaps[0].duration_sec >= 30.0

    planner._write_clip_review_artifacts(tmp_path, plan, clips)
    review = (tmp_path / "review_script.md").read_text(encoding="utf-8")
    assert "## Silêncios Longos Removidos (>= 30 s)" in review


def test_trim_resolves_boundary_overlap_and_opens_gate() -> None:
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
    left = _clip_with_gap(
        45,
        0.0,
        "o avião da companhia aérea Nenhuma companhia aérea Coloca um já",
        gap_before_index=5,
    )
    right = _clip(
        48,
        4.0,
        "Nenhuma companhia aérea vai colocar o preço certo",
    )
    rms = np.full(800, -20.0, dtype=np.float64)
    rms[100:140] = -60.0

    untrimmed = planner.build_plan(
        media=media,
        clips=[left, right],
        rms_db_10ms=rms,
    )
    assert untrimmed.repetition_gate_passed is False

    trimmed = planner.build_plan(
        media=media,
        clips=[left, right],
        rms_db_10ms=rms,
        trim_clips=[
            models.ClipTrim(
                clip_id=45,
                trim_end_before_word_index=5,
            )
        ],
    )
    assert trimmed.repetition_gate_passed is True
    assert trimmed.applied_trims
    assert trimmed.residual_repetitions == []


def test_force_trim_sets_fifteen_ms_minimum_fade() -> None:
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
    left = _clip_with_gap(
        45,
        0.0,
        "o avião da companhia aérea Nenhuma companhia aérea Coloca um já",
        gap_before_index=5,
    )
    right = _clip(
        48,
        4.0,
        "Nenhuma companhia aérea vai colocar o preço certo",
    )
    rms = np.full(800, -20.0, dtype=np.float64)

    plan = planner.build_plan(
        media=media,
        clips=[left, right],
        rms_db_10ms=rms,
        trim_clips=[
            models.ClipTrim(
                clip_id=45,
                trim_end_before_word_index=5,
                force=True,
            )
        ],
    )

    minimum = int(0.006 * models.SAMPLE_RATE)
    assert any(
        segment.fade_in_samples >= minimum
        or segment.fade_out_samples >= minimum
        for segment in plan.segments
    )
