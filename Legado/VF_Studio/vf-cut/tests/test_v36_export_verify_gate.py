from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from vf_cut import mcp_server, models, planner, verify


def _source(tmp_path: Path) -> Path:
    path = tmp_path / "source.mp4"
    path.write_bytes(b"vf-cut source fixture")
    return path


def _plan(tmp_path: Path) -> models.CutPlan:
    source = _source(tmp_path)
    clip = models.AtomicClip(
        clip_id=1,
        start_sample=models.seconds_to_samples(0.1),
        end_sample=models.seconds_to_samples(0.9),
        text="conteudo do clipe",
    )
    media = models.MediaInfo(
        path=str(source),
        duration_sec=1.0,
        width=640,
        height=360,
        fps_num=30,
        fps_den=1,
        sample_rate=48000,
        channels=2,
        total_frames=30,
        has_audio=True,
    )
    return planner.build_plan(
        media=media,
        clips=[clip],
        rms_db_10ms=np.full(100, -20.0, dtype=np.float64),
    )


def _write_plan(
    work: Path,
    plan: models.CutPlan,
    *,
    summary: models.VerifySummary | None = None,
) -> None:
    work.mkdir(parents=True, exist_ok=True)
    plan.verify_summary = summary
    (work / "cut_plan.json").write_text(
        plan.model_dump_json(indent=2),
        encoding="utf-8",
    )


def _valid_summary(
    plan: models.CutPlan,
    *,
    dead_silences: list[dict[str, object]] | None = None,
    heard_repetitions: list[dict[str, object]] | None = None,
) -> models.VerifySummary:
    dead = dead_silences or []
    repetitions = heard_repetitions or []
    return models.VerifySummary(
        dead_silences_count=len(dead),
        dead_silences=dead,
        heard_repetitions_count=len(repetitions),
        heard_repetitions=repetitions,
        plan_signature=verify.compute_plan_signature(plan),
    )


def _export(
    work: Path,
    tmp_path: Path,
    *,
    dry_run: bool = False,
) -> dict[str, object]:
    return mcp_server._export_impl(
        str(work),
        str(tmp_path / "exports"),
        ["kdenlive"],
        dry_run,
        require_verify=True,
    )


def test_public_cut_export_requires_verify_by_default() -> None:
    properties = mcp_server.cut_export.parameters["properties"]
    assert properties["require_verify"]["default"] is True


def test_export_blocks_when_verify_was_not_run(tmp_path: Path) -> None:
    work = tmp_path / "work"
    plan = _plan(tmp_path)
    _write_plan(work, plan)

    payload = _export(work, tmp_path)

    assert payload["ok"] is False
    assert payload["error_code"] == "verify_not_run"
    assert "fix_hint" in payload


def test_export_blocks_stale_verify_signature(tmp_path: Path) -> None:
    work = tmp_path / "work"
    plan = _plan(tmp_path)
    _write_plan(
        work,
        plan,
        summary=models.VerifySummary(plan_signature="stale"),
    )

    payload = _export(work, tmp_path)

    assert payload["ok"] is False
    assert payload["error_code"] == "verify_not_run"


def test_export_blocks_pending_dead_silences(tmp_path: Path) -> None:
    work = tmp_path / "work"
    plan = _plan(tmp_path)
    summary = _valid_summary(
        plan,
        dead_silences=[{"edit_sec": 1.2, "duration_sec": 0.5}],
    )
    _write_plan(work, plan, summary=summary)

    payload = _export(work, tmp_path)

    assert payload["ok"] is False
    assert payload["error_code"] == "verify_issues_pending"
    assert payload["pending_dead_silences"]


def test_export_blocks_unconfirmed_heard_repetitions(tmp_path: Path) -> None:
    work = tmp_path / "work"
    plan = _plan(tmp_path)
    summary = _valid_summary(
        plan,
        heard_repetitions=[
            {"kind": "ngram_repeat", "clip_ids": [1], "words": "a b c"}
        ],
    )
    _write_plan(work, plan, summary=summary)

    payload = _export(work, tmp_path)

    assert payload["ok"] is False
    assert payload["error_code"] == "verify_issues_pending"
    assert payload["pending_heard_repetitions"]


def test_confirmed_keep_does_not_bypass_verify(tmp_path: Path) -> None:
    work = tmp_path / "work"
    plan = _plan(tmp_path)
    plan.confirmed_keep_clip_ids = [1]
    summary = _valid_summary(
        plan,
        heard_repetitions=[
            {"kind": "ngram_repeat", "clip_ids": [1], "words": "a b c"}
        ],
    )
    _write_plan(work, plan, summary=summary)

    payload = _export(work, tmp_path)

    assert payload["ok"] is False
    assert payload["error_code"] == "verify_issues_pending"


def test_export_allows_confirm_verify_clip(tmp_path: Path) -> None:
    work = tmp_path / "work"
    plan = _plan(tmp_path)
    plan.confirm_verify_clip_ids = [1]
    summary = _valid_summary(
        plan,
        heard_repetitions=[
            {"kind": "ngram_repeat", "clip_ids": [1], "words": "a b c"}
        ],
    )
    _write_plan(work, plan, summary=summary)

    payload = _export(work, tmp_path)

    assert payload["ok"] is True
    assert payload["outputs"][0]["valid"] is True
    assert payload["confirm_verify_clip_ids"] == [1]
    assert payload["confirmed_keep_clip_ids"] == []


def test_export_dry_run_skips_verify_gate(tmp_path: Path) -> None:
    work = tmp_path / "work"
    plan = _plan(tmp_path)
    _write_plan(work, plan)

    payload = _export(work, tmp_path, dry_run=True)

    assert payload["ok"] is True
    assert payload["dry_run"] is True


def test_verify_passed_requires_signature_and_no_pending(tmp_path: Path) -> None:
    plan = _plan(tmp_path)
    plan.verify_summary = _valid_summary(plan)
    assert mcp_server._verify_passed(plan) is True

    plan.verify_summary = None
    assert mcp_server._verify_passed(plan) is False

    plan.verify_summary = _valid_summary(
        plan,
        dead_silences=[{"edit_sec": 1.0, "duration_sec": 0.5}],
    )
    assert mcp_server._verify_passed(plan) is False


def test_cut_plan_rejects_excision_without_word_proof(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="expected_start_word"):
        mcp_server._plan_impl(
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
            False,
            require_full_read=False,
            require_trim_words=True,
            add_trim_clips=[
                {
                    "clip_id": 1,
                    "excise_ranges": [
                        {
                            "start_word_index": 0,
                            "end_before_word_index": 2,
                        }
                    ],
                }
            ],
        )
