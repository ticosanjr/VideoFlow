from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

import numpy as np
import pytest

from vf_cut import __version__, mcp_server, media, models, planner

ODD_DURATIONS = [
    0.283,
    1.050,
    0.667,
    0.417,
    0.900,
    0.333,
    1.100,
    0.550,
    0.783,
    0.450,
    0.967,
    0.617,
]


@pytest.fixture(scope="module")
def source60(tmp_path_factory, ffmpeg: str) -> Path:
    directory = tmp_path_factory.mktemp("v12_fps_source")
    path = directory / "fonte 60 fps.mp4"
    subprocess.run(
        [
            ffmpeg,
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=640x360:rate=60:duration=14",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=48000:duration=14",
            "-t",
            "14",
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
        check=True,
        capture_output=True,
    )
    return path


def _plan(
    source: Path,
    *,
    cut_mode: models.CutMode = "hard",
    durations: list[float] | None = None,
    gap: float = 0.45,
    pad_before_ms: int = 45,
    pad_after_ms: int = 75,
    max_pause_ms: int = 120,
) -> models.CutPlan:
    info = media.probe_media(source)
    chosen = durations or ODD_DURATIONS
    clips: list[models.AtomicClip] = []
    cursor = 0.4
    for index, duration in enumerate(chosen):
        clips.append(
            models.AtomicClip(
                clip_id=index,
                text=(
                    f"assunto{index} detalhe{index * 2} "
                    f"exemplo{index * 3} conclusao{index * 5}"
                ),
                start_sample=models.seconds_to_samples(cursor),
                end_sample=models.seconds_to_samples(cursor + duration),
                words=[],
            )
        )
        cursor += duration + gap
    rms = np.full(int(round(info.duration_sec * 100)), -60.0)
    plan = planner.build_plan(
        media=info,
        clips=clips,
        rms_db_10ms=rms,
        cut_mode=cut_mode,
        cut_offset_ms=120,
        pad_before_ms=pad_before_ms,
        pad_after_ms=pad_after_ms,
        min_silence_ms=100,
        max_pause_ms=max_pause_ms,
        auto_drop_retakes=False,
        confirm_keep_clip_ids=list(range(len(chosen))),
    )
    assert len(plan.segments) == len(chosen)
    return plan


@pytest.fixture(scope="module")
def plan60(source60: Path) -> models.CutPlan:
    return _plan(source60)


def test_export_isolates_target_failures_and_dedupes(
    plan60: models.CutPlan,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_core.melt import find_melt

    if find_melt() is None:
        pytest.skip("melt is required for preview/final export")
    work = tmp_path / "export_work"
    work.mkdir()
    (work / "cut_plan.json").write_text(
        plan60.model_dump_json(indent=2),
        encoding="utf-8",
    )
    targets = ["preview", "preview", "final", "kdenlive"]
    expected_frames = sum(
        segment.timeline_out_frame - segment.timeline_in_frame
        for segment in plan60.segments
    )

    dry = mcp_server._export_impl(
        str(work),
        str(tmp_path / "exports"),
        targets,  # type: ignore[arg-type]
        dry_run=True,
    )
    assert "outputs" in dry, dry
    assert len(dry["outputs"]) == 3, dry
    assert dry["outputs"][0]["expected_frames"] == expected_frames

    real_render = mcp_server.render_kdenlive_mp4

    def flaky_render(project_path: object, path: object, **kwargs: object) -> object:
        if "_preview.mp4" in Path(str(path)).name:
            raise media.MediaError(
                "preview failed",
                code="media_error",
                stage="preview",
            )
        return real_render(project_path, path, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(mcp_server, "render_kdenlive_mp4", flaky_render)
    result = mcp_server._export_impl(
        str(work),
        str(tmp_path / "exports"),
        targets,  # type: ignore[arg-type]
    )

    assert result["ok"] is False
    outputs = {item["target"]: item for item in result["outputs"]}
    assert len(result["outputs"]) == 3
    assert outputs["preview"]["valid"] is False
    assert outputs["preview"]["error_code"] == "media_error"
    for target in ("final", "kdenlive"):
        assert outputs[target]["valid"] is True
        assert outputs[target]["ok"] is True


def test_manifest_cache_requires_current_version(tmp_path: Path) -> None:
    video = tmp_path / "source.mp4"
    video.write_bytes(b"not-a-real-video")
    work = tmp_path / "work"
    work.mkdir()
    for name in (
        "media.json",
        "analysis.json",
        "analysis_16k.wav",
        "rms_10ms.npy",
        "transcript.json",
        "clips.json",
    ):
        (work / name).write_text("{}", encoding="utf-8")

    stat = video.stat()
    manifest = {
        "version": __version__,
        "source_path": str(video),
        "source_mtime_ns": stat.st_mtime_ns,
        "source_size": stat.st_size,
        "language": "pt",
        "model_size": "large-v3-turbo",
        "model_used": "large-v3-turbo",
        "device_used": "cuda",
        "compute_type": "float16",
        "min_silence_ms": 150,
        "silence_threshold_db": None,
        "non_speech_min_sec": 1.2,
        "non_speech_min_db": -24.0,
        "vad_threshold": 0.3,
        "initial_prompt": "",
        "prompt_sha256": hashlib.sha256(b"").hexdigest(),
        "norm_version": media.NORM_VERSION,
    }
    manifest_path = work / "manifest.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    assert mcp_server._manifest_matches(
        work,
        video,
        "pt",
        "large-v3-turbo",
        150,
        None,
        1.2,
        -24.0,
        0.3,
        "",
    )

    manifest["version"] = "0.0.0"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    assert not mcp_server._manifest_matches(
        work,
        video,
        "pt",
        "large-v3-turbo",
        150,
        None,
        1.2,
        -24.0,
        0.3,
        "",
    )

    manifest["version"] = __version__
    manifest.pop("compute_type")
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    assert not mcp_server._manifest_matches(
        work,
        video,
        "pt",
        "large-v3-turbo",
        150,
        None,
        1.2,
        -24.0,
        0.3,
        "",
    )
