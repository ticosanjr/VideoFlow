"""Phase 6 tests: standalone vertical Shorts and broll_with_face_pip."""

from __future__ import annotations

import json
import math
import sys
import wave
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from PIL import Image, ImageDraw
from vf_core.contracts import (
    AssetEntry,
    AudioEnvelope,
    EditedSentence,
    EditedTranscript,
    EditedWord,
    JobState,
    StageManifest,
    read_json_model,
    safe_area_for,
    write_json_atomic,
)
from vf_core.envelope import (
    BaseTimeline,
    base_timeline_from_video,
    compile_envelope_kdenlive,
)
from vf_core.ffmpeg import find_ffmpeg, run_ffmpeg_safe
from vf_core.kdenlive import (
    KdenliveAsset,
    KdenliveClipItem,
    KdenliveProfile,
    KdenliveTrackSpec,
    validate_kdenlive_file,
)

from vf_shorts import face_tracker
from vf_shorts.pipeline import create_short_project, slice_base_timeline

ROOT = Path(__file__).resolve().parents[3]
TOOLS = ROOT / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))


def _make_video(
    path: Path,
    *,
    size: str,
    seconds: float = 3.0,
    color: str = "blue",
    audio: bool = True,
) -> Path:
    ffmpeg = find_ffmpeg()
    path.parent.mkdir(parents=True, exist_ok=True)
    command = [
        ffmpeg,
        "-y",
        "-f",
        "lavfi",
        "-i",
        f"color=c={color}:s={size}:d={seconds}:r=30",
    ]
    if audio:
        command += [
            "-f",
            "lavfi",
            "-i",
            f"sine=frequency=440:sample_rate=48000:duration={seconds}",
            "-shortest",
        ]
    command += [
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-pix_fmt",
        "yuv420p",
    ]
    if audio:
        command += ["-c:a", "aac", "-b:a", "96k"]
    command.append(str(path))
    run_ffmpeg_safe(command, timeout=120.0, stage="phase6_shorts_video")
    return path


def _sentence(
    sentence_id: int,
    start: float,
    end: float,
    text: str,
) -> EditedSentence:
    tokens = text.split()
    share = (end - start) / len(tokens)
    return EditedSentence(
        id=sentence_id,
        edited_start_sec=start,
        edited_end_sec=end,
        source_start_sec=start,
        source_end_sec=end,
        text=text,
        words=[
            EditedWord(
                word=token,
                edited_start_sec=start + index * share,
                edited_end_sec=start + (index + 1) * share,
                source_start_sec=start + index * share,
                source_end_sec=start + (index + 1) * share,
            )
            for index, token in enumerate(tokens)
        ],
    )


def _vertical_transcript(
    video: Path,
    *,
    width: int,
    height: int,
    duration: float,
) -> Path:
    transcript = EditedTranscript(
        source_video=str(video.resolve()),
        width=width,
        height=height,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=duration,
        sentences=[
            _sentence(0, 0.1, 1.2, "short vertical nativo"),
            _sentence(1, 1.4, 2.8, "enquadramento preservado"),
        ],
    )
    path = video.with_name(video.stem + "_transcript.json")
    write_json_atomic(path, transcript)
    return path


def test_standalone_vertical_scales_proportionally_without_destructive_zoom(
    tmp_path: Path,
) -> None:
    video = _make_video(tmp_path / "vertical720.mp4", size="720x1280", seconds=3.0)
    transcript = _vertical_transcript(video, width=720, height=1280, duration=3.0)
    result = create_short_project(
        output_dir=tmp_path / "out",
        start_sec=0.2,
        end_sec=2.8,
        video_path=video,
        transcript_path=transcript,
        layout="full_face",
        track_face=False,
        short_name="short_standalone",
        source_mode="standalone_vertical",
    )
    assert result.source_mode == "standalone_vertical"
    assert result.layout == "full_face"
    assert (result.width, result.height) == (1080, 1920)
    assert result.safe_area["aspect"] == "portrait_9_16"
    assert result.safe_area == safe_area_for("portrait_9_16").model_dump(mode="json")
    job = read_json_model(Path(result.job_state_path), JobState)
    assert job.aspect_preset == "portrait_9_16"
    assert job.audio_envelope_path
    assert Path(job.audio_envelope_path).name == "edited_audio_envelope.json"
    envelope = read_json_model(Path(job.audio_envelope_path), AudioEnvelope)
    assert envelope.rms_db_10ms
    base = read_json_model(Path(result.base_timeline_path), BaseTimeline)
    assert (base.profile.width, base.profile.height) == (1080, 1920)
    assert base.aspect_preset == "portrait_9_16"
    assert base.safe_area == safe_area_for("portrait_9_16")
    v1 = next(track for track in base.tracks if track.name == "V1")
    assert v1.clips
    rect = v1.clips[0].transform_keyframes[0]
    assert (rect.x, rect.y) == (0, 0)
    assert (rect.width, rect.height) == (1080, 1920)
    assert v1.clips[0].crop is None
    report = validate_kdenlive_file(Path(result.kdenlive_path))
    assert report["ok"] is True
    assert not list(Path(result.output_dir).rglob("*.mp4"))


def test_standalone_vertical_rejects_landscape_video(tmp_path: Path) -> None:
    video = _make_video(tmp_path / "landscape.mp4", size="1280x720", seconds=2.0)
    transcript = _vertical_transcript(video, width=1280, height=720, duration=2.0)
    with pytest.raises(
        ValueError,
        match="standalone_vertical_requires_portrait_video",
    ):
        create_short_project(
            output_dir=tmp_path / "out",
            start_sec=0.0,
            end_sec=1.5,
            video_path=video,
            transcript_path=transcript,
            source_mode="standalone_vertical",
        )


def test_standalone_vertical_profile_supports_nonstandard_4k_resolution() -> None:
    from vf_core.kdenlive import (
        KdenliveAsset,
        KdenliveClipItem,
        KdenliveProfile,
        KdenliveTrackSpec,
    )

    clip = KdenliveClipItem(
        asset_id="source",
        timeline_in_frame=0,
        source_in_frame=0,
        duration_frames=90,
        av_group_key="cut-1",
    )
    base = BaseTimeline(
        source_video="/tmp/vertical4k.mp4",
        edited_duration_sec=3.0,
        profile=KdenliveProfile(width=2160, height=3840, fps_num=30, fps_den=1),
        assets=[
            KdenliveAsset(
                asset_id="source",
                path="/tmp/vertical4k.mp4",
                kind="video",
                duration_frames=90,
                width=2160,
                height=3840,
                fps_num=30,
                fps_den=1,
            )
        ],
        tracks=[
            KdenliveTrackSpec(name="A1", kind="audio", clips=[clip]),
            KdenliveTrackSpec(name="V1", kind="video", clips=[clip]),
        ],
    )
    sliced = slice_base_timeline(base, 0.0, 2.0)
    assert (sliced.profile.width, sliced.profile.height) == (1080, 1920)
    assert sliced.aspect_preset == "portrait_9_16"
    assert sliced.safe_area == safe_area_for("portrait_9_16")


def test_from_long_job_reuses_transcript_aligned_words_and_forces_portrait(
    tmp_path: Path,
) -> None:
    video = _make_video(tmp_path / "long.mp4", size="1280x720", seconds=3.0)
    transcript = _vertical_transcript(video, width=1280, height=720, duration=3.0)
    base = base_timeline_from_video(video)
    base_path = tmp_path / "long_base.json"
    write_json_atomic(base_path, base)
    aligned_path = tmp_path / "aligned_words.json"
    write_json_atomic(
        aligned_path,
        {
            "entries": {
                "words": [
                    {
                        "start_sample": 0,
                        "end_sample": 24000,
                        "word": "short",
                    },
                    {
                        "start_sample": 48000,
                        "end_sample": 72000,
                        "word": "vertical",
                    },
                ]
            }
        },
    )
    job_path = tmp_path / "long_job.json"
    write_json_atomic(
        job_path,
        JobState(
            job_id="long_job",
            project_dir=str(tmp_path.resolve()),
            source_video=str(video.resolve()),
            base_video=str(video.resolve()),
            base_timeline_path=str(base_path.resolve()),
            edited_transcript_path=str(transcript.resolve()),
            cut_aligned_words_path=str(aligned_path.resolve()),
            completed_stages=["cut"],
            layout_version=2,
            aspect_preset="landscape_16_9",
        ),
    )
    result = create_short_project(
        output_dir=tmp_path / "out",
        start_sec=0.2,
        end_sec=2.6,
        job_state_path=job_path,
        layout="full_face",
        track_face=False,
        short_name="short_from_long",
        source_mode="from_long_job",
    )
    assert result.source_mode == "from_long_job"
    assert result.layout == "full_face"
    assert (result.width, result.height) == (1080, 1920)
    assert result.safe_area == safe_area_for("portrait_9_16").model_dump(
        mode="json"
    )
    short_job = read_json_model(Path(result.job_state_path), JobState)
    assert short_job.aspect_preset == "portrait_9_16"
    assert short_job.safe_area is not None
    assert short_job.safe_area.aspect == "portrait_9_16"
    assert short_job.edited_transcript_path != str(transcript.resolve())
    assert short_job.cut_aligned_words_path
    aligned_out = Path(short_job.cut_aligned_words_path)
    assert aligned_out.is_file()
    aligned_payload = json.loads(aligned_out.read_text(encoding="utf-8"))
    assert aligned_payload["entries"]["words"]
    sliced_base = read_json_model(Path(result.base_timeline_path), BaseTimeline)
    assert sliced_base.aspect_preset == "portrait_9_16"
    assert (sliced_base.profile.width, sliced_base.profile.height) == (1080, 1920)
    sliced_transcript = read_json_model(
        Path(result.edited_transcript_path),
        EditedTranscript,
    )
    assert (sliced_transcript.width, sliced_transcript.height) == (1080, 1920)
    assert not list(Path(result.output_dir).rglob("*.mp4"))


