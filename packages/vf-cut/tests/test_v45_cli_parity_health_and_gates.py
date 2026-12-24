from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from vf_cut import asr, cli, mcp_server, media, models, planner, planner_gates, verify
from vf_cut.planner_trims import PlannerError, _upsert_clip_trims

ROOT = Path(__file__).resolve().parents[1]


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


def _fake_media(tmp_path: Path) -> models.MediaInfo:
    source = tmp_path / "source.mp4"
    source.write_bytes(b"vf-cut v45 source fixture")
    return models.MediaInfo(
        path=str(source),
        duration_sec=4.0,
        width=640,
        height=360,
        fps_num=30,
        fps_den=1,
        sample_rate=48000,
        channels=2,
        total_frames=120,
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


def _excision(
    start: int,
    end: int,
    *,
    expected_start: str | None = None,
    expected_end: str | None = None,
) -> models.ClipExcision:
    return models.ClipExcision(
        start_word_index=start,
        end_before_word_index=end,
        expected_start_word=expected_start,
        expected_end_before_word=expected_end,
    )


def test_upsert_clip_trims_merges_fields_additively() -> None:
    base = [
        models.ClipTrim(
            clip_id=1,
            trim_start_at_word_index=2,
            expected_start_word="gama",
            excise_ranges=[_excision(3, 4, expected_start="delta")],
        )
    ]
    additions = [
        models.ClipTrim(
            clip_id=1,
            trim_end_before_word_index=6,
            expected_end_before_word="zeta",
            excise_ranges=[_excision(4, 6, expected_start="epsilon")],
            force=True,
        )
    ]

    merged = _upsert_clip_trims(base, additions)

    assert len(merged) == 1
    trim = merged[0]
    assert trim.trim_start_at_word_index == 2
    assert trim.expected_start_word == "gama"
    assert trim.trim_end_before_word_index == 6
    assert trim.expected_end_before_word == "zeta"
    assert trim.force is True
    assert [
        (item.start_word_index, item.end_before_word_index)
        for item in trim.excise_ranges
    ] == [(3, 4), (4, 6)]


def test_upsert_clip_trims_dedupes_and_overrides_per_field() -> None:
    excision = _excision(1, 2, expected_start="beta")
    base = [
        models.ClipTrim(
            clip_id=1,
            trim_start_at_word_index=1,
            expected_start_word="beta",
            excise_ranges=[excision],
        )
    ]
    additions = [
        models.ClipTrim(
            clip_id=1,
            trim_start_at_word_index=2,
            expected_start_word="gama",
            excise_ranges=[_excision(1, 2, expected_start="beta")],
        )
    ]

    merged = _upsert_clip_trims(base, additions)

    assert len(merged) == 1
    assert merged[0].trim_start_at_word_index == 2
    assert merged[0].expected_start_word == "gama"
    assert len(merged[0].excise_ranges) == 1


def test_upsert_clip_trims_rejects_overlapping_excisions() -> None:
    base = [
        models.ClipTrim(
            clip_id=1,
            excise_ranges=[_excision(1, 3)],
        )
    ]
    additions = [
        models.ClipTrim(
            clip_id=1,
            excise_ranges=[_excision(2, 4)],
        )
    ]

    with pytest.raises(PlannerError, match="overlapping_excisions"):
        _upsert_clip_trims(base, additions)


def test_validate_suggested_action_syncs_expected_words() -> None:
    clip = _word_clip(7, "alpha beta gama delta", 0.0, 2.0)
    clips_by_id = {7: clip}

    validated = planner_gates._validate_suggested_action(
        {
            "clip_id": 7,
            "trim_end_before_word_index": 2,
            "expected_end_before_word": "PALAVRA ERRADA",
        },
        clips_by_id,
    )
    assert validated is not None
    assert validated["expected_end_before_word"] == "gama"

    validated_excise = planner_gates._validate_suggested_action(
        {
            "clip_id": 7,
            "excise_ranges": [
                {
                    "start_word_index": 1,
                    "end_before_word_index": 3,
                    "expected_start_word": "x",
                    "expected_end_before_word": "y",
                }
            ],
        },
        clips_by_id,
    )
    assert validated_excise is not None
    excision = validated_excise["excise_ranges"][0]  # type: ignore[index]
    assert excision["expected_start_word"] == "beta"
    assert excision["expected_end_before_word"] == "delta"

    invalid = planner_gates._validate_suggested_action(
        {
            "clip_id": 7,
            "trim_start_at_word_index": 99,
            "expected_start_word": "alpha",
        },
        clips_by_id,
    )
    assert invalid is None

    keep_drop = planner_gates._validate_suggested_action(
        {"drop_clip_ids": [7]},
        clips_by_id,
    )
    assert keep_drop == {"drop_clip_ids": [7]}


def test_clip_gate_suggested_trims_match_clip_words() -> None:
    left = _word_clip(
        1,
        "o sistema novo chegou ao mercado hoje mesmo",
        0.0,
        4.0,
    )
    right = _word_clip(
        2,
        "sistema novo chegou ao mercado brasil agora",
        4.5,
        8.0,
    )

    residuals, _warnings = planner._clip_gate(
        [left, right],
        {1, 2},
        set(),
    )

    trim_residuals = [
        item
        for item in residuals
        if item.suggested_action
        and "trim_end_before_word_index" in item.suggested_action
    ]
    assert trim_residuals
    for residual in trim_residuals:
        action = residual.suggested_action or {}
        index = int(action["trim_end_before_word_index"])  # type: ignore[arg-type]
        assert action["expected_end_before_word"] == left.words[index].text


class _SampleModel:
    def __init__(self) -> None:
        self.audios: list[np.ndarray] = []

    def transcribe(self, audio, **_kwargs):
        self.audios.append(np.asarray(audio, dtype=np.float32).copy())
        return [SimpleNamespace(text="amostra de glossario")], SimpleNamespace(
            language="pt"
        )


def test_sample_clips_for_glossary_uses_five_anchors() -> None:
    clips = [
        models.AtomicClip(
            clip_id=index,
            start_sample=index * models.SAMPLE_RATE,
            end_sample=(index + 1) * models.SAMPLE_RATE,
            text=f"conteudo {index}",
        )
        for index in range(20)
    ]
    audio = np.zeros(20 * 16000, dtype=np.float32)
    for index, clip in enumerate(clips):
        start = (clip.start_sample * 16000) // models.SAMPLE_RATE
        end = (clip.end_sample * 16000) // models.SAMPLE_RATE
        audio[start:end] = (index + 1) / 100.0
    model = _SampleModel()

    result = asr.sample_clips_for_glossary(
        clips,
        audio,
        model_size="tiny",
        model_factory=lambda *args, **kwargs: model,
        max_slice_sec=2.0,
    )

    assert result["sample_sec"] == pytest.approx(10.8, abs=0.05)
    assert model.audios
    # 90% anchor (clip 18/19, amplitude 0.19/0.20) was sampled.
    assert float(np.max(model.audios[0])) >= 0.19


def test_post_transcript_glossary_candidates() -> None:
    clips = [
        _word_clip(
            1,
            "Ontem Sam Altman falou com a Anthropic sobre modelos. "
            "Ele falou ontem com investidores. A OpenAI lançou novidades.",
            0.0,
            3.0,
        ),
        _word_clip(
            2,
            "Sam Altman repetiu que a Anthropic lidera. "
            "O Brasil acompanha GPUs da Nvidia.",
            3.0,
            6.0,
        ),
        _word_clip(
            3,
            "Falamos de GPUs e GPUs outra vez com a Nvidia no Brasil.",
            6.0,
            9.0,
        ),
    ]

    candidates = asr.extract_post_transcript_glossary_candidates(
        clips,
        ["Anthropic"],
    )

    assert "Sam Altman" in candidates
    assert "OpenAI" in candidates
    assert "Nvidia" in candidates
    assert "Brasil" in candidates
    assert "GPUs" in candidates
    assert "Anthropic" not in candidates
    assert "Ontem" not in candidates

    capped = asr.extract_post_transcript_glossary_candidates(
        clips,
        ["Anthropic"],
        max_candidates=2,
    )
    assert len(capped) == 2


def test_verify_filters_isolated_terminal_echo() -> None:
    heard = [
        {"word": "acabou.", "start_sec": 0.0, "end_sec": 0.3},
        {"word": "Acabou", "start_sec": 0.5, "end_sec": 0.8},
        {"word": "reunião", "start_sec": 1.0, "end_sec": 1.3},
    ]
    items = verify._heard_repetitions(heard, [], [])
    assert not any(item["kind"] == "consecutive_word" for item in items)

    heard_repeat = [
        {"word": "acabou", "start_sec": 0.0, "end_sec": 0.3},
        {"word": "acabou", "start_sec": 0.5, "end_sec": 0.8},
        {"word": "reunião", "start_sec": 1.0, "end_sec": 1.3},
    ]
    items_repeat = verify._heard_repetitions(heard_repeat, [], [])
    assert any(
        item["kind"] == "consecutive_word" for item in items_repeat
    )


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


def test_split_verify_repetitions_pending_confirmed(
    tmp_path: Path,
) -> None:
    plan = _synthetic_plan(tmp_path)
    plan = plan.model_copy(
        update={
            "confirm_verify_clip_ids": [2],
            "verify_summary": models.VerifySummary(
                heard_repetitions_count=3,
                heard_repetitions=[
                    {"kind": "ngram_repeat", "clip_ids": [1]},
                    {"kind": "ngram_repeat", "clip_ids": [2]},
                    {
                        "kind": "ngram_repeat",
                        "clip_ids": [2],
                        "autocorrection": True,
                        "discard_range_suggestion": {
                            "start_sec": 1.0,
                            "end_sec": 2.0,
                        },
                    },
                ],
            ),
        }
    )

    pending, confirmed = mcp_server._split_verify_repetitions(plan)

    assert pending == [
        plan.verify_summary.heard_repetitions[0],  # type: ignore[union-attr]
        plan.verify_summary.heard_repetitions[2],  # type: ignore[union-attr]
    ]
    assert confirmed == [
        plan.verify_summary.heard_repetitions[1]  # type: ignore[union-attr]
    ]


def test_plan_impl_blocking_vs_advisory(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    plan = _synthetic_plan(tmp_path)
    plan = plan.model_copy(
        update={
            "repetition_gate_passed": False,
            "residual_repetitions": [
                models.ResidualRepetition(
                    kind="similar_sentence",
                    sentence_ids=[1, 2],
                    snippet="alpha beta | alpha beta",
                )
            ],
            "long_silent_gaps": [
                models.LongSilentGap(
                    source_start_sec=1.0,
                    source_end_sec=3.0,
                    duration_sec=2.0,
                    edit_sec=1.0,
                    visual_kind="unchecked",
                )
            ],
            "broken_continuity_warnings": [
                models.BrokenContinuityWarning(
                    clip_id=3,
                    starts_with="pronome sem sujeito",
                    note="revisar",
                )
            ],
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

    assert payload["export_blocked"] is True
    assert "repetition_gate_failed" in payload["blocking_reasons"]  # type: ignore[operator]
    assert "unchecked_long_silent_gaps" in payload["advisory_warnings"]  # type: ignore[operator]
    assert "broken_continuity_warnings" in payload["advisory_warnings"]  # type: ignore[operator]
    assert payload["unchecked_gaps_count"] == 1
    assert payload["pending_heard_repetitions"] == []
    assert payload["confirmed_heard_repetitions"] == []
    assert set(payload["report_paths"]) == {  # type: ignore[arg-type]
        "plan_path",
        "audit_path",
        "review_script_path",
        "csv_path",
        "dropped_clips_diff_path",
        "edited_transcript_path",
    }


def test_plan_impl_replace_dropped_previous_trims(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    previous = _synthetic_plan(tmp_path).model_copy(
        update={
            "applied_trims": [
                models.ClipTrim(
                    clip_id=1,
                    trim_end_before_word_index=1,
                    expected_end_before_word="assunto",
                ),
                models.ClipTrim(
                    clip_id=2,
                    trim_end_before_word_index=1,
                    expected_end_before_word="topico",
                ),
            ]
        }
    )
    (tmp_path / "cut_plan.json").write_text(
        previous.model_dump_json(), encoding="utf-8"
    )
    current = _synthetic_plan(tmp_path).model_copy(
        update={
            "applied_trims": [
                models.ClipTrim(
                    clip_id=1,
                    trim_end_before_word_index=1,
                    expected_end_before_word="assunto",
                )
            ]
        }
    )
    monkeypatch.setattr(
        mcp_server.planner,
        "build_cut_plan",
        lambda *args, **kwargs: current,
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
        update_mode="replace",
        trim_clips=[
            {
                "clip_id": 1,
                "trim_end_before_word_index": 1,
                "expected_end_before_word": "assunto",
            }
        ],
    )

    assert payload["replace_dropped_previous_trims"] == [2]
    assert "replace_dropped_previous_trims" in payload[  # type: ignore[operator]
        "advisory_warnings"
    ]
    assert "merge" in str(payload.get("fix_hint", ""))
    assert "add_trim_clips" in str(payload.get("fix_hint", ""))

    empty_dir = tmp_path / "sem plano anterior"
    empty_dir.mkdir()
    payload2 = mcp_server._plan_impl(
        str(empty_dir),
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
        update_mode="replace",
    )
    assert payload2["replace_dropped_previous_trims"] == []
    assert "replace_dropped_previous_trims" not in payload2[  # type: ignore[operator]
        "advisory_warnings"
    ]


def test_health_impl_fails_closed_when_probe_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        mcp_server.aligner,
        "aligner_status",
        lambda: {"ok": True, "reason": None},
    )
    monkeypatch.setattr(
        mcp_server.aligner,
        "probe_aligner",
        lambda: {"ok": False, "error": "boom"},
    )

    payload = mcp_server._health_impl()

    assert payload["ok"] is False
    assert payload["error_code"] == "aligner_probe_failed"
    assert "aligner_probe_failed" in payload["blocking_failures"]  # type: ignore[operator]


def test_health_impl_fails_closed_when_aligner_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        mcp_server.aligner,
        "aligner_status",
        lambda: {
            "ok": False,
            "reason": "optional_extra_align_not_installed",
        },
    )
    monkeypatch.setattr(
        mcp_server.aligner,
        "probe_aligner",
        lambda: {"ok": False, "error": None},
    )

    payload = mcp_server._health_impl(probe_aligner=False)

    assert payload["ok"] is False
    assert payload["error_code"] == "aligner_unavailable"
    assert payload["blocking_failures"] == ["aligner_unavailable"]


def test_cli_exit_code_aligns_with_ok(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(
        cli,
        "_health_impl",
        lambda *args, **kwargs: {"ok": True},
    )
    assert cli.main(["health"]) == 0
    capsys.readouterr()

    monkeypatch.setattr(
        cli,
        "_health_impl",
        lambda *args, **kwargs: {"ok": False},
    )
    assert cli.main(["health"]) == 1
    captured = capsys.readouterr()
    assert json.loads(captured.out)["ok"] is False


def _cli_run(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "vf_cut.cli", *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )


def test_cli_transcript_subcommand(tmp_path: Path) -> None:
    info = _fake_media(tmp_path)
    clips = [
        _word_clip(1, "primeiro assunto", 0.1, 0.9),
        _word_clip(2, "segundo topico", 1.1, 1.9),
    ]
    work = tmp_path / "work"
    _write_work_files(work, info, clips)

    result = _cli_run(
        "transcript",
        str(work),
        "--limit",
        "10",
        "--include-words",
    )

    assert result.returncode == 0, result.stderr
    assert "DeprecationWarning" not in result.stderr
    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    assert payload["total"] == 2
    assert payload["clips"][0]["text"] == "primeiro assunto"
    assert payload["clips"][0]["words"]


def test_cli_plan_trim_clips_at_file_pt_br(tmp_path: Path) -> None:
    info = _fake_media(tmp_path)
    clips = [
        _word_clip(1, "atenção reunião chegou hoje", 0.1, 1.5),
        _word_clip(2, "segundo topico", 1.7, 2.5),
    ]
    work = tmp_path / "work"
    _write_work_files(work, info, clips)
    trim_file = tmp_path / "trims.json"
    trim_file.write_text(
        json.dumps(
            [
                {
                    "clip_id": 1,
                    "trim_end_before_word_index": 2,
                    "expected_end_before_word": "chegou",
                    "force": True,
                }
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    result = _cli_run(
        "plan",
        str(work),
        "--dry-run",
        "--trim-clips",
        f"@{trim_file}",
    )

    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    assert [item["clip_id"] for item in payload["applied_trims"]] == [1]


def test_cli_missing_at_file_is_file_not_found(
    tmp_path: Path,
) -> None:
    info = _fake_media(tmp_path)
    work = tmp_path / "work"
    _write_work_files(
        work,
        info,
        [_word_clip(1, "primeiro assunto", 0.1, 0.9)],
    )

    result = _cli_run(
        "plan",
        str(work),
        "--dry-run",
        "--trim-clips",
        f"@{tmp_path / 'inexistente.json'}",
    )

    assert result.returncode == 1
    payload = json.loads(result.stdout)
    assert payload["ok"] is False
    assert payload["error_code"] == "file_not_found"


def test_export_kdenlive_stage_final_and_cleanup(
    tmp_path: Path,
    make_mp4,
) -> None:
    source = make_mp4("cleanup_case.mp4", seconds=1.0)
    info = media.probe_media(source)
    clips = [
        _word_clip(1, "primeiro assunto", 0.1, 0.45),
        _word_clip(2, "segundo topico", 0.5, 0.9),
    ]
    work = tmp_path / "work_cleanup"
    _write_work_files(work, info, clips)
    planner.build_cut_plan(
        work,
        clips=clips,
        pad_before_ms=30,
        pad_after_ms=50,
        min_silence_ms=100,
        max_pause_ms=100,
    )
    wav = work / "analysis_16k.wav"
    wav.write_bytes(b"analysis wav")

    output = tmp_path / "out_cleanup"
    payload = mcp_server._export_impl(
        str(work),
        str(output),
        ["kdenlive"],
        False,
        cleanup_analysis_wav=True,
    )

    assert payload["ok"] is True
    assert not wav.exists()
    stage = (
        output
        / "_dados"
        / "intermediarios"
        / "stages"
        / "cleanup_case_cut.kdenlive"
    )
    final = output / "cleanup_case_final.kdenlive"
    legacy = output / "cleanup_case_kdenlive.kdenlive"
    assert stage.is_file()
    assert final.is_file()
    assert not legacy.exists()
    assert stage.read_bytes() == final.read_bytes()
    assert payload["kdenlive_stage_path"] == str(stage)
    assert payload["kdenlive_final_path"] == str(final)

    # cleanup with the wav already gone is a safe no-op.
    payload_again = mcp_server._export_impl(
        str(work),
        str(output),
        ["kdenlive"],
        False,
        cleanup_analysis_wav=True,
    )
    assert payload_again["ok"] is True
    assert not wav.exists()


def _flagged_clip(
    clip_id: int,
    text: str,
    *,
    start_index: int = 0,
    flags: tuple[str, ...] = ("INTERNAL_RESTART",),
) -> models.AtomicClip:
    tokens = text.split()
    words = [
        models.Word(
            index=start_index + position,
            text=token,
            start_sample=models.seconds_to_samples(position * 0.2),
            end_sample=models.seconds_to_samples(position * 0.2 + 0.18),
        )
        for position, token in enumerate(tokens)
    ]
    return models.AtomicClip(
        clip_id=clip_id,
        start_sample=0,
        end_sample=models.seconds_to_samples(len(tokens) * 0.2 + 0.5),
        text=text,
        words=words,
        flags=list(flags),
    )


def test_merge_mode_rejects_non_add_params(tmp_path: Path) -> None:
    rejected = mcp_server._plan_impl(
        str(tmp_path / "work"),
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
        update_mode="merge",
        trim_clips=[
            {
                "clip_id": 1,
                "trim_start_at_word_index": 1,
                "expected_start_word": "x",
            }
        ],
    )
    assert rejected["ok"] is False
    assert rejected["error_code"] == "merge_mode_requires_add_params"
    assert rejected["fix_hint"]

    def _dummy() -> dict[str, object]:
        return {}

    payload = mcp_server._tool_error(
        _dummy,
        ValueError("merge_mode_requires_add_params: use add_*"),
    )
    assert payload["ok"] is False
    assert payload["error_code"] == "merge_mode_requires_add_params"


def test_suggested_action_uses_original_word_indices() -> None:
    working = _flagged_clip(
        86,
        "comprar isso agora, comprar isso depois",
        start_index=19,
    )
    residuals = planner_gates._internal_restart_residuals(
        [working],
        set(),
    )
    assert len(residuals) == 1
    action = residuals[0].suggested_action or {}
    # Positional restart at working word 3 must surface as the
    # original index 22, never the relative 3.
    assert action.get("trim_start_at_word_index") == 22

    original = _flagged_clip(
        86,
        "comprar isso agora, comprar isso depois",
        start_index=0,
    )
    validated = planner_gates._validate_suggested_action(
        {
            "clip_id": 86,
            "trim_start_at_word_index": 22,
            "expected_start_word": "ERRADO",
        },
        {86: working},
        {86: original},
    )
    # Original clip has no word 22 (only 0..5): invalid there, but the
    # working-clip indices 19..24 with a shifted original do sync.
    assert validated is None

    shifted_original = _flagged_clip(
        86,
        "comprar isso agora, comprar isso depois",
        start_index=19,
    )
    synced = planner_gates._validate_suggested_action(
        {
            "clip_id": 86,
            "trim_start_at_word_index": 22,
            "expected_start_word": "ERRADO",
        },
        {86: working},
        {86: shifted_original},
    )
    assert synced is not None
    assert synced["expected_start_word"] == "comprar"


def test_rhetorical_parallelism_not_blocked_but_retake_is() -> None:
    parallel = _flagged_clip(
        16,
        "nao precisa comprar o produto, nao precisa vender o estoque",
    )
    assert (
        planner_gates._internal_restart_residuals([parallel], set())
        == []
    )

    parallel_voce = _flagged_clip(
        17,
        "voce nao vai sair da sala, voce nao vai ficar no corredor",
    )
    assert (
        planner_gates._internal_restart_residuals(
            [parallel_voce], set()
        )
        == []
    )

    retake = _flagged_clip(
        132,
        "nao precisa, nao precisa comprar isso agora",
    )
    residuals = planner_gates._internal_restart_residuals(
        [retake],
        set(),
    )
    assert len(residuals) == 1
    assert residuals[0].kind == "internal_restart"


def test_read_progress_complete_requires_full_pagination(
    tmp_path: Path,
) -> None:
    def write_work(name: str, total: int) -> Path:
        work = tmp_path / name
        work.mkdir(parents=True)
        clips = [
            {
                "clip_id": index,
                "kind": "speech",
                "start_sample": index * 48000,
                "end_sample": index * 48000 + 48000,
                "text": f"fala {index}",
                "flags": [],
                "words": [],
            }
            for index in range(total)
        ]
        (work / "transcript.json").write_text(
            json.dumps({"clips": clips}),
            encoding="utf-8",
        )
        return work

    work = write_work("w141", 141)
    first = mcp_server._transcript_impl(str(work), 0, 40)
    assert first["read_progress"]["complete"] is False
    offset = first["next_offset"]
    final = first
    iterations = 0
    while offset is not None and iterations < 20:
        final = mcp_server._transcript_impl(str(work), offset, 40)
        offset = final["next_offset"]
        iterations += 1
    assert offset is None
    assert final["read_progress"]["complete"] is True

    small = write_work("w30", 30)
    only = mcp_server._transcript_impl(str(small), 0, 40)
    assert only["next_offset"] is None
    assert only["read_progress"]["complete"] is True


def test_post_glossary_rejects_single_letters_and_one_offs() -> None:
    clips = [
        _word_clip(
            1,
            "E O A casa grande apareceu rarissima",
            0.0,
            3.0,
        ),
        _word_clip(
            2,
            "a casa grande apareceu de novo",
            3.0,
            6.0,
        ),
    ]

    candidates = asr.extract_post_transcript_glossary_candidates(
        clips,
        [],
    )

    assert "E" not in candidates
    assert "O" not in candidates
    assert "A" not in candidates
    assert all(len(candidate) >= 2 for candidate in candidates)
    assert not any(
        "rarissima" in candidate.casefold() for candidate in candidates
    )
    assert len(candidates) <= 20


def test_export_final_suffix_not_duplicated_and_aligned_path(
    tmp_path: Path,
    make_mp4,
) -> None:
    source = make_mp4("video_final.mp4", seconds=1.0)
    info = media.probe_media(source)
    clips = [
        _word_clip(1, "primeiro assunto", 0.1, 0.45),
        _word_clip(2, "segundo topico", 0.5, 0.9),
    ]
    work = tmp_path / "work_finalname"
    _write_work_files(work, info, clips)
    planner.build_cut_plan(
        work,
        clips=clips,
        pad_before_ms=30,
        pad_after_ms=50,
        min_silence_ms=100,
        max_pause_ms=100,
    )
    aligned = work / "aligned_words.json"
    aligned.write_text('{"version": "4.2", "entries": {}}', encoding="utf-8")

    output = tmp_path / "out_finalname"
    payload = mcp_server._export_impl(
        str(work),
        str(output),
        ["kdenlive"],
        False,
    )

    assert payload["ok"] is True
    final = output / "video_final.kdenlive"
    assert final.is_file()
    assert not (output / "video_final_final.kdenlive").exists()
    assert payload["kdenlive_final_path"] == str(final)
    job_files = list((output / "_dados" / "state").glob("*_job_state.json"))
    assert len(job_files) == 1
    job_payload = json.loads(job_files[0].read_text(encoding="utf-8"))
    assert job_payload["cut_aligned_words_path"] == str(
        aligned.resolve()
    )


def test_boundary_single_stopword_overlap_not_blocked() -> None:
    left = _word_clip(1, "vou comprar um", 0.0, 1.5)
    right = _word_clip(2, "um produto novo chegou", 1.6, 3.0)
    assert planner_gates._boundary_residuals([left, right], set()) == []
    assert (
        planner_gates._short_boundary_echo_residuals(
            [left, right], set()
        )
        == []
    )


def test_validate_suggested_action_drops_trim_before_preposition() -> None:
    clip = _word_clip(
        1, "voce teria coragem de mostrar isso tudo", 0.0, 3.5
    )
    action = {
        "clip_id": 1,
        "trim_end_before_word_index": 3,
        "expected_end_before_word": "de",
    }
    validated = planner_gates._validate_suggested_action(
        action, {1: clip}
    )
    # The only field was the destructive trim: dropping it drops the
    # whole action (None), never a truncated-phrase trim.
    assert validated is None

    safe_action = {
        "clip_id": 1,
        "trim_end_before_word_index": 6,
        "expected_end_before_word": "tudo",
    }
    validated_safe = planner_gates._validate_suggested_action(
        safe_action, {1: clip}
    )
    assert validated_safe is not None
    assert validated_safe["trim_end_before_word_index"] == 6


def test_rhetorical_parallelism_widened_prefixes() -> None:
    assert planner_gates._is_rhetorical_parallelism(
        ["voce", "nao", "vai", "precisar", "de", "dinheiro"],
        ["voce", "nao", "vai", "precisar", "de", "tempo"],
    )
    assert planner_gates._is_rhetorical_parallelism(
        ["sem", "precisar", "abrir", "o", "app"],
        ["sem", "precisar", "pagar", "a", "conta"],
    )
    assert not planner_gates._is_rhetorical_parallelism(
        ["nao", "precisa"],
        ["nao", "precisa", "comprar", "isso", "agora"],
    )


def test_broken_continuity_ordinal_before_anaphora_severity() -> None:
    previous = _word_clip(1, "vou explicar o processo", 0.0, 2.0)
    dropped = _word_clip(2, "primeiro o resultado parcial", 2.1, 3.0)
    current = _word_clip(3, "ela continua o raciocinio", 3.1, 5.0)
    warnings = planner_gates._broken_continuity_warnings(
        [previous, dropped, current], {2}
    )
    assert len(warnings) == 1
    assert "severidade alta" in warnings[0].note


def test_glossary_candidates_reject_discourse_connectors() -> None:
    clips = [
        {
            "kind": "speech",
            "text": "Gemini Agent Então brilhou hoje.",
        },
        {
            "kind": "speech",
            "text": "Gemini Agent Então brilhou hoje.",
        },
    ]
    candidates = asr.extract_post_transcript_glossary_candidates(
        clips, []
    )
    assert all(
        "então" not in candidate.casefold()
        and "entao" not in candidate.casefold()
        for candidate in candidates
    )
    assert "Gemini Agent Então" not in candidates


def test_plan_impl_sanitizes_prefer_trim_tail(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    plan = _synthetic_plan(tmp_path)
    captured: dict[str, object] = {}

    def fake_build(work_dir, **kwargs):
        captured["trim_clips"] = kwargs.get("trim_clips")
        return plan

    monkeypatch.setattr(mcp_server.planner, "build_cut_plan", fake_build)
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
        trim_clips=[
            {
                "clip_id": 1,
                "trim_start_at_word_index": 0,
                "prefer_trim_tail": True,
            }
        ],
    )
    assert payload["ok"] is True
    trims = captured["trim_clips"]
    assert trims is not None
    assert trims[0].clip_id == 1
    assert not hasattr(trims[0], "prefer_trim_tail")


def test_rhetorical_anaphora_unpunctuated_not_blocked() -> None:
    from vf_cut.planner_gates import (
        _internal_restart_residuals,
        _is_rhetorical_parallelism,
    )

    assert _is_rhetorical_parallelism(
        "voce nao vai perder seu emprego".split(),
        "voce nao vai ficar pra tras".split(),
    )
    assert not _is_rhetorical_parallelism(
        "voce nao vai".split(),
        "voce nao vai conseguir abrir".split(),
    )
    anaphora = _word_clip(
        132,
        (
            "você não vai perder seu emprego "
            "você não vai ficar pra trás"
        ),
        0.0,
        4.0,
    ).model_copy(update={"flags": ["INTERNAL_RESTART"]})
    assert _internal_restart_residuals([anaphora], set()) == []
    retake = _word_clip(
        133,
        "você não vai... você não vai conseguir abrir",
        0.0,
        3.0,
    ).model_copy(update={"flags": ["INTERNAL_RESTART"]})
    assert _internal_restart_residuals([retake], set()) != []


def test_glossary_blocked_terms_and_sample_only(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_cut.asr import (
        extract_post_transcript_glossary_candidates,
    )

    clips = [
        {
            "kind": "speech",
            "text": (
                "Não até empresa Google É Microsoft Azure "
                "nuvem dados"
            ),
        },
        {
            "kind": "speech",
            "text": "a empresa falou de novo Google outra vez",
        },
    ]
    candidates = extract_post_transcript_glossary_candidates(
        clips, []
    )
    from vf_cut.asr import _normalize_tokens

    folded = {
        " ".join(_normalize_tokens(item)) for item in candidates
    }
    assert "google e" not in folded
    assert all(
        blocked not in folded
        for blocked in ("nao", "ate", "empresa")
    )
    assert "google" in folded
    assert "microsoft azure" in folded

    source = tmp_path / "source.mp4"
    source.write_bytes(b"fixture")
    work = tmp_path / "work"
    info = _fake_media(tmp_path)
    fake_clip = _word_clip(1, "texto detectado", 0.0, 1.0)

    rms_file = tmp_path / "rms.npy"
    np.save(rms_file, np.zeros(10, dtype=np.float32))

    class _Assets:
        media = info
        wav_path = tmp_path / "audio.wav"
        rms_path = rms_file
        analysis_json = tmp_path / "analysis.json"
        cached = False

    monkeypatch.setattr(
        mcp_server,
        "ensure_analysis_assets",
        lambda video, work_dir, force=False: _Assets(),
    )
    monkeypatch.setattr(
        mcp_server,
        "load_wav_16k_float32",
        lambda _path: np.zeros(16000, dtype=np.float32),
    )
    monkeypatch.setattr(
        mcp_server,
        "_load_or_detect_raw_clips",
        lambda *args, **kwargs: [fake_clip],
    )
    monkeypatch.setattr(
        mcp_server, "_av_start_offset_sec", lambda _info: 0.0
    )
    monkeypatch.setattr(
        mcp_server,
        "sample_clips_for_glossary",
        lambda *args, **kwargs: {
            "sample_text": (
                "hoje a Google É Microsoft Azure empresa "
                "não até nuvem dados"
            )
        },
    )
    payload = mcp_server._analyze_impl(
        str(source),
        str(work),
        "pt",
        "tiny",
        False,
        sample_only=True,
    )
    sample_candidates = payload["post_glossary_candidates"]
    assert isinstance(sample_candidates, list)
    assert "Google" in sample_candidates
    assert "Google É" not in sample_candidates


def test_validate_suggested_action_trim_zero_becomes_drop() -> None:
    clip = _word_clip(7, "um dois tres quatro", 0.0, 2.0)
    validated = planner_gates._validate_suggested_action(
        {
            "clip_id": 7,
            "trim_end_before_word_index": 0,
            "expected_end_before_word": "um",
        },
        {7: clip},
    )
    assert validated is not None
    assert validated.get("drop_clip_ids") == [7]
    assert "trim_end_before_word_index" not in validated
    assert "clip_id" not in validated

    kept = planner_gates._validate_suggested_action(
        {
            "clip_id": 7,
            "trim_end_before_word_index": 2,
            "expected_end_before_word": "tres",
        },
        {7: clip},
    )
    assert kept is not None
    assert kept["trim_end_before_word_index"] == 2
    assert "drop_clip_ids" not in kept


def test_merge_mode_accepts_confirm_verify_and_keep(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    plan = _synthetic_plan(tmp_path)
    captured: dict[str, object] = {}

    def fake_build(work_dir, **kwargs):
        captured.update(kwargs)
        return plan

    monkeypatch.setattr(mcp_server.planner, "build_cut_plan", fake_build)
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
        update_mode="merge",
        confirm_verify_clip_ids=[3],
        confirm_keep_clip_ids=[2],
    )
    assert payload["ok"] is True
    assert payload["gate_evaluated"] is True
    # Non-add confirm fields are unioned via the add_* channels.
    assert captured["confirm_verify_clip_ids"] is None
    assert 3 in captured["add_confirm_verify_clip_ids"]  # type: ignore[operator]
    assert captured["confirm_keep_clip_ids"] is None
    assert 2 in captured["add_confirm_keep_clip_ids"]  # type: ignore[operator]

    rejected = mcp_server._plan_impl(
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
        update_mode="merge",
        discard_clip_ids=[1],
    )
    assert rejected["ok"] is False
    assert rejected["error_code"] == "merge_mode_requires_add_params"
    assert rejected["fix_hint"]


def test_plan_impl_gate_evaluated_false_on_aligner_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    plan = _synthetic_plan(tmp_path).model_copy(
        update={"aligner_error": "aligner boom"}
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
    assert payload["gate_evaluated"] is False
    assert "aligner_error" in payload["blocking_reasons"]  # type: ignore[operator]


def test_enumeration_parallelism_not_blocked() -> None:
    for text in (
        "Não tem MP4, não tem arquivo de áudio, não tem arquivo de legenda",
        "Outra guarda xícara, outra guarda chá",
    ):
        assert asr._detect_internal_restart(text) is False
        clip = _flagged_clip(41, text)
        assert (
            planner_gates._internal_restart_residuals([clip], set())
            == []
        )
    assert planner_gates._is_rhetorical_parallelism(
        planner_gates._clip_text_tokens("Não tem MP4"),
        planner_gates._clip_text_tokens("não tem arquivo de áudio"),
    )
    assert planner_gates._is_rhetorical_parallelism(
        planner_gates._clip_text_tokens("Outra guarda xícara"),
        planner_gates._clip_text_tokens("outra guarda chá"),
    )
    # Genuine restart keeps being blocked.
    assert (
        asr._detect_internal_restart(
            "você não vai... você não vai conseguir abrir"
        )
        is True
    )


def test_cut_transcript_only_flagged_preserves_read_gate(
    tmp_path: Path,
) -> None:
    info = _fake_media(tmp_path)
    work = tmp_path / "work"
    flagged = _word_clip(
        1, "frase com erro repetido aqui agora", 0.0, 2.0
    ).model_copy(update={"flags": ["INTERNAL_RESTART"]})
    clean = _word_clip(2, "frase limpa sem problema algum", 2.0, 4.0)
    _write_work_files(work, info, [flagged, clean])

    payload = mcp_server._transcript_impl(
        str(work), 0, 40, False, 5, only_flagged=True
    )
    assert payload["filtered_only_flagged"] is True
    assert payload["total_flagged"] == 1
    clips = payload["clips"]  # type: ignore[assignment]
    assert [c["clip_id"] for c in clips] == [1]
    assert clips[0]["flags"] == ["INTERNAL_RESTART"]
    assert clips[0].get("numbered_words")
    assert payload["read_progress"]["complete"] is False  # type: ignore[index]
    # Read state untouched: no read_state.json was written.
    assert not (work / "read_state.json").exists()
    assert mcp_server._incomplete_read_payload(work) is not None

    # Normal full read still completes the gate afterwards.
    full = mcp_server._transcript_impl(str(work), 0, 40, False, 5)
    assert full["read_progress"]["complete"] is True  # type: ignore[index]
    assert mcp_server._incomplete_read_payload(work) is None

    # And a later flagged-only pass does not break the gate.
    again = mcp_server._transcript_impl(
        str(work), 0, 40, False, 5, only_flagged=True
    )
    assert again["read_progress"]["complete"] is True  # type: ignore[index]
    assert mcp_server._incomplete_read_payload(work) is None


def test_cut_transcript_only_flagged_none_flagged(
    tmp_path: Path,
) -> None:
    info = _fake_media(tmp_path)
    work = tmp_path / "work"
    _write_work_files(
        work,
        info,
        [_word_clip(1, "frase limpa um", 0.0, 2.0)],
    )
    payload = mcp_server._transcript_impl(
        str(work), 0, 40, False, 5, only_flagged=True
    )
    assert payload["clips"] == []
    assert payload["total_flagged"] == 0
    assert payload["next_offset"] is None
    assert not (work / "read_state.json").exists()


def test_media_write_json_atomic_retries_permission_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import os as _os

    from vf_cut import media

    target = tmp_path / "payload.json"
    original_replace = _os.replace
    attempts = {"count": 0}

    def flaky_replace(src, dst):
        attempts["count"] += 1
        if attempts["count"] <= 2:
            raise PermissionError(5, "Access is denied")
        return original_replace(src, dst)

    monkeypatch.setattr(_os, "replace", flaky_replace)
    media._write_json_atomic(target, {"ok": True})
    assert json.loads(target.read_text(encoding="utf-8")) == {
        "ok": True
    }
    assert attempts["count"] == 3
    assert list(tmp_path.glob("*.tmp")) == []


def test_validate_suggested_action_rejects_orphan_and_range() -> None:
    clip = _word_clip(3, "um dois tres quatro", 0.0, 2.0)
    # Orphan {"force": True} without any target is not actionable.
    assert (
        planner_gates._validate_suggested_action(
            {"force": True}, {3: clip}
        )
        is None
    )
    # trim_end at len(words) is out of range.
    validated = planner_gates._validate_suggested_action(
        {
            "clip_id": 3,
            "trim_end_before_word_index": len(clip.words),
            "expected_end_before_word": "quatro",
        },
        {3: clip},
    )
    assert validated is None


def test_apply_clip_trims_ex_rejects_out_of_range() -> None:
    from vf_cut.planner_trims import (
        PlannerError,
        _apply_clip_trims_ex,
    )

    clip = _word_clip(5, "um dois tres quatro", 0.0, 2.0)
    trim = models.ClipTrim(
        clip_id=5,
        trim_end_before_word_index=len(clip.words),
        expected_end_before_word="quatro",
    )
    with pytest.raises(PlannerError, match="trim_index_out_of_range"):
        _apply_clip_trims_ex([clip], [trim], rms_db_10ms=None)


def test_glossary_candidates_filter_common_stopwords() -> None:
    clip = _word_clip(
        1,
        "deles delas vão pra pro quem então agora isso aqui "
        "deles delas vão pra pro quem então agora isso aqui "
        "Bernardes Tecnologia",
        0.0,
        4.0,
    )
    candidates = asr.extract_post_transcript_glossary_candidates(
        [clip], []
    )
    folded = {
        " ".join(asr._normalize_tokens(item)) for item in candidates
    }
    for noise in ("deles", "delas", "vao", "pra", "pro", "quem"):
        assert noise not in folded
    assert any(item.startswith("bernardes") for item in folded)


def test_build_cut_plan_align_scope_all_kept(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import wave as wav_module


    info = _fake_media(tmp_path)
    work = tmp_path / "work"
    clips = [
        _word_clip(1, "primeira frase do roteiro", 0.0, 2.0),
        _word_clip(2, "segunda frase do roteiro", 2.0, 4.0),
    ]
    _write_work_files(work, info, clips)
    wav_path = work / "analysis_16k.wav"
    with wav_module.open(str(wav_path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(16000)
        handle.writeframes(b"\x00\x00" * 16000)
    captured: dict[str, object] = {}

    def fake_align(clips_in, ids, _audio, _work, **_kwargs):
        captured["ids"] = set(ids)
        return list(clips_in), sorted(ids), None

    monkeypatch.setattr(
        planner.aligner, "align_clips_for_trims", fake_align
    )
    plan = planner.build_cut_plan(work, align_scope="all_kept")
    assert captured["ids"] == {1, 2}
    assert plan.aligned_clip_ids == [1, 2]


def test_build_cut_plan_dry_run_reports_cached_alignments(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_cut import aligner

    info = _fake_media(tmp_path)
    work = tmp_path / "work"
    clips = [
        _word_clip(1, "primeira frase do roteiro", 0.0, 2.0),
        _word_clip(2, "segunda frase do roteiro", 2.0, 4.0),
    ]
    _write_work_files(work, info, clips)
    model_id = aligner.ALIGNER_MODELS["pt"]
    aligner._write_cache(
        work / "aligned_words.json",
        {
            aligner._cache_key(clips[0], model_id): [
                {"text": "primeira", "start_sample": 0, "end_sample": 1}
            ]
        },
    )
    calls = {"count": 0}

    def counting_align(*_args, **_kwargs):
        calls["count"] += 1
        raise AssertionError("dry_run must not load the aligner")

    monkeypatch.setattr(
        planner.aligner, "align_clips_for_trims", counting_align
    )
    plan = planner.build_cut_plan(
        work, align_scope="all_kept", dry_run=True
    )
    assert plan.aligned_clip_ids == [1]
    assert calls["count"] == 0


def test_analyze_impl_merges_channel_profile_glossary(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import json as _json

    info = _fake_media(tmp_path)
    work = tmp_path / "work_profile"
    clips = [_word_clip(1, "frase qualquer", 0.0, 1.0)]
    _write_work_files(work, info, clips)
    captured: dict[str, object] = {}

    def fake_transcribe(*_args, **kwargs):
        captured["glossary"] = list(kwargs.get("glossary") or [])
        from types import SimpleNamespace

        return SimpleNamespace(
            clips=clips,
            language="pt",
            language_probability=1.0,
            duration_sec=4.0,
            model_size="large-v3",
            model_used="large-v3",
            device_used="cpu",
            device_requested="auto",
            cuda_fallback_reason="",
            compute_type="int8",
            editorial_counts={},
        )

    monkeypatch.setattr(
        mcp_server, "transcribe_clips", fake_transcribe
    )
    monkeypatch.setattr(
        mcp_server,
        "ensure_analysis_assets",
        lambda *_a, **_k: SimpleNamespace(
            media=info,
            wav_path=work / "analysis_16k.wav",
            rms_path=work / "rms_10ms.npy",
            analysis_json=work / "analysis.json",
            input_lufs=-16.0,
            applied_gain_db=0.0,
            output_lufs=-16.0,
        ),
    )
    import wave as _wav

    (work / "analysis.json").write_text("{}", encoding="utf-8")
    with _wav.open(str(work / "analysis_16k.wav"), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(16000)
        handle.writeframes(bytes([0, 0]) * 16000)
    result = mcp_server._analyze_impl(
        str(Path(info.path)),
        str(work),
        "pt",
        "large-v3",
        True,
        glossary=["TermoProprio"],
        channel_profile="canal_principal",
    )
    assert result["ok"] is True
    assert "Bernardes AI" in captured["glossary"]
    assert "TermoProprio" in captured["glossary"]
    manifest = _json.loads(
        (work / "manifest.json").read_text(encoding="utf-8-sig")
    )
    assert manifest["channel_profile"] == "canal_principal"
    assert "Bernardes AI" in manifest["glossary"]


def test_build_cut_plan_auto_apply_safe_actions(
    tmp_path: Path,
) -> None:
    info = _fake_media(tmp_path)
    work = tmp_path / "work_auto"
    clips = [
        _word_clip(1, "frase repetida igual aqui", 0.0, 2.0),
        _word_clip(2, "frase repetida igual aqui completa", 2.5, 5.0),
        _word_clip(3, "fechamento unico do video", 5.5, 7.0),
    ]
    _write_work_files(work, info, clips)
    plan = planner.build_cut_plan(
        work, auto_apply_safe_actions=True
    )
    assert plan.auto_applied_actions
    assert not plan.destructive_drop_warnings


def _auto_apply_with_action(
    tmp_path: Path,
    clips: list[models.AtomicClip],
    action: dict[str, object],
) -> object:
    from vf_cut import planner_build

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
                    kind="internal_restart",
                    sentence_ids=[1],
                    snippet="stub",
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


def test_auto_apply_safe_actions_drops_stub_instead_of_trimming(
    tmp_path: Path,
) -> None:
    clips = [
        _word_clip(1, "alfa beta Ele não", 0.0, 1.0),
        _word_clip(2, "fechamento unico do video agora", 1.5, 4.0),
    ]
    build = _auto_apply_with_action(
        tmp_path,
        clips,
        {
            "clip_id": 1,
            "trim_start_at_word_index": 2,
            "expected_start_word": "Ele",
            "force": True,
        },
    )
    assert build.plan.dropped_clip_ids == [1]
    assert build.plan.applied_trims == []
    assert build.plan.destructive_drop_warnings == []
    assert any(
        entry.get("stub_clip_dropped") == 1
        for entry in build.plan.auto_applied_actions
    )


def test_auto_apply_safe_actions_rolls_back_dangling_stub_trim(
    tmp_path: Path,
) -> None:
    clips = [
        _word_clip(1, "alfa beta gama E", 0.0, 3.0),
        _word_clip(2, "fechamento unico do video agora", 3.1, 3.9),
    ]
    build = _auto_apply_with_action(
        tmp_path,
        clips,
        {
            "clip_id": 1,
            "trim_start_at_word_index": 3,
            "expected_start_word": "E",
            "force": True,
        },
    )
    assert build.plan.dropped_clip_ids == []
    assert build.plan.applied_trims == []
    assert build.plan.auto_applied_actions == []


def test_verify_cache_reuse_and_invalidate(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import wave as wav_module

    from vf_cut import verify as verify_module

    info = _fake_media(tmp_path)
    work = tmp_path / "work_verify_cache"
    clips = [_word_clip(1, "frase simples aqui", 0.0, 2.0)]
    _write_work_files(work, info, clips)
    wav_path = work / "analysis_16k.wav"
    with wav_module.open(str(wav_path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(16000)
        handle.writeframes(b"\x00\x00" * 48000)
    calls = {"count": 0}
    real_run = verify_module.run_read_only_verify

    def counting_run(*args, **kwargs):
        calls["count"] += 1
        return real_run(*args, **kwargs)

    monkeypatch.setattr(
        verify_module, "run_read_only_verify", counting_run
    )

    def fake_factory(*_args, **_kwargs):
        raise AssertionError("model factory must not be needed")

    # First pass populates the cache via the module-level runner
    # double below by calling run directly with a fake transcribe
    # path is complex; instead seed the cache file from a summary.
    plan1 = planner.build_cut_plan(work, verify_audio=False)
    summary = verify_module.VerifySummary(
        plan_signature=verify_module.compute_plan_signature(plan1)
    )
    (work / "verify_report.json").write_text(
        summary.model_dump_json(indent=2), encoding="utf-8"
    )
    plan2 = planner.build_cut_plan(
        work, verify_audio=True, verify_model_factory=fake_factory
    )
    assert plan2.verify_cached is True
    assert calls["count"] == 0
    assert plan2.verify_summary is not None
    assert (
        plan2.verify_summary.plan_signature
        == verify_module.compute_plan_signature(plan2)
    )


def test_broken_continuity_suppresses_covered_aborted() -> None:
    previous = _word_clip(1, "frase anterior completa.", 0.0, 2.0)
    aborted = _word_clip(2, "trecho abortado aqui", 2.0, 3.0)
    aborted = aborted.model_copy(update={"flags": ["ABORTED"]})
    current = _word_clip(
        3, "trecho abortado aqui continua a frase", 3.0, 5.0
    )
    warnings = planner_gates._broken_continuity_warnings(
        [previous, aborted, current], {2}
    )
    assert warnings == []


def test_containment_keeps_later_complete_take() -> None:
    fragment = _word_clip(
        1, "o cliente pagou ontem no cartao", 0.0, 2.0
    )
    complete = _word_clip(
        2,
        "o cliente pagou ontem no cartao parcelado sem juros",
        2.5,
        6.0,
    )
    residuals = planner_gates._containment_residuals(
        [fragment, complete], set()
    )
    containment = [
        item
        for item in residuals
        if item.kind == "containment_retake"
    ]
    assert containment
    for item in containment:
        assert item.suggested_action == {"drop_clip_ids": [1]}


def test_glossary_candidates_skip_common_and_existing() -> None:
    clip = _word_clip(
        1,
        "nenhuma historia real aconteceu ontem "
        "nenhuma historia real ontem",
        0.0,
        6.0,
    )
    candidates = asr.extract_post_transcript_glossary_candidates(
        [clip], ["ontem"]
    )
    folded = {
        " ".join(asr._normalize_tokens(item)) for item in candidates
    }
    for noise in ("nenhuma", "real", "historia"):
        assert noise not in folded
    assert "ontem" not in folded


def _three_chunk_verify_plan(
    tmp_path: Path,
    *,
    altered: bool = False,
    altered_first: bool = False,
) -> models.CutPlan:
    def _segment(
        start_sec: float, end_sec: float, timeline_sec: float
    ) -> models.CutSegment:
        duration = end_sec - start_sec
        return models.CutSegment(
            clip_id="1",
            source_in_frame=int(round(start_sec * 30)),
            source_out_frame=int(round(end_sec * 30)),
            timeline_in_frame=int(round(timeline_sec * 30)),
            timeline_out_frame=int(
                round((timeline_sec + duration) * 30)
            ),
            audio_source_in_sample=models.seconds_to_samples(
                start_sec
            ),
            audio_source_out_sample=models.seconds_to_samples(end_sec),
            audio_timeline_in_sample=models.seconds_to_samples(
                timeline_sec
            ),
            audio_timeline_out_sample=models.seconds_to_samples(
                timeline_sec + duration
            ),
            fade_in_samples=0,
            fade_out_samples=0,
            first_word_start_sample=models.seconds_to_samples(
                start_sec
            ),
            last_word_end_sample=(
                models.seconds_to_samples(end_sec) - 1
            ),
        )

    base_plan = planner.build_plan(
        media=_fake_media(tmp_path),
        clips=[_word_clip(1, "fala inicial aqui", 0.0, 4.0)],
        rms_db_10ms=np.full(400, -20.0, dtype=np.float64),
    )
    if altered_first:
        segments = [
            _segment(1.0, 25.0, 0.0),
            _segment(25.0, 50.0, 24.0),
            _segment(50.0, 75.0, 49.0),
        ]
    else:
        segments = [
            _segment(0.0, 25.0, 0.0),
            _segment(25.0, 50.0, 25.0),
            _segment(52.0 if altered else 50.0, 75.0, 50.0),
        ]
    return base_plan.model_copy(update={"segments": segments})


class _CountingVerifyModel:
    def __init__(self) -> None:
        self.calls = 0

    def transcribe(self, audio: np.ndarray, **kwargs: object):
        self.calls += 1
        words = [
            SimpleNamespace(
                word="ola", start=0.0, end=0.1, probability=0.9
            ),
            SimpleNamespace(
                word="ola", start=0.11, end=0.2, probability=0.9
            ),
        ]
        segment = SimpleNamespace(
            start=0.0,
            end=0.2,
            text="ola ola",
            words=words,
            compression_ratio=1.0,
            no_speech_prob=0.0,
        )
        info = SimpleNamespace(
            language="pt",
            language_probability=0.9,
            duration=audio.size / 16000.0,
        )
        return iter([segment]), info


def test_verify_incremental_reuses_unchanged_chunks(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        verify, "detect_cuda_available", lambda: False
    )
    model = _CountingVerifyModel()
    factory = lambda *args, **kwargs: model  # noqa: E731
    audio = np.full(75 * 16000, 0.05, dtype=np.float32)
    work = tmp_path / "verify work"

    first = verify.run_read_only_verify(
        _three_chunk_verify_plan(tmp_path),
        [],
        audio,
        work,
        model_factory=factory,
    )
    assert first.incremental_chunks_transcribed == 3
    assert first.incremental_chunks_reused == 0
    assert model.calls == 3
    assert (work / "verify_chunks_cache.json").is_file()

    altered = _three_chunk_verify_plan(tmp_path, altered=True)
    second = verify.run_read_only_verify(
        altered, [], audio, work, model_factory=factory
    )
    # First chunk is far from the changed third-segment cut: reused.
    # The ±3.0 s margin dirties the neighbouring second chunk too.
    assert second.incremental_chunks_reused == 1
    assert second.incremental_chunks_transcribed == 2
    assert model.calls == 5
    assert second.heard_repetitions_count >= 1

    forced = verify.run_read_only_verify(
        altered,
        [],
        audio,
        work,
        model_factory=factory,
        force_verify=True,
    )
    assert forced.incremental_chunks_reused == 0
    assert forced.incremental_chunks_transcribed == 3
    assert model.calls == 8

    resized = verify.run_read_only_verify(
        altered,
        [],
        audio,
        work,
        model_factory=factory,
        model_size="tiny",
    )
    assert resized.incremental_chunks_reused == 0
    assert resized.incremental_chunks_transcribed == 3
    assert model.calls == 11

    (work / "verify_chunks_cache.json").write_text(
        "{broken", encoding="utf-8"
    )
    recovered = verify.run_read_only_verify(
        altered,
        [],
        audio,
        work,
        model_factory=factory,
        model_size="tiny",
    )
    assert recovered.incremental_chunks_reused == 0
    assert recovered.incremental_chunks_transcribed == 3
    assert model.calls == 14


def test_verify_incremental_reuses_after_first_chunk_trim(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        verify, "detect_cuda_available", lambda: False
    )
    model = _CountingVerifyModel()
    factory = lambda *args, **kwargs: model  # noqa: E731
    audio = np.full(75 * 16000, 0.05, dtype=np.float32)
    work = tmp_path / "verify source work"
    first = verify.run_read_only_verify(
        _three_chunk_verify_plan(tmp_path),
        [],
        audio,
        work,
        model_factory=factory,
    )
    assert first.incremental_chunks_transcribed == 3
    assert model.calls == 3

    trimmed = _three_chunk_verify_plan(tmp_path, altered_first=True)
    second = verify.run_read_only_verify(
        trimmed, [], audio, work, model_factory=factory
    )
    # Trimming 1s at the first source cut shifts every edited
    # boundary. The changed first segment marks its whole edited
    # span ±3.0 s dirty in current coordinates, which also overlaps
    # the start of chunk 2; only the distant chunk 3 is reused.
    assert second.incremental_chunks_reused == 1
    assert second.incremental_chunks_transcribed == 2
    assert model.calls == 5


def test_analyze_impl_reuses_shared_video_cache(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from types import SimpleNamespace

    monkeypatch.setenv(
        "VF_STUDIO_VIDEO_CACHE_DIR", str(tmp_path / "shared")
    )
    info = _fake_media(tmp_path)
    clips = [_word_clip(1, "frase qualquer", 0.0, 1.0)]
    calls = {"count": 0}

    def counting_transcribe(*_args, **_kwargs):
        calls["count"] += 1
        return SimpleNamespace(
            clips=clips,
            language="pt",
            language_probability=1.0,
            duration_sec=4.0,
            model_size="large-v3",
            model_used="large-v3",
            device_used="cpu",
            device_requested="auto",
            cuda_fallback_reason="",
            compute_type="int8",
            editorial_counts={},
        )

    def make_assets(work: Path):
        def _ensure(*_args, **_kwargs):
            return SimpleNamespace(
                media=info,
                wav_path=work / "analysis_16k.wav",
                rms_path=work / "rms_10ms.npy",
                analysis_json=work / "analysis.json",
                input_lufs=-16.0,
                applied_gain_db=0.0,
                output_lufs=-16.0,
            )

        return _ensure

    import wave as _wav

    work1 = tmp_path / "work_one"
    _write_work_files(work1, info, clips)
    (work1 / "analysis.json").write_text("{}", encoding="utf-8")
    with _wav.open(str(work1 / "analysis_16k.wav"), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(16000)
        handle.writeframes(bytes([0, 0]) * 16000)
    monkeypatch.setattr(mcp_server, "transcribe_clips", counting_transcribe)
    monkeypatch.setattr(
        mcp_server, "ensure_analysis_assets", make_assets(work1)
    )
    first = mcp_server._analyze_impl(
        str(Path(info.path)), str(work1), "pt", "large-v3", True
    )
    assert first["ok"] is True
    assert first["reused_from_shared_cache"] is False
    assert calls["count"] == 1

    def exploding_transcribe(*_args, **_kwargs):
        raise AssertionError("transcribe must not run on shared hit")

    work2 = tmp_path / "work_two"
    work2.mkdir()
    with _wav.open(str(work2 / "analysis_16k.wav"), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(16000)
        handle.writeframes(bytes([0, 0]) * 16000)
    monkeypatch.setattr(
        mcp_server, "transcribe_clips", exploding_transcribe
    )
    monkeypatch.setattr(
        mcp_server, "ensure_analysis_assets", make_assets(work2)
    )
    second = mcp_server._analyze_impl(
        str(Path(info.path)), str(work2), "pt", "large-v3", False
    )
    assert second["ok"] is True
    assert second["cached"] is True
    assert second["reused_from_shared_cache"] is True
    assert calls["count"] == 1


def _four_segment_verify_plan(
    tmp_path: Path,
    *,
    combined: bool = False,
) -> models.CutPlan:
    def _segment(
        start_sec: float, end_sec: float, timeline_sec: float
    ) -> models.CutSegment:
        duration = end_sec - start_sec
        return models.CutSegment(
            clip_id="1",
            source_in_frame=int(round(start_sec * 30)),
            source_out_frame=int(round(end_sec * 30)),
            timeline_in_frame=int(round(timeline_sec * 30)),
            timeline_out_frame=int(
                round((timeline_sec + duration) * 30)
            ),
            audio_source_in_sample=models.seconds_to_samples(start_sec),
            audio_source_out_sample=models.seconds_to_samples(end_sec),
            audio_timeline_in_sample=models.seconds_to_samples(
                timeline_sec
            ),
            audio_timeline_out_sample=models.seconds_to_samples(
                timeline_sec + duration
            ),
            fade_in_samples=0,
            fade_out_samples=0,
            first_word_start_sample=models.seconds_to_samples(start_sec),
            last_word_end_sample=(
                models.seconds_to_samples(end_sec) - 1
            ),
        )

    base_plan = planner.build_plan(
        media=_fake_media(tmp_path),
        clips=[_word_clip(1, "fala inicial aqui", 0.0, 4.0)],
        rms_db_10ms=np.full(400, -20.0, dtype=np.float64),
    )
    if combined:
        # Trim 1.0 s off the first clip AND drop the middle clip:
        # the new junction is (25.0 -> 50.0) at edited 24.0 s.
        segments = [
            _segment(1.0, 25.0, 0.0),
            _segment(50.0, 75.0, 24.0),
            _segment(75.0, 100.0, 49.0),
        ]
    else:
        segments = [
            _segment(0.0, 25.0, 0.0),
            _segment(25.0, 50.0, 25.0),
            _segment(50.0, 75.0, 50.0),
            _segment(75.0, 100.0, 75.0),
        ]
    return base_plan.model_copy(update={"segments": segments})


def test_changed_edit_windows_new_junction_after_middle_drop() -> None:
    rate = 16000
    prev = [
        (0, 25 * rate, 0, 25 * rate),
        (25 * rate, 50 * rate, 25 * rate, 50 * rate),
        (50 * rate, 75 * rate, 50 * rate, 75 * rate),
        (75 * rate, 100 * rate, 75 * rate, 100 * rate),
    ]
    curr = [
        (0, 25 * rate, 0, 25 * rate),
        (25 * rate, 50 * rate, 50 * rate, 75 * rate),
        (50 * rate, 75 * rate, 75 * rate, 100 * rate),
    ]

    windows = verify._changed_edit_windows(prev, curr)

    # Only the new (25 -> 50) junction at edited 25.0 s is dirty.
    assert windows == [(22.0, 28.0)]


def test_changed_edit_windows_first_segment_dropped() -> None:
    rate = 16000
    prev = [
        (0, 25 * rate, 0, 25 * rate),
        (25 * rate, 50 * rate, 25 * rate, 50 * rate),
    ]
    curr = [(0, 25 * rate, 25 * rate, 50 * rate)]

    windows = verify._changed_edit_windows(prev, curr)

    assert (0.0, 3.0) in windows


def test_verify_incremental_combined_trim_and_middle_drop(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        verify, "detect_cuda_available", lambda: False
    )
    model = _CountingVerifyModel()
    factory = lambda *args, **kwargs: model  # noqa: E731
    audio = np.full(100 * 16000, 0.05, dtype=np.float32)
    work = tmp_path / "verify combined work"

    first = verify.run_read_only_verify(
        _four_segment_verify_plan(tmp_path),
        [],
        audio,
        work,
        model_factory=factory,
    )
    assert first.incremental_chunks_transcribed == 4
    assert model.calls == 4

    second = verify.run_read_only_verify(
        _four_segment_verify_plan(tmp_path, combined=True),
        [],
        audio,
        work,
        model_factory=factory,
    )

    # Trimmed first chunk and the chunk holding the new junction
    # are re-transcribed; the untouched last chunk is reused with
    # timestamps rebased to its new edited position (49.0 s).
    assert second.incremental_chunks_reused >= 1
    assert second.incremental_chunks_transcribed == 2
    assert model.calls == 6
    assert any(
        float(item.get("edit_sec", -1.0)) == 49.11
        for item in second.heard_repetitions
    )
    # Boundary echo exactly at the new junction (edited 24.0 s)
    # is deduplicated; the intra-chunk repeat at 24.11 s stays.
    assert not any(
        float(item.get("edit_sec", -1.0)) == 24.0
        for item in second.heard_repetitions
    )
    assert any(
        float(item.get("edit_sec", -1.0)) == 24.11
        for item in second.heard_repetitions
    )


def test_cli_reuse_or_status_returns_json(
    tmp_path: Path,
    make_mp4,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(
        "VF_STUDIO_VIDEO_CACHE_DIR", str(tmp_path / "shared")
    )
    video = make_mp4(name="reuse_status.mp4", seconds=1.0)

    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "vf_cut.cli",
            "reuse-or-status",
            str(video),
        ],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    assert payload["hit"] is False
    assert len(str(payload["video_fingerprint"])) == 64
    assert str(payload["cache_dir"]).startswith(
        str(tmp_path / "shared")
    )


def test_cli_reuse_or_status_missing_video(tmp_path: Path) -> None:
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "vf_cut.cli",
            "reuse-or-status",
            str(tmp_path / "missing.mp4"),
        ],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )

    assert result.returncode == 1
    payload = json.loads(result.stdout)
    assert payload["ok"] is False
    assert payload["error_code"] == "source_missing"


def test_shared_cache_disabled_blocks_analyze_reuse_and_publish(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import wave as _wav

    shared_root = tmp_path / "shared"
    monkeypatch.setenv("VF_STUDIO_VIDEO_CACHE_DIR", str(shared_root))
    monkeypatch.setenv("VF_STUDIO_DISABLE_SHARED_CACHE", "1")
    info = _fake_media(tmp_path)
    clips = [_word_clip(1, "frase qualquer", 0.0, 1.0)]
    calls = {"count": 0}

    def counting_transcribe(*_args, **_kwargs):
        calls["count"] += 1
        return SimpleNamespace(
            clips=clips,
            language="pt",
            language_probability=1.0,
            duration_sec=4.0,
            model_size="large-v3",
            model_used="large-v3",
            device_used="cpu",
            device_requested="auto",
            cuda_fallback_reason="",
            compute_type="int8",
            editorial_counts={},
        )

    def make_assets(work: Path):
        def _ensure(*_args, **_kwargs):
            return SimpleNamespace(
                media=info,
                wav_path=work / "analysis_16k.wav",
                rms_path=work / "rms_10ms.npy",
                analysis_json=work / "analysis.json",
                input_lufs=-16.0,
                applied_gain_db=0.0,
                output_lufs=-16.0,
            )

        return _ensure

    def _prepare(work: Path) -> None:
        _write_work_files(work, info, clips)
        (work / "analysis.json").write_text("{}", encoding="utf-8")
        with _wav.open(str(work / "analysis_16k.wav"), "wb") as handle:
            handle.setnchannels(1)
            handle.setsampwidth(2)
            handle.setframerate(16000)
            handle.writeframes(bytes([0, 0]) * 16000)

    monkeypatch.setattr(mcp_server, "transcribe_clips", counting_transcribe)
    for index in (1, 2):
        work = tmp_path / f"disabled_work_{index}"
        _prepare(work)
        monkeypatch.setattr(
            mcp_server, "ensure_analysis_assets", make_assets(work)
        )
        result = mcp_server._analyze_impl(
            str(Path(info.path)), str(work), "pt", "large-v3", False
        )
        assert result["ok"] is True
        assert result["reused_from_shared_cache"] is False
    # Whisper ran for both works: nothing was read from or written
    # to the shared cache while disabled.
    assert calls["count"] == 2
    assert not shared_root.exists()

    reuse = mcp_server._reuse_or_status_impl(
        str(Path(info.path)),
        str(tmp_path / "clone_out"),
    )
    assert reuse["ok"] is False
    assert reuse["reason"] == "shared_cache_disabled"
    assert not shared_root.exists()
    assert not (tmp_path / "clone_out").exists()

    plan = _four_segment_verify_plan(tmp_path)
    published = mcp_server._publish_shared_base(
        tmp_path / "disabled_work_1", plan, {}
    )
    assert published["published"] is False
    assert published["reason"] == "shared_cache_disabled"
    assert not shared_root.exists()


def test_replace_preserves_hallucination_drops(
    tmp_path: Path,
) -> None:
    info = _fake_media(tmp_path)
    hallucination = _word_clip(2, "tchau isolado", 2.5, 4.0).model_copy(
        update={"flags": ["HALLUCINATION"]}
    )
    clips = [
        _word_clip(1, "primeira fala aqui", 0.0, 2.0),
        hallucination,
        _word_clip(3, "terceira fala aqui", 4.5, 6.0),
        _word_clip(10, "decimo clipe descartado", 6.5, 8.0),
    ]
    work = tmp_path / "replace_hallucination_work"
    _write_work_files(work, info, clips)

    first = planner.build_cut_plan(
        work,
        discard_clip_ids=[10],
        update_mode="replace",
        auto_drop_hallucinations=True,
    )
    assert 2 in first.dropped_clip_ids
    assert 10 in first.dropped_clip_ids

    second = planner.build_cut_plan(
        work,
        discard_clip_ids=[10],
        update_mode="replace",
        auto_drop_hallucinations=True,
    )
    assert 2 in second.dropped_clip_ids

    kept = planner.build_cut_plan(
        work,
        discard_clip_ids=[10],
        confirm_keep_clip_ids=[2],
        update_mode="replace",
        auto_drop_hallucinations=True,
    )
    assert 2 not in kept.dropped_clip_ids
    assert 10 in kept.dropped_clip_ids

    not_forced = planner.build_cut_plan(
        work,
        discard_clip_ids=[10],
        update_mode="replace",
        auto_drop_hallucinations=False,
    )
    assert 2 not in not_forced.dropped_clip_ids


def test_annotate_destructive_trim_flags_unique_content() -> None:
    from vf_cut.planner_gates import _annotate_destructive_trim

    clip = _word_clip(
        5, "alpha beta gamma delta epsilon", 10.0, 14.0
    )
    previous = _word_clip(4, "falando de outro assunto", 6.0, 9.0)
    following = _word_clip(6, "continuando a conversa", 15.0, 18.0)
    action = {
        "clip_id": 5,
        "trim_start_at_word_index": 3,
    }

    annotated = _annotate_destructive_trim(
        action,
        {5: clip, 4: previous, 6: following},
        [previous, clip, following],
    )

    assert annotated.get("may_trigger_destructive_drop") is True
    assert annotated.get("preferred_alternative") == (
        "trim_previous_clip_end"
    )
    safe = _annotate_destructive_trim(
        {"clip_id": 5, "trim_start_at_word_index": 1},
        {5: clip, 4: previous, 6: following},
        [previous, clip, following],
    )
    assert safe.get("may_trigger_destructive_drop") is None


def test_verify_local_probe_refines_suggestion_when_phrase_missing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        verify, "detect_cuda_available", lambda: False
    )
    model = _CountingVerifyModel()
    factory = lambda *args, **kwargs: model  # noqa: E731
    audio = np.full(75 * 16000, 0.05, dtype=np.float32)
    work = tmp_path / "verify probe work"
    clips = [_word_clip(1, "fala inicial sem eco", 0.0, 4.0)]

    summary = verify.run_read_only_verify(
        _three_chunk_verify_plan(tmp_path),
        clips,
        audio,
        work,
        model_factory=factory,
    )

    probed = [
        item
        for item in summary.heard_repetitions
        if item.get("local_probe_words")
    ]
    assert probed
    assert probed[0]["local_probe_words"] == ["ola", "ola"]
    suggestion = probed[0].get("discard_range_suggestion")
    assert suggestion is not None
    assert float(suggestion["end_sec"]) > float(
        suggestion["start_sec"]
    )


def test_plan_impl_structured_planner_and_validation_errors(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from pydantic import ValidationError

    from vf_cut.planner_trims import PlannerError

    cases = [
        (PlannerError("trim_word_mismatch: boom"), "trim_word_mismatch"),
        (
            PlannerError("trim_index_out_of_range: boom"),
            "trim_index_out_of_range",
        ),
        (
            PlannerError("overlapping_excisions: boom"),
            "overlapping_excisions",
        ),
        (PlannerError("generic boom"), "planner_error"),
        (ValueError("bad argument"), "invalid_plan_args"),
    ]
    try:
        models.ClipTrim.model_validate({})
    except ValidationError as exc:
        cases.append((exc, "invalid_plan_args"))
    for exc, expected_code in cases:
        def _raise(*_args, _exc=exc, **_kwargs):
            raise _exc

        monkeypatch.setattr(
            mcp_server.planner, "build_cut_plan", _raise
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
        assert payload["ok"] is False
        assert payload["error_code"] == expected_code
        assert payload["fix_hint"]
        assert payload["error_code"] != "internal_error"


def test_merge_add_trim_clips_conflict_returns_structured_error(
    tmp_path: Path,
) -> None:
    info = _fake_media(tmp_path)
    clips = [_word_clip(1, "um dois tres quatro", 0.0, 2.0)]
    work = tmp_path / "work_trim_conflict"
    _write_work_files(work, info, clips)
    planner.build_cut_plan(work, clips=clips, dry_run=False)
    plan_payload = json.loads(
        (work / "cut_plan.json").read_text(encoding="utf-8")
    )
    plan_payload["applied_trims"] = [
        models.ClipTrim(
            clip_id=1,
            trim_start_at_word_index=3,
            expected_start_word="quatro",
            force=True,
        ).model_dump(mode="json")
    ]
    (work / "cut_plan.json").write_text(
        json.dumps(plan_payload), encoding="utf-8"
    )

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
        True,
        update_mode="merge",
        add_trim_clips=[
            {
                "clip_id": 1,
                "trim_end_before_word_index": 1,
                "expected_end_before_word": "dois",
            }
        ],
    )

    assert payload["ok"] is False
    assert payload["error_code"] == "trim_bounds_conflict"
    assert payload["fix_hint"]
    assert payload["error_code"] != "internal_error"


def test_merge_realigns_restored_clip_in_aligned_ids(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import wave as wav_module

    info = _fake_media(tmp_path)
    work = tmp_path / "work_restore_align"
    clips = [
        _word_clip(84, "primeira fala descartada", 0.0, 2.0),
        _word_clip(85, "a fala restaurada importante", 2.5, 4.0),
    ]
    _write_work_files(work, info, clips)
    wav_path = work / "analysis_16k.wav"
    with wav_module.open(str(wav_path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(16000)
        handle.writeframes(b"\x00\x00" * 16000)
    first = planner.build_cut_plan(
        work,
        clips=clips,
        discard_clip_ids=[85],
        auto_drop_hallucinations=True,
    )
    assert 85 in first.dropped_clip_ids

    captured: dict[str, object] = {}

    def fake_align(clips_in, ids, _audio, _work, **_kwargs):
        captured["ids"] = set(ids)
        return list(clips_in), sorted(ids), None

    monkeypatch.setattr(
        planner.aligner, "align_clips_for_trims", fake_align
    )
    merged = planner.build_cut_plan(
        work,
        clips=clips,
        update_mode="merge",
        add_discard_clip_ids=[84],
        remove_discard_clip_ids=[85],
        auto_drop_hallucinations=True,
        align_scope="all_kept",
    )
    assert 85 not in merged.dropped_clip_ids
    assert 84 in merged.dropped_clip_ids
    assert 85 in merged.aligned_clip_ids
    assert captured["ids"] == {85}


def test_canonical_number_equivalence_and_destructive_warning() -> None:
    assert planner_gates._canonical_number_token("quatro") == "4"
    assert planner_gates._canonical_number_token("4") == "4"
    assert planner_gates._canonical_number_token("dezoito") == "18"
    assert planner_gates._canonical_number_token("noventa") == "90"
    assert planner_gates._canonical_number_token("cento") == "100"
    assert planner_gates._canonical_number_token("mil") == "1000"
    assert planner_gates._tokens_match("quatro", "4") is True
    assert planner_gates._tokens_match("4", "4") is True
    assert planner_gates._tokens_match("quatro", "cinco") is False
    dropped = _word_clip(35, "Esses foram os 4 países", 0.0, 2.0)
    covered = _word_clip(36, "quatro países diferentes", 2.1, 4.0)
    covered_warnings = planner._destructive_drop_warnings(
        [dropped, covered],
        {35},
        {36},
        set(),
        source_clips=[dropped, covered],
    )
    assert not any(
        warning.clip_id == 35
        and "dado numérico/data exclusivo" in warning.note
        for warning in covered_warnings
    )
    uncovered = _word_clip(36, "cinco países diferentes", 2.1, 4.0)
    uncovered_warnings = planner._destructive_drop_warnings(
        [dropped, uncovered],
        {35},
        {36},
        set(),
        source_clips=[dropped, uncovered],
    )
    assert any(
        warning.clip_id == 35
        and "dado numérico/data exclusivo" in warning.note
        for warning in uncovered_warnings
    )


def test_glossary_filters_colloquial_noise_and_requires_recurrence() -> None:
    clip = _word_clip(
        1,
        "usamos SkyDrive hoje e AgentTab sempre com OpenAI tambem "
        "nem meio resolve escreve bonitinho "
        "nem meio resolve escreve bonitinho "
        "nem meio resolve escreve bonitinho "
        "kubernetes kubernetes kubernetes casa casa",
        0.0,
        12.0,
    )
    candidates = asr.extract_post_transcript_glossary_candidates(
        [clip], []
    )
    folded = {
        " ".join(asr._normalize_tokens(item)) for item in candidates
    }
    assert any("skydrive" in item for item in folded)
    assert any("agenttab" in item for item in folded)
    assert any("openai" in item for item in folded)
    assert any("kubernetes" in item for item in folded)
    assert not any(
        noise in item
        for item in folded
        for noise in (
            "nem",
            "meio",
            "resolve",
            "escreve",
            "bonitinho",
        )
    )
    assert "casa" not in folded


def test_glossary_candidates_block_portuguese_stopwords() -> None:
    clip = _word_clip(
        1,
        "entao porque agora gente coisa assim quando onde sobre "
        "muito mais menos tudo nada aqui ali tipo fala falava "
        "usando fazendo vamos pode quer sabe hoje sempre nunca "
        "depois antes ainda melhor pior",
        0.0,
        30.0,
    )

    candidates = asr.extract_post_transcript_glossary_candidates(
        [clip], []
    )

    folded = {
        " ".join(asr._normalize_tokens(item)) for item in candidates
    }
    for stopword in (
        "entao",
        "porque",
        "agora",
        "gente",
        "coisa",
        "assim",
        "quando",
        "onde",
        "sobre",
        "muito",
        "mais",
        "menos",
        "tudo",
        "nada",
        "tipo",
        "fala",
        "falava",
        "usando",
        "fazendo",
        "vamos",
        "pode",
        "quer",
        "sabe",
        "hoje",
        "depois",
        "antes",
        "ainda",
        "melhor",
        "pior",
    ):
        assert stopword not in folded


def test_annotate_destructive_trim_replaces_inverting_trim_start() -> None:
    from vf_cut.planner_gates import _annotate_destructive_trim

    left = _word_clip(
        10, "primeira parte alfa beta gama", 0.0, 2.0
    )
    right = _word_clip(
        11, "beta gama nova conclusao", 2.5, 4.5
    )
    action = {
        "clip_id": 11,
        "trim_start_at_word_index": 2,
        "expected_start_word": "nova",
    }

    annotated = _annotate_destructive_trim(
        action,
        {10: left, 11: right},
        [left, right],
    )

    assert "trim_start_at_word_index" not in annotated
    assert annotated["clip_id"] == 10
    assert annotated["trim_end_before_word_index"] == 3
    assert annotated["expected_end_before_word"] == "beta"


def test_plan_impl_warns_auto_apply_replaced_saved_plan(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    previous = _synthetic_plan(tmp_path).model_copy(
        update={
            "applied_trims": [
                models.ClipTrim(
                    clip_id=1,
                    trim_end_before_word_index=1,
                    expected_end_before_word="assunto",
                )
            ]
        }
    )
    (tmp_path / "cut_plan.json").write_text(
        previous.model_dump_json(), encoding="utf-8"
    )
    current = _synthetic_plan(tmp_path).model_copy(update={"applied_trims": []})
    monkeypatch.setattr(
        mcp_server.planner,
        "build_cut_plan",
        lambda *args, **kwargs: current,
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
        update_mode="replace",
        auto_apply_safe_actions=True,
        trim_clips=[
            {
                "clip_id": 1,
                "trim_end_before_word_index": 1,
                "expected_end_before_word": "assunto",
            }
        ],
    )

    assert payload["ok"] is True
    assert payload["auto_apply_replaced_saved_plan"] is True
    assert "auto_apply_replaced_saved_plan" in payload[  # type: ignore[operator]
        "advisory_warnings"
    ]
    assert payload["fix_hint"] == (
        "Rode auto_apply_safe_actions=True primeiro sem listas manuais "
        "e depois refine com update_mode='merge' + "
        "add_discard_clip_ids/add_trim_clips"
    )


def test_glossary_filters_common_words_and_single_uppercase_noise() -> None:
    clips = [
        _word_clip(
            1, "Esse modelo neve aparece aqui com SWI isolado", 0.0, 2.0
        ),
        _word_clip(2, "BENT aparece uma vez somente", 2.0, 4.0),
        _word_clip(
            3, "marca DeepSWE aqui e DeepSWE ali", 4.0, 6.0
        ),
        _word_clip(
            4, "usamos AgentTab aqui e AgentTab ali", 6.0, 8.0
        ),
    ]

    candidates = asr.extract_post_transcript_glossary_candidates(clips, [])
    folded = {
        " ".join(asr._normalize_tokens(item)) for item in candidates
    }

    assert "deepswe" in folded
    assert "agenttab" in folded
    for noise in ("esse", "modelo", "neve", "swi", "bent"):
        assert noise not in folded


def test_auto_apply_safe_actions_rejects_destructive_drop(tmp_path: Path) -> None:
    clips = [
        _word_clip(1, "alfa beta gama delta unico", 0.0, 2.0),
        _word_clip(2, "outra coisa completamente diferente", 2.2, 4.0),
    ]
    build = _auto_apply_with_action(
        tmp_path,
        clips,
        {"drop_clip_ids": [1]},
    )
    assert build.plan.dropped_clip_ids == []
    assert build.plan.destructive_drop_warnings == []
    assert build.plan.auto_applied_actions == []


def test_auto_apply_discards_static_long_silent_gaps(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_cut import planner_build

    info = _fake_media(tmp_path)
    source = Path(info.path)
    work = tmp_path / "work_static_gap"
    work.mkdir(parents=True, exist_ok=True)
    plan = _synthetic_plan(tmp_path).model_copy(
        update={
            "long_silent_gaps": [
                models.LongSilentGap(
                    source_start_sec=1.0,
                    source_end_sec=33.0,
                    duration_sec=32.0,
                    edit_sec=0.0,
                    visual_kind="unchecked",
                )
            ]
        }
    )
    monkeypatch.setattr(
        planner,
        "probe_gap_visual_motion",
        lambda *_args, **_kwargs: (0.0, "static_pause"),
    )
    build = SimpleNamespace(plan=plan)
    updated = planner_build._auto_discard_static_long_gaps(
        build,
        work=work,
        dry_run=False,
    )
    assert source.is_file()
    assert updated.plan.long_silent_gaps == []
    assert any(
        entry.get("action") == "discard_long_silent_gap"
        for entry in updated.plan.auto_applied_actions
    )


def test_cut_export_fails_closed_on_stale_transcript_drift(
    tmp_path: Path,
) -> None:
    from vf_core.contracts import EditedTranscript

    info = _fake_media(tmp_path)
    clips = [
        _word_clip(1, "primeiro assunto", 0.1, 0.45),
        _word_clip(2, "segundo topico", 0.5, 0.9),
    ]
    work = tmp_path / "work_drift"
    _write_work_files(work, info, clips)
    plan = planner.build_cut_plan(work, clips=clips)
    transcript_path = work / "edited_transcript.json"
    stale = EditedTranscript.model_validate_json(
        transcript_path.read_text(encoding="utf-8")
    ).model_copy(
        update={
            "edited_duration_sec": float(plan.edited_duration_sec) + 2.0
        }
    )
    transcript_path.write_text(
        stale.model_dump_json(indent=2),
        encoding="utf-8",
    )
    (work / "transcript.json").unlink()
    payload = mcp_server._export_impl(
        str(work),
        str(tmp_path / "out_drift"),
        ["kdenlive"],
        False,
    )
    assert payload["ok"] is False
    assert payload["error_code"] == "transcript_duration_drift"


def test_rhetorical_parallel_enumeration_is_not_internal_restart() -> None:
    text = (
        "Todos os modelos, todos os big techs, "
        "todos os grandes laboratórios"
    )
    assert asr._detect_internal_restart(text) is False
    assert asr._detect_internal_restart("cada modelo, cada empresa, cada time") is False
    assert (
        asr._detect_internal_restart(
            "Todos os modelos, todos os modelos falharam"
        )
        is True
    )
    assert (
        asr._detect_internal_restart(
            "você não vai... você não vai conseguir abrir"
        )
        is True
    )


def test_high_vad_content_clip_is_protected_from_acoustic_hallucination() -> None:
    protected = models.AtomicClip(
        clip_id=1,
        start_sample=0,
        end_sample=models.seconds_to_samples(0.5),
        text="modelos grandes",
        vad_speech_prob=0.92,
    )
    isolated_low_vad = models.AtomicClip(
        clip_id=2,
        start_sample=models.seconds_to_samples(5.0),
        end_sample=models.seconds_to_samples(5.5),
        text="modelos grandes",
        vad_speech_prob=0.20,
    )
    asr._mark_clip_flags([protected, isolated_low_vad])
    assert "HALLUCINATION" not in protected.flags
    assert "HALLUCINATION" in isolated_low_vad.flags


def test_phase1_protocol_run_convergence_and_stagnation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_core.decup_protocol import DecupRequest

    info = _fake_media(tmp_path)
    clips = [
        _word_clip(1, "alfa beta gama delta", 0.0, 1.5),
        _word_clip(2, "outra fala unica aqui", 1.8, 3.2),
    ]
    work = tmp_path / "work_protocol_convergence"
    _write_work_files(work, info, clips)
    planner.build_cut_plan(work, clips=clips, inspect_long_gaps=False)
    report = work / "verify_report.json"
    script = work / "verify_script.md"
    report.write_text("{}\n", encoding="utf-8")
    script.write_text("# verify\n", encoding="utf-8")
    calls: list[dict[str, object]] = []
    unloaded: list[bool] = []

    def fake_analyze(
        _video_path: str,
        work_dir: str = "",
        **_kwargs: object,
    ) -> dict[str, object]:
        return {"ok": True, "work_dir": work_dir or str(work)}

    monkeypatch.setattr(cli, "_analyze_impl", fake_analyze)
    monkeypatch.setattr(
        cli.asr,
        "unload_asr_models",
        lambda: unloaded.append(True),
    )

    def stagnant_plan(
        work_dir: str,
        **kwargs: object,
    ) -> dict[str, object]:
        calls.append({"work_dir": work_dir, **kwargs})
        return {
            "ok": True,
            "status": "needs_review",
            "verify_passed": False,
            "repetition_gate_passed": False,
            "export_blocked": True,
            "blocking_reasons": [
                "verify_not_passed",
                "repetition_gate_failed",
            ],
            "plan_path": str(work / "cut_plan.json"),
            "residual_repetitions": [
                {"kind": "internal_restart", "sentence_ids": [1]}
            ],
            "pending_heard_repetitions": [],
            "destructive_drop_warnings": [],
            "verify_summary": {
                "plan_signature": "stable-signature",
                "verify_report_path": str(report),
                "verify_script_path": str(script),
            },
        }

    monkeypatch.setattr(cli, "_plan_impl", stagnant_plan)
    request = DecupRequest(
        engine="vf_cut",
        video_path=info.path,
        work_dir=str(work),
        output_dir=str(tmp_path / "out_stagnant"),
        auto_approve_clean=True,
        update_mode="replace",
    )
    result = cli._run_protocol(request)
    assert result.status == "needs_review"
    assert result.review_summary["convergence_passes"] == 2
    assert result.review_summary["stagnated"] is True
    assert len(calls) == 2
    assert calls[0]["auto_apply_safe_actions"] is True
    assert calls[0]["update_mode"] == "replace"
    assert calls[1]["update_mode"] == "merge"
    assert unloaded == [True]

    calls.clear()
    pass_number = {"value": 0}

    def converging_plan(
        work_dir: str,
        **kwargs: object,
    ) -> dict[str, object]:
        calls.append({"work_dir": work_dir, **kwargs})
        pass_number["value"] += 1
        if pass_number["value"] == 1:
            return {
                "ok": True,
                "status": "needs_review",
                "verify_passed": False,
                "repetition_gate_passed": False,
                "export_blocked": True,
                "blocking_reasons": [
                    "verify_not_passed",
                    "repetition_gate_failed",
                ],
                "plan_path": str(work / "cut_plan.json"),
                "residual_repetitions": [
                    {"kind": "internal_restart", "sentence_ids": [1]}
                ],
                "pending_heard_repetitions": [],
                "destructive_drop_warnings": [],
                "verify_summary": {
                    "plan_signature": "first-signature",
                    "verify_report_path": str(report),
                    "verify_script_path": str(script),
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
            "verify_summary": {
                "plan_signature": "converged-signature",
                "verify_report_path": str(report),
                "verify_script_path": str(script),
            },
        }

    monkeypatch.setattr(cli, "_plan_impl", converging_plan)
    monkeypatch.setattr(
        cli,
        "_export_impl",
        lambda *_args, **_kwargs: {"ok": True, "outputs": []},
    )
    converged = cli._run_protocol(
        request.model_copy(
            update={"output_dir": str(tmp_path / "out_converged")}
        )
    )
    assert converged.status == "completed"
    assert converged.review_summary["convergence_passes"] == 2
    assert converged.review_summary["stagnated"] is False
    assert len(calls) == 2
