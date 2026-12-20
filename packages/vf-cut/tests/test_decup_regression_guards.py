from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from vf_cut import acoustic, mcp_server, models, planner, planner_build, planner_gates, verify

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
