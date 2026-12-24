from __future__ import annotations

import json
import subprocess
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from pathlib import Path

import httpx
import numpy as np
import pytest
from PIL import Image, ImageDraw
from pydantic import ValidationError
from vf_core.contracts import (
    AssetEntry,
    EditedSentence,
    EditedTranscript,
    EditedWord,
    JobState,
    StageManifest,
    read_json_model,
    write_json_atomic,
)
from vf_core.envelope import (
    BaseTimeline,
    compile_envelope_kdenlive,
)
from vf_core.ffmpeg import find_ffmpeg, probe_media, run_ffmpeg_safe
from vf_core.kdenlive import (
    KdenliveAsset,
    KdenliveClipItem,
    KdenliveProfile,
    KdenliveTrackSpec,
    validate_kdenlive_file,
)
from vf_core.melt import find_melt, render_kdenlive_mp4

from vf_broll.models import BrollPlacement
from vf_broll.pipeline import (
    apply_broll_project,
    cleanup_unused_broll_pool,
    render_broll_kdenlive,
)
from vf_broll.slot_selector import suggest_broll_slots

WIDTH = 1280
HEIGHT = 720
FPS = 30


def _make_video(
    path: Path,
    *,
    seconds: float,
    color: str,
) -> Path:
    ffmpeg = find_ffmpeg()
    path.parent.mkdir(parents=True, exist_ok=True)
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"color=c={color}:s={WIDTH}x{HEIGHT}:d={seconds}:r={FPS}",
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
        stage="broll_test_video",
    )
    return path


