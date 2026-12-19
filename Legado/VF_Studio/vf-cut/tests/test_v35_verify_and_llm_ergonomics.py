from __future__ import annotations

import inspect
import json
import wave
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from vf_cut import mcp_server, models, planner, verify


def _media(duration: float = 4.0) -> models.MediaInfo:
    return models.MediaInfo(
        path="/tmp/source.mp4",
        duration_sec=duration,
        width=640,
        height=360,
        fps_num=30,
        fps_den=1,
        sample_rate=48000,
        channels=2,
        total_frames=int(round(duration * 30)),
        has_audio=True,
    )


def _clip() -> models.AtomicClip:
    return models.AtomicClip(
        clip_id=1,
        start_sample=models.seconds_to_samples(1.0),
        end_sample=models.seconds_to_samples(3.0),
        text="ola ola mundo novo teste final",
    )


class _FakeModel:
    def __init__(self) -> None:
        self.calls = 0

    def transcribe(self, audio: np.ndarray, **kwargs: object):
        self.calls += 1
        words = [
            SimpleNamespace(
                word="ola",
                start=0.0,
                end=0.1,
                probability=0.9,
            ),
            SimpleNamespace(
                word="ola",
                start=0.11,
                end=0.2,
                probability=0.9,
            ),
            SimpleNamespace(
                word="mundo",
                start=0.3,
                end=0.4,
                probability=0.9,
            ),
            SimpleNamespace(
                word="novo",
                start=0.4,
                end=0.5,
                probability=0.9,
            ),
            SimpleNamespace(
                word="teste",
                start=0.5,
                end=0.6,
                probability=0.9,
            ),
        ]
        segment = SimpleNamespace(
            start=0.0,
            end=1.0,
            text="ola ola mundo novo teste",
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


def test_read_only_verify_detects_silence_and_repetitions(
    tmp_path: Path,
    monkeypatch,
) -> None:
    plan = planner.build_plan(
        media=_media(),
        clips=[_clip()],
        rms_db_10ms=np.full(400, -20.0, dtype=np.float64),
    )
    before = [segment.model_dump(mode="json") for segment in plan.segments]
    audio = np.zeros(4 * 16000, dtype=np.float32)
    audio[16000:48000] = 0.05
    audio[22000:31600] = 0.0
    monkeypatch.setattr(verify, "detect_cuda_available", lambda: False)

    summary = verify.run_read_only_verify(
        plan,
        [_clip()],
        audio,
        tmp_path,
        model_factory=lambda *args, **kwargs: _FakeModel(),
    )

    assert summary.dead_silences_count >= 1
    assert summary.heard_repetitions_count >= 1
    assert summary.verify_script_path
    assert summary.verify_report_path
    script = (tmp_path / "verify_script.md").read_text(encoding="utf-8")
    assert "## Problemas Ouvidos no Áudio Editado" in script
    assert "## Emendas para Conferência" in script
    assert "## Roteiro Contínuo Ouvido (Passada 2 da LLM)" in script
    assert (tmp_path / "verify_report.json").is_file()
    after = [segment.model_dump(mode="json") for segment in plan.segments]
    assert after == before


def _write_work_dir(
    work: Path,
    clips: list[models.AtomicClip],
    *,
    with_audio: bool = True,
) -> None:
    work.mkdir(parents=True, exist_ok=True)
    (work / "media.json").write_text(
        _media().model_dump_json(indent=2),
        encoding="utf-8",
    )
    payload = {
        "clips": [clip.model_dump(mode="json") for clip in clips],
    }
    (work / "transcript.json").write_text(
        json.dumps(payload),
        encoding="utf-8",
    )
    (work / "clips.json").write_text(
        json.dumps(payload),
        encoding="utf-8",
    )
    np.save(
        work / "rms_10ms.npy",
        np.full(400, -20.0, dtype=np.float64),
    )
    if with_audio:
        samples = (
            np.sin(np.linspace(0.0, 880.0, 4 * 16000)) * 2000
        ).astype(np.int16)
        with wave.open(str(work / "analysis_16k.wav"), "wb") as handle:
            handle.setnchannels(1)
            handle.setsampwidth(2)
            handle.setframerate(16000)
            handle.writeframes(samples.tobytes())


def _plan_payload(
    work: Path,
    *,
    dry_run: bool = False,
    verify_audio: bool = False,
    verify_model_factory=None,
) -> dict[str, object]:
    return mcp_server._plan_impl(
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
        dry_run,
        require_full_read=False,
        verify_audio=verify_audio,
        verify_model_factory=verify_model_factory,
    )


def test_transcript_adds_numbered_words_only_to_flagged_clips(
    tmp_path: Path,
) -> None:
    work = tmp_path / "work"
    flagged = models.AtomicClip(
        clip_id=1,
        start_sample=models.seconds_to_samples(1.0),
        end_sample=models.seconds_to_samples(2.0),
        text="Então pare e recomece",
        flags=["INTERNAL_RESTART"],
        words=[
            models.Word(
                index=index,
                text=text,
                start_sample=models.seconds_to_samples(1.0 + index * 0.1),
                end_sample=models.seconds_to_samples(1.1 + index * 0.1),
            )
            for index, text in enumerate(["Então", "pare", "e", "recomece"])
        ],
    )
    normal = models.AtomicClip(
        clip_id=2,
        start_sample=models.seconds_to_samples(2.5),
        end_sample=models.seconds_to_samples(3.0),
        text="Clipe normal sem flags",
    )
    _write_work_dir(work, [flagged, normal], with_audio=False)

    payload = mcp_server._transcript_impl(str(work), 0, 40)

    clips = payload["clips"]
    assert isinstance(clips, list)
    assert clips[0]["numbered_words"] == (
        "0:Então 1:pare 2:e 3:recomece"
    )
    assert "numbered_words" not in clips[1]


def test_analyze_default_min_silence_is_220() -> None:
    parameters = inspect.signature(
        mcp_server._analyze_impl
    ).parameters
    assert parameters["min_silence_ms"].default == 220
    assert (
        mcp_server.cut_analyze.parameters["properties"]["min_silence_ms"][
            "default"
        ]
        == 220
    )


def test_cut_plan_verify_audio_returns_summary_and_profile(
    tmp_path: Path,
    monkeypatch,
) -> None:
    work = tmp_path / "work"
    clip = models.AtomicClip(
        clip_id=1,
        start_sample=models.seconds_to_samples(1.0),
        end_sample=models.seconds_to_samples(3.0),
        text="ola ola mundo novo teste final",
    )
    _write_work_dir(work, [clip])
    monkeypatch.setattr(verify, "detect_cuda_available", lambda: False)

    payload = _plan_payload(
        work,
        verify_audio=True,
        verify_model_factory=lambda *args, **kwargs: _FakeModel(),
    )

    assert payload["ok"] is True
    assert payload["profile_used"] == "balanced"
    summary = payload["verify_summary"]
    assert isinstance(summary, dict)
    assert summary["heard_repetitions_count"] >= 1
    assert (work / "verify_script.md").is_file()
    assert (work / "verify_report.json").is_file()
    saved = json.loads(
        (work / "cut_plan.json").read_text(encoding="utf-8")
    )
    assert saved["verify_summary"]["heard_repetitions_count"] >= 1


def test_verify_audio_dry_run_does_not_call_whisper(
    tmp_path: Path,
    monkeypatch,
) -> None:
    work = tmp_path / "work"
    clip = models.AtomicClip(
        clip_id=1,
        start_sample=models.seconds_to_samples(1.0),
        end_sample=models.seconds_to_samples(3.0),
        text="ola mundo",
    )
    _write_work_dir(work, [clip], with_audio=False)

    def _unexpected(*args: object, **kwargs: object) -> None:
        raise AssertionError("Whisper should not run during dry_run")

    monkeypatch.setattr(verify, "run_read_only_verify", _unexpected)

    payload = _plan_payload(work, dry_run=True, verify_audio=True)

    assert payload["ok"] is True
    assert payload["dry_run"] is True
    assert payload["verify_summary"] is None


def test_verify_audio_requires_analysis_wav(tmp_path: Path) -> None:
    work = tmp_path / "work"
    clip = models.AtomicClip(
        clip_id=1,
        start_sample=models.seconds_to_samples(1.0),
        end_sample=models.seconds_to_samples(3.0),
        text="ola mundo",
    )
    _write_work_dir(work, [clip], with_audio=False)

    with pytest.raises(
        planner.PlannerError,
        match="analysis_16k.wav required for verify_audio=True",
    ):
        _plan_payload(work, verify_audio=True)
