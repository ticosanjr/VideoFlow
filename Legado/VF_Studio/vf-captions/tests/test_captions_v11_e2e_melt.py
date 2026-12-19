from __future__ import annotations

import subprocess
from pathlib import Path

import numpy as np
import pytest
from vf_core.contracts import (
    EditedSentence,
    EditedTranscript,
    EditedWord,
    JobState,
    write_json_atomic,
)
from vf_core.envelope import (
    BaseTimeline,
    compile_envelope_kdenlive,
)
from vf_core.ffmpeg import find_ffmpeg, run_ffmpeg_safe
from vf_core.kdenlive import (
    KdenliveAsset,
    KdenliveClipItem,
    KdenliveProfile,
    KdenliveTrackSpec,
)
from vf_core.melt import find_melt, render_kdenlive_mp4

from vf_captions.pipeline import generate_captions_project

WIDTH = 640
HEIGHT = 360
FPS = 30


def _make_video(path: Path, *, seconds: float) -> Path:
    ffmpeg = find_ffmpeg()
    path.parent.mkdir(parents=True, exist_ok=True)
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"color=c=blue:s={WIDTH}x{HEIGHT}:d={seconds}:r={FPS}",
            "-f",
            "lavfi",
            "-i",
            f"sine=frequency=440:sample_rate=48000:duration={seconds}",
            "-shortest",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-ar",
            "48000",
            "-ac",
            "2",
            str(path),
        ],
        timeout=120.0,
        stage="captions_v11_test_video",
    )
    return path


def _sentence(
    sentence_id: int,
    start: float,
    words: list[str],
    *,
    duration: float = 3.0,
) -> EditedSentence:
    share = duration / len(words)
    edited_words = [
        EditedWord(
            word=text,
            edited_start_sec=start + index * share,
            edited_end_sec=start + (index + 1) * share,
            source_start_sec=start + index * share,
            source_end_sec=start + (index + 1) * share,
        )
        for index, text in enumerate(words)
    ]
    return EditedSentence(
        id=sentence_id,
        edited_start_sec=edited_words[0].edited_start_sec,
        edited_end_sec=edited_words[-1].edited_end_sec,
        source_start_sec=edited_words[0].source_start_sec,
        source_end_sec=edited_words[-1].source_end_sec,
        text=" ".join(words),
        words=edited_words,
    )


def _transcript(
    video: Path,
    sentences: list[EditedSentence],
    *,
    duration: float,
) -> EditedTranscript:
    return EditedTranscript(
        source_video=str(video.resolve()),
        width=WIDTH,
        height=HEIGHT,
        fps_num=FPS,
        fps_den=1,
        edited_duration_sec=duration,
        sentences=sentences,
    )


def _job(
    tmp_path: Path,
    video: Path,
    transcript: EditedTranscript,
) -> Path:
    frames = int(round(transcript.edited_duration_sec * FPS))
    profile = KdenliveProfile(
        width=WIDTH,
        height=HEIGHT,
        fps_num=FPS,
        fps_den=1,
    )
    asset = KdenliveAsset(
        asset_id="source",
        path=str(video.resolve()),
        kind="video",
        duration_frames=frames,
        width=WIDTH,
        height=HEIGHT,
        fps_num=FPS,
        fps_den=1,
    )
    clips = [
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=0,
            source_in_frame=0,
            duration_frames=frames,
            av_group_key="cut-1",
        )
    ]
    base = BaseTimeline(
        source_video=str(video.resolve()),
        edited_duration_sec=transcript.edited_duration_sec,
        profile=profile,
        assets=[asset],
        tracks=[
            KdenliveTrackSpec(name="A1", kind="audio", clips=clips),
            KdenliveTrackSpec(name="V1", kind="video", clips=clips),
        ],
    )
    base_path = tmp_path / "base_timeline.json"
    write_json_atomic(base_path, base)
    transcript_path = tmp_path / "edited_transcript.json"
    write_json_atomic(transcript_path, transcript)
    job = JobState(
        job_id="captions-v11",
        project_dir=str(tmp_path),
        source_video=str(video.resolve()),
        base_video="",
        base_timeline_path=str(base_path),
        edited_transcript_path=str(transcript_path),
        completed_stages=["cut"],
        manifests={},
    )
    job_path = tmp_path / "job_state.json"
    write_json_atomic(job_path, job)
    return job_path


def _extract_rgb(
    path: Path,
    seconds: float,
    *,
    tmp_path: Path,
) -> np.ndarray:
    ffmpeg = find_ffmpeg()
    raw = tmp_path / f"frame-{seconds:.2f}.rgb"
    subprocess.run(
        [
            ffmpeg,
            "-y",
            "-i",
            str(path),
            "-ss",
            str(seconds),
            "-frames:v",
            "1",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            str(raw),
        ],
        check=True,
        capture_output=True,
        timeout=60,
    )
    data = np.frombuffer(raw.read_bytes(), dtype=np.uint8)
    return data.reshape(HEIGHT, WIDTH, 3)


def _changed_ratio(
    first: np.ndarray,
    second: np.ndarray,
    *,
    threshold: int = 10,
) -> float:
    diff = np.abs(
        first.astype(np.int16) - second.astype(np.int16)
    ).max(axis=2)
    return float((diff > threshold).mean())


