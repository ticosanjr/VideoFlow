from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
from vf_core.contracts import (
    EditedSentence,
    EditedTranscript,
    EditedWord,
)
from vf_core.transcript import sanitize_transcript_text

from vf_decup import acoustic, media, models, reports, verify


def _make_plan(
    ranges: list[tuple[int, int]],
    *,
    total_frames: int | None = None,
    risky_cuts: list[models.RiskyCut] | None = None,
    dropped_clip_ids: list[int] | None = None,
    applied_trims: list[models.ClipTrim] | None = None,
    force_fades: dict[int, tuple[bool, bool]] | None = None,
) -> models.CutPlan:
    fps_num = 30
    timeline_cursor = 0
    segments: list[models.CutSegment] = []
    for index, (source_in_frame, source_out_frame) in enumerate(ranges):
        duration = source_out_frame - source_in_frame
        timeline_in_frame = timeline_cursor
        timeline_out_frame = timeline_in_frame + duration
        timeline_cursor = timeline_out_frame
        source_in = models.frame_to_sample(
            source_in_frame, fps_num, 1
        )
        source_out = models.frame_to_sample(
            source_out_frame, fps_num, 1
        )
        timeline_in = models.frame_to_sample(
            timeline_in_frame, fps_num, 1
        )
        timeline_out = models.frame_to_sample(
            timeline_out_frame, fps_num, 1
        )
        force_in, force_out = (force_fades or {}).get(index, (False, False))
        segments.append(
            models.CutSegment(
                clip_id=f"s{index}",
                source_in_frame=source_in_frame,
                source_out_frame=source_out_frame,
                timeline_in_frame=timeline_in_frame,
                timeline_out_frame=timeline_out_frame,
                audio_source_in_sample=source_in,
                audio_source_out_sample=source_out,
                audio_timeline_in_sample=timeline_in,
                audio_timeline_out_sample=timeline_out,
                fade_in_samples=0,
                fade_out_samples=0,
                first_word_start_sample=source_in,
                last_word_end_sample=source_out,
                force_fade_in=force_in,
                force_fade_out=force_out,
            )
        )
    if total_frames is None:
        max_source = max((end for _start, end in ranges), default=0)
        total_frames = max(max_source, timeline_cursor) + 100
    info = models.MediaInfo(
        path="/tmp/vf_decup_perf_hotpaths_source.mp4",
        duration_sec=total_frames / fps_num,
        width=1920,
        height=1080,
        fps_num=fps_num,
        fps_den=1,
        sample_rate=models.SAMPLE_RATE,
        total_frames=total_frames,
        has_audio=True,
        audio_duration_samples=total_frames * models.SAMPLE_RATE // fps_num,
    )
    total_samples = (
        models.frame_to_sample(
            segments[-1].timeline_out_frame, fps_num, 1
        )
        if segments
        else 0
    )
    return models.CutPlan(
        source_path=info.path,
        media=info,
        aggressiveness="tight",
        spacing=models.resolve_spacing("tight"),
        cut_mode="hard",
        segments=segments,
        removed_segments=[],
        total_timeline_samples=total_samples,
        edited_duration_sec=total_samples / models.SAMPLE_RATE,
        risky_cuts=risky_cuts or [],
        dropped_clip_ids=dropped_clip_ids or [],
        applied_trims=applied_trims or [],
    )


def _word(
    word_id: int,
    clip_id: int,
    index_in_clip: int,
    start: int,
    end: int,
    text: str,
    *,
    dropped: bool = False,
    drop_reason: str | None = None,
    flags: list[str] | None = None,
) -> models.WordNode:
    return models.WordNode(
        word_id=word_id,
        clip_id=clip_id,
        index_in_clip=index_in_clip,
        text=text,
        norm_text=text,
        phonetic_start_sample=start,
        phonetic_end_sample=end,
        acoustic_start_sample=start,
        acoustic_end_sample=end,
        flags=flags or [],
        dropped=dropped,
        drop_reason=drop_reason,
    )


def _clip(
    clip_id: int,
    start: int,
    end: int,
    *,
    text: str = "",
    flags: list[str] | None = None,
) -> models.AtomicClip:
    return models.AtomicClip(
        clip_id=clip_id,
        kind="speech",
        start_sample=start,
        end_sample=end,
        text=text,
        flags=flags or [],
        words=[],
    )