def test_from_long_job_missing_source_transcript_fails_closed(
    tmp_path: Path,
) -> None:
    video = _make_video(tmp_path / "long_missing.mp4", size="1280x720", seconds=2.0)
    job_path = tmp_path / "long_missing_job.json"
    write_json_atomic(
        job_path,
        JobState(
            job_id="long_missing",
            project_dir=str(tmp_path.resolve()),
            source_video=str(video.resolve()),
            edited_transcript_path="",
            completed_stages=["cut"],
            layout_version=2,
        ),
    )
    with pytest.raises(ValueError, match="missing_source_transcript"):
        create_short_project(
            output_dir=tmp_path / "out",
            start_sec=0.0,
            end_sec=1.5,
            job_state_path=job_path,
            source_mode="from_long_job",
        )


def test_broll_with_face_pip_uses_v2_broll_and_v4_face_fallback(
    tmp_path: Path,
) -> None:
    presenter = _make_video(tmp_path / "presenter.mp4", size="720x1280", seconds=3.0)
    broll = _make_video(
        tmp_path / "broll.mp4",
        size="1280x720",
        seconds=3.0,
        color="green",
    )
    transcript = _vertical_transcript(presenter, width=720, height=1280, duration=3.0)
    result = create_short_project(
        output_dir=tmp_path / "out",
        start_sec=0.0,
        end_sec=2.8,
        video_path=presenter,
        transcript_path=transcript,
        layout="broll_with_face_pip",
        bottom_media_path=str(broll),
        track_face=False,
        short_name="short_pip",
        source_mode="standalone_vertical",
        pip_corner="top_right",
    )
    assert result.layout == "broll_with_face_pip"
    assert result.source_mode == "standalone_vertical"
    assert result.pip_segments_count >= 1
    assert result.tracking_method == "native_portrait"
    assert result.tracking_mode == "native_portrait"
    assert result.segment_tracking
    assert all(
        int(entry.get("frames_decoded") or 0) >= 1
        for entry in result.segment_tracking
    )
    assert "face_tracking_fallback_centered" not in result.warnings
    assert "face_not_detected_center_fallback" in result.warnings
    payload = json.loads(Path(result.base_timeline_path).read_text(encoding="utf-8"))
    tracks = {track["name"]: track for track in payload["tracks"] if track["kind"] == "video"}
    assert {"V1", "V2", "V4"}.issubset(tracks)
    assert "V3" not in tracks
    assert tracks["V2"]["clips"]
    assert tracks["V4"]["clips"]
    rect = tracks["V4"]["clips"][0]["transform_keyframes"][0]
    assert rect["x"] >= 0 and rect["y"] >= 0
    assert rect["x"] + rect["width"] <= 1080
    assert rect["y"] + rect["height"] <= 1920
    assert rect["width"] < 1080 and rect["height"] < 1920
    assert tracks["V2"]["clips"][0]["transform_keyframes"][0]["height"] == 1920
    raw = Path(result.kdenlive_path).read_text(encoding="utf-8")
    assert "V4 PiP" in raw
    assert "V3 Motion" not in raw
    short_job = read_json_model(Path(result.job_state_path), JobState)
    manifest = read_json_model(
        Path(short_job.manifests["shorts"]),
        StageManifest,
    )
    pip_assets = [
        asset
        for asset in manifest.assets
        if "facepip" in asset.asset_id
    ]
    assert pip_assets
    assert all(
        asset.z_hint == 35
        and (asset.meta or {}).get("role") == "face_pip"
        for asset in pip_assets
    )
    report = validate_kdenlive_file(Path(result.kdenlive_path))
    assert report["ok"] is True
    assert report["video_tracks"] >= 3
    assert not list(Path(result.output_dir).rglob("*.mp4"))


