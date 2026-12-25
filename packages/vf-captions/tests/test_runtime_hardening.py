from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any

import pytest
from vf_core.contracts import (
    EditedSentence,
    EditedTranscript,
    EditedWord,
    JobState,
    StageManifest,
    write_json_atomic,
)

from vf_captions import aligner as aligner_module
from vf_captions import cli, mcp_server
from vf_captions.aligner import (
    _extract_window,
    _write_cache,
    align_transcript_ranges,
)
from vf_captions.pipeline import replay_captions_project


def _transcript() -> EditedTranscript:
    words = [
        EditedWord(
            word="frase",
            edited_start_sec=0.0,
            edited_end_sec=0.5,
            source_start_sec=0.0,
            source_end_sec=0.5,
        ),
        EditedWord(
            word="completa",
            edited_start_sec=0.5,
            edited_end_sec=1.0,
            source_start_sec=0.5,
            source_end_sec=1.0,
        ),
    ]
    sentence = EditedSentence(
        id=0,
        edited_start_sec=0.0,
        edited_end_sec=1.0,
        source_start_sec=0.0,
        source_end_sec=1.0,
        text="frase completa.",
        words=words,
    )
    return EditedTranscript(
        source_video="/tmp/source.mp4",
        width=1920,
        height=1080,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=10.0,
        sentences=[sentence],
    )


def _write_job_and_transcript(
    tmp_path: Path,
    *,
    replay_spec: dict[str, Any] | None = None,
) -> tuple[Path, Path]:
    transcript_path = tmp_path / "edited_transcript.json"
    write_json_atomic(transcript_path, _transcript())
    manifests: dict[str, str] = {}
    if replay_spec is not None:
        manifest_path = tmp_path / "captions.json"
        manifest = StageManifest(
            stage="captions",
            base_video=str(tmp_path / "source.mp4"),
            assets=[],
            kdenlive_path=str(tmp_path / "captions.kdenlive"),
            created_at_utc="2026-01-01T00:00:00Z",
            meta={"replay_spec": replay_spec},
        )
        write_json_atomic(manifest_path, manifest)
        manifests["captions"] = str(manifest_path)
    job = JobState(
        job_id="captions-runtime-job",
        project_dir=str(tmp_path),
        source_video=str(tmp_path / "source.mp4"),
        base_video="",
        base_timeline_path="",
        edited_transcript_path=str(transcript_path),
        completed_stages=[],
        manifests=manifests,
    )
    job_path = tmp_path / "job_state.json"
    write_json_atomic(job_path, job)
    return job_path, transcript_path


def test_aligner_rejects_invalid_mode_and_timeout(tmp_path: Path) -> None:
    transcript = _transcript()
    source = tmp_path / "source.mp4"
    source.write_bytes(b"unused")
    bad_mode: Any = "fast"
    with pytest.raises(ValueError, match="invalid_align_mode"):
        align_transcript_ranges(
            transcript,
            source,
            [(0.0, 1.0)],
            mode=bad_mode,
        )
    for timeout in (0.0, -1.0, float("nan"), float("inf")):
        with pytest.raises(ValueError, match="invalid_align_timeout"):
            align_transcript_ranges(
                transcript,
                source,
                [(0.0, 1.0)],
                mode="auto",
                timeout_sec=timeout,
            )


def test_extract_window_uses_explicit_timeout(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[float, str]] = []
    monkeypatch.setattr(aligner_module, "find_ffmpeg", lambda: "ffmpeg")
    monkeypatch.setattr(
        aligner_module,
        "run_ffmpeg_safe",
        lambda command, **kwargs: calls.append(
            (float(kwargs["timeout"]), str(kwargs["stage"]))
        ),
    )
    _extract_window(
        tmp_path / "source.mp4",
        0.0,
        1.0,
        tmp_path / "window.wav",
        timeout_sec=7.5,
    )
    assert calls == [(7.5, "captions_aligner_wav")]


def test_aligner_cache_concurrent_writes_preserve_all_keys(
    tmp_path: Path,
) -> None:
    cache_path = tmp_path / "aligned_captions_cache.json"
    _write_cache(cache_path, {"seed": {"spans": [[0.0, 1.0]]}})
    barrier = threading.Barrier(2)
    errors: list[BaseException] = []

    def worker(key: str) -> None:
        try:
            barrier.wait(timeout=5.0)
            _write_cache(cache_path, {key: {"spans": [[0.0, 0.5]]}})
        except BaseException as exc:  # pragma: no cover - assertion aid
            errors.append(exc)

    threads = [
        threading.Thread(target=worker, args=("thread-a",)),
        threading.Thread(target=worker, args=("thread-b",)),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10.0)
    assert not errors
    stored = json.loads(cache_path.read_text(encoding="utf-8"))
    assert set(stored) == {"seed", "thread-a", "thread-b"}


@pytest.mark.parametrize(
    "spec",
    [
        {"bad_key": 1},
        {"max_lines": "three"},
        {"caption_mode": "bogus"},
        {"ranges": "not-a-list"},
        {"text_corrections": ["not", "a", "mapping"]},
    ],
)
def test_replay_rejects_unknown_spec_keys_fail_closed(
    tmp_path: Path,
    spec: dict[str, Any],
) -> None:
    job_path, _transcript_path = _write_job_and_transcript(
        tmp_path,
        replay_spec=spec,
    )
    with pytest.raises(ValueError, match="invalid_replay_spec"):
        replay_captions_project(job_path)


def test_cli_replay_missing_file_returns_structured_json(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    exit_code = cli.main(["replay", str(tmp_path / "missing.json")])
    assert exit_code == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is False
    assert payload["error_code"]
    assert payload["fix_hint"]
    assert "traceback" not in payload


def test_cli_parse_range_rejects_nan_inf_and_inverted_bounds(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    for raw in (
        "nan:3",
        "0:inf",
        "5:2",
        "3:3",
        "-1:3",
    ):
        with pytest.raises(ValueError):
            cli._parse_range(raw)
    assert cli._parse_range("0:2:yt_clean") == {
        "start_sec": 0.0,
        "end_sec": 2.0,
        "preset": "yt_clean",
    }
    exit_code = cli.main(
        [
            "generate",
            "--output-dir",
            str(tmp_path / "out"),
            "--range",
            "nan:3",
        ]
    )
    assert exit_code == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is False
    assert payload["error_code"] == "validation_error"
    assert payload["fix_hint"]


def test_mcp_suggest_smart_returns_structured_error_on_invalid_params(
    tmp_path: Path,
) -> None:
    _job_path, transcript_path = _write_job_and_transcript(tmp_path)
    payload = mcp_server.captions_suggest_smart_impl(
        video_path=str(tmp_path / "source.mp4"),
        transcript_path=str(transcript_path),
        min_gap_sec=float("nan"),
    )
    assert payload["ok"] is False
    assert payload["error_code"] == "invalid_smart_params"
    assert payload["fix_hint"]


def test_mcp_suggest_smart_loads_job_state_once(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    job_path, _transcript_path = _write_job_and_transcript(tmp_path)
    original = mcp_server.read_json_model
    job_reads = {"count": 0}

    def counting_read(path: Path, model: Any, *args: Any, **kwargs: Any) -> Any:
        if model is JobState:
            job_reads["count"] += 1
        return original(path, model, *args, **kwargs)

    monkeypatch.setattr(mcp_server, "read_json_model", counting_read)
    payload = mcp_server.captions_suggest_smart_impl(
        job_state_path=str(job_path),
    )
    assert payload["ok"] is True
    assert job_reads["count"] == 1