def _reference_build_edited_transcript(
    plan: models.CutPlan,
    graph: models.WordGraph,
    *,
    language: str = "pt",
    edited_video: str = "",
    glossary: list[str] | None = None,
    text_corrections: dict[str, str] | None = None,
) -> EditedTranscript:
    words = sorted(
        (word for word in graph.words if not word.dropped),
        key=lambda word: (word.acoustic_start_sample, word.word_id),
    )
    clip_by_id = {clip.clip_id: clip for clip in graph.clips}
    duration = plan.edited_duration_sec
    used_word_ids: set[int] = set()
    sentences: list[EditedSentence] = []
    last_word_end = 0.0
    last_sentence_end = 0.0
    for segment in sorted(
        plan.segments, key=lambda item: item.timeline_in_frame
    ):
        source_in = segment.audio_source_in_sample
        source_out = segment.audio_source_out_sample
        offset_samples = (
            segment.audio_timeline_in_sample
            - segment.audio_source_in_sample
        )
        selected: list[tuple[int, int, int, int]] = []
        for word in words:
            if word.word_id in used_word_ids:
                continue
            word_start = word.acoustic_start_sample
            word_end = word.acoustic_end_sample
            start = max(word_start, source_in)
            end = min(word_end, source_out)
            if end <= start:
                center = (word_start + word_end) // 2
                if not (source_in <= center < source_out):
                    continue
                start = max(source_in, min(word_start, source_out - 1))
                end = min(source_out, max(word_end, start + 1))
            selected.append((word.word_id, word.clip_id, start, end))
        groups: list[list[tuple[int, int, int, int]]] = []
        for item in selected:
            if groups and groups[-1][0][1] == item[1]:
                groups[-1].append(item)
            else:
                groups.append([item])
        for group in groups:
            clip_id = group[0][1]
            words_out: list[EditedWord] = []
            for word_id, _clip_id, start, end in group:
                word = next(w for w in words if w.word_id == word_id)
                used_word_ids.add(word_id)
                edited_start = reports._clamp_seconds(
                    (start + offset_samples) / models.SAMPLE_RATE,
                    duration,
                )
                edited_end = reports._clamp_seconds(
                    (end + offset_samples) / models.SAMPLE_RATE,
                    duration,
                )
                edited_end = max(edited_start, edited_end)
                if edited_start < last_word_end:
                    edited_start = last_word_end
                    edited_end = max(edited_start, edited_end)
                words_out.append(
                    EditedWord(
                        word=word.text,
                        edited_start_sec=round(edited_start, 6),
                        edited_end_sec=round(edited_end, 6),
                        source_start_sec=round(
                            start / models.SAMPLE_RATE, 6
                        ),
                        source_end_sec=round(
                            end / models.SAMPLE_RATE, 6
                        ),
                        clip_id=str(clip_id),
                        prob=(
                            word.asr_prob
                            if word.asr_prob is not None
                            else 1.0
                        ),
                        timing_source=(
                            "ctc"
                            if word.align_source == "mms"
                            else "whisper"
                        ),
                    )
                )
                last_word_end = edited_end
            first_start = group[0][2]
            last_end = group[-1][3]
            sentence_start = reports._clamp_seconds(
                (first_start + offset_samples) / models.SAMPLE_RATE,
                duration,
            )
            sentence_end = reports._clamp_seconds(
                (last_end + offset_samples) / models.SAMPLE_RATE,
                duration,
            )
            sentence_end = max(sentence_start, sentence_end)
            if sentence_start < last_sentence_end:
                sentence_start = last_sentence_end
                sentence_end = max(sentence_start, sentence_end)
            text = " ".join(item.word for item in words_out)
            if not text:
                clip = clip_by_id.get(clip_id)
                text = clip.text.strip() if clip is not None else ""
            sentences.append(
                EditedSentence(
                    id=len(sentences),
                    clip_id=str(clip_id),
                    edited_start_sec=round(sentence_start, 6),
                    edited_end_sec=round(sentence_end, 6),
                    source_start_sec=round(
                        first_start / models.SAMPLE_RATE, 6
                    ),
                    source_end_sec=round(
                        last_end / models.SAMPLE_RATE, 6
                    ),
                    text=text,
                    words=words_out,
                )
            )
            last_sentence_end = sentence_end
    transcript = EditedTranscript(
        origin="vf_decup",
        language=language,
        source_video=str(Path(plan.source_path).resolve()),
        edited_video=edited_video,
        fps_num=plan.media.fps_num,
        fps_den=plan.media.fps_den,
        width=plan.media.width,
        height=plan.media.height,
        edited_duration_sec=duration,
        sentences=sentences,
    )
    return sanitize_transcript_text(
        transcript,
        glossary=tuple(glossary or ()),
        replacements=text_corrections or None,
    )


