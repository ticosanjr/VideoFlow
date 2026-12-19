from __future__ import annotations

import json

import numpy as np
import pytest

from vf_cut import models, planner


def _words(text: str) -> list[models.Word]:
    words: list[models.Word] = []
    cursor = 0.0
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
        cursor += 0.20
    return words


def _clip(
    clip_id: int,
    text: str,
    *,
    flags: list[str] | None = None,
    start: float = 0.0,
) -> models.AtomicClip:
    return models.AtomicClip(
        clip_id=clip_id,
        start_sample=models.seconds_to_samples(start),
        end_sample=models.seconds_to_samples(start + 6.0),
        text=text,
        words=_words(text),
        flags=flags or ["INTERNAL_RESTART"],
    )


def _media(duration: float = 6.0) -> models.MediaInfo:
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


def _gate(clips: list[models.AtomicClip]) -> list[models.ResidualRepetition]:
    residuals, _ = planner._clip_gate(
        clips,
        {clip.clip_id for clip in clips},
        set(),
    )
    return residuals


def _internal_action(
    clip: models.AtomicClip,
) -> dict[str, object]:
    residuals = _gate([clip])
    internal = [
        residual
        for residual in residuals
        if residual.kind == "internal_restart"
    ]
    assert len(internal) == 1
    action = internal[0].suggested_action
    assert action is not None
    return action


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


@pytest.mark.parametrize(
    ("clip_id", "text", "kept", "removed"),
    [
        (
            81,
            "cuidando para que ninguém precisasse, "
            "cuidando para ninguém usar essas ferramentas como arma "
            "contra a gente",
            "cuidando para ninguém usar",
            "cuidando para que ninguém precisasse",
        ),
        (
            63,
            "como se você estivesse trabalhando, "
            "como se você estivesse olhando a tela de um colega da sua "
            "equipe",
            "como se você estivesse olhando a tela",
            "trabalhando",
        ),
    ],
)
def test_internal_restart_excises_aborted_left_take(
    clip_id: int,
    text: str,
    kept: str,
    removed: str,
) -> None:
    clip = _clip(clip_id, text)

    action = _internal_action(clip)
    fixed = _apply_action(clip, action)

    assert kept in fixed.text
    assert removed not in fixed.text
    assert "INTERNAL_RESTART" not in fixed.flags


def test_internal_restart_c88_excises_left_abort() -> None:
    clip = _clip(
        88,
        "desenvolvimento de software ou programado, ou programadores",
    )

    action = _internal_action(clip)
    assert "excise_ranges" in action
    excisions = action["excise_ranges"]
    assert isinstance(excisions, list)
    assert excisions[0]["expected_start_word"]
    assert excisions[0]["expected_end_before_word"]
    fixed = _apply_action(clip, action)

    assert fixed.text == (
        "desenvolvimento de software ou programadores"
    )


def test_internal_restart_c89_excises_left_abort() -> None:
    clip = _clip(
        89,
        "indispensável. Vamos debater aqui embaixo, "
        "vamos debater aqui nos comentários",
    )

    action = _internal_action(clip)
    fixed = _apply_action(clip, action)

    assert "vamos debater aqui nos comentários" in fixed.text
    assert "embaixo" not in fixed.text


def test_internal_restart_start_zero_uses_trim_start() -> None:
    clip = _clip(90, "Quando der, Quando der problema")

    action = _internal_action(clip)

    assert "excise_ranges" not in action
    assert action["trim_start_at_word_index"] == 2
    assert action["expected_start_word"] == "Quando"
    fixed = _apply_action(clip, action)
    assert fixed.text == "Quando der problema"


def test_exact_two_word_echo_blocks_even_stopwords() -> None:
    left = _clip(40, "a conversa terminou de um", flags=[])
    right = _clip(41, "De um lado a Anthropic quer regras", flags=[])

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
    assert "expected_end_before_word" in echo.suggested_action


def test_repeated_prefix_with_number_correction_blocks() -> None:
    left = _clip(80, "a gente passou 10 anos", flags=[])
    right = _clip(81, "A gente passou muitos anos", flags=[])

    residuals = _gate([left, right])

    echo = next(
        (
            residual
            for residual in residuals
            if residual.kind == "short_boundary_echo"
            and residual.sentence_ids == [80, 81]
        ),
        None,
    )
    assert echo is not None
    assert echo.suggested_action is not None
    # v2.9: trim_end_before_word_index=0 (echo at the first word)
    # converts to dropping the aborted left take entirely.
    assert echo.suggested_action.get("drop_clip_ids") == [80]
    assert "trim_end_before_word_index" not in echo.suggested_action


