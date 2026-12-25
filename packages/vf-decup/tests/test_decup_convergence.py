from __future__ import annotations

import json
import wave
from pathlib import Path

import numpy as np
import pytest
from vf_core.decup_protocol import DecupRequest

from vf_decup import cli, mcp_server, models, planner, verify

SAMPLE_RATE = models.SAMPLE_RATE


def _media(
    tmp_path: Path,
    *,
    total_frames: int = 300,
) -> models.MediaInfo:
    tmp_path.mkdir(parents=True, exist_ok=True)
    source = tmp_path / "source.mp4"
    source.write_bytes(b"vf-decup phase3 convergence fixture")
    duration_sec = total_frames / 30.0
    return models.MediaInfo(
        path=str(source),
        duration_sec=duration_sec,
        width=1920,
        height=1080,
        fps_num=30,
        fps_den=1,
        sample_rate=SAMPLE_RATE,
        channels=2,
        total_frames=total_frames,
        has_audio=True,
        audio_duration_samples=models.seconds_to_samples(duration_sec),
    )


def _node(
    word_id: int,
    text: str,
    start_sec: float,
    end_sec: float,
    *,
    clip_id: int,
    index_in_clip: int,
) -> models.WordNode:
    return models.WordNode(
        word_id=word_id,
        clip_id=clip_id,
        index_in_clip=index_in_clip,
        text=text,
        norm_text=text.lower(),
        phonetic_start_sample=models.seconds_to_samples(start_sec),
        phonetic_end_sample=models.seconds_to_samples(end_sec),
        acoustic_start_sample=models.seconds_to_samples(start_sec),
        acoustic_end_sample=models.seconds_to_samples(end_sec),
    )


def _clip_from_words(
    clip_id: int,
    words: list[models.WordNode],
) -> models.AtomicClip:
    return models.AtomicClip(
        clip_id=clip_id,
        start_sample=min(
            word.acoustic_start_sample for word in words
        ),
        end_sample=max(word.acoustic_end_sample for word in words),
        text=" ".join(word.text for word in words),
        words=[
            models.Word(
                index=index,
                text=word.text,
                start_sample=word.acoustic_start_sample,
                end_sample=word.acoustic_end_sample,
            )
            for index, word in enumerate(words)
        ],
    )


