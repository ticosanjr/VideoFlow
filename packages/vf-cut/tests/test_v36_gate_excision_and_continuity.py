from __future__ import annotations

import json
import wave

import numpy as np
import pytest

from vf_cut import models, planner, verify


def _words_with_gaps(text: str, gaps: set[int]) -> list[models.Word]:
    words: list[models.Word] = []
    cursor = 0.0
    for index, token in enumerate(text.split()):
        if index in gaps:
            cursor += 0.4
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


def _clip_with_gaps(
    clip_id: int,
    text: str,
    gaps: set[int],
    *,
    flags: list[str] | None = None,
) -> models.AtomicClip:
    return models.AtomicClip(
        clip_id=clip_id,
        start_sample=0,
        end_sample=models.seconds_to_samples(3.0),
        text=text,
        words=_words_with_gaps(text, gaps),
        flags=flags or [],
    )


def _clip(clip_id: int, start: float, text: str) -> models.AtomicClip:
    return models.AtomicClip(
        clip_id=clip_id,
        start_sample=models.seconds_to_samples(start),
        end_sample=models.seconds_to_samples(start + 3.0),
        text=text,
    )


def _gate(clips: list[models.AtomicClip]) -> list[models.ResidualRepetition]:
    residuals, _ = planner._clip_gate(
        clips,
        {clip.clip_id for clip in clips},
        set(),
    )
    return residuals


def _media(duration: float = 3.0) -> models.MediaInfo:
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


def test_excision_removes_middle_words_and_returns_range() -> None:
    clip = _clip_with_gaps(
        1,
        "um dois tres quatro cinco seis sete oito",
        {2, 5},
    )
    trim = models.ClipTrim(
        clip_id=1,
        excise_ranges=[
            models.ClipExcision(
                start_word_index=2,
                end_before_word_index=5,
                expected_start_word="tres",
                expected_end_before_word="seis",
            )
        ],
    )

    trimmed, applied, reverted, excised, used = (
        planner._apply_clip_trims_ex(
            [clip],
            [trim],
            rms_db_10ms=np.full(300, -20.0, dtype=np.float64),
        )
    )

    assert reverted == []
    assert applied == [trim]
    assert used is True
    assert trimmed[0].text == "um dois seis sete oito"
    assert len(excised) == 1
    assert excised[0].reason == "excise_range"
    assert excised[0].to_samples()[1] > excised[0].to_samples()[0]


def test_multiple_excisions_are_applied_in_reverse_order() -> None:
    clip = _clip_with_gaps(
        2,
        "um dois tres quatro cinco seis sete oito nove dez",
        {2, 4, 6, 8},
    )
    trim = models.ClipTrim(
        clip_id=2,
        excise_ranges=[
            models.ClipExcision(
                start_word_index=2,
                end_before_word_index=4,
                expected_start_word="tres",
                expected_end_before_word="cinco",
            ),
            models.ClipExcision(
                start_word_index=6,
                end_before_word_index=8,
                expected_start_word="sete",
                expected_end_before_word="nove",
            ),
        ],
    )

    trimmed, _, reverted, excised, used = planner._apply_clip_trims_ex(
        [clip],
        [trim],
        rms_db_10ms=np.full(300, -20.0, dtype=np.float64),
    )

    assert reverted == []
    assert used is True
    assert trimmed[0].text == "um dois cinco seis nove dez"
    assert len(excised) == 2


def test_overlapping_excisions_raise() -> None:
    clip = _clip_with_gaps(
        3,
        "um dois tres quatro cinco seis sete",
        {2, 4, 6},
    )
    trim = models.ClipTrim(
        clip_id=3,
        excise_ranges=[
            models.ClipExcision(start_word_index=2, end_before_word_index=5),
            models.ClipExcision(start_word_index=4, end_before_word_index=6),
        ],
    )

    with pytest.raises(planner.PlannerError, match="overlap"):
        planner._apply_clip_trims_ex(
            [clip],
            [trim],
            rms_db_10ms=np.full(300, -20.0, dtype=np.float64),
        )


def test_excision_word_mismatch_is_atomic() -> None:
    clip = _clip_with_gaps(
        4,
        "um dois tres quatro cinco seis",
        {2, 5},
    )
    before = clip.model_copy(deep=True)
    trim = models.ClipTrim(
        clip_id=4,
        excise_ranges=[
            models.ClipExcision(
                start_word_index=2,
                end_before_word_index=5,
                expected_start_word="errado",
                expected_end_before_word="seis",
            )
        ],
    )

    with pytest.raises(planner.PlannerError, match="trim_word_mismatch"):
        planner._apply_clip_trims_ex(
            [clip],
            [trim],
            rms_db_10ms=np.full(300, -20.0, dtype=np.float64),
        )

    assert clip == before


