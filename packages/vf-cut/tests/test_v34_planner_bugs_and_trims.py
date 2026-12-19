from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from vf_cut import models, planner


def _media(duration: float = 10.0) -> models.MediaInfo:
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


def _word(
    index: int,
    text: str,
    start: float,
    end: float,
) -> models.Word:
    return models.Word(
        index=index,
        text=text,
        start_sample=models.seconds_to_samples(start),
        end_sample=models.seconds_to_samples(end),
        probability=0.9,
    )


def _clip(
    clip_id: int,
    start: float,
    end: float,
    *,
    words: list[models.Word] | None = None,
    text: str = "",
) -> models.AtomicClip:
    return models.AtomicClip(
        clip_id=clip_id,
        start_sample=models.seconds_to_samples(start),
        end_sample=models.seconds_to_samples(end),
        text=text or " ".join(word.text for word in words or []),
        words=words or [],
    )


def test_trimmed_edge_is_never_merged_back() -> None:
    left = _clip(1, 1.0, 2.0)
    left.trimmed_right = True
    right = _clip(2, 2.05, 3.0)

    groups = planner._clip_groups(
        [left, right],
        set(),
        min_silence_ms=300,
    )

    assert len(groups) == 2


def test_force_trim_with_overlapping_words_uses_real_min_rms() -> None:
    words = [
        _word(0, "a", 0.0, 0.4),
        _word(1, "b", 0.35, 0.6),
        _word(2, "c", 0.6, 0.9),
    ]
    clip = _clip(0, 0.0, 1.0, words=words)
    rms = np.full(100, -20.0, dtype=np.float64)
    rms[37] = -70.0

    trimmed, applied, reverted = planner._apply_clip_trims(
        [clip],
        [
            models.ClipTrim(
                clip_id=0,
                trim_end_before_word_index=1,
                force=True,
            )
        ],
        rms_db_10ms=rms,
    )

    assert reverted == []
    assert len(applied) == 1
    assert words[0].end_sample < trimmed[0].end_sample
    assert trimmed[0].end_sample <= words[1].end_sample


def test_expected_start_word_mismatch_fails_closed() -> None:
    words = [
        _word(0, "gente", 0.0, 0.2),
        _word(1, "fala", 0.3, 0.5),
    ]
    clip = _clip(0, 0.0, 1.0, words=words)

    with pytest.raises(planner.PlannerError, match="trim_word_mismatch"):
        planner._apply_clip_trims(
            [clip],
            [
                models.ClipTrim(
                    clip_id=0,
                    trim_start_at_word_index=1,
                    expected_start_word="a",
                    force=True,
                )
            ],
            rms_db_10ms=np.full(100, -20.0, dtype=np.float64),
        )


def test_expected_end_word_mismatch_fails_closed() -> None:
    words = [
        _word(0, "gente", 0.0, 0.2),
        _word(1, "fala", 0.3, 0.5),
    ]
    clip = _clip(0, 0.0, 1.0, words=words)

    with pytest.raises(planner.PlannerError, match="trim_word_mismatch"):
        planner._apply_clip_trims(
            [clip],
            [
                models.ClipTrim(
                    clip_id=0,
                    trim_end_before_word_index=1,
                    expected_end_before_word="outra",
                    force=True,
                )
            ],
            rms_db_10ms=np.full(100, -20.0, dtype=np.float64),
        )


def test_padding_does_not_invade_dropped_neighbor() -> None:
    clips = [
        _clip(10, 1.0, 1.5),
        _clip(11, 1.56, 2.0),
        _clip(12, 2.06, 2.5),
    ]
    dropped = {11}
    groups = planner._clip_groups(
        clips,
        dropped,
        min_silence_ms=300,
    )

    intervals = planner._clip_padded_intervals(
        groups,
        media_samples=models.seconds_to_samples(4.0),
        pad_before_ms=60,
        pad_after_ms=110,
        max_pause_ms=60,
        all_clips_ordered=clips,
        dropped_ids=dropped,
    )

    assert intervals[0][1] <= clips[1].start_sample


def test_j_cut_exposes_real_last_word_for_handle_check() -> None:
    words = [
        _word(0, "inicio", 1.1, 1.3),
        _word(1, "fim", 1.7, 1.9),
    ]
    clips = [
        _clip(1, 1.0, 2.0, words=words),
        _clip(
            2,
            3.0,
            4.0,
            words=[_word(0, "outro", 3.1, 3.3)],
        ),
    ]

    plan = planner.build_plan(
        media=_media(6.0),
        clips=clips,
        rms_db_10ms=np.full(600, -20.0, dtype=np.float64),
        cut_mode="j_cut",
        cut_offset_ms=120,
        handle_check=True,
        pad_before_ms=60,
        pad_after_ms=110,
        min_silence_ms=100,
        max_pause_ms=60,
    )

    assert plan.segments[0].last_word_end_sample == models.seconds_to_samples(
        1.9
    )


