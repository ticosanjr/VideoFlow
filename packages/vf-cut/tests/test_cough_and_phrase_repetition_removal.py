"""Real vf-cut regressions for cough removal and phrase repetition guards."""

from __future__ import annotations

import numpy as np
from vf_core.decup_guards import detect_phrase_repetitions

from vf_cut import asr
from vf_cut.models import SAMPLE_RATE, AtomicClip, CutSegment, MediaInfo, Word
from vf_cut.planner_build import (
    _apply_unaligned_acoustic_burst_guard_cut,
    _auto_apply_safe_actions,
    _build_clip_plan,
)


def _media(*, duration: float = 12.0) -> MediaInfo:
    return MediaInfo(
        path="/tmp/cough_phrase_test.mp4",
        duration_sec=duration,
        width=640,
        height=360,
        fps_num=30,
        fps_den=1,
        sample_rate=SAMPLE_RATE,
        channels=2,
        total_frames=int(duration * 30),
        has_audio=True,
    )


def _words_for(text: str, start_sec: float, *, step: float = 0.30) -> list[Word]:
    words: list[Word] = []
    cursor = start_sec
    for index, token in enumerate(text.split()):
        words.append(
            Word(
                index=index,
                text=token,
                start_sample=int(cursor * SAMPLE_RATE),
                end_sample=int((cursor + step * 0.80) * SAMPLE_RATE),
            )
        )
        cursor += step
    return words


def _clip(
    clip_id: int,
    text: str,
    start_sec: float,
    *,
    duration: float = 2.0,
    flags: list[str] | None = None,
    kind: str = "speech",
    words: list[Word] | None = None,
) -> AtomicClip:
    return AtomicClip(
        clip_id=clip_id,
        kind=kind,
        start_sample=int(start_sec * SAMPLE_RATE),
        end_sample=int((start_sec + duration) * SAMPLE_RATE),
        peak_db=-10.0,
        text=text,
        flags=list(flags or []),
        words=(
            words
            if words is not None
            else _words_for(text, start_sec)
        ),
        vad_speech_prob=0.90,
    )


def _apply_auto(media: MediaInfo, clips: list[AtomicClip], rms: np.ndarray):
    build = _build_clip_plan(media=media, clips=clips, rms_db_10ms=rms)
    return _auto_apply_safe_actions(
        build,
        build_kwargs={
            "media": media,
            "clips": clips,
            "rms_db_10ms": rms,
        },
        base_drop=[],
        base_trims=[],
    )


def _covered_samples(
    segments: list[CutSegment],
    start_sample: int,
    end_sample: int,
) -> int:
    total = 0
    for segment in segments:
        left = max(int(segment.audio_source_in_sample), start_sample)
        right = min(int(segment.audio_source_out_sample), end_sample)
        if right > left:
            total += right - left
    return total


def test_mark_clip_flags_marks_vocal_noise_and_isolated_cough_is_dropped() -> None:
    cough = _clip(1, "cof cof", 0.2, duration=0.6)
    speech = _clip(2, "ola mundo real", 1.5, duration=1.5)
    asr._mark_clip_flags(
        [cough, speech],
        rms_db_10ms=np.full(120, -20.0),
    )
    assert "COUGH_OR_VOCAL_NOISE" in cough.flags
    assert "COUGH_OR_VOCAL_NOISE" not in speech.flags

    media = _media()
    rms = np.full(1200, -20.0)
    build = _build_clip_plan(
        media=media,
        clips=[cough, speech],
        rms_db_10ms=rms,
    )
    assert build.plan.dropped_clip_ids == [1]
    assert _covered_samples(
        build.plan.segments,
        cough.start_sample,
        cough.end_sample,
    ) == 0


def test_cough_between_words_is_excised_without_touching_word_guards() -> None:
    first_word = Word(
        index=0,
        text="alfa",
        start_sample=int(0.50 * SAMPLE_RATE),
        end_sample=int(0.80 * SAMPLE_RATE),
    )
    second_word = Word(
        index=1,
        text="beta",
        start_sample=int(2.50 * SAMPLE_RATE),
        end_sample=int(2.80 * SAMPLE_RATE),
    )
    clip = _clip(
        1,
        "alfa beta",
        0.0,
        duration=4.0,
        words=[first_word, second_word],
    )
    envelope = np.full(1200, -60.0)
    envelope[130:160] = -20.0
    media = _media()
    segment = CutSegment(
        clip_id="c1",
        source_in_frame=0,
        source_out_frame=120,
        timeline_in_frame=0,
        timeline_out_frame=120,
        audio_source_in_sample=0,
        audio_source_out_sample=int(4.0 * SAMPLE_RATE),
        audio_timeline_in_sample=0,
        audio_timeline_out_sample=int(4.0 * SAMPLE_RATE),
        fade_in_samples=0,
        fade_out_samples=0,
        first_word_start_sample=first_word.start_sample,
        last_word_end_sample=second_word.end_sample,
        applied_join_in="hard",
    )

    pieces = _apply_unaligned_acoustic_burst_guard_cut(
        [segment],
        envelope,
        media,
        [clip],
    )

    assert len(pieces) == 2
    left, right = pieces
    assert left.audio_source_out_sample <= int(1.30 * SAMPLE_RATE)
    assert right.audio_source_in_sample >= int(1.60 * SAMPLE_RATE)
    assert left.fade_out_samples >= int(0.015 * SAMPLE_RATE)
    assert right.fade_in_samples >= int(0.015 * SAMPLE_RATE)
    guard = int(0.040 * SAMPLE_RATE)
    for piece in pieces:
        assert not (
            first_word.start_sample - guard
            < piece.audio_source_out_sample
            < first_word.end_sample + guard
        )
        assert not (
            first_word.start_sample - guard
            < piece.audio_source_in_sample
            < first_word.end_sample + guard
        )

    build = _build_clip_plan(
        media=media,
        clips=[clip],
        rms_db_10ms=envelope,
    )
    assert _covered_samples(
        build.plan.segments,
        int(1.30 * SAMPLE_RATE),
        int(1.60 * SAMPLE_RATE),
    ) <= SAMPLE_RATE // 100
    assert _covered_samples(
        build.plan.segments,
        first_word.start_sample,
        first_word.end_sample,
    ) > 0
    assert _covered_samples(
        build.plan.segments,
        second_word.start_sample,
        second_word.end_sample,
    ) > 0


