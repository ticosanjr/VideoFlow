from __future__ import annotations

import json
import subprocess
import sys
import tomllib
import wave
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from vf_core.contracts import AudioEnvelope, EditedTranscript, JobState
from vf_core.envelope import BaseTimeline
from vf_core.kdenlive import validate_kdenlive_file

from vf_decup import asr, cli, mcp_server, models, setup_local, verify
from vf_decup.aligner import normalize_token_for_mms


@pytest.fixture(scope="session")
def synthetic_video(tmp_path_factory: pytest.TempPathFactory) -> Path:
    directory = tmp_path_factory.mktemp("e2e_media")
    output = directory / "synthetic_video.mp4"
    command = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-f",
        "lavfi",
        "-i",
        "testsrc2=size=320x180:rate=30:duration=4",
        "-f",
        "lavfi",
        "-i",
        "sine=frequency=440:sample_rate=48000:duration=4",
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "96k",
        "-shortest",
        str(output),
    ]
    subprocess.run(command, check=True, capture_output=True)
    return output


def _fake_transcribe(
    audio: np.ndarray,
    rms: np.ndarray,
    *,
    language: str = "pt",
    model_size: str = "large-v3",
    glossary: object = (),
    topic: str = "",
    initial_prompt: str = "",
    vad_probs_fn: object = None,
    model_factory: object = None,
    vad_threshold: float = 0.5,
    non_speech_min_sec: float = 1.2,
    non_speech_min_db: float = -24.0,
    video_path: object = None,
) -> asr.AsrTranscriptionResult:
    del glossary, topic, initial_prompt, vad_probs_fn, model_factory
    del rms, vad_threshold, non_speech_min_sec, non_speech_min_db
    del video_path
    words = [
        asr.RawAsrWord("abertura", 12000, 26400, 0.9, 0.0, 1.0),
        asr.RawAsrWord("primeira.", 28800, 43200, 0.9, 0.0, 1.0),
        asr.RawAsrWord("frase", 62400, 76800, 0.9, 0.0, 1.0),
        asr.RawAsrWord("secreta", 79200, 93600, 0.9, 0.0, 1.0),
        asr.RawAsrWord("unica", 96000, 110400, 0.9, 0.0, 1.0),
        asr.RawAsrWord("final.", 139200, 153600, 0.9, 0.0, 1.0),
    ]
    bins = max(0, int(audio.size // 160))
    return asr.AsrTranscriptionResult(
        words=words,
        vad_probs_10ms=np.ones(bins, dtype=np.float64),
        non_speech_spans=[],
        language=language,
        language_probability=0.98,
        duration_sec=audio.size / asr.ASR_SAMPLE_RATE,
        model_size=model_size,
        device_used="cpu",
        device_requested="cpu",
        compute_type="int8",
        cuda_fallback_reason=None,
        chunk_count=1,
    )


def _fake_align(
    words: list[asr.RawAsrWord],
    audio: np.ndarray,
    *,
    work_dir: Path | None = None,
    language: str = "pt",
    device: str = "auto",
    bundle_loader: object = None,
) -> tuple[list[models.WordNode], str | None]:
    del audio, work_dir, device, bundle_loader
    nodes: list[models.WordNode] = []
    for index, word in enumerate(words):
        nodes.append(
            models.WordNode(
                word_id=index,
                clip_id=0,
                index_in_clip=index,
                text=word.text,
                norm_text=normalize_token_for_mms(word.text, language),
                phonetic_start_sample=word.start_sample,
                phonetic_end_sample=word.end_sample,
                acoustic_start_sample=word.start_sample,
                acoustic_end_sample=word.end_sample,
                asr_prob=word.probability,
                align_score=0.95,
                align_source="mms",
            )
        )
    return nodes, None


def _fake_verify(
    plan: models.CutPlan,
    graph: models.WordGraph,
    audio_16k: np.ndarray,
    work_dir: Path,
    **kwargs: object,
) -> models.VerifySummary:
    del graph, audio_16k, kwargs
    signature = verify.compute_plan_signature(plan)
    report_path = work_dir / "verify_report.json"
    script_path = work_dir / "verify_script.md"
    summary = models.VerifySummary(
        dead_silences_count=0,
        dead_silences=[],
        heard_repetitions_count=0,
        heard_repetitions=[],
        elapsed_sec=0.01,
        verify_script_path=str(script_path),
        verify_report_path=str(report_path),
        plan_signature=signature,
        incremental_chunks_reused=0,
        incremental_chunks_transcribed=0,
    )
    report_path.write_text(
        json.dumps(summary.model_dump(mode="json"), indent=2) + "\n",
        encoding="utf-8",
    )
    script_path.write_text(
        "# Verify Script\n\n## Problemas Ouvidos no Áudio Editado\n\n"
        "- Nenhuma repetição ouvida.\n",
        encoding="utf-8",
    )
    return summary


@pytest.fixture(autouse=True)
def _disable_shared_cache(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mcp_server, "_shared_cache_enabled", lambda: False)


@pytest.fixture
def fake_models(monkeypatch: pytest.MonkeyPatch) -> dict[str, list[str]]:
    calls: dict[str, list[str]] = {
        "transcribe": [],
        "align": [],
        "unload_asr": [],
        "unload_aligner": [],
    }

    def transcribe(*args: object, **kwargs: object) -> asr.AsrTranscriptionResult:
        calls["transcribe"].append("called")
        return _fake_transcribe(*args, **kwargs)

    def align(*args: object, **kwargs: object) -> tuple[list[models.WordNode], str | None]:
        calls["align"].append("called")
        return _fake_align(*args, **kwargs)

    monkeypatch.setattr(mcp_server, "transcribe_audio_batched", transcribe)
    monkeypatch.setattr(mcp_server, "align_words_global", align)
    monkeypatch.setattr(
        mcp_server,
        "unload_asr_models",
        lambda: calls["unload_asr"].append("called"),
    )
    monkeypatch.setattr(
        mcp_server,
        "unload_aligner_models",
        lambda: calls["unload_aligner"].append("called"),
    )
    monkeypatch.setattr(verify, "run_read_only_verify", _fake_verify)
    monkeypatch.setattr(
        mcp_server.aligner,
        "aligner_status",
        lambda: {
            "ok": True,
            "torch": True,
            "torchaudio": True,
            "mms_fa": True,
            "cuda": False,
            "backend": "mms_fa",
            "cache_version": "6.0",
        },
    )
    monkeypatch.setattr(
        mcp_server.aligner,
        "probe_aligner",
        lambda **_kwargs: {
            "attempted": True,
            "ok": True,
            "device_used": "cpu",
            "backend": "mms_fa",
            "elapsed_ms": 1.0,
            "error": None,
        },
    )
    monkeypatch.setattr(
        mcp_server,
        "compute_vad_probs_10ms",
        lambda audio: np.ones(max(1, int(np.asarray(audio).size // 160))),
    )
    return calls


def test_e2e_mcp_flow_and_cli(
    synthetic_video: Path,
    tmp_path: Path,
    fake_models: dict[str, list[str]],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    health = mcp_server._health_impl(str(tmp_path / "health_work"))
    assert health["ok"] is True
    assert health["vad_ok"] is True
    assert health["aligner"]["probe"]["ok"] is True
    assert health["package_version"] == "0.5.0"

    work = tmp_path / "work"
    analyzed = mcp_server._analyze_impl(
        str(synthetic_video),
        str(work),
        language="pt",
        model_size="large-v3",
        glossary=["OpenCode"],
        topic="decupagem",
    )
    assert analyzed["ok"] is True
    assert analyzed["clip_count"] >= 1
    assert fake_models["transcribe"] == ["called"]
    assert fake_models["align"] == ["called"]
    assert fake_models["unload_asr"] == ["called"]
    assert fake_models["unload_aligner"] == ["called"]
    for name in (
        "word_graph.json",
        "transcript.json",
        "clips.json",
        "analysis.json",
        "manifest.json",
        "hf_rms_10ms.npy",
    ):
        assert (work / name).is_file()
    graph = models.WordGraph.model_validate_json(
        (work / "word_graph.json").read_text(encoding="utf-8")
    )
    assert graph.version == "0.5"
    assert graph.words
    assert graph.clips

    cached = mcp_server._analyze_impl(
        str(synthetic_video),
        str(work),
        language="pt",
        model_size="large-v3",
        glossary=["OpenCode"],
        topic="decupagem",
    )
    assert cached["ok"] is True
    assert cached["cached"] is True
    assert fake_models["transcribe"] == ["called"]

    transcript_page = mcp_server._transcript_impl(
        str(work),
        0,
        40,
        include_words=True,
    )
    assert transcript_page["ok"] is True
    assert transcript_page["read_progress"]["complete"] is True
    assert transcript_page["clips"]
    word_ids_by_text: dict[str, int] = {}
    for clip in transcript_page["clips"]:
        for word in clip.get("words", []):
            assert isinstance(word.get("word_id"), int)
            word_ids_by_text[str(word["word"])] = int(word["word_id"])

    located = mcp_server._locate_phrase_impl(str(work), "frase")
    assert located["ok"] is True
    assert located["count"] >= 1
    located_match = located["matches"][0]
    assert isinstance(located_match.get("word_id"), int)
    assert located_match["word_id"] == word_ids_by_text["frase"]
    assert located_match["word_ids"] == [word_ids_by_text["frase"]]
    assert any(
        word.get("word_id") == located_match["word_id"]
        for word in located_match.get("words", [])
    )

    planned = mcp_server.cut_plan.fn(
        str(work),
        word_gap_ms=40,
        sentence_gap_ms=110,
        min_cut_silence_ms=160,
        edge_guard_ms=15,
        verify_audio=True,
        inspect_long_gaps=False,
    )
    assert planned["ok"] is True
    assert planned["verify_passed"] is True
    assert planned["repetition_gate_passed"] is True
    assert planned["stats"]["segment_count"] >= 1
    plan = models.CutPlan.model_validate_json(
        (work / "cut_plan.json").read_text(encoding="utf-8")
    )
    assert plan.version == "0.5"
    assert plan.spacing.word_gap_ms == 40
    assert plan.spacing.sentence_gap_ms == 110
    assert plan.spacing.min_cut_silence_ms == 160
    assert plan.verify_summary is not None

    output = tmp_path / "output"
    exported = mcp_server._export_impl(
        str(work),
        str(output),
        ["kdenlive"],
        require_verify=True,
    )
    assert exported["ok"] is True
    assert exported["outputs"]
    job_state = JobState.model_validate_json(
        Path(exported["job_state_path"]).read_text(encoding="utf-8")
    )
    assert job_state.layout_version == 2
    assert "cut" in job_state.completed_stages
    base_timeline = BaseTimeline.model_validate_json(
        Path(exported["base_timeline_path"]).read_text(encoding="utf-8")
    )
    assert base_timeline.tracks
    edited = EditedTranscript.model_validate_json(
        Path(exported["edited_transcript_path"]).read_text(encoding="utf-8")
    )
    assert edited.sentences
    assert Path(exported["source_transcript_path"]).is_file()
    EditedTranscript.model_validate_json(
        Path(exported["source_transcript_path"]).read_text(encoding="utf-8")
    )
    assert Path(exported["audio_envelope_path"]).is_file()
    assert Path(exported["edited_script_path"]).is_file()
    final_kdenlive = Path(exported["kdenlive_final_path"])
    assert final_kdenlive.is_file()
    assert final_kdenlive.name.endswith("_final.kdenlive")
    assert Path(exported["kdenlive_stage_path"]).is_file()
    assert validate_kdenlive_file(final_kdenlive)["video_clips"] >= 1

    reuse = mcp_server._reuse_or_status_impl(str(synthetic_video))
    assert "cache_dir" in reuse
    assert (
        reuse.get("ok") is True
        or reuse.get("reason") == "shared_cache_disabled"
    )

    cli_work = tmp_path / "cli_work"
    assert cli.main(["analyze", str(synthetic_video), str(cli_work)]) == 0
    capsys.readouterr()
    assert (
        cli.main(["transcript", str(cli_work), "--limit", "40", "--compact"])
        == 0
    )
    cli_transcript = json.loads(capsys.readouterr().out)
    assert cli_transcript["compact"] is True
    assert cli_transcript["read_progress"]["complete"] is True
    assert cli_transcript["clips"]
    assert (
        cli.main(
            [
                "plan",
                str(cli_work),
                "--dry-run",
                "--discard-word-id",
                "0",
                "--no-inspect-long-gaps",
            ]
        )
        == 0
    )
    cli_discard_payload = json.loads(capsys.readouterr().out)
    assert cli_discard_payload["ok"] is True
    assert cli_discard_payload["dropped_word_ids"] == [0]
    assert (
        cli.main(
            [
                "plan",
                str(cli_work),
                "--word-gap-ms",
                "40",
                "--sentence-gap-ms",
                "110",
                "--min-cut-silence-ms",
                "160",
                "--edge-guard-ms",
                "15",
                "--verify-audio",
                "--no-inspect-long-gaps",
            ]
        )
        == 0
    )
    plan_payload = json.loads(capsys.readouterr().out)
    assert plan_payload["ok"] is True
    cli_output = tmp_path / "cli_output"
    assert (
        cli.main(
            [
                "export",
                str(cli_work),
                "--output-dir",
                str(cli_output),
            ]
        )
        == 0
    )
    export_payload = json.loads(capsys.readouterr().out)
    assert export_payload["ok"] is True
    assert Path(export_payload["kdenlive_final_path"]).is_file()
    assert cli.main(["health", "--no-probe-aligner"]) == 0
    capsys.readouterr()


def test_cut_analyze_aligner_error_does_not_write_manifest(
    synthetic_video: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(mcp_server, "transcribe_audio_batched", _fake_transcribe)
    monkeypatch.setattr(
        mcp_server,
        "align_words_global",
        lambda *_args, **_kwargs: ([], "optional_extra_align_not_installed"),
    )
    monkeypatch.setattr(mcp_server, "unload_asr_models", lambda: None)
    monkeypatch.setattr(mcp_server, "unload_aligner_models", lambda: None)
    work = tmp_path / "aligner_fail"
    payload = mcp_server._analyze_impl(str(synthetic_video), str(work))
    assert payload["ok"] is False
    assert payload["error_code"] == "aligner_unavailable"
    assert payload["fix_hint"]
    assert not (work / "manifest.json").exists()
    assert not (work / "word_graph.json").exists()


def test_cut_analyze_sample_only_does_not_write_transcript_or_graph(
    synthetic_video: Path,
    tmp_path: Path,
    fake_models: dict[str, list[str]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        mcp_server,
        "sample_audio_for_glossary",
        lambda *_args, **_kwargs: {
            "ok": True,
            "sample_only": True,
            "clip_count": 1,
            "sample_sec": 1.0,
            "sample_text": "Eu uso FastAPI aqui.",
            "cuda_fallback_reason": None,
            "next_step": "sample",
        },
    )
    work = tmp_path / "sample_only"
    payload = mcp_server._analyze_impl(
        str(synthetic_video),
        str(work),
        sample_only=True,
        glossary=["OpenCode"],
    )
    assert payload["ok"] is True
    assert payload["sample_only"] is True
    assert "FastAPI" in payload["sample_text"]
    assert "FastAPI" in payload["post_glossary_candidates"]
    assert not (work / "transcript.json").exists()
    assert not (work / "word_graph.json").exists()
    assert not (work / "manifest.json").exists()


def test_export_fail_closed_gates(
    synthetic_video: Path,
    tmp_path: Path,
    fake_models: dict[str, list[str]],
) -> None:
    work = tmp_path / "gates_work"
    analyzed = mcp_server._analyze_impl(str(synthetic_video), str(work))
    assert analyzed["ok"] is True

    incomplete = mcp_server.cut_plan.fn(str(work), require_full_read=True)
    assert incomplete["ok"] is False
    assert incomplete["error_code"] == "incomplete_transcript_read"

    mcp_server._transcript_impl(str(work), 0, 40)
    no_verify = mcp_server.cut_plan.fn(
        str(work),
        verify_audio=False,
        inspect_long_gaps=False,
        max_pause_ms=75,
        min_silence_ms=200,
    )
    assert no_verify["ok"] is True
    assert no_verify["verify_summary"] is None
    plan = models.CutPlan.model_validate_json(
        (work / "cut_plan.json").read_text(encoding="utf-8")
    )
    assert plan.spacing.word_gap_ms == 75
    assert plan.spacing.min_cut_silence_ms == 200
    verify_blocked = mcp_server._export_impl(
        str(work),
        str(tmp_path / "blocked_output"),
        ["kdenlive"],
        require_verify=True,
    )
    assert verify_blocked["ok"] is False
    assert verify_blocked["error_code"] == "verify_not_run"

    discarded = mcp_server.cut_plan.fn(
        str(work),
        discard_clip_ids=[1],
        verify_audio=False,
        inspect_long_gaps=False,
    )
    assert discarded["ok"] is True
    assert discarded["destructive_drop_warnings"]
    destructive = mcp_server._export_impl(
        str(work),
        str(tmp_path / "blocked_destructive"),
        ["kdenlive"],
        require_verify=False,
    )
    assert destructive["ok"] is False
    assert destructive["error_code"] == "destructive_drop_unconfirmed"


def test_setup_local_installs_mcp_and_testar_vfdecup_command(
    tmp_path: Path,
) -> None:
    target = tmp_path / "Projeto"
    summary = setup_local.run(target, create=True, self_check=False)
    assert summary["ok"] is True
    assert (target / "opencode.json").is_file()
    config = json.loads((target / "opencode.json").read_text(encoding="utf-8"))
    assert "vf_decup" in config["mcp"]
    command = target / ".opencode" / "commands" / "testarVFDecup.md"
    compat_command = target / ".opencode" / "command" / "testarVFDecup.md"
    assert command.is_file()
    assert compat_command.is_file()
    body = command.read_text(encoding="utf-8")
    assert "description:" in body
    for tool_name in (
        "cut_health",
        "cut_analyze",
        "cut_transcript",
        "cut_locate_phrase",
        "cut_plan",
        "cut_export",
        "cut_reuse_or_status",
    ):
        assert tool_name in body
    assert summary["test_command"] == str(command.resolve())


def test_repetition_gate_blocks_export(
    synthetic_video: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repeated = _fake_transcribe(np.zeros(16000, dtype=np.float32), np.zeros(100))

    def repeated_transcribe(*_args: object, **_kwargs: object) -> asr.AsrTranscriptionResult:
        result = repeated
        result.words = [
            asr.RawAsrWord("repete", 48000, 60000, 0.9, 0.0, 1.0),
            asr.RawAsrWord("repete", 62400, 74400, 0.9, 0.0, 1.0),
        ]
        return result

    monkeypatch.setattr(mcp_server, "transcribe_audio_batched", repeated_transcribe)
    monkeypatch.setattr(mcp_server, "align_words_global", _fake_align)
    monkeypatch.setattr(mcp_server, "unload_asr_models", lambda: None)
    monkeypatch.setattr(mcp_server, "unload_aligner_models", lambda: None)
    work = tmp_path / "repeat_work"
    assert mcp_server._analyze_impl(str(synthetic_video), str(work))["ok"] is True
    mcp_server._transcript_impl(str(work), 0, 40)
    planned = mcp_server.cut_plan.fn(
        str(work),
        verify_audio=False,
        inspect_long_gaps=False,
    )
    assert planned["ok"] is True
    assert planned["repetition_gate_passed"] is False
    blocked = mcp_server._export_impl(
        str(work),
        str(tmp_path / "repeat_output"),
        ["kdenlive"],
        require_verify=False,
    )
    assert blocked["ok"] is False
    assert blocked["error_code"] == "repetition_gate_blocked"

def test_cut_transcript_compact_returns_all_clips_and_marks_full_read(
    synthetic_video: Path,
    tmp_path: Path,
    fake_models: dict[str, list[str]],
) -> None:
    del fake_models
    work = tmp_path / "compact_work"
    analyzed = mcp_server._analyze_impl(str(synthetic_video), str(work))
    assert analyzed["ok"] is True
    compact = mcp_server.cut_transcript.fn(str(work), compact=True)
    assert compact["ok"] is True
    assert compact["compact"] is True
    assert compact["next_offset"] is None
    assert compact["read_progress"]["complete"] is True
    assert compact["read_progress"]["read"] == compact["read_progress"]["total"]
    assert compact["clips"]
    assert len(compact["clips"]) == compact["total"]
    for item in compact["clips"]:
        assert set(item) <= {
            "id",
            "t0",
            "t1",
            "w0",
            "w1",
            "text",
            "flags",
            "rg",
            "numbered_words",
            "word_ids_text",
        }
        assert {
            "id",
            "t0",
            "t1",
            "w0",
            "w1",
            "text",
            "flags",
            "rg",
        } <= set(item)
        assert "words" not in item
        assert "start_sec" not in item
        if not item["flags"]:
            assert "numbered_words" not in item
            assert "word_ids_text" not in item
    planned = mcp_server.cut_plan.fn(
        str(work),
        require_full_read=True,
        inspect_long_gaps=False,
    )
    assert planned["ok"] is True

    transcript_path = work / "transcript.json"
    transcript = json.loads(transcript_path.read_text(encoding="utf-8"))
    transcript["clips"][0]["flags"] = ["RETAKE_CANDIDATE"]
    transcript_path.write_text(
        json.dumps(transcript, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    flagged = mcp_server.cut_transcript.fn(str(work), compact=True)
    assert flagged["ok"] is True
    assert flagged["clips"][0]["flags"] == ["RETAKE_CANDIDATE"]
    assert flagged["clips"][0].get("numbered_words")
    word_ids_text = str(flagged["clips"][0].get("word_ids_text") or "")
    assert word_ids_text
    graph = models.WordGraph.model_validate_json(
        (work / "word_graph.json").read_text(encoding="utf-8")
    )
    valid_ids = {word.word_id for word in graph.words}
    parsed_ids = {
        int(token.split(":", 1)[0])
        for token in word_ids_text.split()
        if token.split(":", 1)[0].isdigit()
    }
    assert parsed_ids
    assert parsed_ids <= valid_ids
    assert flagged["clips"][0]["w0"] == min(parsed_ids)
    assert flagged["clips"][0]["w1"] == max(parsed_ids)


def test_cut_plan_merge_mode_requires_add_params(
    synthetic_video: Path,
    tmp_path: Path,
    fake_models: dict[str, list[str]],
) -> None:
    del fake_models
    work = tmp_path / "merge_error"
    assert mcp_server._analyze_impl(str(synthetic_video), str(work))["ok"] is True
    discard_error = mcp_server.cut_plan.fn(
        str(work),
        update_mode="merge",
        discard_clip_ids=[0],
    )
    assert discard_error["ok"] is False
    assert discard_error["error_code"] == "merge_mode_requires_add_params"
    assert discard_error["fix_hint"]
    trim_error = mcp_server.cut_plan.fn(
        str(work),
        update_mode="merge",
        trim_clips=[
            {
                "clip_id": 0,
                "trim_start_at_word_index": 0,
                "expected_start_word": "abertura",
            }
        ],
    )
    assert trim_error["ok"] is False
    assert trim_error["error_code"] == "merge_mode_requires_add_params"
    word_error = mcp_server.cut_plan.fn(
        str(work),
        update_mode="merge",
        discard_word_ids=[0],
    )
    assert word_error["ok"] is False
    assert word_error["error_code"] == "merge_mode_requires_add_params"


def test_cut_analyze_emits_vfr_warning_fresh_cached_and_sample_only(
    synthetic_video: Path,
    tmp_path: Path,
    fake_models: dict[str, list[str]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del fake_models
    real_ensure = mcp_server.ensure_analysis_assets

    def vfr_ensure(
        video_path: str | Path,
        work_dir: str | Path,
        *,
        force: bool = False,
    ) -> object:
        assets = real_ensure(video_path, work_dir, force=force)
        vfr_media = assets.media.model_copy(
            update={
                "is_vfr": True,
                "r_frame_rate": "30/1",
                "avg_frame_rate": "24/1",
            }
        )
        (Path(work_dir) / "media.json").write_text(
            vfr_media.model_dump_json(),
            encoding="utf-8",
        )
        return replace(assets, media=vfr_media)

    monkeypatch.setattr(mcp_server, "ensure_analysis_assets", vfr_ensure)
    work = tmp_path / "vfr_work"
    fresh = mcp_server._analyze_impl(str(synthetic_video), str(work))
    assert fresh["ok"] is True
    assert "VFR" in str(fresh["vfr_warning"])
    cached = mcp_server._analyze_impl(str(synthetic_video), str(work))
    assert cached["ok"] is True
    assert cached["cached"] is True
    assert "VFR" in str(cached["vfr_warning"])

    sample_work = tmp_path / "vfr_sample"
    sample = mcp_server._analyze_impl(
        str(synthetic_video),
        str(sample_work),
        sample_only=True,
    )
    assert sample["ok"] is True
    assert "VFR" in str(sample["vfr_warning"])


def test_audio_only_analysis_and_export_hide_v1(
    tmp_path: Path,
    fake_models: dict[str, list[str]],
) -> None:
    del fake_models
    audio_path = tmp_path / "speech_only.wav"
    sample_rate = 16000
    duration = 4
    samples = np.zeros(sample_rate * duration, dtype="<i2")
    with wave.open(str(audio_path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(sample_rate)
        handle.writeframes(samples.tobytes())
    work = tmp_path / "audio_work"
    analyzed = mcp_server._analyze_impl(str(audio_path), str(work))
    assert analyzed["ok"] is True
    manifest = json.loads((work / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["audio_only"] is True
    compact = mcp_server.cut_transcript.fn(str(work), compact=True)
    assert compact["ok"] is True
    planned = mcp_server.cut_plan.fn(
        str(work),
        verify_audio=True,
        inspect_long_gaps=False,
    )
    assert planned["ok"] is True
    output = tmp_path / "audio_output"
    exported = mcp_server._export_impl(
        str(work),
        str(output),
        ["kdenlive"],
        require_verify=True,
    )
    assert exported["ok"] is True
    job = JobState.model_validate_json(
        Path(exported["job_state_path"]).read_text(encoding="utf-8")
    )
    assert job.hide_v1 is True
    assert Path(exported["kdenlive_final_path"]).is_file()
    validate_kdenlive_file(Path(exported["kdenlive_final_path"]))

def test_cut_plan_discard_word_ids_and_merge_add_remove_e2e(
    synthetic_video: Path,
    tmp_path: Path,
    fake_models: dict[str, list[str]],
) -> None:
    del fake_models
    work = tmp_path / "discard_word_work"
    assert mcp_server._analyze_impl(str(synthetic_video), str(work))["ok"] is True
    compact = mcp_server.cut_transcript.fn(str(work), compact=True)
    assert compact["ok"] is True
    located = mcp_server.cut_locate_phrase.fn(str(work), "secreta")
    assert located["ok"] is True
    word_id = located["matches"][0]["word_id"]
    assert isinstance(word_id, int)

    planned = mcp_server.cut_plan.fn(
        str(work),
        discard_word_ids=[word_id],
        inspect_long_gaps=False,
    )
    assert planned["ok"] is True
    assert word_id in planned["dropped_word_ids"]
    transcript = EditedTranscript.model_validate_json(
        (work / "edited_transcript.json").read_text(encoding="utf-8")
    )
    edited_words = [
        word.word
        for sentence in transcript.sentences
        for word in sentence.words
    ]
    assert "secreta" not in edited_words

    second_id = mcp_server.cut_locate_phrase.fn(
        str(work), "unica"
    )["matches"][0]["word_id"]
    assert isinstance(second_id, int) and second_id != word_id
    merged = mcp_server.cut_plan.fn(
        str(work),
        update_mode="merge",
        add_discard_word_ids=[second_id],
        inspect_long_gaps=False,
    )
    assert merged["ok"] is True
    assert second_id in merged["dropped_word_ids"]
    assert word_id in merged["dropped_word_ids"]
    removed = mcp_server.cut_plan.fn(
        str(work),
        update_mode="merge",
        remove_discard_word_ids=[second_id],
        inspect_long_gaps=False,
    )
    assert removed["ok"] is True
    assert second_id not in removed["dropped_word_ids"]
    assert word_id in removed["dropped_word_ids"]


def test_e2e_preserves_non_speech_audio_and_allows_discard(
    synthetic_video: Path,
    tmp_path: Path,
    fake_models: dict[str, list[str]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del fake_models
    base = _fake_transcribe(
        np.zeros(16000, dtype=np.float32),
        np.zeros(100, dtype=np.float64),
    )

    def transcribe_with_non_speech(*_args: object, **_kwargs: object) -> asr.AsrTranscriptionResult:
        return asr.AsrTranscriptionResult(
            words=list(base.words),
            vad_probs_10ms=base.vad_probs_10ms,
            non_speech_spans=[(48000, 60000, -18.0)],
            language=base.language,
            language_probability=base.language_probability,
            duration_sec=base.duration_sec,
            model_size=base.model_size,
            device_used=base.device_used,
            device_requested=base.device_requested,
            compute_type=base.compute_type,
            cuda_fallback_reason=None,
            chunk_count=base.chunk_count,
        )

    monkeypatch.setattr(
        mcp_server,
        "transcribe_audio_batched",
        transcribe_with_non_speech,
    )
    work = tmp_path / "non_speech_work"
    analyzed = mcp_server._analyze_impl(str(synthetic_video), str(work))
    assert analyzed["ok"] is True
    assert analyzed["non_speech_clip_count"] >= 1
    graph = models.WordGraph.model_validate_json(
        (work / "word_graph.json").read_text(encoding="utf-8")
    )
    non_speech_clips = [
        clip for clip in graph.clips if clip.kind == "non_speech_audio"
    ]
    assert non_speech_clips
    non_speech_id = non_speech_clips[0].clip_id
    assert mcp_server.cut_transcript.fn(str(work), compact=True)["ok"] is True
    preserved = mcp_server.cut_plan.fn(
        str(work),
        inspect_long_gaps=False,
    )
    assert preserved["ok"] is True
    non_speech_mid = 54000
    assert any(
        models.frame_to_sample(segment.source_in_frame, 30, 1)
        <= non_speech_mid
        <= models.frame_to_sample(segment.source_out_frame, 30, 1)
        for segment in models.CutPlan.model_validate_json(
            (work / "cut_plan.json").read_text(encoding="utf-8")
        ).segments
    )
    discard = mcp_server.cut_plan.fn(
        str(work),
        discard_clip_ids=[non_speech_id],
        inspect_long_gaps=False,
    )
    assert discard["ok"] is True
    assert non_speech_id in discard["dropped_clip_ids"]
    discarded_plan = models.CutPlan.model_validate_json(
        (work / "cut_plan.json").read_text(encoding="utf-8")
    )
    assert not any(
        models.frame_to_sample(segment.source_in_frame, 30, 1)
        <= non_speech_mid
        <= models.frame_to_sample(segment.source_out_frame, 30, 1)
        for segment in discarded_plan.segments
    )


def test_cut_analyze_validates_asr_backend_fail_closed(
    synthetic_video: Path,
    tmp_path: Path,
) -> None:
    work = tmp_path / "invalid_backend"
    payload = mcp_server._analyze_impl(
        str(synthetic_video),
        str(work),
        asr_backend="crisper_whisper",  # type: ignore[arg-type]
    )
    assert payload["ok"] is False
    assert payload["error_code"] == "validation_error"
    assert payload["fix_hint"]
    assert not work.exists()


def test_cut_analyze_propagates_vad_and_writes_post_graph_aligned_words(
    synthetic_video: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, object] = {}

    def transcribe(
        audio: np.ndarray,
        rms: np.ndarray,
        **kwargs: object,
    ) -> asr.AsrTranscriptionResult:
        captured.update(kwargs)
        return _fake_transcribe(audio, rms, **kwargs)

    monkeypatch.setattr(mcp_server, "transcribe_audio_batched", transcribe)
    monkeypatch.setattr(mcp_server, "align_words_global", _fake_align)
    monkeypatch.setattr(mcp_server, "unload_asr_models", lambda: None)
    monkeypatch.setattr(mcp_server, "unload_aligner_models", lambda: None)
    work = tmp_path / "vad_aligned_work"
    analyzed = mcp_server._analyze_impl(
        str(synthetic_video),
        str(work),
        vad_threshold=0.42,
        non_speech_min_sec=0.75,
        non_speech_min_db=-30.0,
    )
    assert analyzed["ok"] is True
    assert captured["vad_threshold"] == 0.42
    assert captured["non_speech_min_sec"] == 0.75
    assert captured["non_speech_min_db"] == -30.0
    graph = models.WordGraph.model_validate_json(
        (work / "word_graph.json").read_text(encoding="utf-8")
    )
    aligned_payload = json.loads(
        (work / "aligned_words.json").read_text(encoding="utf-8")
    )
    assert aligned_payload["version"] == mcp_server.aligner.ALIGNER_CACHE_VERSION
    entries = aligned_payload["entries"]
    speech_clip_ids = {
        clip.clip_id for clip in graph.clips if clip.kind == "speech"
    }
    assert set(entries) == {str(clip_id) for clip_id in speech_clip_ids}
    assert any(key != "0" for key in entries)
    for clip_id_text, items in entries.items():
        clip_id = int(clip_id_text)
        clip_words = [
            word for word in graph.words if word.clip_id == clip_id
        ]
        assert [item["index"] for item in items] == [
            word.word_id for word in clip_words
        ]
        for item, word in zip(items, clip_words, strict=True):
            assert item["text"] == word.text
            assert item["start_sample"] == word.acoustic_start_sample
            assert item["end_sample"] == word.acoustic_end_sample


def test_bridge_writes_audio_envelope_without_word_graph(
    synthetic_video: Path,
    tmp_path: Path,
    fake_models: dict[str, list[str]],
) -> None:
    del fake_models
    work = tmp_path / "envelope_without_graph"
    assert mcp_server._analyze_impl(str(synthetic_video), str(work))["ok"] is True
    assert mcp_server.cut_transcript.fn(str(work), compact=True)["ok"] is True
    planned = mcp_server.cut_plan.fn(
        str(work),
        verify_audio=True,
        inspect_long_gaps=False,
    )
    assert planned["ok"] is True
    (work / "word_graph.json").unlink()
    output = tmp_path / "envelope_output"
    exported = mcp_server._export_impl(
        str(work),
        str(output),
        ["kdenlive"],
        require_verify=True,
    )
    assert exported["ok"] is True
    envelope_path = Path(str(exported["audio_envelope_path"]))
    assert envelope_path.is_file()
    AudioEnvelope.model_validate_json(envelope_path.read_text(encoding="utf-8"))
    job = JobState.model_validate_json(
        Path(exported["job_state_path"]).read_text(encoding="utf-8")
    )
    assert Path(job.audio_envelope_path).is_file()


def test_decup_review_and_apply_protocol_v2(
    synthetic_video: Path,
    tmp_path: Path,
    fake_models: dict[str, list[str]],
) -> None:
    del fake_models
    work = tmp_path / "protocol_v2_work"
    assert mcp_server._analyze_impl(str(synthetic_video), str(work))["ok"] is True
    reviewed = mcp_server.decup_review.fn(str(work))
    assert reviewed["ok"] is True
    assert reviewed["protocol_version"] == "2.0"
    assert reviewed["work_dir"] == str(work.resolve())
    graph = models.WordGraph.model_validate_json(
        (work / "word_graph.json").read_text(encoding="utf-8")
    )
    assert reviewed["total_clips"] == len(graph.clips)
    assert reviewed["total_words"] == len(graph.words)
    assert reviewed["duration_sec"] > 0
    assert reviewed["read_progress"]["complete"] is True
    read_state = json.loads(
        (work / "read_state.json").read_text(encoding="utf-8")
    )
    assert set(read_state["read_clip_ids"]) == {
        clip.clip_id for clip in graph.clips
    }
    for clip in reviewed["clips"]:
        assert {
            "id",
            "kind",
            "t0",
            "t1",
            "w0",
            "w1",
            "text",
            "flags",
            "rg",
        } <= set(clip)
        if clip["kind"] == "speech":
            assert isinstance(clip["w0"], int)
            assert isinstance(clip["w1"], int)
        assert "words" not in clip

    with_words = mcp_server.decup_review.fn(
        str(work),
        include_clean_words=True,
    )
    assert with_words["ok"] is True
    for clip in with_words["clips"]:
        if clip["kind"] != "speech":
            continue
        assert clip["words"]
        assert all(
            isinstance(word.get("word_id"), int)
            and word.get("word")
            for word in clip["words"]
        )

    transcript_path = work / "transcript.json"
    transcript = json.loads(transcript_path.read_text(encoding="utf-8"))
    clip0_id = int(transcript["clips"][0]["clip_id"])
    transcript["clips"][0]["flags"] = ["RETAKE_CANDIDATE"]
    transcript_path.write_text(
        json.dumps(transcript, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    flagged = mcp_server.decup_review.fn(str(work))
    assert flagged["ok"] is True
    assert flagged["clips"][0]["flags"] == ["RETAKE_CANDIDATE"]
    assert "words" in flagged["clips"][0]
    assert any(
        candidate["kind"] == "retake_candidate"
        and candidate["clip_ids"] == [clip0_id]
        and candidate["word_ids"]
        for candidate in flagged["editorial_candidates"]
    )
    assert flagged["editorial_counts"].get("RETAKE_CANDIDATE") == 1

    first_id = int(
        mcp_server.cut_locate_phrase.fn(str(work), "secreta")["matches"][0][
            "word_id"
        ]
    )
    second_id = int(
        mcp_server.cut_locate_phrase.fn(str(work), "unica")["matches"][0][
            "word_id"
        ]
    )
    applied = mcp_server.decup_apply.fn(
        str(work),
        word_gap_ms=40,
        sentence_gap_ms=110,
        min_cut_silence_ms=160,
        edge_guard_ms=15,
        drop_word_ids=[first_id, second_id],
        mode="merge",
        auto_clean=False,
        verify=False,
    )
    assert applied["ok"] is True
    assert applied["protocol_version"] == "2.0"
    assert applied["spacing_applied"] == models.resolve_spacing(
        "tight",
        word_gap_ms=40,
        sentence_gap_ms=110,
        min_cut_silence_ms=160,
        edge_guard_ms=15,
    ).model_dump()
    assert {first_id, second_id} <= set(applied["dropped_word_ids"])

    kept = mcp_server.decup_apply.fn(
        str(work),
        keep_word_ids=[first_id],
        mode="merge",
        auto_clean=False,
        verify=False,
    )
    assert kept["ok"] is True
    assert first_id not in kept["dropped_word_ids"]
    assert second_id in kept["dropped_word_ids"]

    override = mcp_server.decup_apply.fn(
        str(work),
        crossfade_ms=12,
        mode="merge",
        auto_clean=False,
        verify=False,
    )
    assert override["ok"] is True
    assert override["spacing_applied"]["crossfade_ms"] == 12
    stored_plan = models.CutPlan.model_validate_json(
        (work / "cut_plan.json").read_text(encoding="utf-8")
    )
    assert stored_plan.spacing.crossfade_ms == 12


def test_decup_run_one_shot_exports_complete_protocol_v2_bundle(
    synthetic_video: Path,
    tmp_path: Path,
    fake_models: dict[str, list[str]],
) -> None:
    del fake_models
    work = tmp_path / "run_work"
    output = tmp_path / "run_output"
    result = mcp_server.decup_run.fn(
        str(synthetic_video),
        str(work),
        str(output),
        glossary=["OpenCode"],
        topic="decupagem",
    )
    assert result["ok"] is True
    assert result["protocol_version"] == "2.0"
    assert result["status"] == "ok"
    assert result["stage_stopped"] is None
    assert result["analyze"]["ok"] is True
    assert result["plan"]["ok"] is True
    assert result["plan"]["protocol_version"] == "2.0"
    assert result["plan"]["spacing_applied"]
    export = result["export"]
    assert isinstance(export, dict)
    assert export["ok"] is True
    final_kdenlive = Path(str(export["kdenlive_final_path"]))
    assert final_kdenlive.is_file()
    assert final_kdenlive.name.endswith("_final.kdenlive")
    assert validate_kdenlive_file(final_kdenlive)["video_clips"] >= 1
    assert Path(str(export["kdenlive_stage_path"])).is_file()
    state_dir = output / "_dados" / "state"
    job = JobState.model_validate_json(
        Path(str(export["job_state_path"])).read_text(encoding="utf-8")
    )
    assert job.layout_version == 2
    assert "cut" in job.completed_stages
    BaseTimeline.model_validate_json(
        Path(str(export["base_timeline_path"])).read_text(encoding="utf-8")
    )
    EditedTranscript.model_validate_json(
        Path(str(export["edited_transcript_path"])).read_text(encoding="utf-8")
    )
    EditedTranscript.model_validate_json(
        Path(str(export["source_transcript_path"])).read_text(encoding="utf-8")
    )
    AudioEnvelope.model_validate_json(
        Path(str(export["audio_envelope_path"])).read_text(encoding="utf-8")
    )
    assert Path(str(export["edited_script_path"])).is_file()
    for suffix in (
        "_job_state.json",
        "_base_timeline.json",
        "_edited_transcript.json",
        "_source_transcript.json",
        "_audio_envelope.json",
    ):
        assert len(list(state_dir.glob(f"*{suffix}"))) == 1
    graph = models.WordGraph.model_validate_json(
        (work / "word_graph.json").read_text(encoding="utf-8")
    )
    aligned_payload = json.loads(
        (work / "aligned_words.json").read_text(encoding="utf-8")
    )
    assert set(aligned_payload["entries"]) == {
        str(clip.clip_id)
        for clip in graph.clips
        if clip.kind == "speech"
    }


def test_decup_run_stops_needs_review_when_repetition_pending(
    synthetic_video: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def repeated_transcribe(
        *args: object,
        **kwargs: object,
    ) -> asr.AsrTranscriptionResult:
        result = _fake_transcribe(*args, **kwargs)
        result.words = [
            asr.RawAsrWord("repete", 48000, 60000, 0.9, 0.0, 1.0),
            asr.RawAsrWord("repete", 62400, 74400, 0.9, 0.0, 1.0),
        ]
        return result

    monkeypatch.setattr(
        mcp_server,
        "transcribe_audio_batched",
        repeated_transcribe,
    )
    monkeypatch.setattr(mcp_server, "align_words_global", _fake_align)
    monkeypatch.setattr(mcp_server, "unload_asr_models", lambda: None)
    monkeypatch.setattr(mcp_server, "unload_aligner_models", lambda: None)
    work = tmp_path / "run_review_work"
    output = tmp_path / "run_review_output"
    result = mcp_server.decup_run.fn(
        str(synthetic_video),
        str(work),
        str(output),
        auto_clean=False,
        verify=False,
    )
    assert result["ok"] is True
    assert result["protocol_version"] == "2.0"
    assert result["status"] == "needs_review"
    assert result["stage_stopped"] == "plan"
    assert result["export"] is None
    assert result["plan"]["repetition_gate_passed"] is False
    assert result["plan"]["export_blocked"] is True
    assert result["review"]["protocol_version"] == "2.0"
    assert result["next_step"]
    assert not output.exists() or not any(output.iterdir())


def test_decup_run_aborts_analyze_on_aligner_unavailable(
    synthetic_video: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(mcp_server, "transcribe_audio_batched", _fake_transcribe)
    monkeypatch.setattr(
        mcp_server,
        "align_words_global",
        lambda *_args, **_kwargs: ([], "optional_extra_align_not_installed"),
    )
    monkeypatch.setattr(mcp_server, "unload_asr_models", lambda: None)
    monkeypatch.setattr(mcp_server, "unload_aligner_models", lambda: None)
    result = mcp_server.decup_run.fn(
        str(synthetic_video),
        str(tmp_path / "run_aligner_fail_work"),
        str(tmp_path / "run_aligner_fail_output"),
    )
    assert result["ok"] is False
    assert result["error_code"] == "aligner_unavailable"
    assert result["stage_stopped"] == "analyze"
    assert result["plan"] is None


def test_cli_v2_review_apply_and_run(
    synthetic_video: Path,
    tmp_path: Path,
    fake_models: dict[str, list[str]],
    capsys: pytest.CaptureFixture[str],
) -> None:
    del fake_models
    work = tmp_path / "cli_v2_run_work"
    output = tmp_path / "cli_v2_run_output"
    assert (
        cli.main(
            [
                "run",
                str(synthetic_video),
                str(work),
                "--output-dir",
                str(output),
                "--glossary",
                "OpenCode",
            ]
        )
        == 0
    )
    run_payload = json.loads(capsys.readouterr().out)
    assert run_payload["ok"] is True
    assert run_payload["protocol_version"] == "2.0"
    assert Path(run_payload["export"]["kdenlive_final_path"]).is_file()

    assert (
        cli.main(
            [
                "review",
                str(work),
                "--include-clean-words",
            ]
        )
        == 0
    )
    review_payload = json.loads(capsys.readouterr().out)
    assert review_payload["ok"] is True
    assert review_payload["protocol_version"] == "2.0"
    assert review_payload["clips"]
    assert all(
        "words" in clip
        for clip in review_payload["clips"]
        if clip["kind"] == "speech"
    )

    assert cli.main(["locate-phrase", str(work), "secreta"]) == 0
    located = json.loads(capsys.readouterr().out)
    word_id = int(located["matches"][0]["word_id"])
    assert (
        cli.main(
            [
                "apply",
                str(work),
                "--drop-word-id",
                str(word_id),
                "--word-gap-ms",
                "40",
                "--sentence-gap-ms",
                "110",
                "--no-verify",
                "--no-auto-clean",
            ]
        )
        == 0
    )
    applied = json.loads(capsys.readouterr().out)
    assert applied["ok"] is True
    assert applied["protocol_version"] == "2.0"
    assert applied["spacing_applied"]["word_gap_ms"] == 40
    assert word_id in applied["dropped_word_ids"]


def test_analyze_accepts_legacy_transcriber_without_video_path(
    synthetic_video: Path,
    tmp_path: Path,
    fake_models: dict[str, list[str]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del fake_models
    legacy_calls: list[str] = []

    def legacy_transcribe(
        audio: np.ndarray,
        rms: np.ndarray,
        *,
        language: str = "pt",
        model_size: str = "large-v3",
        glossary: object = (),
        topic: str = "",
        initial_prompt: str = "",
        vad_probs_fn: object = None,
        model_factory: object = None,
        vad_threshold: float = 0.5,
        non_speech_min_sec: float = 1.2,
        non_speech_min_db: float = -24.0,
    ) -> asr.AsrTranscriptionResult:
        legacy_calls.append("called")
        return _fake_transcribe(
            audio,
            rms,
            language=language,
            model_size=model_size,
            glossary=glossary,
            topic=topic,
            initial_prompt=initial_prompt,
            vad_probs_fn=vad_probs_fn,
            model_factory=model_factory,
            vad_threshold=vad_threshold,
            non_speech_min_sec=non_speech_min_sec,
            non_speech_min_db=non_speech_min_db,
        )

    monkeypatch.setattr(
        mcp_server,
        "transcribe_audio_batched",
        legacy_transcribe,
    )
    analyzed = mcp_server._analyze_impl(
        str(synthetic_video),
        str(tmp_path / "legacy_transcribe_work"),
        force=True,
    )
    assert analyzed["ok"] is True
    assert analyzed["clip_count"] >= 1
    assert legacy_calls == ["called"]


def test_analyze_forwards_video_path_when_transcriber_accepts_it(
    synthetic_video: Path,
    tmp_path: Path,
    fake_models: dict[str, list[str]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del fake_models
    captured: dict[str, object] = {}

    def transcribe_with_video_path(
        audio: np.ndarray,
        rms: np.ndarray,
        *,
        video_path: object = None,
        **kwargs: object,
    ) -> asr.AsrTranscriptionResult:
        captured["video_path"] = video_path
        return _fake_transcribe(audio, rms, video_path=video_path, **kwargs)

    monkeypatch.setattr(
        mcp_server,
        "transcribe_audio_batched",
        transcribe_with_video_path,
    )
    analyzed = mcp_server._analyze_impl(
        str(synthetic_video),
        str(tmp_path / "video_path_work"),
        force=True,
    )
    assert analyzed["ok"] is True
    assert captured["video_path"] == str(synthetic_video.resolve())


def test_analyze_propagates_internal_transcriber_type_error(
    synthetic_video: Path,
    tmp_path: Path,
    fake_models: dict[str, list[str]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del fake_models

    def broken_transcribe(
        *_args: object,
        **_kwargs: object,
    ) -> asr.AsrTranscriptionResult:
        raise TypeError("cannot unpack non-iterable NoneType")

    monkeypatch.setattr(
        mcp_server,
        "transcribe_audio_batched",
        broken_transcribe,
    )
    with pytest.raises(TypeError, match="cannot unpack non-iterable"):
        mcp_server._analyze_impl(
            str(synthetic_video),
            str(tmp_path / "broken_transcribe_work"),
            force=True,
        )


def test_version_consistency_and_supported_plan_versions(
    tmp_path: Path,
    fake_models: dict[str, list[str]],
) -> None:
    from vf_decup import __version__

    del fake_models
    root = Path(__file__).resolve().parents[1]
    pyproject = tomllib.loads(
        (root / "pyproject.toml").read_text(encoding="utf-8")
    )
    readme = (root / "README.md").read_text(encoding="utf-8")
    assert __version__ == "0.5.0"
    assert pyproject["project"]["version"] == __version__
    assert f"# vf_decup {__version__}" in readme
    completed = subprocess.run(
        [sys.executable, "-m", "vf_decup.cli", "--version"],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert completed.returncode == 0
    assert completed.stdout.strip() == __version__
    health = mcp_server._health_impl(str(tmp_path / "health_version"))
    assert health["ok"] is True
    assert health["package_version"] == __version__
    assert models.SUPPORTED_PLAN_VERSIONS == frozenset({"0.5", "6.0"})



def test_review_patch_snapshot_and_export_transcript_sync(
    synthetic_video: Path,
    tmp_path: Path,
    fake_models: dict[str, list[str]],
    capsys: pytest.CaptureFixture[str],
) -> None:
    del fake_models
    work = tmp_path / "review_patch_work"
    output = tmp_path / "review_patch_output"
    assert mcp_server._analyze_impl(str(synthetic_video), str(work))["ok"] is True
    assert mcp_server.cut_transcript.fn(str(work), compact=True)["ok"] is True
    patch_path = tmp_path / "review_discard_template.json"
    patch_path.write_text(
        json.dumps(
            [
                {
                    "start_sec": 0.90,
                    "end_sec": 1.30,
                    "reason": "dead_silence",
                }
            ]
        ),
        encoding="utf-8",
    )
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
    planned = json.loads(capsys.readouterr().out)
    assert planned["ok"] is True
    planned_work_transcript = EditedTranscript.model_validate_json(
        (work / "edited_transcript.json").read_text(encoding="utf-8")
    )
    stale_state_dir = output / "_dados" / "state"
    stale_state_dir.mkdir(parents=True, exist_ok=True)
    stale_state_path = (
        stale_state_dir
        / f"{synthetic_video.stem}_edited_transcript.json"
    )
    stale_state_path.write_text(
        planned_work_transcript.model_copy(
            update={
                "edited_duration_sec": (
                    planned_work_transcript.edited_duration_sec + 12.0
                )
            }
        ).model_dump_json(indent=2),
        encoding="utf-8",
    )

    exported = mcp_server._export_impl(
        str(work),
        str(output),
        ["kdenlive"],
    )
    assert exported["ok"] is True
    saved = json.loads(
        (work / "cut_plan.json").read_text(encoding="utf-8")
    )
    archived = Path(str(saved["review_patch_path"]))
    assert archived.is_file()
    assert archived.parent == (work / "review_patches").resolve()
    assert archived.name.startswith("review_patch_")
    assert archived.name.endswith(".applied.json")
    import hashlib

    digest = hashlib.sha256(archived.read_bytes()).hexdigest()
    assert archived.name.split("_")[-1][:8] == digest[:8]
    plan = models.CutPlan.model_validate_json(
        (work / "cut_plan.json").read_text(encoding="utf-8")
    )
    edited = EditedTranscript.model_validate_json(
        (work / "edited_transcript.json").read_text(encoding="utf-8")
    )
    assert abs(plan.edited_duration_sec - edited.edited_duration_sec) <= 0.5
    state_edited = EditedTranscript.model_validate_json(
        stale_state_path.read_text(encoding="utf-8")
    )
    assert abs(plan.edited_duration_sec - state_edited.edited_duration_sec) <= 0.5
    state_base_path = (
        stale_state_dir
        / f"{synthetic_video.stem}_base_timeline.json"
    )
    assert state_base_path.is_file()
    BaseTimeline.model_validate_json(
        state_base_path.read_text(encoding="utf-8")
    )