def _long_hook_job(tmp_path: Path, *, seconds: float = 42.0) -> tuple[Path, EditedTranscript]:
    from vf_core.contracts import write_json_atomic as _write

    video = _make_video(
        tmp_path / "long_hook.mp4",
        size="640x360",
        seconds=seconds,
        color="navy",
    )
    texts = (
        "cidade à noite com 3 carros",
        "linha calma do roteiro aqui",
        "Atenção: segredo importante!",
        "o projeto segue em linha reta",
        "mais 42 resultados finais agora",
        "fechamento com detalhe técnico",
        "resumo prático do processo",
        "comparação final entre versões",
        "conclusão direta do teste",
    )
    sentences = [
        _sentence(index, index * 5.0, min(seconds, index * 5.0 + 4.0), texts[index % len(texts)])
        for index in range(int(seconds // 5.0) + 1)
        if index * 5.0 < seconds
    ]
    transcript = EditedTranscript(
        source_video=str(video.resolve()),
        width=640,
        height=360,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=seconds,
        sentences=sentences,
    )
    transcript_path = tmp_path / "long_hook_transcript.json"
    _write(transcript_path, transcript)
    base_path = tmp_path / "long_hook_base.json"
    _write(base_path, base_timeline_from_video(video))
    job_path = tmp_path / "long_hook_job.json"
    _write(
        job_path,
        JobState(
            job_id="long_hook_job",
            project_dir=str(tmp_path.resolve()),
            source_video=str(video.resolve()),
            base_video=str(video.resolve()),
            base_timeline_path=str(base_path.resolve()),
            edited_transcript_path=str(transcript_path.resolve()),
            completed_stages=["cut"],
            layout_version=2,
            aspect_preset="landscape_16_9",
        ),
    )
    return job_path, transcript


def test_from_long_job_auto_hook_and_portrait_captions_validate_final(
    tmp_path: Path,
) -> None:
    from vf_core.validator import validate_final_project

    from vf_shorts.hook_selector import suggest_short_hooks

    job_path, transcript = _long_hook_job(tmp_path, seconds=42.0)
    expected_hooks = suggest_short_hooks(
        transcript,
        max_hooks=1,
        min_duration_sec=20.0,
        max_duration_sec=45.0,
    )
    assert expected_hooks
    result = create_short_project(
        output_dir=tmp_path / "out",
        job_state_path=job_path,
        layout="full_face",
        track_face=False,
        short_name="short_hook_auto",
        source_mode="from_long_job",
    )
    assert result.start_sec == pytest.approx(expected_hooks[0].start_sec, abs=1e-6)
    assert result.end_sec == pytest.approx(expected_hooks[0].end_sec, abs=1e-6)
    assert 15.0 <= result.duration_sec <= 55.0
    assert result.duration_sec > 15.0
    ass_path = Path(result.subtitle_ass_path)
    assert ass_path.is_file()
    ass_text = ass_path.read_text(encoding="utf-8")
    assert "PlayResX: 1080" in ass_text
    assert "PlayResY: 1920" in ass_text
    assert "opus_punch_grande_lower_third" in ass_text
    assert "lower_third" in ass_text and "grande" in ass_text
    assert ",60,160,480,1" in ass_text
    assert "Dialogue:" in ass_text
    short_kdenlive = Path(result.kdenlive_path)
    assert short_kdenlive.with_name(f"{short_kdenlive.name}.ass").is_file()
    short_job = read_json_model(Path(result.job_state_path), JobState)
    assert "captions" in short_job.manifests
    report = validate_final_project(
        short_kdenlive,
        Path(result.job_state_path),
        output_dir=Path(result.output_dir),
        require_zero_mp4=True,
        write_reports=False,
    )
    assert report["ok"] is True, report
    assert report["editorial_checks"]["short_letterbox_crop_detected"] is False
    assert report["editorial_checks"]["short_double_crop_detected"] is False


def test_from_long_job_short_fixture_auto_uses_available_duration(
    tmp_path: Path,
) -> None:
    from vf_core.validator import validate_final_project

    video = _make_video(tmp_path / "tiny_long.mp4", size="640x360", seconds=4.0)
    transcript = _vertical_transcript(video, width=640, height=360, duration=4.0)
    base = base_timeline_from_video(video)
    base_path = tmp_path / "tiny_base.json"
    write_json_atomic(base_path, base)
    job_path = tmp_path / "tiny_job.json"
    write_json_atomic(
        job_path,
        JobState(
            job_id="tiny_job",
            project_dir=str(tmp_path.resolve()),
            source_video=str(video.resolve()),
            base_video=str(video.resolve()),
            base_timeline_path=str(base_path.resolve()),
            edited_transcript_path=str(transcript.resolve()),
            completed_stages=["cut"],
            layout_version=2,
        ),
    )
    result = create_short_project(
        output_dir=tmp_path / "out_tiny",
        job_state_path=job_path,
        layout="full_face",
        track_face=False,
        short_name="short_tiny_auto",
        source_mode="from_long_job",
    )
    assert result.start_sec == 0.0
    assert result.end_sec == pytest.approx(4.0, abs=0.1)
    assert result.duration_sec > 0.0
    assert Path(result.subtitle_ass_path).is_file()
    report = validate_final_project(
        Path(result.kdenlive_path),
        Path(result.job_state_path),
        write_reports=False,
    )
    assert report["ok"] is True, report


def test_full_face_saliency_tracks_moving_object_without_centered_warning(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    frames_dir = tmp_path / "saliency_frames"
    frames_dir.mkdir()
    for index in range(30):
        x = 350 + (index % 15) * 4
        image = Image.new("RGB", (640, 360), (0, 0, 0))
        draw = ImageDraw.Draw(image)
        draw.rectangle([x, 90, x + 90, 180], fill=(255, 255, 255))
        image.save(frames_dir / f"frame{index:03d}.png")
    video = tmp_path / "saliency.mp4"
    run_ffmpeg_safe(
        [
            find_ffmpeg(),
            "-y",
            "-framerate",
            "10",
            "-i",
            str(frames_dir / "frame%03d.png"),
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            str(video),
        ],
        timeout=120.0,
        stage="shorts_saliency_video",
    )
    transcript = _vertical_transcript(video, width=640, height=360, duration=3.0)

    class _EmptyCascade:
        def empty(self) -> bool:
            return False

        def detectMultiScale(self, gray, **_kwargs):
            del gray
            return []

    monkeypatch.setattr(
        face_tracker.cv2,
        "CascadeClassifier",
        lambda _path: _EmptyCascade(),
    )
    result = create_short_project(
        output_dir=tmp_path / "saliency_out",
        start_sec=0.0,
        end_sec=3.0,
        video_path=video,
        transcript_path=transcript,
        layout="full_face",
        track_face=True,
        short_name="short_saliency",
    )
    assert result.tracking_method == "motion_centroid"
    assert result.tracking_mode == "saliency"
    assert result.face_points > 0
    assert result.speaker_cx_median > 0.6
    assert "face_tracking_fallback_centered" not in result.warnings
    payload = json.loads(Path(result.base_timeline_path).read_text(encoding="utf-8"))
    v1 = next(track for track in payload["tracks"] if track["name"] == "V1")
    rect = v1["clips"][0]["transform_keyframes"][0]
    cover_cx = (1080 / 2.0 - float(rect["x"])) / float(rect["width"])
    assert cover_cx > 0.6


def test_bottom_media_paths_rotates_three_brolls_with_capped_loops(
    tmp_path: Path,
) -> None:
    video = _make_video(
        tmp_path / "base30.mp4",
        size="640x360",
        seconds=30.0,
        audio=False,
    )
    transcript = _vertical_transcript(
        video,
        width=640,
        height=360,
        duration=30.0,
    )
    brolls = [
        _make_video(
            tmp_path / f"broll_{index}.mp4",
            size="640x360",
            seconds=4.0,
            color=color,
            audio=False,
        )
        for index, color in enumerate(("green", "red", "yellow"))
    ]
    result = create_short_project(
        output_dir=tmp_path / "out_rotating",
        start_sec=0.0,
        end_sec=30.0,
        video_path=video,
        transcript_path=transcript,
        layout="split_screen",
        bottom_media_paths=[str(path) for path in brolls],
        track_face=False,
        short_name="short_rotating30",
    )
    assert "short_bottom_media_excessive_loop" not in result.warnings
    assert "short_bottom_media_loop_capped" not in result.warnings
    payload = json.loads(Path(result.base_timeline_path).read_text(encoding="utf-8"))
    v2 = next(track for track in payload["tracks"] if track["name"] == "V2")
    clips = v2["clips"]
    counts: dict[str, int] = {}
    cursor = 0
    for clip in clips:
        asset_id = str(clip["asset_id"])
        counts[asset_id] = counts.get(asset_id, 0) + 1
        assert int(clip["timeline_in_frame"]) == cursor
        cursor += int(clip["duration_frames"])
    assert len(counts) == 3
    assert max(counts.values()) <= 3
    assert len(clips) <= 9
    assert cursor == 900
    report = validate_kdenlive_file(Path(result.kdenlive_path))
    assert report["ok"] is True


@pytest.mark.parametrize(
    "short_name",
    ["short_derived_9x16", "short_standalone_9x16"],
)
def test_short_enrichment_adds_portrait_mograph_captions_and_audio(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    short_name: str,
) -> None:
    import run_full_showcase as showcase_runner
    from vf_core.workspace import ensure_project_layout

    project_dir = tmp_path / short_name
    layout = ensure_project_layout(project_dir)
    source = tmp_path / "vertical_source.mp4"
    source.write_bytes(b"source")
    profile = KdenliveProfile(
        width=1080,
        height=1920,
        fps_num=30,
        fps_den=1,
    )
    clip = KdenliveClipItem(
        asset_id="source",
        timeline_in_frame=0,
        source_in_frame=0,
        duration_frames=240,
        av_group_key="cut-1",
    )
    base = BaseTimeline(
        source_video=str(source.resolve()),
        edited_duration_sec=8.0,
        profile=profile,
        aspect_preset="portrait_9_16",
        safe_area=safe_area_for("portrait_9_16"),
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(source.resolve()),
                kind="video",
                duration_frames=240,
                width=1080,
                height=1920,
                fps_num=30,
                fps_den=1,
            )
        ],
        tracks=[
            KdenliveTrackSpec(name="A1", kind="audio", clips=[clip]),
            KdenliveTrackSpec(name="V1", kind="video", clips=[clip]),
        ],
    )
    base_path = layout.state_dir / f"{short_name}_base_timeline.json"
    write_json_atomic(base_path, base)
    transcript_path = layout.state_dir / f"{short_name}_edited_transcript.json"
    write_json_atomic(
        transcript_path,
        {
            "edited_duration_sec": 8.0,
            "fps_num": 30,
            "fps_den": 1,
            "width": 1080,
            "height": 1920,
            "sentences": [],
        },
    )
    job_path = layout.state_dir / f"{short_name}_job_state.json"
    write_json_atomic(
        job_path,
        JobState(
            job_id=short_name,
            project_dir=str(project_dir.resolve()),
            source_video=str(source.resolve()),
            base_video=str(source.resolve()),
            base_timeline_path=str(base_path.resolve()),
            edited_transcript_path=str(transcript_path.resolve()),
            aspect_preset="portrait_9_16",
            safe_area=safe_area_for("portrait_9_16"),
            layout_version=2,
            completed_stages=["shorts"],
        ),
    )
    music = tmp_path / "music_01.wav"
    sfx = tmp_path / "sfx_whoosh.wav"
    for path in (music, sfx):
        with wave.open(str(path), "wb") as handle:
            handle.setnchannels(1)
            handle.setsampwidth(2)
            handle.setframerate(16000)
            handle.writeframes(b"\x01\x00" * 1600)
    captured: list[tuple[str, list[str]]] = []

    def fake_worker(
        workspace: Path,
        package: str,
        binary: str,
        args,
        *,
        timeout: float = 0.0,
    ) -> dict[str, object]:
        _ = workspace, package, timeout
        command = [str(item) for item in args]
        captured.append((binary, command))

        def _register(stage: str, manifest: StageManifest) -> str:
            manifest_path = layout.manifests_dir / f"{stage}.json"
            write_json_atomic(manifest_path, manifest)
            current_job = read_json_model(job_path, JobState)
            manifests = dict(current_job.manifests)
            manifests[stage] = str(manifest_path.resolve())
            write_json_atomic(
                job_path,
                current_job.model_copy(update={"manifests": manifests}),
            )
            return str(manifest_path.resolve())

        if binary == "vf-mograph" and command and command[0] == "render-template":
            out = Path(command[command.index("--out") + 1])
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(b"fake-webm")
            return {
                "ok": True,
                "path": str(out.resolve()),
                "has_alpha": True,
                "warnings": [],
            }
        if binary == "vf-mograph":
            items_path = Path(command[command.index("--items") + 1])
            items = json.loads(items_path.read_text(encoding="utf-8"))
            item = items[0]
            manifest = StageManifest(
                stage="motion",
                base_video=str(source.resolve()),
                assets=[
                    AssetEntry(
                        asset_id=str(item["asset_id"]),
                        stage="motion",
                        kind="video",
                        path=str(item["local_path"]),
                        start_sec=float(item["start_sec"]),
                        end_sec=float(item["end_sec"]),
                        duration_sec=(
                            float(item["end_sec"]) - float(item["start_sec"])
                        ),
                        z_hint=20,
                        meta={
                            "template": str(item.get("template") or ""),
                            "aspect_preset": str(item.get("aspect_preset") or ""),
                            "has_alpha": True,
                        },
                    )
                ],
                created_at_utc="2026-12-20T00:00:00Z",
            )
            return {
                "ok": True,
                "manifest_path": _register("motion", manifest),
                "warnings": [],
            }
        if binary == "vf-captions":
            ass_path = layout.legendas_dir / f"{short_name}.ass"
            ass_path.parent.mkdir(parents=True, exist_ok=True)
            ass_path.write_text(
                "[Script Info]\nPlayResX: 1080\nPlayResY: 1920\n[Events]\n"
                "Dialogue: 0,0:00:00.50,0:00:02.00,Default,,0,0,0,,Short\n",
                encoding="utf-8",
            )
            manifest = StageManifest(
                stage="captions",
                base_video=str(source.resolve()),
                assets=[
                    AssetEntry(
                        asset_id="captions_ass",
                        stage="captions",
                        kind="subtitle",
                        path=str(ass_path.resolve()),
                        start_sec=0.0,
                        end_sec=8.0,
                        duration_sec=8.0,
                        z_hint=40,
                        provider="generated",
                        license="generated",
                    )
                ],
                created_at_utc="2026-12-20T00:00:00Z",
            )
            return {
                "ok": True,
                "ass_path": str(ass_path.resolve()),
                "manifest_path": _register("captions", manifest),
                "warnings": [],
            }
        if binary == "vf-audio":
            music_path = command[command.index("--music") + 1]
            sfx_path = command[command.index("--sfx") + 1]
            music_items = json.loads(Path(music_path).read_text(encoding="utf-8"))
            sfx_items = json.loads(Path(sfx_path).read_text(encoding="utf-8"))
            assets = [
                AssetEntry(
                    asset_id="music_01",
                    stage="audio",
                    kind="music",
                    path=str(music_items[0]["local_path"]),
                    start_sec=0.0,
                    end_sec=8.0,
                    duration_sec=8.0,
                    z_hint=10,
                ),
                AssetEntry(
                    asset_id="sfx_01",
                    stage="audio",
                    kind="sfx",
                    path=str(sfx_items[0]["local_path"]),
                    start_sec=float(sfx_items[0]["at_sec"]),
                    end_sec=float(sfx_items[0]["at_sec"]) + 0.5,
                    duration_sec=0.5,
                    z_hint=10,
                    meta={"peak_frame_ms": 250},
                ),
            ]
            manifest = StageManifest(
                stage="audio",
                base_video=str(source.resolve()),
                assets=assets,
                created_at_utc="2026-12-20T00:00:00Z",
                meta={"dialogue_mode_used": "track_gain"},
            )
            return {
                "ok": True,
                "manifest_path": _register("audio", manifest),
                "music_count": 1,
                "sfx_count": 1,
                "warnings": [],
            }
        raise AssertionError(f"unexpected worker: {binary}: {command}")

    monkeypatch.setattr(showcase_runner, "_run_worker_json", fake_worker)
    info, errors, _warnings = showcase_runner._enrich_showcase_short(
        workspace=ROOT,
        short_name=short_name,
        job_state_path=job_path,
        shorts_media={
            "music_files": [str(music)],
            "sfx_files": [str(sfx)],
        },
        vault_data_dir=tmp_path / "vault",
        recipe=None,
        fallback_duration=8.0,
        fallback_source_video=str(source),
    )
    assert errors == []
    assert info["mograph_manifest_path"]
    render_commands = [
        command for binary, command in captured if binary == "vf-mograph"
        and command and command[0] == "render-template"
    ]
    assert render_commands
    assert (
        render_commands[0][render_commands[0].index("--aspect-preset") + 1]
        == "portrait_9_16"
    )
    caption_commands = [
        command for binary, command in captured
        if binary == "vf-captions"
    ]
    assert caption_commands
    caption_command = caption_commands[0]
    assert caption_command[caption_command.index("--caption-size") + 1] == "grande"
    assert (
        caption_command[caption_command.index("--caption-position") + 1]
        == "lower_third"
    )
    audio_commands = [
        command for binary, command in captured if binary == "vf-audio"
    ]
    assert audio_commands
    assert "--music" in audio_commands[0] and "--sfx" in audio_commands[0]
    target = project_dir / f"{short_name}.kdenlive"
    compile_envelope_kdenlive(job_path, target)
    xml = target.read_text(encoding="utf-8")
    assert ".webm" in xml
    assert ".ass" in xml
    report = validate_kdenlive_file(target)
    assert report["ok"] is True
    assert report["audio_tracks"] >= 1
    assert report["video_tracks"] >= 2


def test_single_short_bottom_media_caps_loops_and_extends_tail(
    tmp_path: Path,
) -> None:
    video = _make_video(
        tmp_path / "single_base30.mp4",
        size="640x360",
        seconds=30.0,
        audio=False,
    )
    transcript = _vertical_transcript(
        video,
        width=640,
        height=360,
        duration=30.0,
    )
    short_bottom = _make_video(
        tmp_path / "single_bottom.mp4",
        size="640x360",
        seconds=1.5,
        color="green",
        audio=False,
    )
    result = create_short_project(
        output_dir=tmp_path / "out_single",
        start_sec=0.0,
        end_sec=30.0,
        video_path=video,
        transcript_path=transcript,
        layout="split_screen",
        bottom_media_path=str(short_bottom),
        track_face=False,
        short_name="short_single30",
    )
    assert "short_bottom_media_loop_capped" in result.warnings
    payload = json.loads(Path(result.base_timeline_path).read_text(encoding="utf-8"))
    v2 = next(track for track in payload["tracks"] if track["name"] == "V2")
    clips = v2["clips"]
    assert 3 <= len(clips) <= 4
    assert len(clips) < 10
    asset_ids = {str(clip["asset_id"]) for clip in clips}
    assert len(asset_ids) == 1
    cursor = 0
    full_loops = 0
    for clip in clips:
        assert int(clip["timeline_in_frame"]) == cursor
        duration = int(clip["duration_frames"])
        if duration <= 45:
            full_loops += 1
        cursor += duration
    assert full_loops == 3
    assert cursor == 900
    report = validate_kdenlive_file(Path(result.kdenlive_path))
    assert report["ok"] is True


def test_split_screen_rect_uses_cropped_presenter_geometry(
    tmp_path: Path,
) -> None:
    video = _make_video(
        tmp_path / "split_source.mp4",
        size="1920x1080",
        seconds=3.0,
        color="blue",
        audio=False,
    )
    transcript = _vertical_transcript(
        video, width=1920, height=1080, duration=3.0
    )
    bottom = _make_video(
        tmp_path / "split_bottom.mp4",
        size="640x360",
        seconds=3.0,
        color="green",
        audio=False,
    )
    result = create_short_project(
        output_dir=tmp_path / "split_clean",
        start_sec=0.0,
        end_sec=2.5,
        video_path=video,
        transcript_path=transcript,
        layout="split_screen",
        bottom_media_path=str(bottom),
        track_face=False,
        short_name="short_split_clean",
    )
    payload = json.loads(
        Path(result.base_timeline_path).read_text(encoding="utf-8")
    )
    v1 = next(
        track for track in payload["tracks"]
        if track["kind"] == "video" and track["name"] == "V1"
    )
    clip = v1["clips"][0]
    crop = clip["crop"]
    assert crop is not None
    crop_width = 1920 - int(crop["left"]) - int(crop["right"])
    crop_height = 1080 - int(crop["top"]) - int(crop["bottom"])
    assert (crop_width, crop_height) == (944, 840)
    rect = clip["transform_keyframes"][0]
    assert (
        rect["x"],
        rect["y"],
        rect["width"],
        rect["height"],
    ) == (0, 0, 1080, 960)
    raw = Path(result.kdenlive_path).read_text(encoding="utf-8")
    assert "-314 0 1707 960" not in raw
    assert "=0 0 1080 960" in raw
    root = ET.parse(result.kdenlive_path).getroot()
    divider_filters = [
        {
            str(prop.get("name") or ""): str(prop.text or "")
            for prop in item.findall("property")
        }
        for item in root.findall(".//playlist/entry/filter")
        if any(
            prop.get("name") == "mlt_service"
            and prop.text == "avfilter.drawbox"
            for prop in item.findall("property")
        )
    ]
    assert divider_filters
    assert divider_filters[0]["av.x"] == "0"
    assert divider_filters[0]["av.y"] == "ih-4"
    assert divider_filters[0]["av.w"] == "iw"
    assert divider_filters[0]["av.h"] == "4"
    assert divider_filters[0]["av.color"] == "#38BDF8@0.95"
    assert divider_filters[0]["av.t"] == "fill"


def test_screen_speaker_split_limits_zoom_and_validates_without_v2_warning(
    tmp_path: Path,
) -> None:
    from vf_core.validator import validate_final_project

    video = _make_video(
        tmp_path / "speaker_source.mp4",
        size="1920x1080",
        seconds=3.0,
        color="blue",
        audio=False,
    )
    transcript = _vertical_transcript(
        video, width=1920, height=1080, duration=3.0
    )
    result = create_short_project(
        output_dir=tmp_path / "speaker_clean",
        start_sec=0.0,
        end_sec=2.5,
        video_path=video,
        transcript_path=transcript,
        layout="screen_speaker_split",
        track_face=False,
        speaker_x_hint=0.85,
        short_name="short_speaker_clean",
    )
    payload = json.loads(
        Path(result.base_timeline_path).read_text(encoding="utf-8")
    )
    v1 = next(
        track for track in payload["tracks"]
        if track["kind"] == "video" and track["name"] == "V1"
    )
    crop = v1["clips"][0]["crop"]
    assert crop is not None
    crop_width = 1920 - int(crop["left"]) - int(crop["right"])
    crop_height = 1080 - int(crop["top"]) - int(crop["bottom"])
    assert (crop_width, crop_height) == (944, 840)
    assert int(crop["left"]) == 976
    assert int(crop["right"]) == 0
    assert int(crop["top"]) + int(crop["bottom"]) == 240
    rect = v1["clips"][0]["transform_keyframes"][0]
    assert (
        rect["x"],
        rect["y"],
        rect["width"],
        rect["height"],
    ) == (0, 0, 1080, 960)
    v2 = next(
        track
        for track in payload["tracks"]
        if track["kind"] == "video" and track["name"] == "V2"
    )
    assert v2.get("clips")
    bottom_rect = v2["clips"][0]["transform_keyframes"][0]
    assert (
        bottom_rect["x"],
        bottom_rect["y"],
        bottom_rect["width"],
        bottom_rect["height"],
    ) == (0, 960, 1080, 960)
    raw = Path(result.kdenlive_path).read_text(encoding="utf-8")
    assert "4320" not in raw
    assert "avfilter.crop" in raw
    assert "avfilter.drawbox" in raw
    assert "=0 0 1080 960" in raw
    assert "-648 -207 2376 1336" not in raw
    report = validate_final_project(
        Path(result.kdenlive_path),
        Path(result.job_state_path),
        write_reports=False,
    )
    assert report["ok"] is True, report["errors"]
    assert (
        report["timeline_sync"]["unplanned_v2_overlay_at_zero"]
        is False
    )
    assert "unplanned_v2_overlay_at_zero" not in report["warnings"]


def test_broll_with_face_pip_frames_v1_and_validates_short(
    tmp_path: Path,
) -> None:
    from vf_core.validator import validate_final_project

    presenter = _make_video(
        tmp_path / "derived_source.mp4",
        size="1920x1080",
        seconds=3.0,
        color="blue",
        audio=False,
    )
    broll = _make_video(
        tmp_path / "derived_broll.mp4",
        size="1280x720",
        seconds=3.0,
        color="green",
        audio=False,
    )
    transcript = _vertical_transcript(
        presenter, width=1920, height=1080, duration=3.0
    )
    result = create_short_project(
        output_dir=tmp_path / "derived_clean",
        start_sec=0.0,
        end_sec=2.5,
        video_path=presenter,
        transcript_path=transcript,
        layout="broll_with_face_pip",
        bottom_media_path=str(broll),
        track_face=False,
        short_name="short_derived_clean",
    )
    payload = json.loads(
        Path(result.base_timeline_path).read_text(encoding="utf-8")
    )
    v1 = next(
        track for track in payload["tracks"]
        if track["kind"] == "video" and track["name"] == "V1"
    )
    assert v1["clips"]
    assert v1["hide"] is True
    for clip in v1["clips"]:
        assert clip.get("crop") is None
        assert not clip.get("transform_keyframes")
    raw = Path(result.kdenlive_path).read_text(encoding="utf-8")
    assert '<property name="kdenlive:hide">1</property>' in raw
    from vf_core.results_audit import audit_kdenlive_xml

    xml_codes = {
        str(item.get("code") or "")
        for item in audit_kdenlive_xml(Path(result.kdenlive_path))
    }
    assert "camera_fx_noop_filter" not in xml_codes
    report = validate_final_project(
        Path(result.kdenlive_path),
        Path(result.job_state_path),
        write_reports=False,
    )
    assert report["ok"] is True, report["errors"]
    assert (
        report["timeline_sync"]["unplanned_v2_overlay_at_zero"]
        is False
    )
    assert "unplanned_v2_overlay_at_zero" not in report["warnings"]


@pytest.mark.parametrize(
    "short_name",
    ["short_derived_9x16", "short_01"],
)
def test_scene_map_state_file_propagates_to_derived_and_short_01(
    tmp_path: Path,
    short_name: str,
) -> None:
    from vf_core.scene_map import SceneMap, SceneSegment
    from vf_core.workspace import ensure_project_layout

    project_dir = tmp_path / f"long_project_{short_name}"
    layout = ensure_project_layout(project_dir)
    video = _make_video(
        tmp_path / f"long_{short_name}.mp4",
        size="640x360",
        seconds=3.0,
        color="gray",
    )
    base = base_timeline_from_video(video)
    base_path = layout.state_dir / "base_timeline.json"
    write_json_atomic(base_path, base)
    transcript = _vertical_transcript(
        video,
        width=640,
        height=360,
        duration=3.0,
    )
    scene_path = layout.state_dir / "scene_map.json"
    write_json_atomic(
        scene_path,
        SceneMap(
            source_video=str(video.resolve()),
            segments=[
                SceneSegment(
                    start_sec=0.0,
                    end_sec=3.0,
                    has_face=False,
                    is_screen_recording=False,
                )
            ],
            dominant_speaker_x=0.64,
        ),
    )
    job_path = layout.state_dir / "job_state.json"
    write_json_atomic(
        job_path,
        JobState(
            job_id=f"long-job-{short_name}",
            project_dir=str(project_dir.resolve()),
            source_video=str(video.resolve()),
            base_timeline_path=str(base_path.resolve()),
            edited_transcript_path=str(transcript.resolve()),
            scene_map_path="",
            completed_stages=["cut"],
            manifests={},
            layout_version=2,
        ),
    )
    result = create_short_project(
        output_dir=tmp_path / f"out_{short_name}",
        start_sec=0.0,
        end_sec=2.8,
        job_state_path=job_path,
        layout="full_face",
        short_name=short_name,
    )
    assert result.tracking_method == "scene_map_hint"
    assert result.tracking_mode == "scene_map_hint"
    assert result.speaker_cx_median == pytest.approx(0.64)
    assert "face_tracking_fallback_centered" not in result.warnings
    entry = result.segment_tracking[0]
    assert entry["tracking_mode"] == "scene_map_hint"
    assert entry["tracking_reason"] == (
        "inherited_scene_map_dominant_speaker_x"
    )
    assert entry["frames_decoded"] > 0
    assert entry["mean_luma"] > 0.0
    assert Path(result.kdenlive_path).is_file()
    short_job = read_json_model(Path(result.job_state_path), JobState)
    shorts_manifest = read_json_model(
        Path(short_job.manifests["shorts"]),
        StageManifest,
    )
    assert shorts_manifest.meta["tracking_mode"] != "center"
    manifest_segments = shorts_manifest.meta["segment_tracking"]
    assert manifest_segments[0]["frames_decoded"] >= 1


def test_three_shorts_with_exclude_windows_are_disjoint_on_180s(
    tmp_path: Path,
) -> None:
    job_path, transcript = _long_hook_job(tmp_path, seconds=180.0)
    _ = transcript
    exclude_windows: list[tuple[float, float]] = []
    windows: list[tuple[float, float]] = []
    for index in range(3):
        result = create_short_project(
            output_dir=tmp_path / f"out_{index}",
            job_state_path=job_path,
            layout="full_face",
            track_face=False,
            short_name=f"short_distinct_{index + 1}",
            exclude_windows=list(exclude_windows),
        )
        window = (float(result.start_sec), float(result.end_sec))
        windows.append(window)
        exclude_windows.append(window)
    for index, window in enumerate(windows):
        assert 20.0 <= window[1] - window[0] <= 55.0
        for other in windows[index + 1 :]:
            overlap = max(
                0.0,
                min(window[1], other[1]) - max(window[0], other[0]),
            )
            shorter = min(
                window[1] - window[0],
                other[1] - other[0],
            )
            assert overlap / shorter < 0.20, (window, other)


def test_broll_with_face_pip_parallel_preserves_order_and_cleans_tmp(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import threading
    import time

    import vf_shorts.pipeline as pipeline_module

    presenter = _make_video(
        tmp_path / "parallel_presenter.mp4",
        size="1280x720",
        seconds=3.0,
        color="blue",
    )
    broll = _make_video(
        tmp_path / "parallel_broll.mp4",
        size="1280x720",
        seconds=3.0,
        color="green",
    )
    transcript = _vertical_transcript(
        presenter,
        width=1280,
        height=720,
        duration=3.0,
    )
    clips = [
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=index * 30,
            source_in_frame=index * 30,
            duration_frames=30,
            av_group_key=f"cut-{index + 1}",
        )
        for index in range(3)
    ]
    base = BaseTimeline(
        source_video=str(presenter.resolve()),
        edited_duration_sec=3.0,
        profile=KdenliveProfile(
            width=1280,
            height=720,
            fps_num=30,
            fps_den=1,
        ),
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(presenter.resolve()),
                kind="video",
                duration_frames=90,
                width=1280,
                height=720,
                fps_num=30,
                fps_den=1,
            )
        ],
        tracks=[
            KdenliveTrackSpec(name="A1", kind="audio", clips=clips),
            KdenliveTrackSpec(name="V1", kind="video", clips=clips),
        ],
    )
    base_path = tmp_path / "parallel_base.json"
    write_json_atomic(base_path, base)
    job_path = tmp_path / "parallel_job.json"
    write_json_atomic(
        job_path,
        JobState(
            job_id="parallel_job",
            project_dir=str(tmp_path.resolve()),
            source_video=str(presenter.resolve()),
            base_video=str(presenter.resolve()),
            base_timeline_path=str(base_path.resolve()),
            edited_transcript_path=str(transcript.resolve()),
            completed_stages=["cut"],
            layout_version=2,
            aspect_preset="landscape_16_9",
        ),
    )
    original_prepare = pipeline_module._prepare_screen_split_clip
    lock = threading.Lock()
    state = {"active": 0, "peak": 0}

    def tracked_prepare(*args, **kwargs):
        with lock:
            state["active"] += 1
            state["peak"] = max(state["peak"], state["active"])
        try:
            time.sleep(0.05)
            return original_prepare(*args, **kwargs)
        finally:
            with lock:
                state["active"] -= 1

    monkeypatch.setattr(
        pipeline_module,
        "_prepare_screen_split_clip",
        tracked_prepare,
    )
    monkeypatch.setattr(pipeline_module.os, "cpu_count", lambda: 4)
    result = create_short_project(
        output_dir=tmp_path / "parallel_pip_out",
        start_sec=0.0,
        end_sec=3.0,
        job_state_path=job_path,
        layout="broll_with_face_pip",
        bottom_media_path=str(broll),
        track_face=False,
        short_name="short_pip_parallel",
        source_mode="from_long_job",
        pip_corner="top_right",
    )
    assert state["peak"] >= 2
    assert result.pip_segments_count == 3
    short_job = read_json_model(Path(result.job_state_path), JobState)
    manifest = read_json_model(
        Path(short_job.manifests["shorts"]),
        StageManifest,
    )
    pip_assets = [
        asset for asset in manifest.assets if "facepip" in asset.asset_id
    ]
    assert [asset.asset_id for asset in pip_assets] == [
        "short_pip_parallel_facepip_1",
        "short_pip_parallel_facepip_2",
        "short_pip_parallel_facepip_3",
    ]
    assert all(Path(asset.path).is_file() for asset in pip_assets)
    assert not list(Path(result.output_dir).rglob("*.tmp.*"))
    report = validate_kdenlive_file(Path(result.kdenlive_path))
    assert report["ok"] is True