def test_excision_removes_internal_restart_flag() -> None:
    text = (
        "como se voce estivesse trabalhando, "
        "como se voce estivesse olhando tudo"
    )
    clip = _clip_with_gaps(5, text, set(), flags=["INTERNAL_RESTART"])
    trim = models.ClipTrim(
        clip_id=5,
        excise_ranges=[
            models.ClipExcision(
                start_word_index=5,
                end_before_word_index=10,
                expected_start_word="como",
                expected_end_before_word="tudo",
            )
        ],
    )

    trimmed, _, reverted, excised, used = planner._apply_clip_trims_ex(
        [clip],
        [trim],
        rms_db_10ms=np.full(300, -20.0, dtype=np.float64),
    )

    assert reverted == []
    assert used is True
    assert "INTERNAL_RESTART" not in trimmed[0].flags
    assert trimmed[0].text == (
        "como se voce estivesse trabalhando, tudo"
    )
    assert len(excised) == 1


def test_short_boundary_echo_blocks_e_to_e() -> None:
    left = _clip(91, 0.0, "vai a público e")
    right = _clip(92, 5.0, "e fala agora")

    residuals = _gate([left, right])

    assert any(
        residual.kind == "short_boundary_echo"
        and residual.sentence_ids == [91, 92]
        for residual in residuals
    )


def test_short_boundary_echo_does_not_block_e_to_accented_e() -> None:
    left = _clip(1, 0.0, "comecou do zero e")
    right = _clip(2, 5.0, "é praticamente tudo novo")

    residuals = _gate([left, right])

    assert not any(
        residual.kind == "short_boundary_echo"
        for residual in residuals
    )


def test_short_boundary_echo_skips_initial_article() -> None:
    left = _clip(13, 0.0, "treinamento.")
    right = _clip(14, 5.0, "o treinamento em cima da mesa")

    residuals = _gate([left, right])

    echo = next(
        (
            residual
            for residual in residuals
            if residual.kind == "short_boundary_echo"
            and residual.sentence_ids == [13, 14]
        ),
        None,
    )
    assert echo is not None
    assert echo.suggested_action == {"drop_clip_ids": [13]}


def test_short_boundary_echo_detects_phonetic_stumble() -> None:
    left = _clip_with_gaps(40, "esquecer o nome tecto.", set())
    right = _clip(41, 5.0, "técnico, tá?")

    residuals = _gate([left, right])

    echo = next(
        (
            residual
            for residual in residuals
            if residual.kind == "short_boundary_echo"
            and residual.sentence_ids == [40, 41]
        ),
        None,
    )
    assert echo is not None
    assert echo.suggested_action is not None
    assert echo.suggested_action.get("clip_id") == 40
    assert "trim_end_before_word_index" in echo.suggested_action


def test_boundary_overlap_detects_content_tail_to_head() -> None:
    left = _clip_with_gaps(
        40,
        "de um lado a Anthropic querendo regras mais duras",
        set(),
    )
    right = _clip(
        41,
        5.0,
        "De um lado a gente tem a Anthropic que vende, que quer "
        "regras mais duras",
    )

    residuals = _gate([left, right])

    overlap = next(
        (
            residual
            for residual in residuals
            if residual.kind == "boundary_overlap"
            and residual.sentence_ids == [40, 41]
        ),
        None,
    )
    assert overlap is not None
    assert overlap.suggested_action is not None
    assert overlap.suggested_action.get("clip_id") == 40


