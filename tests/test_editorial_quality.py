"""Editorial quality invariant tests for Phase 2."""

from __future__ import annotations

import json
import math
import types
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from vf_broll.slot_selector import (
    _balanced_kind_schedule,
    adaptive_broll_cooldown_window,
    select_broll_pool_sequence,
    suggest_broll_slots,
)
from vf_cut import models as cut_models
from vf_cut.planner_build import (
    _postprocess_editorial_segments as cut_postprocess,
)
from vf_decup import models as decup_models
from vf_decup import planner as decup_planner
from vf_mograph.camera_fx import (
    build_camera_fx_keyframes,
    suggest_camera_fx,
)
from vf_mograph.renderer import (
    HtmlBatchRenderJob,
    render_html_alpha_webm_batch,
)

from vf_core.contracts import (
    EditedSentence,
    EditedTranscript,
    EditedWord,
    JobState,
    write_json_atomic,
)
from vf_core.envelope import (
    BaseTimeline,
    _apply_v1_camera_fx,
    _subtract_v2_windows,
)
from vf_core.kdenlive import (
    KdenliveAsset,
    KdenliveClipItem,
    KdenliveProfile,
    KdenliveTrackSpec,
)
from vf_core.workspace import (
    _chapter_content_words,
    _chapter_words,
    _clean_chapter_title,
    _fallback_chapter_title,
    extract_chapters_from_job,
)

# ---------------------------------------------------------------------------
# Cut segment cleanup (vf-cut)
# ---------------------------------------------------------------------------


def _cut_media() -> cut_models.MediaInfo:
    return cut_models.MediaInfo(
        path="/tmp/source.mp4",
        duration_sec=12.0,
        width=1280,
        height=720,
        fps_num=30,
        fps_den=1,
        sample_rate=48000,
        channels=2,
        total_frames=360,
        has_audio=True,
    )


def _cut_segment(
    clip_id: str,
    source_in_frame: int,
    source_out_frame: int,
    *,
    timeline_in_frame: int,
) -> cut_models.CutSegment:
    fps_num, fps_den = 30, 1
    return cut_models.CutSegment(
        clip_id=clip_id,
        source_in_frame=source_in_frame,
        source_out_frame=source_out_frame,
        timeline_in_frame=timeline_in_frame,
        timeline_out_frame=timeline_in_frame + (source_out_frame - source_in_frame),
        audio_source_in_sample=cut_models.frame_to_sample(
            source_in_frame, fps_num, fps_den
        ),
        audio_source_out_sample=cut_models.frame_to_sample(
            source_out_frame, fps_num, fps_den
        ),
        audio_timeline_in_sample=cut_models.frame_to_sample(
            timeline_in_frame, fps_num, fps_den
        ),
        audio_timeline_out_sample=cut_models.frame_to_sample(
            timeline_in_frame + (source_out_frame - source_in_frame),
            fps_num,
            fps_den,
        ),
        fade_in_samples=0,
        fade_out_samples=0,
        first_word_start_sample=cut_models.frame_to_sample(
            source_in_frame, fps_num, fps_den
        ),
        last_word_end_sample=cut_models.frame_to_sample(
            source_out_frame, fps_num, fps_den
        ),
    )


