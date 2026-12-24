from __future__ import annotations

import ast
import math
import statistics
import sys
from pathlib import Path

import pytest
from PIL import Image, ImageDraw
from vf_core.contracts import (
    EditedSentence,
    EditedTranscript,
    EditedWord,
)
from vf_core.envelope import BaseTimeline
from vf_core.ffmpeg import find_ffmpeg, run_ffmpeg_safe
from vf_core.kdenlive import (
    KdenliveAsset,
    KdenliveClipItem,
    KdenliveProfile,
    KdenliveTrackSpec,
)

import vf_shorts
from vf_shorts import face_tracker
from vf_shorts.face_tracker import (
    build_smoothed_crop_keyframes,
    track_speaker,
    track_speaker_centers,
    track_speaker_centers_from_segments,
    track_speaker_from_segments_detailed,
)
from vf_shorts.hook_selector import (
    _ends_with_dangling_token,
    suggest_short_hooks,
)
from vf_shorts.models import FaceTrackPoint
from vf_shorts.pipeline import (
    slice_base_timeline,
    slice_edited_transcript,
)

ROOT = Path(__file__).resolve().parents[1]
_ALLOWED_THIRD_PARTY = {
    "cv2",
    "fastmcp",
    "numpy",
    "PIL",
    "pydantic",
    "vf_core",
}


def _sentence(
    sentence_id: int,
    start: float,
    end: float,
    text: str,
) -> EditedSentence:
    tokens = text.split()
    share = (end - start) / len(tokens)
    words = [
        EditedWord(
            word=token,
            edited_start_sec=start + index * share,
            edited_end_sec=start + (index + 1) * share,
            source_start_sec=start + index * share,
            source_end_sec=start + (index + 1) * share,
        )
        for index, token in enumerate(tokens)
    ]
    return EditedSentence(
        id=sentence_id,
        edited_start_sec=start,
        edited_end_sec=end,
        source_start_sec=start,
        source_end_sec=end,
        text=text,
        words=words,
    )


def _transcript(
    sentences: list[EditedSentence],
    *,
    duration: float,
) -> EditedTranscript:
    return EditedTranscript(
        source_video="/tmp/source.mp4",
        width=1920,
        height=1080,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=duration,
        sentences=sentences,
    )


def test_shorts_isolated_from_sibling_packages() -> None:
    source_dir = Path(vf_shorts.__file__).parent
    for path in sorted(source_dir.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            modules: list[str] = []
            if isinstance(node, ast.Import):
                modules = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                modules = [node.module]
            for module in modules:
                top = module.split(".", 1)[0]
                assert top not in {
                    "vf_cut",
                    "vf_captions",
                    "vf_broll",
                    "vf_audio",
                    "torch",
                }
                assert top in sys.stdlib_module_names or top in _ALLOWED_THIRD_PARTY, (
                    f"{path}:{module}"
                )


def test_suggest_short_hooks_long_video() -> None:
    texts = [
        "cidade à noite com 3 carros",
        "linha calma do roteiro aqui",
        "Atenção: segredo importante!",
        "o projeto segue em linha reta",
        "mais 42 resultados finais agora",
    ]
    sentences = [
        _sentence(index, index * 5.0, index * 5.0 + 4.0, texts[index % 5]) for index in range(36)
    ]
    transcript = _transcript(sentences, duration=180.0)
    hooks = suggest_short_hooks(transcript, max_hooks=5)
    assert len(hooks) >= 3
    assert hooks == sorted(hooks, key=lambda item: item.start_sec)
    for hook in hooks:
        assert 25.0 <= hook.duration_sec <= 55.0
        assert hook.recommended_layout in {
            "full_face",
            "split_screen",
            "screen_speaker_split",
        }
        assert hook.text
    for previous, following in zip(hooks, hooks[1:], strict=False):
        assert following.start_sec >= previous.end_sec


def test_suggest_short_hooks_short_videos() -> None:
    short = _transcript(
        [
            _sentence(0, 0.0, 6.0, "gancho inicial forte aqui"),
            _sentence(1, 7.0, 13.0, "desenvolvimento do tema agora"),
            _sentence(2, 14.0, 20.0, "fechamento com resultado final"),
        ],
        duration=20.0,
    )
    hooks = suggest_short_hooks(short)
    assert len(hooks) == 1
    # Adapted min duration (12 s) for short videos: shortest valid
    # whole-sentence window wins over the whole 20 s video.
    assert hooks[0].duration_sec >= 12.0

    tiny = _transcript(
        [_sentence(0, 0.0, 5.0, "frase curta demais")],
        duration=5.0,
    )
    assert suggest_short_hooks(tiny) == []


def test_smoothed_keyframes_deadzone_ema_and_cap() -> None:
    jitter = [
        FaceTrackPoint(time_sec=index * 0.5, cx=0.50 + (0.02 if i % 2 else -0.02), cy=0.5)
        for index, i in enumerate(range(20))
    ]
    keyframes = build_smoothed_crop_keyframes(
        jitter,
        duration_sec=10.0,
        fps_num=30,
        fps_den=1,
        source_width=1920,
        source_height=1080,
        target_width=1080,
        target_height=1920,
    )
    xs = {int(item["x"]) for item in keyframes}  # type: ignore[arg-type]
    assert len(xs) == 1

    moving = [
        FaceTrackPoint(time_sec=index * 0.5, cx=0.2 + index * 0.05, cy=0.5) for index in range(13)
    ]
    moving_keyframes = build_smoothed_crop_keyframes(
        moving,
        duration_sec=10.0,
        fps_num=30,
        fps_den=1,
        source_width=1920,
        source_height=1080,
        target_width=1080,
        target_height=1920,
    )
    moving_xs = [int(item["x"]) for item in moving_keyframes]  # type: ignore[arg-type]
    assert moving_xs == sorted(moving_xs, reverse=True)
    assert all(
        int(item["x"]) >= 1080 - int(item["width"])  # type: ignore[arg-type]
        for item in moving_keyframes
    )

    many = [
        FaceTrackPoint(
            time_sec=index * 0.1,
            cx=0.3 if index % 2 else 0.7,
            cy=0.5,
        )
        for index in range(200)
    ]
    capped = build_smoothed_crop_keyframes(
        many,
        duration_sec=20.0,
        fps_num=30,
        fps_den=1,
        source_width=1920,
        source_height=1080,
        target_width=1080,
        target_height=1920,
    )
    offsets = [int(item["frame_offset"]) for item in capped]  # type: ignore[arg-type]
    assert len(capped) <= 25
    assert offsets == sorted(set(offsets))
    assert offsets[0] == 0
    assert max(offsets) < 600

    empty = build_smoothed_crop_keyframes(
        [],
        duration_sec=5.0,
        fps_num=30,
        fps_den=1,
        source_width=1920,
        source_height=1080,
        target_width=1080,
        target_height=1920,
    )
    assert len(empty) == 1
    assert int(empty[0]["width"]) > 1080  # type: ignore[arg-type]


def _make_testsrc(path: Path) -> Path:
    ffmpeg = find_ffmpeg()
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=640x360:rate=30:duration=3",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=48000:duration=3",
            "-shortest",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            str(path),
        ],
        timeout=120.0,
        stage="shorts_tracker_video",
    )
    return path


