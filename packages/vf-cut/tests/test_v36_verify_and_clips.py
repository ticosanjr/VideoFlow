from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest
from pydantic import ValidationError

from vf_cut import asr, clips, models, planner, verify


def _media() -> models.MediaInfo:
    return models.MediaInfo(
        path="/tmp/video.mp4",
        duration_sec=1.0,
        width=1920,
        height=1080,
        fps_num=30,
        fps_den=1,
        total_frames=30,
    )


def _plan(**overrides: object) -> models.CutPlan:
    values: dict[str, object] = {
        "source_path": "/tmp/video.mp4",
        "media": _media(),
        "aggressiveness": "balanced",
        "profile": models.resolve_profile("balanced"),
        "cut_mode": "hard",
        "total_timeline_samples": 0,
        "edited_duration_sec": 0.0,
    }
    values.update(overrides)
    return models.CutPlan(**values)


def test_cut_plan_version_is_40() -> None:
    assert _plan().version == "4.0"


def test_cut_plan_rejects_old_version() -> None:
    with pytest.raises(ValidationError, match="unsupported cut plan version"):
        _plan(version="3.7")


def test_cut_plan_has_confirm_verify_clip_ids() -> None:
    plan = _plan()

    assert plan.confirm_verify_clip_ids == []
    assert _plan(confirm_verify_clip_ids=[12]).confirm_verify_clip_ids == [12]


def test_clip_excision_validates_bounds_and_defaults() -> None:
    excision = models.ClipExcision(
        start_word_index=2,
        end_before_word_index=5,
        expected_start_word="como",
        expected_end_before_word="olhando",
    )

    assert excision.start_word_index == 2
    assert excision.end_before_word_index == 5
    assert excision.expected_start_word == "como"
    assert excision.expected_end_before_word == "olhando"
    assert excision.force is True

    with pytest.raises(ValidationError):
        models.ClipExcision(
            start_word_index=5,
            end_before_word_index=5,
        )
    with pytest.raises(ValidationError):
        models.ClipExcision(
            start_word_index=6,
            end_before_word_index=2,
        )


def test_clip_trim_accepts_excise_ranges_alone_or_combined() -> None:
    excision = models.ClipExcision(
        start_word_index=2,
        end_before_word_index=5,
        expected_start_word="como",
        expected_end_before_word="olhando",
    )

    alone = models.ClipTrim(clip_id=63, excise_ranges=[excision])
    combined = models.ClipTrim(
        clip_id=63,
        trim_start_at_word_index=1,
        excise_ranges=[excision],
    )

    assert alone.excise_ranges == [excision]
    assert combined.trim_start_at_word_index == 1
    assert combined.excise_ranges == [excision]

    with pytest.raises(ValidationError):
        models.ClipTrim(clip_id=63)


def test_residual_accepts_internal_restart() -> None:
    residual = models.ResidualRepetition(
        kind="internal_restart",
        sentence_ids=[63],
        snippet="como se você estivesse trabalhando, como se você estivesse olhando",
        suggested_action={
            "clip_id": 63,
            "excise_ranges": [
                {
                    "start_word_index": 4,
                    "end_before_word_index": 8,
                    "expected_start_word": "como",
                    "expected_end_before_word": "olhando",
                    "force": True,
                }
            ],
        },
    )

    assert residual.kind == "internal_restart"
    assert residual.sentence_ids == [63]


def test_verify_summary_has_plan_signature() -> None:
    summary = models.VerifySummary()

    assert summary.plan_signature == ""
    assert (
        models.VerifySummary(plan_signature="abc123").plan_signature
        == "abc123"
    )


def _band_noise(
    seconds: float,
    low_hz: float,
    high_hz: float,
    rms_dbfs: float,
    *,
    seed: int,
) -> np.ndarray:
    rng = np.random.default_rng(seed)
    count = max(1, int(round(seconds * 16000)))
    noise = rng.standard_normal(count)
    spectrum = np.fft.rfft(noise)
    frequencies = np.fft.rfftfreq(count, 1.0 / 16000)
    spectrum[(frequencies < low_hz) | (frequencies > high_hz)] = 0.0
    filtered = np.fft.irfft(spectrum, n=count)
    target = 10.0 ** (rms_dbfs / 20.0)
    current = float(np.sqrt(np.mean(filtered * filtered)))
    return (filtered * (target / current)).astype(np.float32)


