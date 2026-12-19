from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import numpy as np
import pytest

from vf_cut import mcp_server, models

_ALIGN_AVAILABLE = (
    importlib.util.find_spec("torch") is not None
    and importlib.util.find_spec("transformers") is not None
)


def _words(text: str, start_sec: float) -> list[models.Word]:
    words: list[models.Word] = []
    cursor = start_sec
    for index, token in enumerate(text.split()):
        words.append(
            models.Word(
                index=index,
                text=token,
                start_sample=models.seconds_to_samples(cursor),
                end_sample=models.seconds_to_samples(cursor + 0.18),
                probability=0.9,
            )
        )
        cursor += 0.2
    return words


def _clip(
    clip_id: int,
    start_sec: float,
    text: str,
    *,
    gap_before_index: int | None = None,
) -> models.AtomicClip:
    words: list[models.Word] = []
    cursor = start_sec
    for index, token in enumerate(text.split()):
        if gap_before_index is not None and index == gap_before_index:
            cursor += 0.4
        words.append(
            models.Word(
                index=index,
                text=token,
                start_sample=models.seconds_to_samples(cursor),
                end_sample=models.seconds_to_samples(cursor + 0.18),
                probability=0.9,
            )
        )
        cursor += 0.2
    end_sec = start_sec + max(0.5, len(words) * 0.2 + 0.4)
    return models.AtomicClip(
        clip_id=clip_id,
        start_sample=models.seconds_to_samples(start_sec),
        end_sample=models.seconds_to_samples(end_sec),
        text=text,
        words=words,
    )


def _media(duration_sec: float) -> models.MediaInfo:
    return models.MediaInfo(
        path="/tmp/source.mp4",
        duration_sec=duration_sec,
        width=640,
        height=360,
        fps_num=30,
        fps_den=1,
        sample_rate=48000,
        channels=2,
        total_frames=int(round(duration_sec * 30)),
        has_audio=True,
    )


def _write_work(
    root: Path,
    *,
    duration_sec: float,
    clips: list[models.AtomicClip],
    rms: np.ndarray,
) -> Path:
    work = root / "work"
    work.mkdir(parents=True, exist_ok=True)
    media = _media(duration_sec)
    (work / "media.json").write_text(
        media.model_dump_json(indent=2),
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
    np.save(work / "rms_10ms.npy", rms)
    return work


def _plan(
    work: Path,
    *,
    dry_run: bool = False,
    **overrides: object,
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
        require_full_read=True,
        **overrides,
    )


def test_transcript_clip_exposes_word_count_and_optional_words(
    tmp_path: Path,
) -> None:
    clips = [_clip(0, 0.0, "numa entrevista para o podcast")]
    work = _write_work(
        tmp_path,
        duration_sec=4.0,
        clips=clips,
        rms=np.full(400, -20.0),
    )

    compact = mcp_server._transcript_impl(str(work), 0, 40)

    assert compact["clips"][0]["word_count"] == 5
    assert "words" not in compact["clips"][0]

    full = mcp_server._transcript_impl(
        str(work),
        0,
        1,
        include_words=True,
    )

    words = full["clips"][0]["words"]
    assert [word["index"] for word in words] == [0, 1, 2, 3, 4]
    assert words[0]["word"] == "numa"
    assert words[0]["start_sec"] == 0.0
    assert words[-1]["end_sec"] > words[0]["start_sec"]


def test_cut_plan_exposes_trim_flow_and_releases_export(
    tmp_path: Path,
) -> None:
    left = _clip(
        45,
        0.0,
        "o avião da companhia aérea Nenhuma companhia aérea Coloca um já",
        gap_before_index=5,
    )
    right = _clip(
        48,
        4.0,
        "Nenhuma companhia aérea vai colocar o preço certo",
    )
    rms = np.full(800, -20.0, dtype=np.float64)
    rms[100:140] = -60.0
    work = _write_work(
        tmp_path,
        duration_sec=8.0,
        clips=[left, right],
        rms=rms,
    )
    mcp_server._transcript_impl(str(work), 0, 40)

    blocked = _plan(work, dry_run=True)
    assert blocked["repetition_gate_passed"] is False
    assert blocked["retake_issues_count"] >= 1

    trimmed = _plan(
        work,
        update_mode="merge",
        add_trim_clips=[
            {
                "clip_id": 45,
                "trim_end_before_word_index": 5,
            }
        ],
    )

    assert trimmed["ok"] is True
    assert trimmed["repetition_gate_passed"] is True
    assert trimmed["retake_issues_count"] == 0
    assert trimmed["applied_trims"]
    assert trimmed["reverted_trims"] == []

    export = mcp_server._export_impl(
        str(work),
        str(tmp_path / "exports"),
        ["preview"],
        dry_run=True,
    )
    assert export["ok"] is True


def test_cut_plan_exposes_long_silent_gaps(tmp_path: Path) -> None:
    clips = [
        _clip(0, 1.0, "primeiro trecho"),
        _clip(1, 80.0, "segundo trecho"),
    ]
    work = _write_work(
        tmp_path,
        duration_sec=100.0,
        clips=clips,
        rms=np.full(10000, -80.0, dtype=np.float64),
    )
    mcp_server._transcript_impl(str(work), 0, 40)

    payload = _plan(work)

    assert payload["ok"] is True
    assert payload["long_silent_gaps"]
    assert payload["long_silent_gaps"][0]["duration_sec"] >= 30.0
    assert payload["retake_issues_count"] == 0
    review = (work / "review_script.md").read_text(encoding="utf-8")
    assert "## Silêncios Longos Removidos (>= 30 s)" in review


@pytest.mark.skipif(
    not _ALIGN_AVAILABLE,
    reason="optional align extra (torch/transformers) is not installed",
)
def test_cut_health_runs_vad_on_non_empty_audio(tmp_path: Path) -> None:
    result = mcp_server._health_impl(str(tmp_path / "work"))

    assert result["ok"] is True
    assert result["vad_ok"] is True
    vad = result["vad"]
    assert vad["ok"] is True
    assert vad["checked_non_empty"] is True
    assert vad["inference_ms"] >= 0
    assert vad["source"] in {"flite", "modulated_tone"}
