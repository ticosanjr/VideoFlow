"""Phase 2 regressions: cough excision and phrase/paraphrase removal."""

from __future__ import annotations

import wave
from pathlib import Path

import numpy as np
import pytest
from vf_core.decup_guards import detect_phrase_repetitions

from vf_decup import graph as graph_module
from vf_decup import models, planner, verify


def _media(tmp_path: Path, *, duration: float = 10.0) -> models.MediaInfo:
    source = tmp_path / "source.mp4"
    source.write_bytes(b"vf-decoup phase2 synthetic source")
    return models.MediaInfo(
        path=str(source),
        duration_sec=duration,
        width=640,
        height=360,
        fps_num=30,
        fps_den=1,
        sample_rate=models.SAMPLE_RATE,
        channels=2,
        total_frames=int(round(duration * 30)),
        has_audio=True,
        audio_duration_samples=models.seconds_to_samples(duration),
    )


def _node(
    word_id: int,
    text: str,
    start_sample: int,
    *,
    length: int = 4800,
) -> models.WordNode:
    return models.WordNode(
        word_id=word_id,
        clip_id=0,
        index_in_clip=word_id,
        text=text,
        norm_text=text.casefold(),
        phonetic_start_sample=start_sample,
        phonetic_end_sample=start_sample + length,
        acoustic_start_sample=start_sample,
        acoustic_end_sample=start_sample + length,
    )


def _word_nodes_for_phrases(
    phrases: list[tuple[str, float]],
    *,
    step: int = 6000,
) -> list[models.WordNode]:
    words: list[models.WordNode] = []
    for phrase, start_sec in phrases:
        cursor = int(round(start_sec * models.SAMPLE_RATE))
        for token in phrase.split():
            words.append(_node(len(words), token, cursor))
            cursor += step
    return words