def test_track_speaker_centers_runs_on_real_video(tmp_path: Path) -> None:
    video = _make_testsrc(tmp_path / "tracker.mp4")
    points = track_speaker_centers(video, 0.0, 3.0)
    assert isinstance(points, list)
    for point in points:
        assert 0.0 <= point.cx <= 1.0
        assert 0.0 <= point.cy <= 1.0
        assert 0.0 <= point.time_sec <= 3.0


def _base_multi_clip() -> BaseTimeline:
    profile = KdenliveProfile(
        width=1920,
        height=1080,
        fps_num=30,
        fps_den=1,
    )
    asset = KdenliveAsset(
        asset_id="source",
        path="/tmp/source.mp4",
        kind="video",
        duration_frames=300,
        width=1920,
        height=1080,
        fps_num=30,
        fps_den=1,
    )
    clips = [
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=0,
            source_in_frame=100,
            duration_frames=60,
            av_group_key="cut-1",
        ),
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=60,
            source_in_frame=200,
            duration_frames=60,
            av_group_key="cut-2",
        ),
    ]
    return BaseTimeline(
        source_video="/tmp/source.mp4",
        edited_duration_sec=4.0,
        profile=profile,
        assets=[asset],
        tracks=[
            KdenliveTrackSpec(name="A1", kind="audio", clips=clips),
            KdenliveTrackSpec(name="V1", kind="video", clips=clips),
        ],
    )


def test_slice_base_timeline_and_transcript() -> None:
    sliced = slice_base_timeline(_base_multi_clip(), 1.0, 3.0)
    assert sliced.edited_duration_sec == pytest.approx(2.0)
    assert (sliced.profile.width, sliced.profile.height) == (1080, 1920)
    for track in sliced.tracks:
        assert len(track.clips) == 2
        assert track.clips[0].timeline_in_frame == 0
        assert track.clips[0].source_in_frame == 130
        assert track.clips[0].duration_frames == 30
        assert track.clips[1].timeline_in_frame == 30

    transcript = _transcript(
        [
            _sentence(0, 0.0, 2.0, "antes da janela aqui"),
            _sentence(1, 2.0, 4.0, "dentro da janela agora"),
        ],
        duration=4.0,
    )
    sliced_transcript = slice_edited_transcript(transcript, 1.0, 3.0)
    assert len(sliced_transcript.sentences) == 2
    first = sliced_transcript.sentences[0]
    assert first.edited_start_sec == 0.0
    assert first.source_start_sec == 0.0
    second = sliced_transcript.sentences[1]
    assert second.edited_start_sec == pytest.approx(1.0)
    assert second.source_start_sec == pytest.approx(2.0)
    assert sliced_transcript.edited_duration_sec == pytest.approx(2.0)


def _make_black_then_white(path: Path) -> Path:
    ffmpeg = find_ffmpeg()
    path.parent.mkdir(parents=True, exist_ok=True)
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=black:s=640x360:d=4:r=30",
            "-f",
            "lavfi",
            "-i",
            "color=c=white:s=640x360:d=4:r=30",
            "-filter_complex",
            "[0:v][1:v]concat=n=2:v=1:a=0",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            str(path),
        ],
        timeout=120.0,
        stage="shorts_segments_video",
    )
    return path


class _BrightnessCascade:
    def empty(self) -> bool:
        return False

    def detectMultiScale(self, gray, **_kwargs):
        if float(gray.mean()) > 128:
            return [(10, 10, 80, 80)]
        return []


