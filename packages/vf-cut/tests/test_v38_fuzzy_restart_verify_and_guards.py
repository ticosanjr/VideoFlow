from __future__ import annotations

import numpy as np

from vf_cut import asr, models, planner, verify


def _words(text: str) -> list[models.Word]:
    words: list[models.Word] = []
    for index, token in enumerate(text.split()):
        start = index * 0.20
        words.append(
            models.Word(
                index=index,
                text=token,
                start_sample=models.seconds_to_samples(start),
                end_sample=models.seconds_to_samples(start + 0.15),
            )
        )
    return words


def _clip(
    clip_id: int,
    text: str,
    *,
    flags: list[str] | None = None,
) -> models.AtomicClip:
    return models.AtomicClip(
        clip_id=clip_id,
        start_sample=0,
        end_sample=models.seconds_to_samples(6.0),
        text=text,
        words=_words(text),
        flags=(
            flags
            if flags is not None
            else ["INTERNAL_RESTART"]
        ),
    )


def _media() -> models.MediaInfo:
    return models.MediaInfo(
        path="/tmp/source.mp4",
        duration_sec=6.0,
        width=640,
        height=360,
        fps_num=30,
        fps_den=1,
        sample_rate=48000,
        channels=2,
        total_frames=180,
        has_audio=True,
    )


def _gate(clips: list[models.AtomicClip]) -> list[models.ResidualRepetition]:
    residuals, _ = planner._clip_gate(
        clips,
        {clip.clip_id for clip in clips},
        set(),
    )
    return residuals


def _apply_action(
    clip: models.AtomicClip,
    action: dict[str, object],
) -> models.AtomicClip:
    if "excise_ranges" in action:
        trim = models.ClipTrim(
            clip_id=clip.clip_id,
            excise_ranges=[
                models.ClipExcision.model_validate(item)
                for item in action["excise_ranges"]  # type: ignore[union-attr]
            ],
        )
    else:
        trim = models.ClipTrim(
            clip_id=clip.clip_id,
            trim_start_at_word_index=int(
                action["trim_start_at_word_index"]  # type: ignore[arg-type]
            ),
            expected_start_word=str(action["expected_start_word"]),
            force=bool(action.get("force", False)),
        )
    trimmed, applied, reverted, _, _ = planner._apply_clip_trims_ex(
        [clip],
        [trim],
        rms_db_10ms=np.full(600, -20.0, dtype=np.float64),
    )
    assert reverted == []
    assert applied
    return trimmed[0]


def test_asr_detects_restart_with_inserted_stopword() -> None:
    text = (
        "cuidando que ninguém precisasse, "
        "cuidando para ninguém usar"
    )

    assert asr._detect_internal_restart(text)


def test_planner_detects_restart_with_inserted_stopword() -> None:
    text = (
        "cuidando que ninguém precisasse, "
        "cuidando para ninguém usar"
    )

    assert planner._has_internal_restart(text)


def test_planner_excises_left_take_with_inserted_stopword() -> None:
    text = (
        "cuidando que ninguém precisasse, "
        "cuidando para ninguém usar essas ferramentas"
    )
    clip = _clip(81, text)

    residuals = _gate([clip])
    internal = [
        residual
        for residual in residuals
        if residual.kind == "internal_restart"
    ]
    assert len(internal) == 1
    action = internal[0].suggested_action
    assert action is not None
    fixed = _apply_action(clip, action)

    assert "cuidando para ninguém usar" in fixed.text
    assert "precisasse" not in fixed.text
    assert "INTERNAL_RESTART" not in fixed.flags


def test_fuzzy_restart_span_starts_at_left_clause() -> None:
    left = ["cuidando", "que", "ninguem", "precisasse"]
    right = ["cuidando", "para", "ninguem", "usar"]

    span = planner._find_internal_restart_span(left, right)

    assert span is not None
    assert span[0] == 0


def test_fuzzy_restart_does_not_match_unrelated_clause() -> None:
    left = ["cuidando", "para", "que", "ninguem", "precisasse"]
    right = ["outra", "frase", "completamente", "diferente"]

    assert planner._find_internal_restart_span(left, right) is None