def test_merge_remove_then_add_trim_upserts_same_clip() -> None:
    words = [
        _word(0, "um", 0.0, 0.2),
        _word(1, "dois", 0.3, 0.5),
        _word(2, "tres", 0.6, 0.8),
        _word(3, "quatro", 0.9, 1.1),
    ]
    clip = _clip(45, 0.0, 1.5, words=words)

    plan = planner.build_plan(
        media=_media(3.0),
        clips=[clip],
        rms_db_10ms=np.full(300, -20.0, dtype=np.float64),
        trim_clips=[
            models.ClipTrim(
                clip_id=45,
                trim_end_before_word_index=3,
            )
        ],
        remove_trim_clip_ids=[45],
        add_trim_clips=[
            models.ClipTrim(
                clip_id=45,
                trim_end_before_word_index=2,
                force=True,
            )
        ],
    )

    assert len(plan.applied_trims) == 1
    assert plan.applied_trims[0].trim_end_before_word_index == 2


def _gate(clips: list[models.AtomicClip]) -> list[models.ResidualRepetition]:
    residuals, _ = planner._clip_gate(
        clips,
        {clip.clip_id for clip in clips},
        set(),
    )
    return residuals


def test_portuguese_number_words_match_digits() -> None:
    left = _clip(
        88,
        0.0,
        5.0,
        text="acordei as 7 da manha fiquei 2 horas e 4 horas",
    )
    right = _clip(
        90,
        5.0,
        10.0,
        text="acordei as sete da manha fiquei duas horas e quatro horas",
    )

    residuals = _gate([left, right])

    assert any(
        set(residual.sentence_ids) == {88, 90}
        and residual.kind
        in {"similar_sentence", "containment_retake"}
        for residual in residuals
    )


def test_aborted_clip_is_blocking() -> None:
    clips = [
        _clip(9, 0.0, 2.0, text="esse envo..."),
        _clip(10, 2.0, 4.0, text="essa evolucao mostra o resultado"),
    ]

    residuals = _gate(clips)

    assert any(
        residual.kind == "aborted_clip"
        and residual.sentence_ids == [9, 10]
        for residual in residuals
    )


def test_short_boundary_bridge_and_final_particle() -> None:
    bridged = [
        _clip(48, 0.0, 5.0, text="o time explica eles criam protocolos"),
        _clip(49, 5.0, 6.0, text="eles"),
        _clip(50, 6.0, 8.0, text="criam protocolos novos"),
    ]
    particle = [
        _clip(84, 12.0, 14.0, text="Quero ver, quero"),
        _clip(85, 14.0, 16.0, text="ver os cenarios"),
    ]

    residuals = _gate(bridged + particle)

    assert any(
        residual.kind == "short_boundary_echo"
        and residual.sentence_ids == [48, 49, 50]
        for residual in residuals
    )
    assert any(
        residual.kind == "short_boundary_echo"
        and residual.sentence_ids == [84, 85]
        for residual in residuals
    )


def test_destructive_trim_triggers_warning() -> None:
    words = [
        _word(index, f"conteudo{index}", index * 0.5, index * 0.5 + 0.2)
        for index in range(12)
    ]
    source = _clip(60, 0.0, 6.0, words=words)
    keeper = _clip(61, 30.0, 35.0, text="outro assunto sem relacao")

    plan = planner.build_plan(
        media=_media(40.0),
        clips=[source, keeper],
        rms_db_10ms=np.full(4000, -20.0, dtype=np.float64),
        trim_clips=[
            models.ClipTrim(
                clip_id=60,
                trim_end_before_word_index=2,
                force=True,
            )
        ],
    )

    assert plan.applied_trims
    assert any(
        warning.clip_id == 60
        for warning in plan.destructive_drop_warnings
    )


