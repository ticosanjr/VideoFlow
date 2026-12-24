from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from vf_core.contracts import AudioEnvelope, EditedTranscript

from vf_decup import graph as graph_module
from vf_decup import models, planner, reports


def _media(
    tmp_path: Path,
    *,
    total_frames: int = 300,
    fps_num: int = 30,
    fps_den: int = 1,
) -> models.MediaInfo:
    source = tmp_path / "source.mp4"
    source.write_bytes(b"vf_decup synthetic media")
    duration_sec = total_frames * fps_den / fps_num
    return models.MediaInfo(
        path=str(source),
        duration_sec=duration_sec,
        width=1920,
        height=1080,
        fps_num=fps_num,
        fps_den=fps_den,
        sample_rate=models.SAMPLE_RATE,
        channels=2,
        total_frames=total_frames,
        has_audio=True,
        audio_duration_samples=models.seconds_to_samples(duration_sec),
    )


def _node(
    word_id: int,
    text: str,
    start: int,
    end: int,
    *,
    clip_id: int | None = None,
    index_in_clip: int | None = None,
    align_score: float = 1.0,
    align_source: str = "mms",
    flags: list[str] | None = None,
) -> models.WordNode:
    return models.WordNode(
        word_id=word_id,
        clip_id=word_id if clip_id is None else clip_id,
        index_in_clip=word_id if index_in_clip is None else index_in_clip,
        text=text,
        norm_text="".join(ch for ch in text.lower() if ch.isalnum()),
        phonetic_start_sample=start,
        phonetic_end_sample=end,
        acoustic_start_sample=start,
        acoustic_end_sample=end,
        align_score=align_score,
        align_source=align_source,  # type: ignore[arg-type]
        flags=flags or [],  # type: ignore[arg-type]
    )


def _clip(
    clip_id: int,
    words: list[models.WordNode],
    *,
    kind: str = "speech",
    flags: list[str] | None = None,
    retake_group: int | None = None,
) -> models.AtomicClip:
    if not words:
        return models.AtomicClip(
            clip_id=clip_id,
            kind=kind,  # type: ignore[arg-type]
            start_sample=0,
            end_sample=1,
            flags=flags or [],  # type: ignore[arg-type]
            retake_group=retake_group,
        )
    return models.AtomicClip(
        clip_id=clip_id,
        kind=kind,  # type: ignore[arg-type]
        start_sample=min(word.acoustic_start_sample for word in words),
        end_sample=max(word.acoustic_end_sample for word in words),
        text=" ".join(word.text for word in words),
        flags=flags or [],  # type: ignore[arg-type]
        words=[
            models.Word(
                index=position,
                text=word.text,
                start_sample=word.acoustic_start_sample,
                end_sample=word.acoustic_end_sample,
                probability=word.asr_prob,
            )
            for position, word in enumerate(words)
        ],
        retake_group=retake_group,
    )