def _dialogue_rows(ass_text: str) -> list[list[str]]:
    return [
        line.split(",", 9)
        for line in ass_text.splitlines()
        if line.startswith("Dialogue:")
    ]


def _ass_seconds(value: str) -> float:
    hours, minutes, seconds = value.split(":")
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


def _render(project: Path, output: Path) -> Path:
    render_kdenlive_mp4(
        project,
        output,
        mode="preview",
        use_nvenc=False,
    )
    return output


@pytest.mark.integration
def test_last_word_stays_visible_past_whisper_end(
    tmp_path: Path,
) -> None:
    video = _make_video(tmp_path / "last_word.mp4", seconds=3.0)
    sentence = _sentence(
        0,
        0.0,
        ["primeira", "ultima"],
    )
    sentence = sentence.model_copy(
        update={
            "edited_end_sec": 2.4,
            "source_end_sec": 2.4,
        }
    )
    sentence.words[-1] = sentence.words[-1].model_copy(
        update={
            "edited_end_sec": 1.75,
            "source_end_sec": 1.75,
        }
    )
    transcript = _transcript(
        video,
        [sentence],
        duration=3.0,
    )
    job_path = _job(tmp_path, video, transcript)
    output = tmp_path / "out"
    result = generate_captions_project(
        output_dir=output,
        job_state_path=job_path,
    )
    ass_text = Path(result.ass_path).read_text(encoding="utf-8")
    rows = _dialogue_rows(ass_text)
    assert rows
    last_end = _ass_seconds(rows[-1][2])
    assert 2.2 <= last_end <= 2.62
    assert not list(output.rglob("*.mp4"))

    if find_melt() is None:
        return
    baseline = compile_envelope_kdenlive(
        job_path,
        tmp_path / "baseline.kdenlive",
    )
    baseline_mp4 = _render(baseline, tmp_path / "baseline.mp4")
    captions_mp4 = _render(
        Path(result.kdenlive_path),
        tmp_path / "captions.mp4",
    )
    baseline_end = _extract_rgb(
        baseline_mp4,
        2.3,
        tmp_path=tmp_path,
    )
    captions_end = _extract_rgb(
        captions_mp4,
        2.3,
        tmp_path=tmp_path,
    )
    assert _changed_ratio(baseline_end, captions_end) > 0.001


@pytest.mark.integration
def test_first_30s_and_smart_change_only_selected_moments(
    tmp_path: Path,
) -> None:
    video = _make_video(tmp_path / "modes.mp4", seconds=40.0)
    starts = (0.0, 8.0, 16.0, 24.0, 32.0)
    sentences = [
        _sentence(
            index,
            start,
            [
                "linha",
                "modo",
                "teste",
                str(index),
            ],
        )
        for index, start in enumerate(starts)
    ]
    transcript = _transcript(video, sentences, duration=40.0)
    job_path = _job(tmp_path, video, transcript)

    first = generate_captions_project(
        output_dir=tmp_path / "first out",
        job_state_path=job_path,
        caption_mode="first_30s",
    )
    assert first.caption_mode == "first_30s"
    assert not list((tmp_path / "first out").rglob("*.mp4"))

    smart = generate_captions_project(
        output_dir=tmp_path / "smart out",
        job_state_path=job_path,
        caption_mode="smart",
        preset="editorial_gold",
        smart_hook_preset="opus_punch",
    )
    assert smart.caption_mode == "smart"
    assert any(
        moment.is_hook for moment in smart.selected_moments
    )
    assert any(
        not moment.is_hook for moment in smart.selected_moments
    )
    assert {
        moment.preset for moment in smart.selected_moments
    } == {"opus_punch", "editorial_gold"}
    smart_ass = Path(smart.ass_path).read_text(encoding="utf-8")
    assert "Style: opus_punch_media_bottom," in smart_ass
    assert "Style: editorial_gold_media_bottom," in smart_ass
    assert not list((tmp_path / "smart out").rglob("*.mp4"))

    if find_melt() is None:
        return
    baseline = compile_envelope_kdenlive(
        job_path,
        tmp_path / "baseline.kdenlive",
    )
    baseline_mp4 = _render(baseline, tmp_path / "baseline.mp4")
    first_mp4 = _render(
        Path(first.kdenlive_path),
        tmp_path / "first.mp4",
    )
    smart_mp4 = _render(
        Path(smart.kdenlive_path),
        tmp_path / "smart.mp4",
    )

    def changed(rendered: Path, seconds: float) -> float:
        return _changed_ratio(
            _extract_rgb(
                baseline_mp4,
                seconds,
                tmp_path=tmp_path,
            ),
            _extract_rgb(
                rendered,
                seconds,
                tmp_path=tmp_path,
            ),
        )

    # 17.5 is a chunk boundary: \\fad(50,30) makes the exact first
    # frame transparent, so sample inside the event instead.
    assert changed(first_mp4, 17.9) > 0.002
    assert changed(first_mp4, 33.0) < 0.0005
    assert changed(smart_mp4, 1.5) > 0.002
    assert changed(smart_mp4, 9.5) > 0.002
    assert changed(smart_mp4, 20.0) < 0.0005
    assert changed(smart_mp4, 33.0) > 0.002
