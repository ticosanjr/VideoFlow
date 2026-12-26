"""Fase 5 tests: Golden Set evaluator and offline comparison HTML."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from vf_core import (
    AudioEnvelope,
    DecupComparisonReport,
    DecupEngineMetrics,
    GoldenReferenceSpec,
    build_decup_comparison,
    compute_composite_status,
    derive_baseline_golden,
    evaluate_decup_against_golden,
    golden_from_value,
    normalize_words,
    render_decup_comparison_html,
)
from vf_core.contracts import EditedSentence, EditedTranscript, EditedWord


def _transcript(
    words: list[str],
    *,
    edited_duration: float = 10.0,
    source_end: float | None = None,
    origin: str = "vf_cut",
    source_video: str = "video.mp4",
) -> EditedTranscript:
    duration = max(0.1, float(edited_duration))
    step = duration / max(1, len(words))
    edited_words = [
        EditedWord(
            word=word,
            edited_start_sec=round(index * step, 4),
            edited_end_sec=round((index + 1) * step, 4),
            source_start_sec=round(index * step, 4),
            source_end_sec=round((index + 1) * step, 4),
            clip_id="clip_0",
        )
        for index, word in enumerate(words)
    ]
    span_end = float(source_end if source_end is not None else duration)
    sentence = EditedSentence(
        id=0,
        clip_id="clip_0",
        edited_start_sec=0.0,
        edited_end_sec=duration,
        source_start_sec=0.0,
        source_end_sec=max(duration, span_end),
        text=" ".join(words),
        words=edited_words,
    )
    return EditedTranscript(
        origin=origin,  # type: ignore[arg-type]
        source_video=source_video,
        fps_num=30,
        fps_den=1,
        width=1920,
        height=1080,
        edited_duration_sec=duration,
        sentences=[sentence],
    )


def _envelope(
    values: list[float],
    *,
    noise_floor_db: float = -55.0,
) -> AudioEnvelope:
    return AudioEnvelope(
        schema_version=1,
        sample_rate=16000,
        hop_ms=10,
        noise_floor_db=noise_floor_db,
        rms_db_10ms=list(values),
    )


def _golden(**overrides: Any) -> GoldenReferenceSpec:
    payload: dict[str, Any] = {
        "schema_version": 1,
        "video_name": "video.mp4",
        "expected_words": [
            "um",
            "dois",
            "tres",
            "quatro",
            "cinco",
            "seis",
            "sete",
            "oito",
            "nove",
            "dez",
        ],
        "retake_phrases": [],
        "silence_threshold_db": -42.0,
        "max_residual_silence_ms": 600,
        "max_words_lost_conservative": 0,
        "max_words_lost_aggressive": 2,
    }
    payload.update(overrides)
    return GoldenReferenceSpec.model_validate(payload)


def _winner_engines() -> dict[str, dict[str, Any]]:
    words = ["um", "dois", "tres", "quatro", "cinco", "seis", "sete", "oito", "nove", "dez"]
    cut_transcript = _transcript(words, edited_duration=10.0, source_end=10.0)
    decup_transcript = _transcript(
        words[:-1],
        edited_duration=7.0,
        source_end=7.0,
        origin="vf_decup",
    )
    cut_envelope = _envelope([-60.0] * 70 + [-20.0] * 30)
    decup_envelope = _envelope([-20.0] * 100)
    return {
        "vf_cut": {
            "ok": True,
            "engine": "vf_cut",
            "edited_duration_sec": 10.0,
            "source_duration_sec": 10.0,
            "clip_count": 1,
            "words_kept": 10,
            "elapsed_sec": 1.2,
            "kdenlive_valid": True,
            "kdenlive_path": "cut/video_vf_cut_final.kdenlive",
            "transcript": cut_transcript,
            "envelope": cut_envelope,
        },
        "vf_decup": {
            "ok": True,
            "engine": "vf_decup",
            "edited_duration_sec": 7.0,
            "source_duration_sec": 10.0,
            "clip_count": 1,
            "words_kept": 9,
            "elapsed_sec": 0.8,
            "kdenlive_valid": True,
            "kdenlive_path": "decup/video_vf_decup_final.kdenlive",
            "transcript": decup_transcript,
            "envelope": decup_envelope,
        },
    }


def test_normalize_words_nfkd_lowercase_and_punctuation() -> None:
    assert normalize_words("Olá, MUNDO! Ação — 2026.") == [
        "ola",
        "mundo",
        "acao",
        "2026",
    ]
    assert normalize_words(["Árvore", "café"]) == ["arvore", "cafe"]
    assert normalize_words("Bate -papo hoje") == normalize_words(
        "bate-papo, hoje!"
    )


def test_golden_reference_ignores_removed_retakes_and_normalizes_tokens() -> None:
    raw_reference = {
        "clips": [
            {
                "kind": "speech",
                "text": "Bate -papo, ação final",
                "words": [
                    {"word": "Bate"},
                    {"word": "-papo,"},
                    {"word": "ação"},
                    {"word": "final"},
                ],
            },
            {
                "kind": "speech",
                "text": "retake descartado",
                "flags": ["ABORTED"],
                "words": [{"word": "retake"}, {"word": "descartado"}],
            },
            {
                "kind": "speech",
                "text": "alucinacao",
                "flags": ["HALLUCINATION"],
            },
            {
                "kind": "speech",
                "text": "dropado",
                "words": [{"word": "dropado", "flags": ["dropped"]}],
            },
            {
                "kind": "speech",
                "text": "versao antiga",
                "retake_group": 0,
                "words": [{"word": "versao"}, {"word": "antiga"}],
            },
            {
                "kind": "speech",
                "text": "versao nova",
                "retake_group": 0,
                "words": [{"word": "versao"}, {"word": "nova"}],
            },
        ]
    }
    baseline = derive_baseline_golden(
        reference_transcript=raw_reference,
        video_name="video.mp4",
    )
    assert baseline.expected_words == [
        "bate",
        "papo",
        "acao",
        "final",
        "versao",
        "nova",
    ]
    golden = baseline.model_copy(
        update={
            "max_words_lost_conservative": 0,
            "max_words_lost_aggressive": 0,
        }
    )
    clean = evaluate_decup_against_golden(
        _transcript(
            ["BATE", "papo!", "Ação", "final", "versão", "nova"],
            edited_duration=6.0,
        ),
        golden=golden,
        envelope=_envelope([-20.0] * 50),
        profile="balanced",
    )
    assert clean.lost_words == 0
    assert clean.words_lost_samples == []
    assert clean.passed is True

    lost_substantive = evaluate_decup_against_golden(
        _transcript(
            ["BATE", "papo!", "final", "versao", "nova"],
            edited_duration=5.0,
        ),
        golden=golden,
        envelope=_envelope([-20.0] * 50),
        profile="balanced",
    )
    assert lost_substantive.lost_words == 1
    assert lost_substantive.words_lost_samples == ["acao"]
    assert lost_substantive.passed is False

    retake_golden = GoldenReferenceSpec(
        video_name="video.mp4",
        expected_words=["ola", "mundo", "teste"],
        retake_phrases=["teste"],
        max_words_lost_conservative=0,
        max_words_lost_aggressive=0,
    )
    retake_metrics = evaluate_decup_against_golden(
        _transcript(["ola", "mundo"], edited_duration=2.0),
        golden=retake_golden,
        envelope=_envelope([-20.0] * 50),
        profile="balanced",
    )
    assert retake_metrics.lost_words == 0
    assert retake_metrics.words_lost_samples == []


def test_golden_ignores_covered_retake_paraphrase_terms_within_20s() -> None:
    golden = GoldenReferenceSpec(
        video_name="video.mp4",
        expected_words=[
            "metodologia",
            "moderna",
            "resultado",
            "final",
        ],
        max_words_lost_conservative=0,
        max_words_lost_aggressive=0,
    )
    covered = evaluate_decup_against_golden(
        _transcript(
            ["metodologias", "modernas", "resultado", "final"],
            edited_duration=8.0,
        ),
        golden=golden,
        envelope=_envelope([-20.0] * 50),
        profile="balanced",
    )
    assert covered.lost_words == 0
    assert covered.words_lost_samples == []
    assert covered.passed is True

    unique_lost = evaluate_decup_against_golden(
        _transcript(
            ["metodologias", "final"],
            edited_duration=4.0,
        ),
        golden=GoldenReferenceSpec(
            video_name="video.mp4",
            expected_words=[
                "metodologia",
                "palavraexclusiva",
                "final",
            ],
            max_words_lost_conservative=0,
            max_words_lost_aggressive=0,
        ),
        envelope=_envelope([-20.0] * 50),
        profile="balanced",
    )
    assert unique_lost.lost_words == 1
    assert unique_lost.words_lost_samples == ["palavraexclusiva"]
    assert "lost_words=1" in unique_lost.failure_reasons
    assert unique_lost.passed is False


def test_golden_paraphrase_coverage_respects_20s_window() -> None:
    def _timed_transcript(times: list[tuple[str, float, float]]) -> EditedTranscript:
        words = [
            EditedWord(
                word=word,
                edited_start_sec=start,
                edited_end_sec=end,
                source_start_sec=start,
                source_end_sec=end,
                clip_id="clip_0",
            )
            for word, start, end in times
        ]
        return EditedTranscript(
            origin="vf_cut",
            source_video="video.mp4",
            fps_num=30,
            fps_den=1,
            width=1920,
            height=1080,
            edited_duration_sec=max(end for _word, _start, end in times),
            sentences=[
                EditedSentence(
                    id=0,
                    clip_id="clip_0",
                    edited_start_sec=0.0,
                    edited_end_sec=max(
                        end for _word, _start, end in times
                    ),
                    source_start_sec=0.0,
                    source_end_sec=max(
                        end for _word, _start, end in times
                    ),
                    text=" ".join(word for word, _start, _end in times),
                    words=words,
                )
            ],
        )

    golden = GoldenReferenceSpec(
        video_name="video.mp4",
        expected_words=["analises", "final"],
        max_words_lost_conservative=0,
        max_words_lost_aggressive=0,
    )
    nearby = evaluate_decup_against_golden(
        _timed_transcript([("analise", 1.0, 2.0), ("final", 5.0, 6.0)]),
        golden=golden,
        envelope=_envelope([-20.0] * 50),
        profile="balanced",
    )
    assert nearby.lost_words == 0
    assert nearby.passed is True

    distant = evaluate_decup_against_golden(
        _timed_transcript([("analise", 1.0, 2.0), ("final", 51.0, 52.0)]),
        golden=golden,
        envelope=_envelope([-20.0] * 50),
        profile="balanced",
    )
    assert distant.lost_words == 1
    assert distant.words_lost_samples == ["analises"]
    assert distant.passed is False


def test_golden_residual_silence_threshold_matches_noise_floor_gate() -> None:
    transcript = _transcript(["ola"], edited_duration=0.61)
    golden = GoldenReferenceSpec(
        video_name="video.mp4",
        expected_words=["ola"],
        silence_threshold_db=-42.0,
        max_residual_silence_ms=600,
        max_words_lost_conservative=0,
        max_words_lost_aggressive=0,
    )
    quiet_floor = evaluate_decup_against_golden(
        transcript,
        golden=golden,
        envelope=_envelope(
            [-45.0] * 61 + [-20.0] * 10,
            noise_floor_db=-55.0,
        ),
        profile="balanced",
    )
    assert quiet_floor.residual_silences_gt_600ms == 1
    assert quiet_floor.max_residual_silence_ms == 610

    noisy_floor = evaluate_decup_against_golden(
        transcript,
        golden=golden,
        envelope=_envelope(
            [-36.0] * 61 + [-20.0] * 10,
            noise_floor_db=-40.0,
        ),
        profile="balanced",
    )
    assert noisy_floor.residual_silences_gt_600ms == 1
    assert noisy_floor.max_residual_silence_ms == 610

    stale_stricter_threshold = evaluate_decup_against_golden(
        transcript,
        golden=golden.model_copy(update={"silence_threshold_db": -35.0}),
        envelope=_envelope(
            [-38.0] * 61 + [-20.0] * 10,
            noise_floor_db=-55.0,
        ),
        profile="balanced",
    )
    assert stale_stricter_threshold.residual_silences_gt_600ms == 0
    assert stale_stricter_threshold.max_residual_silence_ms == 0

    exact_six_hundred = evaluate_decup_against_golden(
        transcript,
        golden=golden,
        envelope=_envelope(
            [-60.0] * 60 + [-20.0] * 10,
            noise_floor_db=-55.0,
        ),
        profile="balanced",
    )
    assert exact_six_hundred.residual_silences_gt_600ms == 0
    assert exact_six_hundred.max_residual_silence_ms == 600


def test_evaluate_word_loss_recall_retakes_and_golden_bounds() -> None:
    transcript = _transcript(["Olá", "mundo", "teste"], edited_duration=6.0)
    golden = GoldenReferenceSpec(
        video_name="video.mp4",
        expected_words=["Olá", "mundo!", "teste", "final"],
        retake_phrases=["teste"],
        max_words_lost_conservative=0,
        max_words_lost_aggressive=2,
    )
    metrics = evaluate_decup_against_golden(
        transcript=transcript,
        golden=golden,
        envelope=_envelope([-20.0] * 50),
        profile="aggressive",
        engine="vf_decup",
        source_duration_sec=10.0,
        kdenlive_valid=True,
        kdenlive_path="/tmp/out/video_vf_decup_final.kdenlive",
    )
    assert metrics.words_lost_count == 1
    assert metrics.words_lost_samples == ["final"]
    assert metrics.lost_word_samples == ["final"]
    assert metrics.word_recall_pct == 75.0
    assert metrics.retakes_remaining_count == 1
    assert metrics.word_recall_pct == 75.0
    assert metrics.edited_duration_sec == 6.0
    assert metrics.removed_sec == 4.0
    assert metrics.compression_pct == 40.0
    assert metrics.words_kept == 3
    assert metrics.clip_count == 1
    assert metrics.kdenlive_valid is True
    assert metrics.kdenlive_path.endswith("video_vf_decup_final.kdenlive")
    assert metrics.passed is False  # retake still present

    strict = evaluate_decup_against_golden(
        transcript,
        golden,
        _envelope([-20.0] * 50),
        profile="conservative",
        engine="vf_cut",
    )
    assert strict.words_lost_count == 1
    assert strict.word_recall_pct == 75.0
    assert strict.passed is False


def test_evaluate_exact_residual_silences_and_empty_envelope_warning() -> None:
    transcript = _transcript(["a", "b"], edited_duration=2.0)
    golden = GoldenReferenceSpec(
        video_name="video.mp4",
        expected_words=["a", "b"],
        silence_threshold_db=-42.0,
        max_residual_silence_ms=600,
    )
    envelope = _envelope(
        [-60.0] * 70 + [-20.0] * 10 + [-60.0] * 50 + [-20.0] * 20
    )
    metrics = evaluate_decup_against_golden(
        transcript,
        envelope=envelope,
        golden=golden,
        profile="balanced",
    )
    assert metrics.residual_silences_gt_600ms == 1
    assert metrics.residual_silences_above_gate == 1
    assert metrics.silence_gate_threshold_ms == 600
    assert metrics.silence_gate_passed is False
    assert metrics.max_residual_silence_ms == 700
    assert metrics.warnings == []
    assert metrics.passed is False
    assert metrics.thresholds_used == {
        "profile": "balanced",
        "reference_mode": "golden_file",
        "max_words_lost": 1,
        "max_silence_ms": 600,
        "effective_silence_gate_ms": 600,
        "recipe_strict_silence_ms": 600,
        "silence_threshold_db": -42.0,
    }

    exact_sixty = _envelope([-60.0] * 60 + [-20.0] * 10)
    exact_metrics = evaluate_decup_against_golden(
        transcript,
        golden=golden,
        envelope=exact_sixty,
        profile="balanced",
    )
    assert exact_metrics.residual_silences_gt_600ms == 0
    assert exact_metrics.residual_silences_above_gate == 1
    assert exact_metrics.silence_gate_threshold_ms == 600
    assert exact_metrics.silence_gate_passed is False
    assert exact_metrics.max_residual_silence_ms == 600
    assert exact_metrics.passed is False

    empty = evaluate_decup_against_golden(
        transcript,
        golden=golden,
        envelope=_envelope([]),
        profile="balanced",
    )
    assert empty.residual_silences_gt_600ms == 0
    assert empty.max_residual_silence_ms == 0
    assert "envelope_missing" in empty.warnings
    missing = evaluate_decup_against_golden(
        transcript,
        golden=golden,
        envelope=None,
        profile="balanced",
    )
    assert missing.residual_silences_gt_600ms == 0
    assert "envelope_missing" in missing.warnings


def test_profile_changes_suggested_winner_between_conservative_and_aggressive() -> None:
    engines = _winner_engines()
    golden = _golden()
    conservative = build_decup_comparison(
        engines=engines,
        golden=golden,
        profile="conservative",
        video_name="video.mp4",
    )
    aggressive = build_decup_comparison(
        engines=engines,
        golden=golden,
        profile="aggressive",
        video_name="video.mp4",
    )
    assert conservative.winner == "vf_cut"
    assert aggressive.winner == "vf_decup"
    assert conservative.golden_mode == "explicit_golden"
    assert conservative.engines["vf_cut"].score_total > (
        conservative.engines["vf_decup"].score_total
    )
    assert aggressive.engines["vf_decup"].score_total > (
        aggressive.engines["vf_cut"].score_total
    )
    assert aggressive.engines["vf_decup"].passed is True
    assert conservative.comparison["score_total"]["vf_cut"] > (
        conservative.comparison["score_total"]["vf_decup"]
    )
    assert conservative.word_diff_total >= 1
    diff_pairs = {
        (entry["word"], entry["present_in"], entry["absent_in"])
        for entry in conservative.word_diff
    }
    assert ("dez", "vf_cut", "vf_decup") in diff_pairs


def test_derive_baseline_golden_and_auto_baseline_mode(tmp_path: Path) -> None:
    cut_transcript = _transcript(["Olá", "mundo", "Olá"], edited_duration=3.0)
    decup_transcript = _transcript(
        ["mundo", "teste"],
        edited_duration=2.0,
        origin="vf_decup",
    )
    envelope = _envelope([-20.0] * 30, noise_floor_db=-55.0)
    baseline = derive_baseline_golden(
        [cut_transcript, decup_transcript],
        video_name="video.mp4",
        envelope=envelope,
    )
    assert baseline.video_name == "video.mp4"
    assert baseline.expected_words == ["ola", "mundo", "teste"]
    assert baseline.silence_threshold_db == -49.0

    engines = {
        "vf_cut": {
            "ok": True,
            "transcript": cut_transcript,
            "envelope": envelope,
            "edited_duration_sec": 3.0,
            "kdenlive_valid": True,
        },
        "vf_decup": {
            "ok": True,
            "transcript": decup_transcript,
            "envelope": envelope,
            "edited_duration_sec": 2.0,
            "kdenlive_valid": True,
        },
    }
    report = build_decup_comparison(
        engines=engines,
        profile="balanced",
        video_name="video.mp4",
        source_duration_sec=3.0,
    )
    assert report.golden_mode == "auto_baseline"
    assert report.golden is not None
    assert set(report.golden.expected_words) == {"ola", "mundo", "teste"}
    assert "auto_baseline" in render_decup_comparison_html(
        report,
        tmp_path / "auto.html",
    ).read_text(encoding="utf-8")


def test_render_html_escapes_dynamic_text_and_contains_required_sections(
    tmp_path: Path,
) -> None:
    report = build_decup_comparison(
        engines=_winner_engines(),
        golden=_golden(),
        profile="conservative",
        video_name='<script>alert("x")</script>',
    )
    report = report.model_copy(
        update={
            "winner": "vf_cut",
            "word_diff": [
                {
                    "word": "<img src=x onerror=alert(1)>",
                    "present_in": "vf_cut",
                    "absent_in": "vf_decup",
                }
            ],
            "word_diff_total": 1,
        }
    )
    html_path = render_decup_comparison_html(
        report,
        tmp_path / "decup_comparison.html",
    )
    content = html_path.read_text(encoding="utf-8")
    assert html_path.is_file()
    assert "<script>" not in content.lower()
    assert "&lt;script&gt;alert(&quot;x&quot;)&lt;/script&gt;" in content
    assert "&lt;img src=x onerror=alert(1)&gt;" in content
    assert "vf-cut" in content
    assert "vf-decup" in content
    assert "explicit_golden" in content
    assert "conservative" in content
    assert "vf_cut_final.kdenlive" in content
    assert "vf_decup_final.kdenlive" in content
    assert 'href="cut/video_vf_cut_final.kdenlive"' in content
    assert 'href="decup/video_vf_decup_final.kdenlive"' in content
    assert "<svg" in content
    assert "timeline-kept" in content
    assert "comparison-table" in content
    assert "diff-table" in content
    assert "metric-pass" in content
    assert "metric-fail" in content
    assert "http://" not in content
    assert "https://" not in content
    assert "cdn" not in content.lower()

    directory_target = render_decup_comparison_html(
        report,
        output_dir=tmp_path,
        output_name="dir_report.html",
    )
    assert directory_target == (tmp_path / "dir_report.html").resolve()
    assert directory_target.is_file()


def test_failed_engine_still_renders_html_with_error_code(tmp_path: Path) -> None:
    engines = _winner_engines()
    engines["vf_decup"] = {
        "ok": False,
        "engine": "vf_decup",
        "error_code": "decup_worker_failed",
        "message": "worker crashed",
        "kdenlive_valid": False,
    }
    report = build_decup_comparison(
        engines=engines,
        golden=_golden(),
        profile="balanced",
        video_name="video.mp4",
    )
    failed = report.engines["vf_decup"]
    assert failed.ok is False
    assert failed.error_code == "decup_worker_failed"
    assert failed.passed is False
    assert failed.score_total == 0.0
    assert report.winner == "vf_cut"
    html_path = render_decup_comparison_html(
        report,
        tmp_path / "failed.html",
    )
    content = html_path.read_text(encoding="utf-8")
    assert "FAILED" in content
    assert "decup_worker_failed" in content
    assert "worker crashed" not in content or "decup_worker_failed" in content


def test_build_comparison_preserves_execution_notes_banner(tmp_path: Path) -> None:
    engines = _winner_engines()
    engines["vf_cut"]["execution_mode"] = "native"
    engines["vf_decup"]["execution_mode"] = (
        "seeded_fallback_aligner_unavailable"
    )
    report = build_decup_comparison(
        engines=engines,
        golden=_golden(),
        profile="balanced",
        video_name="video.mp4",
    )
    assert report.execution_notes == {
        "vf_cut": "native",
        "vf_decup": "seeded_fallback_aligner_unavailable",
    }
    html_path = render_decup_comparison_html(
        report,
        tmp_path / "execution_notes.html",
    )
    content = html_path.read_text(encoding="utf-8")
    assert "execution-notes warning" in content
    assert "Aviso de execução" in content
    assert "seeded_fallback_aligner_unavailable" in content


def test_golden_from_json_and_models_are_strict(tmp_path: Path) -> None:
    golden_path = tmp_path / "golden_reference.json"
    payload = _golden().model_dump(mode="json")
    golden_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    loaded = golden_from_value(golden_path)
    assert loaded == _golden()
    report = build_decup_comparison(
        engines=_winner_engines(),
        golden_json=golden_path,
        profile="conservative",
    )
    assert report.golden_mode == "explicit_golden"
    assert report.golden == _golden()

    with pytest.raises(ValidationError):
        GoldenReferenceSpec.model_validate(
            {**payload, "extra_field": True}
        )
    with pytest.raises(ValidationError):
        DecupEngineMetrics.model_validate(
            {
                "engine": "invalid",
                "profile": "balanced",
            }
        )
    metrics = DecupEngineMetrics(
        engine="vf_cut",
        profile="balanced",
        kdenlive_valid=True,
    )
    report = DecupComparisonReport(
        profile="balanced",
        golden=loaded,
        engines={"vf_cut": metrics},
        winner="vf_cut",
    )
    assert report.golden_reference == loaded
    assert report.vf_cut == metrics
    assert report.winner_suggested == "vf_cut"


def test_failure_reasons_and_alias_metrics_for_silence_and_lost_words() -> None:
    transcript = _transcript(["Olá", "mundo"], edited_duration=4.0)
    golden = GoldenReferenceSpec(
        video_name="video.mp4",
        expected_words=["Olá", "mundo", "teste", "final"],
        silence_threshold_db=-42.0,
        max_residual_silence_ms=600,
        max_words_lost_conservative=0,
        max_words_lost_aggressive=2,
    )
    envelope = _envelope(
        [-60.0] * 70 + [-20.0] * 20 + [-60.0] * 70 + [-20.0] * 20
    )
    metrics = evaluate_decup_against_golden(
        transcript,
        golden=golden,
        envelope=envelope,
        profile="conservative",
        engine="vf_cut",
        kdenlive_valid=True,
        reference_mode="auto_baseline",
    )
    assert metrics.passed is True
    assert metrics.lost_words == 2
    assert metrics.words_lost_count == 2
    assert metrics.residual_silences_gt_600ms == 2
    assert metrics.residual_silences_above_gate == 0
    assert metrics.silence_gate_threshold_ms == 850
    assert metrics.silence_gate_passed is True
    assert metrics.max_silence_ms == 700
    assert metrics.max_residual_silence_ms == 700
    assert metrics.reference_mode == "auto_baseline"
    assert metrics.thresholds_used["reference_mode"] == "auto_baseline"
    assert metrics.thresholds_used["max_silence_ms"] == 850
    assert metrics.failure_reasons == []
    strict_golden = evaluate_decup_against_golden(
        transcript,
        golden=golden,
        envelope=envelope,
        profile="conservative",
        engine="vf_cut",
        kdenlive_valid=True,
        reference_mode="golden_file",
    )
    assert strict_golden.residual_silences_gt_600ms == 2
    assert strict_golden.residual_silences_above_gate == 2
    assert strict_golden.silence_gate_threshold_ms == 600
    assert strict_golden.thresholds_used["reference_mode"] == "golden_file"
    assert strict_golden.failure_reasons == [
        "lost_words=2",
        "residual_silences_gt_600ms=2",
        "max_silence_ms=700",
    ]

    passing = evaluate_decup_against_golden(
        _transcript(["Olá", "mundo", "teste", "final"], edited_duration=4.0),
        golden=golden,
        envelope=_envelope([-20.0] * 100),
        profile="conservative",
        engine="vf_cut",
        kdenlive_valid=True,
    )
    assert passing.passed is True
    assert passing.failure_reasons == []
    assert passing.lost_words == 0
    assert passing.max_silence_ms == 0


def test_auto_baseline_natural_pause_and_discarded_retakes() -> None:
    transcript = _transcript(["ola", "mundo"], edited_duration=2.0)
    golden = _golden(
        expected_words=["ola", "mundo"],
        max_residual_silence_ms=600,
    )
    natural_pause = _envelope([-60.0] * 75 + [-20.0] * 10)
    auto_metrics = evaluate_decup_against_golden(
        transcript,
        golden=golden,
        envelope=natural_pause,
        profile="balanced",
        kdenlive_valid=True,
        reference_mode="auto_baseline",
    )
    assert auto_metrics.residual_silences_gt_600ms == 1
    assert auto_metrics.residual_silences_above_gate == 0
    assert auto_metrics.silence_gate_threshold_ms == 850
    assert auto_metrics.silence_gate_passed is True
    assert auto_metrics.max_residual_silence_ms == 750
    assert auto_metrics.passed is True
    strict_metrics = evaluate_decup_against_golden(
        transcript,
        golden=golden,
        envelope=natural_pause,
        profile="balanced",
        kdenlive_valid=True,
        reference_mode="golden_file",
    )
    assert strict_metrics.residual_silences_gt_600ms == 1
    assert strict_metrics.residual_silences_above_gate == 1
    assert strict_metrics.silence_gate_threshold_ms == 600
    assert strict_metrics.max_residual_silence_ms == 750
    assert strict_metrics.passed is False
    exact_850 = _envelope([-60.0] * 85 + [-20.0] * 10)
    exact_auto = evaluate_decup_against_golden(
        transcript,
        golden=golden,
        envelope=exact_850,
        profile="balanced",
        kdenlive_valid=True,
        reference_mode="auto_baseline",
    )
    assert exact_auto.residual_silences_gt_600ms == 1
    assert exact_auto.residual_silences_above_gate == 0
    assert exact_auto.silence_gate_threshold_ms == 850
    assert exact_auto.silence_gate_passed is True
    assert exact_auto.max_residual_silence_ms == 850
    assert exact_auto.passed is True
    long_pause = _envelope([-60.0] * 86 + [-20.0] * 10)
    long_auto = evaluate_decup_against_golden(
        transcript,
        golden=golden,
        envelope=long_pause,
        profile="balanced",
        kdenlive_valid=True,
        reference_mode="auto_baseline",
    )
    assert long_auto.residual_silences_gt_600ms == 1
    assert long_auto.residual_silences_above_gate == 1
    assert long_auto.silence_gate_passed is False
    assert long_auto.passed is False

    raw_transcript = {
        "clips": [
            {
                "kind": "speech",
                "flags": ["ABORTED", "RETAKE_CANDIDATE"],
                "text": "erro repetido",
                "words": [{"word": "erro"}, {"word": "repetido"}],
            },
            {
                "kind": "speech",
                "retake_group": 0,
                "text": "rascunho antigo",
                "words": [{"word": "rascunho"}, {"word": "antigo"}],
            },
            {
                "kind": "speech",
                "retake_group": 0,
                "flags": ["RETAKE_CANDIDATE"],
                "text": "texto final",
                "words": [{"word": "texto"}, {"word": "final"}],
            },
            {
                "kind": "speech",
                "dropped": True,
                "drop_reason": "retake",
                "text": "take descartado",
                "words": [{"word": "take"}, {"word": "descartado"}],
            },
        ]
    }
    baseline = derive_baseline_golden(
        raw_transcript,
        video_name="video.mp4",
    )
    assert baseline.expected_words == ["texto", "final"]
    single_retake = derive_baseline_golden(
        {
            "clips": [
                {
                    "kind": "speech",
                    "flags": ["RETAKE_CANDIDATE"],
                    "text": "take antigo",
                },
                {
                    "kind": "speech",
                    "text": "take final",
                },
            ]
        },
        video_name="video.mp4",
    )
    assert single_retake.expected_words == ["take", "final"]
    metrics = evaluate_decup_against_golden(
        _transcript(["texto", "final"], edited_duration=2.0),
        golden=baseline,
        envelope=_envelope([-20.0] * 100),
        profile="balanced",
        kdenlive_valid=True,
        reference_mode="auto_baseline",
    )
    assert metrics.lost_words == 0
    assert metrics.passed is True


def test_auto_baseline_and_golden_file_persist_reference_json(tmp_path: Path) -> None:
    auto_dir = tmp_path / "auto_out"
    auto_report = build_decup_comparison(
        engines=_winner_engines(),
        profile="balanced",
        video_name="video.mp4",
        source_duration_sec=10.0,
        output_dir=auto_dir,
    )
    auto_golden_path = auto_dir / "golden_reference.json"
    assert auto_report.golden_mode == "auto_baseline"
    assert auto_report.reference_mode == "auto_baseline"
    assert auto_report.golden_reference_path == str(auto_golden_path.resolve())
    assert auto_golden_path.is_file()
    persisted_auto = golden_from_value(auto_golden_path)
    assert persisted_auto == auto_report.golden
    assert all(
        metric.reference_mode == "auto_baseline"
        for metric in auto_report.engines.values()
    )

    golden_file = tmp_path / "input_golden.json"
    golden_file.write_text(
        json.dumps(_golden().model_dump(mode="json"), ensure_ascii=False),
        encoding="utf-8",
    )
    explicit_dir = tmp_path / "explicit_out"
    explicit_report = build_decup_comparison(
        engines=_winner_engines(),
        golden_json=golden_file,
        profile="conservative",
        output_dir=explicit_dir,
    )
    explicit_golden_path = explicit_dir / "golden_reference.json"
    assert explicit_report.golden_mode == "explicit_golden"
    assert explicit_report.reference_mode == "golden_file"
    assert explicit_golden_path.is_file()
    assert golden_from_value(explicit_golden_path) == _golden()
    assert all(
        metric.reference_mode == "golden_file"
        for metric in explicit_report.engines.values()
    )


def test_auto_baseline_filters_noise_flags_and_prefers_reference() -> None:
    noisy_transcript = {
        "clips": [
            {
                "kind": "speech",
                "text": "Olá hum mundo 123",
                "words": [
                    {"word": "Olá"},
                    {"word": "hum"},
                    {"word": "mundo"},
                    {"word": "123"},
                ],
            },
            {
                "kind": "speech",
                "text": "teste",
                "words": [{"word": "teste"}],
            },
            {
                "kind": "speech",
                "text": "abortado",
                "flags": ["ABORTED"],
            },
            {
                "kind": "speech",
                "text": "alucinacao",
                "flags": ["HALLUCINATION"],
            },
            {
                "kind": "speech",
                "text": "gagueira",
                "flags": ["INTERNAL_STUTTER"],
            },
            {
                "kind": "speech",
                "text": "ruido",
                "words": [{"word": "ruido", "flags": ["stutter"]}],
            },
            {
                "kind": "speech",
                "text": "preenchimento",
                "flags": ["FILLER"],
            },
        ]
    }
    baseline = derive_baseline_golden(
        noisy_transcript,
        video_name="video.mp4",
    )
    assert baseline.expected_words == ["ola", "mundo", "teste"]

    reference = _transcript(
        ["Revisado", "texto", "2026"],
        edited_duration=2.0,
        source_video="video.mp4",
    )
    prioritized = derive_baseline_golden(
        noisy_transcript,
        video_name="video.mp4",
        reference_transcript=reference,
    )
    assert prioritized.expected_words == ["revisado", "texto", "2026"]

    report = build_decup_comparison(
        engines=_winner_engines(),
        profile="balanced",
        video_name="video.mp4",
        reference_transcript=reference,
    )
    assert report.golden is not None
    assert report.golden.expected_words == [
        "revisado",
        "texto",
        "2026",
    ]

    long_reference = _transcript(
        [f"palavra{index}" for index in range(300)],
        edited_duration=30.0,
        source_video="video.mp4",
    )
    long_baseline = derive_baseline_golden(
        None,
        video_name="video.mp4",
        reference_transcript=long_reference,
    )
    assert long_baseline.max_words_lost_conservative == 6
    assert long_baseline.max_words_lost_aggressive == 18


def test_auto_baseline_silence_threshold_adapts_and_clamps() -> None:
    cases = [
        (-55.0, -49.0),
        (-70.0, -55.0),
        (-30.0, -35.0),
    ]
    for floor, expected in cases:
        baseline = derive_baseline_golden(
            ["ola", "mundo"],
            video_name="video.mp4",
            envelope=_envelope(
                [-20.0] * 10,
                noise_floor_db=floor,
            ),
        )
        assert baseline.silence_threshold_db == expected


def test_composite_status_json_and_html_banner(tmp_path: Path) -> None:
    assert compute_composite_status(True, True) == "PASS"
    assert compute_composite_status(
        True,
        {"vf_cut": True, "vf_decup": False},
    ) == "PASS_COM_ALERTA_GOLDEN"
    assert compute_composite_status(False, {"vf_cut": True}) == "FAIL"

    golden = GoldenReferenceSpec(
        video_name="video.mp4",
        expected_words=["um", "dois", "tres", "quatro", "cinco"],
        max_words_lost_conservative=0,
        max_words_lost_aggressive=2,
    )
    cut_transcript = _transcript(
        ["um", "dois", "tres", "quatro", "cinco"],
        edited_duration=5.0,
        source_end=5.0,
    )
    decup_transcript = _transcript(
        ["um", "dois", "tres"],
        edited_duration=3.0,
        source_end=3.0,
        origin="vf_decup",
    )
    engines = {
        "vf_cut": {
            "ok": True,
            "engine": "vf_cut",
            "edited_duration_sec": 5.0,
            "source_duration_sec": 5.0,
            "clip_count": 1,
            "words_kept": 5,
            "elapsed_sec": 1.0,
            "kdenlive_valid": True,
            "kdenlive_path": "cut/video_final.kdenlive",
            "transcript": cut_transcript,
            "envelope": _envelope([-20.0] * 500),
        },
        "vf_decup": {
            "ok": True,
            "engine": "vf_decup",
            "edited_duration_sec": 3.0,
            "source_duration_sec": 5.0,
            "clip_count": 1,
            "words_kept": 3,
            "elapsed_sec": 0.8,
            "kdenlive_valid": True,
            "kdenlive_path": "decup/video_final.kdenlive",
            "transcript": decup_transcript,
            "envelope": _envelope([-20.0] * 500),
        },
    }
    report = build_decup_comparison(
        engines=engines,
        golden=golden,
        profile="conservative",
        video_name="video.mp4",
        source_duration_sec=5.0,
    )
    assert report.pipeline_ok is True
    assert report.all_gates_passed is False
    assert report.ok is False
    assert report.ok_with_golden_alert is True
    assert report.effective_silence_gate_ms == 600
    assert report.recipe_strict_silence_ms == 600
    assert report.golden_passed == {
        "vf_cut": True,
        "vf_decup": False,
    }
    assert report.golden_failure_reasons["vf_decup"] == ["lost_words=2"]
    assert report.composite_status == "PASS_COM_ALERTA_GOLDEN"
    payload = report.model_dump(mode="json")
    assert payload["composite_status"] == "PASS_COM_ALERTA_GOLDEN"
    assert payload["ok"] is False
    assert payload["ok_with_golden_alert"] is True
    assert payload["silence_threshold_db"] == -42.0
    assert payload["golden_failure_reasons"]["vf_decup"] == [
        "lost_words=2"
    ]

    html_path = render_decup_comparison_html(
        report,
        tmp_path / "golden_alert.html",
    )
    content = html_path.read_text(encoding="utf-8")
    assert "PASS_COM_ALERTA_GOLDEN" in content
    assert "composite-banner warn" in content
    assert "lost_words=2" in content
    assert "Limiar de silêncio" in content

    failed_engines = _winner_engines()
    failed_engines["vf_decup"] = {
        "ok": False,
        "engine": "vf_decup",
        "error_code": "decup_worker_failed",
        "kdenlive_valid": False,
    }
    failed_report = build_decup_comparison(
        engines=failed_engines,
        golden=_golden(),
        profile="balanced",
        video_name="video.mp4",
    )
    assert failed_report.pipeline_ok is False
    assert failed_report.composite_status == "FAIL"
    failed_html = render_decup_comparison_html(
        failed_report,
        tmp_path / "golden_fail.html",
    ).read_text(encoding="utf-8")
    assert "composite-banner fail" in failed_html
    assert "FAIL" in failed_html


def test_golden_residual_silence_790_auto_baseline_gate_850_has_no_contradiction(
    tmp_path: Path,
) -> None:
    transcript = _transcript(["ola", "mundo"], edited_duration=2.0)
    golden = GoldenReferenceSpec(
        video_name="video.mp4",
        expected_words=["ola", "mundo"],
        silence_threshold_db=-42.0,
        max_residual_silence_ms=600,
    )
    envelope = _envelope([-60.0] * 79 + [-20.0] * 10)
    metrics = evaluate_decup_against_golden(
        transcript,
        golden=golden,
        envelope=envelope,
        profile="balanced",
        kdenlive_valid=True,
        reference_mode="auto_baseline",
    )
    assert metrics.max_residual_silence_ms == 790
    assert metrics.residual_silences_gt_600ms == 1
    assert metrics.residual_silences_above_gate == 0
    assert metrics.silence_gate_threshold_ms == 850
    assert metrics.silence_gate_passed is True
    assert metrics.passed is True
    assert metrics.thresholds_used == {
        "profile": "balanced",
        "reference_mode": "auto_baseline",
        "max_words_lost": 5,
        "max_silence_ms": 850,
        "effective_silence_gate_ms": 850,
        "recipe_strict_silence_ms": 600,
        "silence_threshold_db": -42.0,
    }

    engines = {
        "vf_cut": {
            "ok": True,
            "engine": "vf_cut",
            "edited_duration_sec": 2.0,
            "source_duration_sec": 2.0,
            "clip_count": 1,
            "words_kept": 2,
            "kdenlive_valid": True,
            "transcript": transcript,
            "envelope": envelope,
        },
        "vf_decup": {
            "ok": True,
            "engine": "vf_decup",
            "edited_duration_sec": 2.0,
            "source_duration_sec": 2.0,
            "clip_count": 1,
            "words_kept": 2,
            "kdenlive_valid": True,
            "transcript": transcript,
            "envelope": envelope,
        },
    }
    report = build_decup_comparison(
        engines=engines,
        profile="balanced",
        video_name="video.mp4",
        source_duration_sec=2.0,
    )
    assert report.reference_mode == "auto_baseline"
    assert report.golden is not None
    assert report.golden.silence_threshold_db == -49.0
    assert report.effective_silence_gate_ms == 850
    assert report.recipe_strict_silence_ms == 600
    assert report.ok is True
    assert report.ok_with_golden_alert is False
    for engine in ("vf_cut", "vf_decup"):
        metric = report.engines[engine]
        assert metric.residual_silences_gt_600ms >= 1
        assert metric.residual_silences_above_gate == 0
        assert metric.silence_gate_threshold_ms == 850
        assert metric.effective_silence_gate_ms == 850
        assert metric.recipe_strict_silence_ms == 600
        assert metric.thresholds_used["profile"] == "balanced"
        assert metric.thresholds_used["reference_mode"] == "auto_baseline"
        assert metric.thresholds_used["max_words_lost"] == 5
        assert metric.thresholds_used["max_silence_ms"] == 850
        assert metric.thresholds_used["effective_silence_gate_ms"] == 850
        assert metric.thresholds_used["recipe_strict_silence_ms"] == 600
        assert metric.thresholds_used["silence_threshold_db"] == -49.0
    html_path = render_decup_comparison_html(
        report,
        tmp_path / "golden_thresholds.html",
    )
    html_text = html_path.read_text(encoding="utf-8")
    assert "thresholds_used" in html_text
    assert "Thresholds usados" in html_text
    assert "max_words_lost" in html_text
    assert "max_silence_ms" in html_text
    assert "effective_silence_gate_ms" in html_text
    assert "recipe_strict_silence_ms" in html_text
    assert "850" in html_text
    assert "residual_silences_above_gate" in html_text


def test_golden_lost_word_samples_caps_at_15_and_empty_when_clean() -> None:
    expected = [f"palavra{index}" for index in range(20)]
    clean_transcript = _transcript(expected, edited_duration=12.0)
    clean_golden = GoldenReferenceSpec(
        video_name="video.mp4",
        expected_words=expected,
        max_words_lost_aggressive=20,
    )
    clean_metrics = evaluate_decup_against_golden(
        transcript=clean_transcript,
        golden=clean_golden,
        envelope=_envelope([-20.0] * 50),
        profile="aggressive",
        engine="vf_cut",
        source_duration_sec=12.0,
        kdenlive_valid=True,
        kdenlive_path="/tmp/out/video_vf_cut_final.kdenlive",
    )
    assert clean_metrics.lost_word_samples == []
    assert clean_metrics.words_lost_samples == []

    lost_transcript = _transcript(["palavra0"], edited_duration=12.0)
    lost_metrics = evaluate_decup_against_golden(
        transcript=lost_transcript,
        golden=clean_golden,
        envelope=_envelope([-20.0] * 50),
        profile="aggressive",
        engine="vf_cut",
        source_duration_sec=12.0,
        kdenlive_valid=True,
        kdenlive_path="/tmp/out/video_vf_cut_final.kdenlive",
    )
    assert lost_metrics.lost_word_samples == expected[1:16]
    assert len(lost_metrics.lost_word_samples) == 15
    assert lost_metrics.words_lost_samples == expected[1:]
