from __future__ import annotations

import math

import numpy as np
import pytest

from vf_core.contracts import AudioEnvelope
from vf_core.decup_guards import (
    detect_phrase_repetitions,
    excise_unaligned_acoustic_bursts,
    guard_unique_word_recall,
    is_cough_or_vocal_noise_clip,
    is_pure_stutter_clip,
    split_internal_silences,
)
from vf_core.golden_benchmark import (
    GoldenReferenceSpec,
    _detect_residual_silences,
    evaluate_decup_against_golden,
)

SAMPLE_RATE = 48000
BIN_SAMPLES = 480


def _samples(seconds: float) -> int:
    return int(round(seconds * SAMPLE_RATE))


def _envelope(
    duration_sec: float,
    silent_ranges: list[tuple[float, float]],
    *,
    active_db: float = -20.0,
    silent_db: float = -70.0,
    noise_floor_db: float = -60.0,
) -> AudioEnvelope:
    total_bins = int(round(duration_sec * 100))
    rms = [active_db] * total_bins
    for start_sec, end_sec in silent_ranges:
        start_bin = max(0, int(round(start_sec * 100)))
        end_bin = min(total_bins, int(round(end_sec * 100)))
        for index in range(start_bin, end_bin):
            rms[index] = silent_db
    return AudioEnvelope(
        sample_rate=16000,
        hop_ms=10,
        noise_floor_db=noise_floor_db,
        rms_db_10ms=rms,
    )


def _word(text: str, start_sec: float, end_sec: float) -> dict[str, object]:
    return {
        "text": text,
        "start_sample": _samples(start_sec),
        "end_sample": _samples(end_sec),
    }


def _clip(
    clip_id: int,
    start_sec: float,
    end_sec: float,
    words: list[dict[str, object]] | None = None,
    *,
    kind: str = "speech",
    text: str = "",
    flags: list[str] | None = None,
) -> dict[str, object]:
    clip: dict[str, object] = {
        "clip_id": clip_id,
        "kind": kind,
        "start_sample": _samples(start_sec),
        "end_sample": _samples(end_sec),
        "text": text,
        "flags": list(flags or []),
        "words": words or [],
    }
    return clip