def test_broken_continuity_handles_comma_and_ignores_hallucination() -> None:
    previous = _clip(
        74, 0.0, 2.0, text="a corrida armamentista,"
    )
    dropped = _clip(75, 2.0, 4.0, text="clipe removido")
    current = _clip(
        76, 4.0, 6.0, text="e fala que aceitar o acordo"
    )

    plan = planner.build_plan(
        media=_media(8.0),
        clips=[previous, dropped, current],
        rms_db_10ms=np.full(800, -20.0, dtype=np.float64),
        discard_clip_ids=[75],
    )

    assert plan.broken_continuity_warnings

    hallucination = _clip(
        77,
        6.0,
        7.0,
        words=[],
        text="Ahem.",
    )
    hallucination.flags = ["HALLUCINATION"]
    previous = _clip(
        78, 8.0, 10.0, text="a corrida armamentista,"
    )
    clean = _clip(
        80, 10.0, 12.0, text="e fala que aceitar o acordo"
    )

    result = planner._broken_continuity_warnings(
        [previous, hallucination, clean],
        {77},
    )
    assert result == []


def test_gap_visual_cache_avoids_repeated_probe(tmp_path, monkeypatch) -> None:
    plan = planner.build_plan(
        media=_media(120.0),
        clips=[
            _clip(0, 1.0, 2.0, text="primeiro trecho"),
            _clip(1, 80.0, 81.0, text="segundo trecho"),
        ],
        rms_db_10ms=np.full(12000, -80.0, dtype=np.float64),
    )
    assert plan.long_silent_gaps
    gap_count = len(plan.long_silent_gaps)
    calls: list[tuple[float, float]] = []

    def _probe(path, start, end, **kwargs):
        calls.append((start, end))
        return 8.5, "active_visual_broll"

    monkeypatch.setattr(planner, "probe_gap_visual_motion", _probe)

    first = planner._probe_long_silent_gaps(plan, tmp_path)
    assert len(calls) == gap_count
    assert first.long_silent_gaps[0].visual_kind == "active_visual_broll"
    cache_path = tmp_path / "gap_visual_cache.json"
    assert cache_path.is_file()

    second = planner._probe_long_silent_gaps(plan, tmp_path)
    assert len(calls) == gap_count
    assert second.long_silent_gaps[0].visual_motion_score == 8.5

    unchecked = plan.model_copy(
        update={
            "long_silent_gaps": [
                gap.model_copy(
                    update={
                        "visual_kind": "unchecked",
                        "visual_motion_score": None,
                    }
                )
                for gap in plan.long_silent_gaps
            ]
        }
    )
    dry = planner._probe_long_silent_gaps(
        unchecked,
        tmp_path,
        dry_run=True,
    )
    assert len(calls) == gap_count
    assert dry.long_silent_gaps[0].visual_kind == "active_visual_broll"

    cache_path.write_text("{corrompido", encoding="utf-8")
    repaired = planner._probe_long_silent_gaps(plan, tmp_path)
    assert len(calls) == gap_count * 2
    assert repaired.long_silent_gaps[0].visual_kind == "active_visual_broll"


def _write_work(root, clips: list[models.AtomicClip]) -> Path:
    work = root / "work"
    work.mkdir(parents=True, exist_ok=True)
    media = _media(20.0)
    (work / "media.json").write_text(
        media.model_dump_json(indent=2),
        encoding="utf-8",
    )
    payload = {"clips": [clip.model_dump(mode="json") for clip in clips]}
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
        np.full(2000, -20.0, dtype=np.float64),
    )
    return work


def test_auto_retake_is_labeled_in_dropped_diff(tmp_path) -> None:
    first = _clip(0, 1.0, 3.0, text="mesma frase completa com palavras")
    first.retake_group = 7
    keeper = _clip(1, 4.0, 6.0, text="mesma frase completa com palavras")
    keeper.retake_group = 7
    work = _write_work(tmp_path, [first, keeper])

    plan = planner.build_cut_plan(
        work,
        auto_drop_retakes=True,
        inspect_long_gaps=False,
    )

    assert plan.stats.auto_dropped_retakes == 1
    review = (work / "dropped_clips_diff.md").read_text(encoding="utf-8")
    assert "AUTO_RETAKE" in review


def test_hallucination_count_includes_already_discarded_clip(tmp_path) -> None:
    hallucination = _clip(0, 1.0, 2.0, text="Tchau.")
    hallucination.flags = ["HALLUCINATION"]
    keeper = _clip(1, 4.0, 6.0, text="conteudo real do video")
    work = _write_work(tmp_path, [hallucination, keeper])

    plan = planner.build_cut_plan(
        work,
        discard_clip_ids=[0],
        auto_drop_hallucinations=True,
        inspect_long_gaps=False,
    )

    assert plan.stats.auto_dropped_hallucinations == 1
