from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest

from vf_cut import asr, models, planner


def _clip(
    clip_id: int,
    start: float,
    end: float,
    *,
    text: str = "",
    vad_speech_prob: float = 1.0,
    flags: list[str] | None = None,
    retake_group: int | None = None,
    protected_left: bool = False,
    protected_right: bool = False,
) -> models.AtomicClip:
    return models.AtomicClip(
        clip_id=clip_id,
        start_sample=models.seconds_to_samples(start),
        end_sample=models.seconds_to_samples(end),
        text=text,
        vad_speech_prob=vad_speech_prob,
        flags=flags or [],  # type: ignore[arg-type]
        retake_group=retake_group,
        protected_left=protected_left,
        protected_right=protected_right,
    )


def _media(duration: float = 8.0, fps: int = 30) -> models.MediaInfo:
    return models.MediaInfo(
        path="/tmp/source.mp4",
        duration_sec=duration,
        width=640,
        height=360,
        fps_num=fps,
        fps_den=1,
        sample_rate=48000,
        channels=2,
        total_frames=int(round(duration * fps)),
        has_audio=True,
    )


def _rms(duration: float, value: float = -60.0) -> np.ndarray:
    return np.full(int(round(duration * 100)), value, dtype=np.float64)


def _audio(seconds: float) -> np.ndarray:
    return np.zeros(int(round(seconds * 16000)), dtype=np.float32)


class _Word:
    def __init__(self, word: str, start: float, end: float) -> None:
        self.word = word
        self.start = start
        self.end = end
        self.probability = 0.9


class _Segment:
    def __init__(
        self,
        text: str,
        start: float,
        end: float,
        words: list[_Word] | None = None,
        *,
        no_speech_prob: float = 0.0,
    ) -> None:
        self.text = text
        self.start = start
        self.end = end
        self.words = words or []
        self.no_speech_prob = no_speech_prob
        self.compression_ratio = 1.0


class _FakeModel:
    def __init__(self, segments: list[_Segment]) -> None:
        self.segments = list(segments)
        self.calls: list[dict[str, object]] = []

    def transcribe(self, audio: np.ndarray, **kwargs: object):
        self.calls.append(dict(kwargs))
        return iter([self.segments.pop(0)]), SimpleNamespace(
            language="pt",
            language_probability=0.9,
            duration=audio.size / 16000.0,
        )


def _transcribe_clip(clip: models.AtomicClip) -> models.AtomicClip:
    audio = _audio((clip.end_sample - clip.start_sample) / models.SAMPLE_RATE)
    empty = _Segment("", 0.0, audio.size / 16000.0, [])
    model = _FakeModel([empty, empty])
    result = asr.transcribe_clips(
        [clip],
        audio,
        model_factory=lambda *args, **kwargs: model,
    )
    return result.clips[0]


def _transcribe_text(
    text: str,
    *,
    seconds: float = 2.0,
) -> models.AtomicClip:
    clip = _clip(0, 0.0, seconds)
    audio = _audio(seconds)
    tokens = text.split()
    step = seconds / max(1, len(tokens))
    words = [
        _Word(token, index * step, index * step + step * 0.7)
        for index, token in enumerate(tokens)
    ]
    model = _FakeModel(
        [_Segment(text, 0.0, seconds, words)]
    )
    result = asr.transcribe_clips(
        [clip],
        audio,
        model_factory=lambda *args, **kwargs: model,
    )
    return result.clips[0]


def test_empty_text_with_high_vad_is_kept_as_empty_asr_check() -> None:
    result = _transcribe_clip(_clip(0, 0.0, 0.4, vad_speech_prob=0.85))

    assert result.text == ""
    assert "EMPTY_ASR_CHECK" in result.flags
    assert "HALLUCINATION" not in result.flags


def test_empty_text_with_low_vad_and_short_duration_is_hallucination() -> None:
    result = _transcribe_clip(_clip(0, 0.0, 0.4, vad_speech_prob=0.10))

    assert "HALLUCINATION" in result.flags
    assert "EMPTY_ASR_CHECK" not in result.flags


def test_empty_text_with_low_vad_but_long_duration_is_kept() -> None:
    result = _transcribe_clip(_clip(0, 0.0, 2.0, vad_speech_prob=0.10))

    assert "EMPTY_ASR_CHECK" in result.flags
    assert "HALLUCINATION" not in result.flags


def test_internal_restart_is_informative_and_keeps_text() -> None:
    result = _transcribe_text("Quando der... Quando der problema")

    assert "INTERNAL_RESTART" in result.flags
    assert "Quando der" in result.text


def test_stutter_without_restart_marker_is_not_internal_restart() -> None:
    result = _transcribe_text("do do Zuckerberg")

    assert "INTERNAL_STUTTER" in result.flags
    assert "INTERNAL_RESTART" not in result.flags