def _single_word_graph(
    tmp_path: Path,
    specs: list[tuple[str, int, int]],
    *,
    total_frames: int = 300,
    separate_clips: bool = False,
    sentence_ends: set[int] | None = None,
    rms_value: float = -60.0,
    nodes_overrides: dict[int, dict[str, Any]] | None = None,
) -> tuple[models.MediaInfo, models.WordGraph, Path]:
    media = _media(tmp_path, total_frames=total_frames)
    words: list[models.WordNode] = []
    clips: list[models.AtomicClip] = []
    for index, (text, start, end) in enumerate(specs):
        overrides = (nodes_overrides or {}).get(index, {})
        clip_id = index if separate_clips else 0
        word = _node(
            index,
            text,
            start,
            end,
            clip_id=clip_id,
            index_in_clip=0 if separate_clips else index,
            **overrides,
        )
        if sentence_ends and index in sentence_ends:
            word = word.model_copy(update={"is_sentence_end": True})
        words.append(word)
        if separate_clips:
            clips.append(_clip(index, [word]))
    if not separate_clips:
        clips.append(_clip(0, words))
    graph = models.WordGraph(
        duration_samples=models.seconds_to_samples(media.duration_sec),
        words=words,
        clips=clips,
    )
    work = tmp_path / "work"
    work.mkdir(parents=True, exist_ok=True)
    (work / "media.json").write_text(media.model_dump_json(), encoding="utf-8")
    (work / "word_graph.json").write_text(graph.model_dump_json(), encoding="utf-8")
    bins = max(1, graph.duration_samples // 480)
    np.save(work / "rms_10ms.npy", np.full(bins, rms_value, dtype=np.float64))
    np.save(work / "hf_rms_10ms.npy", np.full(bins, -80.0, dtype=np.float64))
    return media, graph, work


def _grouped_graph(
    tmp_path: Path,
    clip_specs: list[list[tuple[str, int, int]]],
    *,
    total_frames: int = 300,
    rms_value: float = -60.0,
) -> tuple[models.MediaInfo, models.WordGraph, Path]:
    media = _media(tmp_path, total_frames=total_frames)
    words: list[models.WordNode] = []
    clips: list[models.AtomicClip] = []
    word_id = 0
    for clip_id, specs in enumerate(clip_specs):
        clip_words: list[models.WordNode] = []
        for index_in_clip, (text, start, end) in enumerate(specs):
            word = _node(
                word_id,
                text,
                start,
                end,
                clip_id=clip_id,
                index_in_clip=index_in_clip,
            )
            words.append(word)
            clip_words.append(word)
            word_id += 1
        clips.append(_clip(clip_id, clip_words))
    graph = models.WordGraph(
        duration_samples=models.seconds_to_samples(media.duration_sec),
        words=words,
        clips=clips,
    )
    work = tmp_path / "work"
    work.mkdir(parents=True, exist_ok=True)
    (work / "media.json").write_text(media.model_dump_json(), encoding="utf-8")
    (work / "word_graph.json").write_text(graph.model_dump_json(), encoding="utf-8")
    bins = max(1, graph.duration_samples // 480)
    np.save(work / "rms_10ms.npy", np.full(bins, rms_value, dtype=np.float64))
    np.save(work / "hf_rms_10ms.npy", np.full(bins, -80.0, dtype=np.float64))
    return media, graph, work


def _write_graph_work(
    tmp_path: Path,
    media: models.MediaInfo,
    graph: models.WordGraph,
    *,
    rms_value: float = -60.0,
) -> Path:
    work = tmp_path / "work"
    work.mkdir(parents=True, exist_ok=True)
    (work / "media.json").write_text(media.model_dump_json(), encoding="utf-8")
    (work / "word_graph.json").write_text(
        graph.model_dump_json(),
        encoding="utf-8",
    )
    bins = max(1, graph.duration_samples // 480)
    np.save(
        work / "rms_10ms.npy",
        np.full(bins, rms_value, dtype=np.float64),
    )
    np.save(work / "hf_rms_10ms.npy", np.full(bins, -80.0, dtype=np.float64))
    return work


def _shift_for(plan: models.CutPlan, sample: int) -> int:
    for segment in plan.segments:
        if (
            segment.audio_source_in_sample
            <= sample
            <= segment.audio_source_out_sample
        ):
            return (
                segment.audio_timeline_in_sample
                - segment.audio_source_in_sample
            )
    return 0


def _edited_gap_ms(
    plan: models.CutPlan,
    first_word_end: int,
    second_word_start: int,
) -> float:
    shift_left = _shift_for(plan, first_word_end)
    shift_right = _shift_for(plan, second_word_start)
    return (
        ((second_word_start + shift_right) - (first_word_end + shift_left))
        / models.SAMPLE_RATE
        * 1000.0
    )


def test_graph_builds_clips_flags_and_interleaves_non_speech(
    tmp_path: Path,
) -> None:
    media = _media(tmp_path)
    aligned = [
        _node(
            0,
            "Olá",
            0,
            4800,
            clip_id=0,
            index_in_clip=0,
        ),
        _node(
            1,
            "mundo.",
            9600,
            14400,
            clip_id=0,
            index_in_clip=1,
        ),
        _node(
            2,
            "Outra",
            30000,
            34800,
            clip_id=0,
            index_in_clip=2,
        ),
    ]
    rms = np.full(500, -20.0, dtype=np.float64)
    hf = np.full(500, -80.0, dtype=np.float64)
    built = graph_module.build_word_graph(
        aligned,
        [(18000, 24000, -15.0)],
        rms,
        hf,
        media_samples=media.duration_samples,
    )
    speech = [clip for clip in built.clips if clip.kind == "speech"]
    non_speech = [clip for clip in built.clips if clip.kind == "non_speech_audio"]
    assert len(speech) == 2
    assert len(non_speech) == 1
    assert "NON_SPEECH_AUDIO" in non_speech[0].flags
    assert speech[0].text == "Olá mundo."
    assert speech[1].text == "Outra"
    assert built.words[1].is_sentence_end is True
    assert built.words[2].is_sentence_end is False
    assert [clip.clip_id for clip in built.clips] == list(range(len(built.clips)))
    assert all(word.clip_id >= 0 for word in built.words)


def test_graph_max_25_words_and_av_offset_clamp(tmp_path: Path) -> None:
    media = _media(tmp_path, total_frames=900)
    words = [
        _node(index, f"p{index}", index * 480, index * 480 + 400)
        for index in range(27)
    ]
    rms = np.full(500, -60.0, dtype=np.float64)
    hf = np.full(500, -80.0, dtype=np.float64)
    built = graph_module.build_word_graph(
        words,
        [],
        rms,
        hf,
        media_samples=media.duration_samples,
    )
    speech_clips = [clip for clip in built.clips if clip.kind == "speech"]
    assert [len(clip.words) for clip in speech_clips] == [25, 2]

    shifted = graph_module.build_word_graph(
        words[:1],
        [],
        rms,
        hf,
        media_samples=media.duration_samples,
        av_start_offset_sec=2.0,
    )
    assert shifted.words[0].phonetic_start_sample == 480 * 0 + 24000
    assert shifted.words[0].phonetic_end_sample == 400 + 24000


def test_graph_layer1_flags_hallucinations_fillers_stutter_and_retakes(
    tmp_path: Path,
) -> None:
    media = _media(tmp_path, total_frames=900)
    rms = np.full(900, -20.0, dtype=np.float64)
    hf = np.full(900, -80.0, dtype=np.float64)

    credit = graph_module.build_word_graph(
        [_node(0, "legendas", 0, 2400), _node(1, "por", 2400, 4800)],
        [],
        rms,
        hf,
        media_samples=media.duration_samples,
    )
    assert "HALLUCINATION" in credit.clips[0].flags
    assert all("HALLUCINATION" in word.flags for word in credit.words)

    filler = graph_module.build_word_graph(
        [
            _node(0, "gente", 0, 2400),
            _node(1, "tipo", 2400, 4800),
            _node(2, "ok", 4800, 7200),
        ],
        [],
        rms,
        hf,
        media_samples=media.duration_samples,
    )
    assert "FILLER" in filler.clips[0].flags

    stutter = graph_module.build_word_graph(
        [
            _node(0, "muito", 0, 2400),
            _node(1, "muito", 2400, 4800),
            _node(2, "não", 4800, 7200),
            _node(3, "não", 7200, 9600),
            _node(4, "casa", 9600, 12000),
            _node(5, "casa", 12000, 14400),
        ],
        [],
        rms,
        hf,
        media_samples=media.duration_samples,
    )
    assert "INTERNAL_STUTTER" not in stutter.words[0].flags
    assert "INTERNAL_STUTTER" not in stutter.words[2].flags
    assert "INTERNAL_STUTTER" in stutter.words[4].flags
    assert "INTERNAL_STUTTER" in stutter.clips[0].flags

    cliche = graph_module.build_word_graph(
        [_node(0, "tchau", 0, 2400)],
        [],
        rms,
        hf,
        media_samples=media.duration_samples,
    )
    assert "HALLUCINATION" in cliche.words[0].flags

    echo = graph_module.build_word_graph(
        [_node(0, "OpenCode", 0, 2400), _node(1, "FastAPI", 2400, 4800)],
        [],
        rms,
        hf,
        media_samples=media.duration_samples,
        hotwords="OpenCode, FastAPI",
    )
    assert "HALLUCINATION" in echo.clips[0].flags

    retake_words = [
        _node(index, token, index * 4800, (index + 1) * 4800)
        for index, token in enumerate(
            "vamos fazer isso agora vamos fazer isso de novo".split()
        )
    ]
    retake = graph_module.build_word_graph(
        retake_words,
        [],
        rms,
        hf,
        media_samples=media.duration_samples,
    )
    assert retake.clips[0].retake_group is not None
    assert "RETAKE_CANDIDATE" in retake.clips[0].flags
    assert "INTERNAL_RESTART" in retake.clips[0].flags
    assert any("RETAKE_CANDIDATE" in word.flags for word in retake.words)

    enum_words = [
        _node(index, token, index * 4800, (index + 1) * 4800)
        for index, token in enumerate("não tem MP4 não tem áudio".split())
    ]
    enumeration = graph_module.build_word_graph(
        enum_words,
        [],
        rms,
        hf,
        media_samples=media.duration_samples,
    )
    assert "RETAKE_CANDIDATE" not in enumeration.clips[0].flags
    assert all("RETAKE_CANDIDATE" not in word.flags for word in enumeration.words)


def test_graph_forwards_vad_probs_to_acoustic_expansion(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    media = _media(tmp_path)
    captured: dict[str, object] = {}

    def spy(
        words: list[models.WordNode],
        rms_db: np.ndarray,
        hf_db: np.ndarray,
        **kwargs: object,
    ) -> list[models.WordNode]:
        del rms_db, hf_db
        captured["vad"] = kwargs.get("vad_probs_10ms")
        return list(words)

    monkeypatch.setattr(graph_module, "expand_word_acoustic_bounds", spy)
    vad = np.full(500, 0.1, dtype=np.float64)
    built = graph_module.build_word_graph(
        [_node(0, "alfa", 0, 4800)],
        [],
        np.full(500, -60.0, dtype=np.float64),
        np.full(500, -80.0, dtype=np.float64),
        vad_probs_10ms=vad,
        media_samples=media.duration_samples,
    )
    assert captured["vad"] is vad
    assert built.words[0].text == "alfa"


def test_graph_detects_fuzzy_mid_sentence_retake_and_preserves_numbers(
    tmp_path: Path,
) -> None:
    media = _media(tmp_path, total_frames=900)
    rms = np.full(900, -20.0, dtype=np.float64)
    hf = np.full(900, -80.0, dtype=np.float64)
    fuzzy_tokens = (
        "quando o processamento fonetico termina agora "
        "o processamentos fonetico comeca"
    ).split()
    fuzzy_words = [
        _node(index, token, index * 4800, (index + 1) * 4800)
        for index, token in enumerate(fuzzy_tokens)
    ]
    fuzzy = graph_module.build_word_graph(
        fuzzy_words,
        [],
        rms,
        hf,
        media_samples=media.duration_samples,
    )
    assert any("RETAKE_CANDIDATE" in word.flags for word in fuzzy.words)
    assert any("RETAKE_CANDIDATE" in clip.flags for clip in fuzzy.clips)

    for text in (
        "passo 1 hoje passo 2 amanha",
        "primeira etapa agora segunda etapa depois",
        "nao tem MP4 nao tem audio",
    ):
        words = [
            _node(index, token, index * 4800, (index + 1) * 4800)
            for index, token in enumerate(text.split())
        ]
        built = graph_module.build_word_graph(
            words,
            [],
            rms,
            hf,
            media_samples=media.duration_samples,
        )
        assert all("RETAKE_CANDIDATE" not in word.flags for word in built.words)
        assert all("RETAKE_CANDIDATE" not in clip.flags for clip in built.clips)


def test_graph_preserves_phonetic_and_uses_expanded_acoustic_bounds(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    media = _media(tmp_path)

    def fake_expand(
        words: list[models.WordNode],
        *_args: object,
        **_kwargs: object,
    ) -> list[models.WordNode]:
        return [
            word.model_copy(
                update={
                    "acoustic_start_sample": 4320,
                    "acoustic_end_sample": 10560,
                }
            )
            for word in words
        ]

    monkeypatch.setattr(graph_module, "expand_word_acoustic_bounds", fake_expand)
    built = graph_module.build_word_graph(
        [_node(0, "alfa", 4800, 9600)],
        [],
        np.full(500, -60.0, dtype=np.float64),
        np.full(500, -80.0, dtype=np.float64),
        media_samples=media.duration_samples,
    )
    word = built.words[0]
    assert word.phonetic_start_sample == 4800
    assert word.phonetic_end_sample == 9600
    assert word.acoustic_start_sample == 4320
    assert word.acoustic_end_sample == 10560
    speech = [clip for clip in built.clips if clip.kind == "speech"][0]
    assert speech.start_sample == 4320
    assert speech.end_sample == 10560


def test_graph_cliche_hallucination_requires_short_clip_context(tmp_path: Path) -> None:
    media = _media(tmp_path, total_frames=900)
    rms = np.full(900, -60.0, dtype=np.float64)
    hf = np.full(900, -80.0, dtype=np.float64)
    phrase = [
        _node(index, token, index * 4800, (index + 1) * 4800)
        for index, token in enumerate("eu vou fazer um teste agora".split())
    ]
    phrase_built = graph_module.build_word_graph(
        phrase,
        [],
        rms,
        hf,
        media_samples=media.duration_samples,
    )
    assert all("HALLUCINATION" not in word.flags for word in phrase_built.words)
    thanks = [
        _node(index, token, index * 4800, (index + 1) * 4800)
        for index, token in enumerate("muito obrigado por tudo hoje gente".split())
    ]
    thanks_built = graph_module.build_word_graph(
        thanks,
        [],
        rms,
        hf,
        media_samples=media.duration_samples,
    )
    assert all("HALLUCINATION" not in word.flags for word in thanks_built.words)

    isolated = [
        _node(0, "alfa", 0, 4800),
        _node(1, "teste", 52800, 57600),
        _node(2, "beta", 105600, 110400),
    ]
    isolated_built = graph_module.build_word_graph(
        isolated,
        [],
        rms,
        hf,
        media_samples=media.duration_samples,
    )
    assert "HALLUCINATION" in isolated_built.words[1].flags
    assert "HALLUCINATION" not in isolated_built.words[0].flags
    assert "HALLUCINATION" not in isolated_built.words[2].flags


def test_graph_cross_clip_retake_only_marks_retake_candidate(tmp_path: Path) -> None:
    media = _media(tmp_path, total_frames=900)
    rms = np.full(900, -60.0, dtype=np.float64)
    hf = np.full(900, -80.0, dtype=np.float64)
    first_tokens = "vamos fazer isso agora".split()
    second_tokens = "vamos fazer isso de novo".split()
    specs: list[tuple[str, int, int]] = []
    for index, token in enumerate(first_tokens):
        start = index * 4800
        specs.append((token, start, start + 4800))
    second_base = 48000
    for index, token in enumerate(second_tokens):
        start = second_base + index * 4800
        specs.append((token, start, start + 4800))
    words = [
        _node(index, token, start, end)
        for index, (token, start, end) in enumerate(specs)
    ]
    built = graph_module.build_word_graph(
        words,
        [],
        rms,
        hf,
        media_samples=media.duration_samples,
    )
    speech_clips = [clip for clip in built.clips if clip.kind == "speech"]
    assert len(speech_clips) >= 2
    assert any("RETAKE_CANDIDATE" in word.flags for word in built.words)
    assert all("INTERNAL_RESTART" not in word.flags for word in built.words)
    assert all("INTERNAL_RESTART" not in clip.flags for clip in speech_clips)
    assert any(clip.retake_group is not None for clip in speech_clips)


def test_graph_enumeration_context_and_content_prefix_guard(tmp_path: Path) -> None:
    assert graph_module._is_enumeration_pair(
        ["nao", "tem", "mp4"],
        ["nao", "tem", "arquivo", "de", "audio"],
    )
    media = _media(tmp_path, total_frames=900)
    rms = np.full(900, -60.0, dtype=np.float64)
    hf = np.full(900, -80.0, dtype=np.float64)
    enum_words = []
    for index, token in enumerate(["não", "tem", "MP4"]):
        start = index * 4800
        enum_words.append(_node(index, token, start, start + 4800))
    for offset, token in enumerate(["não", "tem", "arquivo", "de", "áudio"]):
        start = 38400 + offset * 4800
        enum_words.append(
            _node(3 + offset, token, start, start + 4800)
        )
    enum_built = graph_module.build_word_graph(
        enum_words,
        [],
        rms,
        hf,
        media_samples=media.duration_samples,
    )
    assert all("RETAKE_CANDIDATE" not in word.flags for word in enum_built.words)
    assert all("INTERNAL_RESTART" not in word.flags for word in enum_built.words)

    stopword_words = [
        _node(index, token, index * 4800, (index + 1) * 4800)
        for index, token in enumerate(
            "de que isso agora de que isso depois".split()
        )
    ]
    stopword_built = graph_module.build_word_graph(
        stopword_words,
        [],
        rms,
        hf,
        media_samples=media.duration_samples,
    )
    assert all("RETAKE_CANDIDATE" not in word.flags for word in stopword_built.words)


def test_planner_word_and_sentence_spacing_and_no_jump_cut(
    tmp_path: Path,
) -> None:
    _media_info, _graph, work = _single_word_graph(
        tmp_path,
        [("alfa", 0, 48000), ("beta", 67200, 115200)],
        separate_clips=True,
    )
    plan = planner.build_cut_plan(
        work,
        word_gap_ms=30,
        sentence_gap_ms=100,
        min_cut_silence_ms=150,
        inspect_long_gaps=False,
    )
    assert len(plan.segments) == 2
    assert plan.aggressiveness == "tight"
    assert plan.repetition_gate_passed is True
    gap_ms = _edited_gap_ms(plan, 48000, 67200)
    assert 15.0 <= gap_ms <= 50.0
    assert plan.segments[-1].audio_timeline_out_sample == plan.total_timeline_samples

    sentence_dir = tmp_path / "sentence"
    sentence_dir.mkdir()
    _media_s, _graph_s, work_s = _single_word_graph(
        sentence_dir,
        [("alfa.", 0, 48000), ("beta", 67200, 115200)],
        separate_clips=True,
        sentence_ends={0},
    )
    sentence_plan = planner.build_cut_plan(
        work_s,
        word_gap_ms=30,
        sentence_gap_ms=100,
        min_cut_silence_ms=150,
        inspect_long_gaps=False,
    )
    sentence_gap_ms = _edited_gap_ms(sentence_plan, 48000, 67200)
    assert 75.0 <= sentence_gap_ms <= 125.0

    small_dir = tmp_path / "small"
    small_dir.mkdir()
    _media_small, _graph_small, work_small = _single_word_graph(
        small_dir,
        [("alfa", 0, 48000), ("beta", 53760, 101760)],
        separate_clips=True,
    )
    small_plan = planner.build_cut_plan(
        work_small,
        word_gap_ms=30,
        sentence_gap_ms=100,
        min_cut_silence_ms=150,
        inspect_long_gaps=False,
    )
    assert len(small_plan.segments) == 1
    assert _edited_gap_ms(small_plan, 48000, 53760) == pytest.approx(120.0, abs=1.0)


def test_planner_zero_spacing_edge_keeps_valid_spans(tmp_path: Path) -> None:
    _media_info, _graph, work = _single_word_graph(
        tmp_path,
        [("alfa", 0, 48000), ("beta", 67200, 115200)],
        separate_clips=True,
    )
    plan = planner.build_cut_plan(
        work,
        word_gap_ms=0,
        sentence_gap_ms=0,
        min_cut_silence_ms=0,
        inspect_long_gaps=False,
    )
    assert plan.segments
    for segment in plan.segments:
        assert segment.audio_source_out_sample > segment.audio_source_in_sample
        assert segment.audio_timeline_out_sample > segment.audio_timeline_in_sample
    for previous, following in zip(
        plan.segments,
        plan.segments[1:],
        strict=False,
    ):
        assert (
            previous.audio_timeline_out_sample
            == following.audio_timeline_in_sample
        )


def test_planner_round_quantization_and_phoneme_guard(tmp_path: Path) -> None:
    plain_dir = tmp_path / "round"
    plain_dir.mkdir()
    _m1, _g1, plain_work = _single_word_graph(
        plain_dir,
        [("alfa", 1700, 2500)],
        separate_clips=True,
    )
    plain = planner.build_cut_plan(plain_work, inspect_long_gaps=False)
    plain_segment = plain.segments[0]
    assert plain_segment.source_in_frame == 1
    assert plain_segment.source_out_frame == 2

    guard_dir = tmp_path / "guard"
    guard_dir.mkdir()
    _m2, _g2, guard_work = _single_word_graph(
        guard_dir,
        [("alfa", 1590, 1610)],
        separate_clips=True,
    )
    guarded = planner.build_cut_plan(guard_work, inspect_long_gaps=False)
    guarded_segment = guarded.segments[0]
    # round() would place source_in at frame 1 (1600 > 1590) and source_out
    # at frame 1 (1600 < 1610); the phoneme guard falls back to floor/ceil.
    assert guarded_segment.source_in_frame == 0
    assert guarded_segment.source_out_frame == 2
    assert guarded_segment.audio_source_in_sample == 0
    assert guarded_segment.force_fade_in is False
    assert guarded_segment.force_fade_out is False


def test_planner_force_fade_flags_follow_high_energy_and_clean_valleys(
    tmp_path: Path,
) -> None:
    clean_dir = tmp_path / "clean"
    clean_dir.mkdir()
    _m1, _g1, clean_work = _single_word_graph(
        clean_dir,
        [("alfa", 0, 48000), ("beta", 67200, 115200)],
        separate_clips=True,
        rms_value=-70.0,
    )
    clean_plan = planner.build_cut_plan(
        clean_work,
        word_gap_ms=30,
        sentence_gap_ms=100,
        min_cut_silence_ms=150,
        inspect_long_gaps=False,
    )
    for segment in clean_plan.segments:
        assert segment.force_fade_in is False
        assert segment.force_fade_out is False

    loud_dir = tmp_path / "loud"
    loud_dir.mkdir()
    _m2, _g2, loud_work = _single_word_graph(
        loud_dir,
        [("alfa", 0, 48000), ("beta", 67200, 115200)],
        separate_clips=True,
        rms_value=-20.0,
    )
    loud_plan = planner.build_cut_plan(
        loud_work,
        word_gap_ms=30,
        sentence_gap_ms=100,
        min_cut_silence_ms=150,
        inspect_long_gaps=False,
    )
    assert len(loud_plan.segments) == 2
    assert all(segment.force_fade_in is True for segment in loud_plan.segments)
    assert all(segment.force_fade_out is True for segment in loud_plan.segments)


def test_planner_preserves_non_speech_audio_and_allows_explicit_discard(
    tmp_path: Path,
) -> None:
    media = _media(tmp_path, total_frames=900)
    words = [
        _node(0, "alfa", 0, 48000, clip_id=0, index_in_clip=0),
        _node(1, "beta", 96000, 144000, clip_id=1, index_in_clip=0),
    ]
    speech_clips = [
        _clip(0, [words[0]]),
        _clip(1, [words[1]]),
    ]
    non_speech = models.AtomicClip(
        clip_id=5,
        kind="non_speech_audio",
        start_sample=67200,
        end_sample=81600,
        peak_db=-18.0,
        flags=["NON_SPEECH_AUDIO"],
    )
    graph = models.WordGraph(
        duration_samples=models.seconds_to_samples(media.duration_sec),
        words=words,
        clips=[speech_clips[0], non_speech, speech_clips[1]],
    )
    work = tmp_path / "work_non_speech"
    work.mkdir()
    (work / "media.json").write_text(media.model_dump_json(), encoding="utf-8")
    (work / "word_graph.json").write_text(
        graph.model_dump_json(),
        encoding="utf-8",
    )
    bins = max(1, graph.duration_samples // 480)
    np.save(work / "rms_10ms.npy", np.full(bins, -60.0))
    np.save(work / "hf_rms_10ms.npy", np.full(bins, -80.0))

    preserved = planner.build_cut_plan(work, inspect_long_gaps=False)
    assert preserved.dropped_clip_ids == []
    assert len(preserved.segments) == 3
    non_speech_mid = models.seconds_to_samples(1.55)
    assert any(
        models.frame_to_sample(segment.source_in_frame, 30, 1)
        <= non_speech_mid
        <= models.frame_to_sample(segment.source_out_frame, 30, 1)
        for segment in preserved.segments
    )

    discarded = planner.build_cut_plan(
        work,
        discard_clip_ids=[5],
        inspect_long_gaps=False,
    )
    assert 5 in discarded.dropped_clip_ids
    assert len(discarded.segments) == 2
    assert any(
        removed.source_in_sample <= 67200
        and removed.source_out_sample >= 81600
        for removed in discarded.removed_segments
    )


def test_planner_discard_word_ids_and_merge_add_remove(tmp_path: Path) -> None:
    _media_info, _graph, work = _grouped_graph(
        tmp_path,
        [
            [
                ("um", 0, 9600),
                ("dois", 14400, 24000),
                ("tres", 28800, 38400),
                ("quatro", 43200, 52800),
            ]
        ],
    )
    first = planner.build_cut_plan(
        work,
        discard_word_ids=[1],
        inspect_long_gaps=False,
    )
    assert first.dropped_word_ids == [1]
    transcript = EditedTranscript.model_validate_json(
        (work / "edited_transcript.json").read_text(encoding="utf-8")
    )
    words = [
        word.word
        for sentence in transcript.sentences
        for word in sentence.words
    ]
    assert words == ["um", "tres", "quatro"]

    merged = planner.build_cut_plan(
        work,
        update_mode="merge",
        add_discard_word_ids=[2],
        inspect_long_gaps=False,
    )
    assert merged.dropped_word_ids == [1, 2]
    removed = planner.build_cut_plan(
        work,
        update_mode="merge",
        remove_discard_word_ids=[1],
        inspect_long_gaps=False,
    )
    assert removed.dropped_word_ids == [2]


def test_planner_merges_overlapping_round_spans(tmp_path: Path) -> None:
    _media_info, _graph, work = _single_word_graph(
        tmp_path,
        [("alfa", 0, 1590), ("beta", 1590, 3180)],
        separate_clips=True,
    )
    plan = planner.build_cut_plan(
        work,
        word_gap_ms=0,
        sentence_gap_ms=0,
        min_cut_silence_ms=0,
        inspect_long_gaps=False,
    )
    assert len(plan.segments) == 1
    segment = plan.segments[0]
    assert segment.source_out_frame > segment.source_in_frame
    assert segment.audio_timeline_out_sample == plan.total_timeline_samples


def test_planner_excise_wrong_word_middle_and_validate_errors(
    tmp_path: Path,
) -> None:
    _media_info, _graph, work = _single_word_graph(
        tmp_path,
        [("um", 0, 9600), ("dois", 14400, 24000), ("tres", 28800, 38400), ("quatro", 43200, 52800)],
    )
    trim = models.ClipTrim(
        clip_id=0,
        excise_ranges=[
            models.ClipExcision(
                start_word_index=1,
                end_before_word_index=2,
                expected_start_word="dois",
                expected_end_before_word="tres",
            )
        ],
    )
    plan = planner.build_cut_plan(
        work,
        trim_clips=[trim],
        inspect_long_gaps=False,
    )
    transcript = EditedTranscript.model_validate_json(
        (work / "edited_transcript.json").read_text(encoding="utf-8")
    )
    words = [
        word.word
        for sentence in transcript.sentences
        for word in sentence.words
    ]
    assert "dois" not in words
    assert words == ["um", "tres", "quatro"]
    assert plan.applied_trims == [trim]
    assert any(
        removed.reason == "trim"
        for removed in plan.removed_segments
    )

    with pytest.raises(planner.PlannerError, match="trim_word_mismatch"):
        planner.build_cut_plan(
            work,
            trim_clips=[
                models.ClipTrim(
                    clip_id=0,
                    trim_start_at_word_index=1,
                    expected_start_word="errado",
                )
            ],
            inspect_long_gaps=False,
        )
    overlapping = models.ClipTrim(
        clip_id=0,
        excise_ranges=[
            models.ClipExcision(
                start_word_index=1,
                end_before_word_index=3,
            ),
            models.ClipExcision(
                start_word_index=2,
                end_before_word_index=4,
            ),
        ],
    )
    with pytest.raises(planner.PlannerError, match="overlapping_excisions"):
        planner.build_cut_plan(
            work,
            trim_clips=[overlapping],
            inspect_long_gaps=False,
        )


def test_planner_merge_preserves_previous_discards_and_trims(
    tmp_path: Path,
) -> None:
    _media_info, _graph, work = _grouped_graph(
        tmp_path,
        [
            [("um", 0, 9600), ("dois", 14400, 24000), ("tres", 28800, 38400)],
            [
                ("quatro", 43200, 52800),
                ("cinco", 57600, 67200),
                ("seis", 72000, 81600),
            ],
        ],
    )
    trim = models.ClipTrim(
        clip_id=0,
        trim_start_at_word_index=1,
        expected_start_word="dois",
    )
    first = planner.build_cut_plan(
        work,
        trim_clips=[trim],
        inspect_long_gaps=False,
    )
    assert any(item.clip_id == 0 for item in first.applied_trims)
    transcript = EditedTranscript.model_validate_json(
        (work / "edited_transcript.json").read_text(encoding="utf-8")
    )
    first_words = [
        word.word
        for sentence in transcript.sentences
        for word in sentence.words
    ]
    assert "um" not in first_words
    assert "dois" in first_words

    merged = planner.build_cut_plan(
        work,
        update_mode="merge",
        add_discard_clip_ids=[1],
        inspect_long_gaps=False,
    )
    assert 1 in merged.dropped_clip_ids
    assert any(item.clip_id == 0 and item == trim for item in merged.applied_trims)
    assert merged.confirmed_keep_clip_ids == first.confirmed_keep_clip_ids
    merged_transcript = EditedTranscript.model_validate_json(
        (work / "edited_transcript.json").read_text(encoding="utf-8")
    )
    merged_words = [
        word.word
        for sentence in merged_transcript.sentences
        for word in sentence.words
    ]
    assert "um" not in merged_words
    assert "dois" in merged_words
    assert "quatro" not in merged_words


def test_planner_word_gap_precision_without_double_edge_guard(
    tmp_path: Path,
) -> None:
    _media_info, _graph, work = _single_word_graph(
        tmp_path,
        [("alfa", 0, 48000), ("beta", 96000, 144000)],
        separate_clips=True,
    )
    plan = planner.build_cut_plan(
        work,
        word_gap_ms=40,
        sentence_gap_ms=110,
        min_cut_silence_ms=180,
        edge_guard_ms=15,
        inspect_long_gaps=False,
    )
    gap_ms = _edited_gap_ms(plan, 48000, 96000)
    assert 30.0 <= gap_ms <= 50.0
    assert gap_ms < 70.0


def test_planner_merge_does_not_treat_auto_hallucination_as_manual_drop(
    tmp_path: Path,
) -> None:
    media = _media(tmp_path, total_frames=900)
    normal = _node(0, "alfa", 0, 9600, clip_id=0, index_in_clip=0)
    hallucination_words = [
        _node(
            index + 1,
            token,
            48000 + index * 9600,
            48000 + index * 9600 + 4800,
            clip_id=1,
            index_in_clip=index,
            flags=["HALLUCINATION"],
        )
        for index, token in enumerate(["teste", "alfa", "beta", "gama"])
    ]
    graph = models.WordGraph(
        duration_samples=models.seconds_to_samples(media.duration_sec),
        words=[normal, *hallucination_words],
        clips=[
            _clip(0, [normal]),
            _clip(1, hallucination_words, flags=["HALLUCINATION"]),
        ],
    )
    work = _write_graph_work(tmp_path, media, graph)
    first = planner.build_cut_plan(
        work,
        auto_drop_hallucinations=True,
        inspect_long_gaps=False,
    )
    assert first.dropped_clip_ids == [1]
    assert first.destructive_drop_warnings == []

    merged = planner.build_cut_plan(
        work,
        update_mode="merge",
        auto_drop_hallucinations=True,
        inspect_long_gaps=False,
    )
    assert merged.version == "0.5"
    assert merged.dropped_clip_ids == [1]
    assert merged.destructive_drop_warnings == []
    assert merged.stats.auto_dropped_hallucinations == 1


def test_planner_merge_accepts_legacy_6_0_plan_and_rewrites_0_5(
    tmp_path: Path,
) -> None:
    _media_info, _graph, work = _single_word_graph(
        tmp_path,
        [("alfa", 0, 48000), ("beta", 67200, 115200)],
        separate_clips=True,
    )
    first = planner.build_cut_plan(work, inspect_long_gaps=False)
    assert first.version == "0.5"
    plan_path = work / "cut_plan.json"
    payload = json.loads(plan_path.read_text(encoding="utf-8"))
    payload["version"] = "6.0"
    plan_path.write_text(json.dumps(payload), encoding="utf-8")

    merged = planner.build_cut_plan(
        work,
        update_mode="merge",
        inspect_long_gaps=False,
    )
    assert merged.version == "0.5"
    stored = json.loads(plan_path.read_text(encoding="utf-8"))
    assert stored["version"] == "0.5"


def test_planner_destructive_drop_warning_and_confirmation(
    tmp_path: Path,
) -> None:
    _media_info, _graph, work = _grouped_graph(
        tmp_path,
        [
            [("alfa", 0, 9600), ("beta", 14400, 24000), ("gama", 28800, 38400)],
            [
                ("delta", 43200, 52800),
                ("epsilon", 57600, 67200),
                ("zeta", 72000, 81600),
            ],
        ],
    )
    plan = planner.build_cut_plan(
        work,
        discard_clip_ids=[1],
        inspect_long_gaps=False,
    )
    assert plan.destructive_drop_warnings
    warning = plan.destructive_drop_warnings[0]
    assert warning.clip_id == 1
    assert warning.unique_content_words >= 3
    assert 1 in plan.dropped_clip_ids

    confirmed = planner.build_cut_plan(
        work,
        discard_clip_ids=[1],
        confirm_drop_clip_ids=[1],
        inspect_long_gaps=False,
    )
    assert confirmed.destructive_drop_warnings == []
    assert confirmed.confirm_drop_clip_ids == [1]


def test_planner_coarticulation_snaps_and_sets_fade(
    tmp_path: Path,
) -> None:
    _media_info, _graph, work = _single_word_graph(
        tmp_path,
        [
            ("alfa", 0, 48000),
            ("lixo", 48960, 68160),
            ("beta", 90000, 138000),
        ],
        separate_clips=True,
    )
    rms = np.full(500, -30.0, dtype=np.float64)
    rms[100] = -70.0
    np.save(work / "rms_10ms.npy", rms)
    plan = planner.build_cut_plan(
        work,
        discard_clip_ids=[1],
        word_gap_ms=30,
        min_cut_silence_ms=150,
        inspect_long_gaps=False,
    )
    assert len(plan.segments) == 2
    assert plan.segments[0].fade_out_samples >= 480
    assert plan.segments[0].force_fade_out is True


def test_planner_retake_auto_apply_and_enumeration_no_false_positive(
    tmp_path: Path,
) -> None:
    media = _media(tmp_path, total_frames=900)
    retake_words = [
        _node(index, token, index * 4800, (index + 1) * 4800)
        for index, token in enumerate(
            "vamos fazer isso agora vamos fazer isso de novo".split()
        )
    ]
    retake_graph = models.WordGraph(
        duration_samples=models.seconds_to_samples(media.duration_sec),
        words=retake_words,
        clips=[_clip(0, retake_words)],
    )
    work = tmp_path / "retake"
    work.mkdir()
    (work / "media.json").write_text(media.model_dump_json(), encoding="utf-8")
    (work / "word_graph.json").write_text(
        retake_graph.model_dump_json(),
        encoding="utf-8",
    )
    np.save(work / "rms_10ms.npy", np.full(900, -20.0))
    np.save(work / "hf_rms_10ms.npy", np.full(900, -80.0))
    blocked = planner.build_cut_plan(work, inspect_long_gaps=False)
    assert blocked.repetition_gate_passed is False
    assert blocked.residual_repetitions
    fixed = planner.build_cut_plan(
        work,
        inspect_long_gaps=False,
        auto_apply_safe_actions=True,
    )
    assert fixed.repetition_gate_passed is True
    assert fixed.residual_repetitions == []
    assert fixed.auto_applied_actions

    enum_dir = tmp_path / "enum"
    enum_dir.mkdir()
    enum_media = _media(enum_dir, total_frames=900)
    enum_words = [
        _node(index, token, index * 4800, (index + 1) * 4800)
        for index, token in enumerate("não tem MP4 não tem áudio".split())
    ]
    enum_graph = models.WordGraph(
        duration_samples=models.seconds_to_samples(enum_media.duration_sec),
        words=enum_words,
        clips=[_clip(0, enum_words)],
    )
    enum_work = enum_dir / "work"
    enum_work.mkdir()
    (enum_work / "media.json").write_text(
        enum_media.model_dump_json(),
        encoding="utf-8",
    )
    (enum_work / "word_graph.json").write_text(
        enum_graph.model_dump_json(),
        encoding="utf-8",
    )
    np.save(enum_work / "rms_10ms.npy", np.full(900, -20.0))
    np.save(enum_work / "hf_rms_10ms.npy", np.full(900, -80.0))
    enum_plan = planner.build_cut_plan(enum_work, inspect_long_gaps=False)
    assert enum_plan.repetition_gate_passed is True
    assert enum_plan.residual_repetitions == []


def test_planner_j_l_cut_falls_back_to_hard_without_handle(
    tmp_path: Path,
) -> None:
    for mode in ("j_cut", "l_cut"):
        mode_dir = tmp_path / mode
        mode_dir.mkdir()
        _media_info, _graph, work = _single_word_graph(
            mode_dir,
            [("alfa", 0, 48000), ("beta", 67200, 115200)],
            separate_clips=True,
        )
        plan = planner.build_cut_plan(
            work,
            cut_mode=mode,  # type: ignore[arg-type]
            cut_offset_ms=120,
            handle_check=True,
            inspect_long_gaps=False,
        )
        assert plan.stats.skipped_offsets_count >= 1
        assert plan.stats.applied_offsets_count == 0
        assert all(
            segment.applied_join_in == "hard"
            for segment in plan.segments
        )


def test_reports_build_vf_core_bridge_and_write_all_artifacts(
    tmp_path: Path,
) -> None:
    _media_info, graph, work = _single_word_graph(
        tmp_path,
        [("alfa", 0, 48000), ("beta", 67200, 115200)],
        separate_clips=True,
    )
    plan = planner.build_cut_plan(
        work,
        word_gap_ms=30,
        sentence_gap_ms=100,
        min_cut_silence_ms=150,
        inspect_long_gaps=False,
    )
    edited = reports.build_edited_transcript(plan, graph)
    source = reports.build_source_transcript(plan, graph)
    assert isinstance(edited, EditedTranscript)
    assert isinstance(source, EditedTranscript)
    assert edited.edited_duration_sec == pytest.approx(plan.edited_duration_sec)
    assert [word.word for sentence in edited.sentences for word in sentence.words] == [
        "alfa",
        "beta",
    ]
    rms = np.full(500, -55.0, dtype=np.float64)
    np.save(work / "rms_10ms.npy", rms)
    envelope = reports.build_edited_audio_envelope(plan, rms)
    assert isinstance(envelope, AudioEnvelope)
    assert envelope.sample_rate == 16000
    assert envelope.hop_ms == 10

    reports.write_plan_reports(work, plan, graph, rms)
    for name in (
        "cut_plan.json",
        "cut_audit.md",
        "review_script.md",
        "cut_plan.csv",
        "dropped_clips_diff.md",
        "edited_transcript.json",
    ):
        path = work / name
        assert path.is_file()
        assert path.stat().st_size > 0
    assert models.CutPlan.model_validate_json(
        (work / "cut_plan.json").read_text(encoding="utf-8")
    ).version == "0.5"
    EditedTranscript.model_validate_json(
        (work / "edited_transcript.json").read_text(encoding="utf-8")
    )
    csv_text = (work / "cut_plan.csv").read_text(encoding="utf-8")
    assert "clip_id" in csv_text
    assert "Cortes Arriscados" in (work / "review_script.md").read_text(
        encoding="utf-8"
    )


def test_balanced_protects_glossary_and_content_words_from_auto_drop(
    tmp_path: Path,
) -> None:
    media = _media(tmp_path, total_frames=900)
    tokens = [
        "hoje",
        "falamos",
        "deepseek",
        "v4",
        "flash",
        "unica",
        "silencio",
        "sobre",
        "conteudo",
    ]
    words = []
    for index, token in enumerate(tokens):
        node = _node(index, token, index * 4800, (index + 1) * 4800)
        if token in {"deepseek", "v4", "flash", "unica", "silencio"}:
            node = node.model_copy(update={"flags": ["HALLUCINATION"]})
        words.append(node)
    graph = models.WordGraph(
        duration_samples=models.seconds_to_samples(media.duration_sec),
        words=words,
        clips=[_clip(0, words, flags=["HALLUCINATION"])],
    )
    work = _write_graph_work(tmp_path, media, graph)
    np.save(work / "rms_10ms.npy", np.full(900, -20.0, dtype=np.float64))
    (work / "manifest.json").write_text(
        json.dumps(
            {
                "glossary": [
                    "deepseek",
                    "v4",
                    "flash",
                    "unica",
                    "silencio",
                ]
            }
        ),
        encoding="utf-8",
    )
    plan = planner.build_cut_plan(
        work,
        aggressiveness="balanced",
        auto_drop_hallucinations=True,
        inspect_long_gaps=False,
    )
    assert plan.dropped_word_ids == []
    assert plan.stats.auto_dropped_hallucinations == 0
    edited = EditedTranscript.model_validate_json(
        (work / "edited_transcript.json").read_text(encoding="utf-8")
    )
    kept = [
        word.word
        for sentence in edited.sentences
        for word in sentence.words
    ]
    for token in ("deepseek", "v4", "flash", "unica", "silencio"):
        assert token in kept


def test_balanced_protects_multiword_content_node_without_overlap(
    tmp_path: Path,
) -> None:
    media = _media(tmp_path, total_frames=900)
    normal = [
        _node(0, "alfa", 0, 4800, clip_id=0, index_in_clip=0),
        _node(1, "gama", 4800, 9600, clip_id=0, index_in_clip=1),
    ]
    hallucination = [
        _node(
            2,
            "deepseek",
            14400,
            19200,
            clip_id=1,
            index_in_clip=0,
            flags=["HALLUCINATION"],
        ),
        _node(
            3,
            "v4",
            19200,
            24000,
            clip_id=1,
            index_in_clip=1,
            flags=["HALLUCINATION"],
        ),
    ]
    graph = models.WordGraph(
        duration_samples=models.seconds_to_samples(media.duration_sec),
        words=[*normal, *hallucination],
        clips=[
            _clip(0, normal),
            _clip(1, hallucination, flags=["HALLUCINATION"]),
        ],
    )
    work = _write_graph_work(tmp_path, media, graph)
    plan = planner.build_cut_plan(
        work,
        aggressiveness="balanced",
        auto_drop_hallucinations=True,
        inspect_long_gaps=False,
    )
    assert plan.dropped_word_ids == []
    assert plan.dropped_clip_ids == []
    assert plan.stats.auto_dropped_hallucinations == 0

    overlap_dir = tmp_path / "overlap"
    overlap_dir.mkdir()
    overlap_media = _media(overlap_dir, total_frames=900)
    kept_dup = [
        _node(0, "v4", 0, 4800, clip_id=0, index_in_clip=0),
        _node(1, "ia", 4800, 9600, clip_id=0, index_in_clip=1),
    ]
    flagged_dup = [
        _node(
            2,
            "v4",
            14400,
            19200,
            clip_id=1,
            index_in_clip=0,
            flags=["HALLUCINATION"],
        ),
        _node(
            3,
            "ia",
            19200,
            24000,
            clip_id=1,
            index_in_clip=1,
            flags=["HALLUCINATION"],
        ),
    ]
    overlap_graph = models.WordGraph(
        duration_samples=models.seconds_to_samples(overlap_media.duration_sec),
        words=[*kept_dup, *flagged_dup],
        clips=[
            _clip(0, kept_dup),
            _clip(1, flagged_dup, flags=["HALLUCINATION"]),
        ],
    )
    overlap_work = _write_graph_work(overlap_dir, overlap_media, overlap_graph)
    overlap_plan = planner.build_cut_plan(
        overlap_work,
        aggressiveness="balanced",
        auto_drop_hallucinations=True,
        inspect_long_gaps=False,
    )
    assert overlap_plan.dropped_clip_ids == [1]


def test_graph_explicit_glossary_prevents_hotword_echo_flag(
    tmp_path: Path,
) -> None:
    media = _media(tmp_path, total_frames=900)
    rms = np.full(900, -20.0, dtype=np.float64)
    hf = np.full(900, -80.0, dtype=np.float64)
    built = graph_module.build_word_graph(
        [
            _node(0, "deepseek", 0, 4800),
            _node(1, "v4", 4800, 9600),
            _node(2, "flash", 9600, 14400),
        ],
        [],
        rms,
        hf,
        media_samples=media.duration_samples,
        hotwords="deepseek, v4, flash",
        glossary=["deepseek", "v4", "flash"],
    )
    assert all("HALLUCINATION" not in word.flags for word in built.words)
    assert all("HALLUCINATION" not in clip.flags for clip in built.clips)


def test_planner_dry_run_and_errors(tmp_path: Path) -> None:
    _media_info, _graph, work = _single_word_graph(
        tmp_path,
        [("alfa", 0, 48000), ("beta", 67200, 115200)],
        separate_clips=True,
    )
    dry_plan = planner.build_cut_plan(
        work,
        discard_clip_ids=[1],
        dry_run=True,
        inspect_long_gaps=False,
    )
    assert len(dry_plan.segments) == 1
    for name in (
        "cut_plan.json",
        "cut_audit.md",
        "review_script.md",
        "cut_plan.csv",
        "dropped_clips_diff.md",
        "edited_transcript.json",
    ):
        assert not (work / name).exists()
    with pytest.raises(planner.PlannerError, match="no kept units"):
        planner.build_cut_plan(
            work,
            discard_clip_ids=[0, 1],
            inspect_long_gaps=False,
        )
    with pytest.raises(planner.PlannerError, match="analysis_16k.wav"):
        planner.build_cut_plan(
            work,
            verify_audio=True,
            inspect_long_gaps=False,
        )
    with pytest.raises(planner.PlannerError, match="work_dir does not exist"):
        planner.build_cut_plan(tmp_path / "missing", inspect_long_gaps=False)
    json.loads(json.dumps(dry_plan.model_dump(mode="json")))

def test_balanced_opening_protected_from_partial_retake_and_glossary_loss(
    tmp_path: Path,
) -> None:
    media = _media(tmp_path, total_frames=900)
    rms = np.full(900, -60.0, dtype=np.float64)
    hf = np.full(900, -80.0, dtype=np.float64)
    opening = ["hoje", "vamos", "usar", "deepseek", "v4", "flash"]
    later = list(opening)
    nodes: list[models.WordNode] = []
    for token in opening:
        start = len(nodes) * 4800
        nodes.append(_node(len(nodes), token, start, start + 4800))
    for token in later:
        start = 48000 + (len(nodes) - len(opening)) * 4800
        nodes.append(_node(len(nodes), token, start, start + 4800))
    built = graph_module.build_word_graph(
        nodes,
        [],
        rms,
        hf,
        media_samples=media.duration_samples,
    )
    speech = [clip for clip in built.clips if clip.kind == "speech"]
    assert len(speech) >= 2
    opening_clip = speech[0]
    assert opening_clip.retake_group is not None
    assert "ABORTED" in opening_clip.flags
    work = _write_graph_work(tmp_path, media, built)
    plan = planner.build_cut_plan(
        work,
        aggressiveness="balanced",
        auto_drop_retakes=True,
        inspect_long_gaps=False,
    )
    assert plan.stats.auto_dropped_retakes == 1
    assert opening_clip.clip_id in plan.dropped_clip_ids
    edited = EditedTranscript.model_validate_json(
        (work / "edited_transcript.json").read_text(encoding="utf-8")
    )
    kept = [word.word for sentence in edited.sentences for word in sentence.words]
    for token in ("deepseek", "v4", "flash"):
        assert token in kept


def test_balanced_opening_genuine_longer_retake_is_still_removed(
    tmp_path: Path,
) -> None:
    media = _media(tmp_path, total_frames=900)
    rms = np.full(900, -60.0, dtype=np.float64)
    hf = np.full(900, -80.0, dtype=np.float64)
    opening = ["hoje", "vamos", "usar", "deepseek", "v4"]
    later = [*opening, "flash", "completo"]
    nodes: list[models.WordNode] = []
    for token in opening:
        start = len(nodes) * 4800
        nodes.append(_node(len(nodes), token, start, start + 4800))
    for token in later:
        start = 48000 + (len(nodes) - len(opening)) * 4800
        nodes.append(_node(len(nodes), token, start, start + 4800))
    built = graph_module.build_word_graph(
        nodes,
        [],
        rms,
        hf,
        media_samples=media.duration_samples,
    )
    work = _write_graph_work(tmp_path, media, built)
    plan = planner.build_cut_plan(
        work,
        aggressiveness="balanced",
        auto_drop_retakes=True,
        inspect_long_gaps=False,
    )
    assert plan.stats.auto_dropped_retakes == 1
    assert set(plan.dropped_word_ids) == set(range(len(opening)))
    edited = EditedTranscript.model_validate_json(
        (work / "edited_transcript.json").read_text(encoding="utf-8")
    )
    kept = [word.word for sentence in edited.sentences for word in sentence.words]
    assert kept == later


def test_coalesce_short_internal_gaps_merges_brief_pause_only(
    tmp_path: Path,
) -> None:
    short_dir = tmp_path / "short"
    short_dir.mkdir()
    _media_info, _graph, work = _single_word_graph(
        short_dir,
        [("um", 0, 12000), ("dois", 24000, 36000)],
        total_frames=900,
    )
    merged = planner.build_cut_plan(
        work,
        aggressiveness="balanced",
        word_gap_ms=100,
        sentence_gap_ms=100,
        min_cut_silence_ms=150,
        inspect_long_gaps=False,
    )
    assert len(merged.segments) == 1
    segment = merged.segments[0]
    assert segment.audio_source_out_sample >= 36000
    assert segment.source_in_frame == 0
    assert segment.source_out_frame >= 22

    long_dir = tmp_path / "long"
    long_dir.mkdir()
    _media_l, _graph_l, long_work = _single_word_graph(
        long_dir,
        [("um", 0, 12000), ("dois", 55200, 67200)],
        total_frames=900,
    )
    split = planner.build_cut_plan(
        long_work,
        aggressiveness="balanced",
        word_gap_ms=100,
        sentence_gap_ms=100,
        min_cut_silence_ms=150,
        inspect_long_gaps=False,
    )
    assert len(split.segments) == 2

    tight_dir = tmp_path / "tight"
    tight_dir.mkdir()
    _media_t, _graph_t, tight_work = _single_word_graph(
        tight_dir,
        [("um", 0, 12000), ("dois", 28800, 40800)],
        total_frames=900,
    )
    tight_plan = planner.build_cut_plan(
        tight_work,
        aggressiveness="tight",
        word_gap_ms=100,
        sentence_gap_ms=100,
        min_cut_silence_ms=150,
        inspect_long_gaps=False,
    )
    assert len(tight_plan.segments) == 2

    dropped_dir = tmp_path / "dropped"
    dropped_dir.mkdir()
    _media_d, _graph_d, dropped_work = _single_word_graph(
        dropped_dir,
        [("um", 0, 12000), ("no", 16000, 20000), ("dois", 24000, 36000)],
        total_frames=900,
    )
    with_drop = planner.build_cut_plan(
        dropped_work,
        aggressiveness="balanced",
        word_gap_ms=100,
        sentence_gap_ms=100,
        min_cut_silence_ms=150,
        discard_word_ids=[1],
        inspect_long_gaps=False,
    )
    assert len(with_drop.segments) == 2
    assert with_drop.dropped_word_ids == [1]



def _cut_segment_for_split(
    *,
    duration_sec: float = 6.0,
    first_word_sec: float = 0.5,
    last_word_sec: float = 5.5,
) -> models.CutSegment:
    samples = int(round(duration_sec * models.SAMPLE_RATE))
    frames = int(round(duration_sec * 30))
    return models.CutSegment(
        clip_id="split-clip",
        source_in_frame=0,
        source_out_frame=frames,
        timeline_in_frame=0,
        timeline_out_frame=frames,
        audio_source_in_sample=0,
        audio_source_out_sample=samples,
        audio_timeline_in_sample=0,
        audio_timeline_out_sample=samples,
        fade_in_samples=0,
        fade_out_samples=0,
        first_word_start_sample=int(round(first_word_sec * models.SAMPLE_RATE)),
        last_word_end_sample=int(round(last_word_sec * models.SAMPLE_RATE)),
    )


def test_split_internal_dead_silences_clears_2180ms_and_keeps_breath() -> None:
    rms = np.full(600, -15.0, dtype=np.float64)
    vad = np.ones(600, dtype=np.float64)
    rms[200:418] = -60.0
    vad[200:418] = 0.05
    segment = _cut_segment_for_split()
    pieces = planner._split_internal_dead_silences([segment], rms, vad)
    assert len(pieces) == 2
    assert pieces[0].audio_source_out_sample == pytest.approx(
        int(2.0 * models.SAMPLE_RATE),
        abs=480,
    )
    assert pieces[1].audio_source_in_sample == pytest.approx(
        int(4.18 * models.SAMPLE_RATE),
        abs=480,
    )
    assert pieces[0].timeline_out_frame == pieces[1].timeline_in_frame
    assert pieces[0].fade_out_samples > 0
    assert pieces[1].fade_in_samples > 0
    assert pieces[0].force_fade_out is True
    assert pieces[1].force_fade_in is True
    kept_sec = sum(
        (item.audio_source_out_sample - item.audio_source_in_sample)
        / models.SAMPLE_RATE
        for item in pieces
    )
    assert kept_sec == pytest.approx(6.0 - 2.18, abs=0.02)

    breath_rms = np.full(400, -15.0, dtype=np.float64)
    breath_vad = np.ones(400, dtype=np.float64)
    breath_rms[100:125] = -60.0
    breath_vad[100:125] = 0.05
    breath_segment = _cut_segment_for_split(
        duration_sec=4.0,
        first_word_sec=0.4,
        last_word_sec=3.6,
    )
    kept = planner._split_internal_dead_silences(
        [breath_segment],
        breath_rms,
        breath_vad,
    )
    assert len(kept) == 1
    assert kept[0].audio_source_in_sample == 0
    assert kept[0].audio_source_out_sample == breath_segment.audio_source_out_sample


def test_plan_probes_unchecked_long_silent_gaps_on_non_dry_run(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _media_info, _graph, work = _single_word_graph(
        tmp_path,
        [
            ("alfa", 0, 48000),
            ("beta", 40 * models.SAMPLE_RATE, 41 * models.SAMPLE_RATE),
        ],
        total_frames=1800,
        separate_clips=True,
    )
    calls: list[tuple[str, float, float]] = []

    def probe(
        video_path: str,
        start_sec: float,
        end_sec: float,
    ) -> tuple[float | None, str]:
        calls.append((video_path, start_sec, end_sec))
        return 6.0, "active_visual_broll"

    monkeypatch.setattr(planner, "probe_gap_visual_activity", probe)
    plan = planner.build_cut_plan(
        work,
        aggressiveness="balanced",
        inspect_long_gaps=False,
        auto_drop_hallucinations=False,
        dry_run=False,
    )
    assert plan.long_silent_gaps
    assert calls
    assert all(
        gap.visual_kind == "active_visual_broll"
        and gap.visual_kind != "unchecked"
        for gap in plan.long_silent_gaps
    )


def test_trim_boundary_concatenated_silences_reduces_700ms_to_520ms() -> None:
    first = _cut_segment_for_split(
        duration_sec=1.2,
        first_word_sec=0.05,
        last_word_sec=0.85,
    )
    second_base = _cut_segment_for_split(
        duration_sec=1.2,
        first_word_sec=0.35,
        last_word_sec=1.10,
    )
    second = second_base.model_copy(
        update={
            "source_in_frame": 36,
            "source_out_frame": 72,
            "timeline_in_frame": 36,
            "timeline_out_frame": 72,
            "audio_source_in_sample": 57600,
            "audio_source_out_sample": 115200,
            "audio_timeline_in_sample": 57600,
            "audio_timeline_out_sample": 115200,
            "first_word_start_sample": 57600 + 16800,
            "last_word_end_sample": 57600 + 52800,
        }
    )
    rms = np.full(240, -20.0, dtype=np.float64)
    rms[85:120] = -60.0
    rms[120:155] = -60.0
    trimmed = planner._trim_boundary_concatenated_silences(
        [first, second],
        rms,
    )
    assert len(trimmed) == 2
    assert trimmed[0].audio_source_out_sample < first.audio_source_out_sample
    assert trimmed[1].audio_source_in_sample > second.audio_source_in_sample
    assert trimmed[0].audio_source_out_sample >= first.last_word_end_sample
    assert trimmed[1].audio_source_in_sample <= second.first_word_start_sample
    threshold = (
        graph_module.estimate_noise_floor_db(rms)
        + planner.DEAD_SILENCE_ACOUSTIC_MARGIN_DB
    )
    silent_mask = np.isfinite(rms) & (rms <= threshold)
    remaining = planner._segment_edge_silence_samples(
        trimmed[0],
        silent_mask,
        leading=False,
    ) + planner._segment_edge_silence_samples(
        trimmed[1],
        silent_mask,
        leading=True,
    )
    assert remaining <= int(round(0.520 * models.SAMPLE_RATE)) + 1


def test_balanced_retake_requires_85pct_coverage_and_90pct_duration() -> None:
    candidate_tokens = [
        "alfa",
        "beta",
        "gama",
        "delta",
        "epsilon",
        "zeta",
        "eta",
        "theta",
        "iota",
        "kappa",
    ]
    keeper_tokens = candidate_tokens[:8]

    def _nodes(
        clip_id: int,
        tokens: list[str],
        start: int,
        *,
        word_len: int = 4800,
    ) -> list[models.WordNode]:
        result: list[models.WordNode] = []
        for index, token in enumerate(tokens):
            word_start = start + index * word_len
            result.append(
                _node(
                    len(result) + clip_id * 100,
                    token,
                    word_start,
                    word_start + word_len,
                    clip_id=clip_id,
                    index_in_clip=index,
                )
            )
        return result

    candidate = _nodes(1, candidate_tokens, 24000)
    keeper = _nodes(2, keeper_tokens, 120000)
    clips = [
        _clip(1, candidate, retake_group=1),
        _clip(2, keeper, retake_group=1),
    ]
    word_nodes = [
        word.model_copy(update={"word_id": index})
        for index, word in enumerate([*candidate, *keeper])
    ]
    assert (
        planner._auto_drop_retakes(
            word_nodes,
            clips,
            set(),
            aggressiveness="balanced",
        )
        == 0
    )
    assert all(not word.dropped for word in word_nodes)

    short_keeper = _nodes(4, candidate_tokens, 120000, word_len=2400)
    clips_short = [
        _clip(3, _nodes(3, candidate_tokens, 24000), retake_group=2),
        _clip(4, short_keeper, retake_group=2),
    ]
    short_nodes = [
        word.model_copy(update={"word_id": index})
        for index, word in enumerate(
            [*_nodes(3, candidate_tokens, 24000), *short_keeper]
        )
    ]
    assert (
        planner._auto_drop_retakes(
            short_nodes,
            clips_short,
            set(),
            aggressiveness="balanced",
        )
        == 0
    )
    assert all(not word.dropped for word in short_nodes)


def test_balanced_retake_drop_preserves_unique_content_words() -> None:
    shared = [
        f"compartilhada{index}" + "x" * 90
        for index in range(8)
    ]
    unique = [
        "alfaunica",
        "betaunica",
        "gamaunica",
        "deltaunica",
        "epsilonunica",
        "zetaunica",
    ]
    candidate_tokens = [*shared, *unique]
    assert graph_module.retake_content_preserved(candidate_tokens, shared) is False
    assert graph_module.retake_content_preserved(shared, shared) is True

    def _nodes(clip_id: int, tokens: list[str], start: int) -> list[models.WordNode]:
        result: list[models.WordNode] = []
        cursor = start
        for index, token in enumerate(tokens):
            result.append(
                _node(
                    len(result) + clip_id * 100,
                    token,
                    cursor,
                    cursor + 4800,
                    clip_id=clip_id,
                    index_in_clip=index,
                )
            )
            cursor += 4800
        return result

    dummy = _nodes(0, ["abertura", "fala", "inicial"], 0)
    candidate = _nodes(1, candidate_tokens, 24000)
    keeper = _nodes(2, shared, 48000 + len(candidate_tokens) * 4800)
    clips = [
        _clip(0, dummy),
        _clip(1, candidate, retake_group=1),
        _clip(2, keeper, retake_group=1),
    ]
    word_nodes = [
        word.model_copy(update={"word_id": index})
        for index, word in enumerate([*dummy, *candidate, *keeper])
    ]
    dropped = planner._auto_drop_retakes(
        word_nodes,
        clips,
        set(),
        aggressiveness="balanced",
    )
    assert dropped == 0
    assert all(not word.dropped for word in word_nodes)


def test_balanced_opening_sentence_never_truncated_to_tail(
    tmp_path: Path,
) -> None:
    media = _media(tmp_path, total_frames=900)
    rms = np.full(900, -20.0, dtype=np.float64)
    hf = np.full(900, -80.0, dtype=np.float64)
    nodes: list[models.WordNode] = []

    def add_sentence(
        tokens: list[str],
        start_sample: int,
        end_sample: int,
    ) -> None:
        span = max(1, (end_sample - start_sample) // max(1, len(tokens)))
        for index, token in enumerate(tokens):
            word_start = start_sample + index * span
            word_end = (
                end_sample
                if index == len(tokens) - 1
                else word_start + span
            )
            nodes.append(
                _node(len(nodes), token, word_start, word_end)
            )

    opening_text = ["olá", "pessoal", "isso", "é", "para", "você."]
    add_sentence(
        opening_text,
        int(round(1.8 * models.SAMPLE_RATE)),
        int(round(4.9 * models.SAMPLE_RATE)),
    )
    add_sentence(
        ["Tudo", "certo", "agora."],
        int(round(4.9 * models.SAMPLE_RATE)),
        int(round(5.6 * models.SAMPLE_RATE)),
    )
    add_sentence(
        list(opening_text),
        int(round(8.0 * models.SAMPLE_RATE)),
        int(round(11.1 * models.SAMPLE_RATE)),
    )
    built = graph_module.build_word_graph(
        nodes,
        [],
        rms,
        hf,
        media_samples=media.duration_samples,
    )
    work = _write_graph_work(tmp_path, media, built, rms_value=-20.0)
    plan = planner.build_cut_plan(
        work,
        aggressiveness="balanced",
        auto_drop_retakes=True,
        inspect_long_gaps=False,
    )
    assert plan.segments
    first = plan.segments[0]
    assert first.audio_source_in_sample >= int(round(4.9 * models.SAMPLE_RATE))
    assert first.timeline_in_frame == 0
    assert 0 in plan.dropped_clip_ids
    edited = EditedTranscript.model_validate_json(
        (work / "edited_transcript.json").read_text(encoding="utf-8")
    )
    kept = [
        word.word
        for sentence in edited.sentences
        for word in sentence.words
    ]
    assert "pessoal" in kept
    assert "você." in kept


def test_balanced_opening_with_proven_retake_still_drops_opening(
    tmp_path: Path,
) -> None:
    media = _media(tmp_path, total_frames=900)
    rms = np.full(900, -20.0, dtype=np.float64)
    hf = np.full(900, -80.0, dtype=np.float64)
    nodes: list[models.WordNode] = []
    opening = ["olá", "pessoal", "isso", "é", "para", "você."]
    later = ["olá", "pessoal", "isso", "é", "para", "você", "hoje", "mesmo."]

    def add_sentence(
        tokens: list[str],
        start_sample: int,
        end_sample: int,
    ) -> None:
        span = max(1, (end_sample - start_sample) // max(1, len(tokens)))
        for index, token in enumerate(tokens):
            word_start = start_sample + index * span
            word_end = (
                end_sample
                if index == len(tokens) - 1
                else word_start + span
            )
            nodes.append(
                _node(len(nodes), token, word_start, word_end)
            )

    add_sentence(
        opening,
        int(round(1.8 * models.SAMPLE_RATE)),
        int(round(4.9 * models.SAMPLE_RATE)),
    )
    add_sentence(
        later,
        int(round(8.0 * models.SAMPLE_RATE)),
        int(round(12.0 * models.SAMPLE_RATE)),
    )
    built = graph_module.build_word_graph(
        nodes,
        [],
        rms,
        hf,
        media_samples=media.duration_samples,
    )
    work = _write_graph_work(tmp_path, media, built, rms_value=-20.0)
    plan = planner.build_cut_plan(
        work,
        aggressiveness="balanced",
        auto_drop_retakes=True,
        inspect_long_gaps=False,
    )
    assert plan.stats.auto_dropped_retakes == 1
    assert set(plan.dropped_word_ids) == set(range(len(opening)))


def test_balanced_opening_protected_within_12s_window_even_with_near_retake(
    tmp_path: Path,
) -> None:
    media = _media(tmp_path, total_frames=900)
    rms = np.full(900, -20.0, dtype=np.float64)
    hf = np.full(900, -80.0, dtype=np.float64)
    opening = [f"palavra{index}" for index in range(12)]
    later = [*opening, "extra"]
    nodes: list[models.WordNode] = []

    def add_tokens(tokens: list[str], start_sec: float, end_sec: float) -> None:
        span = max(1, int((end_sec - start_sec) * models.SAMPLE_RATE) // len(tokens))
        start = int(round(start_sec * models.SAMPLE_RATE))
        end = int(round(end_sec * models.SAMPLE_RATE))
        for index, token in enumerate(tokens):
            word_start = start + index * span
            word_end = end if index == len(tokens) - 1 else word_start + span
            nodes.append(_node(len(nodes), token, word_start, word_end))

    add_tokens(opening, 11.0, 12.4)
    add_tokens(later, 15.0, 16.6)
    built = graph_module.build_word_graph(
        nodes,
        [],
        rms,
        hf,
        media_samples=media.duration_samples,
    )
    work = _write_graph_work(tmp_path, media, built, rms_value=-20.0)
    plan = planner.build_cut_plan(
        work,
        aggressiveness="balanced",
        auto_drop_retakes=True,
        inspect_long_gaps=False,
    )
    assert plan.stats.auto_dropped_retakes == 1
    assert set(plan.dropped_word_ids) == set(range(len(opening)))
    opening_probe = [
        "a1", "b2", "c3", "d4", "e5",
        "f6", "g7", "h8", "i9", "j10",
    ]
    assert graph_module.opening_retake_is_proven(
        opening_probe,
        ["a1", "b2", "c3", "d4", "e5", "f6", "g7", "h8", "k11", "l12", "m13", "n14"],
        opening_start_sample=0,
        later_start_sample=models.seconds_to_samples(10.0),
    ) is True
    assert graph_module.opening_retake_is_proven(
        opening_probe,
        ["a1", "b2", "c3", "d4", "e5", "f6", "g7", "h8", "i9", "k11", "l12", "m13"],
        opening_start_sample=0,
        later_start_sample=models.seconds_to_samples(10.0),
    ) is True
    assert graph_module.opening_retake_is_proven(
        opening_probe,
        opening_probe,
        opening_start_sample=0,
        later_start_sample=models.seconds_to_samples(10.0),
        opening_text="a1 b2 c3 ...",
    ) is True


def test_phase2_vocal_noise_ahem_is_hallucination_and_auto_dropped(
    tmp_path: Path,
) -> None:
    media = _media(tmp_path, total_frames=900)
    rms = np.full(900, -20.0, dtype=np.float64)
    hf = np.full(900, -80.0, dtype=np.float64)
    noise_nodes = [
        _node(index, token, index * 4800, (index + 1) * 4800, clip_id=0)
        for index, token in enumerate(["Ahem", "ahem", "ahem"])
    ]
    normal_nodes = [
        _node(
            3 + index,
            token,
            48000 + index * 4800,
            48000 + (index + 1) * 4800,
            clip_id=1,
            index_in_clip=index,
        )
        for index, token in enumerate(["conteudo", "real", "aqui"])
    ]
    built = graph_module.build_word_graph(
        [*noise_nodes, *normal_nodes],
        [],
        rms,
        hf,
        media_samples=media.duration_samples,
    )
    noise_clip = next(clip for clip in built.clips if clip.clip_id == 0)
    assert "HALLUCINATION" in noise_clip.flags
    assert "INTERNAL_STUTTER" not in noise_clip.flags
    assert all(
        "HALLUCINATION" in word.flags
        and "INTERNAL_STUTTER" not in word.flags
        for word in built.words[:3]
    )
    mixed = graph_module.build_word_graph(
        [
            _node(index, token, index * 4800, (index + 1) * 4800)
            for index, token in enumerate(
                "Aham agora vamos explicar o modelo".split()
            )
        ],
        [],
        rms,
        hf,
        media_samples=media.duration_samples,
    )
    assert all("HALLUCINATION" not in word.flags for word in mixed.words)

    work = _write_graph_work(tmp_path, media, built, rms_value=-20.0)
    plan = planner.build_cut_plan(
        work,
        aggressiveness="balanced",
        auto_drop_hallucinations=True,
        inspect_long_gaps=False,
    )
    assert 0 in plan.dropped_clip_ids
    assert not any(
        flag.kind == "internal_stutter" and 0 in flag.clip_ids
        for flag in plan.review_flags
    )


def test_phase2_multiple_residual_kinds_converge_with_glossary_retake(
    tmp_path: Path,
) -> None:
    media = _media(tmp_path, total_frames=1800)
    specs = [
        ["casa", "casa"],
        ["vamos", "fazer", "vamos", "fazer"],
        ["alfa", "beta", "gama", "alfa", "beta", "gama"],
        [
            "contexto",
            "longo",
            "antes",
            "repeticao",
            "final",
            "clara",
            "repeticao",
            "final",
            "clara",
            "repeticao",
            "final",
            "clara",
        ],
        ["deepseek", "v4", "flash", "modelo"],
        ["deepseek", "v4", "flash", "modelo"],
    ]
    words: list[models.WordNode] = []
    clips: list[models.AtomicClip] = []
    cursor = int(round(13.0 * models.SAMPLE_RATE))
    word_id = 0
    for clip_id, tokens in enumerate(specs):
        clip_nodes: list[models.WordNode] = []
        for index, token in enumerate(tokens):
            node = _node(
                word_id,
                token,
                cursor,
                cursor + 4800,
                clip_id=clip_id,
                index_in_clip=index,
            )
            words.append(node)
            clip_nodes.append(node)
            word_id += 1
            cursor += 4800
        clips.append(_clip(clip_id, clip_nodes))
        cursor += 24000
    graph = models.WordGraph(
        duration_samples=models.seconds_to_samples(media.duration_sec),
        words=words,
        clips=clips,
    )
    work = _write_graph_work(tmp_path, media, graph, rms_value=-20.0)
    (work / "manifest.json").write_text(
        json.dumps({"glossary": ["deepseek", "v4", "flash"]}),
        encoding="utf-8",
    )
    blocked = planner.build_cut_plan(
        work,
        aggressiveness="balanced",
        auto_drop_hallucinations=False,
        inspect_long_gaps=False,
    )
    assert blocked.repetition_gate_passed is False
    assert blocked.residual_repetitions
    fixed = planner.build_cut_plan(
        work,
        aggressiveness="balanced",
        auto_drop_hallucinations=False,
        auto_apply_safe_actions=True,
        inspect_long_gaps=False,
    )
    assert fixed.repetition_gate_passed is True
    assert fixed.residual_repetitions == []
    assert fixed.auto_applied_actions
    assert any(
        action.get("reason") == "similar_sentence"
        for action in fixed.auto_applied_actions
    )
    edited = EditedTranscript.model_validate_json(
        (work / "edited_transcript.json").read_text(encoding="utf-8")
    )
    kept = [
        word.word
        for sentence in edited.sentences
        for word in sentence.words
    ]
    for token in ("deepseek", "v4", "flash"):
        assert token in kept


def test_phase2_coalesce_short_internal_gaps_respects_dead_silence_range() -> None:
    first = _cut_segment_for_split(
        duration_sec=1.0,
        first_word_sec=0.05,
        last_word_sec=0.85,
    )
    second = _cut_segment_for_split(
        duration_sec=1.0,
        first_word_sec=0.15,
        last_word_sec=0.85,
    ).model_copy(
        update={
            "source_in_frame": 36,
            "source_out_frame": 66,
            "timeline_in_frame": 36,
            "timeline_out_frame": 66,
            "audio_source_in_sample": 57600,
            "audio_source_out_sample": 105600,
            "audio_timeline_in_sample": 57600,
            "audio_timeline_out_sample": 105600,
            "first_word_start_sample": 57600 + 7200,
            "last_word_end_sample": 57600 + 40800,
        }
    )
    rms = np.full(240, -60.0, dtype=np.float64)
    merged = planner._coalesce_short_internal_gaps(
        [first, second],
        rms,
        max_bridge_sec=0.32,
    )
    assert len(merged) == 1
    kept = planner._coalesce_short_internal_gaps(
        [first, second],
        rms,
        max_bridge_sec=0.32,
        discard_ranges=[
            models.DiscardRange(
                start_sample=48000,
                end_sample=57600,
                reason="dead_silence",
            )
        ],
    )
    assert len(kept) == 2


def test_phase2_gap_visual_cache_reused_across_build_passes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    media, _graph, work = _single_word_graph(
        tmp_path,
        [
            ("alfa", 0, 48000),
            ("beta", 40 * models.SAMPLE_RATE, 41 * models.SAMPLE_RATE),
        ],
        total_frames=1800,
        separate_clips=True,
        rms_value=-20.0,
    )
    calls: list[tuple[str, float, float]] = []

    def probe(
        video_path: str,
        start_sec: float,
        end_sec: float,
    ) -> tuple[float | None, str]:
        calls.append((video_path, start_sec, end_sec))
        return 4.2, "active_visual_broll"

    monkeypatch.setattr(planner, "probe_gap_visual_activity", probe)
    first = planner.build_cut_plan(
        work,
        aggressiveness="balanced",
        inspect_long_gaps=True,
        auto_drop_hallucinations=False,
    )
    assert first.long_silent_gaps
    assert all(
        gap.visual_kind == "active_visual_broll"
        for gap in first.long_silent_gaps
    )
    assert calls
    cache_path = work / "gap_visual_cache.json"
    assert cache_path.is_file()
    call_count = len(calls)
    second = planner.build_cut_plan(
        work,
        aggressiveness="balanced",
        inspect_long_gaps=True,
        auto_drop_hallucinations=False,
    )
    assert len(calls) == call_count
    assert second.long_silent_gaps
    assert all(
        gap.visual_kind == "active_visual_broll"
        for gap in second.long_silent_gaps
    )
    payload = json.loads(cache_path.read_text(encoding="utf-8"))
    assert payload["version"] == planner.GAP_VISUAL_CACHE_VERSION
    assert payload["source_size"] == Path(media.path).stat().st_size
    assert payload["gaps"]


def _write_phase1_work(
    tmp_path: Path,
    media: models.MediaInfo,
    graph: models.WordGraph,
    rms: np.ndarray,
) -> Path:
    work = tmp_path / "work_phase1"
    work.mkdir(parents=True, exist_ok=True)
    (work / "media.json").write_text(media.model_dump_json(), encoding="utf-8")
    (work / "word_graph.json").write_text(
        graph.model_dump_json(),
        encoding="utf-8",
    )
    np.save(work / "rms_10ms.npy", rms)
    np.save(
        work / "hf_rms_10ms.npy",
        np.full_like(rms, -80.0),
    )
    return work


def test_phase1_guard_eliminates_quiet_residual_and_preserves_words(
    tmp_path: Path,
) -> None:
    from vf_core.golden_benchmark import _detect_residual_silences

    media = _media(tmp_path, total_frames=480)
    first_start = int(round(3.2 * models.SAMPLE_RATE))
    first_end = int(round(3.4 * models.SAMPLE_RATE))
    second_start = int(round(4.1 * models.SAMPLE_RATE))
    second_end = int(round(4.3 * models.SAMPLE_RATE))
    word_nodes = [
        _node(0, "antes", first_start, first_end, clip_id=0, index_in_clip=0),
        _node(1, "depois", second_start, second_end, clip_id=0, index_in_clip=1),
    ]
    clip = models.AtomicClip(
        clip_id=0,
        kind="speech",
        start_sample=int(round(3.0 * models.SAMPLE_RATE)),
        end_sample=int(round(4.5 * models.SAMPLE_RATE)),
        text="antes depois",
        words=[
            models.Word(
                index=0,
                text="antes",
                start_sample=first_start,
                end_sample=first_end,
            ),
            models.Word(
                index=1,
                text="depois",
                start_sample=second_start,
                end_sample=second_end,
            ),
        ],
    )
    graph = models.WordGraph(
        duration_samples=media.duration_samples,
        noise_floor_db=-55.0,
        hf_noise_floor_db=-80.0,
        words=word_nodes,
        clips=[clip],
    )
    rms = np.full(1600, -20.0, dtype=np.float64)
    rms[:200] = -55.0
    rms[340:410] = -45.0
    work = _write_phase1_work(tmp_path, media, graph, rms)

    plan = planner.build_cut_plan(
        work,
        aggressiveness="balanced",
        word_gap_ms=100,
        sentence_gap_ms=200,
        min_cut_silence_ms=1000,
        auto_drop_hallucinations=False,
        inspect_long_gaps=False,
    )

    envelope = reports.build_edited_audio_envelope(plan, rms)
    count, max_ms, _missing = _detect_residual_silences(
        envelope.rms_db_10ms,
        hop_ms=10,
        threshold_db=-42.0,
        max_residual_silence_ms=600,
        inclusive_limit=False,
    )
    assert count == 0
    assert max_ms <= 600
    assert len(plan.segments) >= 2
    guard = int(round(0.040 * models.SAMPLE_RATE))
    first_segments = [
        segment
        for segment in plan.segments
        if segment.audio_source_in_sample < first_end
        and segment.audio_source_out_sample > first_start
    ]
    second_segments = [
        segment
        for segment in plan.segments
        if segment.audio_source_in_sample < second_end
        and segment.audio_source_out_sample > second_start
    ]
    assert len(first_segments) == 1
    assert len(second_segments) == 1
    assert first_segments[0].audio_source_out_sample >= first_end + guard
    assert second_segments[0].audio_source_in_sample <= second_start - guard


def test_phase1_silent_non_speech_clip_is_dropped_without_residual_gap(
    tmp_path: Path,
) -> None:
    from vf_core.golden_benchmark import _detect_residual_silences

    media = _media(tmp_path, total_frames=480)
    word = _node(
        0,
        "fala",
        int(round(0.4 * models.SAMPLE_RATE)),
        int(round(0.62 * models.SAMPLE_RATE)),
        clip_id=0,
        index_in_clip=0,
    )
    speech_clip = _clip(0, [word])
    non_speech = models.AtomicClip(
        clip_id=9,
        kind="non_speech_audio",
        start_sample=int(round(1.0 * models.SAMPLE_RATE)),
        end_sample=int(round(2.16 * models.SAMPLE_RATE)),
        flags=["NON_SPEECH_AUDIO"],
    )
    graph = models.WordGraph(
        duration_samples=media.duration_samples,
        noise_floor_db=-60.0,
        hf_noise_floor_db=-80.0,
        words=[word],
        clips=[speech_clip, non_speech],
    )
    rms = np.full(1600, -20.0, dtype=np.float64)
    rms[100:216] = -45.0
    work = _write_phase1_work(
        tmp_path / "non_speech",
        media,
        graph,
        rms,
    )

    plan = planner.build_cut_plan(
        work,
        aggressiveness="balanced",
        auto_drop_hallucinations=False,
        inspect_long_gaps=False,
    )

    assert 9 in plan.dropped_clip_ids
    envelope = reports.build_edited_audio_envelope(plan, rms)
    count, max_ms, _missing = _detect_residual_silences(
        envelope.rms_db_10ms,
        hop_ms=10,
        threshold_db=-42.0,
        max_residual_silence_ms=600,
        inclusive_limit=False,
    )
    assert count == 0
    assert max_ms <= 600


def test_phase1_retake_guard_preserves_unique_words_and_flags_review(
    tmp_path: Path,
) -> None:
    media = _media(tmp_path, total_frames=1500)
    tokens_a = ["que"] * 40 + ["unicórnio", "roxo"]
    tokens_b = ["que"] * 40 + ["fênix", "azul"]
    words: list[models.WordNode] = []
    clip_nodes: list[list[models.WordNode]] = []
    for clip_id, tokens, start_sec in (
        (1, tokens_a, 20.0),
        (2, tokens_b, 30.0),
    ):
        cursor = int(round(start_sec * models.SAMPLE_RATE))
        current: list[models.WordNode] = []
        for index_in_clip, token in enumerate(tokens):
            node = _node(
                len(words),
                token,
                cursor,
                cursor + 4800,
                clip_id=clip_id,
                index_in_clip=index_in_clip,
            )
            words.append(node)
            current.append(node)
            cursor += 4800
        clip_nodes.append(current)
    graph = models.WordGraph(
        duration_samples=media.duration_samples,
        words=words,
        clips=[
            _clip(1, clip_nodes[0], retake_group=1),
            _clip(2, clip_nodes[1], retake_group=1),
        ],
    )
    work = _write_graph_work(tmp_path, media, graph, rms_value=-20.0)

    plan = planner.build_cut_plan(
        work,
        aggressiveness="tight",
        auto_drop_retakes=True,
        auto_drop_hallucinations=False,
        inspect_long_gaps=False,
    )

    assert 1 not in plan.dropped_clip_ids
    assert plan.stats.auto_dropped_retakes == 0
    assert any(
        flag.kind == "unique_word_recall_guard"
        and 1 in flag.clip_ids
        for flag in plan.review_flags
    )
    assert all(not word.dropped for word in graph.words)