def test_bottom_media_loop_36_6s_never_emits_sub_second_clip(
    tmp_path: Path,
) -> None:
    video = _make_video(
        tmp_path / "base36.mp4",
        size="640x360",
        seconds=36.6,
        audio=False,
    )
    transcript = _vertical_transcript(
        video,
        width=640,
        height=360,
        duration=36.6,
    )
    brolls = [
        _make_video(
            tmp_path / f"broll36_{index}.mp4",
            size="640x360",
            seconds=4.0,
            color=color,
            audio=False,
        )
        for index, color in enumerate(("green", "red", "yellow"))
    ]
    result = create_short_project(
        output_dir=tmp_path / "out_36_6",
        start_sec=0.0,
        end_sec=36.6,
        video_path=video,
        transcript_path=transcript,
        layout="split_screen",
        bottom_media_paths=[str(path) for path in brolls],
        track_face=False,
        short_name="short_rotating36",
    )
    payload = json.loads(
        Path(result.base_timeline_path).read_text(encoding="utf-8")
    )
    v2 = next(
        track for track in payload["tracks"] if track["name"] == "V2"
    )
    clips = v2["clips"]
    assert clips
    min_frames = int(round(1.0 * 30))
    cursor = 0
    for clip in clips:
        assert int(clip["duration_frames"]) >= min_frames
        assert int(clip["timeline_in_frame"]) == cursor
        cursor += int(clip["duration_frames"])
    assert cursor == int(round(36.6 * 30))
    report = validate_kdenlive_file(Path(result.kdenlive_path))
    assert report["ok"] is True