def _write_work(
    work: Path,
    media: models.MediaInfo,
    graph: models.WordGraph,
    rms: np.ndarray,
) -> None:
    work.mkdir(parents=True, exist_ok=True)
    (work / "media.json").write_text(
        media.model_dump_json(),
        encoding="utf-8",
    )
    (work / "word_graph.json").write_text(
        graph.model_dump_json(),
        encoding="utf-8",
    )
    np.save(work / "rms_10ms.npy", rms)
    np.save(work / "hf_rms_10ms.npy", np.full(len(rms), -80.0))
    with wave.open(str(work / "analysis_16k.wav"), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(16000)
        handle.writeframes(np.zeros(16000, dtype="<i2").tobytes())


def _covered_samples(
    segments: list[models.CutSegment],
    start_sample: int,
    end_sample: int,
) -> int:
    total = 0
    for segment in segments:
        left = max(int(segment.audio_source_in_sample), start_sample)
        right = min(int(segment.audio_source_out_sample), end_sample)
        if right > left:
            total += right - left
    return total


def _clean_verify(monkeypatch: pytest.MonkeyPatch) -> None:
    def _fake_verify(
        plan,
        graph,
        audio_16k,
        work_dir,
        **kwargs,
    ):
        del graph, audio_16k, work_dir, kwargs
        return models.VerifySummary(
            plan_signature=verify.compute_plan_signature(plan),
            dead_silences_count=0,
            dead_silences=[],
            heard_repetitions_count=0,
            heard_repetitions=[],
        )

    monkeypatch.setattr(verify, "run_read_only_verify", _fake_verify)


def test_isolated_cough_and_vocal_noise_clip_is_marked_and_dropped(
    tmp_path: Path,
) -> None:
    media = _media(tmp_path)
    rms = np.full(1000, -20.0, dtype=np.float64)
    hf = np.full(1000, -80.0, dtype=np.float64)
    words = _word_nodes_for_phrases(
        [("ola mundo", 0.2), ("cof", 1.8), ("tudo certo", 3.0)]
    )
    graph = graph_module.build_word_graph(
        words,
        [],
        rms,
        hf,
        media_samples=models.seconds_to_samples(media.duration_sec),
    )
    noise_clips = [
        clip for clip in graph.clips if clip.kind == "speech" and "cof" in clip.text
    ]
    assert noise_clips
    assert "FILLER" in noise_clips[0].flags

    work = tmp_path / "isolated_cough"
    _write_work(work, media, graph, rms)
    plan = planner.build_cut_plan(
        work,
        aggressiveness="tight",
        auto_drop_hallucinations=False,
        inspect_long_gaps=False,
    )

    assert noise_clips[0].clip_id in plan.dropped_clip_ids
    assert (
        _covered_samples(
            plan.segments,
            noise_clips[0].start_sample,
            noise_clips[0].end_sample,
        )
        == 0
    )
    assert _covered_samples(
        plan.segments,
        int(0.2 * models.SAMPLE_RATE),
        int(0.8 * models.SAMPLE_RATE),
    ) > 0


def test_inter_word_cough_excision_respects_guard_and_force_fade(
    tmp_path: Path,
) -> None:
    media = _media(tmp_path)
    first_word = _node(0, "alfa", int(0.50 * models.SAMPLE_RATE))
    second_word = _node(
        1,
        "beta",
        int(1.16 * models.SAMPLE_RATE),
    )
    graph = models.WordGraph(
        duration_samples=models.seconds_to_samples(media.duration_sec),
        noise_floor_db=-60.0,
        hf_noise_floor_db=-80.0,
        words=[first_word, second_word],
        clips=[
            models.AtomicClip(
                clip_id=0,
                start_sample=int(0.4 * models.SAMPLE_RATE),
                end_sample=int(1.6 * models.SAMPLE_RATE),
                text="alfa beta",
                words=[
                    models.Word(
                        index=0,
                        text="alfa",
                        start_sample=first_word.acoustic_start_sample,
                        end_sample=first_word.acoustic_end_sample,
                    ),
                    models.Word(
                        index=1,
                        text="beta",
                        start_sample=second_word.acoustic_start_sample,
                        end_sample=second_word.acoustic_end_sample,
                    ),
                ],
            )
        ],
    )
    rms = np.full(400, -60.0, dtype=np.float64)
    rms[94:104] = -20.0
    segment = models.CutSegment(
        clip_id="clip-0",
        source_in_frame=12,
        source_out_frame=48,
        timeline_in_frame=0,
        timeline_out_frame=36,
        audio_source_in_sample=int(0.4 * models.SAMPLE_RATE),
        audio_source_out_sample=int(1.6 * models.SAMPLE_RATE),
        audio_timeline_in_sample=0,
        audio_timeline_out_sample=int(1.2 * models.SAMPLE_RATE),
        fade_in_samples=0,
        fade_out_samples=0,
        first_word_start_sample=first_word.acoustic_start_sample,
        last_word_end_sample=second_word.acoustic_end_sample,
    )

    pieces = planner._apply_unaligned_acoustic_burst_guard_decup(
        [segment],
        rms,
        media,
        graph,
        graph.words,
    )

    assert len(pieces) == 2
    left, right = pieces
    burst_start = int(0.94 * models.SAMPLE_RATE)
    burst_end = int(1.04 * models.SAMPLE_RATE)
    assert left.audio_source_out_sample <= burst_start + 480
    assert right.audio_source_in_sample >= burst_end - 480
    assert left.fade_out_samples >= int(0.015 * models.SAMPLE_RATE)
    assert right.fade_in_samples >= int(0.015 * models.SAMPLE_RATE)
    assert left.force_fade_out is True
    assert right.force_fade_in is True
    guard = int(0.040 * models.SAMPLE_RATE)
    for word in (first_word, second_word):
        assert all(
            not (
                word.acoustic_start_sample - guard
                < piece.audio_source_out_sample
                < word.acoustic_end_sample + guard
            )
            and not (
                word.acoustic_start_sample - guard
                < piece.audio_source_in_sample
                < word.acoustic_end_sample + guard
            )
            for piece in pieces
        )


def test_repeated_phrase_with_filler_is_removed_and_verify_passes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    media = _media(tmp_path)
    rms = np.full(1000, -20.0, dtype=np.float64)
    hf = np.full(1000, -80.0, dtype=np.float64)
    words = _word_nodes_for_phrases(
        [
            ("olha aqui o codigo completo funcionando", 0.3),
            ("hum", 2.5),
            ("olha aqui o codigo completo funcionando agora", 3.2),
        ]
    )
    graph = graph_module.build_word_graph(
        words,
        [],
        rms,
        hf,
        media_samples=models.seconds_to_samples(media.duration_sec),
    )
    speech_clips = [clip for clip in graph.clips if clip.kind == "speech"]
    assert len(speech_clips) == 3
    findings = detect_phrase_repetitions(speech_clips)
    assert findings
    assert speech_clips[0].retake_group is not None
    assert speech_clips[0].retake_group == speech_clips[-1].retake_group
    assert "FILLER" in speech_clips[1].flags

    work = tmp_path / "repeated_phrase"
    _write_work(work, media, graph, rms)
    _clean_verify(monkeypatch)
    plan = planner.build_cut_plan(
        work,
        aggressiveness="tight",
        auto_drop_hallucinations=False,
        auto_drop_retakes=True,
        auto_apply_safe_actions=True,
        verify_audio=True,
        inspect_long_gaps=False,
    )

    left_clip, filler_clip, right_clip = speech_clips
    assert left_clip.clip_id in plan.dropped_clip_ids
    assert filler_clip.clip_id in plan.dropped_clip_ids
    assert right_clip.clip_id not in plan.dropped_clip_ids
    assert plan.residual_repetitions == []
    assert plan.repetition_gate_passed is True
    assert plan.verify_passed is True
    assert plan.export_blocked is False
    assert _covered_samples(
        plan.segments,
        right_clip.start_sample,
        right_clip.end_sample,
    ) > 0
    assert _covered_samples(
        plan.segments,
        left_clip.start_sample,
        left_clip.end_sample,
    ) == 0


def test_paraphrase_retake_with_unique_wrong_word_is_removed_with_bypass(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    media = _media(tmp_path)
    rms = np.full(1000, -20.0, dtype=np.float64)
    hf = np.full(1000, -80.0, dtype=np.float64)
    words = _word_nodes_for_phrases(
        [
            ("o sistema processa os dados rapidamente errado", 0.3),
            ("o sistema processa os dados rapidamente correto", 3.5),
        ]
    )
    graph = graph_module.build_word_graph(
        words,
        [],
        rms,
        hf,
        media_samples=models.seconds_to_samples(media.duration_sec),
    )
    left_clip = graph.clips[0]
    right_clip = graph.clips[-1]
    assert left_clip.retake_group is not None
    assert left_clip.retake_group == right_clip.retake_group
    assert "RETAKE_CANDIDATE" in left_clip.flags
    assert "RETAKE_CANDIDATE" in right_clip.flags

    work = tmp_path / "paraphrase_retake"
    _write_work(work, media, graph, rms)
    _clean_verify(monkeypatch)
    plan = planner.build_cut_plan(
        work,
        aggressiveness="tight",
        auto_drop_hallucinations=False,
        auto_drop_retakes=True,
        auto_apply_safe_actions=True,
        verify_audio=True,
        inspect_long_gaps=False,
    )

    assert left_clip.clip_id in plan.dropped_clip_ids
    assert right_clip.clip_id not in plan.dropped_clip_ids
    assert plan.residual_repetitions == []
    assert plan.repetition_gate_passed is True
    assert plan.verify_passed is True
    assert not any(
        flag.kind == "unique_word_recall_guard"
        and left_clip.clip_id in flag.clip_ids
        for flag in plan.review_flags
    )
    assert _covered_samples(
        plan.segments,
        right_clip.start_sample,
        right_clip.end_sample,
    ) > 0


def test_verify_paraphrase_and_non_verbal_transient_are_actionable(
    tmp_path: Path,
) -> None:
    media = _media(tmp_path)
    plan = models.CutPlan(
        source_path=media.path,
        media=media,
        aggressiveness="tight",
        spacing=models.resolve_spacing("tight"),
        cut_mode="hard",
        total_timeline_samples=models.seconds_to_samples(5.0),
        edited_duration_sec=5.0,
        segments=[
            models.CutSegment(
                clip_id="clip-0",
                source_in_frame=0,
                source_out_frame=150,
                timeline_in_frame=0,
                timeline_out_frame=150,
                audio_source_in_sample=0,
                audio_source_out_sample=models.seconds_to_samples(5.0),
                audio_timeline_in_sample=0,
                audio_timeline_out_sample=models.seconds_to_samples(5.0),
                fade_in_samples=0,
                fade_out_samples=0,
                first_word_start_sample=0,
                last_word_end_sample=models.seconds_to_samples(5.0),
            )
        ],
    )
    heard: list[dict[str, object]] = []
    for index, token in enumerate(
        (
            "a curva compara desempenho com tempo gasto "
            "a curva analisa desempenho com tempo gasto agora"
        ).split()
    ):
        heard.append(
            {
                "word": token,
                "start_sec": index * 0.3,
                "end_sec": index * 0.3 + 0.25,
            }
        )

    repetitions = verify._heard_repetitions(heard, plan)

    paraphrase_items = [
        item for item in repetitions if item.get("kind") == "paraphrase_repeat"
    ]
    assert paraphrase_items
    paraphrase = paraphrase_items[0]
    assert paraphrase["suggested_action"]["action"] == "discard_range"
    assert paraphrase["suggested_action"]["safe"] is True
    assert isinstance(paraphrase.get("discard_range_suggestion"), list)
    assert len(paraphrase["discard_range_suggestion"]) == 2
    assert float(paraphrase["source_end_sec"]) >= float(
        paraphrase["source_start_sec"]
    )
    assert float(paraphrase["source_end_sec"]) > float(
        paraphrase["source_start_sec"]
    )

    transient_clip = models.AtomicClip(
        clip_id=7,
        kind="non_speech_audio",
        start_sample=models.seconds_to_samples(2.0),
        end_sample=models.seconds_to_samples(2.4),
        peak_db=-15.0,
        flags=["NON_SPEECH_AUDIO"],
    )
    graph = models.WordGraph(
        duration_samples=models.seconds_to_samples(5.0),
        words=[],
        clips=[transient_clip],
    )
    transient_items = [
        item
        for item in verify._heard_repetitions([], plan, graph=graph)
        if item.get("kind") == "non_verbal_transient"
    ]
    assert transient_items
    transient = transient_items[0]
    assert transient["suggested_action"]["action"] == "discard_range"
    assert transient["suggested_action"]["safe"] is True
    assert isinstance(transient.get("discard_range_suggestion"), list)
    assert len(transient["discard_range_suggestion"]) == 2
    assert float(transient["source_end_sec"]) > float(
        transient["source_start_sec"]
    )


def test_single_substantive_word_and_numbered_enumeration_are_preserved(
    tmp_path: Path,
) -> None:
    media = _media(tmp_path)
    rms = np.full(1000, -20.0, dtype=np.float64)
    hf = np.full(1000, -80.0, dtype=np.float64)
    words = _word_nodes_for_phrases(
        [
            ("Exatamente", 0.3),
            ("primeiro voce instala o aplicativo", 1.5),
            ("segundo voce instala o aplicativo", 3.0),
        ]
    )
    graph = graph_module.build_word_graph(
        words,
        [],
        rms,
        hf,
        media_samples=models.seconds_to_samples(media.duration_sec),
    )
    exact_clip = next(
        clip for clip in graph.clips if clip.kind == "speech" and "Exatamente" in clip.text
    )
    assert "FILLER" not in exact_clip.flags
    assert "HALLUCINATION" not in exact_clip.flags
    assert all(
        clip.retake_group is None
        for clip in graph.clips
        if "instala" in clip.text
    )
    work = tmp_path / "preserved_words"
    _write_work(work, media, graph, rms)
    plan = planner.build_cut_plan(
        work,
        aggressiveness="tight",
        auto_drop_hallucinations=False,
        auto_drop_retakes=True,
        inspect_long_gaps=False,
    )
    assert exact_clip.clip_id not in plan.dropped_clip_ids
    assert _covered_samples(
        plan.segments,
        exact_clip.start_sample,
        exact_clip.end_sample,
    ) > 0


def test_heard_paraphrase_repeat_requires_substantive_coverage(
    tmp_path: Path,
) -> None:
    media = _media(tmp_path, duration=5.0)
    plan = models.CutPlan(
        source_path=media.path,
        media=media,
        aggressiveness="tight",
        spacing=models.resolve_spacing("tight"),
        cut_mode="hard",
        total_timeline_samples=models.seconds_to_samples(5.0),
        edited_duration_sec=5.0,
        segments=[
            models.CutSegment(
                clip_id="clip-0",
                source_in_frame=0,
                source_out_frame=150,
                timeline_in_frame=0,
                timeline_out_frame=150,
                audio_source_in_sample=0,
                audio_source_out_sample=models.seconds_to_samples(5.0),
                audio_timeline_in_sample=0,
                audio_timeline_out_sample=models.seconds_to_samples(5.0),
                fade_in_samples=0,
                fade_out_samples=0,
                first_word_start_sample=0,
                last_word_end_sample=models.seconds_to_samples(5.0),
            )
        ],
    )
    heard = [
        {
            "word": token,
            "start_sec": index * 0.30,
            "end_sec": index * 0.30 + 0.25,
        }
        for index, token in enumerate(
            "alfa bravo charlie alfa bravo delta".split()
        )
    ]
    items = verify._heard_repetitions(heard, plan)
    assert not any(
        item.get("kind") == "paraphrase_repeat" for item in items
    )


def test_long_silent_gap_is_removed_from_edited_timeline(
    tmp_path: Path,
) -> None:
    media = _media(tmp_path, duration=100.0)
    rms = np.full(10000, -20.0, dtype=np.float64)
    rms[30:7950] = -70.0
    hf = np.full(10000, -80.0, dtype=np.float64)
    words = [
        _node(0, "alfa", int(0.2 * models.SAMPLE_RATE)),
        _node(1, "beta", int(80.0 * models.SAMPLE_RATE)),
    ]
    graph = graph_module.build_word_graph(
        words,
        [],
        rms,
        hf,
        media_samples=models.seconds_to_samples(media.duration_sec),
    )
    graph = graph.model_copy(
        update={
            "clips": [
                *graph.clips,
                models.AtomicClip(
                    clip_id=99,
                    kind="non_speech_audio",
                    start_sample=int(8.0 * models.SAMPLE_RATE),
                    end_sample=int(65.0 * models.SAMPLE_RATE),
                    peak_db=-20.0,
                    flags=["NON_SPEECH_AUDIO"],
                ),
            ]
        }
    )
    work = tmp_path / "long_silent_gap"
    _write_work(work, media, graph, rms)
    plan = planner.build_cut_plan(
        work,
        verify_audio=False,
        inspect_long_gaps=False,
        auto_apply_safe_actions=False,
        auto_drop_hallucinations=False,
    )
    assert (
        _covered_samples(
            plan.segments,
            int(10.0 * models.SAMPLE_RATE),
            int(60.0 * models.SAMPLE_RATE),
        )
        == 0
    )


def test_vf_decup_final_silence_guard_has_zero_residual_over_600ms(
    tmp_path: Path,
) -> None:
    from vf_core.golden_benchmark import _detect_residual_silences

    media = _media(tmp_path, duration=10.0)
    rms = np.full(1000, -20.0, dtype=np.float64)
    rms[60:240] = -70.0
    hf = np.full(1000, -80.0, dtype=np.float64)
    words = [
        _node(0, "alfa", int(0.4 * models.SAMPLE_RATE)),
        _node(1, "beta", int(2.4 * models.SAMPLE_RATE)),
    ]
    graph = graph_module.build_word_graph(
        words,
        [],
        rms,
        hf,
        media_samples=models.seconds_to_samples(media.duration_sec),
    )
    work = tmp_path / "silence_residual"
    _write_work(work, media, graph, rms)
    plan = planner.build_cut_plan(
        work,
        verify_audio=False,
        inspect_long_gaps=False,
        auto_apply_safe_actions=False,
        auto_drop_hallucinations=False,
    )
    edited: list[float] = []
    for segment in plan.segments:
        start_bin = int(segment.audio_source_in_sample) // 480
        end_bin = -(-int(segment.audio_source_out_sample) // 480)
        edited.extend(
            -70.0 if value < -42.0 else float(value)
            for value in rms[start_bin:end_bin]
        )
    count, max_ms, _missing = _detect_residual_silences(
        edited,
        hop_ms=10,
        threshold_db=-42.0,
        max_residual_silence_ms=600,
        inclusive_limit=False,
    )
    assert count == 0
    assert max_ms <= 550
