from __future__ import annotations

from pathlib import Path

import numpy as np

from vf_cut import (
    models,
    planner,
    planner_build,
    planner_cache,
    planner_gates,
    planner_reports,
    planner_trims,
)


def _words_clip(
    clip_id: int,
    text: str,
    *,
    start: float = 0.0,
    end: float | None = None,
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
    if end is None:
        end = start + max(1.0, len(words) * 0.2 + 0.6)
    return models.AtomicClip(
        clip_id=clip_id,
        start_sample=models.seconds_to_samples(start),
        end_sample=models.seconds_to_samples(end),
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


def _tail_clip() -> models.AtomicClip:
    return models.AtomicClip(
        clip_id=1,
        start_sample=0,
        end_sample=models.seconds_to_samples(2.0),
        text="palpiteiro novo",
        words=[
            models.Word(
                index=0,
                text="palpiteiro",
                start_sample=models.seconds_to_samples(0.4),
                end_sample=models.seconds_to_samples(0.8),
            ),
            models.Word(
                index=1,
                text="novo",
                start_sample=models.seconds_to_samples(1.12),
                end_sample=models.seconds_to_samples(1.3),
            ),
        ],
    )


def _pause_rms(
    *,
    valley_sec: float,
    length_sec: float = 2.0,
) -> np.ndarray:
    rms = np.full(int(length_sec * 100), -20.0, dtype=np.float64)
    start = int(round(valley_sec * 100))
    rms[start : start + 6] = -58.0
    return rms


def test_v43_aligned_pause_uses_deep_valley() -> None:
    clip = _tail_clip()
    lower = models.seconds_to_samples(0.8)
    upper = models.seconds_to_samples(1.12)
    rms = _pause_rms(valley_sec=0.98)

    result = planner._tail_protected_cut(
        clip,
        lower,
        lower,
        upper,
        rms,
        None,
        noise_floor_db=-60.0,
        hf_floor_db=-75.0,
        aligned=True,
    )

    assert result >= lower + models.seconds_to_samples(0.05)
    assert result <= upper


def test_v43_aligned_short_pause_uses_deep_valley() -> None:
    clip = _tail_clip()
    lower = models.seconds_to_samples(0.8)
    upper = models.seconds_to_samples(0.9)
    rms = _pause_rms(valley_sec=0.86)

    result = planner._tail_protected_cut(
        clip,
        lower,
        lower,
        upper,
        rms,
        None,
        noise_floor_db=-60.0,
        hf_floor_db=-75.0,
        aligned=True,
    )

    assert result >= lower + models.seconds_to_samples(0.03)
    assert result <= upper


def test_v43_aligned_glued_speech_keeps_floor() -> None:
    clip = _tail_clip()
    lower = models.seconds_to_samples(0.8)
    upper = models.seconds_to_samples(0.81)

    result = planner._tail_protected_cut(
        clip,
        lower - models.seconds_to_samples(0.05),
        lower,
        upper,
        None,
        None,
        noise_floor_db=None,
        hf_floor_db=None,
        aligned=True,
    )

    assert result >= lower


def test_v43_trim_end_clears_aborted_when_clean() -> None:
    clip = models.AtomicClip(
        clip_id=2,
        start_sample=0,
        end_sample=models.seconds_to_samples(2.0),
        text="dos seus arquivos e da sua",
        flags=["ABORTED"],
        words=[
            models.Word(
                index=index,
                text=text,
                start_sample=models.seconds_to_samples(
                    index * 0.25
                ),
                end_sample=models.seconds_to_samples(
                    index * 0.25 + 0.2
                ),
            )
            for index, text in enumerate(
                ["dos", "seus", "arquivos", "e", "da", "sua"]
            )
        ],
    )

    working, applied, reverted, _, _ = (
        planner._apply_clip_trims_ex(
            [clip],
            [
                models.ClipTrim(
                    clip_id=2,
                    trim_end_before_word_index=3,
                    force=True,
                )
            ],
            rms_db_10ms=None,
        )
    )

    assert reverted == []
    assert applied
    assert working[0].text == "dos seus arquivos"
    assert "ABORTED" not in working[0].flags


def test_v43_trim_end_keeps_aborted_on_trailing_preposition() -> None:
    clip = models.AtomicClip(
        clip_id=3,
        start_sample=0,
        end_sample=models.seconds_to_samples(2.0),
        text="dos seus arquivos de agora",
        flags=["ABORTED"],
        words=[
            models.Word(
                index=index,
                text=text,
                start_sample=models.seconds_to_samples(
                    index * 0.25
                ),
                end_sample=models.seconds_to_samples(
                    index * 0.25 + 0.2
                ),
            )
            for index, text in enumerate(
                ["dos", "seus", "arquivos", "de", "agora"]
            )
        ],
    )

    working, applied, _reverted, _, _ = (
        planner._apply_clip_trims_ex(
            [clip],
            [
                models.ClipTrim(
                    clip_id=3,
                    trim_end_before_word_index=4,
                    force=True,
                )
            ],
            rms_db_10ms=None,
        )
    )

    assert applied
    assert working[0].text == "dos seus arquivos de"
    assert "ABORTED" in working[0].flags


def test_v43_trim_end_keeps_aborted_on_ellipsis() -> None:
    clip = models.AtomicClip(
        clip_id=4,
        start_sample=0,
        end_sample=models.seconds_to_samples(2.0),
        text="dos seus arquivos ... e",
        flags=["ABORTED"],
        words=[
            models.Word(
                index=index,
                text=text,
                start_sample=models.seconds_to_samples(
                    index * 0.25
                ),
                end_sample=models.seconds_to_samples(
                    index * 0.25 + 0.2
                ),
            )
            for index, text in enumerate(
                ["dos", "seus", "arquivos", "...", "e"]
            )
        ],
    )

    working, applied, _reverted, _, _ = (
        planner._apply_clip_trims_ex(
            [clip],
            [
                models.ClipTrim(
                    clip_id=4,
                    trim_end_before_word_index=4,
                    force=True,
                )
            ],
            rms_db_10ms=None,
        )
    )

    assert applied
    assert working[0].text.endswith("...")
    assert "ABORTED" in working[0].flags


def test_v43_planner_trims_has_no_planner_import() -> None:
    source = Path(planner_trims.__file__).read_text(encoding="utf-8")

    assert "from .planner" not in source
    assert "from . import planner" not in source
    assert "vf_cut.planner" not in source


def test_v43_planner_reports_and_build_have_no_planner_import() -> None:
    for module in (planner_reports, planner_build):
        source = Path(module.__file__).read_text(encoding="utf-8")

        assert "from .planner import" not in source
        assert "from . import planner" not in source
        assert "vf_cut.planner" not in source


def test_v43_planner_is_compact_orchestrator() -> None:
    source = Path(planner.__file__).read_text(encoding="utf-8")

    assert len(source.splitlines()) <= 650


def test_v43_planner_cache_has_no_planner_import() -> None:
    source = Path(planner_cache.__file__).read_text(encoding="utf-8")

    assert "from .planner import" not in source
    assert "from . import planner" not in source
    assert "vf_cut.planner" not in source


def test_v43_planner_cache_reexports_are_preserved() -> None:
    for name in (
        "shared_cut_cache_dir",
        "shared_cut_cache_ready",
        "hydrate_cut_analysis_cache",
        "mirror_cut_analysis_cache",
        "_atomic_copy_file",
        "_copy_tree_atomic",
        "probe_gap_visual_motion",
        "_plan_verify_passed",
        "_plan_blocking_reasons",
        "_plan_with_gate_fields",
    ):
        assert getattr(planner, name) is getattr(planner_cache, name)


def test_v43_planner_reexports_report_and_build_symbols() -> None:
    assert planner.PlanBuild is planner_reports.PlanBuild
    assert planner.audit_risky_cuts is planner_reports.audit_risky_cuts
    assert planner._render_audit is planner_reports._render_audit
    assert planner._write_outputs is planner_reports._write_outputs
    assert (
        planner._write_clip_review_artifacts
        is planner_reports._write_clip_review_artifacts
    )
    assert planner._write_clip_csv is planner_reports._write_clip_csv
    assert planner._mmss_d is planner_reports._mmss_d
    assert planner._clip_groups is planner_build._clip_groups
    assert (
        planner._clip_padded_intervals
        is planner_build._clip_padded_intervals
    )
    assert planner._build_clip_plan is planner_build._build_clip_plan


def test_v43_planner_reexports_trim_symbols() -> None:
    assert planner.PlannerError is planner_trims.PlannerError
    assert planner._STOPWORDS is planner_trims._STOPWORDS
    assert planner._CONTRAST_NEGATORS is planner_trims._CONTRAST_NEGATORS
    assert planner._clip_text_tokens is planner_trims._clip_text_tokens
    assert planner._tail_protected_cut is planner_trims._tail_protected_cut
    assert (
        planner._tail_protected_boundary
        is planner_trims._tail_protected_boundary
    )
    assert planner._apply_clip_trims is planner_trims._apply_clip_trims
    assert planner._ensure_trim_force is planner_trims._ensure_trim_force
    assert (
        planner._local_window_coverage
        is planner_gates._local_window_coverage
    )


def test_v43_discourse_echo_trim_start_is_exempt() -> None:
    previous = _words_clip(40, "Técnico", start=0.0)
    clip = _words_clip(41, "Técnico, tá? Esses testes", start=2.0)

    warnings = planner._destructive_drop_warnings(
        [previous, clip],
        set(),
        {40, 41},
        set(),
        applied_trims=[
            models.ClipTrim(
                clip_id=41,
                trim_start_at_word_index=2,
            )
        ],
        source_clips=[previous, clip],
    )

    assert not any(
        warning.clip_id == 41
        and "Inversão via trim_start" in warning.note
        for warning in warnings
    )


def test_v43_aborted_vad_split_does_not_trigger() -> None:
    left = _words_clip(
        1,
        "a assinatura do plano de hoje de...",
        start=0.0,
    )
    right = _words_clip(
        2,
        "Quer assinar agora",
        start=left.end_sample / models.SAMPLE_RATE + 0.10,
    )

    residuals = _gate([left, right])

    assert not any(
        residual.kind == "aborted_clip"
        and residual.sentence_ids[0] == 1
        for residual in residuals
    )


def test_v43_aborted_trailing_preposition_still_triggers() -> None:
    left = _words_clip(
        10,
        "e numa entrevista para o podcast Decoded do...",
        start=0.0,
    )
    right = _words_clip(
        11,
        "fala seguinte",
        start=left.end_sample / models.SAMPLE_RATE + 0.30,
    )

    residuals = _gate([left, right])
    item = next(
        residual
        for residual in residuals
        if residual.kind == "aborted_clip"
        and residual.sentence_ids[0] == 10
    )

    assert item.suggested_action.get(
        "trim_end_before_word_index"
    ) == len(left.words) - 1


def test_v43_two_token_boundary_far_from_edge_does_not_block() -> None:
    left = _words_clip(12, "coisas ruins agora", start=0.0)
    right = _words_clip(
        13,
        " ".join(["x"] * 11 + ["coisas", "ruins"]),
        start=2.0,
    )

    residuals = planner._boundary_residuals([left, right], set())

    assert not any(
        residual.kind == "boundary_overlap"
        and residual.sentence_ids == [12, 13]
        for residual in residuals
    )


def test_v43_c18_zero_coverage_blocks() -> None:
    clip = _words_clip(
        18,
        "De uma hora, joga no X e pronto!",
        start=0.0,
    )

    warnings = planner._destructive_drop_warnings(
        [clip],
        {18},
        set(),
        set(),
        source_clips=[clip],
    )

    assert any(
        warning.clip_id == 18
        and "Clipe completo descartado sem cobertura" in warning.note
        for warning in warnings
    )

    confirmed = planner._destructive_drop_warnings(
        [clip],
        {18},
        set(),
        {18},
        source_clips=[clip],
    )

    assert not any(
        warning.clip_id == 18
        and "Clipe completo descartado sem cobertura" in warning.note
        for warning in confirmed
    )


def test_v43_local_coverage_does_not_join_scattered_words() -> None:
    dropped = _words_clip(92, "alfa bravo charlie", start=0.0)
    content = planner._clip_content_tokens(
        planner._clip_text_tokens(dropped.text)
    )
    kept = [
        _words_clip(1, "alfa", start=10.0),
        _words_clip(2, "x", start=20.0),
        _words_clip(3, "bravo", start=30.0),
        _words_clip(4, "y", start=40.0),
        _words_clip(5, "charlie", start=50.0),
    ]

    local = planner._local_window_coverage(
        content,
        kept,
        dropped.start_sample,
        dropped.end_sample,
        max_adjacent=2,
    )
    union = planner._union_window_coverage(
        content,
        kept,
        dropped.start_sample,
        dropped.end_sample,
    )

    assert local < union


def test_v43_long_ellipsis_prefers_trim_tail() -> None:
    clip = _words_clip(
        92,
        "ele entende o treino das sete da manha e vai...",
        start=0.0,
    )

    residuals = planner._aborted_clip_residuals([clip], set())
    item = next(
        residual
        for residual in residuals
        if residual.kind == "aborted_clip"
        and residual.sentence_ids[0] == 92
    )

    assert item.suggested_action.get("prefer_trim_tail") is True