def test_broll_with_face_pip_places_facepip_in_upper_safe_area(
    tmp_path: Path,
) -> None:
    presenter = _make_video(
        tmp_path / "facepip_source.mp4",
        size="1280x720",
        seconds=3.0,
        color="blue",
        audio=False,
    )
    broll = _make_video(
        tmp_path / "facepip_broll.mp4",
        size="1280x720",
        seconds=3.0,
        color="green",
        audio=False,
    )
    transcript = _vertical_transcript(
        presenter,
        width=1280,
        height=720,
        duration=3.0,
    )
    result = create_short_project(
        output_dir=tmp_path / "out_facepip_safe",
        start_sec=0.0,
        end_sec=2.5,
        video_path=presenter,
        transcript_path=transcript,
        layout="broll_with_face_pip",
        bottom_media_path=str(broll),
        track_face=False,
        short_name="short_facepip_safe",
    )
    payload = json.loads(
        Path(result.base_timeline_path).read_text(encoding="utf-8")
    )
    v4 = next(
        track for track in payload["tracks"] if track["name"] == "V4"
    )
    assert v4["clips"]
    safe = safe_area_for("portrait_9_16")
    for clip in v4["clips"]:
        rect = clip["transform_keyframes"][0]
        assert int(rect["y"]) >= safe.top_px
        assert int(rect["y"]) + int(rect["height"]) <= 960
        assert int(rect["y"]) + int(rect["height"]) <= 900
        assert int(rect["y"]) < 1440
    first = v4["clips"][0]["transform_keyframes"][0]
    assert (
        int(first["x"]),
        int(first["y"]),
        int(first["width"]),
        int(first["height"]),
    ) == (596, 200, 324, 576)