def _cut_clip(
    clip_id: int,
    start_frame: int,
    end_frame: int,
    text: str,
) -> cut_models.AtomicClip:
    fps_num, fps_den = 30, 1
    start_sample = cut_models.frame_to_sample(start_frame, fps_num, fps_den)
    end_sample = cut_models.frame_to_sample(end_frame, fps_num, fps_den)
    tokens = text.split()
    share = max(1, (end_sample - start_sample) // max(1, len(tokens)))
    words = [
        cut_models.Word(
            index=index,
            text=token,
            start_sample=start_sample + index * share,
            end_sample=min(end_sample, start_sample + (index + 1) * share),
            probability=0.95,
        )
        for index, token in enumerate(tokens)
    ]
    return cut_models.AtomicClip(
        clip_id=clip_id,
        start_sample=start_sample,
        end_sample=end_sample,
        text=text,
        words=words,
    )


def test_vf_cut_postprocess_merges_small_gap_discards_micro_and_fillers() -> None:
    media = _cut_media()
    clips = [
        _cut_clip(1, 0, 20, "primeiro conteudo"),
        _cut_clip(2, 23, 40, "segundo conteudo"),  # 3-frame (0.10 s) gap
        _cut_clip(3, 60, 65, "micro conteudo"),  # isolated 5-frame micro
        _cut_clip(4, 100, 130, "Hum hum hum"),  # filler-only
        _cut_clip(5, 150, 180, "conteudo principal final"),
    ]
    segments = [
        _cut_segment("s1", 0, 20, timeline_in_frame=0),
        _cut_segment("s2", 23, 40, timeline_in_frame=20),
        _cut_segment("s3", 60, 65, timeline_in_frame=37),
        _cut_segment("s4", 100, 130, timeline_in_frame=42),
        _cut_segment("s5", 150, 180, timeline_in_frame=72),
    ]
    result = cut_postprocess(segments, media=media, clips=clips)
    assert result
    min_frames = math.ceil(0.35 * 30 - 1e-9)
    for segment in result:
        assert (
            segment.source_out_frame - segment.source_in_frame >= min_frames
        )
    assert result[0].source_in_frame == 0
    assert result[0].source_out_frame == 40
    assert len(result) == 2
    assert result[1].source_in_frame == 150
    assert all(
        not (segment.source_in_frame < 65 and segment.source_out_frame > 60)
        for segment in result
    )
    assert all(
        not (segment.source_in_frame < 130 and segment.source_out_frame > 100)
        for segment in result
    )
    for previous, current in zip(result, result[1:], strict=False):
        assert current.timeline_in_frame == previous.timeline_out_frame
    for segment in result:
        video_shift = cut_models.frame_to_sample(
            segment.timeline_in_frame, 30, 1
        ) - cut_models.frame_to_sample(segment.source_in_frame, 30, 1)
        assert (
            segment.audio_timeline_in_sample
            - segment.audio_source_in_sample
            == video_shift
        )


# ---------------------------------------------------------------------------
# Cut segment cleanup (vf-decud)
# ---------------------------------------------------------------------------


def _decup_media() -> decup_models.MediaInfo:
    return decup_models.MediaInfo(
        path="/tmp/source.mp4",
        duration_sec=12.0,
        width=1280,
        height=720,
        fps_num=30,
        fps_den=1,
        sample_rate=48000,
        channels=2,
        total_frames=360,
        has_audio=True,
        audio_duration_samples=12 * 48000,
    )


def _decup_segment(
    clip_id: str,
    source_in_frame: int,
    source_out_frame: int,
    *,
    timeline_in_frame: int,
) -> decup_models.CutSegment:
    fps_num, fps_den = 30, 1
    return decup_models.CutSegment(
        clip_id=clip_id,
        source_in_frame=source_in_frame,
        source_out_frame=source_out_frame,
        timeline_in_frame=timeline_in_frame,
        timeline_out_frame=timeline_in_frame + (source_out_frame - source_in_frame),
        audio_source_in_sample=decup_models.frame_to_sample(
            source_in_frame, fps_num, fps_den
        ),
        audio_source_out_sample=decup_models.frame_to_sample(
            source_out_frame, fps_num, fps_den
        ),
        audio_timeline_in_sample=decup_models.frame_to_sample(
            timeline_in_frame, fps_num, fps_den
        ),
        audio_timeline_out_sample=decup_models.frame_to_sample(
            timeline_in_frame + (source_out_frame - source_in_frame),
            fps_num,
            fps_den,
        ),
        fade_in_samples=0,
        fade_out_samples=0,
        first_word_start_sample=decup_models.frame_to_sample(
            source_in_frame, fps_num, fps_den
        ),
        last_word_end_sample=decup_models.frame_to_sample(
            source_out_frame, fps_num, fps_den
        ),
    )


def _decup_word(
    word_id: int,
    clip_id: int,
    text: str,
    start_frame: int,
    end_frame: int,
    *,
    dropped: bool = False,
) -> decup_models.WordNode:
    start = decup_models.frame_to_sample(start_frame, 30, 1)
    end = decup_models.frame_to_sample(end_frame, 30, 1)
    return decup_models.WordNode(
        word_id=word_id,
        clip_id=clip_id,
        index_in_clip=0,
        text=text,
        norm_text=text.casefold(),
        phonetic_start_sample=start,
        phonetic_end_sample=end,
        acoustic_start_sample=start,
        acoustic_end_sample=end,
        dropped=dropped,
    )


def test_vf_decup_postprocess_merges_small_gap_discards_micro_and_fillers() -> None:
    media = _decup_media()
    words = [
        _decup_word(0, 1, "primeiro", 0, 8),
        _decup_word(1, 1, "conteudo", 8, 20),
        _decup_word(2, 2, "segundo", 23, 31),
        _decup_word(3, 2, "conteudo", 31, 40),
        _decup_word(4, 3, "micro", 60, 65),
        _decup_word(5, 4, "Hum", 100, 110),
        _decup_word(6, 4, "hum", 110, 120),
        _decup_word(7, 4, "hum", 120, 130),
        _decup_word(8, 5, "conteudo", 150, 165),
        _decup_word(9, 5, "principal", 165, 180),
    ]
    segments = [
        _decup_segment("s1", 0, 20, timeline_in_frame=0),
        _decup_segment("s2", 23, 40, timeline_in_frame=20),
        _decup_segment("s3", 60, 65, timeline_in_frame=37),
        _decup_segment("s4", 100, 130, timeline_in_frame=42),
        _decup_segment("s5", 150, 180, timeline_in_frame=72),
    ]
    result = decup_planner._postprocess_editorial_segments(
        segments,
        media=media,
        words=words,
    )
    min_frames = math.ceil(0.35 * 30 - 1e-9)
    assert result
    for segment in result:
        assert (
            segment.source_out_frame - segment.source_in_frame >= min_frames
        )
    assert len(result) == 2
    assert result[0].source_in_frame == 0
    assert result[0].source_out_frame == 40
    assert result[1].source_in_frame == 150
    for previous, current in zip(result, result[1:], strict=False):
        assert current.timeline_in_frame == previous.timeline_out_frame
        assert (
            current.audio_timeline_in_sample
            == previous.audio_timeline_out_sample
        )
    for segment in result:
        video_shift = decup_models.frame_to_sample(
            segment.timeline_in_frame, 30, 1
        ) - decup_models.frame_to_sample(segment.source_in_frame, 30, 1)
        assert (
            segment.audio_timeline_in_sample
            - segment.audio_source_in_sample
            == video_shift
        )


# ---------------------------------------------------------------------------
# Chapters: content words, fillers, sentence anchoring and omission
# ---------------------------------------------------------------------------


def _write_chapter_job(
    tmp_path: Path,
    sentences: list[dict[str, object]],
    *,
    duration: float,
) -> Path:
    transcript = tmp_path / "edited_transcript.json"
    transcript.write_text(
        json.dumps(
            {
                "edited_duration_sec": duration,
                "sentences": sentences,
            }
        ),
        encoding="utf-8",
    )
    job = tmp_path / "job_state.json"
    job.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "job_id": "editorial-chapters",
                "project_dir": str(tmp_path),
                "source_video": str(tmp_path / "source.mp4"),
                "edited_transcript_path": str(transcript),
            }
        ),
        encoding="utf-8",
    )
    return job


