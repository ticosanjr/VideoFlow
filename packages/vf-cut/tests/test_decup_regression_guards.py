from __future__ import annotations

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


def test_confirmed_drop_suppresses_take_inversion_warning() -> None:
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
    assert not any(
        warning.clip_id == 106 and "Inversão de take" in warning.note
        for warning in confirmed
    )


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
        _word_clip(2, "delta epsilon", 1.5, 2.6),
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
                            "clip_id": 1,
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