def _rms_from_audio(audio: np.ndarray) -> np.ndarray:
    frame = 160
    usable = (audio.size // frame) * frame
    frames = audio[:usable].reshape(-1, frame).astype(np.float64)
    rms = np.sqrt(np.mean(frames * frames, axis=1))
    return np.maximum(20.0 * np.log10(np.maximum(rms, 1e-9)), -80.0)


def test_isolated_glitch_bridges_short_pause() -> None:
    rms = np.full(200, -40.0, dtype=np.float64)
    rms[20:80] = -20.0
    rms[140:200] = -20.0
    rms[109:111] = -34.0
    probs = np.zeros(200, dtype=np.float64)
    probs[20:80] = 1.0
    probs[140:200] = 1.0
    probs[109:111] = 0.05

    result = clips.detect_atomic_clips(
        np.zeros(2 * 16000, dtype=np.float32),
        rms,
        vad_probs_fn=lambda _: probs,
    )

    assert len(result) == 2
    assert result[0].end_sample <= result[1].start_sample
    assert all(clip.kind == "speech" for clip in result)


def test_quiet_s_tail_is_not_bridged() -> None:
    room = _band_noise(1.5, 20.0, 7500.0, -66.0, seed=3)
    times = np.arange(int(0.5 * 16000)) / 16000
    vowel = (0.10 * np.sin(2.0 * np.pi * 400.0 * times)).astype(np.float32)
    fricative = _band_noise(0.10, 4000.0, 6000.0, -44.0, seed=5)
    audio = np.concatenate(
        [
            room[: int(0.5 * 16000)],
            vowel,
            fricative,
            room[: int(0.36 * 16000)],
        ]
    )
    rms = _rms_from_audio(audio)

    result = clips.detect_atomic_clips(
        audio,
        rms,
        vad_probs_fn=lambda _: np.ones(rms.size),
    )

    assert len(result) == 1
    assert result[0].kind == "speech"
    assert result[0].end_sample >= int(1.10 * 48000)


def _asr_clip(
    clip_id: int,
    start_sec: float,
    duration_sec: float,
    text: str,
) -> models.AtomicClip:
    start = models.seconds_to_samples(start_sec)
    return models.AtomicClip(
        clip_id=clip_id,
        start_sample=start,
        end_sample=start + models.seconds_to_samples(duration_sec),
        text=text,
        vad_speech_prob=0.9,
    )


def test_short_journal_phrase_is_hallucination() -> None:
    clip = _asr_clip(0, 0.0, 0.36, "Jornal Brasil Atual.")

    asr._mark_clip_flags([clip], hotwords=None)

    assert "HALLUCINATION" in clip.flags


def test_desculpa_and_beijo_are_isolated_hallucinations() -> None:
    desculpa = _asr_clip(0, 10.0, 1.8, "Desculpa")
    beijo = _asr_clip(1, 20.0, 0.5, "Beijo.")

    asr._mark_clip_flags([desculpa, beijo], hotwords=None)

    assert "HALLUCINATION" in desculpa.flags
    assert "HALLUCINATION" in beijo.flags


def test_short_two_word_clip_between_silences_is_hallucination() -> None:
    before = _asr_clip(0, 0.0, 1.0, "conteudo anterior")
    target = _asr_clip(1, 11.0, 0.4, "É isso.")
    after = _asr_clip(2, 21.4, 0.6, "conteudo seguinte")

    asr._mark_clip_flags([before, target, after], hotwords=None)

    assert "HALLUCINATION" in target.flags


def _segmented_plan() -> models.CutPlan:
    clip = models.AtomicClip(
        clip_id=1,
        start_sample=models.seconds_to_samples(0.1),
        end_sample=models.seconds_to_samples(0.9),
        text="conteudo de teste",
    )
    return planner.build_plan(
        media=_media(),
        clips=[clip],
        rms_db_10ms=np.full(100, -20.0, dtype=np.float64),
    )


def test_plan_signature_is_deterministic_and_changes_with_plan() -> None:
    plan = _segmented_plan()
    signature = verify.compute_plan_signature(plan)

    assert signature == verify.compute_plan_signature(
        plan.model_copy(deep=True)
    )
    assert signature != verify.compute_plan_signature(
        plan.model_copy(update={"dropped_clip_ids": [99]})
    )
    changed_segments = [
        plan.segments[0].model_copy(
            update={
                "source_in_frame": plan.segments[0].source_in_frame + 1,
            }
        )
    ]
    assert signature != verify.compute_plan_signature(
        plan.model_copy(update={"segments": changed_segments})
    )


def _mapping_for_seconds(seconds: list[float]) -> list[dict[str, object]]:
    mapping: list[dict[str, object]] = []
    cursor = 0
    for duration in seconds:
        end = cursor + int(round(duration * 16000))
        mapping.append(
            {
                "edit_start_sample": cursor,
                "edit_end_sample": end,
                "source_start_sample": cursor,
                "source_end_sample": end,
                "clip_ids": [len(mapping) + 1],
            }
        )
        cursor = end
    return mapping


def test_verify_chunks_follow_segment_boundaries() -> None:
    audio = np.zeros(60 * 16000, dtype=np.float32)
    mapping = _mapping_for_seconds([8.0] * 7 + [4.0])

    chunks = verify._build_verify_chunks(audio, mapping)

    assert chunks == [
        (0, 24 * 16000),
        (24 * 16000, 48 * 16000),
        (48 * 16000, 60 * 16000),
    ]


def test_verify_chunks_split_long_segment_at_valley() -> None:
    audio = np.zeros(40 * 16000, dtype=np.float32)
    mapping = _mapping_for_seconds([40.0])

    chunks = verify._build_verify_chunks(audio, mapping)

    assert len(chunks) == 2
    assert 18 * 16000 <= chunks[0][1] <= 25 * 16000
    assert chunks[1][1] == 40 * 16000


def test_transcribe_stitched_uses_segment_chunks(monkeypatch) -> None:
    audio = np.zeros(60 * 16000, dtype=np.float32)
    mapping = _mapping_for_seconds([8.0] * 7 + [4.0])

    class Recorder:
        def __init__(self) -> None:
            self.sizes: list[float] = []

        def transcribe(self, chunk: np.ndarray, **kwargs: object):
            self.sizes.append(chunk.size / 16000.0)
            info = SimpleNamespace(
                language="pt",
                language_probability=0.9,
                duration=chunk.size / 16000.0,
            )
            return iter([]), info

    recorder = Recorder()
    monkeypatch.setattr(verify, "detect_cuda_available", lambda: False)

    verify._transcribe_stitched(
        audio,
        mapping,
        language="pt",
        model_size="tiny",
        asr_backend="faster_whisper",
        hotwords=None,
        model_factory=lambda *args, **kwargs: recorder,
    )

    assert recorder.sizes == [24.0, 24.0, 12.0]


def test_dead_silences_use_source_noise_floor() -> None:
    audio = np.full(2 * 16000, 0.008, dtype=np.float32)
    mapping = _mapping_for_seconds([2.0])

    assert verify._dead_silences(audio, mapping)
    assert (
        verify._dead_silences(
            audio,
            mapping,
            source_noise_floor_db=-60.0,
            source_hf_floor_db=-75.0,
        )
        == []
    )


def test_kept_clips_exclude_dropped_ids() -> None:
    clips = [
        _asr_clip(20, 0.0, 1.0, "descartado"),
        _asr_clip(21, 1.0, 1.0, "mantido"),
    ]
    plan = _plan(dropped_clip_ids=[20])

    kept = verify._kept_clips(clips, plan)

    assert [clip.clip_id for clip in kept] == [21]


def test_junction_lines_ignore_dropped_clips() -> None:
    clips = [
        _asr_clip(20, 0.0, 1.5, "descartado"),
        _asr_clip(21, 1.0, 1.0, "mantido um"),
        _asr_clip(22, 3.0, 1.0, "mantido dois"),
    ]
    plan = _plan(dropped_clip_ids=[20])
    mapping = [
        {
            "edit_start_sample": 0,
            "edit_end_sample": 2 * 16000,
            "source_start_sample": 0,
            "source_end_sample": 2 * 48000,
            "clip_ids": [20, 21],
        },
        {
            "edit_start_sample": 2 * 16000,
            "edit_end_sample": 4 * 16000,
            "source_start_sample": 3 * 48000,
            "source_end_sample": 4 * 48000,
            "clip_ids": [22],
        },
    ]

    lines = verify._junction_lines(
        verify._kept_clips(clips, plan),
        mapping,
    )

    assert "C20" not in "\n".join(lines)
    assert "C21" in lines[0]


def test_heard_repetitions_ignore_que_que_and_add_actions() -> None:
    mapping = _mapping_for_seconds([4.0])
    que_que = [
        {"word": "o", "start_sec": 0.0},
        {"word": "que", "start_sec": 0.1},
        {"word": "que", "start_sec": 0.2},
        {"word": "aconteceu", "start_sec": 0.3},
    ]
    repeated = [
        {"word": "alfa", "start_sec": 1.0},
        {"word": "bravo", "start_sec": 1.1},
        {"word": "charlie", "start_sec": 1.2},
        {"word": "alfa", "start_sec": 2.0},
        {"word": "bravo", "start_sec": 2.1},
        {"word": "charlie", "start_sec": 2.2},
    ]

    que_que_reps = verify._heard_repetitions(que_que, mapping)
    repeated_reps = verify._heard_repetitions(repeated, mapping)

    assert not any(
        item["kind"] == "consecutive_word" for item in que_que_reps
    )
    ngram = [
        item
        for item in repeated_reps
        if item["kind"] == "ngram_repeat"
    ]
    assert ngram
    assert ngram[0]["clip_ids"] == [1]
    assert "suggested_action" in ngram[0]


def test_heard_repetitions_ignore_rhetorical_contrast() -> None:
    mapping = _mapping_for_seconds([6.0])
    words = (
        "quem usa ia para trabalhar de quem usa ia para viver"
    ).split()
    heard = [
        {"word": word, "start_sec": index * 0.2}
        for index, word in enumerate(words)
    ]

    repetitions = verify._heard_repetitions(heard, mapping)

    assert not any(
        item["kind"] == "ngram_repeat"
        and "quem" in str(item["words"])
        for item in repetitions
    )