def test_chapters_reject_fillers_dangling_stopwords_and_omit_invalid(
    tmp_path: Path,
) -> None:
    job = _write_chapter_job(
        tmp_path,
        [
            {"edited_start_sec": 0.0, "text": "Abertura oficial do vídeo completo"},
            {"edited_start_sec": 70.0, "text": "Hum, hum, hum"},
            {"edited_start_sec": 80.0, "text": "Como configurar o ambiente local"},
            {"edited_start_sec": 140.0, "text": "Explicação técnica com mais"},
            {"edited_start_sec": 160.0, "text": "Ahem, ahem, ahem, ahem"},
            {"edited_start_sec": 170.0, "text": "Revisão completa dos resultados finais"},
            {"edited_start_sec": 300.0, "text": "Hum hum hum"},
            {"edited_start_sec": 500.0, "text": "Aula curta de mais"},
        ],
        duration=600.0,
    )
    chapters = extract_chapters_from_job(job)
    titles = [title for _stamp, title in chapters]
    assert chapters[0] == ("00:00", "Início")
    assert ("01:20", "Como configurar o ambiente local") in chapters
    assert ("02:50", "Revisão completa dos resultados finais") in chapters
    assert all("Hum" not in title and "Ahem" not in title for title in titles)
    assert all(not title.startswith("Parte ") for title in titles)
    dangling = ("mais", "mas", "que", "de", "para", "com", "e", "ou", "em", "por")
    for title in titles[1:]:
        assert len(_chapter_content_words(title)) >= 3
        assert _chapter_words(title)[-1].casefold() not in dangling

    assert _clean_chapter_title("Hum, como configurar o ambiente local") == ""
    assert (
        _fallback_chapter_title("Ahem, como configurar o ambiente local")
        == "Como configurar o ambiente local"
    )

    filler_only_job = _write_chapter_job(
        tmp_path,
        [
            {"edited_start_sec": 0.0, "text": "Abertura oficial do vídeo completo"},
            {"edited_start_sec": 70.0, "text": "Hum, hum, hum"},
            {"edited_start_sec": 90.0, "text": "Ahem, ahem, ahem, ahem"},
            {"edited_start_sec": 150.0, "text": "Deep."},
        ],
        duration=300.0,
    )
    assert extract_chapters_from_job(filler_only_job) == [("00:00", "Início")]


# ---------------------------------------------------------------------------
# camera_fx: hold/snap preservation, neutral first appearance, short windows
# ---------------------------------------------------------------------------


def test_camera_fx_generator_preserves_hold_and_snap_out() -> None:
    for effect in ("punch_in", "jump_punch_in"):
        keyframes = build_camera_fx_keyframes(
            effect,
            duration_frames=90,
            width=1920,
            height=1080,
            fps=30,
        )
        assert keyframes[0]["frame_offset"] == 0
        assert (
            keyframes[0]["x"],
            keyframes[0]["y"],
            keyframes[0]["width"],
            keyframes[0]["height"],
        ) == (0, 0, 1920, 1080)
        assert (
            keyframes[-1]["x"],
            keyframes[-1]["y"],
            keyframes[-1]["width"],
            keyframes[-1]["height"],
        ) == (0, 0, 1920, 1080)
        peak_width = max(int(item["width"]) for item in keyframes)
        assert peak_width > 1920
        peak_offsets = [
            int(item["frame_offset"])
            for item in keyframes
            if int(item["width"]) == peak_width
        ]
        assert len(peak_offsets) >= 2
        assert peak_offsets[-1] - peak_offsets[0] >= 10
        exit_frames = int(keyframes[-1]["frame_offset"]) - peak_offsets[-1]
        assert 1 <= exit_frames <= 10


