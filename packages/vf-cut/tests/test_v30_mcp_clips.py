from __future__ import annotations

import hashlib
import json
from pathlib import Path

from vf_cut import asr, mcp_server, models


def test_analyze_persists_clips_and_transcript_reads_them(
    make_mp4,
    tmp_path: Path,
    monkeypatch,
) -> None:
    video = make_mp4("clips.mp4", seconds=2.0, size="320x180")
    work = tmp_path / "work"
    clip = models.AtomicClip(
        clip_id=0,
        start_sample=models.seconds_to_samples(0.2),
        end_sample=models.seconds_to_samples(1.8),
        text="fala",
        flags=["FILLER"],
    )

    monkeypatch.setattr(
        mcp_server,
        "detect_atomic_clips",
        lambda *args, **kwargs: [clip],
    )
    monkeypatch.setattr(
        mcp_server,
        "transcribe_clips",
        lambda *args, **kwargs: asr.ClipTranscriptionResult(
            clips=[clip],
            language="pt",
            language_probability=0.9,
            duration_sec=2.0,
            model_size="large-v3",
            device="cpu",
            compute_type="int8",
            device_used="cpu",
            device_requested="cpu",
            batch_count=1,
            editorial_counts={"FILLER": 1},
        ),
    )

    result = mcp_server._analyze_impl(
        str(video),
        str(work),
        "pt",
        "large-v3",
        False,
    )

    assert result["ok"] is True
    assert result["clip_count"] == 1
    assert result["speech_clip_count"] == 1
    assert result["non_speech_clip_count"] == 0
    assert (work / "clips.json").is_file()
    transcript = json.loads(
        (work / "transcript.json").read_text(encoding="utf-8")
    )
    assert transcript["version"] == "3.3"
    assert transcript["clips"][0]["text"] == "fala"

    state = json.loads(
        (work / "read_state.json").read_text(encoding="utf-8")
    )
    assert state["read_clip_ids"] == []
    assert state["total_clips"] == 1
    assert state["analysis_sha256"] == hashlib.sha256(
        (work / "transcript.json").read_bytes()
    ).hexdigest()

    page = mcp_server._transcript_impl(str(work), 0, 40)
    assert page["time_unit"] == "seconds"
    assert page["clips"][0]["clip_id"] == 0
    assert page["clips"][0]["start_sec"] == 0.2
    assert page["clips"][0]["end_sec"] == 1.8
    assert page["read_progress"] == {
        "read": 1,
        "total": 1,
        "complete": True,
    }

    cached = mcp_server._analyze_impl(
        str(video),
        str(work),
        "pt",
        "large-v3",
        False,
    )
    assert cached["cached"] is True
    assert cached["clip_count"] == 1
    assert json.loads(
        (work / "read_state.json").read_text(encoding="utf-8")
    )["read_clip_ids"] == [0]


def test_transcript_clip_pagination(tmp_path: Path) -> None:
    work = tmp_path / "work"
    work.mkdir()
    clips = [
        {
            "clip_id": index,
            "kind": "speech",
            "start_sample": index * 48000,
            "end_sample": (index + 1) * 48000,
            "text": f"c{index}",
            "flags": [],
        }
        for index in range(5)
    ]
    (work / "transcript.json").write_text(
        json.dumps({"clips": clips}),
        encoding="utf-8",
    )

    page = mcp_server._transcript_impl(str(work), 0, 2, overlap=1)

    assert page["total"] == 5
    assert page["next_offset"] == 1
    assert len(page["clips"]) == 2
    assert page["clips"][0]["clip_id"] == 0