def _write_work(
    tmp_path: Path,
    media: models.MediaInfo,
    words: list[models.WordNode],
    clips: list[models.AtomicClip],
) -> Path:
    graph = models.WordGraph(
        duration_samples=media.duration_samples,
        noise_floor_db=-60.0,
        words=words,
        clips=clips,
    )
    work = tmp_path / "work"
    work.mkdir(parents=True, exist_ok=True)
    (work / "media.json").write_text(
        media.model_dump_json(), encoding="utf-8"
    )
    (work / "word_graph.json").write_text(
        graph.model_dump_json(), encoding="utf-8"
    )
    bins = max(1, graph.duration_samples // 480)
    np.save(
        work / "rms_10ms.npy",
        np.full(bins, -60.0, dtype=np.float64),
    )
    np.save(
        work / "hf_rms_10ms.npy",
        np.full(bins, -80.0, dtype=np.float64),
    )
    with wave.open(str(work / "analysis_16k.wav"), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(16000)
        handle.writeframes(b"\x00\x00" * 160000)
    return work


def _joint_graph(
    tmp_path: Path,
) -> tuple[models.MediaInfo, list[models.WordNode], list[models.AtomicClip], Path]:
    media = _media(tmp_path, total_frames=1500)
    specs: list[tuple[float, list[str]]] = [
        (13.0, ["alfa", "beta", "gama", "delta"]),
        (14.0, ["alfa", "beta", "gama", "zeta"]),
        (15.5, ["norte", "sul", "leste", "oeste"]),
        (16.5, ["norte", "sul", "leste", "nuvem"]),
        (19.0, ["eco", "eco", "final", "completo"]),
    ]
    words: list[models.WordNode] = []
    clips: list[models.AtomicClip] = []
    word_id = 0
    for clip_id, (start_sec, tokens) in enumerate(specs):
        clip_words: list[models.WordNode] = []
        for index, token in enumerate(tokens):
            word_start = start_sec + index * 0.12
            node = _node(
                word_id,
                token,
                word_start,
                word_start + 0.08,
                clip_id=clip_id,
                index_in_clip=index,
            )
            words.append(node)
            clip_words.append(node)
            word_id += 1
        clips.append(_clip_from_words(clip_id, clip_words))
    work = _write_work(tmp_path, media, words, clips)
    return media, words, clips, work


def _make_plan(tmp_path: Path) -> models.CutPlan:
    media = _media(tmp_path, total_frames=360)
    source_in = models.frame_to_sample(30, 30, 1)
    source_out = models.frame_to_sample(330, 30, 1)
    timeline_out = models.frame_to_sample(300, 30, 1)
    segment = models.CutSegment(
        clip_id="s1",
        source_in_frame=30,
        source_out_frame=330,
        timeline_in_frame=0,
        timeline_out_frame=300,
        audio_source_in_sample=source_in,
        audio_source_out_sample=source_out,
        audio_timeline_in_sample=0,
        audio_timeline_out_sample=timeline_out,
        fade_in_samples=0,
        fade_out_samples=0,
        first_word_start_sample=source_in,
        last_word_end_sample=source_out,
    )
    return models.CutPlan(
        source_path=media.path,
        media=media,
        aggressiveness="tight",
        spacing=models.resolve_spacing("tight"),
        cut_mode="hard",
        segments=[segment],
        removed_segments=[],
        total_timeline_samples=timeline_out,
        edited_duration_sec=timeline_out / SAMPLE_RATE,
    )


def test_joint_verify_and_residual_remediations_converge_post_verify(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _media_info, words, _clips, work = _joint_graph(tmp_path)
    initial = planner.build_cut_plan(
        work,
        auto_apply_safe_actions=True,
        auto_drop_hallucinations=False,
        inspect_long_gaps=False,
    )
    assert len(initial.residual_repetitions) == 2
    heard_one = {
        "kind": "ngram_repeat",
        "words": "eco eco",
        "clip_ids": ["s5"],
        "start_sec": 19.0,
        "end_sec": 19.28,
        "source_start_sec": 19.0,
        "source_end_sec": 19.08,
        "source_start_sample": models.seconds_to_samples(19.0),
        "source_end_sample": models.seconds_to_samples(19.08),
        "discard_range_suggestion": [19.0, 19.08],
        "suggested_action": {
            "action": "drop_words",
            "word_ids": [16],
            "reason": "ngram_repeat",
            "safe": True,
        },
        "status": "pending",
    }
    heard_two = {
        "kind": "ngram_repeat",
        "words": "eco final",
        "clip_ids": ["s5"],
        "start_sec": 19.12,
        "end_sec": 19.36,
        "discard_range_suggestion": [19.12, 19.20],
        "source_start_sec": 19.12,
        "source_end_sec": 19.20,
        "source_start_sample": models.seconds_to_samples(19.12),
        "source_end_sample": models.seconds_to_samples(19.20),
        "status": "pending",
    }
    dead_item = {
        "edit_sec": 18.2,
        "start_sec": 18.2,
        "end_sec": 18.8,
        "edited_start_sec": 18.2,
        "edited_end_sec": 18.8,
        "duration_sec": 0.6,
        "segment_id": "s4",
        "source_start_sec": 18.2,
        "source_end_sec": 18.8,
        "source_start_sample": models.seconds_to_samples(18.2),
        "source_end_sample": models.seconds_to_samples(18.8),
        "discard_range_suggestion": [18.2, 18.8],
    }
    calls: list[str] = []

    def fake_verify(
        plan: models.CutPlan,
        _graph: models.WordGraph,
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
                dead_silences=[dead_item],
                heard_repetitions_count=2,
                heard_repetitions=[heard_one, heard_two],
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
        auto_drop_hallucinations=False,
        inspect_long_gaps=False,
    )
    assert len(calls) >= 2
    assert plan.repetition_gate_passed is True
    assert plan.residual_repetitions == []
    assert plan.verify_passed is True
    assert plan.blocking_reasons == []
    assert plan.export_blocked is False
    assert plan.verify_summary is not None
    assert plan.verify_summary.dead_silences_count == 0
    assert plan.verify_summary.dead_silences == []
    assert plan.verify_summary.heard_repetitions_count == 0
    assert plan.verify_summary.heard_repetitions == []
    for word_id in (0, 1, 2, 3, 8, 9, 10, 11, 16):
        assert word_id in plan.dropped_word_ids
    reasons = {
        str(item.get("reason"))
        for item in plan.applied_discard_ranges
        if isinstance(item, dict)
    }
    assert "ngram_repeat" in reasons
    assert any(
        reason in {"auto_dead_silence_trim", "dead_silence"}
        for reason in reasons
    )
    assert any(
        entry.get("action") == "trim_dead_silence"
        for entry in plan.auto_applied_actions
    )
    assert any(
        entry.get("action") == "discard_range"
        for entry in plan.auto_applied_actions
    )
    assert len(words) >= 20


def test_verify_heard_items_emit_exact_source_coordinates(
    tmp_path: Path,
) -> None:
    plan = _make_plan(tmp_path)
    heard = [
        {"word": "no", "start_sec": 1.0, "end_sec": 1.1},
        {"word": "no", "start_sec": 1.4, "end_sec": 1.5},
        {"word": "oi", "start_sec": 2.0, "end_sec": 2.1},
        {"word": "tudo", "start_sec": 2.2, "end_sec": 2.3},
        {"word": "oi", "start_sec": 2.5, "end_sec": 2.6},
        {"word": "tudo", "start_sec": 2.7, "end_sec": 2.8},
    ]
    repetitions = verify._heard_repetitions(heard, plan)
    consecutive = next(
        item for item in repetitions if item["kind"] == "consecutive_word"
    )
    ngram = next(
        item for item in repetitions if item["kind"] == "ngram_repeat"
    )
    for item in (consecutive, ngram):
        assert {
            "source_start_sec",
            "source_end_sec",
            "source_start_sample",
            "source_end_sample",
            "discard_range_suggestion",
        } <= set(item)
        assert item["discard_range_suggestion"] == [
            item["source_start_sec"],
            item["source_end_sec"],
        ]
        assert int(item["source_end_sample"]) > int(
            item["source_start_sample"]
        )
        action = item["suggested_action"]
        assert action["action"] == "discard_range"
        assert action["source_start_sample"] == item["source_start_sample"]
        assert action["source_end_sample"] == item["source_end_sample"]
        # Plan segment maps edit 0 -> source 1 s.
        assert float(item["source_start_sec"]) >= 1.0
    assert float(consecutive["source_start_sec"]) == pytest.approx(
        2.0, abs=1e-3
    )
    assert float(ngram["source_start_sec"]) == pytest.approx(
        3.0, abs=1e-3
    )


def test_patch_builder_dead_margin_residual_bypass_and_invalid_range(
    tmp_path: Path,
) -> None:
    media = _media(tmp_path)
    words = [
        _node(0, "alfa", 1.0, 1.1, clip_id=0, index_in_clip=0),
        _node(1, "beta", 1.5, 1.6, clip_id=0, index_in_clip=1),
        _node(2, "gama", 2.5, 2.6, clip_id=0, index_in_clip=2),
    ]
    clip = _clip_from_words(0, words)
    graph = models.WordGraph(
        duration_samples=media.duration_samples,
        words=words,
        clips=[clip],
    )
    plan = models.CutPlan(
        source_path=media.path,
        media=media,
        aggressiveness="tight",
        spacing=models.resolve_spacing("tight"),
        cut_mode="hard",
        segments=[
            models.CutSegment(
                clip_id="s1",
                source_in_frame=30,
                source_out_frame=60,
                timeline_in_frame=0,
                timeline_out_frame=30,
                audio_source_in_sample=models.seconds_to_samples(1.0),
                audio_source_out_sample=models.seconds_to_samples(2.0),
                audio_timeline_in_sample=0,
                audio_timeline_out_sample=models.seconds_to_samples(1.0),
                fade_in_samples=0,
                fade_out_samples=0,
                first_word_start_sample=models.seconds_to_samples(1.0),
                last_word_end_sample=models.seconds_to_samples(1.6),
            )
        ],
        total_timeline_samples=models.seconds_to_samples(1.0),
        edited_duration_sec=1.0,
        residual_repetitions=[
            models.ResidualRepetition(
                kind="ngram_repeat",
                sentence_ids=[0],
                word_refs=[{"word_id": 1, "clip_id": 0}],
                snippet="beta beta",
                suggested_action={
                    "action": "drop_words",
                    "word_ids": [1],
                    "reason": "ngram_repeat",
                },
            )
        ],
    )
    report = models.VerifySummary(
        dead_silences_count=1,
        dead_silences=[
            {
                "source_start_sec": 1.0,
                "source_end_sec": 1.6,
                "source_start_sample": models.seconds_to_samples(1.0),
                "source_end_sample": models.seconds_to_samples(1.6),
                "discard_range_suggestion": [1.0, 1.6],
            }
        ],
        heard_repetitions_count=2,
        heard_repetitions=[
            {
                "kind": "ngram_repeat",
                "clip_ids": [0],
                "discard_range_suggestion": {
                    "start_sec": 2.0,
                    "end_sec": 1.0,
                },
                "autocorrection": True,
            },
            {
                "kind": "consecutive_word",
                "clip_ids": [0],
                "words": "alfa alfa",
                "discard_range_suggestion": [1.0, 1.1],
            },
        ],
    )
    patch = planner.build_verify_remediation_patch(plan, report, graph)
    assert patch["add_discard_word_ids"] == [1]
    assert patch["bypass_clip_ids"] == [0]
    assert patch["confirm_verify_clip_ids"] == []
    assert not patch["add_trim_clips"]
    dead_ranges = [
        item
        for item in patch["discard_ranges"]
        if item["reason"] == "dead_silence"
    ]
    assert dead_ranges == [
        {
            "start_sample": models.seconds_to_samples(1.16),
            "end_sample": models.seconds_to_samples(1.44),
            "start_sec": pytest.approx(1.16, abs=1e-6),
            "end_sec": pytest.approx(1.44, abs=1e-6),
            "reason": "dead_silence",
        }
    ]
    assert any(
        item["reason"] == "consecutive_word"
        and item["start_sec"] == pytest.approx(1.0)
        and item["end_sec"] == pytest.approx(1.1)
        for item in patch["discard_ranges"]
    )
    assert (
        "remediation_item_skipped:0:discard_range_inverted"
        in patch["warnings"]
    )


def test_granular_rollback_skips_only_conflicting_trim(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    media = _media(tmp_path)
    words: list[models.WordNode] = []
    clips: list[models.AtomicClip] = []
    word_id = 0
    for clip_id, tokens, start in (
        (0, ["alfa", "beta", "gama"], 1.0),
        (1, ["delta", "epsilon", "zeta"], 2.0),
        (2, ["fim", "completo", "aqui"], 3.0),
    ):
        clip_words: list[models.WordNode] = []
        for index, token in enumerate(tokens):
            node = _node(
                word_id,
                token,
                start + index * 0.15,
                start + index * 0.15 + 0.1,
                clip_id=clip_id,
                index_in_clip=index,
            )
            words.append(node)
            clip_words.append(node)
            word_id += 1
        clips.append(_clip_from_words(clip_id, clip_words))
    work = _write_work(tmp_path, media, words, clips)
    report = models.VerifySummary(
        heard_repetitions_count=3,
        heard_repetitions=[
            {
                "kind": "ngram_repeat",
                "clip_ids": ["s1"],
                "suggested_action": {
                    "clip_id": 0,
                    "trim_end_before_word_index": 1,
                    "expected_end_before_word": "WRONG",
                },
            },
            {
                "kind": "ngram_repeat",
                "clip_ids": ["s2"],
                "suggested_action": {
                    "clip_id": 1,
                    "trim_end_before_word_index": 2,
                    "expected_end_before_word": "zeta",
                    "force": True,
                },
            },
            {
                "kind": "ngram_repeat",
                "clip_ids": ["s3"],
                "suggested_action": {
                    "clip_id": 2,
                    "trim_start_at_word_index": 2,
                    "trim_end_before_word_index": 1,
                },
            },
        ],
    )
    base = planner.build_cut_plan(
        work,
        auto_drop_hallucinations=False,
        inspect_long_gaps=False,
    )
    graph = models.WordGraph.model_validate_json(
        (work / "word_graph.json").read_text(encoding="utf-8")
    )
    patch = planner.build_verify_remediation_patch(base, report, graph)
    assert patch["add_trim_clips"] == [
        {
            "clip_id": 1,
            "trim_end_before_word_index": 2,
            "expected_end_before_word": "zeta",
            "force": True,
        }
    ]
    assert (
        "remediation_item_skipped:0:trim_word_mismatch"
        in patch["warnings"]
    )
    assert (
        "remediation_item_skipped:2:trim_bounds_conflict"
        in patch["warnings"]
    )

    calls = 0

    def fake_verify(
        plan: models.CutPlan,
        _graph: models.WordGraph,
        _audio: np.ndarray,
        work_dir: Path,
        **kwargs: object,
    ) -> models.VerifySummary:
        nonlocal calls
        del kwargs
        calls += 1
        signature = verify.compute_plan_signature(plan)
        if calls == 1:
            return models.VerifySummary(
                heard_repetitions_count=3,
                heard_repetitions=list(report.heard_repetitions),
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
        auto_drop_hallucinations=False,
        inspect_long_gaps=False,
    )
    assert calls == 2
    assert len(plan.applied_trims) == 1
    assert plan.applied_trims[0].clip_id == 1
    assert plan.applied_trims[0].trim_end_before_word_index == 2
    warnings = [
        entry.get("warning")
        for entry in plan.auto_applied_actions
        if isinstance(entry, dict) and entry.get("skipped") is True
    ]
    assert "remediation_item_skipped:0:trim_word_mismatch" in warnings
    assert "remediation_item_skipped:2:trim_bounds_conflict" in warnings
    assert plan.verify_passed is True


def test_empty_graph_fails_closed_and_never_plans_empty_timeline(
    tmp_path: Path,
) -> None:
    media = _media(tmp_path)
    graph = models.WordGraph(
        duration_samples=media.duration_samples,
        words=[],
        clips=[],
    )
    plan = _make_plan(tmp_path).model_copy(
        update={"residual_repetitions": [], "segments": []}
    )
    patch = planner.build_verify_remediation_patch(
        plan, models.VerifySummary(), graph
    )
    assert patch["has_actions"] is False
    assert "word_graph_empty" in patch["warnings"]
    work = tmp_path / "empty_work"
    work.mkdir()
    (work / "media.json").write_text(
        media.model_dump_json(), encoding="utf-8"
    )
    (work / "word_graph.json").write_text(
        graph.model_dump_json(), encoding="utf-8"
    )
    np.save(work / "rms_10ms.npy", np.full(1000, -60.0))
    np.save(work / "hf_rms_10ms.npy", np.full(1000, -80.0))
    with pytest.raises(planner.PlannerError):
        planner.build_cut_plan(
            work, inspect_long_gaps=False
        )


def test_cli_protocol_loop_applies_patch_and_reports_convergence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    media, _words, _clips, work = _joint_graph(tmp_path)
    planner.build_cut_plan(
        work,
        auto_apply_safe_actions=False,
        auto_drop_hallucinations=False,
        inspect_long_gaps=False,
    )
    plan_path = work / "cut_plan.json"
    verify_report_path = work / "verify_report.json"
    video = Path(media.path)
    output = tmp_path / "out_cli"
    calls: list[dict[str, object]] = []
    applied_patches: list[dict[str, object]] = []

    def fake_run_impl(
        video_path: str,
        work_dir: str,
        output_dir: str,
        **kwargs: object,
    ) -> dict[str, object]:
        del video_path, output_dir
        calls.append(dict(kwargs))
        if len(calls) == 1:
            return {
                "ok": True,
                "protocol_version": "2.0",
                "status": "needs_review",
                "work_dir": work_dir,
                "plan": {
                    "ok": True,
                    "status": "needs_review",
                    "export_blocked": True,
                    "blocking_reasons": ["verify_not_passed"],
                    "plan_path": str(plan_path),
                    "verify_passed": False,
                    "repetition_gate_passed": True,
                    "residual_repetitions": [],
                    "pending_heard_repetitions": [
                        {
                            "kind": "ngram_repeat",
                            "words": "eco eco",
                            "clip_ids": ["s5"],
                            "start_sec": 19.0,
                            "end_sec": 19.2,
                            "discard_range_suggestion": [19.0, 19.08],
                            "suggested_action": {
                                "action": "drop_words",
                                "word_ids": [16],
                            },
                        }
                    ],
                    "destructive_drop_warnings": [],
                    "verify_summary": {
                        "plan_signature": "first-signature",
                        "verify_report_path": str(
                            verify_report_path
                        ),
                        "verify_script_path": str(
                            work / "verify_script.md"
                        ),
                        "heard_repetitions": [],
                    },
                },
                "export": None,
            }
        return {
            "ok": True,
            "protocol_version": "2.0",
            "status": "ok",
            "work_dir": work_dir,
            "plan": {
                "ok": True,
                "status": "ok",
                "export_blocked": False,
                "blocking_reasons": [],
                "plan_path": str(plan_path),
                "verify_passed": True,
                "repetition_gate_passed": True,
                "residual_repetitions": [],
                "pending_heard_repetitions": [],
                "destructive_drop_warnings": [],
                "verify_summary": {
                    "plan_signature": "clean-signature",
                    "verify_report_path": str(
                        verify_report_path
                    ),
                    "verify_script_path": str(
                        work / "verify_script.md"
                    ),
                },
            },
            "export": {"ok": True, "outputs": []},
        }

    def fake_apply_impl(
        work_dir: str, **kwargs: object
    ) -> dict[str, object]:
        applied_patches.append({"work_dir": work_dir, **kwargs})
        return {"ok": True}

    monkeypatch.setattr(cli, "_run_impl", fake_run_impl)
    monkeypatch.setattr(cli, "_apply_impl", fake_apply_impl)
    monkeypatch.setattr(
        cli.verify,
        "set_model_keep_loaded",
        lambda _value: None,
    )
    monkeypatch.setattr(cli.asr, "unload_asr_models", lambda: None)
    monkeypatch.setattr(
        cli, "unload_aligner_models", lambda: None
    )
    request = DecupRequest(
        engine="vf_decup",
        video_path=str(video),
        work_dir=str(work),
        output_dir=str(output),
        profile="balanced",
        auto_approve_clean=True,
        targets=["kdenlive"],
    )
    result = cli._run_protocol(request)
    assert result.ok is True
    assert result.status == "completed"
    assert result.convergence_status == "converged"
    assert result.review_summary["convergence_passes"] == 2
    assert len(calls) == 2
    assert len(applied_patches) == 1
    assert 16 in applied_patches[0]["drop_word_ids"]
    assert applied_patches[0]["mode"] == "merge"
    assert calls[0]["auto_clean"] is True


def test_protocol_best_effort_export_is_opt_in_and_strict_default_holds(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    media = _media(tmp_path)
    words = [
        _node(0, "alfa", 1.0, 1.1, clip_id=0, index_in_clip=0),
        _node(1, "beta", 1.2, 1.3, clip_id=0, index_in_clip=1),
    ]
    clip = _clip_from_words(0, words)
    work = _write_work(tmp_path, media, words, [clip])
    plan = planner.build_cut_plan(
        work,
        auto_drop_hallucinations=False,
        inspect_long_gaps=False,
    )
    plan = plan.model_copy(
        update={
            "verify_passed": False,
            "export_blocked": True,
            "blocking_reasons": ["verify_not_passed"],
        }
    )
    (work / "cut_plan.json").write_text(
        plan.model_dump_json(indent=2), encoding="utf-8"
    )
    (work / "verify_report.json").write_text(
        json.dumps({"dead_silences": [], "heard_repetitions": []}),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        cli.verify,
        "set_model_keep_loaded",
        lambda _value: None,
    )
    monkeypatch.setattr(cli.asr, "unload_asr_models", lambda: None)
    monkeypatch.setattr(
        cli, "unload_aligner_models", lambda: None
    )

    def fake_run_impl(
        video_path: str,
        work_dir: str,
        output_dir: str,
        **kwargs: object,
    ) -> dict[str, object]:
        del video_path, output_dir, kwargs
        return {
            "ok": True,
            "protocol_version": "2.0",
            "status": "needs_review",
            "work_dir": work_dir,
            "plan": {
                "ok": True,
                "status": "needs_review",
                "export_blocked": True,
                "blocking_reasons": ["verify_not_passed"],
                "plan_path": str(work / "cut_plan.json"),
                "verify_passed": False,
                "repetition_gate_passed": True,
                "residual_repetitions": [],
                "pending_heard_repetitions": [],
                "destructive_drop_warnings": [],
                "verify_summary": {
                    "plan_signature": "pending-signature",
                    "verify_report_path": str(
                        work / "verify_report.json"
                    ),
                    "verify_script_path": str(
                        work / "verify_script.md"
                    ),
                    "dead_silences": [],
                    "heard_repetitions": [],
                },
            },
            "export": None,
        }

    monkeypatch.setattr(cli, "_run_impl", fake_run_impl)
    strict_request = DecupRequest(
        engine="vf_decup",
        video_path=media.path,
        work_dir=str(work),
        output_dir=str(tmp_path / "out_strict"),
        profile="balanced",
        targets=["kdenlive"],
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
    assert (
        result.base_timeline_path
        and Path(result.base_timeline_path).is_file()
    )
    assert (
        result.edited_transcript_path
        and Path(result.edited_transcript_path).is_file()
    )
    assert result.kdenlive_path and Path(result.kdenlive_path).is_file()
    assert (work / "base_timeline.json").is_file()
    assert (work / "edited_transcript.json").is_file()
    assert (work / "job_state.json").is_file()
    saved = json.loads(
        (work / "cut_plan.json").read_text(encoding="utf-8")
    )
    assert "decup_exported_best_effort" in saved["blocking_reasons"]
    assert mcp_server.cut_export.parameters["properties"][
        "require_verify"
    ]["default"] is True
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