def test_camera_fx_slicer_reanchors_neutral_and_discards_short_window() -> None:
    profile = KdenliveProfile(width=1920, height=1080, fps_num=30, fps_den=1)

    def _clip(start: int, duration: int) -> KdenliveClipItem:
        return KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=start,
            source_in_frame=start,
            duration_frames=duration,
            av_group_key="cut",
        )

    keyframes = build_camera_fx_keyframes(
        "punch_in",
        duration_frames=75,
        width=1920,
        height=1080,
        fps=30,
    )
    track = KdenliveTrackSpec(
        name="V1",
        kind="video",
        clips=[_clip(0, 10), _clip(10, 65)],
    )
    result = _apply_v1_camera_fx(
        track,
        [
            {
                "start_sec": 0.0,
                "end_sec": 75 / 30,
                "effect": "punch_in",
                "keyframes": keyframes,
            }
        ],
        profile,
    )
    affected = [clip for clip in result.clips if clip.transform_keyframes]
    assert affected
    for clip in affected:
        first = clip.transform_keyframes[0]
        assert (first.x, first.y, first.width, first.height) == (
            0,
            0,
            1920,
            1080,
        )
    last_clip = affected[-1]
    last_kfs = last_clip.transform_keyframes
    assert (
        last_kfs[-1].x,
        last_kfs[-1].y,
        last_kfs[-1].width,
        last_kfs[-1].height,
    ) == (0, 0, 1920, 1080)
    peak_width = max(int(frame.width) for frame in last_kfs)
    peak_offsets = [
        int(frame.frame_offset)
        for frame in last_kfs
        if int(frame.width) == peak_width
    ]
    assert len(peak_offsets) >= 2
    assert min(peak_offsets) <= 8
    assert peak_offsets[-1] - peak_offsets[0] >= 10
    assert int(last_kfs[-1].frame_offset) - peak_offsets[-1] <= 10
    assert int(last_kfs[-1].frame_offset) >= peak_offsets[-1]

    short_track = KdenliveTrackSpec(
        name="V1",
        kind="video",
        clips=[_clip(0, 90)],
    )
    short_result = _apply_v1_camera_fx(
        short_track,
        [
            {
                "start_sec": 0.0,
                "end_sec": 1.0,
                "effect": "zoom_in",
                "keyframes": keyframes,
            }
        ],
        profile,
    )
    assert all(not clip.transform_keyframes for clip in short_result.clips)


def test_camera_fx_subtract_v2_reanchors_surviving_window_neutral() -> None:
    profile = KdenliveProfile(width=1920, height=1080, fps_num=30, fps_den=1)
    keyframes = build_camera_fx_keyframes(
        "zoom_in",
        duration_frames=120,
        width=1920,
        height=1080,
        fps=30,
    )
    items = _subtract_v2_windows(
        [
            {
                "start_sec": 0.0,
                "end_sec": 4.0,
                "effect": "zoom_in",
                "keyframes": keyframes,
            }
        ],
        [(1.0, 2.0)],
        profile,
    )
    assert len(items) == 1
    for item in items:
        frames = item["keyframes"]
        first = frames[0]
        assert (
            first["x"],
            first["y"],
            first["width"],
            first["height"],
        ) == (0, 0, 1920, 1080)
        assert item["end_sec"] - item["start_sec"] >= 1.2 - 1e-6

    for effect in ("punch_in", "jump_punch_in"):
        punch_keyframes = build_camera_fx_keyframes(
            effect,
            duration_frames=120,
            width=1920,
            height=1080,
            fps=30,
        )
        punch_items = _subtract_v2_windows(
            [
                {
                    "start_sec": 0.0,
                    "end_sec": 4.0,
                    "effect": effect,
                    "keyframes": punch_keyframes,
                }
            ],
            [(2.0, 2.5)],
            profile,
        )
        assert len(punch_items) == 2
        for punch_item in punch_items:
            frames = punch_item["keyframes"]
            assert (
                frames[0]["x"],
                frames[0]["y"],
                frames[0]["width"],
                frames[0]["height"],
            ) == (0, 0, 1920, 1080)
        final_frames = punch_items[-1]["keyframes"]
        peak_width = max(int(frame["width"]) for frame in final_frames)
        peak_offsets = [
            int(frame["frame_offset"])
            for frame in final_frames
            if int(frame["width"]) == peak_width
        ]
        assert peak_offsets
        assert min(peak_offsets) <= 8
        assert (
            int(final_frames[-1]["frame_offset"]) - max(peak_offsets)
            <= 10
        )
        assert (
            final_frames[-1]["x"],
            final_frames[-1]["y"],
            final_frames[-1]["width"],
            final_frames[-1]["height"],
        ) == (0, 0, 1920, 1080)