def test_default_batches_stay_within_25_seconds_and_use_050_separator() -> None:
    clips = [
        _clip(index, index * 3.0, index * 3.0 + 3.0)
        for index in range(10)
    ]
    audio = _audio(33.0)

    batches = asr.pack_clip_batches(clips, audio)

    assert len(batches) == 2
    assert all(
        batch_audio.size / 16000.0 <= 25.0
        for batch_audio, _ in batches
    )
    first_windows = batches[0][1]
    assert first_windows[1][1] == pytest.approx(3.5)
    assert len(first_windows) == 7
    assert len(batches[1][1]) == 3


def test_mmss_d_never_emits_sixty_tenths() -> None:
    assert planner._mmss_d(59.96) == "01:00.0"
    assert planner._mmss_d(539.98) == "09:00.0"


def test_audit_risky_cuts_uses_real_clip_id_and_edge_word() -> None:
    media = _media(4.0)
    clip = _clip(7, 1.0, 1.5, text="as cidades finais")
    rms = _rms(4.0)
    plan = planner.build_plan(
        media=media,
        clips=[clip],
        rms_db_10ms=rms,
    )
    segment = plan.segments[-1]
    edge_sample = models.frame_to_sample(
        segment.source_out_frame,
        media.fps_num,
        media.fps_den,
    )
    rms[edge_sample // 480] = -14.0

    risky = planner.audit_risky_cuts(
        plan,
        rms,
        noise_floor_db=-60.0,
        clips=[clip],
    )

    assert len(risky) == 1
    assert risky[0].clip_id == "C7"
    assert risky[0].edge == "end"
    assert risky[0].nearby_word == "finais"


def test_clip_plan_counts_protected_edges() -> None:
    clips = [
        _clip(
            0,
            1.0,
            2.0,
            text="um",
            protected_left=True,
            protected_right=True,
        ),
        _clip(1, 5.0, 6.0, text="dois", protected_right=True),
    ]

    plan = planner.build_plan(
        media=_media(8.0),
        clips=clips,
        rms_db_10ms=_rms(8.0),
    )

    assert plan.stats.rms_protected_edges == 3


def test_auto_drop_retakes_does_not_drop_partial_three_word_clip() -> None:
    clips = [
        _clip(0, 1.0, 2.0, text="De um lado", retake_group=0),
        _clip(1, 5.0, 6.0, text="De um lado", retake_group=0),
    ]

    plan = planner.build_plan(
        media=_media(10.0),
        clips=clips,
        rms_db_10ms=_rms(10.0),
        auto_drop_retakes=True,
    )

    assert plan.dropped_clip_ids == []
    assert plan.stats.auto_dropped_retakes == 0


def test_auto_drop_retakes_drops_full_similar_take() -> None:
    clips = [
        _clip(
            0,
            1.0,
            2.0,
            text="esta e uma frase completa",
            retake_group=0,
        ),
        _clip(
            1,
            5.0,
            6.0,
            text="esta e uma frase completa",
            retake_group=0,
        ),
    ]

    plan = planner.build_plan(
        media=_media(10.0),
        clips=clips,
        rms_db_10ms=_rms(10.0),
        auto_drop_retakes=True,
    )

    assert plan.dropped_clip_ids == [0]
    assert plan.stats.auto_dropped_retakes == 1


def test_review_flags_and_script_cover_empty_asr_and_internal_restart(
    tmp_path,
) -> None:
    clips = [
        _clip(0, 1.0, 2.0, text="", flags=["EMPTY_ASR_CHECK"]),
        _clip(
            1,
            5.0,
            7.0,
            text="Quando der... Quando der problema",
            flags=["INTERNAL_RESTART"],
        ),
    ]
    plan = planner.build_plan(
        media=_media(10.0),
        clips=clips,
        rms_db_10ms=_rms(10.0),
    )

    kinds = {flag.kind for flag in plan.review_flags}
    assert {"empty_asr_check", "internal_restart"} <= kinds

    planner._write_clip_review_artifacts(tmp_path, plan, clips)
    review = (tmp_path / "review_script.md").read_text(encoding="utf-8")
    assert "## Blocos Sem Texto (Conferir)" in review
    assert "## Reinícios Internos (Revisar no Recut)" in review
    assert "C0" in review
    assert "C1" in review


def test_clip_review_script_uses_real_risky_clip_id(tmp_path) -> None:
    media = _media(4.0)
    clip = _clip(3, 1.0, 1.5, text="as cidades finais")
    rms = _rms(4.0)
    plan = planner.build_plan(
        media=media,
        clips=[clip],
        rms_db_10ms=rms,
    )
    edge_sample = models.frame_to_sample(
        plan.segments[-1].source_out_frame,
        media.fps_num,
        media.fps_den,
    )
    rms[edge_sample // 480] = -14.0
    risky = planner.audit_risky_cuts(
        plan,
        rms,
        noise_floor_db=-60.0,
        clips=[clip],
    )
    plan = plan.model_copy(update={"risky_cuts": risky})

    planner._write_clip_review_artifacts(tmp_path, plan, [clip])
    review = (tmp_path / "review_script.md").read_text(encoding="utf-8")

    assert "C3" in review
    assert "C?" not in review
