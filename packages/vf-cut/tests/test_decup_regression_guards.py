from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
import wave
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from vf_core.decup_protocol import DecupRequest
from vf_core.video_cache import compute_video_fingerprint

from vf_cut import (
    acoustic,
    asr,
    cli,
    mcp_server,
    models,
    planner,
    planner_build,
    planner_gates,
    planner_reports,
    verify,
)

ROOT = Path(__file__).resolve().parents[1]

_ORPHAN_ENUM_CLIPS = {
    "enum": [
        (1, "primeiro passo revisar roteiro", 0.0, 2.0),
        (2, "segundo passo testar audio", 2.5, 4.5),
    ],
    "orphan": [
        (1, "vamos fazer de agora", 0.0, 2.0),
        (2, "outra frase unica aqui", 2.5, 4.0),
    ],
}


def _word_clip(
    clip_id: int,
    text: str,
    start_sec: float,
    end_sec: float,
) -> models.AtomicClip:
    tokens = text.split()
    step = (end_sec - start_sec) / max(1, len(tokens))
    words = [
        models.Word(
            index=index,
            text=token,
            start_sample=models.seconds_to_samples(start_sec + index * step),
            end_sample=models.seconds_to_samples(
                start_sec + (index + 1) * step
            ),
        )
        for index, token in enumerate(tokens)
    ]
    return models.AtomicClip(
        clip_id=clip_id,
        start_sample=models.seconds_to_samples(start_sec),
        end_sample=models.seconds_to_samples(end_sec),
        text=text,
        words=words,
    )


def _fake_media(tmp_path: Path, *, total_frames: int = 240) -> models.MediaInfo:
    tmp_path.mkdir(parents=True, exist_ok=True)
    source = tmp_path / "source.mp4"
    source.write_bytes(b"vf-cut phase2 source fixture")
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
    (work / "media.json").write_text(
        info.model_dump_json(indent=2),
        encoding="utf-8",
    )
    payload = {
        "language": "pt",
        "model_size": "large-v3",
        "asr_backend": "faster_whisper",
        "clips": [clip.model_dump(mode="json") for clip in clips],
    }
    (work / "transcript.json").write_text(
        json.dumps(payload),
        encoding="utf-8",
    )
    (work / "clips.json").write_text(
        json.dumps({"clips": payload["clips"]}),
        encoding="utf-8",
    )
    np.save(work / "rms_10ms.npy", np.full(1000, -20.0, dtype=np.float64))


def _synthetic_plan(tmp_path: Path) -> models.CutPlan:
    info = _fake_media(tmp_path)
    clips = [
        _word_clip(1, "primeiro assunto", 0.1, 0.9),
        _word_clip(2, "segundo topico", 1.1, 1.9),
    ]
    return planner.build_plan(
        media=info,
        clips=clips,
        rms_db_10ms=np.full(400, -20.0, dtype=np.float64),
        pad_before_ms=30,
        pad_after_ms=50,
        min_silence_ms=100,
        max_pause_ms=100,
    )


def _auto_apply_with_action(
    tmp_path: Path,
    clips: list[models.AtomicClip],
    action: dict[str, object],
    *,
    kind: str = "boundary_overlap",
    sentence_ids: list[int] | None = None,
    similarity: float = 1.0,
) -> Any:
    info = _fake_media(tmp_path)
    rms = np.full(1000, -20.0, dtype=np.float64)
    build = planner_build._build_clip_plan(
        media=info,
        clips=clips,
        rms_db_10ms=rms,
    )
    build.plan = build.plan.model_copy(
        update={
            "residual_repetitions": [
                models.ResidualRepetition(
                    kind=kind,
                    sentence_ids=sentence_ids
                    if sentence_ids is not None
                    else [clip.clip_id for clip in clips],
                    snippet="stub",
                    similarity=similarity,
                    suggested_action=action,
                )
            ]
        }
    )
    return planner_build._auto_apply_safe_actions(
        build,
        build_kwargs={
            "media": info,
            "clips": clips,
            "rms_db_10ms": rms,
        },
        base_drop=[],
        base_trims=[],
    )


def test_confirmed_drop_keeps_take_inversion_warning() -> None:
    earlier = _word_clip(
        105,
        "a empresa nao sabia do problema",
        0.0,
        2.0,
    )
    later = _word_clip(
        106,
        "a empresa nao sabia do problema e o advogado respondeu "
        "que o contrato tinha sido assinado",
        2.5,
        6.0,
    )

    unconfirmed = planner_gates._destructive_drop_warnings(
        [earlier, later],
        {106},
        {105},
        set(),
        source_clips=[earlier, later],
    )
    assert any(
        warning.clip_id == 106 and "Inversão de take" in warning.note
        for warning in unconfirmed
    )

    confirmed = planner_gates._destructive_drop_warnings(
        [earlier, later],
        {106},
        {105},
        {106},
        source_clips=[earlier, later],
    )
    assert any(
        warning.clip_id == 106 and "Inversão de take" in warning.note
        for warning in confirmed
    )


def test_confirmed_take_inversion_still_blocks_export(
    tmp_path: Path,
) -> None:
    earlier = _word_clip(
        1,
        "a empresa nao sabia do problema",
        0.0,
        2.0,
    )
    later = _word_clip(
        2,
        "a empresa nao sabia do problema e o advogado respondeu "
        "que o contrato tinha sido assinado",
        2.5,
        6.0,
    )
    info = _fake_media(tmp_path, total_frames=240)
    work = tmp_path / "work_inversion_export"
    _write_work_files(work, info, [earlier, later])

    payload = mcp_server._plan_impl(
        str(work),
        "balanced",
        "hard",
        120,
        True,
        None,
        None,
        None,
        None,
        True,
        False,
        False,
        discard_clip_ids=[2],
        confirm_drop_clip_ids=[2],
        require_full_read=False,
    )

    assert payload["ok"] is True
    assert payload["status"] == "needs_confirmation"
    warnings = payload["destructive_drop_warnings"]
    assert isinstance(warnings, list)
    assert any(
        warning["clip_id"] == 2
        and "Inversão de take" in warning["note"]
        for warning in warnings
    )

    export = mcp_server._export_impl(
        str(work),
        str(tmp_path / "exports"),
        ["preview"],
        dry_run=True,
    )
    assert export["ok"] is False
    assert export["error_code"] == "destructive_drop_unconfirmed"