def test_short_output_dir_collides_with_parent_job_is_rejected(
    tmp_path: Path,
) -> None:
    parent = tmp_path / "parent_project"
    parent.mkdir()
    job_path = parent / "job_state.json"
    write_json_atomic(
        job_path,
        JobState(
            job_id="parent-job",
            project_dir=str(parent.resolve()),
            source_video=str(parent / "source.mp4"),
            completed_stages=["cut"],
            layout_version=2,
        ),
    )
    before = sorted(path.name for path in parent.iterdir())
    with pytest.raises(
        ValueError,
        match="short_output_collides_with_parent_job",
    ):
        create_short_project(
            output_dir=parent,
            start_sec=0.0,
            end_sec=1.0,
            job_state_path=job_path,
            layout="full_face",
            track_face=False,
            short_name="short_collision",
        )
    assert sorted(path.name for path in parent.iterdir()) == before


def test_screen_speaker_split_without_screen_segments_keeps_v2_crop(
    tmp_path: Path,
) -> None:
    from vf_core.scene_map import SceneMap, SceneSegment

    video = _make_video(
        tmp_path / "no_screen_source.mp4",
        size="1280x720",
        seconds=3.0,
        color="blue",
        audio=False,
    )
    transcript_path = _vertical_transcript(
        video,
        width=1280,
        height=720,
        duration=3.0,
    )
    base = base_timeline_from_video(video)
    base_path = tmp_path / "base_timeline.json"
    write_json_atomic(base_path, base)
    scene_path = tmp_path / "scene_map.json"
    write_json_atomic(
        scene_path,
        SceneMap(
            source_video=str(video.resolve()),
            segments=[
                SceneSegment(
                    start_sec=0.0,
                    end_sec=3.0,
                    cx=0.5,
                    cy=0.4,
                    has_face=True,
                    is_screen_recording=False,
                )
            ],
        ),
    )
    job_path = tmp_path / "job_state.json"
    write_json_atomic(
        job_path,
        JobState(
            job_id="no-screen",
            project_dir=str((tmp_path / "parent").resolve()),
            source_video=str(video.resolve()),
            base_timeline_path=str(base_path.resolve()),
            edited_transcript_path=str(transcript_path.resolve()),
            scene_map_path=str(scene_path.resolve()),
            completed_stages=["cut"],
            layout_version=2,
        ),
    )
    result = create_short_project(
        output_dir=tmp_path / "out_no_screen",
        start_sec=0.0,
        end_sec=2.5,
        job_state_path=job_path,
        layout="screen_speaker_split",
        track_face=False,
        short_name="short_no_screen",
    )
    assert "screen_speaker_split_no_screen_segments_used_screen_crop" in result.warnings
    payload = json.loads(
        Path(result.base_timeline_path).read_text(encoding="utf-8")
    )
    tracks = {
        track["name"]: track
        for track in payload["tracks"]
        if track["kind"] == "video"
    }
    v1 = tracks["V1"]["clips"]
    v2 = tracks["V2"]["clips"]
    assert v1
    assert v2
    for clip in v1:
        assert clip.get("crop") is not None
        rect = clip["transform_keyframes"][0]
        assert (
            rect["x"],
            rect["y"],
            rect["width"],
            rect["height"],
        ) == (0, 0, 1080, 960)
    for clip in v2:
        assert clip.get("crop") is None
        rect = clip["transform_keyframes"][0]
        assert (
            rect["x"],
            rect["y"],
            rect["width"],
            rect["height"],
        ) == (0, 960, 1080, 960)
    assert validate_kdenlive_file(Path(result.kdenlive_path))["ok"] is True
    raw = Path(result.kdenlive_path).read_text(encoding="utf-8")
    assert "avfilter.crop" in raw
    assert "=0 0 1080 960" in raw
    from vf_core.results_audit import audit_kdenlive_xml

    xml_codes = {
        str(item.get("code") or "")
        for item in audit_kdenlive_xml(Path(result.kdenlive_path))
    }
    assert "split_screen_missing_crop" not in xml_codes


