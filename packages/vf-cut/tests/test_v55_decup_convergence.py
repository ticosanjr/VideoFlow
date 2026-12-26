from __future__ import annotations

import json
import wave
from pathlib import Path

import numpy as np
import pytest
from vf_core.contracts import AudioEnvelope
from vf_core.decup_protocol import DecupRequest
from vf_core.golden_benchmark import (
    GoldenReferenceSpec,
    evaluate_decup_against_golden,
)

from vf_cut import (
    cli,
    mcp_server,
    models,
    planner,
    planner_build,
    planner_gates,
    planner_reports,
    verify,
)


def _word_clip(
    clip_id: int,
    text: str,
    start_sec: float,
    end_sec: float,
    *,
    words: list[tuple[str, float, float]] | None = None,
) -> models.AtomicClip:
    if words is None:
        tokens = text.split()
        step = (end_sec - start_sec) / max(1, len(tokens))
        words = [
            (
                token,
                start_sec + index * step,
                start_sec + (index + 1) * step,
            )
            for index, token in enumerate(tokens)
        ]
    return models.AtomicClip(
        clip_id=clip_id,
        start_sample=models.seconds_to_samples(start_sec),
        end_sample=models.seconds_to_samples(end_sec),
        text=text,
        words=[
            models.Word(
                index=index,
                text=token,
                start_sample=models.seconds_to_samples(word_start),
                end_sample=models.seconds_to_samples(word_end),
            )
            for index, (token, word_start, word_end) in enumerate(words)
        ],
    )


def _fake_media(tmp_path: Path, *, total_frames: int = 300) -> models.MediaInfo:
    tmp_path.mkdir(parents=True, exist_ok=True)
    source = tmp_path / "source.mp4"
    source.write_bytes(b"vf-cut v55 convergence fixture")
    return models.MediaInfo(
        path=str(source),
        duration_sec=total_frames / 30.0,
        width=640,
        height=360,
        fps_num=30,
        fps_den=1,
        sample_rate=48000,
        channels=2,
        total_frames=total_frames,
        has_audio=True,
    )


def _write_work_files(
    work: Path,
    info: models.MediaInfo,
    clips: list[models.AtomicClip],
) -> None:
    work.mkdir(parents=True, exist_ok=True)
    (work / "media.json").write_text(info.model_dump_json(indent=2), encoding="utf-8")
    payload = {
        "language": "pt",
        "model_size": "large-v3",
        "asr_backend": "faster_whisper",
        "clips": [clip.model_dump(mode="json") for clip in clips],
    }
    (work / "transcript.json").write_text(json.dumps(payload), encoding="utf-8")
    (work / "clips.json").write_text(json.dumps({"clips": payload["clips"]}), encoding="utf-8")
    np.save(work / "rms_10ms.npy", np.full(2000, -20.0, dtype=np.float64))