def test_exact_repeated_phrase_and_intermediate_filler_are_removed() -> None:
    media = _media()
    rms = np.full(1200, -20.0)
    left = _clip(
        1,
        "olha aqui o codigo completo funcionando",
        0.2,
        duration=2.4,
    )
    filler = _clip(2, "hum", 2.8, duration=0.4, flags=["FILLER"])
    right = _clip(
        3,
        "olha aqui o codigo completo funcionando agora",
        3.5,
        duration=2.5,
    )

    assert detect_phrase_repetitions([left, filler, right])

    build = _apply_auto(media, [left, filler, right], rms)

    assert 1 in build.plan.dropped_clip_ids
    assert 2 in build.plan.dropped_clip_ids
    assert build.plan.residual_repetitions == []
    assert build.plan.repetition_gate_passed is True
    assert any(segment.clip_id for segment in build.plan.segments)
    assert _covered_samples(
        build.plan.segments,
        left.start_sample,
        left.end_sample,
    ) == 0
    assert _covered_samples(
        build.plan.segments,
        right.start_sample,
        right.end_sample,
    ) > 0


def test_paraphrase_and_autocorrection_drop_take_one_without_guard_revert() -> None:
    media = _media()
    rms = np.full(1200, -20.0)
    left = _clip(
        1,
        "o sistema processa os dados rapidamente errado",
        0.2,
        duration=2.6,
    )
    right = _clip(
        2,
        "o sistema processa os dados rapidamente correto",
        3.4,
        duration=2.6,
    )

    findings = detect_phrase_repetitions([left, right], min_similarity=0.65)
    assert findings
    assert findings[0]["keep_clip_id"] == 2
    assert findings[0]["drop_clip_ids"] == [1]

    build = _apply_auto(media, [left, right], rms)

    assert build.plan.dropped_clip_ids == [1]
    assert build.plan.residual_repetitions == []
    assert build.plan.repetition_gate_passed is True
    assert not any(
        flag.kind == "unique_word_recall_guard"
        for flag in build.plan.review_flags
    )


def test_repeated_phrase_separated_by_cough_and_numbered_lists_preserved() -> None:
    media = _media()
    rms = np.full(1400, -20.0)
    phrase = "explica isso com calma agora"
    left = _clip(1, phrase, 0.2, duration=2.0)
    cough = _clip(2, "cof", 2.3, duration=0.4, words=[])
    right = _clip(3, phrase, 3.0, duration=2.0)

    build = _apply_auto(media, [left, cough, right], rms)

    assert 1 in build.plan.dropped_clip_ids
    assert 2 in build.plan.dropped_clip_ids
    assert 3 not in build.plan.dropped_clip_ids
    assert build.plan.residual_repetitions == []

    first = _clip(10, "primeiro voce instala o aplicativo", 0.2, duration=2.0)
    second = _clip(11, "segundo voce instala o aplicativo", 3.0, duration=2.0)
    assert detect_phrase_repetitions([first, second]) == []
    numbered = _apply_auto(media, [first, second], rms)
    assert numbered.plan.dropped_clip_ids == []
    assert _covered_samples(
        numbered.plan.segments,
        first.start_sample,
        first.end_sample,
    ) > 0
    assert _covered_samples(
        numbered.plan.segments,
        second.start_sample,
        second.end_sample,
    ) > 0


def test_long_non_speech_audio_is_preserved() -> None:
    media = _media()
    rms = np.full(1200, -20.0)
    long_non_speech = _clip(
        1,
        "",
        0.0,
        duration=4.0,
        kind="non_speech_audio",
        flags=["NON_SPEECH_AUDIO"],
        words=[],
    )
    speech = _clip(2, "ola mundo real", 4.6, duration=1.5)

    build = _build_clip_plan(
        media=media,
        clips=[long_non_speech, speech],
        rms_db_10ms=rms,
    )

    assert 1 not in build.plan.dropped_clip_ids
    assert _covered_samples(
        build.plan.segments,
        long_non_speech.start_sample,
        long_non_speech.end_sample,
    ) > int(3.0 * SAMPLE_RATE)