def _edited_rms_bins(
    clips: list[dict[str, object]],
    envelope: AudioEnvelope,
) -> list[float]:
    rms = list(envelope.rms_db_10ms)
    edited: list[float] = []
    for clip in clips:
        start_bin = int(clip["start_sample"]) // BIN_SAMPLES
        end_bin = -(-int(clip["end_sample"]) // BIN_SAMPLES)
        edited.extend(rms[start_bin:end_bin])
    return edited


def _edited_residual_ms(
    clips: list[dict[str, object]],
    envelope: AudioEnvelope,
    *,
    threshold_db: float = -42.0,
    max_residual_silence_ms: int = 600,
) -> tuple[int, int]:
    edited = _edited_rms_bins(clips, envelope)
    count, max_ms, _missing = _detect_residual_silences(
        edited,
        hop_ms=int(envelope.hop_ms),
        threshold_db=threshold_db,
        max_residual_silence_ms=max_residual_silence_ms,
        inclusive_limit=False,
    )
    return count, max_ms


@pytest.mark.parametrize("pause_ms", [650, 880, 1160])
def test_split_internal_silences_splits_pauses_and_preserves_padding(
    pause_ms: int,
) -> None:
    first_word = _word("alfa", 0.40, 0.60)
    second_start = 0.60 + pause_ms / 1000.0
    second_word = _word("beta", second_start, second_start + 0.20)
    clip = _clip(
        0,
        0.20,
        second_start + 0.40,
        [first_word, second_word],
        text="alfa beta",
    )
    envelope = _envelope(
        4.0,
        [(0.60, second_start)],
    )

    pieces = split_internal_silences(
        [clip],
        envelope,
        [first_word, second_word],
    )

    assert len(pieces) == 2
    left, right = pieces
    pad = int(round(0.050 * SAMPLE_RATE))
    guard = int(round(0.040 * SAMPLE_RATE))
    assert left["end_sample"] >= int(first_word["end_sample"]) + pad - 1
    assert left["end_sample"] <= int(second_word["start_sample"]) - guard
    assert right["start_sample"] <= int(second_word["start_sample"]) - pad + 1
    assert right["start_sample"] >= int(first_word["end_sample"]) + guard
    assert left["end_sample"] - left["start_sample"] >= int(0.25 * SAMPLE_RATE)
    assert right["end_sample"] - right["start_sample"] >= int(0.25 * SAMPLE_RATE)
    assert [word["text"] for word in left["words"]] == ["alfa"]
    assert [word["text"] for word in right["words"]] == ["beta"]
    assert left["end_sample"] <= right["start_sample"]
    count, max_ms = _edited_residual_ms(pieces, envelope)
    assert count == 0
    assert max_ms <= 550


def test_split_internal_silences_trims_concatenated_boundary_silence() -> None:
    left_word = _word("alfa", 0.40, 0.62)
    right_word = _word("beta", 1.52, 1.80)
    left = _clip(0, 0.0, 1.0, [left_word], text="alfa")
    right = _clip(1, 1.2, 2.2, [right_word], text="beta")
    envelope = _envelope(2.5, [(0.62, 1.52)])

    pieces = split_internal_silences(
        [left, right],
        envelope,
        [left_word, right_word],
    )

    assert len(pieces) == 2
    trimmed_left, trimmed_right = pieces
    assert trimmed_left["end_sample"] - int(left_word["end_sample"]) == pytest.approx(
        int(0.050 * SAMPLE_RATE),
        abs=BIN_SAMPLES,
    )
    assert int(right_word["start_sample"]) - trimmed_right[
        "start_sample"
    ] == pytest.approx(int(0.050 * SAMPLE_RATE), abs=BIN_SAMPLES)
    combined = (
        trimmed_left["end_sample"] - int(left_word["end_sample"])
    ) + (
        int(right_word["start_sample"]) - trimmed_right["start_sample"]
    )
    assert combined <= int(0.120 * SAMPLE_RATE)


def test_split_internal_silences_falls_back_to_word_gaps_without_envelope() -> None:
    first_word = _word("alfa", 0.40, 0.60)
    second_start = 1.48
    second_word = _word("beta", second_start, second_start + 0.20)
    clip = _clip(
        0,
        0.20,
        1.88,
        [first_word, second_word],
        text="alfa beta",
    )

    pieces = split_internal_silences(
        [clip],
        None,
        [first_word, second_word],
    )

    assert len(pieces) == 2
    assert pieces[0]["end_sample"] <= int(second_word["start_sample"])
    assert pieces[1]["start_sample"] >= int(first_word["end_sample"])
    assert pieces[0]["end_sample"] - pieces[0]["start_sample"] >= int(
        0.25 * SAMPLE_RATE
    )
    assert pieces[1]["end_sample"] - pieces[1]["start_sample"] >= int(
        0.25 * SAMPLE_RATE
    )


def test_split_internal_silences_absorbs_short_wordless_fragment() -> None:
    clip = _clip(0, 0.0, 1.4, [], text="")
    envelope = _envelope(2.0, [(0.2, 0.9)])

    pieces = split_internal_silences([clip], envelope, [])

    assert len(pieces) == 1
    assert pieces[0]["start_sample"] >= _samples(0.9)
    assert pieces[0]["end_sample"] - pieces[0]["start_sample"] >= int(
        0.25 * SAMPLE_RATE
    )


def test_split_internal_silences_drops_fully_silent_long_non_speech() -> None:
    silent_non_speech = _clip(
        0,
        0.0,
        1.2,
        [],
        kind="non_speech_audio",
        text="",
    )
    short_non_speech = _clip(
        1,
        1.4,
        1.7,
        [],
        kind="non_speech_audio",
        text="",
    )
    envelope = _envelope(2.0, [(0.0, 2.0)])

    pieces = split_internal_silences(
        [silent_non_speech, short_non_speech],
        envelope,
        [],
    )

    assert len(pieces) == 1
    assert pieces[0]["clip_id"] == 1


def test_guard_unique_word_recall_reverts_unique_content_drop() -> None:
    kept = [
        _clip(
            1,
            0.0,
            2.0,
            text="resumo completo do assunto principal",
        )
    ]
    dropped = [
        _clip(
            2,
            4.0,
            6.0,
            text=(
                "palavras exclusivas sem nenhuma cobertura "
                "em outro trecho falado"
            ),
        )
    ]

    result = guard_unique_word_recall(kept, dropped)

    assert result.dropped_clips == []
    assert result.reverted_clip_ids == [2]
    assert len(result.kept_clips) == 2
    assert result.review_flags
    assert result.review_flags[0]["kind"] == "unique_word_recall_guard"
    assert result.review_flags[0]["clip_ids"] == [2]
    assert "palavras únicas" in str(result.review_flags[0]["note"])


def test_guard_unique_word_recall_allows_covered_take_and_stutters() -> None:
    kept = [
        _clip(
            1,
            0.0,
            2.0,
            text="frase completa com todas as palavras",
        )
    ]
    duplicate = _clip(
        2,
        4.0,
        6.0,
        text="frase completa com todas as palavras",
    )
    stutter = _clip(3, 6.5, 7.5, text="Teste, teste, teste.")
    hum = _clip(4, 7.6, 8.2, text="hum hum hum")
    noise = _clip(5, 8.5, 9.0, kind="non_speech_audio", text="")

    result = guard_unique_word_recall(
        kept,
        [duplicate, stutter, hum, noise],
    )

    assert len(result.dropped_clips) == 4
    assert result.reverted_clips == []
    assert result.review_flags == []


def test_guard_unique_word_recall_uses_80_percent_coverage_threshold() -> None:
    kept = [_clip(1, 0.0, 2.0, text="alfa beta gama delta")]
    covered = _clip(2, 3.0, 5.0, text="alfa beta gama delta epsilon")
    uncovered = _clip(
        3,
        6.0,
        8.0,
        text="alfa beta gama omega sigma",
    )

    covered_result = guard_unique_word_recall(kept, [covered])
    uncovered_result = guard_unique_word_recall(kept, [uncovered])

    assert len(covered_result.dropped_clips) == 1
    assert covered_result.reverted_clips == []
    assert uncovered_result.dropped_clips == []
    assert uncovered_result.reverted_clip_ids == [3]


def test_guard_unique_word_recall_blocks_outside_neighborhood() -> None:
    kept = [
        {
            **_clip(1, 0.0, 2.0, text="conteudo exclusivo importante"),
            "start_sample": 0,
            "end_sample": _samples(2.0),
        }
    ]
    far_drop = _clip(
        2,
        60.0,
        62.0,
        text="conteudo exclusivo importante",
    )

    result = guard_unique_word_recall(kept, [far_drop])

    assert result.dropped_clips == []
    assert result.reverted_clip_ids == [2]


def test_guard_unique_word_recall_blocks_twelve_unique_words() -> None:
    unique_text = (
        "planejamento estrategico sustentavel infraestrutura "
        "logistica inteligencia operacional arquitetura "
        "distribuicao governanca seguranca treinamento "
        "monitoramento"
    )
    result = guard_unique_word_recall(
        [_clip(1, 0.0, 2.0, text="outro assunto")],
        [_clip(2, 4.0, 6.0, text=unique_text)],
    )
    assert result.reverted_clip_ids == [2]
    assert np.isfinite(result.review_flags[0]["coverage_ratio"])


def test_guard_unique_word_recall_prefix_match_allows_truncated_retake() -> None:
    kept = [
        _clip(
            64,
            10.0,
            13.0,
            text="Quer ver até onde essa autonomia foi?",
        )
    ]
    truncated = _clip(
        63,
        8.0,
        10.0,
        text="Quer ver até onde essa autom...",
    )

    result = guard_unique_word_recall(kept, [truncated])

    assert result.dropped_clips == [truncated]
    assert result.reverted_clips == []
    assert result.review_flags == []


def test_guard_unique_word_recall_prefix_match_requires_four_chars() -> None:
    kept = [_clip(1, 0.0, 2.0, text="apimentado tempero")]
    short_token = _clip(2, 4.0, 5.0, text="api")

    result = guard_unique_word_recall(kept, [short_token])

    assert result.dropped_clips == []
    assert result.reverted_clip_ids == [2]


def test_guard_unique_word_recall_allows_covered_truncated_fragment() -> None:
    next_take = _clip(
        74,
        2.0,
        4.0,
        text="O normal aqui continua sendo feito com cuidado",
    )
    fragment = _clip(7, 0.0, 1.5, text="O normal aqui...")
    aborted = {
        **_clip(8, 5.0, 6.0, text="O normal"),
        "flags": ["RETAKE_CANDIDATE"],
    }
    next_aborted_take = _clip(
        75,
        6.5,
        8.0,
        text="O normal aqui continua sendo feito",
    )

    result = guard_unique_word_recall(
        [next_take, next_aborted_take],
        [fragment, aborted],
    )

    assert result.dropped_clips == [fragment, aborted]
    assert result.reverted_clips == []
    assert result.review_flags == []


def test_guard_unique_word_recall_keeps_uncovered_short_fragment() -> None:
    fragment = _clip(7, 0.0, 1.5, text="O normal aqui...")

    result = guard_unique_word_recall([], [fragment])

    assert result.dropped_clips == []
    assert result.reverted_clip_ids == [7]
    assert result.review_flags[0]["kind"] == "unique_word_recall_guard"


def test_guard_unique_word_recall_bypass_clip_ids_allows_explicit_drop() -> None:
    fragment = _clip(7, 0.0, 1.5, text="O normal aqui...")
    unique = _clip(
        74,
        20.0,
        22.0,
        text="palavras exclusivas sem cobertura",
    )

    bypassed = guard_unique_word_recall(
        [],
        [fragment, unique],
        bypass_clip_ids={7, 74},
    )
    normal = guard_unique_word_recall([], [fragment, unique])

    assert bypassed.dropped_clips == [fragment, unique]
    assert bypassed.reverted_clips == []
    assert normal.reverted_clip_ids == [7, 74]


def test_split_internal_silences_frame_snapped_junction_stays_within_limit() -> None:
    left_word = _word("alfa", 0.40, 0.62)
    right_word = _word("beta", 1.57, 1.82)
    left = _clip(0, 0.0, 0.97, [left_word], text="alfa")
    right = _clip(1, 1.27, 2.2, [right_word], text="beta")
    envelope = _envelope(2.5, [(0.62, 1.57)])

    pieces = split_internal_silences(
        [left, right],
        envelope,
        [left_word, right_word],
    )

    assert len(pieces) == 2
    trimmed_left, trimmed_right = pieces
    guard = int(round(0.040 * SAMPLE_RATE))
    assert trimmed_left["end_sample"] >= int(left_word["end_sample"]) + guard
    assert trimmed_right["start_sample"] <= int(right_word["start_sample"]) - guard
    fps = 30
    frame_samples = SAMPLE_RATE / fps
    snapped_left = {
        **trimmed_left,
        "end_sample": int(
            math.ceil(int(trimmed_left["end_sample"]) / frame_samples)
            * frame_samples
        ),
    }
    snapped_right = {
        **trimmed_right,
        "start_sample": int(
            math.floor(int(trimmed_right["start_sample"]) / frame_samples)
            * frame_samples
        ),
    }
    snapped_left["end_sample"] = min(
        int(snapped_left["end_sample"]),
        int(left["end_sample"]),
    )
    snapped_right["start_sample"] = max(
        int(snapped_right["start_sample"]),
        int(right["start_sample"]),
    )
    count, max_ms = _edited_residual_ms(
        [snapped_left, snapped_right],
        envelope,
        max_residual_silence_ms=550,
    )
    assert count == 0
    assert max_ms <= 550


def test_split_internal_silences_keeps_short_word_clip_and_zero_lost_words() -> None:
    word = _word("oi", 0.04, 0.09)
    short_clip = _clip(0, 0.0, 0.20, [word], text="oi")
    envelope = _envelope(1.0, [(0.09, 1.0)])

    pieces = split_internal_silences([short_clip], envelope, [word])

    assert len(pieces) == 1
    assert [item["text"] for item in pieces[0]["words"]] == ["oi"]
    assert int(pieces[0]["start_sample"]) <= int(word["start_sample"])
    assert int(pieces[0]["end_sample"]) >= int(word["end_sample"])
    edited_bins = _edited_rms_bins(pieces, envelope)
    edited_envelope = AudioEnvelope(
        sample_rate=16000,
        hop_ms=int(envelope.hop_ms),
        noise_floor_db=float(envelope.noise_floor_db or -60.0),
        rms_db_10ms=edited_bins,
    )
    golden = GoldenReferenceSpec(
        video_name="short_word.mp4",
        expected_words=["oi"],
    )
    metrics = evaluate_decup_against_golden(
        transcript={"text": "oi"},
        golden=golden,
        envelope=edited_envelope,
        edited_duration_sec=0.2,
    )
    assert metrics.lost_words == 0
    assert metrics.residual_silences_gt_600ms == 0


def test_guard_unique_word_recall_clip68_uses_same_clip_remainder() -> None:
    kept = [
        _clip(
            68,
            1.0,
            4.0,
            text=(
                "A curva que compara o desempenho com o tempo gasto, "
                "subiu quase que na vertical."
            ),
            flags=["INTERNAL_RESTART"],
        )
    ]
    dropped = [
        _clip(
            68,
            1.0,
            2.0,
            text="com o tempo gasto",
            flags=["RETAKE_CANDIDATE"],
        )
    ]

    result = guard_unique_word_recall(kept, dropped)

    assert result.dropped_clips == dropped
    assert result.reverted_clips == []
    assert result.review_flags == []


def test_guard_unique_word_recall_reverts_subrange_not_in_remainder() -> None:
    kept = [
        _clip(
            68,
            1.0,
            4.0,
            text=(
                "A curva que compara o desempenho subiu quase que na vertical."
            ),
            flags=["INTERNAL_RESTART"],
        )
    ]
    dropped = [_clip(68, 1.0, 2.0, text="o tempo gasto")]

    result = guard_unique_word_recall(kept, dropped)

    assert result.dropped_clips == []
    assert result.reverted_clip_ids == [68]
    assert result.review_flags[0]["kind"] == "unique_word_recall_guard"


def test_is_cough_or_vocal_noise_clip_criteria_and_duration_guard() -> None:
    short_non_speech = _clip(
        1,
        0.0,
        1.2,
        kind="non_speech_audio",
        text="",
    )
    long_non_speech = _clip(
        2,
        0.0,
        3.4,
        kind="non_speech_audio",
        text="",
    )
    vocal_noise = _clip(3, 0.0, 0.8, text="cof cof pigarro")
    real_short_word = {
        **_clip(4, 0.0, 0.5, text="Sim."),
        "vad_speech_prob": 0.90,
    }
    empty_low_vad = {
        **_clip(5, 0.0, 0.6, text="", flags=["EMPTY_ASR_CHECK"]),
        "vad_speech_prob": 0.40,
    }
    envelope = _envelope(
        1.0,
        [(0.0, 0.75)],
        active_db=-18.0,
        silent_db=-70.0,
        noise_floor_db=-60.0,
    )
    empty_impulsive = {
        **_clip(6, 0.0, 0.8, text="", flags=["EMPTY_ASR_CHECK"]),
        "vad_speech_prob": 0.80,
    }

    assert is_cough_or_vocal_noise_clip(short_non_speech, None) is True
    assert is_cough_or_vocal_noise_clip(long_non_speech, None) is False
    assert is_cough_or_vocal_noise_clip(vocal_noise, None) is True
    assert is_cough_or_vocal_noise_clip(real_short_word, envelope) is False
    assert is_cough_or_vocal_noise_clip(empty_low_vad, envelope) is True
    assert is_cough_or_vocal_noise_clip(empty_impulsive, envelope) is True


def test_excise_unaligned_acoustic_bursts_splits_gap_and_sets_fade() -> None:
    first_word = _word("alfa", 0.50, 0.80)
    second_word = _word("beta", 2.50, 2.80)
    clip = _clip(
        1,
        0.0,
        4.0,
        [first_word, second_word],
        text="alfa beta",
    )
    envelope = _envelope(
        4.0,
        [(0.0, 1.2), (1.5, 4.0)],
        active_db=-20.0,
        silent_db=-70.0,
        noise_floor_db=-60.0,
    )

    pieces = excise_unaligned_acoustic_bursts([clip], envelope)

    assert len(pieces) == 2
    left, right = pieces
    assert [word["text"] for word in left["words"]] == ["alfa"]
    assert [word["text"] for word in right["words"]] == ["beta"]
    assert left["end_sample"] <= _samples(1.2) + BIN_SAMPLES
    assert right["start_sample"] >= _samples(1.5) - BIN_SAMPLES
    assert left["end_sample"] <= int(first_word["start_sample"]) - _samples(0.04) or (
        left["end_sample"] >= int(first_word["end_sample"]) + _samples(0.04)
    )
    assert left.get("force_fade_out") is True
    assert right.get("force_fade_in") is True
    assert int(left.get("fade_out_samples", 0)) >= int(0.015 * SAMPLE_RATE)
    assert int(right.get("fade_in_samples", 0)) >= int(0.015 * SAMPLE_RATE)


def test_excise_unaligned_acoustic_bursts_preserves_short_gap_and_guard() -> None:
    first_word = _word("alfa", 0.50, 0.80)
    second_word = _word("beta", 0.95, 1.25)
    clip = _clip(1, 0.0, 1.6, [first_word, second_word], text="alfa beta")
    envelope = _envelope(
        1.6,
        [(0.0, 0.82), (0.93, 1.6)],
        active_db=-20.0,
        silent_db=-70.0,
        noise_floor_db=-60.0,
    )

    assert excise_unaligned_acoustic_bursts([clip], envelope) == [clip]

    near_word = _word("gama", 1.30, 1.60)
    near_clip = _clip(2, 0.0, 3.0, [near_word], text="gama")
    near_envelope = _envelope(
        3.0,
        [(0.0, 1.30), (1.72, 1.95), (1.99, 3.0)],
        active_db=-15.0,
        silent_db=-70.0,
        noise_floor_db=-60.0,
    )
    pieces = excise_unaligned_acoustic_bursts([near_clip], near_envelope)
    guard = _samples(0.04)
    for piece in pieces:
        assert int(piece["start_sample"]) <= int(near_word["start_sample"]) or (
            int(piece["start_sample"]) >= int(near_word["end_sample"]) + guard
        )
        assert int(piece["end_sample"]) >= int(near_word["end_sample"]) or (
            int(piece["end_sample"]) <= int(near_word["start_sample"]) - guard
        )


def test_detect_phrase_repetitions_exact_filler_paraphrase_and_trim() -> None:
    exact = [
        _clip(
            1,
            0.0,
            2.0,
            text="olha aqui o codigo completo funcionando",
        ),
        _clip(2, 2.0, 2.4, text="hum"),
        _clip(
            3,
            2.4,
            4.4,
            text="olha aqui o codigo completo funcionando agora",
        ),
    ]
    findings = detect_phrase_repetitions(exact)
    assert len(findings) == 1
    finding = findings[0]
    assert finding["left_clip_id"] == 1
    assert finding["right_clip_id"] == 3
    assert finding["keep_clip_id"] == 3
    assert finding["drop_clip_ids"] == [1, 2]
    assert finding["suggested_action"]["drop_clip_ids"] == [1, 2]
    assert finding["suggested_action"]["bypass_unique_word_recall"] is True

    paraphrased = [
        _clip(
            10,
            0.0,
            2.0,
            text="a curva compara desempenho com tempo gasto",
        ),
        _clip(
            11,
            3.0,
            5.0,
            text="a curva compara o desempenho com o tempo gasto",
        ),
    ]
    paraphrase_findings = detect_phrase_repetitions(
        paraphrased,
        min_similarity=0.65,
    )
    assert len(paraphrase_findings) == 1
    assert paraphrase_findings[0]["drop_clip_ids"] == [10]
    assert paraphrase_findings[0]["similarity"] >= 0.65

    trim_clip = _clip(
        20,
        0.0,
        4.0,
        [
            _word(text, index * 0.4, index * 0.4 + 0.3)
            for index, text in enumerate(
                "frase unica completa agora repete o trecho final".split()
            )
        ],
        text="frase unica completa agora repete o trecho final",
    )
    repeated_clip = _clip(
        21,
        5.0,
        7.0,
        [
            _word(text, 5.0 + index * 0.25, 5.0 + index * 0.25 + 0.2)
            for index, text in enumerate(
                "repete o trecho final com continuacao".split()
            )
        ],
        text="repete o trecho final com continuacao",
    )
    trim_findings = detect_phrase_repetitions([trim_clip, repeated_clip])
    assert len(trim_findings) == 1
    trim_action = trim_findings[0]["suggested_action"]
    assert trim_findings[0]["action_type"] == "trim_end"
    assert trim_action["trim_end_before_word_index"] == 4
    assert trim_action["expected_end_before_word"] == "repete"
    assert trim_findings[0]["keep_clip_id"] == 21


def test_detect_phrase_repetitions_excludes_enumeration_and_contrast() -> None:
    enumerated = [
        _clip(1, 0.0, 2.0, text="primeiro voce instala o aplicativo"),
        _clip(2, 3.0, 5.0, text="segundo voce instala o aplicativo"),
    ]
    contrasted = [
        _clip(
            3,
            0.0,
            2.0,
            text="de um lado isso resolve o problema",
        ),
        _clip(
            4,
            3.0,
            5.0,
            text="de outro isso resolve o problema",
        ),
    ]

    assert detect_phrase_repetitions(enumerated) == []
    assert detect_phrase_repetitions(contrasted) == []


def test_guard_unique_word_recall_accepts_drop_reasons_bypass() -> None:
    kept = [_clip(1, 0.0, 2.0, text="frase final completa do take")]
    repeated = _clip(
        2,
        4.0,
        6.0,
        text="palavras exclusivas sem cobertura no take",
    )

    result = guard_unique_word_recall(
        kept,
        [repeated],
        drop_reasons={2: "phrase_repetition"},
    )

    assert result.dropped_clips == [repeated]
    assert result.reverted_clips == []
    assert result.review_flags == []


def test_detect_phrase_repetitions_blocks_destructive_drop_of_unique_content() -> None:
    left = _clip(
        71,
        0.0,
        2.4,
        text="planejamento estrategico sustentavel operacional completo",
    )
    right = _clip(
        72,
        3.0,
        4.0,
        text="planejamento rapido",
    )
    assert detect_phrase_repetitions([left, right]) == []

    partial = _clip(
        73,
        5.0,
        6.5,
        text="alfa bravo charlie delta echo",
    )
    replacement = _clip(
        74,
        7.0,
        8.0,
        text="alfa bravo delta",
    )
    findings = detect_phrase_repetitions([partial, replacement])
    assert all(item["action_type"] != "drop" for item in findings)


def test_detect_phrase_repetitions_trims_only_aborted_suffix_preserving_prefix() -> None:
    left = _clip(
        1,
        0.0,
        3.0,
        [
            _word(token, index * 0.25, index * 0.25 + 0.2)
            for index, token in enumerate(
                "Então, pare e junta tudo isso. Um modelo que enxergue...".split()
            )
        ],
        text="Então, pare e junta tudo isso. Um modelo que enxergue...",
    )
    right = _clip(
        2,
        4.0,
        6.0,
        [
            _word(token, 4.0 + index * 0.25, 4.0 + index * 0.25 + 0.2)
            for index, token in enumerate(
                "O modelo que enxerga a tela completa".split()
            )
        ],
        text="O modelo que enxerga a tela completa",
    )
    findings = detect_phrase_repetitions([left, right])
    assert len(findings) == 1
    finding = findings[0]
    assert finding["action_type"] == "trim_end"
    assert finding["drop_clip_ids"] == []
    action = finding["suggested_action"]
    assert action["expected_end_before_word"] == "Um"
    assert action["trim_end_before_word_index"] == 6
    kept_text = " ".join(
        word["text"] for word in left["words"][: action["trim_end_before_word_index"]]
    )
    assert kept_text == "Então, pare e junta tudo isso."


def test_pure_stutter_clip_requires_three_short_repetitions() -> None:
    repeated = _clip(6, 0.0, 1.0, text="E, E, E, E, E, E...")
    accented = _clip(7, 1.0, 2.0, text="É, é, é, é...")
    single_answer = _clip(8, 2.0, 3.0, text="É.")
    real_stutter = _clip(9, 3.0, 4.0, text="teste, teste, teste.")
    assert is_pure_stutter_clip(repeated) is True
    assert is_pure_stutter_clip(accented) is True
    assert is_pure_stutter_clip(single_answer) is False
    assert is_pure_stutter_clip(real_stutter) is False


def test_split_internal_silences_emits_fade_and_zero_residual_over_600ms() -> None:
    first_word = _word("alfa", 0.40, 0.62)
    second_word = _word("beta", 1.92, 2.12)
    clip = _clip(
        0,
        0.20,
        2.50,
        [first_word, second_word],
        text="alfa beta",
    )
    envelope = _envelope(3.0, [(0.62, 1.92)])

    pieces = split_internal_silences([clip], envelope, [first_word, second_word])
    assert len(pieces) == 2
    min_fade = int(0.015 * SAMPLE_RATE)
    assert pieces[0]["fade_out_samples"] >= min_fade
    assert pieces[1]["fade_in_samples"] >= min_fade
    count, max_ms = _edited_residual_ms(pieces, envelope)
    assert count == 0
    assert max_ms <= 550