def _write_verify_wav(work: Path) -> None:
    with wave.open(str(work / "analysis_16k.wav"), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(16000)
        handle.writeframes(b"\x00\x01" * 32000)


@pytest.mark.parametrize(
    (
        "ids",
        "left_text",
        "right_text",
        "trailing_id",
    ),
    [
        (
            (63, 64),
            "Quer ver até onde essa autom...",
            "Quer ver até onde essa autonomia foi?",
            65,
        ),
        (
            (101, 102),
            "E foi por isso...",
            "E foi por isso...",
            103,
        ),
        (
            (120, 122),
            "Ele foi treinado para agir para não bater bate -papo.",
            "Ele foi treinado para agir, não para ficar batendo...",
            123,
        ),
    ],
)
def test_paraphrase_warning_patterns_converge(
    tmp_path: Path,
    ids: tuple[int, int],
    left_text: str,
    right_text: str,
    trailing_id: int,
) -> None:
    info = _fake_media(tmp_path)
    left_id, right_id = ids
    clips = [
        _word_clip(left_id, left_text, 0.0, 1.5),
        _word_clip(right_id, right_text, 2.0, 3.5),
        _word_clip(
            trailing_id,
            "Depois seguimos com o proximo assunto completo.",
            4.0,
            5.5,
        ),
    ]
    rms = np.full(2000, -20.0, dtype=np.float64)
    build = planner_build._build_clip_plan(media=info, clips=clips, rms_db_10ms=rms)
    warning = next(
        (
            flag
            for flag in build.plan.review_flags
            if flag.kind == "paraphrase_warning" and set(flag.clip_ids) == {left_id, right_id}
        ),
        None,
    )
    assert warning is not None
    assert warning.note.startswith("similarity=")

    patch = planner_build.build_verify_remediation_patch(
        build.plan, build.plan.verify_summary, clips
    )
    assert left_id in patch["add_discard_clip_ids"]
    assert left_id in patch["confirm_drop_clip_ids"]
    assert left_id in patch["bypass_clip_ids"]

    applied = planner_build._auto_apply_safe_actions(
        build,
        build_kwargs={
            "media": info,
            "clips": clips,
            "rms_db_10ms": rms,
        },
        base_drop=[],
        base_trims=[],
    )
    assert left_id in applied.plan.dropped_clip_ids
    assert left_id in applied.plan.confirm_drop_clip_ids
    assert applied.plan.repetition_gate_passed is True
    assert not any(flag.kind == "paraphrase_warning" for flag in applied.plan.review_flags)
    assert applied.plan.residual_repetitions == []


def test_build_cut_plan_converges_paraphrase_with_verify(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    info = _fake_media(tmp_path)
    clips = [
        _word_clip(
            101,
            "E foi por isso...",
            0.0,
            1.5,
        ),
        _word_clip(
            102,
            "E foi por isso...",
            2.0,
            3.5,
        ),
        _word_clip(
            103,
            "Depois seguimos com o proximo assunto completo.",
            4.0,
            5.5,
        ),
    ]
    work = tmp_path / "work_paraphrase"
    _write_work_files(work, info, clips)
    _write_verify_wav(work)
    calls: list[str] = []

    def fake_verify(
        plan: models.CutPlan,
        _clips: object,
        _audio: np.ndarray,
        work_dir: Path,
        **kwargs: object,
    ) -> models.VerifySummary:
        del kwargs
        signature = verify.compute_plan_signature(plan)
        calls.append(signature)
        return models.VerifySummary(
            plan_signature=signature,
            verify_report_path=str(work_dir / "verify_report.json"),
            verify_script_path=str(work_dir / "verify_script.md"),
        )

    monkeypatch.setattr(verify, "run_read_only_verify", fake_verify)
    plan = planner.build_cut_plan(
        work,
        verify_audio=True,
        auto_apply_safe_actions=True,
        align_scope="none",
        inspect_long_gaps=False,
    )
    assert plan.verify_passed is True
    assert plan.repetition_gate_passed is True
    assert 101 in plan.dropped_clip_ids
    assert plan.verify_summary is not None
    assert plan.verify_summary.heard_repetitions == []
    assert len(calls) >= 1


def test_remediation_patch_trim_excise_range_and_autocorrection(
    tmp_path: Path,
) -> None:
    info = _fake_media(tmp_path)
    clips = [
        _word_clip(1, "alfa beta gama delta", 0.0, 2.0),
        _word_clip(2, "outra fala unica aqui", 2.5, 4.5),
        _word_clip(3, "fim completo do video", 5.0, 6.5),
    ]
    base = planner.build_plan(
        media=info,
        clips=clips,
        rms_db_10ms=np.full(2000, -20.0, dtype=np.float64),
    )
    report = models.VerifySummary(
        heard_repetitions_count=5,
        heard_repetitions=[
            {
                "kind": "consecutive_word",
                "clip_ids": [1],
                "words": "gama gama",
                "autocorrection": True,
                "suggested_action": {
                    "clip_id": 1,
                    "trim_end_before_word_index": 2,
                    "expected_end_before_word": "gama",
                    "force": True,
                },
            },
            {
                "kind": "ngram_repeat",
                "clip_ids": [2],
                "words": "fala unica",
                "suggested_action": {
                    "clip_id": 2,
                    "excise_ranges": [
                        {
                            "start_word_index": 1,
                            "end_before_word_index": 2,
                        }
                    ],
                    "force": True,
                },
            },
            {
                "kind": "ngram_repeat",
                "clip_ids": [3],
                "words": "fim fim",
                "discard_range_suggestion": {
                    "start_sec": 5.1,
                    "end_sec": 5.4,
                    "reason": "verify_heard_repetition",
                },
            },
            {
                "kind": "ngram_repeat",
                "clip_ids": [1],
                "words": "ênfase retórica",
                "rhetorical_emphasis": True,
                "suggested_action": {"drop_clip_ids": [1]},
            },
        ],
    )
    patch = planner_build.build_verify_remediation_patch(base, report, clips)
    assert patch["add_discard_clip_ids"] == []
    trims = patch["add_trim_clips"]
    assert any(
        trim["clip_id"] == 1
        and trim["trim_end_before_word_index"] == 2
        and trim["expected_end_before_word"] == "gama"
        for trim in trims
    )
    excision = next(trim for trim in trims if trim["clip_id"] == 2)
    assert excision["excise_ranges"] == [
        {
            "start_word_index": 1,
            "end_before_word_index": 2,
            "expected_start_word": "fala",
            "expected_end_before_word": "unica",
            "force": True,
        }
    ]
    assert patch["discard_ranges"] == [
        {
            "start_sec": 5.1,
            "end_sec": 5.4,
            "reason": "verify_heard_repetition",
        }
    ]
    assert patch.get("confirm_verify_clip_ids") == []
    assert patch["empty_plan_prevented"] is False
    assert patch["warnings"] == []


def test_pending_heard_without_action_gets_deterministic_drop(
    tmp_path: Path,
) -> None:
    info = _fake_media(tmp_path)
    clips = [
        _word_clip(1, "primeiro assunto completo", 0.0, 1.5),
        _word_clip(2, "outro assunto completo", 2.0, 3.5),
    ]
    base = planner.build_plan(
        media=info,
        clips=clips,
        rms_db_10ms=np.full(2000, -20.0, dtype=np.float64),
    )
    report = models.VerifySummary(
        heard_repetitions_count=1,
        heard_repetitions=[
            {
                "kind": "ngram_repeat",
                "clip_ids": [2],
                "words": "assunto assunto",
            }
        ],
    )
    patch = planner_build.build_verify_remediation_patch(base, report, clips)
    assert patch["add_discard_clip_ids"] == [2]
    assert 2 in patch["bypass_clip_ids"]
    assert patch["has_actions"] is True


def test_dead_silence_patch_preserves_50ms_word_margin(
    tmp_path: Path,
) -> None:
    info = _fake_media(tmp_path)
    clip = _word_clip(
        1,
        "alfa beta",
        0.0,
        2.0,
        words=[
            ("alfa", 0.10, 0.40),
            ("beta", 1.40, 1.70),
        ],
    )
    base = planner.build_plan(
        media=info,
        clips=[clip],
        rms_db_10ms=np.full(2000, -20.0, dtype=np.float64),
    )
    report = models.VerifySummary(
        dead_silences_count=1,
        dead_silences=[
            {
                "edit_sec": 0.4,
                "duration_sec": 1.0,
                "nearby_clip_ids": [1],
                "source_start_sec": 0.40,
                "source_end_sec": 1.40,
                "discard_range_suggestion": {
                    "start_sec": 0.40,
                    "end_sec": 1.40,
                    "reason": "dead_silence",
                },
            }
        ],
    )
    patch = planner_build.build_verify_remediation_patch(base, report, [clip])
    assert patch["discard_ranges"] == [
        {
            "start_sec": 0.45,
            "end_sec": 1.35,
            "reason": "dead_silence",
        }
    ]
    assert patch["warnings"] == []


def test_invalid_discard_ranges_are_skipped_with_warning(
    tmp_path: Path,
) -> None:
    info = _fake_media(tmp_path)
    clips = [
        _word_clip(1, "alfa beta gama", 0.0, 1.5),
        _word_clip(2, "outra frase final", 2.0, 3.5),
    ]
    base = planner.build_plan(
        media=info,
        clips=clips,
        rms_db_10ms=np.full(2000, -20.0, dtype=np.float64),
    )
    report = models.VerifySummary(
        heard_repetitions_count=2,
        heard_repetitions=[
            {
                "kind": "ngram_repeat",
                "clip_ids": [1],
                "words": "alfa alfa",
                "discard_range_suggestion": {
                    "start_sec": 2.0,
                    "end_sec": 1.0,
                },
            },
            {
                "kind": "ngram_repeat",
                "clip_ids": [2],
                "words": "frase frase",
                "discard_range_suggestion": {
                    "start_sec": 2.0,
                    "end_sec": 50.0,
                },
            },
        ],
    )
    patch = planner_build.build_verify_remediation_patch(base, report, clips)
    assert patch["discard_ranges"] == []
    assert "remediation_item_skipped:1:discard_range_inverted" in patch["warnings"]
    assert "remediation_item_skipped:2:discard_range_out_of_bounds" in patch["warnings"]


def test_pending_heard_and_dead_silences_converge_post_verify(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    info = _fake_media(tmp_path, total_frames=300)
    clips = [
        _word_clip(1, "alfa beta gama delta", 0.0, 1.5),
        _word_clip(2, "outra fala unica aqui", 2.0, 3.5),
        _word_clip(3, "fim completo do video", 4.0, 5.5),
    ]
    work = tmp_path / "work_verify_convergence"
    _write_work_files(work, info, clips)
    _write_verify_wav(work)
    calls: list[str] = []

    def fake_verify(
        plan: models.CutPlan,
        _clips: object,
        _audio: np.ndarray,
        work_dir: Path,
        **kwargs: object,
    ) -> models.VerifySummary:
        del kwargs
        signature = verify.compute_plan_signature(plan)
        calls.append(signature)
        if len(calls) == 1:
            return models.VerifySummary(
                dead_silences_count=1,
                dead_silences=[
                    {
                        "edit_sec": 1.6,
                        "duration_sec": 0.4,
                        "nearby_clip_ids": [1],
                        "source_start_sec": 1.55,
                        "source_end_sec": 1.95,
                        "discard_range_suggestion": {
                            "start_sec": 1.55,
                            "end_sec": 1.95,
                            "reason": "dead_silence",
                        },
                    }
                ],
                heard_repetitions_count=3,
                heard_repetitions=[
                    {
                        "kind": "consecutive_word",
                        "clip_ids": [1],
                        "words": "gama gama",
                        "status": "pending",
                        "safe": True,
                        "suggested_action": {
                            "clip_id": 1,
                            "trim_end_before_word_index": 2,
                            "expected_end_before_word": "gama",
                            "force": True,
                        },
                    },
                    {
                        "kind": "ngram_repeat",
                        "clip_ids": [2],
                        "words": "fala unica",
                        "status": "pending",
                        "safe": True,
                        "suggested_action": {
                            "clip_id": 2,
                            "excise_ranges": [
                                {
                                    "start_word_index": 1,
                                    "end_before_word_index": 2,
                                }
                            ],
                            "force": True,
                        },
                    },
                    {
                        "kind": "ngram_repeat",
                        "clip_ids": [3],
                        "words": "video video",
                        "status": "pending",
                        "safe": True,
                        "discard_range_suggestion": {
                            "start_sec": 3.6,
                            "end_sec": 3.9,
                            "reason": "verify_heard_repetition",
                        },
                    },
                ],
                plan_signature=signature,
                verify_report_path=str(work_dir / "verify_report.json"),
                verify_script_path=str(work_dir / "verify_script.md"),
            )
        return models.VerifySummary(
            plan_signature=signature,
            verify_report_path=str(work_dir / "verify_report.json"),
            verify_script_path=str(work_dir / "verify_script.md"),
        )

    monkeypatch.setattr(verify, "run_read_only_verify", fake_verify)
    plan = planner.build_cut_plan(
        work,
        verify_audio=True,
        auto_apply_safe_actions=True,
        align_scope="none",
        inspect_long_gaps=False,
    )
    assert len(calls) >= 2
    assert plan.repetition_gate_passed is True
    assert plan.verify_passed is True
    assert any(
        trim.clip_id == 1 and trim.trim_end_before_word_index == 2 for trim in plan.applied_trims
    )
    assert any(trim.clip_id == 2 and trim.excise_ranges for trim in plan.applied_trims)
    reasons = {
        str(item.get("reason")) for item in plan.applied_discard_ranges if isinstance(item, dict)
    }
    assert "verify_heard_repetition" in reasons
    assert "dead_silence" in reasons
    assert plan.verify_summary is not None
    assert plan.verify_summary.heard_repetitions == []
    assert plan.verify_summary.dead_silences == []


def test_granular_rollback_skips_only_conflicting_remediation_item(
    tmp_path: Path,
) -> None:
    info = _fake_media(tmp_path)
    clips = [
        _word_clip(1, "alfa beta gama delta", 0.0, 2.0),
        _word_clip(2, "outra fala unica aqui", 2.5, 4.5),
    ]
    build = planner_build._build_clip_plan(
        media=info,
        clips=clips,
        rms_db_10ms=np.full(2000, -20.0, dtype=np.float64),
    )
    build.plan = build.plan.model_copy(
        update={
            "residual_repetitions": [
                models.ResidualRepetition(
                    kind="consecutive_word",
                    sentence_ids=[1],
                    snippet="gama gama",
                    suggested_action={
                        "clip_id": 1,
                        "trim_end_before_word_index": 2,
                        "expected_end_before_word": "WRONG",
                        "remediation": True,
                    },
                ),
                models.ResidualRepetition(
                    kind="ngram_repeat",
                    sentence_ids=[2],
                    snippet="fala unica",
                    suggested_action={
                        "clip_id": 2,
                        "trim_end_before_word_index": 2,
                        "expected_end_before_word": "unica",
                        "force": True,
                        "remediation": True,
                    },
                ),
            ]
        }
    )
    applied = planner_build._auto_apply_safe_actions(
        build,
        build_kwargs={
            "media": info,
            "clips": clips,
            "rms_db_10ms": np.full(2000, -20.0, dtype=np.float64),
        },
        base_drop=[],
        base_trims=[],
    )
    assert any(
        trim.clip_id == 2 and trim.trim_end_before_word_index == 2
        for trim in applied.plan.applied_trims
    )
    assert not any(trim.clip_id == 1 for trim in applied.plan.applied_trims)
    warnings = [
        str(entry.get("warning"))
        for entry in applied.plan.auto_applied_actions
        if isinstance(entry, dict) and entry.get("skipped") is True
    ]
    assert "remediation_item_skipped:1:trim_word_mismatch" in warnings

    patch = planner_build.build_verify_remediation_patch(
        build.plan,
        models.VerifySummary(
            heard_repetitions_count=2,
            heard_repetitions=[
                {
                    "kind": "consecutive_word",
                    "clip_ids": [1],
                    "suggested_action": {
                        "clip_id": 1,
                        "trim_end_before_word_index": 2,
                        "expected_end_before_word": "WRONG",
                    },
                },
                {
                    "kind": "ngram_repeat",
                    "clip_ids": [2],
                    "suggested_action": {
                        "clip_id": 2,
                        "trim_end_before_word_index": 2,
                        "expected_end_before_word": "unica",
                        "force": True,
                    },
                },
            ],
        ),
        clips,
    )
    assert "remediation_item_skipped:1:trim_word_mismatch" in patch["warnings"]
    assert any(trim["clip_id"] == 2 for trim in patch["add_trim_clips"])


def test_empty_plan_prevention_keeps_last_complete_take(
    tmp_path: Path,
) -> None:
    info = _fake_media(tmp_path)
    clips = [
        _word_clip(7, "primeiro take completo", 0.0, 2.0),
        _word_clip(8, "segundo take truncado...", 2.5, 4.0),
    ]
    base = planner.build_plan(
        media=info,
        clips=clips,
        rms_db_10ms=np.full(2000, -20.0, dtype=np.float64),
    )
    report = models.VerifySummary(
        heard_repetitions_count=2,
        heard_repetitions=[
            {
                "kind": "ngram_repeat",
                "clip_ids": [7],
                "suggested_action": {"drop_clip_ids": [7]},
            },
            {
                "kind": "ngram_repeat",
                "clip_ids": [8],
                "suggested_action": {"drop_clip_ids": [8]},
            },
        ],
    )
    patch = planner_build.build_verify_remediation_patch(base, report, clips)
    assert patch["empty_plan_prevented"] is True
    assert "empty_plan_prevented" in patch["warnings"]
    dropped = set(patch["add_discard_clip_ids"])
    assert len(dropped) < len(clips)
    kept = {clip.clip_id for clip in clips} - dropped
    assert kept == {7}
    assert 7 not in patch["confirm_drop_clip_ids"]


def test_autocorrection_is_remediated_without_auto_confirm_verify(
    tmp_path: Path,
) -> None:
    info = _fake_media(tmp_path)
    clips = [
        _word_clip(1, "alfa beta gama", 0.0, 1.5),
        _word_clip(2, "outra frase final", 2.0, 3.5),
    ]
    base = planner.build_plan(
        media=info,
        clips=clips,
        rms_db_10ms=np.full(2000, -20.0, dtype=np.float64),
    )
    base = base.model_copy(update={"confirm_verify_clip_ids": [1]})
    report = models.VerifySummary(
        heard_repetitions_count=1,
        heard_repetitions=[
            {
                "kind": "ngram_repeat",
                "clip_ids": [1],
                "words": "beta beto",
                "autocorrection": True,
                "status": "pending",
                "suggested_action": {
                    "clip_id": 1,
                    "trim_end_before_word_index": 2,
                    "expected_end_before_word": "gama",
                    "force": True,
                },
            }
        ],
    )
    patch = planner_build.build_verify_remediation_patch(base, report, clips)
    assert patch["add_trim_clips"]
    assert patch["add_trim_clips"][0]["clip_id"] == 1
    assert patch.get("confirm_verify_clip_ids") == []
    assert "add_confirm_verify_clip_ids" not in patch


def test_protocol_loop_applies_remediation_patch_and_converges(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    info = _fake_media(tmp_path)
    clips = [
        _word_clip(1, "alfa beta gama delta", 0.0, 1.5),
        _word_clip(2, "outra fala unica aqui", 2.0, 3.5),
    ]
    work = tmp_path / "work_protocol_remediate"
    _write_work_files(work, info, clips)
    planner.build_cut_plan(work, clips=clips, align_scope="none", inspect_long_gaps=False)
    calls: list[dict[str, object]] = []
    pending_report = work / "verify_report.json"

    def fake_analyze(
        _video_path: str,
        work_dir: str = "",
        **_kwargs: object,
    ) -> dict[str, object]:
        return {"ok": True, "work_dir": work_dir or str(work)}

    def fake_plan(
        work_dir: str,
        **kwargs: object,
    ) -> dict[str, object]:
        calls.append({"work_dir": work_dir, **kwargs})
        if len(calls) == 1:
            return {
                "ok": True,
                "status": "needs_review",
                "verify_passed": False,
                "repetition_gate_passed": True,
                "export_blocked": True,
                "blocking_reasons": ["verify_not_passed"],
                "plan_path": str(work / "cut_plan.json"),
                "residual_repetitions": [],
                "pending_heard_repetitions": [
                    {
                        "kind": "ngram_repeat",
                        "clip_ids": [2],
                        "words": "fala fala",
                        "suggested_action": {
                            "clip_id": 2,
                            "trim_end_before_word_index": 2,
                            "expected_end_before_word": "unica",
                            "force": True,
                        },
                    }
                ],
                "destructive_drop_warnings": [],
                "review_flags": [],
                "dropped_clip_ids": [],
                "applied_trims": [],
                "applied_discard_ranges": [],
                "confirm_drop_clip_ids": [],
                "confirm_verify_clip_ids": [],
                "confirmed_keep_clip_ids": [],
                "auto_applied_actions": [],
                "verify_summary": {
                    "plan_signature": "first-signature",
                    "verify_report_path": str(pending_report),
                    "verify_script_path": str(work / "verify_script.md"),
                },
            }
        return {
            "ok": True,
            "status": "ok",
            "verify_passed": True,
            "repetition_gate_passed": True,
            "export_blocked": False,
            "blocking_reasons": [],
            "plan_path": str(work / "cut_plan.json"),
            "residual_repetitions": [],
            "pending_heard_repetitions": [],
            "destructive_drop_warnings": [],
            "review_flags": [],
            "dropped_clip_ids": [],
            "applied_trims": [],
            "applied_discard_ranges": [],
            "confirm_drop_clip_ids": [],
            "confirm_verify_clip_ids": [],
            "confirmed_keep_clip_ids": [],
            "auto_applied_actions": [],
            "verify_summary": {
                "plan_signature": "clean-signature",
                "verify_report_path": str(pending_report),
                "verify_script_path": str(work / "verify_script.md"),
            },
        }

    monkeypatch.setattr(cli, "_analyze_impl", fake_analyze)
    monkeypatch.setattr(cli, "_plan_impl", fake_plan)
    monkeypatch.setattr(
        cli,
        "_export_impl",
        lambda *_args, **_kwargs: {"ok": True, "outputs": []},
    )
    request = DecupRequest(
        engine="vf_cut",
        video_path=info.path,
        work_dir=str(work),
        output_dir=str(tmp_path / "out_protocol_remediate"),
        auto_approve_clean=True,
        update_mode="replace",
    )
    result = cli._run_protocol(request)
    assert result.status == "completed"
    assert result.convergence_status == "converged"
    assert result.review_summary["convergence_passes"] == 2
    assert len(calls) == 2
    assert calls[1]["add_trim_clips"]
    assert calls[1]["add_trim_clips"][0]["clip_id"] == 2  # type: ignore[index]
    assert calls[1]["add_trim_clips"][0]["expected_end_before_word"] == "unica"  # type: ignore[index]


def test_protocol_best_effort_export_is_opt_in_and_strict_default_holds(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    info = _fake_media(tmp_path)
    clips = [
        _word_clip(1, "primeira fala completa do video", 0.0, 1.5),
        _word_clip(2, "segunda fala completa aqui", 2.0, 3.5),
    ]
    work = tmp_path / "work_best_effort"
    _write_work_files(work, info, clips)
    plan = planner.build_cut_plan(work, clips=clips, align_scope="none", inspect_long_gaps=False)
    plan = plan.model_copy(
        update={
            "verify_passed": False,
            "export_blocked": True,
            "repetition_gate_passed": True,
            "residual_repetitions": [],
            "destructive_drop_warnings": [],
            "blocking_reasons": ["verify_not_passed"],
        }
    )
    (work / "cut_plan.json").write_text(plan.model_dump_json(indent=2), encoding="utf-8")
    monkeypatch.setattr(
        cli,
        "_analyze_impl",
        lambda *_args, **_kwargs: {"ok": True, "work_dir": str(work)},
    )

    def fake_plan(work_dir: str, **_kwargs: object) -> dict[str, object]:
        del work_dir
        return {
            "ok": True,
            "status": "needs_review",
            "verify_passed": False,
            "repetition_gate_passed": True,
            "export_blocked": True,
            "blocking_reasons": ["verify_not_passed"],
            "plan_path": str(work / "cut_plan.json"),
            "residual_repetitions": [],
            "pending_heard_repetitions": [],
            "destructive_drop_warnings": [],
            "verify_summary": {
                "plan_signature": "pending-signature",
                "verify_report_path": str(work / "verify_report.json"),
                "verify_script_path": str(work / "verify_script.md"),
                "heard_repetitions": [],
                "dead_silences": [],
            },
        }

    monkeypatch.setattr(cli, "_plan_impl", fake_plan)
    strict_request = DecupRequest(
        engine="vf_cut",
        video_path=info.path,
        work_dir=str(work),
        output_dir=str(tmp_path / "out_strict"),
        auto_approve_clean=True,
        update_mode="replace",
    )
    strict_result = cli._run_protocol(strict_request)
    assert strict_result.ok is True
    assert strict_result.status == "needs_review"
    assert strict_result.best_effort_export is False
    assert strict_result.kdenlive_path == ""

    best_request = strict_request.model_copy(
        update={
            "output_dir": str(tmp_path / "out_best_effort"),
            "allow_best_effort_export": True,
        }
    )
    result = cli._run_protocol(best_request)
    assert result.ok is True
    assert result.status == "completed"
    assert result.best_effort_export is True
    assert result.convergence_status == "best_effort_export"
    assert result.job_state_path and Path(result.job_state_path).is_file()
    assert result.base_timeline_path and Path(result.base_timeline_path).is_file()
    assert result.edited_transcript_path and Path(result.edited_transcript_path).is_file()
    assert result.kdenlive_path and Path(result.kdenlive_path).is_file()
    assert Path(result.kdenlive_path).suffix == ".kdenlive"
    assert (work / "base_timeline.json").is_file()
    assert (work / "edited_transcript.json").is_file()
    assert (work / "job_state.json").is_file()
    saved = json.loads((work / "cut_plan.json").read_text(encoding="utf-8"))
    assert "decup_exported_best_effort" in saved["blocking_reasons"]
    assert mcp_server.cut_export.parameters["properties"]["require_verify"]["default"] is True
    strict_export = mcp_server._export_impl(
        str(work),
        str(tmp_path / "out_strict_export"),
        ["kdenlive"],
        False,
        require_verify=True,
    )
    assert strict_export["ok"] is False
    assert strict_export["error_code"] == "verify_not_run"


def test_protocol_run_cli_accepts_allow_best_effort_export_flag() -> None:
    args = cli._build_parser().parse_args(
        [
            "protocol-run",
            "--request-json",
            "request.json",
            "--allow-best-effort-export",
        ]
    )
    assert args.allow_best_effort_export is True


def test_best_effort_export_never_publishes_shared_cache_guard(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    info = _fake_media(tmp_path)
    clips = [
        _word_clip(1, "primeira fala completa do video", 0.0, 1.5),
        _word_clip(2, "segunda fala completa aqui", 2.0, 3.5),
    ]
    work = tmp_path / "work_cache_guard"
    _write_work_files(work, info, clips)
    plan = planner.build_cut_plan(
        work,
        clips=clips,
        align_scope="none",
        inspect_long_gaps=False,
    )
    verified = plan.model_copy(
        update={
            "verify_passed": True,
            "repetition_gate_passed": True,
            "blocking_reasons": [],
        }
    )
    helper = mcp_server.nle.shared_cache_publication_block_reason
    assert helper(verified, verify_ok=True) == ""
    assert (
        helper(
            verified.model_copy(update={"repetition_gate_passed": False}),
            verify_ok=True,
        )
        == "shared_cache_skipped_unverified"
    )
    assert (
        helper(
            verified.model_copy(update={"verify_passed": False}),
            verify_ok=True,
        )
        == "shared_cache_skipped_unverified"
    )
    assert (
        helper(
            verified.model_copy(
                update={"blocking_reasons": ["decup_exported_best_effort"]}
            ),
            verify_ok=True,
        )
        == "shared_cache_skipped_unverified"
    )
    assert helper(verified, verify_ok=False) == "shared_cache_skipped_unverified"

    cache_dir = tmp_path / "shared_cache"
    base_dir = cache_dir / "base_export"
    base_dir.mkdir(parents=True)
    sentinel = base_dir / "base_timeline.json"
    sentinel.write_text('{"verified": true}', encoding="utf-8")
    best_effort_plan = plan.model_copy(
        update={
            "verify_passed": False,
            "export_blocked": True,
            "blocking_reasons": ["decup_exported_best_effort"],
        }
    )
    monkeypatch.setattr(mcp_server, "_shared_cache_enabled", lambda: True)
    monkeypatch.setattr(
        mcp_server,
        "resolve_video_cache_dir",
        lambda _source: cache_dir,
    )
    published_records: list[bool] = []

    def fake_record(*_args: object, **_kwargs: object) -> None:
        published_records.append(True)

    monkeypatch.setattr(mcp_server, "record_base_export", fake_record)
    monkeypatch.setattr(
        mcp_server,
        "compute_video_fingerprint",
        lambda _source: "fake-fingerprint",
    )
    blocked = mcp_server._publish_shared_base(work, best_effort_plan, {})
    assert blocked["published"] is False
    assert blocked["shared_cache_published"] is False
    assert blocked["reason"] == "shared_cache_skipped_unverified"
    assert blocked["warning"] == "shared_cache_skipped_unverified"
    assert "shared_cache_skipped_unverified" in blocked["warnings"]
    assert sentinel.read_text(encoding="utf-8") == '{"verified": true}'
    assert not (base_dir / "base_meta.json").exists()
    assert published_records == []

    signature = verify.compute_plan_signature(verified)
    verified_with_summary = verified.model_copy(
        update={
            "verify_summary": models.VerifySummary(
                plan_signature=signature,
                verify_report_path=str(work / "verify_report.json"),
                verify_script_path=str(work / "verify_script.md"),
            )
        }
    )
    published = mcp_server._publish_shared_base(work, verified_with_summary, {})
    assert published["published"] is True
    assert published["shared_cache_published"] is True
    assert published_records == [True]


def test_golden_precision_normalizes_and_preserves_lost_words() -> None:
    golden = GoldenReferenceSpec(
        video_name="clip_cases.mp4",
        expected_words=["bate -papo,", "Ação", "final"],
        max_words_lost_conservative=0,
        max_words_lost_aggressive=0,
    )
    envelope = AudioEnvelope(
        schema_version=1,
        sample_rate=16000,
        hop_ms=10,
        noise_floor_db=-55.0,
        rms_db_10ms=[-20.0] * 50,
    )
    clean = evaluate_decup_against_golden(
        transcript={"text": "BATE papo! acao FINAL"},
        golden=golden,
        envelope=envelope,
        edited_duration_sec=3.0,
        source_duration_sec=3.0,
        profile="balanced",
    )
    assert clean.lost_words == 0
    assert clean.passed is True

    missing = evaluate_decup_against_golden(
        transcript={"text": "BATE papo! FINAL"},
        golden=golden,
        envelope=envelope,
        edited_duration_sec=2.0,
        source_duration_sec=3.0,
        profile="balanced",
    )
    assert missing.lost_words == 1
    assert missing.words_lost_samples == ["acao"]
    assert "lost_words=1" in missing.failure_reasons
    assert missing.passed is False


def test_pending_heard_repetitions_have_actionable_remediation(
    tmp_path: Path,
) -> None:
    verify_rate = verify.VERIFY_SAMPLE_RATE

    def _mapping(duration_sec: float, clip_id: int) -> list[dict[str, object]]:
        end = int(round(duration_sec * verify_rate))
        return [
            {
                "edit_start_sample": 0,
                "edit_end_sample": end,
                "source_start_sample": 0,
                "source_end_sample": end,
                "clip_ids": [clip_id],
            }
        ]

    def _heard(tokens: list[str]) -> list[dict[str, object]]:
        return [
            {
                "word": token,
                "start_sec": round(index * 0.5, 3),
                "end_sec": round(index * 0.5 + 0.35, 3),
            }
            for index, token in enumerate(tokens)
        ]

    cases = [
        (
            _word_clip(6, "É, é, é, é...", 0.0, 2.0),
            ["É,", "é,", "é,", "é..."],
            "consecutive_word",
        ),
        (
            _word_clip(7, "alfa e e e omega", 0.0, 2.5),
            ["alfa", "e", "e", "e", "omega"],
            "consecutive_word",
        ),
        (
            _word_clip(8, "alpha gamma delta alpha gamma delta fim", 0.0, 3.5),
            ["alpha", "gamma", "delta", "alpha", "gamma", "delta", "fim"],
            "ngram_repeat",
        ),
        (
            _word_clip(9, "teste teste", 0.0, 1.0),
            ["teste", "teste"],
            "consecutive_word",
        ),
        (
            _word_clip(10, "alpha gamma alpha gamma", 0.0, 2.0),
            ["alpha", "gamma", "alpha", "gamma"],
            "fuzzy_restart",
        ),
    ]
    for clip, heard_tokens, expected_kind in cases:
        mapping = _mapping(clip.end_sample / models.SAMPLE_RATE, clip.clip_id)
        items = verify._heard_repetitions(
            _heard(heard_tokens),
            mapping,
            [clip],
        )
        assert items, f"expected repetition for clip {clip.clip_id}"
        assert any(item.get("kind") == expected_kind for item in items)
        for item in items:
            action, reason = planner_gates.build_pending_heard_action(
                item,
                [clip],
            )
            if action is None:
                valid_range = verify._discard_range_seconds(
                    item.get("discard_range_suggestion")
                )
                assert valid_range is not None
                assert valid_range[1] > valid_range[0] >= 0.0
            else:
                assert reason == ""
                assert (
                    action.get("drop_clip_ids")
                    or action.get("trim_start_at_word_index") is not None
                    or action.get("trim_end_before_word_index") is not None
                    or action.get("excise_ranges")
                )
        if clip.clip_id == 6:
            stutter = items[0]
            assert stutter["suggested_action"].get("drop_clip_ids") == [6]
            assert "discard_range_suggestion" not in stutter

    left = _word_clip(11, "teste frase", 0.0, 1.0)
    right = _word_clip(12, "teste frase completa aqui", 2.0, 3.0)
    junction_mapping = [
        {
            "edit_start_sample": 0,
            "edit_end_sample": int(1.0 * verify_rate),
            "source_start_sample": 0,
            "source_end_sample": int(1.0 * verify_rate),
            "clip_ids": [11],
        },
        {
            "edit_start_sample": int(1.0 * verify_rate),
            "edit_end_sample": int(2.0 * verify_rate),
            "source_start_sample": int(2.0 * verify_rate),
            "source_end_sample": int(3.0 * verify_rate),
            "clip_ids": [12],
        },
    ]
    junction_items = verify._junction_text_repetitions(
        [left, right],
        junction_mapping,
    )
    assert junction_items
    for item in junction_items:
        action, reason = planner_gates.build_pending_heard_action(
            item,
            [left, right],
        )
        assert action is not None, reason
        assert action.get("drop_clip_ids") or action.get("clip_id") == 11


def test_pending_heard_action_maps_source_discard_range_suggestion() -> None:
    clip = _word_clip(1, "alfa beta gama delta", 0.0, 2.0)
    item = {
        "kind": "ngram_repeat",
        "clip_ids": [1],
        "suggested_action": {"inspect_edit_sec": 0.5},
        "discard_range_suggestion": {
            "start_sec": 0.5,
            "end_sec": 1.0,
            "reason": "verify_heard_repetition",
        },
    }
    action, reason = planner_gates.build_pending_heard_action(item, [clip])
    assert reason == ""
    assert action is not None
    assert action.get("clip_id") == 1
    assert action.get("force") is True
    assert action.get("excise_ranges")


def test_verify_keeps_rhetorical_muito_muito_bom_intact() -> None:
    clip = _word_clip(5, "muito, muito bom", 0.0, 1.5)
    mapping = [
        {
            "edit_start_sample": 0,
            "edit_end_sample": int(1.5 * verify.VERIFY_SAMPLE_RATE),
            "source_start_sample": 0,
            "source_end_sample": int(1.5 * verify.VERIFY_SAMPLE_RATE),
            "clip_ids": [5],
        }
    ]
    heard = [
        {"word": "muito,", "start_sec": 0.1, "end_sec": 0.4},
        {"word": "muito", "start_sec": 0.6, "end_sec": 0.9},
        {"word": "bom", "start_sec": 1.1, "end_sec": 1.3},
    ]
    items = verify._heard_repetitions(heard, mapping, [clip])
    assert items == []


def _golden_metrics(
    *,
    plan: models.CutPlan,
    clips: list[models.AtomicClip],
    rms: np.ndarray,
    expected_words: list[str],
):
    transcript = planner_reports.build_edited_transcript(plan, clips)
    envelope = planner_reports.build_edited_audio_envelope(plan, rms)
    golden = GoldenReferenceSpec(
        video_name="clip_cases.mp4",
        expected_words=expected_words,
    )
    return evaluate_decup_against_golden(
        transcript=transcript,
        golden=golden,
        envelope=envelope,
        edited_duration_sec=plan.edited_duration_sec,
    )


def test_clip68_internal_restart_excision_converges_with_zero_lost_words(
    tmp_path: Path,
) -> None:
    info = _fake_media(tmp_path, total_frames=600)
    clips = [
        _word_clip(
            1,
            "Ola pessoal bem vindos ao VideoFlow Studio hoje",
            0.0,
            2.0,
        ),
        models.AtomicClip(
            clip_id=68,
            start_sample=models.seconds_to_samples(3.0),
            end_sample=models.seconds_to_samples(10.0),
            text=(
                "A curva que compara o desempenho com o tempo gasto "
                "Com o tempo gasto, subiu quase que na vertical."
            ),
            flags=["INTERNAL_RESTART"],
            words=[
                models.Word(
                    index=index,
                    text=token,
                    start_sample=models.seconds_to_samples(3.0 + index * 0.35),
                    end_sample=models.seconds_to_samples(3.0 + index * 0.35 + 0.2),
                )
                for index, token in enumerate(
                    (
                        "A curva que compara o desempenho com o tempo gasto "
                        "Com o tempo gasto, subiu quase que na vertical."
                    ).split()
                )
            ],
        ),
        _word_clip(
            2,
            "No final vamos comparar os resultados completos",
            12.0,
            14.5,
        ),
    ]
    rms = np.full(2000, -20.0, dtype=np.float64)
    build = planner_build._build_clip_plan(
        media=info,
        clips=clips,
        rms_db_10ms=rms,
    )
    assert any(
        residual.kind == "internal_restart"
        for residual in build.plan.residual_repetitions
    )
    applied = planner_build._auto_apply_safe_actions(
        build,
        build_kwargs={
            "media": info,
            "clips": clips,
            "rms_db_10ms": rms,
        },
        base_drop=[],
        base_trims=[],
    )
    assert applied.plan.repetition_gate_passed is True
    assert applied.plan.residual_repetitions == []
    assert any(
        trim.clip_id == 68 and trim.excise_ranges
        for trim in applied.plan.applied_trims
    )
    kept_clip = next(clip for clip in applied.clips if clip.clip_id == 68)
    assert kept_clip.text.count("tempo gasto") == 1
    metrics = _golden_metrics(
        plan=applied.plan,
        clips=list(applied.clips),
        rms=rms,
        expected_words=(
            "Ola pessoal bem vindos ao VideoFlow Studio hoje "
            "A curva que compara o desempenho com o tempo gasto "
            "subiu quase que na vertical "
            "No final vamos comparar os resultados completos"
        ).split(),
    )
    assert metrics.lost_words == 0
    assert metrics.residual_silences_gt_600ms == 0


def test_verify_clip6_pure_stutter_converges_and_zero_lost_words(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    info = _fake_media(tmp_path, total_frames=900)
    clip6 = _word_clip(6, "É, é, é, é...", 3.0, 4.0)
    clips = [
        _word_clip(
            1,
            "Ola pessoal bem vindos ao VideoFlow Studio hoje",
            0.0,
            2.0,
        ),
        clip6,
        _word_clip(
            2,
            "No final vamos comparar os resultados completos",
            5.0,
            7.5,
        ),
    ]
    work = tmp_path / "work_stutter"
    _write_work_files(work, info, clips)
    _write_verify_wav(work)
    rms = np.full(2000, -20.0, dtype=np.float64)
    rms[400:480] = -70.0
    np.save(work / "rms_10ms.npy", rms)
    heard = [
        {"word": word, "start_sec": index * 0.2, "end_sec": index * 0.2 + 0.15}
        for index, word in enumerate("É, é, é, é...".split())
    ]
    mapping = [
        {
            "edit_start_sample": 0,
            "edit_end_sample": 160000,
            "source_start_sample": 0,
            "source_end_sample": 160000,
            "clip_ids": [6],
        }
    ]
    stutter_items = verify._heard_repetitions(heard, mapping, [clip6])
    assert len(stutter_items) == 1
    assert stutter_items[0]["suggested_action"].get("drop_clip_ids") == [6]
    assert "discard_range_suggestion" not in stutter_items[0]
    calls: list[str] = []

    def fake_verify(
        plan: models.CutPlan,
        _clips: object,
        _audio: np.ndarray,
        work_dir: Path,
        **kwargs: object,
    ) -> models.VerifySummary:
        del kwargs
        signature = verify.compute_plan_signature(plan)
        calls.append(signature)
        if len(calls) == 1:
            items = [dict(stutter_items[0], status="pending")]
            return models.VerifySummary(
                heard_repetitions_count=len(items),
                heard_repetitions=items,
                plan_signature=signature,
                verify_report_path=str(work_dir / "verify_report.json"),
                verify_script_path=str(work_dir / "verify_script.md"),
            )
        return models.VerifySummary(
            plan_signature=signature,
            verify_report_path=str(work_dir / "verify_report.json"),
            verify_script_path=str(work_dir / "verify_script.md"),
        )

    monkeypatch.setattr(verify, "run_read_only_verify", fake_verify)
    plan = planner.build_cut_plan(
        work,
        verify_audio=True,
        auto_apply_safe_actions=True,
        align_scope="none",
        inspect_long_gaps=False,
    )
    assert len(calls) >= 2
    assert plan.verify_passed is True
    assert plan.repetition_gate_passed is True
    assert plan.residual_repetitions == []
    assert 6 in plan.dropped_clip_ids
    assert plan.verify_summary is not None
    assert plan.verify_summary.heard_repetitions == []
    metrics = _golden_metrics(
        plan=plan,
        clips=clips,
        rms=rms,
        expected_words=(
            "Ola pessoal bem vindos ao VideoFlow Studio hoje "
            "No final vamos comparar os resultados completos"
        ).split(),
    )
    assert metrics.lost_words == 0
    assert metrics.residual_silences_gt_600ms == 0


def test_verify_boundary_echo_trim_converges_cleanly(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    info = _fake_media(tmp_path, total_frames=3600)
    clips = [
        _word_clip(
            1,
            "Ola pessoal bem vindos ao VideoFlow Studio hoje",
            0.0,
            2.0,
        ),
        _word_clip(
            89,
            "A curva que compara o desempenho com o tempo gasto",
            3.0,
            6.0,
        ),
        _word_clip(
            90,
            "Com o tempo gasto, subiu quase que na vertical.",
            100.5,
            104.0,
        ),
        _word_clip(
            2,
            "No final vamos comparar os resultados completos",
            110.0,
            112.5,
        ),
    ]
    work = tmp_path / "work_boundary_echo"
    _write_work_files(work, info, clips)
    _write_verify_wav(work)
    rms = np.full(12000, -20.0, dtype=np.float64)
    np.save(work / "rms_10ms.npy", rms)
    calls: list[str] = []

    def fake_verify(
        plan: models.CutPlan,
        _clips: object,
        _audio: np.ndarray,
        work_dir: Path,
        **kwargs: object,
    ) -> models.VerifySummary:
        del kwargs
        signature = verify.compute_plan_signature(plan)
        calls.append(signature)
        if len(calls) == 1:
            item = {
                "kind": "ngram_repeat",
                "words": "com o tempo gasto",
                "clip_ids": [89],
                "suggested_action": {
                    "clip_id": 89,
                    "trim_end_before_word_index": 6,
                    "expected_end_before_word": "com",
                    "safe": True,
                },
                "status": "pending",
            }
            return models.VerifySummary(
                heard_repetitions_count=1,
                heard_repetitions=[item],
                plan_signature=signature,
                verify_report_path=str(work_dir / "verify_report.json"),
                verify_script_path=str(work_dir / "verify_script.md"),
            )
        return models.VerifySummary(
            plan_signature=signature,
            verify_report_path=str(work_dir / "verify_report.json"),
            verify_script_path=str(work_dir / "verify_script.md"),
        )

    monkeypatch.setattr(verify, "run_read_only_verify", fake_verify)
    plan = planner.build_cut_plan(
        work,
        verify_audio=True,
        auto_apply_safe_actions=True,
        align_scope="none",
        inspect_long_gaps=False,
    )
    assert len(calls) >= 2
    assert plan.verify_passed is True
    assert plan.repetition_gate_passed is True
    assert plan.residual_repetitions == []
    assert plan.verify_summary is not None
    assert plan.verify_summary.heard_repetitions == []
    trim = next(
        trim for trim in plan.applied_trims if trim.clip_id == 89
    )
    assert trim.trim_end_before_word_index == 6
    assert trim.force is True
    metrics = _golden_metrics(
        plan=plan,
        clips=clips,
        rms=rms,
        expected_words=(
            "Ola pessoal bem vindos ao VideoFlow Studio hoje "
            "A curva que compara o desempenho com o tempo gasto "
            "subiu quase que na vertical "
            "No final vamos comparar os resultados completos"
        ).split(),
    )
    assert metrics.lost_words == 0
    assert metrics.residual_silences_gt_600ms == 0


def test_auto_apply_blocks_low_coverage_groups_71_72_and_94(
    tmp_path: Path,
) -> None:
    info = _fake_media(tmp_path, total_frames=600)
    keep = _word_clip(
        70,
        "resultado diferente do projeto novo agora",
        0.0,
        2.0,
    )
    unique_71 = _word_clip(
        71,
        "planejamento estrategico sustentavel operacional completo",
        3.0,
        4.5,
    )
    unique_72 = _word_clip(
        72,
        "cronograma financeiro integrado validado com precisao",
        5.0,
        6.5,
    )
    unique_94 = _word_clip(
        94,
        "arquitetura resiliente observavel escalavel e segura",
        7.0,
        8.5,
    )
    clips = [keep, unique_71, unique_72, unique_94]
    rms = np.full(2000, -20.0, dtype=np.float64)
    build = planner_build._build_clip_plan(
        media=info,
        clips=clips,
        rms_db_10ms=rms,
    )
    build.plan = build.plan.model_copy(
        update={
            "residual_repetitions": [
                models.ResidualRepetition(
                    kind="similar_sentence",
                    sentence_ids=[71, 72, 70],
                    snippet="grupo de baixa cobertura",
                    similarity=0.9,
                    suggested_action={"drop_clip_ids": [71, 72]},
                ),
                models.ResidualRepetition(
                    kind="boundary_overlap",
                    sentence_ids=[94, 70],
                    snippet="clip unico de baixa cobertura",
                    similarity=0.9,
                    suggested_action={"drop_clip_ids": [94]},
                ),
            ]
        }
    )
    applied = planner_build._auto_apply_safe_actions(
        build,
        build_kwargs={
            "media": info,
            "clips": clips,
            "rms_db_10ms": rms,
        },
        base_drop=[],
        base_trims=[],
    )
    for clip_id in (71, 72, 94):
        assert clip_id not in applied.plan.dropped_clip_ids
    assert applied.plan.destructive_drop_warnings == []
    assert not any(
        str(item.get("warning", "")).endswith(
            "destructive_drop_unconfirmed"
        )
        for item in applied.plan.auto_applied_actions
    )