def test_build_edited_transcript_indexed_handles_spanning_and_unsorted_words() -> None:
    plan = _make_plan([(0, 100), (200, 320), (400, 500)])
    sample_rate = models.SAMPLE_RATE
    seg0_in = models.frame_to_sample(0, 30, 1)
    seg0_out = models.frame_to_sample(100, 30, 1)
    seg1_in = models.frame_to_sample(200, 30, 1)
    seg1_out = models.frame_to_sample(320, 30, 1)
    seg2_in = models.frame_to_sample(400, 30, 1)
    seg2_out = models.frame_to_sample(500, 30, 1)
    words = [
        _word(9, 2, 0, seg2_in, seg2_in + 4000, "casa"),
        _word(0, 0, 0, seg0_in, seg0_in + 6000, "olá"),
        _word(5, 1, 0, seg0_out - 2000, seg0_out + 2000, "atravessa"),
        _word(3, 0, 1, seg0_in + 5000, seg0_out - 1000, "sobreposta"),
        _word(8, 1, 2, seg1_in + 5000, seg1_in + 8000, "teste"),
        _word(7, 1, 1, seg1_in + 1000, seg1_in + 4000, " -"),
        _word(6, 1, 3, seg1_in + 8000, seg1_in + 9000, "3"),
        _word(4, 0, 2, seg0_in + 6000, seg0_in + 7000, "."),
        _word(2, 1, 4, seg1_out - 1000, seg1_out, "fim"),
        _word(10, 2, 1, seg2_in + 4000, seg2_in + 7000, "descartada", dropped=True),
        _word(11, 2, 2, seg2_in + 7000, seg2_in + 10000, "5"),
        _word(12, 2, 3, seg2_in + 10000, seg2_in + 11000, ",5"),
        _word(13, 2, 4, seg2_in + 11000, seg2_in + 12000, "fim"),
    ]
    word_by_id = {word.word_id: word for word in words}
    order = [9, 5, 0, 3, 8, 7, 6, 4, 2, 10, 11, 12, 13]
    graph = models.WordGraph(
        duration_samples=plan.media.duration_samples,
        words=[word_by_id[word_id] for word_id in order],
        clips=[
            _clip(0, seg0_in, seg0_out, text="clip 0"),
            _clip(1, seg1_in, seg1_out, text="clip 1"),
            _clip(2, seg2_in, seg2_out, text="clip 2"),
        ],
    )
    ours = reports.build_edited_transcript(plan, graph)
    expected = _reference_build_edited_transcript(plan, graph)
    assert ours.model_dump(mode="json") == expected.model_dump(mode="json")
    texts = [word.word for sentence in ours.sentences for word in sentence.words]
    assert "atravessa" in texts
    assert "descartada" not in texts
    assert sample_rate > 0
    corrected = reports.build_edited_transcript(
        plan,
        graph,
        glossary=["Casa"],
        text_corrections={"teste": "teste!"},
    )
    expected_corrected = _reference_build_edited_transcript(
        plan,
        graph,
        glossary=["Casa"],
        text_corrections={"teste": "teste!"},
    )
    assert (
        corrected.model_dump(mode="json")
        == expected_corrected.model_dump(mode="json")
    )


def _reference_nearest_clip(
    clips: list[models.AtomicClip],
    sample: int,
) -> models.AtomicClip | None:
    if not clips:
        return None
    return min(
        clips,
        key=lambda clip: min(
            abs(sample - clip.start_sample),
            abs(sample - clip.end_sample),
        ),
    )