def _mapping() -> list[dict[str, object]]:
    return [
        {
            "edit_start_sample": 0,
            "edit_end_sample": 20 * 16000,
            "source_start_sample": 100 * 16000,
            "source_end_sample": 120 * 16000,
            "clip_ids": [1],
        }
    ]


def _heard(text: str) -> list[dict[str, object]]:
    return [
        {"word": token, "start_sec": index * 0.20}
        for index, token in enumerate(text.split())
    ]


def test_edit_sec_maps_back_to_source_sec() -> None:
    assert verify._edit_sec_to_source_sec(_mapping(), 2.0) == 102.0


def test_verify_fuzzy_restart_c81_has_discard_suggestion() -> None:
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

    fuzzy = [
        item
        for item in repetitions
        if item["kind"] == "fuzzy_restart"
    ]
    assert fuzzy
    suggestion = fuzzy[0]["discard_range_suggestion"]
    assert suggestion["reason"] == "verify_heard_repetition"
    assert suggestion["start_sec"] == 100.0
    assert suggestion["end_sec"] > suggestion["start_sec"]


def test_short_retake_c17_c18_is_blocked() -> None:
    left = _clip(17, "Já se inscreve!", flags=[])
    right = _clip(
        18,
        "Já deixa o like, se inscreve no canal",
        flags=[],
    )

    residuals = _gate([left, right])

    assert any(
        residual.kind == "containment_retake"
        and residual.sentence_ids == [17, 18]
        and residual.suggested_action == {"drop_clip_ids": [17]}
        for residual in residuals
    )


def test_short_exact_prefix_without_content_blocks() -> None:
    left = _clip(17, "E aí?", flags=[])
    right = _clip(18, "E aí vamos ver", flags=[])

    residuals = _gate([left, right])

    assert any(
        residual.kind == "containment_retake"
        and residual.sentence_ids == [17, 18]
        and residual.suggested_action == {"drop_clip_ids": [17]}
        for residual in residuals
    )


def test_unique_content_guard_catches_c98() -> None:
    dropped = _clip(
        98,
        "alpha bravo charlie delta echo foxtrot golf hotel india "
        "juliet kilo lima",
        flags=[],
    )
    kept = _clip(
        99,
        "alpha bravo charlie delta echo foxtrot",
        flags=[],
    )

    warnings = planner._destructive_drop_warnings(
        [dropped, kept],
        {98},
        {99},
        set(),
    )

    assert any(
        warning.clip_id == 98
        and "Descarte manual" in warning.note
        and "sem cobertura" in warning.note
        for warning in warnings
    )


def test_exclusive_date_guard_catches_c4() -> None:
    dropped = _clip(
        4,
        "Até o dia 8 de dezembro a Cognition",
        flags=[],
    )
    kept = _clip(5, "a Cognition", flags=[])

    warnings = planner._destructive_drop_warnings(
        [dropped, kept],
        {4},
        {5},
        set(),
    )

    assert any(
        warning.clip_id == 4
        and "dado numérico/data exclusivo" in warning.note
        and "dezembro" in warning.note
        for warning in warnings
    )


def test_zero_and_one_are_not_exclusive_numeric_data() -> None:
    dropped = _clip(4, "1 0", flags=[])
    kept = _clip(5, "outro clipe", flags=[])

    warnings = planner._destructive_drop_warnings(
        [dropped, kept],
        {4},
        {5},
        set(),
    )

    assert not any(warning.clip_id == 4 for warning in warnings)


def test_verify_ngram_restart_has_discard_suggestion() -> None:
    text = "Vamos debater aqui nos comentários vamos debater aqui"
    clip = _clip(1, text, flags=[])

    repetitions = verify._heard_repetitions(
        _heard(text),
        _mapping(),
        [clip],
    )

    ngram = [
        item
        for item in repetitions
        if item["kind"] == "ngram_repeat"
    ]
    assert ngram
    assert "discard_range_suggestion" in ngram[0]