def test_broll_with_face_pip_uses_closer_centered_crop_and_drawbox_border(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import vf_shorts.pipeline as pipeline_module

    presenter = _make_video(
        tmp_path / "facepip_zoom_source.mp4",
        size="1920x1080",
        seconds=3.0,
        color="blue",
        audio=False,
    )
    broll = _make_video(
        tmp_path / "facepip_zoom_broll.mp4",
        size="1280x720",
        seconds=3.0,
        color="green",
        audio=False,
    )
    transcript = _vertical_transcript(
        presenter,
        width=1920,
        height=1080,
        duration=3.0,
    )
    captured_calls: list[dict[str, object]] = []
    captured_graphs: list[str] = []
    original_prepare = pipeline_module._prepare_screen_split_clip
    original_ffmpeg = pipeline_module.run_ffmpeg_safe

    def spy_prepare(*args: object, **kwargs: object):
        captured_calls.append(dict(kwargs))
        return original_prepare(*args, **kwargs)  # type: ignore[arg-type]

    def spy_ffmpeg(args: object, **kwargs: object):
        text = " ".join(str(item) for item in args)  # type: ignore[union-attr]
        if "drawbox=" in text:
            captured_graphs.append(text)
        return original_ffmpeg(args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(
        pipeline_module,
        "_prepare_screen_split_clip",
        spy_prepare,
    )
    monkeypatch.setattr(pipeline_module, "run_ffmpeg_safe", spy_ffmpeg)

    result = create_short_project(
        output_dir=tmp_path / "out_facepip_zoom",
        start_sec=0.0,
        end_sec=2.5,
        video_path=presenter,
        transcript_path=transcript,
        layout="broll_with_face_pip",
        bottom_media_path=str(broll),
        track_face=False,
        short_name="short_facepip_zoom",
    )
    assert result.pip_segments_count >= 1
    assert captured_calls
    call = captured_calls[0]
    assert call.get("border_color") == "#38BDF8"
    assert int(call.get("border_thickness") or 0) == 10
    assert call.get("border_outer_color") == "#0F172A"
    assert int(call.get("border_outer_thickness") or 0) == 3
    crop_rect = call["crop_rect"]
    assert isinstance(crop_rect, tuple)
    crop_w, crop_h, crop_x, crop_y = (int(value) for value in crop_rect)
    base_w, base_h, _base_x, _base_y = pipeline_module.compute_safe_face_crop(
        1920,
        1080,
        324,
        576,
        cx=0.5,
        cy=0.35,
        bw=0.22,
        bh=0.30,
    )
    assert crop_w < base_w and crop_h < base_h
    assert abs(crop_w / base_w - 1.0 / 1.35) <= 0.06
    assert abs(crop_w / crop_h - 324 / 576) <= 0.02
    assert abs((crop_x + crop_w / 2.0) / 1920 - 0.5) <= 0.03
    face_top = (0.35 - 0.30 / 2.0) * 1080
    assert abs((face_top - crop_y) / crop_h - 0.18) <= 0.03
    assert captured_graphs
    graph = captured_graphs[0]
    assert (
        "drawbox=x=0:y=0:w=iw:h=ih:color=#38BDF8@0.95:t=10"
        in graph
    )
    assert (
        "drawbox=x=0:y=0:w=iw:h=ih:color=#0F172A@0.70:t=3"
        in graph
    )
    assert validate_kdenlive_file(Path(result.kdenlive_path))["ok"] is True

    theme_job = JobState(
        job_id="theme-job",
        project_dir=str(tmp_path),
        source_video=str(presenter),
        channel_profile="canal_principal",
    )
    assert (
        pipeline_module._resolve_facepip_accent_color(theme_job)
        == "#F59E0B"
    )
    assert pipeline_module._resolve_facepip_accent_color(None) == "#38BDF8"


def test_verify_prepared_mkv_rejects_low_bitrate_mkv(
    tmp_path: Path,
) -> None:
    import vf_shorts.pipeline as pipeline_module

    bad = tmp_path / "corrupt_79kb.mkv"
    run_ffmpeg_safe(
        [
            find_ffmpeg(),
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=blue:s=320x180:d=10:r=30",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-crf",
            "40",
            "-pix_fmt",
            "yuv420p",
            str(bad),
        ],
        timeout=120.0,
        stage="shorts_corrupt_fixture",
    )
    assert bad.stat().st_size / 10.0 < 20_000.0
    ok, reason = pipeline_module._verify_prepared_mkv(bad, 10.0)
    assert ok is False
    assert "low_bitrate" in reason


def test_prepare_screen_split_clip_retries_with_precise_seek_and_fails_closed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import vf_shorts.pipeline as pipeline_module

    source = _make_video(
        tmp_path / "retry_source.mp4",
        size="640x360",
        seconds=4.0,
        color="blue",
        audio=False,
    )
    calls: list[list[str]] = []
    original_run = pipeline_module.run_ffmpeg_safe

    def spy_run(args, **kwargs):
        calls.append([str(item) for item in args])
        return original_run(args, **kwargs)

    monkeypatch.setattr(pipeline_module, "run_ffmpeg_safe", spy_run)
    dest = tmp_path / "prepared.mkv"
    result = pipeline_module._prepare_screen_split_clip(
        source,
        dest,
        source_in_sec=1.0,
        duration_sec=2.5,
        crop_rect=(320, 300, 100, 30),
        target_width=324,
        bottom_h=288,
        fps=30.0,
    )
    assert result == dest.resolve()
    assert len(calls) == 2
    first, second = calls
    assert first.count("-ss") == 1
    assert second.count("-ss") == 2
    input_index = second.index("-i")
    assert second[input_index - 2 : input_index] == ["-ss", "0.000000"]
    assert second[input_index + 2 : input_index + 4] == ["-ss", "1.000000"]
    assert "libx264" in second
    assert second[second.index("-preset") + 1] == "fast"
    assert second[second.index("-crf") + 1] == "20"
    ok, reason = pipeline_module._verify_prepared_mkv(result, 2.5)
    assert ok is True, reason


def test_split_screen_v2_392s_has_no_tail_stub_below_180s(
    tmp_path: Path,
) -> None:
    video = _make_video(
        tmp_path / "tail_base.mp4",
        size="640x360",
        seconds=39.2,
        audio=False,
    )
    transcript = _vertical_transcript(
        video,
        width=640,
        height=360,
        duration=39.2,
    )
    brolls = [
        _make_video(
            tmp_path / f"tail_broll_{index}.mp4",
            size="640x360",
            seconds=4.0,
            color=color,
            audio=False,
        )
        for index, color in enumerate(("green", "red", "yellow"))
    ]
    result = create_short_project(
        output_dir=tmp_path / "out_tail_392",
        start_sec=0.0,
        end_sec=39.2,
        video_path=video,
        transcript_path=transcript,
        layout="split_screen",
        bottom_media_paths=[str(path) for path in brolls],
        track_face=False,
        short_name="short_tail_392",
        target_width=720,
        target_height=1280,
    )
    payload = json.loads(
        Path(result.base_timeline_path).read_text(encoding="utf-8")
    )
    v2 = next(
        track for track in payload["tracks"] if track["name"] == "V2"
    )
    clips = v2["clips"]
    assert clips
    min_frames = int(math.ceil(1.80 * 30.0 - 1e-9))
    assert int(clips[-1]["duration_frames"]) >= min_frames
    cursor = 0
    for clip in clips:
        assert int(clip["timeline_in_frame"]) == cursor
        cursor += int(clip["duration_frames"])
    assert cursor == int(round(39.2 * 30.0))
    assert validate_kdenlive_file(Path(result.kdenlive_path))["ok"] is True


def test_phase2_standalone_vertical_reports_native_portrait_frames(
    tmp_path: Path,
) -> None:
    video = _make_video(
        tmp_path / "phase2_vertical.mp4",
        size="720x1280",
        seconds=3.0,
        color="blue",
        audio=False,
    )
    transcript = _vertical_transcript(
        video,
        width=720,
        height=1280,
        duration=3.0,
    )
    result = create_short_project(
        output_dir=tmp_path / "phase2_native_out",
        start_sec=0.0,
        end_sec=2.8,
        video_path=video,
        transcript_path=transcript,
        layout="full_face",
        track_face=False,
        short_name="short_standalone_9x16",
        source_mode="standalone_vertical",
    )
    assert result.tracking_mode in {"native_portrait", "face_detected", "face"}
    assert result.tracking_mode == "native_portrait"
    assert result.segment_tracking
    assert all(
        int(entry.get("frames_decoded") or 0) >= 1
        for entry in result.segment_tracking
    )
    assert all(
        entry.get("tracking_mode") == "native_portrait"
        for entry in result.segment_tracking
    )
    assert "face_tracking_fallback_centered" not in result.warnings
    short_job = read_json_model(Path(result.job_state_path), JobState)
    manifest = read_json_model(
        Path(short_job.manifests["shorts"]),
        StageManifest,
    )
    assert manifest.meta["tracking_mode"] == "native_portrait"
    assert manifest.meta["segment_tracking"][0]["frames_decoded"] >= 1


def test_phase2_derived_assets_have_complete_attributions(
    tmp_path: Path,
) -> None:
    from vf_core.validator import validate_final_project

    presenter = _make_video(
        tmp_path / "phase2_presenter.mp4",
        size="1280x720",
        seconds=3.0,
        color="blue",
        audio=False,
    )
    broll = _make_video(
        tmp_path / "phase2_broll.mp4",
        size="640x360",
        seconds=3.0,
        color="green",
        audio=False,
    )
    transcript = _vertical_transcript(
        presenter,
        width=1280,
        height=720,
        duration=3.0,
    )
    base = base_timeline_from_video(presenter)
    base_path = tmp_path / "phase2_base.json"
    write_json_atomic(base_path, base)
    manifest_path = tmp_path / "manifests" / "broll.json"
    write_json_atomic(
        manifest_path,
        StageManifest(
            stage="broll",
            base_video=str(presenter.resolve()),
            assets=[
                AssetEntry(
                    asset_id="catalog_broll",
                    stage="broll",
                    kind="video",
                    path=str(broll.resolve()),
                    start_sec=0.0,
                    end_sec=2.8,
                    duration_sec=2.8,
                    provider="wikimedia",
                    creator="Catalog Author",
                    license="CC-BY-4.0",
                    license_version="4.0",
                    source_url="https://example.com/broll-source",
                )
            ],
            created_at_utc="2026-12-24T00:00:00Z",
        ),
    )
    job_path = tmp_path / "phase2_job.json"
    write_json_atomic(
        job_path,
        JobState(
            job_id="phase2_attr_job",
            project_dir=str(tmp_path.resolve()),
            source_video=str(presenter.resolve()),
            base_timeline_path=str(base_path.resolve()),
            edited_transcript_path=str(transcript.resolve()),
            completed_stages=["cut"],
            manifests={"broll": str(manifest_path.resolve())},
            layout_version=2,
        ),
    )
    result = create_short_project(
        output_dir=tmp_path / "phase2_attr_out",
        start_sec=0.0,
        end_sec=2.8,
        job_state_path=job_path,
        layout="broll_with_face_pip",
        track_face=False,
        short_name="short_derived_9x16",
    )
    short_job = read_json_model(Path(result.job_state_path), JobState)
    manifest = read_json_model(
        Path(short_job.manifests["shorts"]),
        StageManifest,
    )
    facepip_assets = [
        asset for asset in manifest.assets if "facepip" in asset.asset_id
    ]
    bottom_assets = [
        asset for asset in manifest.assets if "bottom" in asset.asset_id
    ]
    assert facepip_assets
    assert bottom_assets
    for asset in facepip_assets:
        assert asset.provider == "self_aroll"
        assert asset.creator == "Original Recording"
        assert asset.license == "original_creator"
        assert asset.provider and asset.license and asset.creator
    for asset in bottom_assets:
        assert asset.provider == "wikimedia"
        assert asset.creator == "Catalog Author"
        assert asset.license == "CC-BY-4.0"
        assert asset.source_url == "https://example.com/broll-source"
    report = validate_final_project(
        Path(result.kdenlive_path),
        Path(result.job_state_path),
        output_dir=Path(result.output_dir),
        write_reports=True,
    )
    assert report["attributions_complete"] is True
    assert report["incomplete_attributions"] == []
    assert Path(str(report["credits_path"])).is_file()


def test_phase2_layout_auto_uses_screen_split_and_explicit_records_note(
    tmp_path: Path,
) -> None:
    from vf_core.scene_map import SceneMap, SceneSegment

    video = _make_video(
        tmp_path / "phase2_corner.mp4",
        size="1280x720",
        seconds=3.0,
        color="blue",
        audio=False,
    )
    transcript = _vertical_transcript(
        video,
        width=1280,
        height=720,
        duration=3.0,
    )
    base = base_timeline_from_video(video)
    base_path = tmp_path / "phase2_corner_base.json"
    write_json_atomic(base_path, base)
    scene_path = tmp_path / "phase2_corner_scene.json"
    write_json_atomic(
        scene_path,
        SceneMap(
            source_video=str(video.resolve()),
            segments=[
                SceneSegment(
                    start_sec=0.0,
                    end_sec=3.0,
                    cx=0.88,
                    cy=0.20,
                    bw=0.12,
                    bh=0.20,
                    has_face=True,
                    in_corner=True,
                    is_screen_recording=False,
                )
            ],
            dominant_speaker_x=0.88,
        ),
    )
    job_path = tmp_path / "phase2_corner_job.json"
    write_json_atomic(
        job_path,
        JobState(
            job_id="phase2_layout_job",
            project_dir=str(tmp_path.resolve()),
            source_video=str(video.resolve()),
            base_timeline_path=str(base_path.resolve()),
            edited_transcript_path=str(transcript.resolve()),
            scene_map_path=str(scene_path.resolve()),
            completed_stages=["cut"],
            manifests={},
            layout_version=2,
        ),
    )
    auto_result = create_short_project(
        output_dir=tmp_path / "phase2_auto_out",
        start_sec=0.0,
        end_sec=2.8,
        job_state_path=job_path,
        layout="auto",
        track_face=True,
        short_name="short_auto_corner",
    )
    note = "pip_corner_face_detected_consider_screen_speaker_split"
    assert auto_result.layout == "screen_speaker_split"
    assert note not in auto_result.warnings
    auto_job = read_json_model(Path(auto_result.job_state_path), JobState)
    auto_manifest = read_json_model(
        Path(auto_job.manifests["shorts"]),
        StageManifest,
    )
    assert auto_manifest.meta["layout"] == "screen_speaker_split"
    assert note not in auto_manifest.meta.get("layout_notes", [])

    forced_result = create_short_project(
        output_dir=tmp_path / "phase2_forced_out",
        start_sec=0.0,
        end_sec=2.8,
        job_state_path=job_path,
        layout="full_face",
        track_face=True,
        short_name="short_forced_corner",
    )
    assert forced_result.layout == "full_face"
    assert note not in forced_result.warnings
    assert note in forced_result.layout_notes
    forced_job = read_json_model(Path(forced_result.job_state_path), JobState)
    forced_manifest = read_json_model(
        Path(forced_job.manifests["shorts"]),
        StageManifest,
    )
    assert note in forced_manifest.meta.get("layout_notes", [])