def _reference_audit_risky_cuts(
    plan: models.CutPlan,
    rms_db_10ms: np.ndarray,
    *,
    noise_floor_db: float = -60.0,
    margin_db: float = reports.RISKY_CUT_MARGIN_DB,
    clips: list[models.AtomicClip] | None = None,
) -> list[models.RiskyCut]:
    rms = np.asarray(rms_db_10ms, dtype=np.float64)
    threshold = max(
        noise_floor_db + margin_db,
        reports.RISKY_CUT_ABSOLUTE_FLOOR_DB,
    )
    bin_samples = max(1, plan.media.sample_rate // 100)
    risky: list[models.RiskyCut] = []
    for segment in plan.segments:
        for edge, source_frame in (
            ("start", segment.source_in_frame),
            ("end", segment.source_out_frame),
        ):
            if (
                source_frame <= 0
                or source_frame >= plan.media.total_frames
            ):
                continue
            source_sample = models.frame_to_sample(
                source_frame,
                plan.media.fps_num,
                plan.media.fps_den,
                plan.media.sample_rate,
            )
            index = source_sample // bin_samples
            if index >= rms.size:
                continue
            edge_db = float(rms[index])
            if not np.isfinite(edge_db) or edge_db <= threshold:
                continue
            edit_sample = (
                segment.audio_timeline_in_sample
                if edge == "start"
                else segment.audio_timeline_out_sample
            )
            matched = _reference_nearest_clip(clips or [], source_sample)
            risky.append(
                models.RiskyCut(
                    clip_id=(
                        f"C{matched.clip_id}"
                        if matched is not None
                        else segment.clip_id
                    ),
                    edge=edge,
                    edit_sec=edit_sample / models.SAMPLE_RATE,
                    source_sec=source_sample / plan.media.sample_rate,
                    edge_db=edge_db,
                    margin_above_floor_db=min(
                        edge_db - noise_floor_db,
                        reports.RISKY_CUT_MARGIN_CAP_DB,
                    ),
                    nearby_word=(
                        matched.text.split()[0]
                        if matched and matched.text
                        else ""
                    ),
                )
            )
    return risky


def test_audit_risky_cuts_indexed_matches_linear_with_long_clips() -> None:
    plan = _make_plan([(0, 100), (150, 250), (300, 400)])
    rms = np.full(1000, -20.0, dtype=np.float64)
    rms[400:] = -70.0
    clips = [
        _clip(10, 0, 500_000, text="longo"),
        _clip(3, 80_000, 90_000, text="primeiro"),
        _clip(7, 70_000, 80_000, text="empate"),
        _clip(2, 150_000, 190_000, text="meio"),
        _clip(1, 240_000, 260_000, text="centro"),
        _clip(8, 300_000, 310_000, text="borda"),
        _clip(4, 330_000, 340_000, text="depois"),
    ]
    ours = reports.audit_risky_cuts(
        plan,
        rms,
        noise_floor_db=-60.0,
        clips=clips,
    )
    expected = _reference_audit_risky_cuts(
        plan,
        rms,
        noise_floor_db=-60.0,
        clips=clips,
    )
    assert [item.model_dump() for item in ours] == [
        item.model_dump() for item in expected
    ]
    assert ours
    no_clips = reports.audit_risky_cuts(
        plan,
        rms,
        noise_floor_db=-60.0,
    )
    expected_no_clips = _reference_audit_risky_cuts(
        plan,
        rms,
        noise_floor_db=-60.0,
    )
    assert [item.model_dump() for item in no_clips] == [
        item.model_dump() for item in expected_no_clips
    ]


def _reference_apply_k_weighting_fft(audio: np.ndarray) -> np.ndarray:
    data = np.asarray(audio, dtype=np.float64)
    if data.ndim != 1:
        raise ValueError("audio_16k must be a 1-D array")
    size = data.size
    if size == 0:
        return np.empty(0, dtype=np.float64)
    block_size = media.K_WEIGHTING_FFT_SIZE
    response = media._k_weighting_frequency_response(block_size)
    overlap = block_size // 2
    hop = block_size - overlap
    filtered = np.empty(size, dtype=np.float64)
    position = 0
    while position < size:
        block = np.zeros(block_size, dtype=np.float64)
        source_start = position - overlap
        copy_start = max(0, source_start)
        copy_end = min(size, position + hop)
        if copy_end > copy_start:
            block[
                copy_start - source_start : copy_end - source_start
            ] = data[copy_start:copy_end]
        spectrum = np.fft.rfft(block) * response
        convolved = np.fft.irfft(spectrum, n=block_size)
        valid = min(hop, size - position)
        filtered[position : position + valid] = convolved[
            overlap : overlap + valid
        ]
        position += hop
    return filtered


def test_k_weighting_fft_vectorized_matches_reference_all_lengths() -> None:
    rng = np.random.default_rng(20261225)
    for size in (0, 1, 100, 8191, 8192, 8193, 16384, 16385, 50000, 160000):
        audio = rng.standard_normal(size)
        ours = media._apply_k_weighting_fft(audio)
        expected = _reference_apply_k_weighting_fft(audio)
        assert np.allclose(ours, expected, rtol=0.0, atol=1e-11)


def test_k_weighting_response_cache_is_readonly() -> None:
    response = media._k_weighting_frequency_response(16384)
    assert response.flags.writeable is False
    assert response is media._k_weighting_frequency_response(16384)
    with pytest.raises(ValueError):
        response[0] = 0.0


def _reference_normalize_audio(
    audio_16k: np.ndarray,
    *,
    target_lufs: float = media.TARGET_LUFS,
) -> tuple[np.ndarray, float, float, float]:
    audio = np.asarray(audio_16k, dtype=np.float64)
    if audio.ndim != 1:
        raise ValueError("audio_16k must be a 1-D array")
    if audio.size == 0:
        return (
            np.empty(0, dtype=np.float32),
            media.SILENCE_LUFS,
            0.0,
            media.SILENCE_LUFS,
        )
    if not bool(np.all(np.isfinite(audio))):
        audio = np.nan_to_num(
            audio, nan=0.0, posinf=0.0, neginf=0.0
        )
    if float(np.max(np.abs(audio))) <= 1e-12:
        return (
            np.zeros(audio.shape, dtype=np.float32),
            media.SILENCE_LUFS,
            0.0,
            media.SILENCE_LUFS,
        )
    input_lufs = media.measure_k_weighted_lufs_16k(audio)
    if input_lufs <= media.SILENCE_GAIN_THRESHOLD_LUFS:
        gain_db = 0.0
    else:
        gain_db = max(
            media.MIN_LINEAR_GAIN_DB,
            min(
                media.MAX_LINEAR_GAIN_DB,
                float(target_lufs) - input_lufs,
            ),
        )
    boosted = audio * (10.0 ** (gain_db / 20.0))
    output = media._soft_clip(boosted)
    output_lufs = media.measure_k_weighted_lufs_16k(output)
    return (
        np.ascontiguousarray(output, dtype=np.float32),
        float(input_lufs),
        float(gain_db),
        float(output_lufs),
    )


def test_normalize_audio_matches_reference_within_tolerance() -> None:
    sample_rate = 16000
    timestamps = np.arange(sample_rate * 2, dtype=np.float64) / sample_rate
    composite = (
        0.08 * np.sin(2.0 * np.pi * 220.0 * timestamps)
        + 0.04 * np.sin(2.0 * np.pi * 1000.0 * timestamps)
        + 0.02 * np.sin(2.0 * np.pi * 4000.0 * timestamps)
    )
    composite[10000:18000] = 0.0
    clipped = np.zeros(160 * 100, dtype=np.float64)
    clipped[::160] = 0.2
    loud = 2.0 * np.sin(2.0 * np.pi * 1000.0 * timestamps)
    short = 0.02 * np.sin(
        2.0 * np.pi * 1000.0 * timestamps[:1600]
    )
    for signal in (composite, clipped, loud, short):
        ours = media.normalize_audio_linear_mem(
            signal.astype(np.float32)
        )
        expected = _reference_normalize_audio(
            signal.astype(np.float32)
        )
        assert ours[0].dtype == np.float32
        assert np.array_equal(ours[0], expected[0])
        assert abs(ours[1] - expected[1]) <= 1e-6
        assert abs(ours[2] - expected[2]) <= 1e-6
        assert abs(ours[3] - expected[3]) <= 1e-6


def _reference_true_runs(mask: list[bool]) -> list[tuple[int, int]]:
    runs: list[tuple[int, int]] = []
    start: int | None = None
    for index, value in enumerate(mask):
        if value and start is None:
            start = index
        elif not value and start is not None:
            runs.append((start, index))
            start = None
    if start is not None:
        runs.append((start, len(mask)))
    return runs


def test_find_true_runs_matches_reference_edge_cases() -> None:
    masks = [
        [],
        [False] * 10,
        [True] * 10,
        [True] + [False] * 9,
        [False] * 9 + [True],
        [True, False] * 5,
        [False, True] * 5,
        [True, True, False, True, False, False, True, True, True],
    ]
    for mask in masks:
        assert acoustic.find_true_runs(np.asarray(mask)) == (
            _reference_true_runs(mask)
        )


def _reference_risky_seams(
    plan: models.CutPlan,
    graph: models.WordGraph,
    seams: list[dict[str, object]],
) -> set[int]:
    risky_indices: set[int] = set()
    segments_by_clip = {
        segment.clip_id: segment for segment in plan.segments
    }
    dropped_clip_ids = set(plan.dropped_clip_ids)
    dropped_word_ids = set(plan.dropped_word_ids)
    retake_clip_ids = {
        clip.clip_id
        for clip in graph.clips
        if "RETAKE_CANDIDATE" in clip.flags
    }
    retake_words = {
        word.word_id
        for word in graph.words
        if "RETAKE_CANDIDATE" in word.flags
    }
    trim_clip_ids = {trim.clip_id for trim in plan.applied_trims}
    trim_words = [
        word
        for word in graph.words
        if (
            word.dropped
            and (
                word.drop_reason in {"trim", "range"}
                or word.clip_id in trim_clip_ids
            )
        )
        or word.word_id in dropped_word_ids
    ]
    for index, seam in enumerate(seams):
        seam_sec = float(seam["seam_edit_sec"])
        left = segments_by_clip.get(str(seam["left_clip_id"]))
        right = segments_by_clip.get(str(seam["right_clip_id"]))
        risky = False
        if left is not None and right is not None:
            if left.force_fade_out or right.force_fade_in:
                risky = True
        for item in plan.risky_cuts:
            if (
                abs(item.edit_sec - seam_sec)
                <= verify.SEAM_RISKY_TOLERANCE_SEC
                or item.clip_id
                in {seam["left_clip_id"], seam["right_clip_id"]}
            ):
                risky = True
                break
        if not risky and plan.applied_trims and not trim_words:
            risky = True
        if not risky and left is not None and right is not None:
            gap_start = left.audio_source_out_sample
            gap_end = right.audio_source_in_sample
            low = min(gap_start, gap_end) - 4800
            high = max(gap_start, gap_end) + 4800
            if any(
                word.acoustic_end_sample > low
                and word.acoustic_start_sample < high
                for word in trim_words
            ):
                risky = True
            if not risky:
                for clip in graph.clips:
                    if clip.clip_id not in retake_clip_ids:
                        continue
                    clip_dropped = (
                        clip.clip_id in dropped_clip_ids
                        or any(
                            word.clip_id == clip.clip_id
                            and word.word_id in retake_words
                            and word.dropped
                            for word in graph.words
                        )
                    )
                    if not clip_dropped:
                        continue
                    if (
                        clip.end_sample > min(gap_start, gap_end) - 48000
                        and clip.start_sample
                        < max(gap_start, gap_end) + 48000
                    ):
                        risky = True
                        break
            if not risky:
                low_gap = min(gap_start, gap_end) - 48000
                high_gap = max(gap_start, gap_end) + 48000
                for word in graph.words:
                    if word.word_id not in retake_words or not word.dropped:
                        continue
                    if (
                        word.acoustic_end_sample > low_gap
                        and word.acoustic_start_sample < high_gap
                    ):
                        risky = True
                        break
        if risky:
            risky_indices.add(index)
    return risky_indices


def test_risky_seams_indexed_matches_linear_reference_mixed_graph() -> None:
    plan = _make_plan(
        [(0, 100), (200, 300), (400, 500), (700, 800)],
        risky_cuts=[
            models.RiskyCut(
                clip_id="s2",
                edge="start",
                edit_sec=1.0,
                source_sec=1.0,
                edge_db=-10.0,
                margin_above_floor_db=30.0,
            )
        ],
        dropped_clip_ids=[2],
        applied_trims=[
            models.ClipTrim(clip_id=1, trim_start_at_word_index=0)
        ],
        force_fades={3: (True, False)},
    )
    seg0_out = models.frame_to_sample(100, 30, 1)
    seg1_in = models.frame_to_sample(200, 30, 1)
    seg1_out = models.frame_to_sample(300, 30, 1)
    seg2_in = models.frame_to_sample(400, 30, 1)
    seg2_out = models.frame_to_sample(500, 30, 1)
    seg3_in = models.frame_to_sample(700, 30, 1)
    seg3_out = models.frame_to_sample(800, 30, 1)
    words = [
        _word(0, 0, 0, seg0_out - 2000, seg0_out - 1000, "a"),
        _word(1, 1, 0, seg1_in + 1000, seg1_in + 2000, "b"),
        _word(
            2,
            1,
            1,
            seg1_in + 3000,
            seg1_in + 4000,
            "c",
            dropped=True,
            drop_reason="trim",
        ),
        _word(
            3,
            1,
            2,
            seg1_out - 2000,
            seg1_out - 1000,
            "d",
            dropped=True,
            drop_reason="manual",
            flags=["RETAKE_CANDIDATE"],
        ),
        _word(4, 2, 0, seg2_in, seg2_in + 1000, "e"),
        _word(
            5,
            2,
            1,
            seg2_out - 2000,
            seg2_out - 1000,
            "f",
            dropped=True,
            drop_reason="range",
            flags=["RETAKE_CANDIDATE"],
        ),
        _word(6, 3, 0, seg3_in, seg3_in + 2000, "g"),
        _word(7, 3, 1, seg3_in + 5000, seg3_in + 6000, "h"),
    ]
    graph = models.WordGraph(
        duration_samples=plan.media.duration_samples,
        words=words,
        clips=[
            _clip(0, 0, seg0_out + 5000),
            _clip(1, seg1_in, seg1_out, flags=["RETAKE_CANDIDATE"]),
            _clip(
                2,
                seg2_in,
                seg2_out,
                flags=["RETAKE_CANDIDATE"],
            ),
            _clip(3, seg3_in, seg3_out),
        ],
    )
    seams: list[dict[str, object]] = [
        {
            "seam_edit_sec": 0.0,
            "left_clip_id": "s0",
            "right_clip_id": "s1",
            "risky": False,
        },
        {
            "seam_edit_sec": 3.0,
            "left_clip_id": "s1",
            "right_clip_id": "s2",
            "risky": False,
        },
        {
            "seam_edit_sec": 6.0,
            "left_clip_id": "s2",
            "right_clip_id": "s3",
            "risky": False,
        },
        {
            "seam_edit_sec": 1.0 + verify.SEAM_RISKY_TOLERANCE_SEC,
            "left_clip_id": "s0",
            "right_clip_id": "s1",
            "risky": False,
        },
        {
            "seam_edit_sec": 1.0
            + verify.SEAM_RISKY_TOLERANCE_SEC
            + 0.01,
            "left_clip_id": "s0",
            "right_clip_id": "s1",
            "risky": False,
        },
        {
            "seam_edit_sec": 4.0,
            "left_clip_id": "missing",
            "right_clip_id": "s3",
            "risky": False,
        },
    ]
    assert verify._risky_seams(plan, graph, seams) == (
        _reference_risky_seams(plan, graph, seams)
    )
    empty_trim_plan = plan.model_copy(
        update={
            "applied_trims": [
                models.ClipTrim(
                    clip_id=3, trim_start_at_word_index=0
                )
            ]
        }
    )
    empty_trim_graph = graph.model_copy(
        update={
            "words": [
                word.model_copy(update={"dropped": False, "drop_reason": None})
                for word in graph.words
            ]
        }
    )
    assert verify._risky_seams(
        empty_trim_plan, empty_trim_graph, seams
    ) == _reference_risky_seams(
        empty_trim_plan, empty_trim_graph, seams
    )


def test_detect_dead_silences_matches_reference_run_scanner() -> None:
    sample_rate = verify.VERIFY_SAMPLE_RATE
    tone_seconds = np.arange(int(0.5 * sample_rate), dtype=np.float64)
    tone = (
        0.2 * np.sin(2.0 * np.pi * 1000.0 * tone_seconds / sample_rate)
    ).astype(np.float32)
    silence = np.zeros(int(0.8 * sample_rate), dtype=np.float32)
    audio = np.concatenate((tone, silence, tone))
    ours = verify.detect_dead_silences(
        audio,
        noise_floor_db=-60.0,
        hf_floor_db=-70.0,
        max_allowed_silence_ms=500,
    )
    rms, hf_rms = verify.compute_rms_and_hf_10ms(audio)
    size = min(rms.size, hf_rms.size)
    threshold = verify.adaptive_dead_silence_threshold_db(-60.0)
    silent = rms[:size] <= threshold
    min_bins = max(1, int(round(500 / 10.0)))
    expected: list[dict[str, object]] = []
    start: int | None = None
    for index, value in enumerate(silent):
        if value and start is None:
            start = index
        elif not value and start is not None:
            if index - start >= min_bins:
                start_sec = start * 0.01
                duration_sec = (index - start) * 0.01
                expected.append(
                    {
                        "edit_sec": round(start_sec, 3),
                        "start_sec": round(start_sec, 3),
                        "end_sec": round(index * 0.01, 3),
                        "duration_sec": round(duration_sec, 3),
                    }
                )
            start = None
    if start is not None and size - start >= min_bins:
        start_sec = start * 0.01
        duration_sec = (size - start) * 0.01
        expected.append(
            {
                "edit_sec": round(start_sec, 3),
                "start_sec": round(start_sec, 3),
                "end_sec": round(size * 0.01, 3),
                "duration_sec": round(duration_sec, 3),
            }
        )
    assert ours == expected


def _linear_source_to_edit(
    plan: models.CutPlan, source_sample: int
) -> float:
    segments = sorted(
        plan.segments,
        key=lambda item: item.audio_timeline_in_sample,
    )
    for segment in segments:
        source_in = int(segment.audio_source_in_sample)
        source_out = int(segment.audio_source_out_sample)
        if source_in <= source_sample <= source_out:
            offset = source_sample - source_in
            return max(
                0.0,
                (
                    int(segment.audio_timeline_in_sample) + offset
                )
                / models.SAMPLE_RATE,
            )
    if not segments:
        return 0.0
    before = [
        segment
        for segment in segments
        if int(segment.audio_source_in_sample) <= source_sample
    ]
    if before:
        last = max(
            before,
            key=lambda item: int(item.audio_source_out_sample),
        )
        return max(
            0.0,
            int(last.audio_timeline_out_sample) / models.SAMPLE_RATE,
        )
    return max(
        0.0,
        int(segments[0].audio_timeline_in_sample) / models.SAMPLE_RATE,
    )


def _linear_edit_to_source(
    plan: models.CutPlan, edit_sec: float
) -> float:
    edit_sample = int(
        round(max(0.0, float(edit_sec)) * models.SAMPLE_RATE)
    )
    segments = sorted(
        plan.segments,
        key=lambda item: item.audio_timeline_in_sample,
    )
    for segment in segments:
        timeline_in = int(segment.audio_timeline_in_sample)
        timeline_out = int(segment.audio_timeline_out_sample)
        if timeline_in <= edit_sample <= timeline_out:
            source_sample = (
                int(segment.audio_source_in_sample)
                + edit_sample
                - timeline_in
            )
            return max(0, source_sample) / models.SAMPLE_RATE
    if not segments:
        return max(0.0, float(edit_sec))
    before = [
        segment
        for segment in segments
        if int(segment.audio_timeline_in_sample) <= edit_sample
    ]
    if before:
        last = max(
            before,
            key=lambda item: int(item.audio_timeline_out_sample),
        )
        return max(
            0.0,
            int(last.audio_source_out_sample) / models.SAMPLE_RATE,
        )
    return 0.0


def _linear_segment_id_at_source(
    plan: models.CutPlan, source_sample: int
) -> str:
    for segment in sorted(
        plan.segments,
        key=lambda item: item.audio_timeline_in_sample,
    ):
        if (
            int(segment.audio_source_in_sample)
            <= source_sample
            <= int(segment.audio_source_out_sample)
        ):
            return str(segment.clip_id)
    return str(plan.segments[0].clip_id) if plan.segments else "-"


def _linear_segment_id_at_edit(
    plan: models.CutPlan, edit_sec: float
) -> str:
    edit_sample = int(
        round(max(0.0, float(edit_sec)) * models.SAMPLE_RATE)
    )
    for segment in sorted(
        plan.segments,
        key=lambda item: item.audio_timeline_in_sample,
    ):
        if (
            int(segment.audio_timeline_in_sample)
            <= edit_sample
            <= int(segment.audio_timeline_out_sample)
        ):
            return str(segment.clip_id)
    return str(plan.segments[0].clip_id) if plan.segments else "-"


def test_segment_lookup_matches_linear_reference_including_unsorted_inputs() -> None:
    monotonic = _make_plan([(0, 100), (200, 300), (400, 500)])
    reordered = monotonic.model_copy(
        update={
            "segments": [
                monotonic.segments[2],
                monotonic.segments[0],
                monotonic.segments[1],
            ]
        }
    )
    nonmonotonic = _make_plan([(400, 500), (0, 100), (200, 300)])
    for plan in (monotonic, reordered, nonmonotonic):
        for source_sample in (
            -1,
            0,
            1000,
            160_000,
            200_000,
            320_000,
            480_000,
            640_000,
            1_000_000,
        ):
            assert reports._source_to_edit_sec(
                plan, source_sample
            ) == _linear_source_to_edit(plan, source_sample)
            assert reports._segment_id_at_source(
                plan, source_sample
            ) == _linear_segment_id_at_source(plan, source_sample)
        for edit_sec in (
            -1.0,
            0.0,
            0.5,
            3.333333,
            6.666667,
            10.0,
            40.0,
        ):
            assert reports._edit_to_source_sec(
                plan, edit_sec
            ) == _linear_edit_to_source(plan, edit_sec)
            assert reports._segment_id_at_edit(
                plan, edit_sec
            ) == _linear_segment_id_at_edit(plan, edit_sec)