def test_repeated_prefix_with_inserted_word_blocks() -> None:
    left = _clip(89, "Vamos debater aqui embaixo, vamos", flags=[])
    right = _clip(90, "debater aqui nos comentários", flags=[])

    residuals = _gate([left, right])

    echo = next(
        (
            residual
            for residual in residuals
            if residual.kind == "short_boundary_echo"
            and residual.sentence_ids == [89, 90]
        ),
        None,
    )
    assert echo is not None
    assert echo.suggested_action is not None
    assert echo.suggested_action.get("clip_id") == 89
    assert "expected_end_before_word" in echo.suggested_action


def test_comma_before_trailing_particle_does_not_overtrim() -> None:
    left = _clip(
        84,
        "agora eu quero saber de você, se",
        flags=[],
    )
    right = _clip(85, "você tivesse um botão", flags=[])

    residuals = _gate([left, right])

    assert not any(
        residual.kind == "short_boundary_echo"
        and residual.sentence_ids == [84, 85]
        for residual in residuals
    )


def test_dangling_article_after_drop_blocks_and_warns() -> None:
    left = _clip(84, "agora eu quero saber o", flags=[], start=0.0)
    dropped = _clip(85, "trecho descartado", flags=[], start=6.0)
    right = _clip(86, "Você acha que funciona", flags=[], start=12.0)

    residuals, _ = planner._clip_gate(
        [left, dropped, right],
        {84, 86},
        set(),
    )
    warnings = planner._broken_continuity_warnings(
        [left, dropped, right],
        {85},
    )

    aborted = next(
        (
            residual
            for residual in residuals
            if residual.kind == "aborted_clip"
            and residual.sentence_ids[0] == 84
        ),
        None,
    )
    assert aborted is not None
    assert aborted.suggested_action is not None
    assert aborted.suggested_action.get("clip_id") == 84
    assert "expected_end_before_word" in aborted.suggested_action
    assert any(
        warning.clip_id == 86
        and warning.previous_kept_clip_id == 84
        for warning in warnings
    )


def test_build_plan_persists_confirm_verify_clip_ids() -> None:
    clip = _clip(81, "cuidando para ninguém usar", flags=[])
    other = _clip(82, "outro trecho mantido", flags=[], start=6.0)

    plan = planner.build_plan(
        media=_media(duration=12.0),
        clips=[clip, other],
        rms_db_10ms=np.full(1200, -20.0, dtype=np.float64),
        confirm_verify_clip_ids=[81],
        add_confirm_verify_clip_ids=[82],
    )

    assert plan.confirm_verify_clip_ids == [81, 82]


def test_merge_preserves_confirm_verify_clip_ids(tmp_path) -> None:
    work = tmp_path / "work"
    work.mkdir()
    clip = _clip(81, "cuidando para ninguém usar", flags=[])
    media = _media()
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
        np.full(600, -20.0, dtype=np.float64),
    )

    first = planner.build_cut_plan(
        work,
        clips=[clip],
        confirm_verify_clip_ids=[81],
        inspect_long_gaps=False,
    )
    second = planner.build_cut_plan(
        work,
        clips=[clip],
        update_mode="merge",
        inspect_long_gaps=False,
    )

    assert first.confirm_verify_clip_ids == [81]
    assert second.confirm_verify_clip_ids == [81]


def test_audit_and_review_show_confirm_verify_ids(tmp_path) -> None:
    clip = _clip(81, "cuidando para ninguém usar", flags=[])
    plan = planner.build_plan(
        media=_media(),
        clips=[clip],
        rms_db_10ms=np.full(600, -20.0, dtype=np.float64),
        confirm_verify_clip_ids=[81],
    )

    audit = planner._render_audit(
        planner.PlanBuild(plan=plan, decisions=[])
    )
    planner._write_clip_review_artifacts(tmp_path, plan, [clip])
    review = (tmp_path / "review_script.md").read_text(encoding="utf-8")

    assert "confirm_verify_clip_ids" in audit
    assert "[81]" in audit
    assert "confirm_verify_clip_ids" in review
    assert "[81]" in review


def test_has_internal_restart_matches_mid_clause_cases() -> None:
    assert planner._has_internal_restart(
        "desenvolvimento de software ou programado, ou programadores"
    )
    assert planner._has_internal_restart(
        "indispensável. Vamos debater aqui embaixo, "
        "vamos debater aqui nos comentários"
    )
    assert not planner._has_internal_restart(
        "começou do zero e é praticamente tudo novo"
    )
