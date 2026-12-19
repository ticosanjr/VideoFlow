from __future__ import annotations

import json
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pytest

from vf_cut import mcp_server, media, models, planner, verify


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


def _media(tmp_path: Path, duration: float = 4.0) -> models.MediaInfo:
    source = tmp_path / "source.mp4"
    source.write_bytes(b"vf-cut source fixture")
    return models.MediaInfo(
        path=str(source),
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


def _clips() -> list[models.AtomicClip]:
    return [
        _word_clip(1, "primeiro take", 0.1, 1.1),
        _word_clip(2, "segundo take", 1.4, 2.4),
        _word_clip(3, "terceiro take", 2.7, 3.7),
    ]


def _write_wav(path: Path) -> None:
    samples = (
        np.sin(np.linspace(0.0, 880.0, 4 * 16000)) * 1000
    ).astype(np.int16)
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(16000)
        handle.writeframes(samples.tobytes())


def _write_work(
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
    np.save(
        work / "rms_10ms.npy",
        np.full(400, -20.0, dtype=np.float64),
    )
    _write_wav(work / "analysis_16k.wav")


def _write_plan(work: Path, plan: models.CutPlan) -> None:
    work.mkdir(parents=True, exist_ok=True)
    (work / "cut_plan.json").write_text(
        plan.model_dump_json(indent=2),
        encoding="utf-8",
    )


def _initial_plan(
    tmp_path: Path,
) -> tuple[models.MediaInfo, list[models.AtomicClip], models.CutPlan]:
    info = _media(tmp_path)
    clips = _clips()
    plan = planner.build_plan(
        media=info,
        clips=clips,
        rms_db_10ms=np.full(400, -20.0, dtype=np.float64),
        discard_clip_ids=[2],
        trim_clips=[
            models.ClipTrim(
                clip_id=1,
                trim_end_before_word_index=1,
                force=True,
            )
        ],
        discard_ranges=[
            models.DiscardRange(
                start_sample=models.seconds_to_samples(3.0),
                end_sample=models.seconds_to_samples(3.1),
                reason="range",
            )
        ],
    )
    assert plan.applied_trims
    assert any(item.reason == "range" for item in plan.removed_segments)
    return info, clips, plan


def _prepare_work(
    tmp_path: Path,
) -> tuple[Path, list[models.AtomicClip], models.CutPlan]:
    info, clips, plan = _initial_plan(tmp_path)
    work = tmp_path / "work"
    _write_work(work, info, clips)
    _write_plan(work, plan)
    return work, clips, plan


def _patch_aligner(monkeypatch, clips: list[models.AtomicClip]) -> None:
    monkeypatch.setattr(
        planner.aligner,
        "align_clips_for_trims",
        lambda *args, **kwargs: (clips, [], None),
    )


def _patch_verify(monkeypatch, clips: list[models.AtomicClip]) -> None:
    _patch_aligner(monkeypatch, clips)
    monkeypatch.setattr(
        verify,
        "run_read_only_verify",
        lambda *args, **kwargs: models.VerifySummary(),
    )


def _plan_for_source(source: Path) -> models.CutPlan:
    info = media.probe_media(source)
    clip = _word_clip(1, "teste de exportacao", 0.1, info.duration_sec - 0.1)
    return planner.build_plan(
        media=info,
        clips=[clip],
        rms_db_10ms=np.full(
            int(round(info.duration_sec * 100)),
            -20.0,
            dtype=np.float64,
        ),
        pad_before_ms=30,
        pad_after_ms=50,
        min_silence_ms=100,
        max_pause_ms=100,
    )


@pytest.mark.integration
def test_concurrent_exports_use_isolated_render_work_dirs(
    tmp_path: Path,
    make_mp4,
) -> None:
    source_a = make_mp4("a.mp4", seconds=1.0)
    source_b = make_mp4("b.mp4", seconds=1.6)
    shared_out = tmp_path / "shared_out"
    plans: list[models.CutPlan] = []
    works: list[Path] = []
    for source in (source_a, source_b):
        plan = _plan_for_source(source)
        work = tmp_path / f"work_{source.stem}"
        _write_plan(work, plan)
        works.append(work)
        plans.append(plan)

    def export(work: Path) -> dict[str, object]:
        return mcp_server._export_impl(
            str(work),
            str(shared_out),
            ["preview"],
            False,
            preview_height=360,
            preview_fps=30,
        )

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(export, works))

    assert all(result["ok"] is True for result in results)
    output_paths = [
        Path(result["outputs"][0]["path"])  # type: ignore[index]
        for result in results
    ]
    assert len(set(output_paths)) == 2
    for path, plan in zip(output_paths, plans, strict=True):
        assert path.is_file()
        assert abs(media.probe_media(path).duration_sec - plan.edited_duration_sec) <= 0.1


@pytest.mark.integration
def test_concurrent_exports_same_work_dir_are_serialized(
    tmp_path: Path,
    make_mp4,
) -> None:
    source = make_mp4("same.mp4", seconds=1.2)
    plan = _plan_for_source(source)
    work = tmp_path / "render_work"
    _write_plan(work, plan)
    out_dirs = [tmp_path / "one", tmp_path / "two"]

    def export_one(output_dir: Path) -> dict[str, object]:
        return mcp_server._export_impl(
            str(work),
            str(output_dir),
            ["preview"],
            False,
            preview_height=360,
            preview_fps=30,
        )

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(export_one, out_dirs))

    assert all(result["ok"] is True for result in results)
    rendered = [
        Path(str(result["outputs"][0]["path"]))  # type: ignore[index]
        for result in results
    ]
    for path in rendered:
        assert path.is_file()
        info = media.probe_media(path)
        assert abs(info.duration_sec - plan.edited_duration_sec) <= 0.1


def test_verify_audio_preserves_saved_plan(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    work, clips, _ = _prepare_work(tmp_path)
    _patch_verify(monkeypatch, clips)

    plan = planner.build_cut_plan(work, verify_audio=True)

    assert 2 in plan.dropped_clip_ids
    assert any(
        trim.clip_id == 1 and trim.trim_end_before_word_index == 1
        for trim in plan.applied_trims
    )
    assert any(item.reason == "range" for item in plan.removed_segments)
    assert plan.verify_summary is not None


def test_merge_preserves_previous_discard_ranges(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    work, clips, _ = _prepare_work(tmp_path)
    _patch_aligner(monkeypatch, clips)

    plan = planner.build_cut_plan(
        work,
        update_mode="merge",
        add_discard_clip_ids=[1],
    )

    assert {1, 2}.issubset(set(plan.dropped_clip_ids))
    assert any(item.reason == "range" for item in plan.removed_segments)


def test_explicit_replace_wins_over_verify_auto_merge(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    work, clips, _ = _prepare_work(tmp_path)
    _patch_verify(monkeypatch, clips)

    plan = planner.build_cut_plan(
        work,
        update_mode="replace",
        discard_clip_ids=[],
        verify_audio=True,
    )

    assert plan.dropped_clip_ids == []
    assert plan.applied_trims == []
    assert not any(item.reason == "range" for item in plan.removed_segments)