@pytest.mark.parametrize(
    ("clip_id", "text"),
    [
        (
            63,
            "como se você estivesse trabalhando, "
            "como se você estivesse olhando",
        ),
        (
            81,
            "cuidando para que ninguém precisasse, "
            "cuidando para ninguém usar",
        ),
    ],
)
def test_internal_restart_gate_returns_ready_excision(
    clip_id: int,
    text: str,
) -> None:
    clip = _clip_with_gaps(clip_id, text, set(), flags=["INTERNAL_RESTART"])

    residuals = _gate([clip])

    internal = [
        residual
        for residual in residuals
        if residual.kind == "internal_restart"
    ]
    assert len(internal) == 1
    action = internal[0].suggested_action
    assert action is not None
    assert action.get("clip_id") == clip_id
    ranges = action.get("excise_ranges")
    if isinstance(ranges, list) and ranges:
        trim = models.ClipTrim(
            clip_id=clip_id,
            excise_ranges=[
                models.ClipExcision.model_validate(item)
                for item in ranges
            ],
        )
    else:
        assert action.get("trim_start_at_word_index") is not None
        assert action.get("expected_start_word")
        trim = models.ClipTrim(
            clip_id=clip_id,
            trim_start_at_word_index=int(
                action["trim_start_at_word_index"]  # type: ignore[arg-type]
            ),
            expected_start_word=str(action["expected_start_word"]),
            force=True,
        )
    plan = planner.build_plan(
        media=_media(),
        clips=[clip],
        rms_db_10ms=np.full(300, -20.0, dtype=np.float64),
        trim_clips=[trim],
    )

    assert plan.repetition_gate_passed is True
    assert plan.applied_trims
    assert any(
        segment.fade_in_samples >= 6 * 48
        or segment.fade_out_samples >= 6 * 48
        for segment in plan.segments
    )


def test_broken_continuity_detects_dangling_connector() -> None:
    clips = [
        _clip(83, 0.0, "isso faz parte. E"),
        _clip(84, 4.0, "trecho descartado"),
        _clip(85, 8.0, "você tivesse continuado"),
    ]

    warnings = planner._broken_continuity_warnings(clips, {84})

    assert any(
        warning.clip_id == 85
        and 84 in warning.dropped_between_ids
        for warning in warnings
    )


def test_broken_continuity_detects_anaphoric_pronoun() -> None:
    clips = [
        _clip(76, 0.0, "os resultados do ano."),
        _clip(77, 4.0, "As empresas de IA cresceram muito"),
        _clip(78, 8.0, "Elas chegaram depois do anúncio"),
    ]

    warnings = planner._broken_continuity_warnings(clips, {77})

    assert any(
        warning.clip_id == 78
        and 77 in warning.dropped_between_ids
        for warning in warnings
    )


def test_build_plan_passes_source_floors_to_verify(
    tmp_path,
    monkeypatch,
) -> None:
    work = tmp_path / "work"
    work.mkdir()
    media = _media()
    clip = _clip_with_gaps(1, "um dois tres", set())
    (work / "media.json").write_text(
        media.model_dump_json(),
        encoding="utf-8",
    )
    payload = {"clips": [clip.model_dump(mode="json")]}
    (work / "transcript.json").write_text(
        json.dumps(payload),
        encoding="utf-8",
    )
    (work / "clips.json").write_text(
        json.dumps(payload),
        encoding="utf-8",
    )
    np.save(
        work / "rms_10ms.npy",
        np.full(300, -20.0, dtype=np.float64),
    )
    with wave.open(str(work / "analysis_16k.wav"), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(16000)
        handle.writeframes(
            np.zeros(3 * 16000, dtype=np.int16).tobytes()
        )

    captured: dict[str, object] = {}

    def fake_verify(*args, **kwargs):
        captured.update(kwargs)
        return models.VerifySummary(plan_signature="test")

    monkeypatch.setattr(verify, "run_read_only_verify", fake_verify)

    plan = planner.build_cut_plan(
        work,
        clips=[clip],
        verify_audio=True,
    )

    assert captured["source_noise_floor_db"] is not None
    assert captured["source_hf_floor_db"] is not None
    assert plan.verify_summary is not None
    assert plan.verify_summary.plan_signature == "test"


def test_build_plan_with_excision_splits_segment_and_uses_fade() -> None:
    clip = _clip_with_gaps(
        6,
        "um dois tres quatro cinco seis sete oito",
        {2, 5},
    )
    plan = planner.build_plan(
        media=_media(),
        clips=[clip],
        rms_db_10ms=np.full(300, -20.0, dtype=np.float64),
        trim_clips=[
            models.ClipTrim(
                clip_id=6,
                excise_ranges=[
                    models.ClipExcision(
                        start_word_index=2,
                        end_before_word_index=5,
                        expected_start_word="tres",
                        expected_end_before_word="seis",
                    )
                ],
            )
        ],
    )

    assert len(plan.applied_trims) == 1
    assert len(plan.segments) == 2
    assert all(
        segment.fade_in_samples >= 6 * 48
        and segment.fade_out_samples >= 6 * 48
        for segment in plan.segments
    )
    gap = plan.segments[1].audio_source_in_sample - (
        plan.segments[0].audio_source_out_sample
    )
    assert gap > 0