def test_track_from_segments_samples_source_and_remaps(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    video = _make_black_then_white(tmp_path / "bw.mp4")
    monkeypatch.setattr(
        face_tracker.cv2,
        "CascadeClassifier",
        lambda _path: _BrightnessCascade(),
    )

    points = track_speaker_centers_from_segments(
        video,
        [
            {
                "source_start_sec": 4.0,
                "source_end_sec": 6.0,
                "edited_start_sec": 0.0,
                "duration_sec": 2.0,
            },
            {
                "source_start_sec": 0.0,
                "source_end_sec": 2.0,
                "edited_start_sec": 2.0,
                "duration_sec": 2.0,
            },
        ],
    )

    # White source segment (4-6s) remapped to edited [0,2]; the black
    # segment contributes nothing. Sampling edited-as-source [0,4]
    # would find no faces at all.
    assert points
    assert all(point.time_sec < 2.0 for point in points)
    assert track_speaker_centers_from_segments(video, []) == []


def test_hooks_never_end_with_dangling_token() -> None:
    texts = [
        "gancho inicial forte aqui",
        "desenvolvimento calmo do tema",
        "resultado importante revelado",
        "detalhe curioso do processo",
        "contexto completo da historia",
        "ultima frase termina ou",
    ]
    sentences = [
        _sentence(index, index * 7.0, index * 7.0 + 6.0, text) for index, text in enumerate(texts)
    ]
    transcript = _transcript(sentences, duration=42.0)

    hooks = suggest_short_hooks(transcript, max_hooks=5)

    assert hooks
    for hook in hooks:
        assert not _ends_with_dangling_token(hook.text)


def test_hooks_adapt_min_duration_on_short_video() -> None:
    sentences = [
        _sentence(
            index,
            index * 7.0,
            index * 7.0 + 6.0,
            f"linha calma numero {index} importante",
        )
        for index in range(10)
    ]
    transcript = _transcript(sentences, duration=60.0)

    hooks = suggest_short_hooks(transcript, max_hooks=3)

    assert len(hooks) == 3
    for hook in hooks:
        assert hook.duration_sec >= 12.0
        assert not _ends_with_dangling_token(hook.text)
    for previous, following in zip(hooks, hooks[1:], strict=False):
        assert following.start_sec >= previous.end_sec
    with pytest.raises(ValueError, match="invalid_short_bounds"):
        slice_base_timeline(_base_multi_clip(), 3.0, 3.0)


class _EmptyCascade:
    def empty(self) -> bool:
        return False

    def detectMultiScale(self, gray, **_kwargs):
        return []


def test_motion_centroid_displaced_speaker_when_haar_empty(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    frames_dir = tmp_path / "frames"
    frames_dir.mkdir()
    for index in range(30):
        tsec = index / 10.0
        x = 360 + int(40 * math.sin(2 * math.pi * tsec / 2.0))
        image = Image.new("RGB", (640, 360), (0, 0, 0))
        draw = ImageDraw.Draw(image)
        draw.rectangle([x, 60, x + 90, 150], fill=(255, 255, 255))
        image.save(frames_dir / f"frame{index:03d}.png")
    video = tmp_path / "moving.mp4"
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
        stage="shorts_motion_video",
    )
    monkeypatch.setattr(
        face_tracker.cv2,
        "CascadeClassifier",
        lambda _path: _EmptyCascade(),
    )

    points, method, segment_tracking = track_speaker_from_segments_detailed(
        video,
        [
            {
                "source_start_sec": 0.0,
                "source_end_sec": 3.0,
                "edited_start_sec": 0.0,
                "duration_sec": 3.0,
            }
        ],
    )

    assert method == "motion_centroid"
    assert segment_tracking[0]["tracking_method"] == "motion_centroid"
    assert segment_tracking[0]["tracking_mode"] == "saliency"
    assert segment_tracking[0]["tracking_reason"] == "motion_saliency"
    assert segment_tracking[0]["reason"] == "saliency_fallback"
    assert segment_tracking[0]["fallback_used"] is False
    assert points
    median_cx = statistics.median(point.cx for point in points)
    assert median_cx == pytest.approx(0.65, abs=0.06)
    for point in points:
        assert 0.20 <= point.cx <= 0.80


def test_manual_hint_and_centered_fallback_tracker() -> None:
    points, method = track_speaker(
        Path("/tmp/does-not-exist.mp4"),
        0.0,
        2.0,
        speaker_x_hint=0.62,
    )
    assert method == "manual_hint"
    assert points
    assert all(point.cx == pytest.approx(0.62) for point in points)

    with pytest.raises(ValueError, match="invalid_speaker_x_hint"):
        track_speaker(
            Path("/tmp/does-not-exist.mp4"),
            0.0,
            2.0,
            speaker_x_hint=1.4,
        )


def test_static_video_without_face_is_centered_fallback(
    tmp_path: Path,
) -> None:
    video = tmp_path / "static.mp4"
    run_ffmpeg_safe(
        [
            find_ffmpeg(),
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=black:s=640x360:d=2:r=30",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            str(video),
        ],
        timeout=120.0,
        stage="shorts_static_video",
    )

    points, method = track_speaker(video, 0.0, 2.0)

    assert points == []
    assert method == "centered_fallback"
    detail_points, detail_method, tracking = (
        track_speaker_from_segments_detailed(
            video,
            [
                {
                    "source_start_sec": 0.0,
                    "source_end_sec": 2.0,
                    "edited_start_sec": 0.0,
                    "duration_sec": 2.0,
                }
            ],
        )
    )
    assert detail_points == []
    assert detail_method == "centered_fallback"
    assert tracking[0]["tracking_mode"] == "center"
    assert tracking[0]["tracking_reason"] == "static_frame_center"
    assert tracking[0]["fallback_used"] is True
    assert tracking[0]["frames_decoded"] > 0
    assert tracking[0]["mean_luma"] >= 0.0
    assert tracking[0]["reason"]
    assert tracking[0]["suggested_speaker_x_hint"] == pytest.approx(0.5)
    assert tracking[0]["manual_hint"]


class _CornerOnlyCascade:
    """Face-like hit only inside upscaled corner crops (small images)."""

    def empty(self) -> bool:
        return False

    def detectMultiScale(self, gray, **_kwargs):
        if gray.shape[1] < 700 and float(gray.mean()) > 15:
            return [(300, 120, 70, 70)]
        return []


def test_corner_facecam_top_right_detected(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    video = tmp_path / "pip.mp4"
    run_ffmpeg_safe(
        [
            find_ffmpeg(),
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=black:s=640x360:d=3:r=30",
            "-vf",
            "drawbox=x=520:y=20:w=100:h=90:color=white:t=fill",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            str(video),
        ],
        timeout=120.0,
        stage="shorts_corner_video",
    )
    monkeypatch.setattr(
        face_tracker.cv2,
        "CascadeClassifier",
        lambda _path: _CornerOnlyCascade(),
    )

    points, method = track_speaker(video, 0.0, 3.0)

    assert method == "corner_facecam"
    assert points
    median_cx = statistics.median(point.cx for point in points)
    median_cy = statistics.median(point.cy for point in points)
    assert median_cx == pytest.approx(0.85, abs=0.06)
    assert median_cy == pytest.approx(0.20, abs=0.07)


def test_segment_tracking_two_segments_breakdown(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    video = _make_black_then_white(tmp_path / "bw_segments.mp4")
    monkeypatch.setattr(
        face_tracker.cv2,
        "CascadeClassifier",
        lambda _path: _BrightnessCascade(),
    )

    points, method, segment_tracking = track_speaker_from_segments_detailed(
        video,
        [
            {
                "source_start_sec": 4.0,
                "source_end_sec": 6.0,
                "edited_start_sec": 0.0,
                "duration_sec": 2.0,
            },
            {
                "source_start_sec": 0.0,
                "source_end_sec": 2.0,
                "edited_start_sec": 2.0,
                "duration_sec": 2.0,
            },
        ],
    )

    assert points
    assert method == "haar_face"
    assert len(segment_tracking) == 2
    assert segment_tracking[0]["tracking_method"] == "haar_face"
    assert segment_tracking[0]["points"] > 0
    assert segment_tracking[0]["cx_median"] is not None
    assert segment_tracking[1]["tracking_method"] == ("centered_fallback")
    assert segment_tracking[1]["points"] == 0
    assert segment_tracking[0]["reason"] == "detected"
    assert segment_tracking[0]["fallback_used"] is False
    assert segment_tracking[1]["fallback_used"] is True


def _hook_sentence(
    sid: int,
    start: float,
    end: float,
    text: str,
) -> EditedSentence:
    tokens = text.split()
    step = (end - start) / max(1, len(tokens))
    return EditedSentence(
        id=sid,
        edited_start_sec=start,
        edited_end_sec=end,
        source_start_sec=start,
        source_end_sec=end,
        text=text,
        words=[
            EditedWord(
                word=token,
                edited_start_sec=start + index * step,
                edited_end_sec=start + (index + 1) * step,
                source_start_sec=start + index * step,
                source_end_sec=start + (index + 1) * step,
            )
            for index, token in enumerate(tokens)
        ],
    )


def test_hooks_reject_prepositional_fragment_end() -> None:
    transcript = EditedTranscript(
        source_video="/tmp/source.mp4",
        width=1920,
        height=1080,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=36.0,
        sentences=[
            _hook_sentence(0, 0.0, 12.0, "frase completa um aqui mesmo"),
            _hook_sentence(1, 12.0, 24.0, "outra frase completa dois agora"),
            _hook_sentence(2, 24.0, 36.0, "com Teams"),
        ],
    )
    hooks = suggest_short_hooks(transcript)
    assert hooks
    assert all(not hook.text.endswith("com Teams") for hook in hooks)
    assert any(hook.end_sec == pytest.approx(24.0) for hook in hooks)


def test_face_tracker_ffmpeg_fallback_skin_diagnostics(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    video = tmp_path / "skin.mp4"
    run_ffmpeg_safe(
        [
            find_ffmpeg(),
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=black:s=640x360:d=3:r=10",
            "-vf",
            "drawbox=x=220:y=30:w=200:h=150:color=0xD9A066:t=fill",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(video),
        ],
        timeout=120.0,
        stage="shorts_skin_video",
    )

    class _UnopenedCapture:
        def __init__(self, *_args: object, **_kwargs: object) -> None:
            pass

        def isOpened(self) -> bool:
            return False

        def release(self) -> None:
            pass

    monkeypatch.setattr(face_tracker.cv2, "VideoCapture", _UnopenedCapture)
    points, method, segment_tracking = track_speaker_from_segments_detailed(
        video,
        [
            {
                "source_start_sec": 0.0,
                "source_end_sec": 3.0,
                "edited_start_sec": 0.0,
                "duration_sec": 3.0,
            }
        ],
    )
    assert method == "skin_region"
    assert points
    entry = segment_tracking[0]
    assert entry["tracking_method"] == "skin_region"
    assert entry["frames_decoded"] > 0
    # v1.5 contract: fallback_used only for centered_fallback.
    assert entry["fallback_used"] is False
    assert entry["mean_luma"] >= 12.0
    assert entry["reason"] == "skin_region_fallback"
    assert entry["suggested_speaker_x_hint"] == pytest.approx(0.5, abs=0.15)
    assert entry["manual_hint"] == ""


def test_face_tracker_fallback_single_spawn_and_cascade_cache(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    video = tmp_path / "skin_one_spawn.mp4"
    run_ffmpeg_safe(
        [
            find_ffmpeg(),
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=black:s=640x360:d=3:r=10",
            "-vf",
            "drawbox=x=220:y=30:w=200:h=150:color=0xD9A066:t=fill",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(video),
        ],
        timeout=120.0,
        stage="shorts_skin_one_spawn_video",
    )

    class _UnopenedCapture:
        def __init__(self, *_args: object, **_kwargs: object) -> None:
            pass

        def isOpened(self) -> bool:
            return False

        def release(self) -> None:
            pass

    monkeypatch.setattr(face_tracker.cv2, "VideoCapture", _UnopenedCapture)
    fallback_calls = {"count": 0}
    original_decode = face_tracker.decode_video_frame_rgb

    def counting_decode(*args, **kwargs):
        fallback_calls["count"] += 1
        return original_decode(*args, **kwargs)

    monkeypatch.setattr(
        face_tracker,
        "decode_video_frame_rgb",
        counting_decode,
    )
    points, method, _tracking = track_speaker_from_segments_detailed(
        video,
        [
            {
                "source_start_sec": 0.0,
                "source_end_sec": 3.0,
                "edited_start_sec": 0.0,
                "duration_sec": 3.0,
            }
        ],
    )
    assert method == "skin_region"
    assert points
    assert 1 <= fallback_calls["count"] <= 4

    first = face_tracker._load_cascade("haarcascade_frontalface_default.xml")
    second = face_tracker._load_cascade("haarcascade_frontalface_default.xml")
    assert first is not None
    assert first is second
    face_tracker._load_cascade.cache_clear()
    reloaded = face_tracker._load_cascade("haarcascade_frontalface_default.xml")
    assert reloaded is not None


def test_compute_safe_face_crop_keeps_face_inside_at_edges() -> None:
    from vf_shorts.face_tracker import compute_safe_face_crop

    def _contained(cx, cy, bw, bh, *, tight=False, sw=1280, sh=720):
        crop_w, crop_h, crop_x, crop_y = compute_safe_face_crop(
            sw,
            sh,
            1080,
            1920,
            cx=cx,
            cy=cy,
            bw=bw,
            bh=bh,
            tight_head=tight,
        )
        face_left = (cx - bw / 2) * sw
        face_right = (cx + bw / 2) * sw
        face_top = (cy - bh / 2) * sh
        face_bottom = (cy + bh / 2) * sh
        assert 0 <= crop_x and crop_x + crop_w <= sw
        assert 0 <= crop_y and crop_y + crop_h <= sh
        assert crop_x <= face_left
        assert crop_x + crop_w >= face_right
        assert crop_y <= face_top
        assert crop_y + crop_h >= face_bottom
        # Width factor 1.8x face margin, capped by the full-height
        # crop the target aspect allows in this source.
        max_feasible_w = min(bw * sw * 1.8, sh * (1080 / 1920))
        assert crop_w >= max_feasible_w - 1
        return crop_w, crop_h, crop_x, crop_y

    # Face near the right edge (plan case).
    _contained(0.88, 0.45, 0.14, 0.30)
    _contained(0.88, 0.45, 0.14, 0.30, tight=True)
    # Corners and bottom edge.
    _contained(0.06, 0.12, 0.10, 0.20)
    _contained(0.94, 0.80, 0.10, 0.25)
    _contained(0.50, 0.75, 0.25, 0.35)


def test_face_track_point_size_defaults_and_corner() -> None:
    from vf_shorts.face_tracker import _is_corner_position
    from vf_shorts.models import FaceTrackPoint

    point = FaceTrackPoint(time_sec=0.0, cx=0.5, cy=0.5)
    assert point.bw == 0.0
    assert point.bh == 0.0
    assert point.in_corner is False
    assert _is_corner_position(0.85, 0.15, 0.18) is True
    assert _is_corner_position(0.85, 0.15, 0.30) is False
    assert _is_corner_position(0.50, 0.15, 0.18) is False


def test_suggest_short_hooks_screen_terms_pick_speaker_split() -> None:
    transcript = _transcript(
        [
            _sentence(0, 0.0, 6.0, "gancho inicial forte aqui"),
            _sentence(
                1,
                7.0,
                13.0,
                "olha aqui na tela o código completo funcionando",
            ),
        ],
        duration=13.0,
    )
    hooks = suggest_short_hooks(transcript)
    assert len(hooks) == 1
    assert hooks[0].recommended_layout == "screen_speaker_split"


def test_suggest_short_hooks_cta_penalty_below_clean_hook() -> None:
    from vf_shorts.hook_selector import _score_window

    clean_score, clean_signals, _screen = _score_window(
        "segredo importante com 42 resultados!", start_sec=100.0
    )
    cta_score, cta_signals, _screen = _score_window(
        "segredo importante com 42 resultados! deixa o like e seja membro",
        start_sec=100.0,
    )
    assert "cta_penalty" in cta_signals
    assert "cta_penalty" not in clean_signals
    assert cta_score == pytest.approx(clean_score - 2.5)

    sentences = [
        _sentence(
            index,
            index * 6.0,
            index * 6.0 + 5.0,
            "segredo importante com 42 resultados!",
        )
        for index in range(5)
    ]
    sentences += [
        _sentence(
            5 + index,
            30.0 + index * 6.0,
            35.0 + index * 6.0,
            "linha calma do roteiro aqui agora",
        )
        for index in range(15)
    ]
    sentences += [
        _sentence(
            20 + index,
            120.0 + index * 6.0,
            125.0 + index * 6.0,
            "segredo importante com 42 resultados! deixa o like e seja membro do canal",
        )
        for index in range(5)
    ]
    transcript = _transcript(sentences, duration=300.0)
    hooks = suggest_short_hooks(transcript, max_hooks=1)
    assert hooks
    assert hooks[0].start_sec == 0.0
    assert "like" not in hooks[0].text
    assert "cta_penalty" not in hooks[0].signals


def test_suggest_short_hooks_separation_on_long_video() -> None:
    texts = [
        "cidade à noite com 3 carros",
        "linha calma do roteiro aqui",
        "Atenção: segredo importante!",
        "o projeto segue em linha reta",
        "mais 42 resultados finais agora",
    ]
    sentences = [
        _sentence(index, index * 5.0, index * 5.0 + 4.0, texts[index % 5]) for index in range(60)
    ]
    transcript = _transcript(sentences, duration=300.0)
    hooks = suggest_short_hooks(transcript, max_hooks=3)
    assert len(hooks) == 3
    for previous, following in zip(hooks, hooks[1:], strict=False):
        assert following.start_sec - previous.end_sec >= 15.0


def test_read_frames_cv2_in_memory_without_png_fallback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    video = _make_testsrc(tmp_path / "memtracker.mp4")

    frames = face_tracker._read_frames_cv2(video, 0.0, 3.0, 2.0)
    assert len(frames) >= 3
    assert all(image.shape[1] <= 960 for _index, image in frames)
    assert not list(tmp_path.rglob("*.png"))

    real_capture = face_tracker.cv2.VideoCapture
    opened: list[object] = []

    class _CountingCapture:
        def __init__(self, *args: object, **kwargs: object) -> None:
            self._inner = real_capture(*args, **kwargs)
            self.released = False
            opened.append(self)

        def __getattr__(self, name: str) -> object:
            return getattr(self._inner, name)

        def release(self) -> None:
            self.released = True
            self._inner.release()

    def _no_fallback(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("ffmpeg fallback must not run when VideoCapture opens")

    monkeypatch.setattr(face_tracker.cv2, "VideoCapture", _CountingCapture)
    monkeypatch.setattr(face_tracker, "_extract_frames_fallback", _no_fallback)
    points, _method = track_speaker(video, 0.0, 3.0)

    assert isinstance(points, list)
    assert opened
    assert all(bool(getattr(capture, "released", False)) for capture in opened)
    assert not list(tmp_path.rglob("*.png"))


def test_suggest_hooks_scene_map_ratios_and_pip_penalty() -> None:
    from vf_core.scene_map import SceneMap, SceneSegment

    sentences = [
        _sentence(
            index,
            index * 10.0,
            index * 10.0 + 10.0,
            f"linha calma numero {index} aqui agora",
        )
        for index in range(12)
    ]
    transcript = _transcript(sentences, duration=120.0)
    scene_map = SceneMap(
        source_video="/tmp/source.mp4",
        segments=[
            SceneSegment(
                start_sec=0.0,
                end_sec=30.0,
                cx=0.25,
                has_face=True,
                in_corner=True,
            ),
            SceneSegment(
                start_sec=30.0,
                end_sec=60.0,
                cx=0.5,
                has_face=True,
            ),
            SceneSegment(
                start_sec=60.0,
                end_sec=90.0,
                has_face=False,
                is_screen_recording=True,
            ),
            SceneSegment(
                start_sec=90.0,
                end_sec=120.0,
                cx=0.5,
                has_face=True,
            ),
        ],
    )
    top = suggest_short_hooks(transcript, max_hooks=1, scene_map=scene_map)
    assert len(top) == 1
    # The PiP-corner window at 0s is penalized below the
    # centralized-presenter window starting at 30s.
    assert top[0].start_sec >= 30.0
    assert top[0].framing_warning == ""

    hooks = suggest_short_hooks(transcript, max_hooks=5, scene_map=scene_map)
    assert hooks
    for hook in hooks:
        assert hook.has_face_ratio is not None
        assert hook.pip_corner_ratio is not None
        assert hook.screen_recording_ratio is not None
        assert 0.0 <= hook.has_face_ratio <= 1.0
        assert 0.0 <= hook.pip_corner_ratio <= 1.0
        assert 0.0 <= hook.screen_recording_ratio <= 1.0
    corner_hooks = [
        hook for hook in hooks if hook.framing_warning == "pip_corner_risk_avoid_full_face_or_split"
    ]
    assert corner_hooks
    assert all(hook.pip_corner_ratio and hook.pip_corner_ratio > 0.0 for hook in corner_hooks)
    assert any(
        hook.recommended_layout == "screen_speaker_split"
        and hook.screen_recording_ratio is not None
        and hook.screen_recording_ratio >= 0.5
        for hook in hooks
    )

    plain = suggest_short_hooks(transcript, max_hooks=2)
    assert plain
    for hook in plain:
        assert hook.has_face_ratio is None
        assert hook.pip_corner_ratio is None
        assert hook.screen_recording_ratio is None
        assert hook.framing_warning == ""


def test_suggest_short_hooks_clamps_float_scene_ratios() -> None:
    from vf_core.scene_map import SceneMap, SceneSegment

    start = 1.05
    end = 15.901000000000002
    bounds = [start + (end - start) * index / 10 for index in range(11)]
    total = end - start
    overlap_sum = sum(
        max(0.0, min(end, bounds[index + 1]) - max(start, bounds[index])) for index in range(10)
    )
    assert overlap_sum > total
    transcript = _transcript(
        [
            _sentence(
                0,
                start,
                end,
                "gancho com dez segmentos contiguos agora",
            )
        ],
        duration=20.0,
    )
    scene_map = SceneMap(
        source_video="/tmp/source.mp4",
        segments=[
            SceneSegment(
                start_sec=bounds[index],
                end_sec=bounds[index + 1],
                has_face=True,
                in_corner=True,
                is_screen_recording=True,
            )
            for index in range(10)
        ],
    )
    hooks = suggest_short_hooks(
        transcript,
        max_hooks=3,
        scene_map=scene_map,
    )
    assert len(hooks) == 1
    hook = hooks[0]
    assert hook.has_face_ratio is not None
    assert hook.pip_corner_ratio is not None
    assert hook.screen_recording_ratio is not None
    assert hook.has_face_ratio <= 1.0
    assert hook.pip_corner_ratio <= 1.0
    assert hook.screen_recording_ratio <= 1.0
    assert hook.has_face_ratio == 1.0
    assert hook.pip_corner_ratio == 1.0
    assert hook.screen_recording_ratio == 1.0


def test_suggest_short_hooks_screen_open_face_bonus() -> None:
    from vf_core.scene_map import SceneMap, SceneSegment

    from vf_shorts.hook_selector import _candidate

    scene_map = SceneMap(
        source_video="/tmp/source.mp4",
        segments=[
            SceneSegment(
                start_sec=0.0,
                end_sec=10.0,
                cx=0.5,
                cy=0.4,
                has_face=True,
            ),
            SceneSegment(
                start_sec=10.0,
                end_sec=20.0,
                has_face=False,
            ),
        ],
    )
    text = "olha aqui na tela o código completo funcionando"
    face_open = _candidate(
        start_sec=0.0,
        end_sec=10.0,
        text=text,
        scene_map=scene_map,
    )
    no_face_open = _candidate(
        start_sec=10.0,
        end_sec=20.0,
        text=text,
        scene_map=scene_map,
    )
    assert face_open.recommended_layout == "screen_speaker_split"
    assert no_face_open.recommended_layout == "screen_speaker_split"
    assert "screen_open_face_bonus" in face_open.signals
    assert "screen_open_face_bonus" not in no_face_open.signals
    assert face_open.score == pytest.approx(no_face_open.score + 0.35)
    plain = _candidate(
        start_sec=0.0,
        end_sec=10.0,
        text="olha aqui o recado completo funcionando",
        scene_map=scene_map,
    )
    assert plain.recommended_layout == "full_face"
    assert "screen_open_face_bonus" not in plain.signals


def test_profileface_clahe_detection_uses_face_mode_haar_profile(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    video = _make_black_then_white(tmp_path / "profile.mp4")

    class _EmptyCascade:
        def empty(self) -> bool:
            return False

        def detectMultiScale(self, gray, **_kwargs):
            return []

    class _ProfileCascade:
        def empty(self) -> bool:
            return False

        def detectMultiScale(self, gray, **_kwargs):
            return [(120, 80, 120, 120)]

    clahe_calls = {"count": 0}
    original_clahe = face_tracker.cv2.createCLAHE

    def counting_clahe(*args, **kwargs):
        real = original_clahe(*args, **kwargs)

        class _Wrapper:
            def apply(self, gray):
                clahe_calls["count"] += 1
                return real.apply(gray)

        return _Wrapper()

    monkeypatch.setattr(face_tracker.cv2, "createCLAHE", counting_clahe)
    monkeypatch.setattr(
        face_tracker,
        "_load_detectors",
        lambda: (
            {
                "alt2": _EmptyCascade(),
                "default": _EmptyCascade(),
                "profile": _ProfileCascade(),
                "upperbody": _EmptyCascade(),
            },
            find_ffmpeg(),
        ),
    )
    points, method, tracking = track_speaker_from_segments_detailed(
        video,
        [
            {
                "source_start_sec": 0.0,
                "source_end_sec": 2.0,
                "edited_start_sec": 0.0,
                "duration_sec": 2.0,
            }
        ],
    )
    assert points
    assert method == "haar_face"
    assert tracking[0]["tracking_mode"] == "face"
    assert tracking[0]["tracking_reason"] == "haar_profile"
    assert clahe_calls["count"] > 0


def test_saliency_short_does_not_emit_centered_fallback_warning(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_core.contracts import (
        JobState,
        StageManifest,
        read_json_model,
        write_json_atomic,
    )

    from vf_shorts.pipeline import create_short_project

    frames_dir = tmp_path / "frames_saliency"
    frames_dir.mkdir()
    for index in range(30):
        tsec = index / 10.0
        x = 360 + int(40 * math.sin(2 * math.pi * tsec / 2.0))
        image = Image.new("RGB", (640, 360), (0, 0, 0))
        draw = ImageDraw.Draw(image)
        draw.rectangle([x, 60, x + 90, 150], fill=(255, 255, 255))
        image.save(frames_dir / f"frame{index:03d}.png")
    video = tmp_path / "moving_short.mp4"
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
        stage="shorts_saliency_short_video",
    )
    transcript = _transcript(
        [
            _sentence(0, 0.0, 1.4, "movimento real na cena"),
            _sentence(1, 1.5, 3.0, "saliência sem rosto"),
        ],
        duration=3.0,
    )
    transcript_path = tmp_path / "moving_short_transcript.json"
    write_json_atomic(transcript_path, transcript)

    class _EmptyCascade:
        def empty(self) -> bool:
            return False

        def detectMultiScale(self, gray, **_kwargs):
            return []

    monkeypatch.setattr(
        face_tracker.cv2,
        "CascadeClassifier",
        lambda _path: _EmptyCascade(),
    )
    result = create_short_project(
        output_dir=tmp_path / "moving_short_out",
        start_sec=0.0,
        end_sec=3.0,
        video_path=video,
        transcript_path=transcript_path,
        layout="full_face",
        track_face=True,
        short_name="short_saliency_pipeline",
    )
    assert result.tracking_mode == "saliency"
    assert "face_tracking_fallback_centered" not in result.warnings
    job = read_json_model(Path(result.job_state_path), JobState)
    shorts_manifest_path = Path(job.manifests["shorts"])
    shorts_manifest = read_json_model(shorts_manifest_path, StageManifest)
    assert shorts_manifest.meta["tracking_mode"] == "saliency"
    assert shorts_manifest.meta["tracking_reason"] == "motion_saliency"


def test_scene_map_dominant_speaker_x_is_inherited_as_speaker_hint(
    tmp_path: Path,
) -> None:
    from vf_core.contracts import (
        JobState,
        StageManifest,
        read_json_model,
        write_json_atomic,
    )
    from vf_core.scene_map import SceneMap, SceneSegment

    from vf_shorts.pipeline import create_short_project

    video = _make_black_then_white(tmp_path / "dominant.mp4")
    work = tmp_path / "dominant_job"
    work.mkdir(parents=True, exist_ok=True)
    profile = KdenliveProfile(
        width=640,
        height=360,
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
        source_video=str(video.resolve()),
        edited_duration_sec=8.0,
        profile=profile,
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(video.resolve()),
                kind="video",
                duration_frames=240,
                width=640,
                height=360,
                fps_num=30,
                fps_den=1,
            )
        ],
        tracks=[
            KdenliveTrackSpec(name="A1", kind="audio", clips=[clip]),
            KdenliveTrackSpec(name="V1", kind="video", clips=[clip]),
        ],
    )
    base_path = work / "base_timeline.json"
    write_json_atomic(base_path, base)
    transcript_path = work / "edited_transcript.json"
    write_json_atomic(
        transcript_path,
        _transcript(
            [
                _sentence(0, 0.0, 4.0, "short sem rosto detectado"),
                _sentence(1, 4.0, 8.0, "mas com palco dominante"),
            ],
            duration=8.0,
        ),
    )
    scene_map_path = work / "scene_map.json"
    write_json_atomic(
        scene_map_path,
        SceneMap(
            source_video=str(video.resolve()),
            segments=[
                SceneSegment(
                    start_sec=0.0,
                    end_sec=8.0,
                    has_face=False,
                    is_screen_recording=False,
                )
            ],
            dominant_speaker_x=0.62,
        ),
    )
    job = JobState(
        job_id="dominant-job",
        project_dir=str(work),
        source_video=str(video.resolve()),
        base_timeline_path=str(base_path.resolve()),
        edited_transcript_path=str(transcript_path.resolve()),
        scene_map_path=str(scene_map_path.resolve()),
        completed_stages=["cut"],
        manifests={},
    )
    job_path = work / "job_state.json"
    write_json_atomic(job_path, job)

    result = create_short_project(
        output_dir=tmp_path / "dominant_out",
        start_sec=0.0,
        end_sec=4.0,
        job_state_path=job_path,
        layout="full_face",
        track_face=True,
        short_name="dominant_short",
        target_width=720,
        target_height=1280,
    )

    assert result.tracking_method == "scene_map_hint"
    assert result.tracking_mode == "scene_map_hint"
    assert result.speaker_cx_median == pytest.approx(0.62)
    assert "face_tracking_fallback_centered" not in result.warnings
    entry = result.segment_tracking[0]
    assert entry["tracking_method"] == "scene_map_hint"
    assert entry["tracking_mode"] == "scene_map_hint"
    assert entry["reason"] == "inherited_scene_map_dominant_speaker_x"
    assert entry["tracking_reason"] == (
        "inherited_scene_map_dominant_speaker_x"
    )
    assert entry["suggested_speaker_x_hint"] == pytest.approx(0.62)
    assert entry["manual_hint"] == ""
    assert entry["frames_decoded"] > 0
    assert entry["mean_luma"] >= 0.0
    assert entry["points"] > 0
    short_job = read_json_model(Path(result.job_state_path), JobState)
    manifest = read_json_model(
        Path(short_job.manifests["shorts"]),
        StageManifest,
    )
    assert manifest.meta["tracking_mode"] == "scene_map_hint"
    assert manifest.meta["tracking_reason"] == (
        "inherited_scene_map_dominant_speaker_x"
    )
    assert manifest.meta["segment_tracking"][0]["reason"] == (
        "inherited_scene_map_dominant_speaker_x"
    )


def test_face_tracker_zero_frames_cv2_falls_back_to_ffmpeg(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    video = _make_testsrc(tmp_path / "zero_frames.mp4")

    class _ZeroFrameCapture:
        def __init__(self, *_args: object, **_kwargs: object) -> None:
            pass

        def isOpened(self) -> bool:
            return True

        def get(self, *_args: object, **_kwargs: object) -> float:
            return 30.0

        def set(self, *_args: object, **_kwargs: object) -> bool:
            return True

        def read(self) -> tuple[bool, None]:
            return False, None

        def release(self) -> None:
            pass

    class _EmptyCascade:
        def empty(self) -> bool:
            return False

        def detectMultiScale(self, gray, **_kwargs):
            del gray
            return []

    monkeypatch.setattr(
        face_tracker.cv2,
        "VideoCapture",
        _ZeroFrameCapture,
    )
    monkeypatch.setattr(
        face_tracker.cv2,
        "CascadeClassifier",
        lambda _path: _EmptyCascade(),
    )
    points, method, tracking = track_speaker_from_segments_detailed(
        video,
        [
            {
                "source_start_sec": 0.0,
                "source_end_sec": 3.0,
                "edited_start_sec": 0.0,
                "duration_sec": 3.0,
            }
        ],
    )
    entry = tracking[0]
    assert entry["frames_decoded"] >= 3
    assert entry["mean_luma"] > 0.0
    assert method != "centered_fallback"
    assert entry["tracking_mode"] != "center"
    assert points


def test_face_tracker_rawvideo_fallback_without_cv2(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    video = tmp_path / "fallback_raw.mp4"
    run_ffmpeg_safe(
        [
            find_ffmpeg(),
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=gray:s=640x360:d=2:r=30",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            str(video),
        ],
        timeout=120.0,
        stage="shorts_fallback_raw_video",
    )
    monkeypatch.setattr(face_tracker, "cv2", None)
    points, method, tracking = track_speaker_from_segments_detailed(
        video,
        [
            {
                "source_start_sec": 0.0,
                "source_end_sec": 2.0,
                "edited_start_sec": 0.0,
                "duration_sec": 2.0,
            }
        ],
        scene_map_speaker_x=0.72,
    )
    assert method == "scene_map_hint"
    assert points
    assert all(point.cx == pytest.approx(0.72) for point in points)
    entry = tracking[0]
    assert entry["frames_decoded"] >= 1
    assert entry["frames_decoded"] <= 6
    assert entry["mean_luma"] > 0.0
    assert entry["tracking_mode"] == "scene_map_hint"
    assert entry["reason"] == "inherited_scene_map_dominant_speaker_x"
    assert entry["decode_backend"] == "ffmpeg_rgb"
    assert isinstance(entry["decode_error"], str)


def test_profile_hint_fallback_uses_profile_hint_mode(
    tmp_path: Path,
) -> None:
    video = tmp_path / "static_profile_hint.mp4"
    run_ffmpeg_safe(
        [
            find_ffmpeg(),
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=black:s=640x360:d=2:r=30",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            str(video),
        ],
        timeout=120.0,
        stage="shorts_profile_hint_video",
    )

    points, method, tracking = track_speaker_from_segments_detailed(
        video,
        [
            {
                "source_start_sec": 0.0,
                "source_end_sec": 2.0,
                "edited_start_sec": 0.0,
                "duration_sec": 2.0,
            }
        ],
        speaker_x_hint=0.61,
    )
    assert method == "manual_hint"
    assert points
    assert all(point.cx == pytest.approx(0.61) for point in points)
    entry = tracking[0]
    assert entry["tracking_mode"] == "profile_hint"
    assert entry["frames_decoded"] >= 1
    assert entry["reason"] == "manual_hint"


def test_scene_map_speaker_x_produces_scene_map_hint_mode(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    video = tmp_path / "static_gray.mp4"
    run_ffmpeg_safe(
        [
            find_ffmpeg(),
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=gray:s=640x360:d=2:r=30",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            str(video),
        ],
        timeout=120.0,
        stage="shorts_scene_hint_video",
    )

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
    points, method, tracking = track_speaker_from_segments_detailed(
        video,
        [
            {
                "source_start_sec": 0.0,
                "source_end_sec": 2.0,
                "edited_start_sec": 0.0,
                "duration_sec": 2.0,
            }
        ],
        scene_map_speaker_x=0.64,
    )
    assert method == "scene_map_hint"
    assert points
    assert all(point.cx == pytest.approx(0.64) for point in points)
    entry = tracking[0]
    assert entry["tracking_mode"] == "scene_map_hint"
    assert entry["tracking_reason"] == (
        "inherited_scene_map_dominant_speaker_x"
    )
    assert entry["reason"] == (
        "inherited_scene_map_dominant_speaker_x"
    )
    assert entry["frames_decoded"] > 0
    assert entry["mean_luma"] > 0.0
    assert entry["fallback_used"] is False
    assert entry["manual_hint"] == ""

def test_face_tracker_rawvideo_fallback_without_cv2_uses_saliency(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    video = _make_testsrc(tmp_path / "rawvideo_fallback.mp4")
    decode_calls: list[tuple[object, float, dict[str, object]]] = []
    original_decode = face_tracker.decode_video_frame_rgb

    def spy_decode(source, timestamp, **kwargs):
        decode_calls.append((source, timestamp, dict(kwargs)))
        return original_decode(source, timestamp, **kwargs)

    monkeypatch.setattr(face_tracker, "cv2", None)
    monkeypatch.setattr(face_tracker, "decode_video_frame_rgb", spy_decode)
    points, method, tracking = track_speaker_from_segments_detailed(
        video,
        [
            {
                "source_start_sec": 0.0,
                "source_end_sec": 3.0,
                "edited_start_sec": 0.0,
                "duration_sec": 3.0,
            }
        ],
    )
    assert decode_calls
    assert 1 <= len(decode_calls) <= 4
    assert all(
        kwargs.get("width") == 320 and kwargs.get("height") == 180
        for _source, _timestamp, kwargs in decode_calls
    )
    assert method != face_tracker.TRACKING_CENTERED
    assert method in {
        face_tracker.TRACKING_FACE,
        face_tracker.TRACKING_MOTION,
        face_tracker.TRACKING_SKIN,
        face_tracker.TRACKING_SCENE_MAP_HINT,
    }
    entry = tracking[0]
    assert entry["frames_decoded"] >= 1
    assert entry["tracking_mode"] in {"face", "saliency", "scene_map_hint"}
    assert entry["tracking_mode"] != "center"
    assert entry["decode_backend"] == "ffmpeg_rgb"
    assert "decode_error" in entry
    assert points


def test_phase2_ffmpeg_png_fallback_after_zero_cv2_and_raw_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import tempfile

    video = tmp_path / "png_fallback.mp4"
    run_ffmpeg_safe(
        [
            find_ffmpeg(),
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=black:s=640x360:d=3:r=10",
            "-vf",
            "drawbox=x=220:y=30:w=200:h=150:color=0xD9A066:t=fill",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(video),
        ],
        timeout=120.0,
        stage="phase2_png_fallback_video",
    )

    class _ZeroFrameCapture:
        def __init__(self, *_args: object, **_kwargs: object) -> None:
            pass

        def isOpened(self) -> bool:
            return True

        def get(self, *_args: object, **_kwargs: object) -> float:
            return 10.0

        def set(self, *_args: object, **_kwargs: object) -> bool:
            return True

        def read(self) -> tuple[bool, None]:
            return False, None

        def release(self) -> None:
            pass

    class _EmptyCascade:
        def empty(self) -> bool:
            return False

        def detectMultiScale(self, gray, **_kwargs):
            del gray
            return []

    monkeypatch.setattr(face_tracker.cv2, "VideoCapture", _ZeroFrameCapture)
    monkeypatch.setattr(
        face_tracker.cv2,
        "CascadeClassifier",
        lambda _path: _EmptyCascade(),
    )
    monkeypatch.setattr(
        face_tracker,
        "_read_frames_ffmpeg_rgb",
        lambda *_args, **_kwargs: ([], "forced_raw_rgb_failure"),
    )
    temp_root = Path(tempfile.gettempdir())
    before = {path.name for path in temp_root.glob("vf_shorts_frames_*")}

    points, method, tracking = track_speaker_from_segments_detailed(
        video,
        [
            {
                "source_start_sec": 0.0,
                "source_end_sec": 3.0,
                "edited_start_sec": 0.0,
                "duration_sec": 3.0,
            }
        ],
    )

    after = {path.name for path in temp_root.glob("vf_shorts_frames_*")}
    entry = tracking[0]
    assert after == before
    assert entry["decode_backend"] == "ffmpeg_png"
    assert entry["frames_decoded"] >= 3
    assert entry["mean_luma"] > 0.0
    assert method in {"skin_region", "motion_centroid"}
    assert entry["tracking_mode"] == "saliency"
    assert points


def test_phase2_invalid_video_raises_media_decode_failed(
    tmp_path: Path,
) -> None:
    corrupt = tmp_path / "corrupt.mp4"
    corrupt.write_bytes(b"not-a-valid-video")

    with pytest.raises(RuntimeError, match="media_decode_failed"):
        track_speaker_from_segments_detailed(
            corrupt,
            [
                {
                    "source_start_sec": 0.0,
                    "source_end_sec": 2.0,
                    "edited_start_sec": 0.0,
                    "duration_sec": 2.0,
                }
            ],
        )


def test_phase2_scene_map_hint_has_priority_over_saliency(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    video = _make_testsrc(tmp_path / "scene_priority.mp4")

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
    points, method, tracking = track_speaker_from_segments_detailed(
        video,
        [
            {
                "source_start_sec": 0.0,
                "source_end_sec": 3.0,
                "edited_start_sec": 0.0,
                "duration_sec": 3.0,
            }
        ],
        scene_map_speaker_x=0.38,
    )
    entry = tracking[0]
    assert method == "scene_map_hint"
    assert entry["tracking_mode"] == "scene_map_hint"
    assert entry["tracking_reason"] == (
        "inherited_scene_map_dominant_speaker_x"
    )
    assert entry["frames_decoded"] > 0
    assert points
    assert all(point.cx == pytest.approx(0.38) for point in points)


def test_phase2_native_portrait_mode_decodes_samples(
    tmp_path: Path,
) -> None:
    video = tmp_path / "native_portrait.mp4"
    run_ffmpeg_safe(
        [
            find_ffmpeg(),
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=blue:s=720x1280:d=2:r=10",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            str(video),
        ],
        timeout=120.0,
        stage="phase2_native_portrait_video",
    )
    _points, method, tracking = track_speaker_from_segments_detailed(
        video,
        [
            {
                "source_start_sec": 0.0,
                "source_end_sec": 2.0,
                "edited_start_sec": 0.0,
                "duration_sec": 2.0,
            }
        ],
        native_portrait=True,
    )
    entry = tracking[0]
    assert method == "native_portrait"
    assert entry["tracking_method"] == "native_portrait"
    assert entry["tracking_mode"] == "native_portrait"
    assert entry["tracking_reason"] == "native_portrait_preserved"
    assert entry["frames_decoded"] >= 3
    assert entry["fallback_used"] is False