def test_clean_plan_status_is_promoted_from_needs_review(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    plan = _synthetic_plan(tmp_path)
    plan = plan.model_copy(
        update={
            "review_flags": [
                models.ReviewFlag(
                    kind="non_speech_audio",
                    clip_ids=[2],
                    source_start_sec=1.1,
                    source_end_sec=1.9,
                    snippet="segundo topico",
                    note="non speech review",
                )
            ],
        }
    )
    plan = plan.model_copy(
        update={
            "verify_summary": models.VerifySummary(
                plan_signature=verify.compute_plan_signature(plan),
                dead_silences_count=0,
                dead_silences=[],
                heard_repetitions_count=0,
                heard_repetitions=[],
            )
        }
    )
    monkeypatch.setattr(
        mcp_server.planner,
        "build_cut_plan",
        lambda *args, **kwargs: plan,
    )

    payload = mcp_server._plan_impl(
        str(tmp_path),
        "balanced",
        "hard",
        120,
        True,
        None,
        None,
        None,
        None,
        True,
        False,
        True,
    )

    assert payload["ok"] is True
    assert payload["export_blocked"] is False
    assert payload["verify_passed"] is True
    assert payload["destructive_drop_warnings"] == []
    assert payload["residual_repetitions"] == []
    assert payload["status"] == "ok"
    assert payload["status"] != "needs_review"


def test_cli_plan_auto_applied_actions_matches_saved_plan(
    tmp_path: Path,
) -> None:
    info = _fake_media(tmp_path, total_frames=240)
    clips = [
        _word_clip(1, "frase repetida igual aqui", 0.0, 2.0),
        _word_clip(2, "frase repetida igual aqui completa", 2.5, 5.0),
        _word_clip(3, "fechamento unico do video", 5.5, 7.0),
    ]
    work = tmp_path / "work_auto_cli"
    _write_work_files(work, info, clips)

    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "vf_cut.cli",
            "plan",
            str(work),
            "--auto-apply-safe-actions",
            "--no-inspect-long-gaps",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    saved = json.loads(
        (work / "cut_plan.json").read_text(encoding="utf-8-sig")
    )
    assert payload["ok"] is True
    assert payload["auto_applied_actions"]
    assert payload["auto_applied_actions"] == saved["auto_applied_actions"]


def test_auto_apply_blocks_enumeration_and_orphan_connector(
    tmp_path: Path,
) -> None:
    enum_clips = [
        _word_clip(*spec)
        for spec in _ORPHAN_ENUM_CLIPS["enum"]
    ]
    enum_build = _auto_apply_with_action(
        tmp_path / "enum",
        enum_clips,
        {"drop_clip_ids": [1]},
        kind="boundary_overlap",
        sentence_ids=[1, 2],
        similarity=0.7,
    )
    assert enum_build.plan.dropped_clip_ids == []
    assert enum_build.plan.auto_applied_actions == []
    assert enum_build.plan.residual_repetitions
    assert (
        enum_build.plan.residual_repetitions[0].suggested_action or {}
    ).get("safe") is False

    orphan_clips = [
        _word_clip(*spec)
        for spec in _ORPHAN_ENUM_CLIPS["orphan"]
    ]
    orphan_build = _auto_apply_with_action(
        tmp_path / "orphan",
        orphan_clips,
        {
            "clip_id": 1,
            "trim_end_before_word_index": 3,
            "expected_end_before_word": "agora",
        },
        kind="aborted_clip",
        sentence_ids=[1],
        similarity=1.0,
    )
    assert orphan_build.plan.applied_trims == []
    assert orphan_build.plan.auto_applied_actions == []
    assert orphan_build.plan.residual_repetitions
    assert (
        orphan_build.plan.residual_repetitions[0].suggested_action or {}
    ).get("safe") is False


def test_acoustic_clamp_stretched_word_and_silent_audio() -> None:
    word = models.Word(
        index=0,
        text="palavra",
        start_sample=0,
        end_sample=3 * models.SAMPLE_RATE,
    )
    rms = np.full(300, -80.0, dtype=np.float64)
    rms[:50] = -20.0

    clamped = acoustic.clamp_stretched_word_bounds([word], rms)
    assert len(clamped) == 1
    assert clamped[0].end_sample == pytest.approx(
        50 * acoustic.BIN_SAMPLES
        + int(round(acoustic.STRETCHED_TAIL_RELEASE_SEC * models.SAMPLE_RATE)),
        abs=1,
    )
    assert clamped[0].end_sample < word.end_sample

    silent = np.full(300, -80.0, dtype=np.float64)
    unchanged = acoustic.clamp_stretched_word_bounds([word], silent)
    assert unchanged[0].end_sample == word.end_sample

    short_pause_word = models.Word(
        index=1,
        text="dados",
        start_sample=0,
        end_sample=30 * acoustic.BIN_SAMPLES,
    )
    short_pause_rms = np.full(60, -80.0, dtype=np.float64)
    short_pause_rms[:10] = -20.0
    short_pause_rms[31:36] = -25.0
    short_pause_word = short_pause_word.model_copy(
        update={"end_sample": 36 * acoustic.BIN_SAMPLES}
    )
    preserved = acoustic.clamp_stretched_word_bounds(
        [short_pause_word], short_pause_rms
    )
    assert preserved[0].end_sample == short_pause_word.end_sample


def _write_verify_wav(work: Path, seconds: float = 10.0) -> Path:
    path = work / "analysis_16k.wav"
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(16000)
        handle.writeframes(
            np.zeros(int(seconds * 16000), dtype="<i2").tobytes()
        )
    return path


def test_phase2_rhetorical_parallel_list_not_internal_restart() -> None:
    clip = _word_clip(
        51,
        "Todos os modelos, todos os big techs, todos os grandes",
        0.0,
        4.0,
    ).model_copy(update={"flags": ["INTERNAL_RESTART"]})

    assert (
        planner_gates._internal_restart_residuals([clip], set()) == []
    )
    assert planner_gates._is_rhetorical_parallelism(
        ["todos", "os", "modelos"],
        ["todos", "os", "big", "techs"],
    )
    assert planner_gates._is_rhetorical_parallelism(
        ["cada", "modelo", "diferente"],
        ["cada", "empresa", "gigante"],
    )


def test_phase2_ungrammatical_excise_seam_is_blocked(
    tmp_path: Path,
) -> None:
    clip = _word_clip(
        51,
        "Ele ficou muito mais focado em tarefas",
        0.0,
        4.0,
    )
    action = {
        "clip_id": 51,
        "excise_ranges": [
            {
                "start_word_index": 4,
                "end_before_word_index": 5,
                "expected_start_word": "focado",
                "expected_end_before_word": "em",
                "force": True,
            }
        ],
    }
    validated = planner_gates._validate_suggested_action(
        dict(action),
        {51: clip},
    )
    assert validated is not None
    assert validated["safe"] is False
    assert validated["reason"] == "ungrammatical_seam"
    assert (
        planner_gates._auto_apply_action_safety(action, [clip])
        == "ungrammatical_seam"
    )

    other = _word_clip(52, "outro trecho unico agora", 4.5, 7.0)
    build = _auto_apply_with_action(
        tmp_path,
        [clip, other],
        dict(action),
        kind="internal_restart",
        sentence_ids=[51],
    )
    assert build.plan.applied_trims == []
    assert build.plan.auto_applied_actions == []
    blocked = build.plan.residual_repetitions[0].suggested_action or {}
    assert blocked.get("safe") is False
    assert blocked.get("reason") == "ungrammatical_seam"


def test_phase2_keep_last_take_annotation_and_continuity_suppression(
    tmp_path: Path,
) -> None:
    first = _word_clip(
        11,
        "essa mesma frase completa aqui",
        2.2,
        4.2,
    ).model_copy(update={"retake_group": 3})
    keeper = _word_clip(
        12,
        "essa mesma frase completa aqui",
        4.5,
        6.5,
    ).model_copy(update={"retake_group": 3})

    residuals = planner_gates._containment_residuals(
        [first, keeper],
        set(),
    )
    containment = [
        item
        for item in residuals
        if item.kind == "containment_retake"
    ]
    assert containment
    action = containment[0].suggested_action or {}
    assert action.get("keep_last_take") is True
    assert action.get("keep_last_take_clip_id") == 12
    assert action.get("drop_clip_ids") == [11]

    previous = _word_clip(
        10,
        "introducao completa do assunto.",
        0.0,
        2.0,
    )
    warnings = planner_gates._broken_continuity_warnings(
        [previous, first, keeper],
        {11},
    )
    assert warnings == []

    info = _fake_media(tmp_path, total_frames=360)
    clips = [
        _word_clip(10, "introducao completa do assunto.", 0.0, 2.0),
        _word_clip(
            11,
            "essa mesma frase completa aqui",
            2.2,
            4.2,
        ).model_copy(update={"retake_group": 3}),
        _word_clip(
            12,
            "essa mesma frase completa aqui",
            4.5,
            6.5,
        ).model_copy(update={"retake_group": 3}),
    ]
    work = tmp_path / "work_retakes"
    _write_work_files(work, info, clips)
    plan = planner.build_cut_plan(
        work,
        auto_drop_retakes=True,
        inspect_long_gaps=False,
    )
    assert 11 in plan.dropped_clip_ids
    assert 12 not in plan.dropped_clip_ids
    assert plan.stats.auto_dropped_retakes == 1
    assert plan.broken_continuity_warnings == []


def test_phase2_boundary_overlap_c21_c23_suggests_trim_end() -> None:
    left = _word_clip(
        21,
        "contexto longo antes do final muito mais em tarefas",
        0.0,
        4.0,
    )
    right = _word_clip(
        23,
        "muito mais em tarefas agora",
        4.2,
        7.0,
    )
    residuals, _warnings = planner._clip_gate(
        [left, right],
        {21, 23},
        set(),
    )
    overlap = next(
        item
        for item in residuals
        if item.kind == "boundary_overlap"
        and item.sentence_ids == [21, 23]
    )
    action = overlap.suggested_action or {}
    assert action.get("clip_id") == 21
    assert "trim_end_before_word_index" in action
    assert "drop_clip_ids" not in action


def test_phase2_verify_filters_low_confidence_and_missing_energy() -> None:
    low_confidence = [
        {
            "word": "casa",
            "start_sec": 0.0,
            "end_sec": 0.2,
            "probability": 0.9,
        },
        {
            "word": "casa",
            "start_sec": 0.5,
            "end_sec": 0.7,
            "probability": 0.2,
        },
    ]
    assert verify._heard_repetitions(low_confidence, []) == []

    sample_rate = verify.VERIFY_SAMPLE_RATE
    audio = np.zeros(3 * sample_rate, dtype=np.float32)
    times = np.arange(sample_rate) / sample_rate
    audio[:sample_rate] = (
        0.1 * np.sin(2 * np.pi * 440.0 * times)
    ).astype(np.float32)
    mapping = [
        {
            "edit_start_sample": 0,
            "edit_end_sample": 3 * sample_rate,
            "source_start_sample": 0,
            "source_end_sample": 3 * sample_rate,
            "clip_ids": [1],
        }
    ]
    heard = [
        {
            "word": "casa",
            "start_sec": 0.1,
            "end_sec": 0.3,
            "probability": 0.9,
        },
        {
            "word": "casa",
            "start_sec": 1.2,
            "end_sec": 1.4,
            "probability": 0.9,
        },
    ]
    assert (
        verify._heard_repetitions(
            heard,
            mapping,
            [],
            audio_16k=audio,
        )
        == []
    )
    audio[sample_rate : 2 * sample_rate] = audio[:sample_rate]
    repeated = verify._heard_repetitions(
        heard,
        mapping,
        [],
        audio_16k=audio,
    )
    assert repeated
    assert repeated[0]["suggested_action"]["safe"] is True


def test_phase2_post_verify_convergence_loop_applies_safe_actions(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    info = _fake_media(tmp_path, total_frames=300)
    clips = [
        _word_clip(1, "alfa beta gama delta", 0.0, 2.0),
        _word_clip(2, "outra fala unica aqui", 2.5, 4.5),
    ]
    work = tmp_path / "work_converge"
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
        repetitions: list[dict[str, object]] = []
        if len(calls) == 1:
            repetitions.append(
                {
                    "kind": "consecutive_word",
                    "words": "gama gama",
                    "snippet": "gama gama",
                    "edit_sec": 0.2,
                    "clip_ids": [1],
                    "status": "pending",
                    "safe": True,
                    "suggested_action": {
                        "clip_id": 1,
                        "trim_end_before_word_index": 2,
                        "expected_end_before_word": "gama",
                        "force": True,
                        "safe": True,
                    },
                }
            )
        return models.VerifySummary(
            heard_repetitions_count=len(repetitions),
            heard_repetitions=repetitions,
            plan_signature=signature,
            verify_report_path=str(work_dir / "verify_report.json"),
            verify_script_path=str(work_dir / "verify_script.md"),
        )

    monkeypatch.setattr(verify, "run_read_only_verify", fake_verify)
    plan = planner.build_cut_plan(
        work,
        verify_audio=True,
        auto_apply_safe_actions=True,
        inspect_long_gaps=False,
    )

    assert len(calls) == 2
    assert any(
        trim.clip_id == 1 and trim.trim_end_before_word_index == 2
        for trim in plan.applied_trims
    )
    assert plan.verify_summary is not None
    assert plan.verify_summary.heard_repetitions_count == 0
    assert any(
        isinstance(entry, dict)
        and isinstance(entry.get("action"), dict)
        and entry["action"].get("clip_id") == 1
        for entry in plan.auto_applied_actions
    )


def test_phase2_protocol_run_merge_and_review_summary(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    info = _fake_media(tmp_path, total_frames=300)
    clips = [
        _word_clip(1, "alfa beta gama delta", 0.0, 2.0),
        _word_clip(2, "outra fala unica aqui", 2.5, 4.5),
    ]
    work = tmp_path / "work_protocol"
    _write_work_files(work, info, clips)
    planner.build_cut_plan(work, clips=clips, inspect_long_gaps=False)
    fingerprint = compute_video_fingerprint(Path(info.path))
    (work / "job_state.json").write_text(
        json.dumps({"video_fingerprint": fingerprint}),
        encoding="utf-8",
    )
    work_verify_script = work / "verify_script.md"
    work_verify_script.write_text("# verify\n", encoding="utf-8")
    work_verify_report = work / "verify_report.json"
    work_verify_report.write_text("{}\n", encoding="utf-8")
    captured: list[dict[str, object]] = []

    def fake_analyze(
        _video_path: str,
        _work_dir: str,
        **_kwargs: object,
    ) -> dict[str, object]:
        return {"ok": True, "work_dir": str(work)}

    def fake_plan(work_dir: str, **kwargs: object) -> dict[str, object]:
        captured.append({"work_dir": work_dir, **kwargs})
        return {
            "ok": True,
            "plan_path": str(work / "cut_plan.json"),
            "verify_passed": False,
            "export_blocked": True,
            "blocking_reasons": [
                "verify_not_passed",
                "repetition_gate_failed",
            ],
            "residual_repetitions": [
                {
                    "kind": "internal_restart",
                    "sentence_ids": [index],
                    "snippet": f"rep {index}",
                }
                for index in range(1, 7)
            ],
            "pending_heard_repetitions": [
                {
                    "kind": "ngram_repeat",
                    "clip_ids": [8],
                    "words": "teste teste",
                }
            ],
            "destructive_drop_warnings": [
                {"clip_id": 9, "note": "conteudo unico"},
            ],
            "verify_summary": {
                "verify_report_path": str(work_verify_report),
                "verify_script_path": str(work_verify_script),
            },
        }

    monkeypatch.setattr(cli, "_analyze_impl", fake_analyze)
    monkeypatch.setattr(cli, "_plan_impl", fake_plan)
    request = DecupRequest(
        engine="vf_cut",
        video_path=info.path,
        work_dir=str(work),
        output_dir=str(tmp_path / "out_protocol"),
        update_mode="merge",
    )
    result = cli._run_protocol(request)

    assert result.status == "needs_review"
    assert result.ok is True
    assert result.blocking_reasons == [
        "verify_not_passed",
        "repetition_gate_failed",
    ]
    assert result.plan_path == str(work / "cut_plan.json")
    assert result.verify_report_path == str(work_verify_report)
    summary = result.review_summary
    assert summary["blocking_reasons"] == [
        "verify_not_passed",
        "repetition_gate_failed",
    ]
    assert summary["residual_repetitions_count"] == 6
    assert summary["heard_repetitions_count"] == 1
    assert summary["destructive_warnings_count"] == 1
    top = summary["top_pending_clips"]
    assert isinstance(top, list) and len(top) == 5
    assert all(
        isinstance(item, dict)
        and "clip_id" in item
        and item.get("reason")
        for item in top
    )
    assert summary["artifacts"] == {
        "cut_plan_path": str(work / "cut_plan.json"),
        "verify_report_path": str(work_verify_report),
        "verify_script_path": str(work_verify_script),
        "review_checklist_path": str(
            (work / "review_checklist.md").resolve()
        ),
    }
    assert captured[0]["update_mode"] == "merge"

    (work / "job_state.json").write_text(
        json.dumps({"video_fingerprint": "0" * 64}),
        encoding="utf-8",
    )
    replaced = cli._run_protocol(
        request.model_copy(
            update={"output_dir": str(tmp_path / "out_replace")}
        )
    )
    assert replaced.status == "needs_review"
    assert captured[-1]["update_mode"] == "replace"
    assert captured[-1]["discard_clip_ids"] == []


def test_review_checklist_and_patch_template_for_pending_items(
    tmp_path: Path,
) -> None:
    info = _fake_media(tmp_path, total_frames=600)
    clips = [
        _word_clip(1, "alfa beta gama", 0.0, 1.2),
        _word_clip(2, "delta epsilon gama", 1.5, 2.8),
    ]
    base = planner.build_plan(
        media=info,
        clips=clips,
        rms_db_10ms=np.full(1000, -20.0, dtype=np.float64),
        pad_before_ms=30,
        pad_after_ms=50,
        min_silence_ms=100,
        max_pause_ms=100,
    )
    plan = base.model_copy(
        update={
            "residual_repetitions": [
                models.ResidualRepetition(
                    kind="consecutive_word",
                    sentence_ids=[1],
                    snippet="alfa alfa",
                    similarity=1.0,
                    suggested_action={"drop_clip_ids": [1]},
                )
            ],
            "verify_summary": models.VerifySummary(
                dead_silences_count=1,
                dead_silences=[
                    {
                        "edit_sec": 0.8,
                        "duration_sec": 0.6,
                        "nearby_clip_ids": [1],
                    }
                ],
                heard_repetitions_count=1,
                heard_repetitions=[
                    {
                        "kind": "ngram_repeat",
                        "words": "beta gama",
                        "snippet": "beta gama",
                        "edit_sec": 0.9,
                        "clip_ids": [1],
                        "suggested_action": {
                            "clip_id": 2,
                            "trim_end_before_word_index": 2,
                            "expected_end_before_word": "gama",
                            "force": True,
                        },
                        "discard_range_suggestion": {
                            "start_sec": 0.4,
                            "end_sec": 1.1,
                            "reason": "verify_heard_repetition",
                        },
                    }
                ],
            ),
            "destructive_drop_warnings": [
                models.DestructiveDropWarning(
                    clip_id=2,
                    source_start_sec=1.5,
                    source_end_sec=2.5,
                    unique_content_words=2,
                    coverage_ratio=0.25,
                    text="delta epsilon",
                    note="confirmar descarte",
                )
            ],
            "broken_continuity_warnings": [
                models.BrokenContinuityWarning(
                    clip_id=2,
                    previous_kept_clip_id=1,
                    dropped_between_ids=[1],
                    starts_with="delta",
                    note="revisar continuidade",
                )
            ],
        }
    )
    work = tmp_path / "work_checklist"
    work.mkdir()
    checklist_path = planner_reports.write_review_checklist(
        work, plan, clips
    )
    assert checklist_path == work / "review_checklist.md"
    raw = checklist_path.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf")
    text = raw.decode("utf-8")
    assert "| clip_id |" in text
    assert "edit_sec" in text and "source_sec" in text
    assert re.search(r"\b\d{2}:\d{2}\.\d{2}\b", text)
    assert "C1" in text and "C2" in text
    assert "beta gama" in text
    assert "confirmar descarte" in text
    assert "revisar continuidade" in text
    assert "@review_patch_template.json" in text
    template_path = work / "review_patch_template.json"
    assert template_path.is_file()
    template = json.loads(template_path.read_text(encoding="utf-8"))
    assert template["update_mode"] == "merge"
    assert 1 in template["add_discard_clip_ids"]
    assert template["add_trim_clips"]
    assert any(
        item["start_sec"] == 0.4 and item["end_sec"] == 1.1
        for item in template["discard_ranges"]
    )
    assert template["review_items"]

    clean_work = tmp_path / "work_clean"
    clean_work.mkdir()
    clean_plan = base.model_copy(
        update={
            "residual_repetitions": [],
            "verify_summary": None,
            "destructive_drop_warnings": [],
            "broken_continuity_warnings": [],
        }
    )
    clean_path = planner_reports.write_review_checklist(
        clean_work, clean_plan, clips
    )
    clean_text = clean_path.read_text(encoding="utf-8")
    assert "Nenhuma pendência" in clean_text
    assert not (clean_work / "review_patch_template.json").exists()
    assert "| clip_id |" not in clean_text


def test_cli_plan_persists_gate_fields_and_preserves_balanced_in_merge(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    info = _fake_media(tmp_path, total_frames=240)
    clips = [
        _word_clip(1, "primeira fala unica", 0.0, 1.0),
        _word_clip(2, "segunda fala unica", 1.2, 2.2),
    ]
    work = tmp_path / "work_fields"
    _write_work_files(work, info, clips)
    assert (
        cli.main(
            [
                "plan",
                str(work),
                "--aggressiveness",
                "balanced",
                "--no-inspect-long-gaps",
            ]
        )
        == 0
    )
    first = json.loads(capsys.readouterr().out)
    assert first["profile_used"] == "balanced"
    saved = json.loads((work / "cut_plan.json").read_text(encoding="utf-8"))
    for key in (
        "profile_used",
        "verify_passed",
        "export_blocked",
        "blocking_reasons",
    ):
        assert key in saved
        assert saved[key] == first[key]

    assert (
        cli.main(
            [
                "plan",
                str(work),
                "--update-mode",
                "merge",
                "--no-inspect-long-gaps",
            ]
        )
        == 0
    )
    merged = json.loads(capsys.readouterr().out)
    assert merged["profile_used"] == "balanced"
    saved_after = json.loads(
        (work / "cut_plan.json").read_text(encoding="utf-8")
    )
    assert saved_after["aggressiveness"] == "balanced"
    assert saved_after["profile_used"] == "balanced"
    assert saved_after["verify_passed"] == merged["verify_passed"]
    assert saved_after["blocking_reasons"] == merged["blocking_reasons"]


def test_plan_persists_clean_verify_fields_and_cli_blocking_reasons(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    import wave as wav_module

    info = _fake_media(tmp_path, total_frames=240)
    clips = [
        _word_clip(1, "fala limpa sem repeticao", 0.0, 1.0),
        _word_clip(2, "outra frase distinta aqui", 1.2, 2.2),
    ]
    work = tmp_path / "work_verify_fields"
    _write_work_files(work, info, clips)
    with wav_module.open(str(work / "analysis_16k.wav"), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(16000)
        handle.writeframes(b"\x00\x00" * 16000)

    def fake_verify(plan, clips_in, audio, work_dir, **kwargs):
        del clips_in, audio, work_dir, kwargs
        return models.VerifySummary(
            plan_signature=verify.compute_plan_signature(plan),
            dead_silences_count=0,
            dead_silences=[],
            heard_repetitions_count=0,
            heard_repetitions=[],
        )

    monkeypatch.setattr(verify, "run_read_only_verify", fake_verify)
    assert (
        cli.main(
            [
                "plan",
                str(work),
                "--verify-audio",
                "--align-scope",
                "none",
                "--no-inspect-long-gaps",
            ]
        )
        == 0
    )
    payload = json.loads(capsys.readouterr().out)
    saved = json.loads((work / "cut_plan.json").read_text(encoding="utf-8"))
    assert payload["profile_used"] == "balanced"
    assert saved["profile_used"] == "balanced"
    assert payload["verify_passed"] is True
    assert saved["verify_passed"] is True
    assert payload["export_blocked"] is False
    assert saved["export_blocked"] is False
    assert payload["blocking_reasons"] == []
    assert saved["blocking_reasons"] == []

    details = cli._protocol_plan_details(
        {
            "ok": True,
            "status": "needs_review",
            "export_blocked": True,
            "blocking_reasons": [],
            "verify_passed": False,
            "residual_repetitions": [{"kind": "x", "sentence_ids": [1]}],
            "verify_summary": {
                "dead_silences_count": 2,
                "dead_silences": [{}, {}],
            },
        },
        work,
    )
    assert details[0]
    assert any(
        item.startswith("dead_silences=") for item in details[0]
    )


def test_cli_plan_align_scope_flags_and_none_skips_aligner(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    captured: dict[str, object] = {}

    def fake_plan(*args, **kwargs):
        captured.update(kwargs)
        return {"ok": True, "dry_run": True}

    monkeypatch.setattr(cli, "_plan_impl", fake_plan)
    assert cli.main(["plan", str(tmp_path), "--dry-run"]) == 0
    capsys.readouterr()
    assert captured["align_scope"] == "all_kept"
    assert cli.main(
        [
            "plan",
            str(tmp_path),
            "--dry-run",
            "--align-scope",
            "none",
        ]
    ) == 0
    capsys.readouterr()
    assert captured["align_scope"] == "none"

    info = _fake_media(tmp_path, total_frames=240)
    clips = [_word_clip(1, "fala para alinhar", 0.0, 1.0)]
    work = tmp_path / "work_align_none"
    _write_work_files(work, info, clips)
    with wave.open(str(work / "analysis_16k.wav"), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(16000)
        handle.writeframes(b"\x00\x00" * 16000)
    monkeypatch.setattr(
        planner.aligner,
        "align_clips_for_trims",
        lambda *args, **kwargs: (_ for _ in ()).throw(
            AssertionError("aligner must be skipped when align_scope=none")
        ),
    )
    plan = planner.build_cut_plan(
        work,
        align_scope="none",
        inspect_long_gaps=False,
    )
    assert plan.aligned_clip_ids == []


def test_verify_window_cache_hits_and_corruption_recovery(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from types import SimpleNamespace

    monkeypatch.setattr(verify, "detect_cuda_available", lambda: False)

    class _CountingModel:
        def __init__(self) -> None:
            self.calls = 0

        def transcribe(self, audio, **kwargs):
            del audio, kwargs
            self.calls += 1
            segment = SimpleNamespace(
                start=0.0,
                end=0.2,
                text="ola mundo",
                words=[
                    SimpleNamespace(
                        word="ola",
                        start=0.0,
                        end=0.1,
                        probability=0.9,
                    ),
                    SimpleNamespace(
                        word="mundo",
                        start=0.1,
                        end=0.2,
                        probability=0.9,
                    ),
                ],
                compression_ratio=1.0,
                no_speech_prob=0.0,
            )
            info = SimpleNamespace(
                language="pt",
                language_probability=0.9,
                duration=0.2,
            )
            return iter([segment]), info

    plan = _synthetic_plan(tmp_path / "window")
    audio = np.full(8 * 16000, 0.05, dtype=np.float32)
    work = tmp_path / "window_cache_work"
    model = _CountingModel()
    factory = lambda *args, **kwargs: model  # noqa: E731

    first = verify.run_read_only_verify(
        plan,
        [],
        audio,
        work,
        model_factory=factory,
    )
    assert first.incremental_chunks_transcribed >= 1
    first_calls = model.calls
    window_cache_path = work / "verify_window_cache.json"
    assert window_cache_path.is_file()
    cache_payload = json.loads(window_cache_path.read_text(encoding="utf-8"))
    windows = cache_payload["windows"]
    assert windows
    for entry in windows.values():
        assert entry["model_name"] == "large-v3"
        assert len(entry["audio_sha_prefix"]) == 16
        assert entry["end_sample"] > entry["start_sample"]

    second = verify.run_read_only_verify(
        plan,
        [],
        audio,
        work,
        model_factory=factory,
    )
    assert second.incremental_chunks_reused >= 1
    assert model.calls == first_calls

    window_cache_path.write_text("{corrompido", encoding="utf-8")
    third = verify.run_read_only_verify(
        plan,
        [],
        audio,
        work,
        model_factory=factory,
    )
    assert third.incremental_chunks_transcribed >= 1
    assert model.calls > first_calls
    repaired = json.loads(window_cache_path.read_text(encoding="utf-8"))
    assert repaired["windows"]


def test_phase2_fluent_emphatic_and_parallel_lists_not_internal_restart() -> None:
    emphatic = _word_clip(
        51,
        "o render ficou muito mais rápido, muito mais bonito",
        0.0,
        4.0,
    ).model_copy(update={"flags": ["INTERNAL_RESTART"]})
    assert planner_gates._internal_restart_residuals(
        [emphatic], set()
    ) == []

    parallel_list = _word_clip(
        52,
        "primeiro revisamos roteiro segundo ajustamos audio",
        4.5,
        8.5,
    ).model_copy(update={"flags": ["INTERNAL_RESTART"]})
    assert planner_gates._internal_restart_residuals(
        [parallel_list], set()
    ) == []


def test_phase2_trim_guard_preserves_start_and_moves_trailing_connector() -> None:
    start_clip = _word_clip(
        71,
        "texto anterior Um modelo completo Um modelo melhor",
        0.0,
        3.0,
    )
    start_validated = planner_gates._validate_suggested_action(
        {
            "clip_id": 71,
            "trim_start_at_word_index": 6,
            "expected_start_word": "modelo",
        },
        {71: start_clip},
    )
    assert start_validated is not None
    assert start_validated["trim_start_at_word_index"] == 6
    assert start_validated["expected_start_word"] == "modelo"

    end_clip = _word_clip(
        94,
        "Uma frase completa termina em Um modelo",
        3.5,
        6.0,
    )
    end_validated = planner_gates._validate_suggested_action(
        {
            "clip_id": 94,
            "trim_end_before_word_index": 6,
            "expected_end_before_word": "modelo",
        },
        {94: end_clip},
    )
    assert end_validated is not None
    assert end_validated["trim_end_before_word_index"] == 4
    assert end_validated["expected_end_before_word"] == "em"

    connector_clip = _word_clip(
        95,
        "o sistema precisa de ajuda agora",
        6.5,
        8.5,
    )
    connector_validated = planner_gates._validate_suggested_action(
        {
            "clip_id": 95,
            "trim_end_before_word_index": 4,
            "expected_end_before_word": "ajuda",
        },
        {95: connector_clip},
    )
    assert connector_validated is not None
    assert connector_validated["trim_end_before_word_index"] == 3
    assert connector_validated["expected_end_before_word"] == "de"


def test_phase2_c105_complete_take_allows_dropping_later_fragment() -> None:
    earlier = _word_clip(
        105,
        "A empresa não sabia do problema e o advogado respondeu "
        "que o contrato foi assinado.",
        0.0,
        6.0,
    )
    later = _word_clip(
        106,
        "A empresa não sabia do problema",
        6.2,
        8.0,
    )
    warnings = planner_gates._destructive_drop_warnings(
        [earlier, later],
        {106},
        {105},
        set(),
        source_clips=[earlier, later],
    )
    assert not any(
        warning.clip_id == 106 and "Inversão de take" in warning.note
        for warning in warnings
    )


def test_phase2_c101_c106_logical_junction_suppresses_aborted() -> None:
    left = _word_clip(
        101,
        "a gente não entendeu porque...",
        0.0,
        2.0,
    )
    right = _word_clip(
        106,
        "que o sistema falhou inteiro",
        2.2,
        4.2,
    )
    residuals, _warnings = planner._clip_gate(
        [left, right],
        {101, 106},
        set(),
    )
    assert not any(
        item.kind == "aborted_clip"
        and item.sentence_ids[0] == 101
        for item in residuals
    )

    far_right = _word_clip(
        106,
        "que o sistema falhou inteiro",
        3.0,
        5.0,
    )
    far_residuals, _warnings = planner._clip_gate(
        [left, far_right],
        {101, 106},
        set(),
    )
    assert any(
        item.kind == "aborted_clip"
        and item.sentence_ids[0] == 101
        for item in far_residuals
    )


def test_phase2_c101_c102_never_keeps_dropped_clip() -> None:
    dropped_keep = _word_clip(
        102,
        "mesma frase completa igual",
        2.5,
        4.5,
    ).model_copy(update={"retake_group": 7})
    target = _word_clip(
        100,
        "mesma frase completa igual",
        0.0,
        2.0,
    ).model_copy(update={"retake_group": 7})
    kept_alternative = _word_clip(
        101,
        "mesma frase completa igual",
        5.0,
        7.0,
    ).model_copy(update={"retake_group": 7})
    clips_by_id = {
        100: target,
        101: kept_alternative,
        102: dropped_keep,
    }
    annotated = planner_gates._annotate_keep_last_take_action(
        {"drop_clip_ids": [100]},
        clips_by_id,
        kept_ids={100, 101},
    )
    assert annotated is not None
    assert annotated.get("keep_last_take_clip_id") == 101
    assert annotated.get("keep_last_take_clip_id") != 102

    sanitized = planner_gates._annotate_keep_last_take_action(
        {
            "drop_clip_ids": [100],
            "keep_last_take": True,
            "keep_last_take_clip_id": 102,
        },
        clips_by_id,
        kept_ids={100, 101},
    )
    assert sanitized is not None
    assert sanitized.get("keep_last_take_clip_id") == 101


def test_phase2_c120_c121_fuzzy_retake_and_trim_chain_dedupe() -> None:
    c120 = _word_clip(120, "para agir agora", 0.0, 1.5)
    c121 = _word_clip(121, "Pra agir agora", 4.0, 5.5)
    residuals, _warnings = planner._clip_gate(
        [c120, c121],
        {120, 121},
        set(),
    )
    similar = next(
        item
        for item in residuals
        if item.kind == "similar_sentence"
        and item.sentence_ids == [120, 121]
    )
    assert similar.similarity >= 0.78

    repeated = _word_clip(
        130,
        "vamos testar tudo de novo vamos testar tudo de novo agora",
        6.0,
        10.0,
    ).model_copy(update={"flags": ["INTERNAL_RESTART"]})
    other = _word_clip(131, "outra fala unica por aqui", 10.5, 12.0)
    chain_residuals, _warnings = planner._clip_gate(
        [repeated, other],
        {130, 131},
        set(),
    )
    trim_signatures = [
        planner_gates._trim_action_signature(item.suggested_action)
        for item in chain_residuals
        if planner_gates._trim_action_signature(item.suggested_action)
        is not None
    ]
    assert len(trim_signatures) == len(set(trim_signatures))


def test_phase2_review_patch_template_only_active_kept_conflict_free(
    tmp_path: Path,
) -> None:
    info = _fake_media(tmp_path, total_frames=600)
    clips = [
        _word_clip(1, "alfa beta gama delta", 0.0, 1.5),
        _word_clip(2, "delta epsilon zeta", 1.7, 2.8),
        _word_clip(3, "theta iota kappa lambda", 3.0, 4.5),
    ]
    base = planner.build_plan(
        media=info,
        clips=clips,
        rms_db_10ms=np.full(1000, -20.0, dtype=np.float64),
        pad_before_ms=30,
        pad_after_ms=50,
        min_silence_ms=100,
        max_pause_ms=100,
    )
    plan = base.model_copy(
        update={
            "dropped_clip_ids": [2],
            "residual_repetitions": [
                models.ResidualRepetition(
                    kind="internal_restart",
                    sentence_ids=[1],
                    snippet="alfa | alfa",
                    similarity=1.0,
                    suggested_action={
                        "drop_clip_ids": [1],
                        "keep_last_take_clip_id": 2,
                    },
                ),
                models.ResidualRepetition(
                    kind="aborted_clip",
                    sentence_ids=[1],
                    snippet="alfa",
                    similarity=1.0,
                    suggested_action={
                        "clip_id": 1,
                        "trim_end_before_word_index": 2,
                        "expected_end_before_word": "gama",
                    },
                ),
                models.ResidualRepetition(
                    kind="aborted_clip",
                    sentence_ids=[2],
                    snippet="delta",
                    similarity=1.0,
                    suggested_action={"drop_clip_ids": [2]},
                ),
                models.ResidualRepetition(
                    kind="internal_restart",
                    sentence_ids=[3],
                    snippet="theta | theta",
                    similarity=1.0,
                    suggested_action={
                        "clip_id": 3,
                        "trim_end_before_word_index": 3,
                        "expected_end_before_word": "lambda",
                    },
                ),
                models.ResidualRepetition(
                    kind="aborted_clip",
                    sentence_ids=[3],
                    snippet="theta",
                    similarity=1.0,
                    suggested_action={
                        "clip_id": 3,
                        "trim_end_before_word_index": 2,
                        "expected_end_before_word": "kappa",
                    },
                ),
            ],
            "verify_summary": models.VerifySummary(
                dead_silences_count=0,
                dead_silences=[],
                heard_repetitions_count=2,
                heard_repetitions=[
                    {
                        "kind": "ngram_repeat",
                        "words": "iota iota",
                        "snippet": "iota iota",
                        "edit_sec": 3.4,
                        "clip_ids": [3],
                        "discard_range_suggestion": {
                            "start_sec": 3.1,
                            "end_sec": 3.4,
                            "reason": "verify_heard_repetition",
                        },
                    },
                    {
                        "kind": "ngram_repeat",
                        "words": "iota iota",
                        "snippet": "iota iota",
                        "edit_sec": 3.4,
                        "clip_ids": [3],
                        "discard_range_suggestion": {
                            "start_sec": 3.1,
                            "end_sec": 3.4,
                            "reason": "verify_heard_repetition",
                        },
                    },
                ],
            ),
        }
    )
    work = tmp_path / "work_patch_template"
    work.mkdir()
    stale_path = work / "review_patch_template.json"
    stale_path.write_text(
        json.dumps(
            {
                "add_discard_clip_ids": [17],
                "add_trim_clips": [
                    {"clip_id": 17, "trim_end_before_word_index": 1}
                ],
            }
        ),
        encoding="utf-8",
    )
    planner_reports.write_review_checklist(work, plan, clips)
    template = json.loads(stale_path.read_text(encoding="utf-8"))
    assert template["add_discard_clip_ids"] == [1]
    assert 2 not in template["add_discard_clip_ids"]
    assert all(
        trim["clip_id"] in {1, 3}
        for trim in template["add_trim_clips"]
    )
    assert all(
        trim["clip_id"] != 1 for trim in template["add_trim_clips"]
    )
    trims_for_3 = [
        trim for trim in template["add_trim_clips"]
        if trim["clip_id"] == 3
    ]
    assert len(trims_for_3) == 1
    assert template["discard_ranges"] == [
        {
            "start_sec": 3.1,
            "end_sec": 3.4,
            "reason": "verify_heard_repetition",
        }
    ]
    dumped = json.dumps(template, ensure_ascii=False)
    assert '"clip_id": 17' not in dumped
    assert '"keep_last_take_clip_id": 2' not in dumped

    clean_plan = plan.model_copy(
        update={
            "residual_repetitions": [],
            "verify_summary": None,
            "destructive_drop_warnings": [],
            "broken_continuity_warnings": [],
        }
    )
    planner_reports.write_review_checklist(work, clean_plan, clips)
    assert not stale_path.exists()


def test_phase2_review_patch_cli_dry_run_apply_and_rollback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    info = _fake_media(tmp_path, total_frames=300)
    clips = [
        _word_clip(1, "primeira fala unica", 0.0, 1.0),
        _word_clip(2, "segunda fala unica aqui", 1.2, 2.4),
        _word_clip(3, "terceira fala remover", 2.6, 3.8),
    ]
    work = tmp_path / "work_review_patch_cli"
    _write_work_files(work, info, clips)
    assert (
        cli.main(
            [
                "plan",
                str(work),
                "--no-inspect-long-gaps",
            ]
        )
        == 0
    )
    capsys.readouterr()
    plan_path = work / "cut_plan.json"
    before_apply = plan_path.read_bytes()
    patch = {
        "update_mode": "merge",
        "drop_clip_ids": [3],
        "trim_clips": [
            {
                "clip_id": 2,
                "trim_end_before_word_index": 3,
                "expected_end_before_word": "aqui",
                "force": True,
            }
        ],
        "confirm_verify_clip_ids": [1],
        "confirm_keep_clip_ids": [1],
    }
    patch_path = tmp_path / "review_patch.json"
    patch_path.write_text(
        json.dumps(patch, ensure_ascii=False),
        encoding="utf-16",
    )
    assert (
        cli.main(
            [
                "plan",
                str(work),
                "--review-patch",
                f"@{patch_path}",
                "--dry-run",
                "--no-inspect-long-gaps",
            ]
        )
        == 0
    )
    dry_payload = json.loads(capsys.readouterr().out)
    assert dry_payload["ok"] is True
    assert dry_payload["dry_run"] is True
    assert dry_payload["review_patch_diff"]["dry_run"] is True
    assert plan_path.read_bytes() == before_apply

    assert (
        cli.main(
            [
                "plan",
                str(work),
                "--review-patch",
                f"@{patch_path}",
                "--no-inspect-long-gaps",
            ]
        )
        == 0
    )
    applied = json.loads(capsys.readouterr().out)
    assert applied["ok"] is True
    saved = json.loads(plan_path.read_text(encoding="utf-8"))
    assert 3 in saved["dropped_clip_ids"]
    assert any(
        trim["clip_id"] == 2
        and trim["trim_end_before_word_index"] == 3
        for trim in saved["applied_trims"]
    )
    assert 1 in saved["confirm_verify_clip_ids"]
    assert 1 in saved["confirmed_keep_clip_ids"]
    original_patch_bytes = patch_path.read_bytes()
    expected_digest = hashlib.sha256(original_patch_bytes).hexdigest()
    archived_patch = Path(saved["review_patch_path"])
    assert archived_patch.is_file()
    assert archived_patch.parent == (work / "review_patches").resolve()
    assert archived_patch.name.startswith("review_patch_")
    assert archived_patch.name.endswith(".applied.json")
    assert archived_patch.name.split("_")[-1][:8] == expected_digest[:8]
    assert archived_patch.read_bytes() == original_patch_bytes
    assert saved["review_patch_sha256"] == expected_digest
    assert saved["revision_origin"] == "review_patch"
    assert applied["review_patch_path"] == str(archived_patch)
    assert applied["review_patch_sha256"] == expected_digest
    assert patch_path.is_file()
    assert patch_path.read_bytes() == original_patch_bytes

    applied_bytes = plan_path.read_bytes()
    invalid_patch = tmp_path / "invalid_patch.json"
    invalid_patch.write_text(
        json.dumps({"drop_clip_ids": [9999]}),
        encoding="utf-8",
    )
    assert (
        cli.main(
            [
                "plan",
                str(work),
                "--review-patch",
                f"@{invalid_patch}",
                "--no-inspect-long-gaps",
            ]
        )
        == 1
    )
    invalid_payload = json.loads(capsys.readouterr().out)
    assert invalid_payload["ok"] is False
    assert invalid_payload["error_code"] == "invalid_clip_id:9999"
    assert "invalid_clip_id:9999" in invalid_payload["error"]
    assert plan_path.read_bytes() == applied_bytes

    def breaking_plan(*_args: object, **_kwargs: object) -> dict[str, object]:
        plan_path.write_text('{"broken": true}', encoding="utf-8")
        raise RuntimeError("boom")

    monkeypatch.setattr(cli, "_plan_impl", breaking_plan)
    assert (
        cli.main(
            [
                "plan",
                str(work),
                "--review-patch",
                f"@{patch_path}",
                "--no-inspect-long-gaps",
            ]
        )
        == 1
    )
    rollback_payload = json.loads(capsys.readouterr().out)
    assert rollback_payload["ok"] is False
    assert plan_path.read_bytes() == applied_bytes
    assert archived_patch.is_file()
    assert patch_path.is_file()
    assert patch_path.read_bytes() == original_patch_bytes


def test_merge_persists_applied_discard_ranges_across_rounds(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    info = _fake_media(tmp_path, total_frames=300)
    clips = [
        _word_clip(1, "primeira fala unica", 0.0, 1.0),
        _word_clip(2, "segunda fala unica aqui", 1.2, 2.4),
        _word_clip(3, "terceira fala unica", 2.6, 3.8),
    ]
    work = tmp_path / "work_merge_ranges"
    _write_work_files(work, info, clips)
    initial_ranges = [
        {"start_sec": 0.20, "end_sec": 0.30, "reason": "manual_range"}
    ]
    assert (
        cli.main(
            [
                "plan",
                str(work),
                "--no-inspect-long-gaps",
                "--discard-ranges",
                json.dumps(initial_ranges),
            ]
        )
        == 0
    )
    capsys.readouterr()
    saved = json.loads(
        (work / "cut_plan.json").read_text(encoding="utf-8")
    )
    assert len(saved["applied_discard_ranges"]) == 1

    for extra in (
        {"start_sec": 1.30, "end_sec": 1.40, "reason": "manual_range"},
        {"start_sec": 2.70, "end_sec": 2.80, "reason": "manual_range"},
    ):
        assert (
            cli.main(
                [
                    "plan",
                    str(work),
                    "--update-mode",
                    "merge",
                    "--no-inspect-long-gaps",
                    "--discard-ranges",
                    json.dumps([extra]),
                ]
            )
            == 0
        )
        capsys.readouterr()
        saved = json.loads(
            (work / "cut_plan.json").read_text(encoding="utf-8")
        )
    assert (
        cli.main(
            [
                "plan",
                str(work),
                "--update-mode",
                "merge",
                "--no-inspect-long-gaps",
            ]
        )
        == 0
    )
    capsys.readouterr()
    saved = json.loads((work / "cut_plan.json").read_text(encoding="utf-8"))
    ranges = saved["applied_discard_ranges"]
    keys = [(item["start_sample"], item["end_sample"]) for item in ranges]
    assert len(keys) == len(set(keys)) == 3
    start_seconds = sorted(round(item["start_sec"], 2) for item in ranges)
    assert start_seconds == [0.2, 1.3, 2.7]


def test_protocol_needs_review_materializes_cache_and_resumes_hit(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    shared_root = tmp_path / "shared_video_cache"
    monkeypatch.setenv("VF_STUDIO_VIDEO_CACHE_DIR", str(shared_root))
    monkeypatch.delenv("VF_STUDIO_DISABLE_SHARED_CACHE", raising=False)
    info = _fake_media(tmp_path)
    clips = [_word_clip(1, "frase qualquer", 0.0, 1.0)]
    work_one = tmp_path / "work_one"
    _write_work_files(work_one, info, clips)
    _write_verify_wav(work_one)
    (work_one / "aligned_words.json").write_text(
        json.dumps({"version": "4.2", "entries": {}}),
        encoding="utf-8",
    )
    asr_dir = work_one / "asr_shared"
    asr_dir.mkdir()
    (asr_dir / "asr_fixture.json").write_text("{}\n", encoding="utf-8")

    analyze_calls: list[str] = []

    def fake_analyze(
        _video_path: str,
        work_dir: str = "",
        **_kwargs: object,
    ) -> dict[str, object]:
        analyze_calls.append(work_dir)
        return {
            "ok": True,
            "work_dir": work_dir,
            "cached": len(analyze_calls) > 1,
            "reused_from_shared_cache": len(analyze_calls) > 1,
            "language": "pt",
            "model_size": "large-v3",
            "asr_backend": "faster_whisper",
        }

    def fake_plan(
        work_dir: str,
        **_kwargs: object,
    ) -> dict[str, object]:
        work = Path(work_dir)
        plan_path = work / "cut_plan.json"
        plan_path.write_text("{}", encoding="utf-8")
        return {
            "ok": True,
            "status": "needs_review",
            "verify_passed": False,
            "export_blocked": True,
            "blocking_reasons": ["verify_not_passed"],
            "plan_path": str(plan_path),
            "verify_summary": {
                "verify_report_path": str(work / "verify_report.json")
            },
        }

    monkeypatch.setattr(cli, "_analyze_impl", fake_analyze)
    monkeypatch.setattr(cli, "_plan_impl", fake_plan)
    request = DecupRequest(
        engine="vf_cut",
        video_path=info.path,
        work_dir=str(work_one),
        output_dir=str(tmp_path / "out_one"),
        profile="balanced",
        auto_approve_clean=True,
        update_mode="merge",
    )
    first = cli._run_protocol(request)
    assert first.ok is True
    assert first.status == "needs_review"
    assert first.review_summary["analysis_cache_hit"] is False
    cache_dir = planner.shared_cut_cache_dir(info.path)
    assert (cache_dir / "analysis_16k.wav").is_file()
    assert (cache_dir / "rms_10ms.npy").is_file()
    assert (cache_dir / "aligned_words.json").is_file()
    assert (cache_dir / "asr_shared" / "asr_fixture.json").is_file()
    saved_first = json.loads(
        (work_one / "cut_plan.json").read_text(encoding="utf-8")
    )
    assert saved_first["analysis_cache_hit"] is False

    work_two = tmp_path / "work_two"
    second_request = request.model_copy(
        update={
            "work_dir": str(work_two),
            "output_dir": str(tmp_path / "out_two"),
        }
    )
    second = cli._run_protocol(second_request)
    assert second.ok is True
    assert second.status == "needs_review"
    assert second.review_summary["analysis_cache_hit"] is True
    assert second.review_summary["asr_cache_hit"] is True
    assert second.review_summary["decup_cache_hit"] is True
    assert (work_two / "analysis_16k.wav").is_file()
    assert (work_two / "rms_10ms.npy").is_file()
    assert (work_two / "aligned_words.json").is_file()
    assert (work_two / "asr_shared" / "asr_fixture.json").is_file()


def test_opening_block_protected_from_automatic_drop_without_retake(
    tmp_path: Path,
) -> None:
    info = _fake_media(tmp_path, total_frames=2400)
    opening = _word_clip(
        1,
        "abertura importante do video completo",
        1.8,
        5.5,
    )
    other = _word_clip(
        2,
        "outro assunto totalmente diferente aqui",
        18.0,
        21.0,
    )
    rms = np.full(8000, -20.0, dtype=np.float64)

    def _apply(clips: list[models.AtomicClip], action: dict[str, object]):
        build = planner_build._build_clip_plan(
            media=info,
            clips=clips,
            rms_db_10ms=rms,
        )
        build.plan = build.plan.model_copy(
            update={
                "residual_repetitions": [
                    models.ResidualRepetition(
                        kind="aborted_clip",
                        sentence_ids=[1],
                        snippet="abertura",
                        similarity=1.0,
                        suggested_action=action,
                    )
                ]
            }
        )
        return planner_build._auto_apply_safe_actions(
            build,
            build_kwargs={
                "media": info,
                "clips": clips,
                "rms_db_10ms": rms,
            },
            base_drop=[],
            base_trims=[],
        )

    blocked = _apply([opening, other], {"drop_clip_ids": [1]})
    assert 1 not in blocked.plan.dropped_clip_ids
    assert blocked.plan.auto_applied_actions == []
    blocked_action = (
        blocked.plan.residual_repetitions[0].suggested_action or {}
    )
    assert blocked_action.get("safe") is False
    assert blocked_action.get("reason") == "opening_content_protected"

    retake = _word_clip(
        2,
        "abertura importante do video completo",
        10.0,
        13.7,
    )
    allowed = _apply(
        [opening, retake],
        {
            "drop_clip_ids": [1],
            "keep_last_take": True,
            "keep_last_take_clip_id": 2,
        },
    )
    assert 1 in allowed.plan.dropped_clip_ids
    assert 2 not in allowed.plan.dropped_clip_ids


def test_phase1_opening_aborted_ellipsis_retake_auto_drops(
    tmp_path: Path,
) -> None:
    aborted = _word_clip(
        1,
        "Durante três anos o Vale do Silício martelou uma única...",
        0.2,
        2.0,
    )
    complete = _word_clip(
        2,
        "Durante três anos o Vale do Silício martelou uma única "
        "empresa e mudou tudo",
        2.2,
        5.0,
    )
    assert planner_build._opening_retake_proven(
        aborted, [aborted, complete]
    )
    warnings = planner_gates._destructive_drop_warnings(
        [aborted, complete],
        {1},
        {2},
        set(),
        source_clips=[aborted, complete],
    )
    assert warnings == []

    build = _auto_apply_with_action(
        tmp_path,
        [aborted, complete],
        {"drop_clip_ids": [1]},
        kind="aborted_clip",
        sentence_ids=[1],
    )
    assert 1 in build.plan.dropped_clip_ids
    assert build.plan.repetition_gate_passed is True
    assert build.plan.destructive_drop_warnings == []
    assert not any(
        item.kind == "paraphrase_warning"
        for item in build.plan.review_flags
    )


def test_phase1_rhetorical_intensifiers_not_internal_restart() -> None:
    text = "Ele ficou muito mais rápido e acertou muito mais"
    assert asr._detect_internal_restart(text) is False
    assert (
        planner._find_internal_restart_span(
            ["muito", "mais"], ["muito", "mais"]
        )
        is None
    )
    clip = _word_clip(51, text, 0.0, 2.0).model_copy(
        update={"flags": ["INTERNAL_RESTART"]}
    )
    assert planner_gates._internal_restart_residuals([clip], set()) == []
    residuals, warnings = planner_gates._clip_gate(
        [clip], {51}, set()
    )
    assert not any(item.kind == "internal_restart" for item in residuals)
    assert not any(flag.kind == "internal_restart" for flag in warnings)


def test_phase1_retake_105_106_converges_without_destructive_warning(
    tmp_path: Path,
) -> None:
    earlier = _word_clip(
        105,
        "A empresa não sabia do problema e o advogado respondeu",
        0.2,
        2.0,
    )
    later = _word_clip(
        106,
        "A empresa não sabia do problema e o advogado explicou",
        2.2,
        4.0,
    )
    info = _fake_media(tmp_path)
    rms = np.full(1000, -20.0, dtype=np.float64)
    build = planner_build._build_clip_plan(
        media=info,
        clips=[earlier, later],
        rms_db_10ms=rms,
    )
    similar = next(
        item
        for item in build.plan.residual_repetitions
        if item.kind == "similar_sentence"
        and item.sentence_ids == [105, 106]
    )
    assert similar.suggested_action
    applied = planner_build._auto_apply_safe_actions(
        build,
        build_kwargs={
            "media": info,
            "clips": [earlier, later],
            "rms_db_10ms": rms,
        },
        base_drop=[],
        base_trims=[],
    )
    assert applied.plan.repetition_gate_passed is True
    assert applied.plan.destructive_drop_warnings == []


def test_phase1_verify_rejects_false_positives_and_chunk_boundary(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    mapping = [
        {
            "edit_start_sample": 0,
            "edit_end_sample": 60 * 16000,
            "source_start_sample": 0,
            "source_end_sample": 60 * 16000,
            "clip_ids": [1],
        }
    ]

    def heard(text: str) -> list[dict[str, object]]:
        return [
            {
                "word": token,
                "start_sec": index * 0.2,
                "end_sec": index * 0.2 + 0.15,
            }
            for index, token in enumerate(text.split())
        ]

    contrast = verify._heard_repetitions(
        heard(
            "quem usa muito mais para trabalhar de quem usa muito "
            "mais para viver"
        ),
        mapping,
        [],
    )
    assert not any(
        item["kind"] in {"ngram_repeat", "fuzzy_restart"}
        for item in contrast
    )
    intensifier = verify._heard_repetitions(
        heard("ficou muito mais rápido e acertou muito mais"),
        mapping,
        [],
    )
    assert not any(
        item["kind"] in {"ngram_repeat", "fuzzy_restart", "consecutive_word"}
        and "muito" in str(item.get("words", ""))
        for item in intensifier
    )

    from types import SimpleNamespace

    monkeypatch.setattr(verify, "detect_cuda_available", lambda: False)

    class _BoundaryModel:
        def transcribe(self, audio: np.ndarray, **kwargs: object):
            del kwargs
            word = SimpleNamespace(
                word="fim",
                start=0.0,
                end=0.1,
                probability=0.9,
            )
            segment = SimpleNamespace(
                start=0.0,
                end=0.1,
                text="fim",
                words=[word],
                compression_ratio=1.0,
                no_speech_prob=0.0,
            )
            info = SimpleNamespace(
                language="pt",
                language_probability=0.9,
                duration=audio.size / 16000.0,
            )
            return iter([segment]), info

    boundary_mapping = [
        {
            "edit_start_sample": 0,
            "edit_end_sample": 20 * 16000,
            "source_start_sample": 0,
            "source_end_sample": 20 * 16000,
            "clip_ids": [1],
        },
        {
            "edit_start_sample": 20 * 16000,
            "edit_end_sample": 40 * 16000,
            "source_start_sample": 20 * 16000,
            "source_end_sample": 40 * 16000,
            "clip_ids": [1],
        },
    ]
    audio = np.full(40 * 16000, 0.05, dtype=np.float32)
    boundary_heard, _texts = verify._transcribe_stitched(
        audio,
        boundary_mapping,
        language="pt",
        model_size="tiny",
        asr_backend="faster_whisper",
        hotwords=None,
        model_factory=lambda *args, **kwargs: _BoundaryModel(),
    )
    assert len(boundary_heard) == 2
    assert (
        verify._heard_repetitions(
            boundary_heard, boundary_mapping, []
        )
        == []
    )


def test_phase1_verify_chunk_cache_reuses_and_recovers(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from types import SimpleNamespace

    monkeypatch.setattr(verify, "detect_cuda_available", lambda: False)

    class _CountingModel:
        def __init__(self) -> None:
            self.calls = 0

        def transcribe(self, audio: np.ndarray, **kwargs: object):
            del kwargs
            self.calls += 1
            word = SimpleNamespace(
                word="casa",
                start=0.0,
                end=0.1,
                probability=0.9,
            )
            segment = SimpleNamespace(
                start=0.0,
                end=0.1,
                text="casa",
                words=[word],
                compression_ratio=1.0,
                no_speech_prob=0.0,
            )
            info = SimpleNamespace(
                language="pt",
                language_probability=0.9,
                duration=audio.size / 16000.0,
            )
            return iter([segment]), info

    model = _CountingModel()
    factory = lambda *args, **kwargs: model  # noqa: E731
    plan = _synthetic_plan(tmp_path)
    audio = np.full(8 * 16000, 0.05, dtype=np.float32)
    work = tmp_path / "phase1_chunk_cache"
    first = verify.run_read_only_verify(
        plan, [], audio, work, model_factory=factory
    )
    assert first.incremental_chunks_transcribed >= 1
    cache_path = work / "verify_chunk_cache.json"
    assert cache_path.is_file()
    calls = model.calls
    second = verify.run_read_only_verify(
        plan, [], audio, work, model_factory=factory
    )
    assert second.incremental_chunks_reused >= 1
    assert second.incremental_chunks_transcribed == 0
    assert model.calls == calls

    cache_path.write_text("{corrompido", encoding="utf-8")
    third = verify.run_read_only_verify(
        plan, [], audio, work, model_factory=factory
    )
    assert third.incremental_chunks_transcribed >= 1
    assert model.calls > calls
    repaired = json.loads(cache_path.read_text(encoding="utf-8"))
    assert repaired["chunks"]


def test_phase1_silence_guard_eliminates_residual_above_600ms(
    tmp_path: Path,
) -> None:
    from vf_core.golden_benchmark import _detect_residual_silences

    media = _fake_media(tmp_path, total_frames=480)
    words = [
        models.Word(
            index=0,
            text="antes",
            start_sample=models.seconds_to_samples(3.2),
            end_sample=models.seconds_to_samples(3.4),
        ),
        models.Word(
            index=1,
            text="depois",
            start_sample=models.seconds_to_samples(4.28),
            end_sample=models.seconds_to_samples(4.5),
        ),
    ]
    clip = models.AtomicClip(
        clip_id=0,
        start_sample=models.seconds_to_samples(3.0),
        end_sample=models.seconds_to_samples(4.8),
        text="antes depois",
        words=words,
    )
    rms = np.full(1600, -20.0, dtype=np.float64)
    rms[:200] = -55.0
    rms[340:428] = -45.0

    plan = planner.build_plan(
        media=media,
        clips=[clip],
        rms_db_10ms=rms,
        auto_drop_hallucinations=False,
    )

    envelope = planner_reports.build_edited_audio_envelope(plan, rms)
    count, max_ms, _missing = _detect_residual_silences(
        envelope.rms_db_10ms,
        hop_ms=10,
        threshold_db=-42.0,
        max_residual_silence_ms=600,
        inclusive_limit=False,
    )
    assert count == 0
    assert max_ms <= 600
    assert len(plan.segments) >= 2
    guard = int(round(0.040 * models.SAMPLE_RATE))
    for word in words:
        covering = [
            segment
            for segment in plan.segments
            if segment.audio_source_in_sample < word.end_sample
            and segment.audio_source_out_sample > word.start_sample
        ]
        assert len(covering) == 1
        assert covering[0].audio_source_in_sample <= word.start_sample - guard
        assert covering[0].audio_source_out_sample >= word.end_sample + guard


def test_phase1_silent_non_speech_clip_is_not_left_as_silence_gap(
    tmp_path: Path,
) -> None:
    from vf_core.golden_benchmark import _detect_residual_silences

    media = _fake_media(tmp_path, total_frames=480)
    first = _word_clip(10, "primeira fala", 0.2, 1.0)
    second = _word_clip(11, "segunda fala", 3.0, 3.8)
    silent_noise = models.AtomicClip(
        clip_id=12,
        kind="non_speech_audio",
        start_sample=models.seconds_to_samples(1.5),
        end_sample=models.seconds_to_samples(2.66),
        flags=["NON_SPEECH_AUDIO"],
    )
    rms = np.full(1600, -20.0, dtype=np.float64)
    rms[150:266] = -60.0

    plan = planner.build_plan(
        media=media,
        clips=[first, silent_noise, second],
        rms_db_10ms=rms,
        auto_drop_hallucinations=False,
    )

    assert 12 in plan.dropped_clip_ids
    assert all(
        not (
            segment.audio_source_in_sample < silent_noise.end_sample
            and segment.audio_source_out_sample > silent_noise.start_sample
        )
        for segment in plan.segments
    )
    envelope = planner_reports.build_edited_audio_envelope(plan, rms)
    count, max_ms, _missing = _detect_residual_silences(
        envelope.rms_db_10ms,
        hop_ms=10,
        threshold_db=-42.0,
        max_residual_silence_ms=600,
        inclusive_limit=False,
    )
    assert count == 0
    assert max_ms <= 600


def test_phase1_auto_retake_guard_blocks_unique_words_and_flags_review(
    tmp_path: Path,
) -> None:
    media = _fake_media(tmp_path, total_frames=1200)
    prefix = " ".join(["que"] * 40)
    candidate = _word_clip(
        21,
        f"{prefix} unicórnio roxo",
        20.0,
        24.0,
    ).model_copy(update={"retake_group": 0})
    keeper = _word_clip(
        22,
        f"{prefix} fênix azul",
        26.0,
        30.0,
    ).model_copy(update={"retake_group": 0})
    rms = np.full(4000, -20.0, dtype=np.float64)

    plan = planner.build_plan(
        media=media,
        clips=[candidate, keeper],
        rms_db_10ms=rms,
        auto_drop_retakes=True,
        auto_drop_hallucinations=False,
    )

    assert 21 not in plan.dropped_clip_ids
    assert plan.stats.auto_dropped_retakes == 0
    assert any(
        flag.kind == "unique_word_recall_guard"
        and 21 in flag.clip_ids
        for flag in plan.review_flags
    )


def test_phase1_auto_apply_unique_drop_is_reverted_with_review_flag(
    tmp_path: Path,
) -> None:
    clips = [
        _word_clip(31, "insubstituível", 0.0, 1.0),
        _word_clip(32, "outra fala totalmente diferente", 2.2, 4.0),
    ]
    build = _auto_apply_with_action(
        tmp_path,
        clips,
        {"drop_clip_ids": [31]},
        kind="internal_restart",
    )

    assert 31 not in build.plan.dropped_clip_ids
    assert any(
        flag.kind == "unique_word_recall_guard"
        and 31 in flag.clip_ids
        for flag in build.plan.review_flags
    )