def _make_red_square_png(path: Path) -> Path:
    image = Image.new("RGB", (1920, 1080), (0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rectangle((1400, 440, 1750, 640), fill=(230, 20, 20))
    image.save(path, format="PNG")
    return path


def _make_small_png(path: Path, color: tuple[int, int, int]) -> Path:
    width, height = 800, 600
    yy, xx = np.mgrid[0:height, 0:width]
    pattern = (((xx // 16 + yy // 16) % 2) * 36 - 18).astype(np.int16)
    base = np.asarray(color, dtype=np.int16)
    array = np.clip(base[None, None, :] + pattern[:, :, None], 0, 255).astype(
        np.uint8
    )
    Image.fromarray(array, mode="RGB").save(path, format="PNG")
    return path


def _base_timeline(
    video: Path,
    *,
    duration_sec: float,
    cuts: int = 2,
) -> BaseTimeline:
    total_frames = int(round(duration_sec * FPS))
    cut_frames = total_frames // cuts
    clips = [
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=index * cut_frames,
            source_in_frame=index * cut_frames,
            duration_frames=(cut_frames if index + 1 < cuts else total_frames - index * cut_frames),
            av_group_key=f"cut-{index + 1}",
        )
        for index in range(cuts)
    ]
    asset = KdenliveAsset(
        asset_id="source",
        path=str(video.resolve()),
        kind="video",
        duration_frames=total_frames,
        width=WIDTH,
        height=HEIGHT,
        fps_num=FPS,
        fps_den=1,
    )
    return BaseTimeline(
        source_video=str(video.resolve()),
        edited_duration_sec=duration_sec,
        profile=KdenliveProfile(
            width=WIDTH,
            height=HEIGHT,
            fps_num=FPS,
            fps_den=1,
        ),
        assets=[asset],
        tracks=[
            KdenliveTrackSpec(name="A1", kind="audio", clips=clips),
            KdenliveTrackSpec(name="V1", kind="video", clips=clips),
        ],
    )


def _write_ass(path: Path) -> Path:
    path.write_text(
        "\n".join(
            [
                "[Script Info]",
                "ScriptType: v4.00+",
                f"PlayResX: {WIDTH}",
                f"PlayResY: {HEIGHT}",
                "",
                "[Kdenlive Extradata]",
                "MaxLayer: 0",
                "DefaultStyles: Test",
                "",
                "[V4+ Styles]",
                (
                    "Format: Name, Fontname, Fontsize, PrimaryColour, "
                    "SecondaryColour, OutlineColour, BackColour, Bold, "
                    "Italic, Underline, StrikeOut, ScaleX, ScaleY, "
                    "Spacing, Angle, BorderStyle, Outline, Shadow, "
                    "Alignment, MarginL, MarginR, MarginV, Encoding"
                ),
                (
                    "Style: Test,Arial,52,&H00FFFFFF,&H00FFFFFF,"
                    "&H00000000,&H00000000,-1,0,0,0,100,100,0,0,1,"
                    "3,1,2,40,40,40,1"
                ),
                "",
                "[Events]",
                ("Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"),
                ("Dialogue: 0,0:00:04.20,0:00:05.40,Test,,0,0,0,,LEGENDA PRESERVADA"),
                "",
            ]
        ),
        encoding="utf-8",
    )
    return path


def _job_fixture(
    tmp_path: Path,
    video: Path,
    *,
    duration_sec: float,
    cuts: int = 2,
    with_captions: bool = False,
) -> Path:
    work = tmp_path / "job"
    work.mkdir(parents=True, exist_ok=True)
    base_path = work / "base_timeline.json"
    write_json_atomic(
        base_path,
        _base_timeline(video, duration_sec=duration_sec, cuts=cuts),
    )
    manifests: dict[str, str] = {}
    completed = ["cut"]
    if with_captions:
        ass_path = _write_ass(work / "captions.ass")
        captions_manifest = StageManifest(
            stage="captions",
            base_video=str(video.resolve()),
            assets=[
                AssetEntry(
                    asset_id="captions_ass",
                    stage="captions",
                    kind="subtitle",
                    path=str(ass_path.resolve()),
                    start_sec=4.2,
                    end_sec=5.4,
                    duration_sec=1.2,
                    z_hint=40,
                    provider="test",
                    license="test",
                )
            ],
            created_at_utc=datetime.now(UTC).isoformat(),
        )
        captions_path = work / "manifests" / "captions.json"
        write_json_atomic(captions_path, captions_manifest)
        manifests["captions"] = str(captions_path.resolve())
        completed.append("captions")
    job = JobState(
        job_id="broll-job",
        project_dir=str(work),
        source_video=str(video.resolve()),
        base_video="",
        base_timeline_path=str(base_path.resolve()),
        edited_transcript_path="",
        completed_stages=completed,
        manifests=manifests,
    )
    job_path = work / "job_state.json"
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
    diff = np.abs(first.astype(np.int16) - second.astype(np.int16)).max(axis=2)
    return float((diff > threshold).mean())


def test_suggest_broll_slots_contract() -> None:
    def sentence(
        sentence_id: int,
        start: float,
        text: str,
    ) -> EditedSentence:
        words = text.split()
        share = 4.0 / len(words)
        edited_words = [
            EditedWord(
                word=word,
                edited_start_sec=start + index * share,
                edited_end_sec=start + (index + 1) * share,
                source_start_sec=start + index * share,
                source_end_sec=start + (index + 1) * share,
            )
            for index, word in enumerate(words)
        ]
        return EditedSentence(
            id=sentence_id,
            edited_start_sec=start,
            edited_end_sec=start + 4.0,
            source_start_sec=start,
            source_end_sec=start + 4.0,
            text=text,
            words=edited_words,
        )

    transcript = EditedTranscript(
        source_video="/tmp/source.mp4",
        width=WIDTH,
        height=HEIGHT,
        fps_num=FPS,
        fps_den=1,
        edited_duration_sec=60.0,
        sentences=[
            sentence(0, 0.0, "3 carros na cidade à noite"),
            sentence(1, 3.0, "cidade à noite com 3 carros"),
            sentence(2, 20.0, "o projeto segue em linha reta"),
            sentence(3, 40.0, "atenção: o resultado final"),
        ],
    )
    slots = suggest_broll_slots(
        transcript,
        max_slots=2,
        min_gap_sec=10.0,
        slot_duration_sec=4.0,
        skip_initial_sec=2.0,
    )
    assert 1 <= len(slots) <= 2
    assert slots == sorted(slots, key=lambda item: item.start_sec)
    for slot in slots:
        assert slot.start_sec >= 2.0
        assert slot.end_sec <= 60.0
        assert slot.end_sec - slot.start_sec <= 4.0
        assert 2 <= len(slot.suggested_queries) <= 3
        assert all(slot.suggested_queries)
        assert slot.spoken_context
        assert slot.recommended_kind in {"video", "image"}
    for previous, following in zip(slots, slots[1:], strict=False):
        assert following.start_sec - previous.end_sec >= 10.0
    unlimited = suggest_broll_slots(transcript, max_slots=0)
    assert len(unlimited) >= 2
    assert {slot.recommended_kind for slot in unlimited} == {
        "video",
        "image",
    }
    assert all(slot.suggested_motion for slot in unlimited)
    with pytest.raises(ValueError, match="invalid_slot_duration"):
        suggest_broll_slots(transcript, slot_duration_sec=0.0)
    stopwords_only = EditedTranscript(
        source_video="/tmp/source.mp4",
        width=WIDTH,
        height=HEIGHT,
        fps_num=FPS,
        fps_den=1,
        edited_duration_sec=10.0,
        sentences=[sentence(0, 3.0, "e o a de que em")],
    )
    filler = suggest_broll_slots(
        stopwords_only,
        max_slots=1,
        min_gap_sec=0.0,
    )
    assert len(filler[0].suggested_queries) == 1
    assert "stock footage" not in filler[0].suggested_queries[0]


def test_apply_broll_validation_errors(tmp_path: Path) -> None:
    video = _make_video(
        tmp_path / "base.mp4",
        seconds=2.5,
        color="blue",
    )
    job_path = _job_fixture(
        tmp_path,
        video,
        duration_sec=2.0,
        cuts=1,
    )
    image = _make_small_png(tmp_path / "ok.png", (200, 40, 40))
    placement = {
        "asset_id": "broll_1",
        "local_path": str(image),
        "kind": "image",
        "start_sec": 0.2,
        "end_sec": 1.2,
    }
    with pytest.raises(ValueError, match="empty_broll_placements"):
        apply_broll_project(
            output_dir=tmp_path / "empty",
            job_state_path=job_path,
            placements=[],
        )
    with pytest.raises(ValueError, match="missing_broll_input"):
        apply_broll_project(
            output_dir=tmp_path / "missing-input",
            placements=[placement],
        )
    missing = dict(placement, local_path=str(tmp_path / "missing.png"))
    with pytest.raises(FileNotFoundError, match="broll_asset_missing"):
        apply_broll_project(
            output_dir=tmp_path / "missing-asset",
            job_state_path=job_path,
            placements=[missing],
        )
    assert not (tmp_path / "missing-asset").exists()

    short_video = _make_video(
        tmp_path / "short.mp4",
        seconds=0.1,
        color="green",
    )
    with pytest.raises(ValueError, match="broll_video_too_short"):
        apply_broll_project(
            output_dir=tmp_path / "short-out",
            job_state_path=job_path,
            placements=[
                {
                    "asset_id": "broll_short",
                    "local_path": str(short_video),
                    "kind": "video",
                    "start_sec": 0.0,
                    "end_sec": 0.1,
                }
            ],
        )


def test_approved_false_and_overlap_tracks(tmp_path: Path) -> None:
    video = _make_video(
        tmp_path / "base.mp4",
        seconds=2.5,
        color="blue",
    )
    job_path = _job_fixture(
        tmp_path,
        video,
        duration_sec=2.0,
        cuts=1,
    )
    rejected = _make_small_png(tmp_path / "rejected.png", (255, 0, 0))
    first = _make_small_png(tmp_path / "first.png", (0, 255, 0))
    second = _make_small_png(tmp_path / "second.png", (0, 0, 255))
    result = apply_broll_project(
        output_dir=tmp_path / "out",
        job_state_path=job_path,
        placements=[
            {
                "asset_id": "broll_rejected",
                "local_path": str(rejected),
                "kind": "image",
                "start_sec": 0.2,
                "end_sec": 1.2,
                "approved": False,
                "spoken_context": "rejeitado",
                "license": "cc0",
                "provider": "openverse",
            },
            {
                "asset_id": "broll_first",
                "local_path": str(first),
                "kind": "image",
                "start_sec": 0.4,
                "end_sec": 1.4,
            },
            {
                "asset_id": "broll_second",
                "local_path": str(second),
                "kind": "image",
                "start_sec": 0.8,
                "end_sec": 1.8,
            },
        ],
    )
    # Approved V2 windows never overlap: the second clip cannot keep
    # >= 1.5 s after being pushed past the first, so it is dropped.
    # The unapproved review-only placement is untouched.
    assert result.placement_count == 2
    assert result.approved_count == 1
    assert "broll_overlap_dropped" in result.warnings
    report = validate_kdenlive_file(Path(result.kdenlive_path))
    assert report["ok"] is True
    review = Path(result.review_html_path).read_text(encoding="utf-8")
    assert "rejeitado" in review
    manifest = read_json_model(
        Path(result.manifest_path),
        StageManifest,
    )
    assert len(manifest.assets) == 2
    assert [asset.approved for asset in manifest.assets] == [
        False,
        True,
    ]
    approved = [a for a in manifest.assets if a.approved]
    for previous, following in zip(approved, approved[1:], strict=False):
        assert following.start_sec >= previous.end_sec


def test_apply_resolves_v2_overlap_trim_and_push(tmp_path: Path) -> None:
    video = _make_video(
        tmp_path / "base.mp4",
        seconds=8.0,
        color="blue",
    )
    job_path = _job_fixture(
        tmp_path,
        video,
        duration_sec=8.0,
        cuts=1,
    )
    first = _make_small_png(tmp_path / "first.png", (0, 255, 0))
    second = _make_small_png(tmp_path / "second.png", (0, 0, 255))
    third = _make_small_png(tmp_path / "third.png", (255, 255, 0))
    result = apply_broll_project(
        output_dir=tmp_path / "overlap out",
        job_state_path=job_path,
        placements=[
            {
                "asset_id": "ov_first",
                "local_path": str(first),
                "kind": "image",
                "start_sec": 0.5,
                "end_sec": 3.5,
            },
            {
                "asset_id": "ov_second",
                "local_path": str(second),
                "kind": "image",
                "start_sec": 3.0,
                "end_sec": 6.0,
            },
            {
                "asset_id": "ov_third",
                "local_path": str(third),
                "kind": "image",
                "start_sec": 5.8,
                "end_sec": 7.8,
            },
        ],
    )
    manifest = read_json_model(
        Path(result.manifest_path),
        StageManifest,
    )
    main = [asset for asset in manifest.assets if not asset.asset_id.endswith("_bg")]
    by_id = {asset.asset_id: asset for asset in main}
    # Trim branch: first end trimmed to 3.0 - 0.10 keeping >= 1.8 s.
    assert by_id["ov_first"].end_sec == pytest.approx(2.9)
    assert by_id["ov_second"].start_sec == pytest.approx(3.0)
    # Push branch: third trimmed would keep < 1.8 s on the second, so
    # it is pushed to second.end + 0.10 instead (keeps >= 1.5 s) --
    # unless trimming wins; either way windows must not overlap.
    ordered = sorted(main, key=lambda asset: asset.start_sec)
    for previous, following in zip(ordered, ordered[1:], strict=False):
        assert following.start_sec >= previous.end_sec
        assert following.start_sec - previous.end_sec >= 0.10 - 1e-9


@pytest.mark.integration
def test_broll_cumulative_kdenlive_and_melt(
    tmp_path: Path,
) -> None:
    video = _make_video(
        tmp_path / "base.mp4",
        seconds=6.5,
        color="blue",
    )
    image = _make_red_square_png(tmp_path / "red_square.png")
    green = _make_video(
        tmp_path / "green.mp4",
        seconds=2.0,
        color="green",
    )
    job_path = _job_fixture(
        tmp_path,
        video,
        duration_sec=6.0,
        with_captions=True,
    )
    output = tmp_path / "broll out"
    result = apply_broll_project(
        output_dir=output,
        job_state_path=job_path,
        placements=[
            BrollPlacement(
                asset_id="broll_image",
                local_path=str(image),
                kind="image",
                start_sec=0.5,
                end_sec=2.5,
                motion="pan_left",
                zoom_factor=1.10,
                spoken_context="a cidade à noite",
                title="Cidade",
                provider="openverse",
                license="cc0",
                source_url="https://example.test/cidade",
            ),
            BrollPlacement(
                asset_id="broll_video",
                local_path=str(green),
                kind="video",
                start_sec=3.0,
                end_sec=4.0,
                source_in_sec=0.0,
                motion="static",
                spoken_context="o resultado final",
                title="Resultado",
                provider="local",
                license="local",
            ),
        ],
    )
    assert not list(output.rglob("*.mp4"))
    review_path = Path(result.review_html_path)
    assert review_path.is_file()
    review = review_path.read_text(encoding="utf-8")
    assert "a cidade à noite" in review
    assert "o resultado final" in review
    assert "openverse" in review
    assert "cc0" in review

    job = read_json_model(Path(result.job_state_path), JobState)
    assert job.completed_stages == ["cut", "captions", "broll"]
    assert set(job.manifests) == {"captions", "broll"}
    assert all(Path(path).is_file() for path in job.manifests.values())
    original = read_json_model(job_path, JobState)
    assert original.completed_stages == ["cut", "captions"]

    manifest = read_json_model(
        Path(result.manifest_path),
        StageManifest,
    )
    assert manifest.stage == "broll"
    assert len(manifest.assets) == 2
    image_asset, video_asset = manifest.assets
    assert image_asset.kind == "image"
    assert image_asset.approved is True
    assert len(image_asset.meta["transform_keyframes"]) >= 2
    assert (image_asset.meta["width"], image_asset.meta["height"]) == (
        1280,
        720,
    )
    assert video_asset.kind == "video"
    assert video_asset.meta["source_in_frame"] == 0
    assert video_asset.meta["asset_duration_frames"] == 30

    report = validate_kdenlive_file(Path(result.kdenlive_path))
    assert report["ok"] is True
    assert report["video_tracks"] >= 2
    assert report["audio_tracks"] >= 1
    stage_manifest = read_json_model(
        Path(job.manifests["captions"]),
        StageManifest,
    )
    assert stage_manifest.assets[0].kind == "subtitle"
    assert report["subtitle_file"] == (f"{Path(result.kdenlive_path).name}.ass")

    if find_melt() is None:
        return
    baseline = compile_envelope_kdenlive(
        job_path,
        tmp_path / "baseline.kdenlive",
    )
    render_kdenlive_mp4(
        baseline,
        tmp_path / "baseline.mp4",
        mode="preview",
        use_nvenc=False,
    )
    rendered = render_broll_kdenlive(
        Path(result.kdenlive_path),
        tmp_path / "broll.mp4",
        mode="preview",
        use_nvenc=False,
    )
    assert rendered.duration_sec >= 5.8

    first_move = _extract_rgb(
        Path(rendered.output_path),
        1.0,
        tmp_path=tmp_path,
    )
    second_move = _extract_rgb(
        Path(rendered.output_path),
        2.0,
        tmp_path=tmp_path,
    )
    assert _changed_ratio(first_move, second_move) > 0.005

    baseline_green = _extract_rgb(
        tmp_path / "baseline.mp4",
        3.5,
        tmp_path=tmp_path,
    )
    broll_green = _extract_rgb(
        Path(rendered.output_path),
        3.5,
        tmp_path=tmp_path,
    )
    assert _changed_ratio(baseline_green, broll_green) > 0.05
    assert float(broll_green[:, :, 1].mean()) > 80.0

    no_caption = _extract_rgb(
        Path(rendered.output_path),
        0.2,
        tmp_path=tmp_path,
    )
    with_caption = _extract_rgb(
        Path(rendered.output_path),
        4.8,
        tmp_path=tmp_path,
    )
    assert _changed_ratio(no_caption, with_caption) > 0.001


def test_standalone_video_builds_job(tmp_path: Path) -> None:
    video = _make_video(
        tmp_path / "standalone.mp4",
        seconds=2.5,
        color="blue",
    )
    transcript = EditedTranscript(
        source_video=str(video.resolve()),
        width=WIDTH,
        height=HEIGHT,
        fps_num=FPS,
        fps_den=1,
        edited_duration_sec=2.5,
        sentences=[
            EditedSentence(
                id=0,
                edited_start_sec=0.0,
                edited_end_sec=1.0,
                source_start_sec=0.0,
                source_end_sec=1.0,
                text="teste",
                words=[
                    EditedWord(
                        word="teste",
                        edited_start_sec=0.0,
                        edited_end_sec=1.0,
                        source_start_sec=0.0,
                        source_end_sec=1.0,
                    )
                ],
            )
        ],
    )
    transcript_path = tmp_path / "standalone_transcript.json"
    write_json_atomic(transcript_path, transcript)
    image = _make_small_png(tmp_path / "image.png", (20, 160, 60))
    result = apply_broll_project(
        output_dir=tmp_path / "standalone out",
        video_path=video,
        transcript_path=transcript_path,
        placements=[
            {
                "asset_id": "broll_img",
                "local_path": str(image),
                "kind": "image",
                "start_sec": 0.2,
                "end_sec": 1.2,
            }
        ],
    )
    job = read_json_model(Path(result.job_state_path), JobState)
    assert job.completed_stages == ["broll"]
    assert Path(job.base_timeline_path).is_file()
    assert job.edited_transcript_path
    assert Path(job.edited_transcript_path).is_file()
    assert not list(Path(result.output_dir).rglob("*.mp4"))
    report = validate_kdenlive_file(Path(result.kdenlive_path))
    assert report["ok"] is True
    assert report["video_tracks"] >= 2


def test_density_guarantees_video_and_image_per_45s() -> None:
    def make_sentence(
        sentence_id: int,
        start: float,
    ) -> EditedSentence:
        text = "cidade noite carros 3"
        tokens = text.split()
        words = [
            EditedWord(
                word=token,
                edited_start_sec=start + index,
                edited_end_sec=start + index + 1.0,
                source_start_sec=start + index,
                source_end_sec=start + index + 1.0,
            )
            for index, token in enumerate(tokens[:4])
        ]
        return EditedSentence(
            id=sentence_id,
            edited_start_sec=start,
            edited_end_sec=start + 4.0,
            source_start_sec=start,
            source_end_sec=start + 4.0,
            text=text,
            words=words,
        )

    sentences: list[EditedSentence] = []
    for window in range(20):
        sentences.append(make_sentence(window * 2, window * 45 + 5.0))
        sentences.append(make_sentence(window * 2 + 1, window * 45 + 27.0))
    transcript = EditedTranscript(
        source_video="/tmp/source.mp4",
        width=WIDTH,
        height=HEIGHT,
        fps_num=FPS,
        fps_den=1,
        edited_duration_sec=900.0,
        sentences=sentences,
    )
    slots = suggest_broll_slots(transcript)
    videos = [s for s in slots if s.recommended_kind == "video"]
    images = [s for s in slots if s.recommended_kind == "image"]
    assert len(videos) >= 20
    assert len(images) >= 20
    assert slots == sorted(slots, key=lambda item: item.start_sec)
    assert len({slot.suggested_motion for slot in slots}) >= 3
    for previous, following in zip(slots, slots[1:], strict=False):
        assert following.start_sec >= previous.end_sec


@pytest.mark.integration
def test_cover_image_full_frame_melt(tmp_path: Path) -> None:
    video = _make_video(
        tmp_path / "base.mp4",
        seconds=6.5,
        color="blue",
    )
    vertical = Image.new("RGB", (736, 1472), (230, 20, 20))
    draw = ImageDraw.Draw(vertical)
    draw.rectangle((368, 0, 735, 1471), fill=(20, 220, 20))
    image_path = tmp_path / "vertical.png"
    vertical.save(image_path, format="PNG")
    job_path = _job_fixture(
        tmp_path,
        video,
        duration_sec=6.0,
        with_captions=False,
    )
    result = apply_broll_project(
        output_dir=tmp_path / "cover out",
        job_state_path=job_path,
        placements=[
            {
                "asset_id": "broll_cover",
                "local_path": str(image_path),
                "kind": "image",
                "start_sec": 0.5,
                "end_sec": 2.5,
                "motion": "zoom_in",
                "title": "Vertical",
            }
        ],
    )
    manifest = read_json_model(
        Path(result.manifest_path),
        StageManifest,
    )
    assert len(manifest.assets) == 1
    prepared = Path(manifest.assets[0].path)
    assert prepared.is_file()
    with Image.open(prepared) as prepared_image:
        assert prepared_image.size == (1280, 720)
        assert prepared_image.mode == "RGB"
    assert manifest.assets[0].meta["width"] == 1280
    assert manifest.assets[0].meta["height"] == 720

    root = ET.parse(result.kdenlive_path).getroot()
    for entry in root.findall(".//playlist/entry"):
        for item in entry.findall("filter"):
            props = {prop.get("name") or "": prop.text or "" for prop in item.findall("property")}
            assert "internal_added" not in props

    if find_melt() is None:
        return
    rendered = render_broll_kdenlive(
        Path(result.kdenlive_path),
        tmp_path / "cover.mp4",
        mode="preview",
        use_nvenc=False,
    )
    frame = _extract_rgb(
        Path(rendered.output_path),
        1.0,
        tmp_path=tmp_path,
    )
    top_left = frame[10, 10].astype(int)
    right_center = frame[360, 1270].astype(int)
    assert top_left[0] > top_left[1] + 20
    assert right_center[1] > right_center[0] + 20


def test_suggest_slots_queries_in_english() -> None:
    def sentence(
        sentence_id: int,
        start: float,
        text: str,
    ) -> EditedSentence:
        words = text.split()
        share = 4.0 / len(words)
        edited_words = [
            EditedWord(
                word=word,
                edited_start_sec=start + index * share,
                edited_end_sec=start + (index + 1) * share,
                source_start_sec=start + index * share,
                source_end_sec=start + (index + 1) * share,
            )
            for index, word in enumerate(words)
        ]
        return EditedSentence(
            id=sentence_id,
            edited_start_sec=start,
            edited_end_sec=start + 4.0,
            source_start_sec=start,
            source_end_sec=start + 4.0,
            text=text,
            words=edited_words,
        )

    transcript = EditedTranscript(
        source_video="/tmp/source.mp4",
        width=WIDTH,
        height=HEIGHT,
        fps_num=FPS,
        fps_den=1,
        edited_duration_sec=60.0,
        sentences=[
            sentence(0, 0.0, "o centro de dados ficou lento"),
            sentence(1, 20.0, "a equipe usa notebook no escritorio"),
        ],
    )

    slots = suggest_broll_slots(transcript, max_slots=0)
    all_queries = [query for slot in slots for query in slot.suggested_queries]

    assert "data center server room" in all_queries
    assert "office laptop team" in all_queries
    assert all(query.isascii() for query in all_queries)


def test_apply_broll_upscale_warning_attribution_and_final_path(
    tmp_path: Path,
) -> None:
    video = _make_video(
        tmp_path / "base.mp4",
        seconds=6.5,
        color="blue",
    )
    image = _make_small_png(tmp_path / "small.png", (10, 200, 30))
    job_path = _job_fixture(
        tmp_path,
        video,
        duration_sec=6.0,
    )
    output = tmp_path / "broll out2"

    result = apply_broll_project(
        output_dir=output,
        job_state_path=job_path,
        placements=[
            BrollPlacement(
                asset_id="small_image",
                local_path=str(image),
                kind="image",
                start_sec=0.5,
                end_sec=2.5,
                motion="zoom_in",
                creator="Ada Lovelace",
                license="CC-BY",
                license_version="4.0",
                source_url="https://example.test/photos/123...",
            )
        ],
    )

    assert any(warning.startswith("broll_image_upscaled:") for warning in result.warnings)
    manifest = read_json_model(
        Path(result.manifest_path),
        StageManifest,
    )
    asset = manifest.assets[0]
    assert asset.creator == "Ada Lovelace"
    assert asset.license_version == "4.0"
    assert asset.source_url == ""
    assert Path(result.kdenlive_path).name == "base_final.kdenlive"
    stage_path = output / "stages" / "base_broll.kdenlive"
    assert stage_path.is_file()
    assert stage_path.read_bytes() == Path(result.kdenlive_path).read_bytes()


def test_apply_by_candidate_id_and_missing_candidate(
    tmp_path: Path,
) -> None:
    video = _make_video(
        tmp_path / "base.mp4",
        seconds=6.5,
        color="blue",
    )
    green = _make_video(
        tmp_path / "green.mp4",
        seconds=2.0,
        color="green",
    )
    job_path = _job_fixture(tmp_path, video, duration_sec=6.0)
    output = tmp_path / "candidate out"
    output.mkdir(parents=True)
    (output / "broll_catalog.json").write_text(
        json.dumps(
            {
                "vid-1": {
                    "local_path": str(green.resolve()),
                    "kind": "video",
                    "title": "Green clip",
                    "creator": "Ada Lovelace",
                    "license": "CC-BY",
                    "license_version": "4.0",
                    "source_url": "https://example.test/green",
                    "width": WIDTH,
                    "height": HEIGHT,
                    "duration_sec": 2.0,
                }
            }
        ),
        encoding="utf-8",
    )

    result = apply_broll_project(
        output_dir=output,
        job_state_path=job_path,
        placements=[
            BrollPlacement(
                asset_id="clip1",
                candidate_id="vid-1",
                kind="video",
                start_sec=0.5,
                end_sec=1.5,
                motion="static",
            )
        ],
    )

    manifest = read_json_model(
        Path(result.manifest_path),
        StageManifest,
    )
    asset = manifest.assets[0]
    assert asset.creator == "Ada Lovelace"
    assert asset.license_version == "4.0"
    assert asset.path.endswith(".mkv")
    assert Path(asset.path).is_file()

    with pytest.raises(ValueError, match="broll_candidate_not_found"):
        apply_broll_project(
            output_dir=tmp_path / "missing candidate out",
            job_state_path=job_path,
            placements=[
                BrollPlacement(
                    asset_id="clip2",
                    candidate_id="nao-existe",
                    kind="video",
                    start_sec=0.5,
                    end_sec=1.5,
                )
            ],
        )

    with pytest.raises(ValidationError):
        BrollPlacement(
            asset_id="bad1",
            kind="video",
            start_sec=0.0,
            end_sec=1.0,
        )


@pytest.mark.integration
def test_blur_bg_portrait_image_melt_no_black_bars(
    tmp_path: Path,
) -> None:
    video = _make_video(
        tmp_path / "base.mp4",
        seconds=6.5,
        color="blue",
    )
    portrait = tmp_path / "portrait.png"
    Image.new("RGB", (600, 900), (220, 30, 30)).save(portrait)
    job_path = _job_fixture(tmp_path, video, duration_sec=6.0)

    result = apply_broll_project(
        output_dir=tmp_path / "blur out",
        job_state_path=job_path,
        placements=[
            BrollPlacement(
                asset_id="portrait1",
                local_path=str(portrait),
                kind="image",
                start_sec=0.5,
                end_sec=2.5,
                motion="static",
                fit_mode="blur_bg",
            )
        ],
    )
    assert Path(result.kdenlive_path).is_file()

    if find_melt() is None:
        return
    rendered = render_broll_kdenlive(
        Path(result.kdenlive_path),
        tmp_path / "blur.mp4",
        mode="preview",
        use_nvenc=False,
    )
    frame = _extract_rgb(
        Path(rendered.output_path),
        1.0,
        tmp_path=tmp_path,
    )
    center = frame[HEIGHT // 2, WIDTH // 2].astype(int)
    corner = frame[8, 8].astype(int)
    assert center[0] > 150
    assert corner[0] > 15


@pytest.mark.integration
def test_custom_bg_video_43_melt(tmp_path: Path) -> None:
    video = _make_video(
        tmp_path / "base.mp4",
        seconds=6.5,
        color="blue",
    )
    clip43 = tmp_path / "clip43.mp4"
    ffmpeg = find_ffmpeg()
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"color=c=red:s=800x600:d=2:r={FPS}",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=48000:duration=2",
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
            "96k",
            str(clip43),
        ],
        timeout=120.0,
        stage="broll_custom_bg_video",
    )
    background = tmp_path / "bg.png"
    Image.new("RGB", (1280, 720), (20, 20, 220)).save(background)
    job_path = _job_fixture(tmp_path, video, duration_sec=6.0)

    result = apply_broll_project(
        output_dir=tmp_path / "custom out",
        job_state_path=job_path,
        placements=[
            BrollPlacement(
                asset_id="clip43",
                local_path=str(clip43),
                kind="video",
                start_sec=0.5,
                end_sec=2.5,
                motion="static",
                fit_mode="custom_bg",
                background_image_path=str(background),
            )
        ],
    )

    manifest = read_json_model(
        Path(result.manifest_path),
        StageManifest,
    )
    assert len(manifest.assets) == 2
    assert Path(result.kdenlive_path).is_file()

    if find_melt() is None:
        return
    rendered = render_broll_kdenlive(
        Path(result.kdenlive_path),
        tmp_path / "custom.mp4",
        mode="preview",
        use_nvenc=False,
    )
    frame = _extract_rgb(
        Path(rendered.output_path),
        1.0,
        tmp_path=tmp_path,
    )
    corner = frame[8, 8].astype(int)
    center = frame[HEIGHT // 2, WIDTH // 2].astype(int)
    assert corner[2] > corner[0] + 40
    assert center[0] > center[2] + 40


def test_review_overrides_swap_and_spoken_context(
    tmp_path: Path,
) -> None:
    video = _make_video(
        tmp_path / "base.mp4",
        seconds=6.5,
        color="blue",
    )
    image_a = _make_small_png(tmp_path / "a.png", (220, 30, 30))
    image_b = _make_small_png(tmp_path / "b.png", (30, 220, 30))
    job_path = _job_fixture(
        tmp_path,
        video,
        duration_sec=6.0,
        with_captions=True,
    )
    overrides = tmp_path / "review_overrides.json"
    overrides.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "items": [
                    {
                        "asset_id": "img_b",
                        "slot_index": 0,
                        "start_sec": 0.5,
                        "end_sec": 2.5,
                        "approved": True,
                        "motion": "zoom_out",
                    },
                    {
                        "asset_id": "img_a",
                        "slot_index": 1,
                        "start_sec": 3.0,
                        "end_sec": 5.0,
                        "approved": False,
                        "motion": "static",
                    },
                ],
            }
        ),
        encoding="utf-8",
    )

    transcript = EditedTranscript(
        source_video=str(video.resolve()),
        width=WIDTH,
        height=HEIGHT,
        fps_num=FPS,
        fps_den=1,
        edited_duration_sec=6.0,
        sentences=[
            EditedSentence(
                id=0,
                edited_start_sec=0.0,
                edited_end_sec=6.0,
                source_start_sec=0.0,
                source_end_sec=6.0,
                text="fala do short agora",
                words=[],
            )
        ],
    )
    transcript_path = job_path.parent / "edited_transcript.json"
    write_json_atomic(transcript_path, transcript)
    job_data = read_json_model(job_path, JobState).model_copy(
        update={"edited_transcript_path": str(transcript_path)}
    )
    write_json_atomic(job_path, job_data)

    result = apply_broll_project(
        output_dir=tmp_path / "overrides out",
        job_state_path=job_path,
        placements=[
            BrollPlacement(
                asset_id="img_a",
                local_path=str(image_a),
                kind="image",
                start_sec=0.5,
                end_sec=2.5,
            ),
            BrollPlacement(
                asset_id="img_b",
                local_path=str(image_b),
                kind="image",
                start_sec=3.0,
                end_sec=5.0,
            ),
        ],
        overrides_path=overrides,
    )

    manifest = read_json_model(
        Path(result.manifest_path),
        StageManifest,
    )
    first, second = manifest.assets
    assert first.asset_id == "img_b"
    assert first.start_sec == 0.5
    assert first.meta["motion"] == "zoom_out"
    assert second.asset_id == "img_a"
    assert second.approved is False
    review_text = Path(result.review_html_path).read_text(encoding="utf-8")
    assert "fala do short agora" in review_text


def test_suggest_slots_conceptual_queries_and_tail_window() -> None:
    def sentence(
        sentence_id: int,
        start: float,
        text: str,
    ) -> EditedSentence:
        words = text.split()
        share = 4.0 / len(words)
        edited_words = [
            EditedWord(
                word=word,
                edited_start_sec=start + index * share,
                edited_end_sec=start + (index + 1) * share,
                source_start_sec=start + index * share,
                source_end_sec=start + (index + 1) * share,
            )
            for index, word in enumerate(words)
        ]
        return EditedSentence(
            id=sentence_id,
            edited_start_sec=start,
            edited_end_sec=start + 4.0,
            source_start_sec=start,
            source_end_sec=start + 4.0,
            text=text,
            words=edited_words,
        )

    sentences = [sentence(0, 0.0, "corrida de ia muito rapida")]
    sentences += [sentence(index, index * 45.0, "linha calma do roteiro") for index in range(1, 20)]
    sentences.append(sentence(20, 860.0, "fechamento calmo final"))
    transcript = EditedTranscript(
        source_video="/tmp/source.mp4",
        width=WIDTH,
        height=HEIGHT,
        fps_num=FPS,
        fps_den=1,
        edited_duration_sec=895.0,
        sentences=sentences,
    )

    slots = suggest_broll_slots(transcript, max_slots=0)
    all_queries = [query for slot in slots for query in slot.suggested_queries]

    assert "artificial intelligence chip technology" in all_queries
    for blocked in (
        "day footage",
        "b-roll footage",
        "house footage",
        "running footage",
    ):
        assert blocked not in all_queries
    assert any(slot.start_sec >= 855.0 for slot in slots)
    assert any(slot.end_sec > 855.0 for slot in slots)


def test_video_clip_exact_duration_no_crop_and_duplicate_warning(
    tmp_path: Path,
) -> None:
    video = _make_video(
        tmp_path / "base.mp4",
        seconds=6.5,
        color="blue",
    )
    short_clip = _make_video(
        tmp_path / "short38.mp4",
        seconds=3.8,
        color="green",
    )
    job_path = _job_fixture(tmp_path, video, duration_sec=6.0)

    result = apply_broll_project(
        output_dir=tmp_path / "exact out",
        job_state_path=job_path,
        placements=[
            BrollPlacement(
                asset_id="clip38",
                local_path=str(short_clip),
                kind="video",
                start_sec=0.5,
                end_sec=4.5,
                motion="static",
                fit_mode="cover",
                source_url="https://example.test/dup",
            ),
            BrollPlacement(
                asset_id="clip38b",
                local_path=str(short_clip),
                kind="video",
                start_sec=4.6,
                end_sec=5.6,
                motion="static",
                fit_mode="cover",
                source_url="https://example.test/dup",
            ),
        ],
    )

    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    first = manifest.assets[0]
    assert first.path.endswith(".mkv")
    assert "crop" not in first.meta
    prepared = probe_media(first.path)
    # Prepared .mkv carries the +0.12 s safety margin over the
    # exact 4.0 s slot (manifest end stays exact).
    assert abs(float(prepared.duration_sec) - 4.0) < 0.25
    assert (prepared.width, prepared.height) == (WIDTH, HEIGHT)
    assert any(
        warning.startswith("broll_duplicate_source_detected:") for warning in result.warnings
    )

    root = ET.parse(result.kdenlive_path).getroot()
    services = []
    for item in root.findall(".//playlist/entry/filter"):
        prop = item.find("property[@name='mlt_service']")
        services.append(prop.text if prop is not None else "")
    assert "avfilter.crop" not in services


def test_cleanup_unused_broll_pool(tmp_path: Path) -> None:
    output = tmp_path / "pool out"
    pool = output / "broll_pool"
    pool.mkdir(parents=True)
    (pool / "used.mp4").write_bytes(b"used")
    (pool / "unused.mp4").write_bytes(b"unused")
    (pool / "broll_catalog.json").write_text("{}", encoding="utf-8")
    manifest = StageManifest(
        stage="broll",
        base_video="/tmp/source.mp4",
        assets=[
            AssetEntry(
                asset_id="used",
                stage="broll",
                kind="video",
                path=str((pool / "used.mp4").resolve()),
                start_sec=0.0,
                end_sec=1.0,
                duration_sec=1.0,
            )
        ],
        created_at_utc="2026-12-10T00:00:00Z",
    )
    manifests_dir = output / "manifests"
    manifests_dir.mkdir()
    write_json_atomic(manifests_dir / "broll.json", manifest)

    result = cleanup_unused_broll_pool(output)

    assert result["removed"] == ["unused.mp4"]
    assert (pool / "used.mp4").is_file()
    assert (pool / "broll_catalog.json").is_file()
    assert not (pool / "unused.mp4").exists()

    with pytest.raises(FileNotFoundError, match="broll_manifest_missing"):
        cleanup_unused_broll_pool(tmp_path / "no manifest out")


@pytest.mark.integration
def test_new_motions_diagonal_and_slide_melt(tmp_path: Path) -> None:
    video = _make_video(
        tmp_path / "base.mp4",
        seconds=6.5,
        color="blue",
    )
    green = _make_small_png(tmp_path / "green.png", (30, 220, 30))
    job_path = _job_fixture(tmp_path, video, duration_sec=6.0)

    result = apply_broll_project(
        output_dir=tmp_path / "motions out",
        job_state_path=job_path,
        placements=[
            BrollPlacement(
                asset_id="diag1",
                local_path=str(green),
                kind="image",
                start_sec=0.5,
                end_sec=2.5,
                motion="diagonal_kb",
            ),
            BrollPlacement(
                asset_id="slide1",
                local_path=str(green),
                kind="image",
                start_sec=3.0,
                end_sec=5.0,
                motion="slide_in_right",
            ),
        ],
    )
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    slide_frames = manifest.assets[1].meta["transform_keyframes"]
    assert slide_frames[0]["opacity"] == 0.0
    assert slide_frames[1]["x"] == 0

    if find_melt() is None:
        return
    rendered = render_broll_kdenlive(
        Path(result.kdenlive_path),
        tmp_path / "motions.mp4",
        mode="preview",
        use_nvenc=False,
    )
    diag_frame = _extract_rgb(Path(rendered.output_path), 1.5, tmp_path=tmp_path)
    center = diag_frame[HEIGHT // 2, WIDTH // 2].astype(int)
    assert center[1] > center[0] + 40
    slide_frame = _extract_rgb(Path(rendered.output_path), 4.5, tmp_path=tmp_path)
    center = slide_frame[HEIGHT // 2, WIDTH // 2].astype(int)
    assert center[1] > center[0] + 40


def test_parallel_prepare_order_duration_and_failure(
    tmp_path: Path,
) -> None:
    from vf_core.ffmpeg import CoreMediaError

    base_video = _make_video(
        tmp_path / "base.mp4",
        seconds=8.0,
        color="blue",
    )
    job_path = _job_fixture(tmp_path, base_video, duration_sec=6.0)
    clips = [
        _make_video(
            tmp_path / f"clip{index}.mp4",
            seconds=2.0,
            color=color,
        )
        for index, color in enumerate(("red", "green", "yellow", "magenta"))
    ]

    def _placement(index: int, clip: Path) -> BrollPlacement:
        start = 0.2 + index * 1.1
        return BrollPlacement(
            asset_id=f"par_{index}",
            local_path=str(clip),
            kind="video",
            start_sec=start,
            end_sec=start + 0.9,
            motion="static",
            fit_mode="cover",
        )

    result = apply_broll_project(
        output_dir=tmp_path / "parallel out",
        job_state_path=job_path,
        placements=[_placement(i, clip) for i, clip in enumerate(clips)],
    )

    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    assert [asset.asset_id for asset in manifest.assets] == [
        "par_0",
        "par_1",
        "par_2",
        "par_3",
    ]
    for asset in manifest.assets:
        assert asset.path.endswith(".mkv")
        assert Path(asset.path).is_file()
        prepared = probe_media(asset.path)
        assert abs(float(prepared.duration_sec) - 0.9) < 0.15
        assert (prepared.width, prepared.height) == (WIDTH, HEIGHT)
    report = validate_kdenlive_file(Path(result.kdenlive_path))
    assert report["ok"] is True
    assert not list((tmp_path / "parallel out").rglob("*.tmp.*"))

    broken = tmp_path / "broken.mp4"
    broken.write_bytes(b"not a real video")
    mixed_clips = [clips[0], broken, clips[2], clips[3]]
    fail_output = tmp_path / "parallel fail out"
    with pytest.raises((CoreMediaError, ValueError, OSError)):
        apply_broll_project(
            output_dir=fail_output,
            job_state_path=job_path,
            placements=[_placement(i, clip) for i, clip in enumerate(mixed_clips)],
        )
    assert not list(fail_output.rglob("*.tmp.*"))
    assert not (fail_output / "manifests" / "broll.json").exists()
    read_json_model(job_path, JobState)


def test_slot_anchor_word_preroll_and_covered() -> None:
    from vf_broll.slot_selector import suggest_broll_slots

    words = [
        ("hoje", 8.0, 8.4),
        ("eu", 8.4, 8.6),
        ("joguei", 8.6, 9.0),
        ("xadrez", 10.0, 10.5),
        ("com", 10.5, 10.7),
        ("meu", 10.7, 11.0),
        ("irmao", 11.0, 11.5),
    ]
    sentence = EditedSentence(
        id=0,
        edited_start_sec=8.0,
        edited_end_sec=11.5,
        source_start_sec=8.0,
        source_end_sec=11.5,
        text=" ".join(word for word, _s, _e in words),
        words=[
            EditedWord(
                word=word,
                edited_start_sec=start,
                edited_end_sec=end,
                source_start_sec=start,
                source_end_sec=end,
            )
            for word, start, end in words
        ],
    )
    transcript = EditedTranscript(
        source_video="/tmp/source.mp4",
        width=WIDTH,
        height=HEIGHT,
        fps_num=FPS,
        fps_den=1,
        edited_duration_sec=12.0,
        sentences=[sentence],
    )
    slots = suggest_broll_slots(
        transcript,
        pair_video_and_image=False,
        skip_initial_sec=0.0,
    )
    assert len(slots) == 1
    slot = slots[0]
    assert slot.anchor_word == "xadrez"
    assert slot.anchor_word_sec == pytest.approx(10.0)
    # Default anchor lead is 0.5 s (maximum 1.0 s): 10.0 - 0.5.
    assert slot.start_sec == pytest.approx(9.5)
    assert slot.anchor_lead_sec == pytest.approx(0.5)
    assert slot.end_sec >= 11.5
    assert slot.covered_text == "xadrez com meu irmao"


def _catalog_fixture(
    tmp_path: Path,
    output: Path,
) -> tuple[Path, Path]:
    pool = output / "broll_pool"
    pool.mkdir(parents=True, exist_ok=True)
    clip_a = _make_video(pool / "clip_a.mp4", seconds=3.0, color="red")
    clip_b = _make_video(pool / "clip_b.mp4", seconds=3.0, color="green")
    catalog = {
        "cand-1": {
            "local_path": str(clip_a),
            "kind": "video",
            "title": "Clipe um",
            "creator": "Ada Lovelace",
            "license": "CC-BY",
            "license_version": "4.0",
            "source_url": "https://example.test/um",
            "provider": "pixabay",
            "query": "xadrez jogo",
            "width": WIDTH,
            "height": HEIGHT,
            "duration_sec": 3.0,
        },
        "cand-2": {
            "local_path": str(clip_b),
            "kind": "video",
            "title": "Clipe dois",
            "creator": "Grace Hopper",
            "license": "CC-BY",
            "license_version": "4.0",
            "source_url": "https://example.test/dois",
            "provider": "pexels",
            "query": "xadrez jogo",
            "width": WIDTH,
            "height": HEIGHT,
            "duration_sec": 3.0,
        },
    }
    (output / "broll_catalog.json").write_text(json.dumps(catalog), encoding="utf-8")
    return clip_a, clip_b


def test_apply_candidate_id_pure_propagates_credits(
    tmp_path: Path,
) -> None:
    base_video = _make_video(
        tmp_path / "base.mp4",
        seconds=6.5,
        color="blue",
    )
    job_path = _job_fixture(tmp_path, base_video, duration_sec=6.0)
    output = tmp_path / "candidate out"
    _catalog_fixture(tmp_path, output)

    result = apply_broll_project(
        output_dir=output,
        job_state_path=job_path,
        placements=[
            {
                "candidate_id": "cand-1",
                "kind": "video",
                "start_sec": 0.5,
                "end_sec": 2.0,
            }
        ],
    )
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    assert len(manifest.assets) == 1
    asset = manifest.assets[0]
    assert asset.asset_id == "cand-1"
    assert asset.path.endswith(".mkv")
    assert asset.creator == "Ada Lovelace"
    assert asset.license == "CC-BY"
    assert asset.license_version == "4.0"
    assert asset.source_url == "https://example.test/um"
    assert asset.provider == "pixabay"
    assert asset.license != "unknown"
    review_text = Path(result.review_html_path).read_text(encoding="utf-8")
    assert 'class="alternative-picker"' in review_text
    assert "cand-2" in review_text


def test_apply_overrides_candidate_swap(tmp_path: Path) -> None:
    base_video = _make_video(
        tmp_path / "base.mp4",
        seconds=6.5,
        color="blue",
    )
    job_path = _job_fixture(tmp_path, base_video, duration_sec=6.0)
    output = tmp_path / "swap out"
    _catalog_fixture(tmp_path, output)
    overrides = tmp_path / "review_overrides.json"
    overrides.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "items": [
                    {
                        "asset_id": "clip",
                        "slot_index": 0,
                        "start_sec": 0.5,
                        "end_sec": 2.0,
                        "approved": True,
                        "motion": "static",
                        "candidate_id": "cand-2",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    result = apply_broll_project(
        output_dir=output,
        job_state_path=job_path,
        placements=[
            {
                "asset_id": "clip",
                "candidate_id": "cand-1",
                "kind": "video",
                "start_sec": 0.5,
                "end_sec": 2.0,
                "motion": "static",
                "fit_mode": "cover",
            }
        ],
        overrides_path=overrides,
    )
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    asset = manifest.assets[0]
    assert asset.creator == "Grace Hopper"
    assert asset.provider == "pexels"
    assert asset.source_url == "https://example.test/dois"
    assert asset.path.endswith(".mkv")


def test_slide_in_zero_fade_from_black(tmp_path: Path) -> None:
    video = _make_video(
        tmp_path / "base.mp4",
        seconds=6.5,
        color="blue",
    )
    clip = _make_video(
        tmp_path / "slide.mp4",
        seconds=4.0,
        color="red",
    )
    job_path = _job_fixture(tmp_path, video, duration_sec=6.0)
    result = apply_broll_project(
        output_dir=tmp_path / "slide out",
        job_state_path=job_path,
        placements=[
            BrollPlacement(
                asset_id="slide1",
                local_path=str(clip),
                kind="video",
                start_sec=0.5,
                end_sec=3.5,
                motion="slide_in_right",
                fit_mode="cover",
                fade_in_sec=0.5,
                fade_out_sec=0.5,
            )
        ],
    )
    document = Path(result.kdenlive_path).read_text(encoding="utf-8")
    assert "fade_from_black" not in document
    assert "fade_to_black" in document
    assert "qtblend" in document


def test_apply_broll_review_overrides_one_step(
    tmp_path: Path,
) -> None:
    from vf_broll.pipeline import apply_broll_review_overrides

    base_video = _make_video(
        tmp_path / "base.mp4",
        seconds=6.5,
        color="blue",
    )
    job_path = _job_fixture(tmp_path, base_video, duration_sec=6.0)
    output = tmp_path / "review step out"
    _catalog_fixture(tmp_path, output)
    first = apply_broll_project(
        output_dir=output,
        job_state_path=job_path,
        placements=[
            {
                "candidate_id": "cand-1",
                "kind": "video",
                "start_sec": 0.5,
                "end_sec": 2.0,
            }
        ],
    )
    overrides = tmp_path / "review_overrides.json"
    overrides.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "items": [
                    {
                        "asset_id": "cand-1",
                        "slot_index": 0,
                        "start_sec": 0.5,
                        "end_sec": 2.0,
                        "approved": True,
                        "motion": "static",
                        "candidate_id": "cand-2",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    outcome = apply_broll_review_overrides(Path(first.job_state_path), overrides, output)
    assert outcome["ok"] is True
    assert outcome["validation_ok"] is True
    assert outcome["applied_count"] == 1
    assert Path(outcome["kdenlive_path"]).is_file()
    assert Path(outcome["credits_path"]).is_file()
    assert Path(outcome["dashboard_path"]).is_file()
    manifest = read_json_model(Path(first.manifest_path), StageManifest)
    assert manifest.assets[0].creator == "Grace Hopper"
    credits = Path(outcome["credits_path"]).read_text(encoding="utf-8")
    assert "Grace Hopper" in credits


def test_apply_broll_review_marks_stale_and_refreshes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_broll import pipeline as broll_pipeline
    from vf_broll.pipeline import apply_broll_review_overrides

    base_video = _make_video(
        tmp_path / "base.mp4",
        seconds=6.5,
        color="blue",
    )
    job_path = _job_fixture(
        tmp_path,
        base_video,
        duration_sec=6.0,
        with_captions=True,
    )
    output = tmp_path / "review stale out"
    _catalog_fixture(tmp_path, output)
    first = apply_broll_project(
        output_dir=output,
        job_state_path=job_path,
        placements=[
            {
                "candidate_id": "cand-1",
                "kind": "video",
                "start_sec": 0.5,
                "end_sec": 2.0,
                "transition": "cut",
            }
        ],
    )
    manifest = read_json_model(Path(first.manifest_path), StageManifest)
    assert manifest.assets[0].meta["transition"] == "cut"

    audio_manifest = StageManifest(
        stage="audio",
        base_video=str(base_video.resolve()),
        assets=[],
        created_at_utc=datetime.now(UTC).isoformat(),
    )
    audio_path = Path(first.job_state_path).parent / "manifests" / "audio.json"
    write_json_atomic(audio_path, audio_manifest)
    job = read_json_model(Path(first.job_state_path), JobState)
    job = job.model_copy(
        update={
            "manifests": {
                **(job.manifests or {}),
                "audio": str(audio_path),
            }
        }
    )
    write_json_atomic(Path(first.job_state_path), job)

    seen_stale: list[list[str]] = []

    def fake_refresh(path: Path) -> dict:
        current = read_json_model(Path(path), JobState)
        seen_stale.append(list(current.stale_stages or []))
        return {
            "ok": True,
            "refreshed": list(current.stale_stages or []),
            "skipped": [],
            "remaining_stale": [],
        }

    monkeypatch.setattr(broll_pipeline, "refresh_downstream_stages", fake_refresh)
    overrides = tmp_path / "review_overrides.json"
    overrides.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "items": [
                    {
                        "asset_id": "cand-1",
                        "slot_index": 0,
                        "start_sec": 0.5,
                        "end_sec": 2.0,
                        "approved": True,
                        "motion": "static",
                        "candidate_id": "cand-2",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    outcome = apply_broll_review_overrides(Path(first.job_state_path), overrides, output)
    assert seen_stale == [["audio", "captions"]]
    assert outcome["downstream_refresh"]["refreshed"] == [
        "audio",
        "captions",
    ]
    # Review reapply preserves the persisted transition meta.
    manifest_after = read_json_model(Path(first.manifest_path), StageManifest)
    assert manifest_after.assets[0].meta.get("transition") == "cut"


def test_apply_records_query_provider_meta_and_guide(
    tmp_path: Path,
) -> None:
    video = _make_video(tmp_path / "base.mp4", seconds=2.5, color="blue")
    job_path = _job_fixture(tmp_path, video, duration_sec=2.0, cuts=1)
    image = _make_small_png(tmp_path / "typing.png", (40, 200, 40))
    result = apply_broll_project(
        output_dir=tmp_path / "meta out",
        job_state_path=job_path,
        placements=[
            {
                "asset_id": "broll_meta",
                "local_path": str(image),
                "kind": "image",
                "start_sec": 0.5,
                "end_sec": 1.5,
                "query": "typing keyboard",
                "provider": "wikimedia",
            }
        ],
    )
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    main = [a for a in manifest.assets if not a.asset_id.endswith("_bg")]
    assert main[0].meta.get("query") == "typing keyboard"
    assert main[0].meta.get("provider") == "wikimedia"
    for key in (
        "motion",
        "fit_mode",
        "candidate_id",
        "anchor_lead_sec",
    ):
        assert key in main[0].meta
        assert main[0].meta[key] is not None
    assert isinstance(main[0].meta["candidate_id"], str)
    root = ET.parse(result.kdenlive_path).getroot()
    guides_prop = root.find(".//property[@name='kdenlive:sequenceproperties.guides']")
    assert guides_prop is not None
    guide_comments = [
        str(item.get("comment") or "")
        for item in json.loads(guides_prop.text or "[]")
        if isinstance(item, dict)
    ]
    assert 'B-roll [wikimedia] "typing keyboard"' in guide_comments


def _anchor_transcript(video: Path) -> EditedTranscript:
    specs = [
        (0, "a inteligência artificial transforma tudo", 0.0, 4.0),
        (1, "outra frase qualquer aqui", 5.0, 8.0),
    ]
    sentences = []
    for sid, text, start, end in specs:
        tokens = text.split()
        step = (end - start) / len(tokens)
        sentences.append(
            EditedSentence(
                id=sid,
                edited_start_sec=start,
                edited_end_sec=end,
                source_start_sec=start,
                source_end_sec=end,
                text=text,
                words=[
                    EditedWord(
                        word=token,
                        edited_start_sec=start + i * step,
                        edited_end_sec=start + (i + 1) * step,
                        source_start_sec=start + i * step,
                        source_end_sec=start + (i + 1) * step,
                    )
                    for i, token in enumerate(tokens)
                ],
            )
        )
    return EditedTranscript(
        source_video=str(video.resolve()),
        fps_num=FPS,
        fps_den=1,
        width=WIDTH,
        height=HEIGHT,
        edited_duration_sec=8.0,
        sentences=sentences,
    )


def _anchor_job(tmp_path: Path, video: Path) -> Path:
    work = tmp_path / "anchorjob"
    work.mkdir(parents=True, exist_ok=True)
    base_path = work / "base_timeline.json"
    write_json_atomic(base_path, _base_timeline(video, duration_sec=8.0))
    transcript_path = work / "edited_transcript.json"
    write_json_atomic(transcript_path, _anchor_transcript(video))
    job = JobState(
        job_id="anchor-job",
        project_dir=str(work),
        source_video=str(video.resolve()),
        base_video="",
        base_timeline_path=str(base_path.resolve()),
        edited_transcript_path=str(transcript_path.resolve()),
        completed_stages=["cut"],
        manifests={},
    )
    job_path = work / "job_state.json"
    write_json_atomic(job_path, job)
    return job_path


def test_suggest_slots_skips_screen_recording(
    tmp_path: Path,
) -> None:
    from vf_core.scene_map import SceneMap, SceneSegment

    video = _make_video(tmp_path / "base.mp4", seconds=8.0, color="blue")
    transcript = _anchor_transcript(video)
    scene_map = SceneMap(
        source_video=str(video.resolve()),
        segments=[
            SceneSegment(
                start_sec=0.0,
                end_sec=4.5,
                is_screen_recording=True,
            ),
            SceneSegment(
                start_sec=4.5,
                end_sec=8.0,
                is_screen_recording=False,
            ),
        ],
    )
    slots = suggest_broll_slots(
        transcript,
        density_sec=4.0,
        scene_map=scene_map,
        avoid_screen_recording=True,
    )
    assert slots
    for slot in slots:
        assert not (slot.start_sec < 4.5 and slot.end_sec > 0.0)
    all_screen = SceneMap(
        source_video=str(video.resolve()),
        segments=[
            SceneSegment(
                start_sec=0.0,
                end_sec=8.0,
                is_screen_recording=True,
            )
        ],
    )
    assert (
        suggest_broll_slots(
            transcript,
            density_sec=4.0,
            scene_map=all_screen,
            avoid_screen_recording=True,
        )
        == []
    )


def test_apply_anchor_phrase_resolves_position(
    tmp_path: Path,
) -> None:
    video = _make_video(tmp_path / "base.mp4", seconds=8.0, color="blue")
    job_path = _anchor_job(tmp_path, video)
    image = _make_red_square_png(tmp_path / "img.png")
    result = apply_broll_project(
        output_dir=tmp_path / "out",
        placements=[
            BrollPlacement(
                local_path=str(image),
                kind="image",
                anchor_phrase="inteligência artificial",
                duration_sec=3.5,
            )
        ],
        job_state_path=job_path,
    )
    assert result.placement_count == 1
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    asset = manifest.assets[0]
    assert asset.meta["anchor_phrase"] == "inteligência artificial"
    assert abs(asset.start_sec - 0.5) < 1.0
    assert abs(asset.meta["anchor_resolved_sec"] - asset.start_sec) < 1.0
    assert asset.duration_sec == pytest.approx(3.5, abs=0.05)


def test_apply_anchor_phrase_not_found_fails_closed(
    tmp_path: Path,
) -> None:
    video = _make_video(tmp_path / "base.mp4", seconds=8.0, color="blue")
    job_path = _anchor_job(tmp_path, video)
    image = _make_red_square_png(tmp_path / "img.png")
    with pytest.raises(ValueError, match="broll_anchor_phrase_not_found"):
        apply_broll_project(
            output_dir=tmp_path / "out",
            placements=[
                BrollPlacement(
                    local_path=str(image),
                    kind="image",
                    anchor_phrase="frase que nao existe aqui",
                    duration_sec=3.0,
                )
            ],
            job_state_path=job_path,
        )


def test_apply_warns_over_screen_recording(
    tmp_path: Path,
) -> None:
    from vf_core.scene_map import SceneMap, SceneSegment

    video = _make_video(tmp_path / "base.mp4", seconds=8.0, color="blue")
    job_path = _anchor_job(tmp_path, video)
    job = read_json_model(job_path, JobState)
    scene_map = SceneMap(
        source_video=str(video.resolve()),
        segments=[
            SceneSegment(
                start_sec=0.0,
                end_sec=8.0,
                is_screen_recording=True,
            )
        ],
    )
    scene_path = tmp_path / "anchorjob" / "scene_map.json"
    write_json_atomic(scene_path, scene_map)
    job = job.model_copy(update={"scene_map_path": str(scene_path.resolve())})
    write_json_atomic(job_path, job)
    image = _make_red_square_png(tmp_path / "img.png")
    result = apply_broll_project(
        output_dir=tmp_path / "out",
        placements=[
            BrollPlacement(
                local_path=str(image),
                kind="image",
                anchor_phrase="inteligência artificial",
                duration_sec=2.0,
            )
        ],
        job_state_path=job_path,
    )
    assert "broll_over_screen_recording" in result.warnings


def test_anchor_phrase_duration_none_defaults_32(
    tmp_path: Path,
) -> None:
    video = _make_video(tmp_path / "base.mp4", seconds=8.0, color="blue")
    job_path = _anchor_job(tmp_path, video)
    image = _make_red_square_png(tmp_path / "img.png")
    result = apply_broll_project(
        output_dir=tmp_path / "out_none",
        placements=[
            BrollPlacement(
                local_path=str(image),
                kind="image",
                anchor_phrase="inteligência artificial",
            )
        ],
        job_state_path=job_path,
    )
    assert result.placement_count == 1
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    assert manifest.assets[0].duration_sec == pytest.approx(3.2, abs=0.05)


def test_apply_anchor_lead_default_custom_and_validation(
    tmp_path: Path,
) -> None:
    video = _make_video(tmp_path / "base.mp4", seconds=8.0, color="blue")
    job_path = _anchor_job(tmp_path, video)
    image = _make_red_square_png(tmp_path / "img.png")
    match_start = 2.4

    default_result = apply_broll_project(
        output_dir=tmp_path / "out_default",
        placements=[
            BrollPlacement(
                local_path=str(image),
                kind="image",
                anchor_phrase="transforma tudo",
                duration_sec=2.0,
            )
        ],
        job_state_path=job_path,
    )
    default_manifest = read_json_model(Path(default_result.manifest_path), StageManifest)
    default_asset = default_manifest.assets[0]
    assert default_asset.start_sec == pytest.approx(match_start - 0.5, abs=1e-6)
    assert default_asset.meta["anchor_lead_sec"] == pytest.approx(0.5)
    assert default_asset.meta["anchor_word_sec"] == pytest.approx(match_start)
    assert default_asset.meta["fit_mode"] is not None
    assert default_asset.meta["candidate_id"] == ""

    custom_result = apply_broll_project(
        output_dir=tmp_path / "out_custom",
        placements=[
            BrollPlacement(
                local_path=str(image),
                kind="image",
                anchor_phrase="transforma tudo",
                anchor_lead_sec=0.8,
                duration_sec=2.0,
            )
        ],
        job_state_path=job_path,
    )
    custom_manifest = read_json_model(Path(custom_result.manifest_path), StageManifest)
    custom_asset = custom_manifest.assets[0]
    assert custom_asset.start_sec == pytest.approx(match_start - 0.8, abs=1e-6)
    assert custom_asset.meta["anchor_lead_sec"] == pytest.approx(0.8)

    with pytest.raises(ValidationError):
        BrollPlacement(
            local_path=str(image),
            kind="image",
            start_sec=0.0,
            end_sec=1.0,
            anchor_lead_sec=1.1,
        )


def test_apply_adjusts_anchor_word_lead_and_warns_on_collision(
    tmp_path: Path,
) -> None:
    video = _make_video(tmp_path / "base.mp4", seconds=8.0, color="blue")
    job_path = _anchor_job(tmp_path, video)
    first = _make_red_square_png(tmp_path / "first.png")
    second = _make_small_png(tmp_path / "second.png", (20, 180, 40))

    adjusted = apply_broll_project(
        output_dir=tmp_path / "out_adjusted",
        placements=[
            BrollPlacement(
                asset_id="far",
                local_path=str(first),
                kind="image",
                start_sec=1.0,
                end_sec=3.0,
                anchor_word="transforma",
                anchor_word_sec=5.0,
            )
        ],
        job_state_path=job_path,
    )
    adjusted_manifest = read_json_model(Path(adjusted.manifest_path), StageManifest)
    far_asset = adjusted_manifest.assets[0]
    assert far_asset.start_sec == pytest.approx(4.5)
    assert far_asset.end_sec == pytest.approx(6.5)
    assert far_asset.meta["anchor_lead_sec"] == pytest.approx(0.5)

    collided = apply_broll_project(
        output_dir=tmp_path / "out_collided",
        placements=[
            BrollPlacement(
                asset_id="far",
                local_path=str(first),
                kind="image",
                start_sec=1.0,
                end_sec=3.0,
                anchor_word="transforma",
                anchor_word_sec=5.0,
            ),
            BrollPlacement(
                asset_id="blocker",
                local_path=str(second),
                kind="image",
                start_sec=5.0,
                end_sec=7.0,
            ),
        ],
        job_state_path=job_path,
    )
    assert "broll_anchor_lead_exceeded:far" in collided.warnings
    collided_manifest = read_json_model(Path(collided.manifest_path), StageManifest)
    by_id = {asset.asset_id: asset for asset in collided_manifest.assets}
    assert by_id["far"].start_sec == pytest.approx(1.0)
    assert by_id["far"].end_sec == pytest.approx(3.0)
    assert float(by_id["far"].meta["anchor_lead_sec"]) > 1.0


def test_suggest_slots_screen_warnings_out(
    tmp_path: Path,
) -> None:
    from vf_core.scene_map import SceneMap, SceneSegment

    video = _make_video(tmp_path / "base.mp4", seconds=8.0, color="blue")
    transcript = _anchor_transcript(video)
    scene_map = SceneMap(
        source_video=str(video.resolve()),
        segments=[
            SceneSegment(
                start_sec=0.0,
                end_sec=4.5,
                is_screen_recording=True,
            ),
            SceneSegment(
                start_sec=4.5,
                end_sec=8.0,
                is_screen_recording=False,
            ),
        ],
    )
    warnings: list[str] = []
    slots = suggest_broll_slots(
        transcript,
        density_sec=4.0,
        scene_map=scene_map,
        avoid_screen_recording=True,
        warnings_out=warnings,
    )
    assert slots
    assert "broll_skipped_screen_recording_windows" in warnings


def test_suggest_slots_coverage_modes(tmp_path: Path) -> None:
    from vf_broll.slot_selector import _GENERIC_BANNED_QUERIES

    video = _make_video(tmp_path / "base.mp4", seconds=8.0, color="blue")
    transcript = _anchor_transcript(video)
    dense = suggest_broll_slots(
        transcript,
        coverage_mode="dense",
        slots_per_45s=3,
        min_slot_duration_sec=4.0,
        max_slot_duration_sec=8.0,
    )
    assert dense
    for slot in dense:
        duration = slot.end_sec - slot.start_sec
        assert 3.9 <= duration <= 8.1
    full = suggest_broll_slots(
        transcript,
        coverage_mode="full_cover",
        min_slot_duration_sec=4.0,
        max_slot_duration_sec=8.0,
    )
    assert full
    assert full[0].start_sec == 0.0
    assert full[-1].end_sec == pytest.approx(8.0)
    for previous, current in zip(full, full[1:], strict=False):
        assert current.start_sec == pytest.approx(previous.end_sec)
    assert suggest_broll_slots(transcript, coverage_mode="off") == []
    for slot in suggest_broll_slots(transcript):
        for query in slot.suggested_queries:
            assert len(query.split()) >= 2
            assert query.casefold() not in _GENERIC_BANNED_QUERIES


def test_cleanup_broll_preserves_short_referenced_media(
    tmp_path: Path,
) -> None:
    output = tmp_path / "pool out"
    pool = output / "broll_pool"
    pool.mkdir(parents=True)
    (pool / "shared.mp4").write_bytes(b"shared")
    (pool / "orphan.mp4").write_bytes(b"orphan")
    (pool / "broll_catalog.json").write_text("{}", encoding="utf-8")
    manifest = StageManifest(
        stage="broll",
        base_video="/tmp/source.mp4",
        assets=[
            AssetEntry(
                asset_id="main_clip",
                stage="broll",
                kind="video",
                path=str((pool / "shared.mp4").resolve()),
                start_sec=0.0,
                end_sec=1.0,
                duration_sec=1.0,
            )
        ],
        created_at_utc="2026-12-12T00:00:00Z",
    )
    manifests_dir = output / "manifests"
    manifests_dir.mkdir()
    write_json_atomic(manifests_dir / "broll.json", manifest)
    short_dir = output / "short_02"
    short_dir.mkdir()
    (short_dir / "short_02.kdenlive").write_text(
        '<property name="resource">../broll_pool/shared.mp4</property>',
        encoding="utf-8",
    )
    result = cleanup_unused_broll_pool(output)
    assert (pool / "shared.mp4").is_file()
    assert result["removed"] == ["orphan.mp4"]
    assert result["freed_bytes"] == len(b"orphan")
    assert result["kept_referenced_count"] == 1


def test_apply_blocks_ai_generated_candidate(tmp_path: Path) -> None:
    video = _make_video(tmp_path / "base.mp4", seconds=8.0, color="blue")
    job_path = _anchor_job(tmp_path, video)
    image = _make_small_png(tmp_path / "ai.png", (10, 200, 10))
    with pytest.raises(ValueError, match="broll_ai_generated_blocked"):
        apply_broll_project(
            output_dir=tmp_path / "out_ai",
            placements=[
                BrollPlacement(
                    local_path=str(image),
                    kind="image",
                    start_sec=1.0,
                    end_sec=3.0,
                    title="AI generated futuristic city",
                )
            ],
            job_state_path=job_path,
            allow_ai_generated=False,
        )


def test_paired_slots_diversify_anchors(tmp_path: Path) -> None:
    video = _make_video(tmp_path / "base.mp4", seconds=8.0, color="blue")
    specs = [
        (0, "cidade grande outra coisa qualquer", 0.0, 10.0),
        (1, "praia bonita ondas do mar azul", 12.0, 22.0),
        (2, "montanha alta neve no topo", 24.0, 34.0),
        (3, "carro vermelho estrada longa", 36.0, 46.0),
    ]
    sentences = []
    for sid, text, start, end in specs:
        tokens = text.split()
        step = (end - start) / len(tokens)
        sentences.append(
            EditedSentence(
                id=sid,
                edited_start_sec=start,
                edited_end_sec=end,
                source_start_sec=start,
                source_end_sec=end,
                text=text,
                words=[
                    EditedWord(
                        word=token,
                        edited_start_sec=start + i * step,
                        edited_end_sec=start + (i + 1) * step,
                        source_start_sec=start + i * step,
                        source_end_sec=start + (i + 1) * step,
                    )
                    for i, token in enumerate(tokens)
                ],
            )
        )
    transcript = EditedTranscript(
        source_video=str(video.resolve()),
        width=WIDTH,
        height=HEIGHT,
        fps_num=FPS,
        fps_den=1,
        edited_duration_sec=46.0,
        sentences=sentences,
    )
    slots = suggest_broll_slots(transcript, density_sec=45.0)
    assert len(slots) >= 2
    first_pair = slots[:2]
    assert first_pair[0].anchor_word != first_pair[1].anchor_word


def test_full_cover_dark_channel_zero_gaps(tmp_path: Path) -> None:
    from vf_core.validator import validate_final_project

    base_video = _make_video(tmp_path / "dark_base.mp4", seconds=20.0, color="blue")
    job_path = _job_fixture(tmp_path, base_video, duration_sec=20.0)
    job = read_json_model(job_path, JobState).model_copy(
        update={"hide_v1": True, "channel_profile": "dark_channel"}
    )
    write_json_atomic(job_path, job)
    placements: list[dict[str, object]] = []
    for index in range(10):
        start = index * 2.0 + (0.05 if index else 0.0)
        end = (index + 1) * 2.0
        if index % 2 == 0:
            media = _make_video(
                tmp_path / f"dark_clip{index}.mp4",
                seconds=2.0,
                color="green",
            )
            kind = "video"
        else:
            media = _make_small_png(tmp_path / f"dark_img{index}.png", (255, 0, 0))
            kind = "image"
        placements.append(
            {
                "candidate_id": f"dark-{index}",
                "kind": kind,
                "local_path": str(media),
                "start_sec": start,
                "end_sec": end,
            }
        )
    output = tmp_path / "dark_out"

    result = apply_broll_project(
        output_dir=output,
        placements=placements,
        job_state_path=job_path,
        full_cover=True,
    )

    report = validate_final_project(
        Path(result.kdenlive_path),
        Path(result.job_state_path),
        write_reports=False,
    )
    assert report["ok"] is True, report["errors"]
    assert report["editorial_checks"]["dark_channel_black_gaps"] == 0
    assert report["editorial_checks"]["dark_channel_coverage_pct"] >= 99.9
    raw = Path(result.kdenlive_path).read_text(encoding="utf-8")
    assert "<blank" not in raw


def test_apply_broll_preserves_short_kdenlive_name(
    tmp_path: Path,
) -> None:
    base_video = _make_video(tmp_path / "short_base.mp4", seconds=6.5, color="blue")
    input_job_path = _job_fixture(tmp_path, base_video, duration_sec=6.0)
    output = tmp_path / "short_proj"
    state_dir = output / "_dados" / "state"
    state_dir.mkdir(parents=True)
    source_job = read_json_model(input_job_path, JobState)
    short_kdenlive = output / "short_01.kdenlive"
    short_kdenlive.write_text("<mlt/>", encoding="utf-8")
    job = source_job.model_copy(
        update={
            "project_dir": str(output),
            "layout_version": 2,
            "kdenlive_path": str(short_kdenlive.resolve()),
        }
    )
    job_path = state_dir / "short_01_job_state.json"
    write_json_atomic(job_path, job)
    clip = _make_video(tmp_path / "short_clip.mp4", seconds=2.0, color="green")

    result = apply_broll_project(
        output_dir=output,
        placements=[
            {
                "candidate_id": "short-clip",
                "kind": "video",
                "local_path": str(clip),
                "start_sec": 0.5,
                "end_sec": 2.0,
            }
        ],
        job_state_path=job_path,
    )

    assert Path(result.kdenlive_path) == short_kdenlive.resolve()
    assert not list(output.glob("*_final.kdenlive"))
    assert not (output / "short_01_job_state.json").exists()
    assert not (output / "job_state.json").exists()
    assert Path(result.job_state_path) == job_path.resolve()


def test_cleanup_unused_broll_in_dados_layout(
    tmp_path: Path,
) -> None:
    output = tmp_path / "proj"
    manifests_dir = output / "_dados" / "manifests"
    assets_dir = output / "_dados" / "assets" / "broll"
    manifests_dir.mkdir(parents=True)
    assets_dir.mkdir(parents=True)
    used = assets_dir / "used.mp4"
    used.write_bytes(b"used")
    unused = assets_dir / "unused.mp4"
    unused.write_bytes(b"unused!")
    catalog = assets_dir / "broll_catalog.json"
    catalog.write_text("{}", encoding="utf-8")
    (manifests_dir / "broll.json").write_text(
        json.dumps({"assets": [{"path": str(used), "asset_id": "used-1"}]}),
        encoding="utf-8",
    )

    result = cleanup_unused_broll_pool(output)

    assert result["ok"] is True
    assert used.is_file()
    assert catalog.is_file()
    assert not unused.exists()


def test_prepare_video_clip_zeroes_rotation(tmp_path: Path) -> None:
    import struct as _struct

    from vf_broll.pipeline import _prepare_video_clip

    source = _make_video(tmp_path / "rodado.mp4", seconds=2.0, color="blue")
    payload = bytearray(source.read_bytes())
    tkhd_at = payload.find(b"tkhd")
    assert tkhd_at > 0
    version = payload[tkhd_at + 4]
    matrix_at = (tkhd_at - 4) + (56 if version == 1 else 48)
    payload[matrix_at : matrix_at + 36] = _struct.pack(
        ">9i",
        0,
        0x00010000,
        0,
        -0x00010000,
        0,
        0,
        0,
        0,
        0x40000000,
    )
    source.write_bytes(bytes(payload))
    probe = probe_media(source)
    assert probe.rotation in (90, 270)

    dest = tmp_path / "assets" / "broll" / "clip.mkv"
    profile = KdenliveProfile(width=WIDTH, height=HEIGHT, fps_num=FPS, fps_den=1)
    _prepare_video_clip(
        source,
        dest,
        source_in_sec=0.0,
        duration_sec=2.0,
        probe=probe,
        profile=profile,
    )
    prepared = probe_media(dest)
    assert prepared.rotation == 0
    assert (prepared.width, prepared.height) == (WIDTH, HEIGHT)


def test_prepared_video_cache_hit_and_disable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_broll import pipeline as broll_pipeline

    shared_cache = tmp_path / "shared_cache"
    monkeypatch.setenv("VF_STUDIO_CACHE_DIR", str(shared_cache))
    monkeypatch.delenv("VF_STUDIO_MEDIA_POOL_DIR", raising=False)
    monkeypatch.delenv("VF_STUDIO_DISABLE_SHARED_CACHE", raising=False)
    base = _make_video(tmp_path / "cache_base.mp4", seconds=6.0, color="blue")
    job_path = _job_fixture(tmp_path, base, duration_sec=6.0)
    clip = _make_video(tmp_path / "cache_clip.mp4", seconds=2.0, color="green")
    placements = [
        BrollPlacement(
            asset_id="cached_clip",
            local_path=str(clip),
            kind="video",
            start_sec=0.5,
            end_sec=2.0,
            motion="static",
            fit_mode="cover",
        )
    ]
    prepare_stages = {
        "broll_prepare_video_clip",
        "broll_prepare_blur_bg_video",
        "broll_prepare_custom_fg_video",
    }
    prepare_calls: list[str] = []
    original_run = broll_pipeline.run_ffmpeg_safe

    def counting_run(argv, **kwargs):
        stage = str(kwargs.get("stage") or "")
        if stage in prepare_stages:
            prepare_calls.append(stage)
        return original_run(argv, **kwargs)

    monkeypatch.setattr(broll_pipeline, "run_ffmpeg_safe", counting_run)
    first = apply_broll_project(
        output_dir=tmp_path / "cache_out_1",
        job_state_path=job_path,
        placements=placements,
    )
    assert first.kdenlive_path
    assert prepare_calls == ["broll_prepare_video_clip"]
    cache_dir = shared_cache / "prepared_broll"
    cache_files = list(cache_dir.glob("*.mkv"))
    assert len(cache_files) == 1

    second = apply_broll_project(
        output_dir=tmp_path / "cache_out_2",
        job_state_path=job_path,
        placements=placements,
    )
    assert second.kdenlive_path
    assert prepare_calls == ["broll_prepare_video_clip"]
    first_manifest = read_json_model(Path(first.manifest_path), StageManifest)
    second_manifest = read_json_model(Path(second.manifest_path), StageManifest)
    first_video = next(
        asset for asset in first_manifest.assets if asset.kind == "video"
    )
    second_video = next(
        asset for asset in second_manifest.assets if asset.kind == "video"
    )
    assert Path(first_video.path).is_file()
    assert Path(second_video.path).is_file()
    assert Path(first_video.path).stat().st_ino == Path(second_video.path).stat().st_ino

    monkeypatch.setenv("VF_STUDIO_DISABLE_SHARED_CACHE", "1")
    third = apply_broll_project(
        output_dir=tmp_path / "cache_out_3",
        job_state_path=job_path,
        placements=placements,
    )
    assert third.kdenlive_path
    assert prepare_calls == [
        "broll_prepare_video_clip",
        "broll_prepare_video_clip",
    ]
    assert set(cache_dir.glob("*.mkv")) == set(cache_files)


def test_apply_anchor_word_inside_placement_window(
    tmp_path: Path,
) -> None:
    import re as _re

    from vf_broll.slot_selector import _pick_anchor_word

    video = _make_video(tmp_path / "base.mp4", seconds=8.0, color="blue")
    job_path = _anchor_job(tmp_path, video)
    transcript = _anchor_transcript(video)
    sentence = transcript.sentences[0]
    overall = _pick_anchor_word(sentence)
    windowed = _pick_anchor_word(sentence, window=(2.0, 4.0))
    assert overall is not None and windowed is not None

    image = _make_small_png(tmp_path / "img.png", (10, 200, 10))
    result = apply_broll_project(
        output_dir=tmp_path / "anchor out",
        job_state_path=job_path,
        placements=[
            BrollPlacement(
                asset_id="anchor_img",
                local_path=str(image),
                kind="image",
                start_sec=2.0,
                end_sec=4.0,
                motion="static",
            )
        ],
    )
    review = Path(result.review_html_path).read_text(encoding="utf-8")
    marked = _re.search(r"<mark[^>]*>([^<]+)</mark>", review)
    assert marked is not None
    assert marked.group(1) == windowed.word
    assert marked.group(1) != overall.word
    assert 2.0 <= float(windowed.edited_start_sec) or (
        windowed.edited_start_sec < 4.0 and windowed.edited_end_sec > 2.0
    )


def test_apply_manual_anchor_lead_and_applied_video_paths(
    tmp_path: Path,
) -> None:
    video = _make_video(tmp_path / "base.mp4", seconds=8.0, color="blue")
    job_path = _anchor_job(tmp_path, video)
    image = _make_small_png(tmp_path / "manual.png", (10, 200, 10))
    result = apply_broll_project(
        output_dir=tmp_path / "manual_out",
        job_state_path=job_path,
        placements=[
            BrollPlacement(
                asset_id="manual_speech",
                local_path=str(image),
                kind="image",
                start_sec=1.0,
                end_sec=3.0,
            )
        ],
    )
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    speech_asset = manifest.assets[0]
    assert speech_asset.meta["anchor_word"]
    assert float(speech_asset.meta["anchor_lead_sec"]) <= 1.0

    silent_result = apply_broll_project(
        output_dir=tmp_path / "silent_out",
        job_state_path=job_path,
        placements=[
            BrollPlacement(
                asset_id="manual_silent",
                local_path=str(image),
                kind="image",
                start_sec=4.15,
                end_sec=4.85,
            )
        ],
    )
    silent_manifest = read_json_model(Path(silent_result.manifest_path), StageManifest)
    silent_asset = silent_manifest.assets[0]
    assert silent_asset.meta["anchor_word"] == ""
    assert float(silent_asset.meta["anchor_lead_sec"]) == 0.0

    clip = _make_video(tmp_path / "clip.mp4", seconds=2.0, color="green")
    video_result = apply_broll_project(
        output_dir=tmp_path / "video_out",
        job_state_path=job_path,
        placements=[
            BrollPlacement(
                asset_id="manual_video",
                local_path=str(clip),
                kind="video",
                start_sec=0.5,
                end_sec=2.0,
                motion="static",
            )
        ],
    )
    video_manifest = read_json_model(Path(video_result.manifest_path), StageManifest)
    applied = video_manifest.meta["applied_video_paths"]
    assert applied
    assert video_result.applied_video_paths == applied
    for raw in applied:
        path = Path(raw)
        assert path.is_absolute()
        assert path.is_file()
    main_video = [asset for asset in video_manifest.assets if asset.kind == "video"]
    assert str(Path(main_video[0].path).resolve()) in applied


def test_apply_duplicate_source_warning_and_reject(
    tmp_path: Path,
) -> None:
    video = _make_video(tmp_path / "base.mp4", seconds=8.0, color="blue")
    job_path = _anchor_job(tmp_path, video)
    image = _make_small_png(tmp_path / "dup.png", (200, 20, 20))
    placements = [
        BrollPlacement(
            asset_id="dup_a",
            local_path=str(image),
            kind="image",
            start_sec=0.5,
            end_sec=1.5,
        ),
        BrollPlacement(
            asset_id="dup_b",
            local_path=str(image),
            kind="image",
            start_sec=2.0,
            end_sec=3.0,
        ),
    ]
    result = apply_broll_project(
        output_dir=tmp_path / "dup_out",
        job_state_path=job_path,
        placements=placements,
    )
    assert any(
        warning.startswith("broll_duplicate_source_detected:") for warning in result.warnings
    )
    assert result.duplicate_sources
    with pytest.raises(ValueError, match="broll_duplicate_source_detected"):
        apply_broll_project(
            output_dir=tmp_path / "dup_reject",
            job_state_path=job_path,
            placements=placements,
            reject_duplicates=True,
        )


def test_apply_duplicate_source_detection_respects_video_windows_and_images(
    tmp_path: Path,
) -> None:
    base = _make_video(tmp_path / "window_base.mp4", seconds=8.0, color="blue")
    job_path = _anchor_job(tmp_path, base)
    clip = _make_video(
        tmp_path / "window_clip.mp4",
        seconds=10.0,
        color="green",
    )

    def _video_placements(source_in_a: float, source_in_b: float) -> list[BrollPlacement]:
        return [
            BrollPlacement(
                asset_id="window_a",
                local_path=str(clip),
                kind="video",
                start_sec=0.5,
                end_sec=3.5,
                source_in_sec=source_in_a,
                motion="static",
                fit_mode="cover",
            ),
            BrollPlacement(
                asset_id="window_b",
                local_path=str(clip),
                kind="video",
                start_sec=4.0,
                end_sec=7.0,
                source_in_sec=source_in_b,
                motion="static",
                fit_mode="cover",
            ),
        ]

    disjoint = apply_broll_project(
        output_dir=tmp_path / "window_disjoint_out",
        job_state_path=job_path,
        placements=_video_placements(0.0, 5.0),
        reject_duplicates=True,
    )
    assert disjoint.duplicate_sources == []
    assert not any(
        warning.startswith("broll_duplicate_source_detected:")
        for warning in disjoint.warnings
    )

    overlap = apply_broll_project(
        output_dir=tmp_path / "window_overlap_out",
        job_state_path=job_path,
        placements=_video_placements(0.0, 1.0),
    )
    assert any(
        warning.startswith("broll_duplicate_source_detected:")
        for warning in overlap.warnings
    )
    assert overlap.duplicate_sources
    with pytest.raises(ValueError, match="broll_duplicate_source_detected"):
        apply_broll_project(
            output_dir=tmp_path / "window_overlap_reject",
            job_state_path=job_path,
            placements=_video_placements(0.0, 1.0),
            reject_duplicates=True,
        )

    image = _make_small_png(tmp_path / "window_image.png", (200, 20, 20))
    image_placements = [
        BrollPlacement(
            asset_id="window_image_a",
            local_path=str(image),
            kind="image",
            start_sec=0.5,
            end_sec=1.5,
        ),
        BrollPlacement(
            asset_id="window_image_b",
            local_path=str(image),
            kind="image",
            start_sec=2.0,
            end_sec=3.0,
        ),
    ]
    image_result = apply_broll_project(
        output_dir=tmp_path / "window_image_out",
        job_state_path=job_path,
        placements=image_placements,
    )
    assert image_result.duplicate_sources
    assert any(
        warning.startswith("broll_duplicate_source_detected:")
        for warning in image_result.warnings
    )
    with pytest.raises(ValueError, match="broll_duplicate_source_detected"):
        apply_broll_project(
            output_dir=tmp_path / "window_image_reject",
            job_state_path=job_path,
            placements=image_placements,
            reject_duplicates=True,
        )


def test_apply_repositions_placement_out_of_screen_recording(
    tmp_path: Path,
) -> None:
    from vf_core.scene_map import SceneMap, SceneSegment

    video = _make_video(tmp_path / "base.mp4", seconds=8.0, color="blue")
    job_path = _anchor_job(tmp_path, video)
    scene_map = SceneMap(
        source_video=str(video.resolve()),
        segments=[
            SceneSegment(
                start_sec=0.0,
                end_sec=4.0,
                is_screen_recording=True,
            ),
            SceneSegment(
                start_sec=4.0,
                end_sec=8.0,
                is_screen_recording=False,
            ),
        ],
    )
    scene_path = job_path.parent / "scene_map.json"
    write_json_atomic(scene_path, scene_map)
    job = read_json_model(job_path, JobState).model_copy(
        update={"scene_map_path": str(scene_path.resolve())}
    )
    write_json_atomic(job_path, job)
    image = _make_small_png(tmp_path / "move.png", (20, 20, 200))
    result = apply_broll_project(
        output_dir=tmp_path / "reposition_out",
        job_state_path=job_path,
        placements=[
            BrollPlacement(
                asset_id="moved",
                local_path=str(image),
                kind="image",
                start_sec=0.5,
                end_sec=1.5,
            )
        ],
        avoid_screen_recording=True,
    )
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    moved = manifest.assets[0]
    assert moved.start_sec >= 4.0 - 1e-6
    assert moved.end_sec <= 8.0 + 1e-6
    assert "broll_over_screen_recording" not in result.warnings
    assert "broll_repositioned_screen_recording" in result.warnings
    repositioned = manifest.meta.get("repositioned_slots")
    assert isinstance(repositioned, list) and len(repositioned) == 1
    entry = repositioned[0]
    assert entry["asset_id"] == "moved"
    assert entry["reason"] == "screen_recording_overlap"
    assert entry["original_start_sec"] == pytest.approx(0.5)
    assert entry["original_end_sec"] == pytest.approx(1.5)
    assert entry["new_start_sec"] == pytest.approx(moved.start_sec)
    assert entry["new_end_sec"] == pytest.approx(moved.end_sec)
    assert entry["new_start_sec"] >= 4.0 - 1e-6


def test_apply_all_screen_map_records_no_non_screen_window_reason(
    tmp_path: Path,
) -> None:
    from vf_core.scene_map import SceneMap, SceneSegment

    video = _make_video(tmp_path / "base.mp4", seconds=8.0, color="blue")
    job_path = _anchor_job(tmp_path, video)
    scene_map = SceneMap(
        source_video=str(video.resolve()),
        segments=[
            SceneSegment(
                start_sec=0.0,
                end_sec=8.0,
                is_screen_recording=True,
            )
        ],
    )
    scene_path = job_path.parent / "scene_map.json"
    write_json_atomic(scene_path, scene_map)
    job = read_json_model(job_path, JobState).model_copy(
        update={"scene_map_path": str(scene_path.resolve())}
    )
    write_json_atomic(job_path, job)
    image = _make_small_png(tmp_path / "all_screen.png", (20, 200, 200))
    result = apply_broll_project(
        output_dir=tmp_path / "all_screen_out",
        job_state_path=job_path,
        placements=[
            BrollPlacement(
                asset_id="kept",
                local_path=str(image),
                kind="image",
                start_sec=0.5,
                end_sec=1.5,
            )
        ],
        avoid_screen_recording=True,
    )
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    kept = manifest.assets[0]
    assert kept.start_sec == pytest.approx(0.5)
    assert kept.end_sec == pytest.approx(1.5)
    assert "broll_over_screen_recording" in result.warnings
    repositioned = manifest.meta.get("repositioned_slots")
    assert isinstance(repositioned, list) and len(repositioned) == 1
    entry = repositioned[0]
    assert entry["asset_id"] == "kept"
    assert entry["original_start_sec"] == pytest.approx(0.5)
    assert entry["original_end_sec"] == pytest.approx(1.5)
    assert entry["new_start_sec"] == pytest.approx(0.5)
    assert entry["new_end_sec"] == pytest.approx(1.5)
    assert entry["reason"] == "no_non_screen_window_available"


def test_apply_broll_deduplicates_identical_prepared_video(
    tmp_path: Path,
) -> None:
    base = _make_video(tmp_path / "dedup_base.mp4", seconds=6.0, color="blue")
    clip = _make_video(tmp_path / "dedup_clip.mp4", seconds=3.0, color="green")
    job_path = _job_fixture(tmp_path, base, duration_sec=6.0)
    output = tmp_path / "dedup_out"
    result = apply_broll_project(
        output_dir=output,
        job_state_path=job_path,
        placements=[
            BrollPlacement(
                asset_id="dedup_a",
                local_path=str(clip),
                kind="video",
                start_sec=0.5,
                end_sec=2.0,
                source_in_sec=0.0,
                motion="static",
                fit_mode="cover",
            ),
            BrollPlacement(
                asset_id="dedup_b",
                local_path=str(clip),
                kind="video",
                start_sec=2.2,
                end_sec=3.7,
                source_in_sec=0.0,
                motion="static",
                fit_mode="cover",
            ),
        ],
    )
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    video_assets = [asset for asset in manifest.assets if asset.kind == "video"]
    assert len(video_assets) == 2
    assert video_assets[0].path == video_assets[1].path
    prepared_files = list(Path(video_assets[0].path).parent.glob("*.mkv"))
    assert len(prepared_files) == 1
    root = ET.parse(result.kdenlive_path).getroot()
    main_bin = root.find("playlist[@id='main_bin']")
    chains = {
        str(chain.get("id")): chain
        for chain in root.findall("chain")
        if chain.get("id")
    }
    mkv_chain_ids = {
        str(entry.get("producer"))
        for entry in main_bin.findall("entry")
        if str(entry.get("producer")) in chains
        and any(
            str(prop.text or "").endswith(".mkv")
            for prop in chains[str(entry.get("producer"))].findall("property")
            if prop.get("name") == "resource"
        )
    }
    assert len(mkv_chain_ids) == 1
    file_hashes = [
        str(
            next(
                (
                    prop.text
                    for prop in chains[chain_id].findall("property")
                    if prop.get("name") in {"kdenlive:file_hash", "file_hash"}
                ),
                "",
            )
            or ""
        )
        for chain_id in mkv_chain_ids
    ]
    assert len(set(file_hashes)) == len(file_hashes)

    distinct_out = tmp_path / "dedup_distinct_out"
    apply_broll_project(
        output_dir=distinct_out,
        job_state_path=job_path,
        placements=[
            BrollPlacement(
                asset_id="distinct_a",
                local_path=str(clip),
                kind="video",
                start_sec=0.5,
                end_sec=1.5,
                source_in_sec=0.0,
                motion="static",
                fit_mode="cover",
            ),
            BrollPlacement(
                asset_id="distinct_b",
                local_path=str(clip),
                kind="video",
                start_sec=2.0,
                end_sec=3.0,
                source_in_sec=1.0,
                motion="static",
                fit_mode="cover",
            ),
        ],
    )
    distinct_assets = list(distinct_out.rglob("distinct_*.mkv"))
    assert len(distinct_assets) == 2


class _EmptyVaultRunner:
    def __call__(self, command: list[str], **kwargs: object) -> dict[str, object]:
        _ = kwargs
        if "query-json" in command:
            return {
                "ok": True,
                "media_type": "image",
                "count": 0,
                "results": [],
                "items": [],
            }
        if "catalog-enum" in command:
            return {
                "ok": True,
                "schema_version": 1,
                "tags_by_type": {
                    "video": [],
                    "image": [],
                    "sfx": [],
                    "music": [],
                },
                "labels": [],
                "audio_ids": {"sfx": [], "music": []},
                "updated_at_utc": "2026-01-01T00:00:00+00:00",
            }
        return {"ok": True, "recorded": [], "missing": []}


def test_search_broll_fallback_query_fills_slot_without_gap_unfilled(
    tmp_path: Path,
) -> None:
    from vf_broll.providers import search_broll

    image_path = _make_small_png(tmp_path / "fallback.png", (10, 120, 220))
    with Image.open(image_path) as image:
        image = image.resize((1280, 720))
        buffer = tmp_path / "fallback_download.png"
        image.save(buffer, format="PNG")
    image_bytes = buffer.read_bytes()
    seen_queries: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "api.openverse.org" in url:
            query_text = str(request.url.params.get("q") or "")
            seen_queries.append(query_text)
            if len(seen_queries) == 1:
                return httpx.Response(200, json={"results": []})
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "ov-fallback",
                            "title": query_text,
                            "duration": 0,
                            "license": "cc0",
                            "url": "https://cdn.test/fallback.png",
                            "foreign_landing_url": "https://ov.test/fallback",
                            "width": 1280,
                            "height": 720,
                        }
                    ]
                },
            )
        if url.startswith("https://cdn.test/"):
            return httpx.Response(200, content=image_bytes)
        return httpx.Response(404)

    candidates, warnings = search_broll(
        "xilofone quantico exclusivo",
        tmp_path / "out_query_fallback",
        kind="image",
        orientation="landscape",
        limit=1,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
        source_mode="vault_first",
        allow_external_fallback=True,
        vault_runner=_EmptyVaultRunner(),
        use_cache=False,
    )
    assert candidates
    assert candidates[0].provider == "openverse"
    assert len(seen_queries) >= 2
    assert seen_queries[0] != seen_queries[-1]
    assert "gap_unfilled" not in warnings


def test_search_broll_local_pool_fallback_fills_slot_after_rate_limit(
    tmp_path: Path,
) -> None:
    from vf_broll.providers import search_broll

    pool = tmp_path / "local_pool"
    pool.mkdir()
    _make_small_png(pool / "local_fallback.png", (30, 150, 90))
    with Image.open(pool / "local_fallback.png") as image:
        image = image.resize((1920, 1080))
        image.save(pool / "local_fallback.png", format="PNG")

    def handler(request: httpx.Request) -> httpx.Response:
        if "api.openverse.org" in str(request.url):
            return httpx.Response(429, json={"error": "rate limited"})
        return httpx.Response(404)

    candidates, warnings = search_broll(
        "empty wallet coins wooden table",
        tmp_path / "out_local_fallback",
        kind="image",
        orientation="landscape",
        limit=1,
        providers=["openverse"],
        local_media_dir=pool,
        transport=httpx.MockTransport(handler),
        source_mode="vault_first",
        allow_external_fallback=True,
        vault_runner=_EmptyVaultRunner(),
        use_cache=False,
    )
    assert candidates
    assert candidates[0].provider == "local"
    assert "gap_unfilled" not in warnings


def test_apply_broll_shared_cache_dir_reused_between_projects(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_broll import pipeline as broll_pipeline

    shared_cache = tmp_path / "explicit_shared_cache"
    monkeypatch.delenv("VF_STUDIO_CACHE_DIR", raising=False)
    monkeypatch.delenv("VF_STUDIO_DISABLE_SHARED_CACHE", raising=False)
    base = _make_video(tmp_path / "shared_base.mp4", seconds=6.0, color="blue")
    clip = _make_video(tmp_path / "shared_clip.mp4", seconds=2.0, color="red")
    job_path = _job_fixture(tmp_path, base, duration_sec=6.0)
    placements = [
        BrollPlacement(
            asset_id="shared_clip",
            local_path=str(clip),
            kind="video",
            start_sec=0.5,
            end_sec=2.0,
            motion="static",
            fit_mode="cover",
        )
    ]
    prepare_calls: list[str] = []
    original_run = broll_pipeline.run_ffmpeg_safe

    def counting_run(argv, **kwargs):
        stage = str(kwargs.get("stage") or "")
        if stage == "broll_prepare_video_clip":
            prepare_calls.append(stage)
        return original_run(argv, **kwargs)

    monkeypatch.setattr(broll_pipeline, "run_ffmpeg_safe", counting_run)
    first = apply_broll_project(
        output_dir=tmp_path / "shared_project_1",
        job_state_path=job_path,
        placements=placements,
        shared_cache_dir=shared_cache,
    )
    second = apply_broll_project(
        output_dir=tmp_path / "shared_project_2",
        job_state_path=job_path,
        placements=placements,
        shared_cache_dir=shared_cache,
    )
    assert first.kdenlive_path and second.kdenlive_path
    assert prepare_calls == ["broll_prepare_video_clip"]
    cached = list((shared_cache / "prepared_broll").glob("*.mkv"))
    assert len(cached) == 1
    first_manifest = read_json_model(Path(first.manifest_path), StageManifest)
    second_manifest = read_json_model(Path(second.manifest_path), StageManifest)
    first_video = next(
        asset for asset in first_manifest.assets if asset.kind == "video"
    )
    second_video = next(
        asset for asset in second_manifest.assets if asset.kind == "video"
    )
    assert Path(first_video.path).is_file()
    assert Path(second_video.path).is_file()
    assert Path(first_video.path).stat().st_ino == Path(
        second_video.path
    ).stat().st_ino


def test_apply_broll_shared_cache_dir_reuses_mkv_and_png(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_broll import pipeline as broll_pipeline

    shared_cache = tmp_path / "explicit_shared_media_cache"
    monkeypatch.delenv("VF_STUDIO_CACHE_DIR", raising=False)
    monkeypatch.delenv("VF_STUDIO_DISABLE_SHARED_CACHE", raising=False)
    base = _make_video(
        tmp_path / "shared_both_base.mp4",
        seconds=6.5,
        color="blue",
    )
    clip = _make_video(
        tmp_path / "shared_both_clip.mp4",
        seconds=2.0,
        color="red",
    )
    image = _make_small_png(
        tmp_path / "shared_both_image.png",
        (120, 80, 200),
    )
    job_path = _job_fixture(tmp_path, base, duration_sec=6.0)
    placements = [
        BrollPlacement(
            asset_id="shared_video_clip",
            local_path=str(clip),
            kind="video",
            start_sec=0.5,
            end_sec=2.0,
            motion="static",
            fit_mode="cover",
        ),
        BrollPlacement(
            asset_id="shared_image_clip",
            local_path=str(image),
            kind="image",
            start_sec=2.1,
            end_sec=3.4,
            motion="static",
            fit_mode="cover",
        ),
    ]
    prepare_calls: list[str] = []
    original_run = broll_pipeline.run_ffmpeg_safe

    def counting_run(argv, **kwargs):
        stage = str(kwargs.get("stage") or "")
        if stage == "broll_prepare_video_clip":
            prepare_calls.append(stage)
        return original_run(argv, **kwargs)

    monkeypatch.setattr(broll_pipeline, "run_ffmpeg_safe", counting_run)
    first = apply_broll_project(
        output_dir=tmp_path / "shared_both_out_1",
        job_state_path=job_path,
        placements=placements,
        shared_cache_dir=shared_cache,
    )
    assert first.kdenlive_path
    assert prepare_calls == ["broll_prepare_video_clip"]
    cache_dir = shared_cache / "prepared_broll"
    assert len(list(cache_dir.glob("*.mkv"))) == 1
    assert len(list(cache_dir.glob("*.png"))) == 1

    original_image_open = broll_pipeline.Image.open

    def forbidden_image_open(*args, **kwargs):
        raise AssertionError("PIL must not run on cached prepared PNG")

    monkeypatch.setattr(broll_pipeline.Image, "open", forbidden_image_open)
    second = apply_broll_project(
        output_dir=tmp_path / "shared_both_out_2",
        job_state_path=job_path,
        placements=placements,
        shared_cache_dir=shared_cache,
    )
    assert second.kdenlive_path
    assert prepare_calls == ["broll_prepare_video_clip"]
    monkeypatch.setattr(broll_pipeline.Image, "open", original_image_open)
    first_manifest = read_json_model(
        Path(first.manifest_path),
        StageManifest,
    )
    second_manifest = read_json_model(
        Path(second.manifest_path),
        StageManifest,
    )
    for kind in ("video", "image"):
        first_asset = next(
            asset for asset in first_manifest.assets if asset.kind == kind
        )
        second_asset = next(
            asset for asset in second_manifest.assets if asset.kind == kind
        )
        assert Path(first_asset.path).is_file()
        assert Path(second_asset.path).is_file()
        assert Path(first_asset.path).stat().st_ino == Path(
            second_asset.path
        ).stat().st_ino


def test_apply_deduplicates_prepared_images_and_qimage_producer(
    tmp_path: Path,
) -> None:
    video = _make_video(
        tmp_path / "image_dedup_base.mp4",
        seconds=6.5,
        color="blue",
    )
    image = _make_small_png(tmp_path / "same_photo.png", (40, 160, 90))
    job_path = _job_fixture(tmp_path, video, duration_sec=6.0)
    output = tmp_path / "image_dedup_out"
    result = apply_broll_project(
        output_dir=output,
        job_state_path=job_path,
        placements=[
            BrollPlacement(
                asset_id="same_image_a",
                local_path=str(image),
                kind="image",
                start_sec=0.5,
                end_sec=1.5,
                motion="static",
                fit_mode="cover",
            ),
            BrollPlacement(
                asset_id="same_image_b",
                local_path=str(image),
                kind="image",
                start_sec=2.0,
                end_sec=3.0,
                motion="static",
                fit_mode="cover",
            ),
        ],
        allow_duplicates=True,
    )
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    image_assets = [asset for asset in manifest.assets if asset.kind == "image"]
    assert len(image_assets) == 2
    assert image_assets[0].path == image_assets[1].path
    prepared_pngs = list((output / "_dados" / "assets" / "broll").glob("*.png"))
    if not prepared_pngs:
        prepared_pngs = list((output / "assets" / "broll").glob("*.png"))
    assert len(prepared_pngs) == 1
    root = ET.parse(result.kdenlive_path).getroot()
    qimage_producers = {
        str(element.get("id") or ""): element
        for element in root
        if element.tag == "producer"
        and any(
            prop.get("name") == "mlt_service" and prop.text == "qimage"
            for prop in element.findall("property")
        )
    }
    main_bin = root.find("playlist[@id='main_bin']")
    assert main_bin is not None
    main_bin_qimages = [
        qimage_producers[str(entry.get("producer") or "")]
        for entry in main_bin.findall("entry")
        if str(entry.get("producer") or "") in qimage_producers
    ]
    assert len(main_bin_qimages) == 1
    hashes = {
        prop.text or ""
        for element in main_bin_qimages
        for prop in element.findall("property")
        if prop.get("name") in {"kdenlive:file_hash", "file_hash"}
        and str(prop.text or "").strip()
    }
    assert len(hashes) <= 1


def test_forbid_any_source_reuse_rejects_duplicate_video_and_image(
    tmp_path: Path,
) -> None:
    video = _make_video(tmp_path / "reuse_base.mp4", seconds=6.5, color="blue")
    job_path = _job_fixture(tmp_path, video, duration_sec=6.0)
    clip = _make_video(tmp_path / "reuse_clip.mp4", seconds=3.0, color="green")
    image = _make_small_png(tmp_path / "reuse_image.png", (20, 140, 220))
    with pytest.raises(ValueError, match="broll_duplicate_source_forbidden"):
        apply_broll_project(
            output_dir=tmp_path / "reuse_video_out",
            job_state_path=job_path,
            placements=[
                {
                    "asset_id": "clip_a",
                    "local_path": str(clip),
                    "kind": "video",
                    "start_sec": 0.5,
                    "end_sec": 1.5,
                    "source_in_sec": 0.0,
                },
                {
                    "asset_id": "clip_b",
                    "local_path": str(clip),
                    "kind": "video",
                    "start_sec": 3.0,
                    "end_sec": 4.0,
                    "source_in_sec": 2.0,
                },
            ],
            forbid_any_source_reuse=True,
        )
    with pytest.raises(ValueError, match="broll_duplicate_source_forbidden"):
        apply_broll_project(
            output_dir=tmp_path / "reuse_image_out",
            job_state_path=job_path,
            placements=[
                {
                    "asset_id": "img_a",
                    "local_path": str(image),
                    "kind": "image",
                    "start_sec": 0.5,
                    "end_sec": 1.5,
                },
                {
                    "asset_id": "img_b",
                    "local_path": str(image),
                    "kind": "image",
                    "start_sec": 3.0,
                    "end_sec": 4.0,
                },
            ],
            forbid_any_source_reuse=True,
        )


def _mlt_seconds(raw: str) -> float:
    hours, minutes, seconds = str(raw).split(":")
    return int(hours) * 3600.0 + int(minutes) * 60.0 + float(seconds)


def test_qimage_producer_out_covers_longest_entry(
    tmp_path: Path,
) -> None:
    video = _make_video(tmp_path / "qimage_long_base.mp4", seconds=9.5, color="blue")
    job_path = _job_fixture(tmp_path, video, duration_sec=9.0)
    image = _make_small_png(tmp_path / "long_photo.png", (120, 60, 180))
    result = apply_broll_project(
        output_dir=tmp_path / "qimage_long_out",
        job_state_path=job_path,
        placements=[
            BrollPlacement(
                asset_id="img_short",
                local_path=str(image),
                kind="image",
                start_sec=0.5,
                end_sec=2.0,
                motion="static",
                fit_mode="cover",
            ),
            BrollPlacement(
                asset_id="img_long",
                local_path=str(image),
                kind="image",
                start_sec=3.0,
                end_sec=8.0,
                motion="static",
                fit_mode="cover",
            ),
        ],
        allow_duplicates=True,
    )
    root = ET.parse(result.kdenlive_path).getroot()
    producers = {
        str(element.get("id") or ""): element
        for element in root
        if element.tag == "producer"
        and (
            element.get("mlt_service") == "qimage"
            or any(
                prop.get("name") == "mlt_service" and prop.text == "qimage"
                for prop in element.findall("property")
            )
        )
    }
    assert producers
    entries_by_producer: dict[str, list[float]] = {}
    for playlist in root.findall("playlist"):
        for entry in playlist.findall("entry"):
            producer_id = str(entry.get("producer") or "")
            if producer_id in producers:
                entries_by_producer.setdefault(producer_id, []).append(
                    _mlt_seconds(str(entry.get("out") or "00:00:00.000"))
                )
    assert entries_by_producer
    for producer_id, producer in producers.items():
        producer_out = _mlt_seconds(str(producer.get("out") or "00:00:00.000"))
        length_node = next(
            (
                prop
                for prop in producer.findall("property")
                if prop.get("name") == "length"
            ),
            None,
        )
        assert length_node is not None
        length_frames = int(length_node.text or 0)
        assert length_frames >= 300
        assert length_frames >= round(producer_out * FPS) + 1
        producer_entries = entries_by_producer.get(producer_id, [])
        if producer_entries:
            assert producer_out >= max(producer_entries) - 1e-6


def test_search_broll_batch_dedicated_kind_paginates_for_pool(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import io

    from vf_broll.providers import search_broll_batch

    monkeypatch.setenv("PIXABAY_API_KEY", "test-key")
    buffer = io.BytesIO()
    Image.new("RGB", (1280, 720), (30, 150, 80)).save(buffer, format="PNG")
    image_bytes = buffer.getvalue()
    seen_pages: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.startswith("https://pixabay.com/api/"):
            query = request.url.params.get("q", "")
            page = request.url.params.get("page", "1")
            seen_pages.append(page)
            hits = [
                {
                    "id": f"{query}-{page}-{index}",
                    "tags": f"{query} scene {index}",
                    "user": "Ada",
                    "pageURL": f"https://pixabay.test/{query}/{page}/{index}",
                    "fullHDURL": (
                        f"https://cdn.test/{page}-{index}-"
                        f"{abs(hash(query))}.png"
                    ),
                    "imageWidth": 1280,
                    "imageHeight": 720,
                }
                for index in range(2)
            ]
            return httpx.Response(200, json={"hits": hits})
        if url.startswith("https://cdn.test/"):
            return httpx.Response(200, content=image_bytes)
        return httpx.Response(404)

    results, _warnings = search_broll_batch(
        [{"query": "office desk", "limit": 8}],
        tmp_path / "batch_pool_out",
        media_kind="image",
        providers=["pixabay"],
        transport=httpx.MockTransport(handler),
        use_cache=False,
        source_mode="online_only",
    )
    assert results
    items = results[0]["items"]
    assert len(items) == 8
    assert all(item.kind == "image" for item in items)
    assert len({item.candidate_id for item in items}) == len(items)
    assert "1" in seen_pages
    assert "2" in seen_pages


def test_sparse_slots_580s_grid_first_min_and_max_gaps() -> None:
    sentences: list[EditedSentence] = []
    words_cycle = (
        "cidade carro praia montanha",
        "floresta cachorro bicicleta barco",
        "comida cafe mesa janela",
        "computador dados grafico tela",
    )
    for index, start in enumerate(range(5, 576, 12)):
        text = words_cycle[index % len(words_cycle)]
        tokens = text.split()
        step = 3.0 / len(tokens)
        sentences.append(
            EditedSentence(
                id=index,
                edited_start_sec=float(start),
                edited_end_sec=float(start) + 3.0,
                source_start_sec=float(start),
                source_end_sec=float(start) + 3.0,
                text=text,
                words=[
                    EditedWord(
                        word=token,
                        edited_start_sec=float(start) + i * step,
                        edited_end_sec=float(start) + (i + 1) * step,
                        source_start_sec=float(start) + i * step,
                        source_end_sec=float(start) + (i + 1) * step,
                    )
                    for i, token in enumerate(tokens)
                ],
            )
        )
    transcript = EditedTranscript(
        source_video="/tmp/source580.mp4",
        width=WIDTH,
        height=HEIGHT,
        fps_num=FPS,
        fps_den=1,
        edited_duration_sec=580.0,
        sentences=sentences,
    )
    slots = suggest_broll_slots(transcript, max_slots=0)
    assert len(slots) >= 2
    assert 12.0 - 1e-9 <= slots[0].start_sec <= 25.0 + 1e-9
    gaps = [
        following.start_sec - previous.end_sec
        for previous, following in zip(slots, slots[1:], strict=False)
    ]
    assert min(gaps) >= 3.0 - 1e-9
    assert max(gaps) <= 35.0 + 1e-9


def test_images_never_static_and_slide_in_drifts_after_entering(
    tmp_path: Path,
) -> None:
    video = _make_video(tmp_path / "motion_base.mp4", seconds=6.5, color="blue")
    job_path = _job_fixture(tmp_path, video, duration_sec=6.0)
    image = _make_small_png(tmp_path / "motion_photo.png", (120, 60, 180))
    motions = [
        "static",
        "slide_in_right",
        "slide_in_bottom",
        "zoom_in",
    ]
    placements = [
        BrollPlacement(
            asset_id=f"img_motion_{index}",
            local_path=str(image),
            kind="image",
            start_sec=0.4 + index * 1.3,
            end_sec=1.5 + index * 1.3,
            motion=motion,  # type: ignore[arg-type]
            fit_mode="cover",
        )
        for index, motion in enumerate(motions)
    ]
    result = apply_broll_project(
        output_dir=tmp_path / "motion_out",
        job_state_path=job_path,
        placements=placements,
        allow_duplicates=True,
    )
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    image_assets = [asset for asset in manifest.assets if asset.kind == "image"]
    assert len(image_assets) == len(motions)
    frame_enter = int(round(0.30 * FPS))
    for asset in image_assets:
        meta = asset.meta or {}
        motion = str(meta.get("motion") or "")
        assert motion != "static"
        keyframes = list(meta.get("transform_keyframes") or [])
        assert len(keyframes) >= 2
        all_rects = {
            (
                int(item["x"]),
                int(item["y"]),
                int(item["width"]),
                int(item["height"]),
            )
            for item in keyframes
        }
        assert len(all_rects) >= 2
        if motion.startswith("slide_in"):
            post_enter = {
                (
                    int(item["x"]),
                    int(item["y"]),
                    int(item["width"]),
                    int(item["height"]),
                )
                for item in keyframes
                if int(item.get("frame_offset") or 0) >= frame_enter
            }
            assert len(post_enter) >= 2


def test_flat_png_rejected_and_next_candidate_promoted(
    tmp_path: Path,
) -> None:
    video = _make_video(tmp_path / "quality_base.mp4", seconds=6.5, color="blue")
    job_path = _job_fixture(tmp_path, video, duration_sec=6.0)
    flat = tmp_path / "flat.png"
    Image.new("RGB", (800, 600), (128, 128, 128)).save(flat, format="PNG")
    bad = BrollPlacement(
        asset_id="img_quality",
        candidate_id="flat-candidate",
        local_path=str(flat),
        kind="image",
        start_sec=0.5,
        end_sec=2.5,
        motion="zoom_in",
        fit_mode="cover",
    )
    with pytest.raises(ValueError, match="broll_image_placeholder_rejected"):
        apply_broll_project(
            output_dir=tmp_path / "quality_reject",
            job_state_path=job_path,
            placements=[bad],
        )
    good = _make_small_png(tmp_path / "good_photo.png", (40, 160, 90))
    promoted = bad.model_copy(
        update={
            "alternatives": [
                {
                    "candidate_id": "good-candidate",
                    "local_path": str(good),
                    "title": "Good photo",
                    "provider": "local",
                }
            ]
        }
    )
    result = apply_broll_project(
        output_dir=tmp_path / "quality_promote",
        job_state_path=job_path,
        placements=[promoted],
    )
    assert any(
        warning.startswith("broll_image_placeholder_rejected:")
        for warning in result.warnings
    )
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    image_assets = [asset for asset in manifest.assets if asset.kind == "image"]
    assert len(image_assets) == 1
    assert Path(image_assets[0].path).is_file()