def test_camera_fx_cadence_sequence_is_not_fixed_cycle() -> None:
    transcript = EditedTranscript(
        source_video="/tmp/source.mp4",
        width=1280,
        height=720,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=240.0,
        sentences=[
            EditedSentence(
                id=index,
                edited_start_sec=index * 4.0,
                edited_end_sec=index * 4.0 + 3.5,
                source_start_sec=index * 4.0,
                source_end_sec=index * 4.0 + 3.5,
                text=f"frase comum numero {index} aqui",
                words=[
                    EditedWord(
                        word="frase",
                        edited_start_sec=index * 4.0,
                        edited_end_sec=index * 4.0 + 2.0,
                        source_start_sec=index * 4.0,
                        source_end_sec=index * 4.0 + 2.0,
                    )
                ],
            )
            for index in range(60)
        ],
    )
    allowed = [
        "zoom_in",
        "zoom_out",
        "drop_in",
        "drop_out",
        "drop_in_slow_zoom_out",
        "slow_zoom_in_drop_out",
    ]
    suggestions = suggest_camera_fx(
        transcript,
        max_effects=24,
        mode="cadence",
        allowed_effects=allowed,  # type: ignore[arg-type]
    )
    effects = [item.effect for item in suggestions]
    assert len(effects) >= 8
    assert len(set(effects)) >= 4
    assert all(
        current != previous
        for previous, current in zip(effects, effects[1:], strict=False)
    )
    assert effects[:6] != effects[6:12] or effects[:6] != allowed


# ---------------------------------------------------------------------------
# B-roll cooldown / balance and MoGraph deduplication
# ---------------------------------------------------------------------------


def test_broll_selector_cooldown_adaptive_and_non_rigid_balance() -> None:
    assert adaptive_broll_cooldown_window(0) == 1
    assert adaptive_broll_cooldown_window(2) == 1
    assert adaptive_broll_cooldown_window(5) == 4
    assert adaptive_broll_cooldown_window(10) == 8
    assert adaptive_broll_cooldown_window(50) == 8

    descriptors = [
        {"local_path": f"/tmp/video_{index}.mp4", "kind": "video"}
        for index in range(3)
    ] + [
        {"local_path": f"/tmp/image_{index}.png", "kind": "image"}
        for index in range(3)
    ]
    warnings: list[str] = []
    sequence = select_broll_pool_sequence(
        descriptors,
        18,
        warnings_out=warnings,
        seed=7,
    )
    assert len(sequence) == 18
    paths = [str(item["local_path"]) for item in sequence]
    for previous, current in zip(paths, paths[1:], strict=False):
        assert current != previous
    window = adaptive_broll_cooldown_window(len(descriptors))
    assert window == 5
    for index, path in enumerate(paths):
        for later in range(index + 1, min(len(paths), index + window + 1)):
            assert paths[later] != path, (index, later, path)
    assert any("cooldown_adaptive" in warning for warning in warnings)
    kinds = [str(item["kind"]) for item in sequence]
    assert "video" in kinds and "image" in kinds
    # Not a rigid video/image 1:1 alternation across the whole sequence.
    alternating = all(
        kinds[index] != kinds[index + 1]
        for index in range(len(kinds) - 1)
    )
    assert not alternating

    single_warnings: list[str] = []
    single = select_broll_pool_sequence(
        [{"local_path": "/tmp/only.mp4", "kind": "video"}],
        4,
        warnings_out=single_warnings,
    )
    assert len(single) == 4
    assert any("single_item_repeat" in warning for warning in single_warnings)

    schedule = _balanced_kind_schedule(
        window_index=0,
        slot_count=6,
        available_kinds=["video", "image"],
    )
    assert schedule.count("video") == 3
    assert schedule.count("image") == 3
    assert not all(
        left != right
        for left, right in zip(schedule, schedule[1:], strict=False)
    )

    transcript = EditedTranscript(
        source_video="/tmp/source.mp4",
        width=1280,
        height=720,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=120.0,
        sentences=[
            EditedSentence(
                id=index,
                edited_start_sec=index * 6.0,
                edited_end_sec=index * 6.0 + 5.0,
                source_start_sec=index * 6.0,
                source_end_sec=index * 6.0 + 5.0,
                text=f"corrida de ia pela cidade numero {index}",
            )
            for index in range(20)
        ],
    )
    slots = suggest_broll_slots(transcript, max_slots=0)
    assert slots
    assert {slot.recommended_kind for slot in slots} == {"video", "image"}


def test_render_batch_deduplicates_identical_html_jobs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import vf_mograph.renderer as renderer_module

    calls = {"count": 0}

    def fake_render(
        html_content: str,
        output_webm: Path,
        **kwargs: object,
    ) -> types.SimpleNamespace:
        calls["count"] += 1
        output_webm.parent.mkdir(parents=True, exist_ok=True)
        output_webm.write_bytes(b"same-webm-bytes")
        return types.SimpleNamespace(has_video=True)

    monkeypatch.setattr(
        renderer_module,
        "_render_html_alpha_webm_sync",
        fake_render,
    )
    jobs = [
        HtmlBatchRenderJob(
            html_content="<html>same</html>",
            output_webm=tmp_path / f"job_{index}.webm",
            asset_id=f"g{index}",
            width=320,
            height=180,
            fps=30,
            duration_sec=1.0,
        )
        for index in range(2)
    ]
    probes, errors = render_html_alpha_webm_batch(jobs)
    assert errors == {}
    assert calls["count"] == 1
    assert set(probes) == {"g0", "g1"}
    assert (tmp_path / "job_0.webm").read_bytes() == (
        tmp_path / "job_1.webm"
    ).read_bytes()


