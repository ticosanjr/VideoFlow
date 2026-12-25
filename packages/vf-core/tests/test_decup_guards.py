from __future__ import annotations

import numpy as np
import pytest

from vf_core.contracts import AudioEnvelope
from vf_core.decup_guards import (
    guard_unique_word_recall,
    split_internal_silences,
)
from vf_core.golden_benchmark import _detect_residual_silences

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
) -> dict[str, object]:
    clip: dict[str, object] = {
        "clip_id": clip_id,
        "kind": kind,
        "start_sample": _samples(start_sec),
        "end_sample": _samples(end_sec),
        "text": text,
        "words": words or [],
    }
    return clip


def _edited_residual_ms(
    clips: list[dict[str, object]],
    envelope: AudioEnvelope,
    *,
    threshold_db: float = -42.0,
) -> tuple[int, int]:
    rms = list(envelope.rms_db_10ms)
    edited: list[float] = []
    for clip in clips:
        start_bin = int(clip["start_sample"]) // BIN_SAMPLES
        end_bin = -(-int(clip["end_sample"]) // BIN_SAMPLES)
        edited.extend(rms[start_bin:end_bin])
    count, max_ms, _missing = _detect_residual_silences(
        edited,
        hop_ms=int(envelope.hop_ms),
        threshold_db=threshold_db,
        max_residual_silence_ms=600,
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