def _motion_job_fixture(tmp_path: Path) -> Path:
    work = tmp_path / "job"
    work.mkdir(parents=True, exist_ok=True)
    video = work / "base.mp4"
    video.write_bytes(b"fake-base-video")
    clip = KdenliveClipItem(
        asset_id="source",
        timeline_in_frame=0,
        source_in_frame=0,
        duration_frames=180,
        av_group_key="cut-1",
    )
    base = BaseTimeline(
        source_video=str(video.resolve()),
        edited_duration_sec=6.0,
        profile=KdenliveProfile(width=320, height=180, fps_num=30, fps_den=1),
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(video.resolve()),
                kind="video",
                duration_frames=180,
                width=320,
                height=180,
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
    transcript = EditedTranscript(
        source_video=str(video.resolve()),
        width=320,
        height=180,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=6.0,
        sentences=[],
    )
    transcript_path = work / "edited_transcript.json"
    write_json_atomic(transcript_path, transcript)
    job = JobState(
        job_id="motion-dedupe",
        project_dir=str(work),
        source_video=str(video.resolve()),
        base_video=str(video.resolve()),
        base_timeline_path=str(base_path.resolve()),
        edited_transcript_path=str(transcript_path.resolve()),
        completed_stages=["cut"],
        manifests={},
        inputs=[],
    )
    job_path = work / "job_state.json"
    write_json_atomic(job_path, job)
    return job_path


def _fake_motion_probe() -> types.SimpleNamespace:
    return types.SimpleNamespace(
        duration_sec=2.0,
        total_frames=60,
        width=320,
        height=180,
        fps_num=30,
        fps_den=1,
        sample_rate=48000,
        channels=2,
        video_stream_index=0,
        audio_stream_index=-1,
        has_audio=False,
        has_video=True,
        file_size=9,
    )


def _resource_value(element: ET.Element) -> str:
    for prop in element.findall("property"):
        if prop.get("name") == "resource":
            return str(prop.text or "")
    return ""


def test_mograph_pipeline_dedupes_same_spec_file_cache_and_mlt_producer(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import vf_mograph.pipeline as pipeline_module
    from vf_mograph.pipeline import apply_motion_project

    job_path = _motion_job_fixture(tmp_path)
    render_jobs: list[int] = []

    def fake_batch(jobs, **kwargs):
        del kwargs
        render_jobs.append(len(jobs))
        probes = {}
        for job in jobs:
            job.output_webm.parent.mkdir(parents=True, exist_ok=True)
            job.output_webm.write_bytes(b"fake-alpha-webm")
            probes[str(job.asset_id)] = _fake_motion_probe()
        return probes, {}

    monkeypatch.setattr(
        pipeline_module,
        "render_html_alpha_webm_batch",
        fake_batch,
    )
    monkeypatch.setattr(
        pipeline_module,
        "probe_media",
        lambda _path: _fake_motion_probe(),
    )
    monkeypatch.setattr(
        pipeline_module,
        "probe_webm_has_alpha",
        lambda _path: True,
    )
    items = [
        {
            "asset_id": "mograph_01",
            "kind": "graphic",
            "template": "kinetic_title",
            "params": {"title": "Mesmo card"},
            "dock": "bottom",
            "start_sec": 0.5,
            "end_sec": 2.5,
            "enforce_reading_time": False,
        },
        {
            "asset_id": "mograph_05",
            "kind": "graphic",
            "template": "kinetic_title",
            "params": {"title": "Mesmo card"},
            "dock": "bottom",
            "start_sec": 3.0,
            "end_sec": 5.0,
            "enforce_reading_time": False,
        },
    ]
    output = tmp_path / "out"
    result = apply_motion_project(
        output_dir=output,
        job_state_path=job_path,
        items=items,
        generate_review_html=False,
    )
    assert result.status == "completed"
    assert render_jobs == [1]
    manifest = json.loads(Path(result.manifest_path).read_text())
    motion_assets = [
        asset
        for asset in manifest["assets"]
        if asset["asset_id"] in {"mograph_01", "mograph_05"}
    ]
    assert len(motion_assets) == 2
    assert motion_assets[0]["path"] == motion_assets[1]["path"]
    motion_path = Path(motion_assets[0]["path"])
    assert motion_path.is_file()
    assert not (motion_path.parent / "mograph_05.webm").exists()

    root = ET.parse(result.kdenlive_path).getroot()
    motion_chains = [
        element
        for element in root
        if element.tag in {"chain", "producer"}
        and motion_path.name in _resource_value(element)
    ]
    assert motion_chains
    chain_ids = {str(element.get("id") or "") for element in motion_chains}
    main_bin = root.find("playlist[@id='main_bin']")
    assert main_bin is not None
    bin_entries = [
        str(entry.get("producer") or "")
        for entry in main_bin.findall("entry")
        if str(entry.get("producer") or "") in chain_ids
    ]
    assert len(set(bin_entries)) == 1
    motion_playlists = [
        playlist
        for playlist in root.findall("playlist")
        if playlist.get("id") != "main_bin"
        and any(
            str(entry.get("producer") or "") in chain_ids
            for entry in playlist.findall("entry")
        )
    ]
    assert motion_playlists
    playlist_producers = {
        str(entry.get("producer") or "")
        for playlist in motion_playlists
        for entry in playlist.findall("entry")
        if str(entry.get("producer") or "") in chain_ids
    }
    assert len(playlist_producers) == 1

    second = apply_motion_project(
        output_dir=output,
        job_state_path=job_path,
        items=items,
        generate_review_html=False,
    )
    assert second.status == "completed"
    assert render_jobs == [1]

    renamed_item = dict(items[1])
    renamed_item["asset_id"] = "mograph_06"
    third = apply_motion_project(
        output_dir=output,
        job_state_path=job_path,
        items=[renamed_item],
        generate_review_html=False,
    )
    assert third.status == "completed"
    assert render_jobs == [1]
    manifest3 = json.loads(Path(third.manifest_path).read_text())
    renamed = next(
        asset
        for asset in manifest3["assets"]
        if asset["asset_id"] == "mograph_06"
    )
    assert Path(renamed["path"]) == motion_path


def test_youtube_upload_chapters_strict_order_spacing_and_clean_titles(
    tmp_path: Path,
) -> None:
    from vf_core.validator import _collect_attributions, _credits_markdown
    from vf_core.workspace import (
        _finalize_chapters,
        build_project_dashboard_html,
        build_youtube_upload_md,
        ensure_project_layout,
    )

    short_dir = tmp_path / "short_chapters"
    short_dir.mkdir()
    short_job = _write_chapter_job(
        short_dir,
        [
            {"edited_start_sec": 0.0, "text": "Abertura oficial do vídeo completo"},
            {"edited_start_sec": 12.0, "text": "Bloco intermediário do conteúdo"},
            {"edited_start_sec": 24.0, "text": "Encerramento final do projeto"},
        ],
        duration=25.0,
    )
    short_chapters = extract_chapters_from_job(short_job)
    assert short_chapters[0] == ("00:00", "Início")
    assert len(short_chapters) <= 2
    short_seconds = []
    for stamp, title in short_chapters:
        minutes, seconds = (int(part) for part in stamp.split(":"))
        value = minutes * 60 + seconds
        assert 0 <= value < 25.0
        assert "..." not in title
        assert "  " not in title
        assert len(title) <= 64
        short_seconds.append(value)
    assert short_seconds == sorted(set(short_seconds))
    for previous, current in zip(
        short_seconds,
        short_seconds[1:],
        strict=False,
    ):
        assert current - previous >= 10.0

    long_dir = tmp_path / "long_chapters"
    long_dir.mkdir()
    long_job = _write_chapter_job(
        long_dir,
        [
            {"edited_start_sec": 0.0, "text": "Abertura oficial do vídeo completo"},
            {
                "edited_start_sec": 90.0,
                "text": (
                    "E...   relatório   final   do   projeto   completo "
                    "<script>alert(1)</script>"
                ),
            },
            {
                "edited_start_sec": 180.0,
                "text": "Estratégia final aprovada para o lançamento",
            },
        ],
        duration=300.0,
    )
    upload = build_youtube_upload_md(long_dir, job_state_path=long_job)
    markdown = upload.read_text(encoding="utf-8")
    assert markdown.startswith("# Upload — YouTube")
    assert "- 00:00 Início" in markdown
    assert "<script>" not in markdown
    bullet_titles = [
        line[2:].split(" ", 1)[1]
        for line in markdown.splitlines()
        if line.startswith("- ") and ":" in line[:8]
        and line not in {"- 00:00 Início"}
    ]
    for title in bullet_titles:
        assert len(title) <= 64
        assert "..." not in title
        assert "  " not in title
        assert not title.endswith((".", ",", ";", ":", "!", "?"))
        assert title[:1].isupper()
    chapters = extract_chapters_from_job(long_job)
    parsed = [
        (
            int(stamp.split(":")[0]) * 60 + int(stamp.split(":")[1]),
            title,
        )
        for stamp, title in chapters
    ]
    assert parsed[0][0] == 0
    for previous, current in zip(parsed, parsed[1:], strict=False):
        assert current[0] > previous[0]
        assert current[0] - previous[0] >= 10.0
        assert current[0] < 300.0

    filtered = _finalize_chapters(
        [
            ("00:00", "Início"),
            ("00:05", "Muito cedo demais"),
            ("00:12", "E...   título   limpo   final   agora"),
            ("00:15", "Outro capítulo colado"),
            ("05:00", "Além do final do vídeo"),
        ],
        300.0,
    )
    assert filtered[0] == ("00:00", "Início")
    assert [stamp for stamp, _title in filtered] == ["00:00", "00:12"]
    assert "..." not in filtered[1][1]
    assert "  " not in filtered[1][1]
    assert len(filtered[1][1]) <= 64

    manifest_assets = [
        {
            "asset_id": "cc1",
            "path": "/tmp/cc1.png",
            "creator": "Ada <script>x</script>",
            "license": "CC-BY",
            "license_version": "4.0",
            "provider": "openverse",
            "source_url": "https://example.test/cc1",
            "meta": {
                "title": "Foto <script>alert(1)</script>",
                "attribution_required": True,
            },
        },
        {
            "asset_id": "cc2",
            "path": "/tmp/cc2.png",
            "creator": "Bob",
            "license": "CC-BY",
            "license_version": "4.0",
            "provider": "openverse",
            "source_url": "https://example.test/cc2",
            "meta": {
                "title": "Segunda foto",
                "attribution_required": True,
            },
        },
    ]
    entries, incomplete = _collect_attributions(
        [
            (
                "broll",
                tmp_path / "broll.json",
                {"assets": manifest_assets},
            )
        ]
    )
    assert incomplete == []
    assert all(entry["attribution_required"] is True for entry in entries)
    credits_markdown = _credits_markdown(entries, "video.kdenlive")
    assert "<script>" not in credits_markdown
    for token in (
        "Ada &lt;script&gt;x&lt;/script&gt;",
        "Foto &lt;script&gt;alert(1)&lt;/script&gt;",
        "Segunda foto",
        "CC-BY",
        "4.0",
        "https://example.test/cc1",
        "https://example.test/cc2",
    ):
        assert token in credits_markdown
    _missing_entries, missing_incomplete = _collect_attributions(
        [
            (
                "broll",
                tmp_path / "broll_missing.json",
                {
                    "assets": [
                        {
                            "asset_id": "missing",
                            "path": "/tmp/missing.png",
                            "creator": "",
                            "license": "CC-BY",
                            "source_url": "",
                            "meta": {"attribution_required": True},
                        }
                    ]
                },
            )
        ]
    )
    assert missing_incomplete == ["missing"]

    out = tmp_path / "dash_project"
    layout = ensure_project_layout(out)
    reports = layout.relatorios_dir
    (reports / "qa_metrics.json").write_text(
        json.dumps(
            {
                "black_frames_count": 3,
                "letterbox_bars_count": 1,
                "frozen_frames_count": 0,
                "frames_analyzed": 8,
                "ok": False,
            }
        ),
        encoding="utf-8",
    )
    (reports / "final_validation_report.json").write_text(
        json.dumps(
            {
                "ok": True,
                "audio_loudness": {
                    "effective_lufs": -16.4,
                    "true_peak_dbtp": -1.6,
                },
                "spatial_collisions": ["collision-a", "collision-b"],
                "spatial_collisions_count": 2,
            }
        ),
        encoding="utf-8",
    )
    (reports / "qa_contact_sheet.png").write_bytes(b"png")
    (layout.manifests_dir / "broll.json").write_text(
        json.dumps(
            {
                "assets": [
                    {
                        "asset_id": "b1",
                        "title": "<script>alert(5)</script>",
                        "approved": True,
                    },
                    {
                        "asset_id": "b2",
                        "title": "Segundo",
                        "approved": True,
                    },
                ]
            }
        ),
        encoding="utf-8",
    )
    (layout.manifests_dir / "motion.json").write_text(
        json.dumps(
            {
                "assets": [
                    {"asset_id": "m1", "approved": True},
                    {"asset_id": "m2", "approved": True},
                    {"asset_id": "m3", "approved": True},
                ]
            }
        ),
        encoding="utf-8",
    )
    (out / "short_01").mkdir()
    job_path = layout.state_dir / "job_state.json"
    job_path.write_text(
        json.dumps(
            {
                "layout_version": 2,
                "source_video": "/tmp/source<script>alert(7)</script>.mp4",
                "completed_stages": ["cut", "broll", "motion", "audio"],
                "manifests": {
                    "broll": str(layout.manifests_dir / "broll.json"),
                    "motion": str(layout.manifests_dir / "motion.json"),
                },
            }
        ),
        encoding="utf-8",
    )
    dashboard_path = build_project_dashboard_html(
        out,
        job_state_path=job_path,
    )
    dashboard = dashboard_path.read_text(encoding="utf-8")
    assert "<script>" not in dashboard
    assert "black_frames_count" in dashboard
    assert "letterbox_bars_count" in dashboard
    assert "spatial_collisions" in dashboard
    assert "FAIL" in dashboard
    assert "-16.4" in dashboard
    assert "B-rolls" in dashboard
    assert "MoGraphs" in dashboard
    assert "Shorts" in dashboard
    import re as _re

    hrefs = _re.findall(r'href="([^"]*qa_contact_sheet\.png)"', dashboard)
    assert hrefs
    assert (dashboard_path.parent / hrefs[0]).resolve().is_file()
