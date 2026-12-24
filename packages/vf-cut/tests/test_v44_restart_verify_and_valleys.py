from __future__ import annotations

import numpy as np

from vf_cut import asr, models, planner, verify


def _clip(
    clip_id: int,
    text: str,
    *,
    start: float = 0.0,
    end: float | None = None,
) -> models.AtomicClip:
    tokens = text.split()
    words = [
        models.Word(
            index=index,
            text=token,
            start_sample=models.seconds_to_samples(
                start + index * 0.2
            ),
            end_sample=models.seconds_to_samples(
                start + index * 0.2 + 0.18
            ),
        )
        for index, token in enumerate(tokens)
    ]
    if end is None:
        end = start + max(1.0, len(words) * 0.2 + 0.6)
    return models.AtomicClip(
        clip_id=clip_id,
        start_sample=models.seconds_to_samples(start),
        end_sample=models.seconds_to_samples(end),
        text=text,
        words=words,
    )


def _junction_mapping(
    left: models.AtomicClip,
    right: models.AtomicClip,
) -> list[dict[str, object]]:
    return [
        {
            "edit_start_sample": 0,
            "edit_end_sample": 16000,
            "source_start_sample": int(
                left.start_sample
                * verify.VERIFY_SAMPLE_RATE
                / models.SAMPLE_RATE
            ),
            "source_end_sample": int(
                left.end_sample
                * verify.VERIFY_SAMPLE_RATE
                / models.SAMPLE_RATE
            ),
            "clip_ids": [left.clip_id],
        },
        {
            "edit_start_sample": 16000,
            "edit_end_sample": 32000,
            "source_start_sample": int(
                right.start_sample
                * verify.VERIFY_SAMPLE_RATE
                / models.SAMPLE_RATE
            ),
            "source_end_sample": int(
                right.end_sample
                * verify.VERIFY_SAMPLE_RATE
                / models.SAMPLE_RATE
            ),
            "clip_ids": [right.clip_id],
        },
    ]


def _heard(text: str) -> list[dict[str, object]]:
    return [
        {"word": token, "start_sec": index * 0.20}
        for index, token in enumerate(text.split())
    ]


def _mapping() -> list[dict[str, object]]:
    return [
        {
            "edit_start_sample": 0,
            "edit_end_sample": 20 * 16000,
            "source_start_sample": 100 * 16000,
            "source_end_sample": 120 * 16000,
            "clip_ids": [81],
        }
    ]


def test_asr_finds_fuzzy_restart_without_punctuation() -> None:
    text = (
        "cuidando para que ninguém precisasse "
        "cuidando para ninguém usar"
    )

    span = asr._find_unpunctuated_repeat_span(
        asr._normalize_tokens(text)
    )

    assert span == (0, 5)
    assert asr._detect_internal_restart(text)


def test_asr_rejects_unrelated_and_contrast_restarts() -> None:
    assert not asr._detect_internal_restart(
        "uma frase completamente diferente sem repeticao"
    )
    assert not asr._detect_internal_restart(
        "um agente nao um agente trabalha"
    )


def test_verify_fuzzy_restart_keeps_second_take() -> None:
    text = (
        "cuidando para que ninguém precisasse "
        "cuidando para ninguém usar"
    )
    clip = _clip(81, text)

    repetitions = verify._heard_repetitions(
        _heard(text),
        _mapping(),
        [clip],
    )

    fuzzy = next(
        item
        for item in repetitions
        if item["kind"] == "fuzzy_restart"
    )
    suggestion = fuzzy["discard_range_suggestion"]
    assert suggestion["reason"] == "verify_heard_repetition"
    assert suggestion["start_sec"] == 100.0
    assert suggestion["end_sec"] == 101.0


def test_verify_junction_blocks_short_prefix_subsequence() -> None:
    left = _clip(56, "O que faz?")
    right = _clip(57, "O que faz tudo isso funcionar...", start=2.0)

    items = verify._junction_text_repetitions(
        [left, right],
        _junction_mapping(left, right),
    )

    assert any(
        item.get("kind") == "junction_retake"
        and item.get("clip_ids") == [56, 57]
        for item in items
    )


def test_verify_junction_blocks_article_echo() -> None:
    left = _clip(88, "você pode instalar o N8N")
    right = _clip(90, "um N8N e criar agentes", start=2.0)

    items = verify._junction_text_repetitions(
        [left, right],
        _junction_mapping(left, right),
    )

    assert any(
        item.get("kind") == "junction_echo"
        and item.get("clip_ids") == [88, 90]
        for item in items
    )


def test_verify_junction_blocks_content_overlap_with_number() -> None:
    left = _clip(
        98,
        "ele entende o treino das 7 da manhã, tá ligado?",
    )
    right = _clip(
        101,
        "Ele entende que o treino ali que você fez às 7 horas "
        "da manhã tá ligado ao cansaço",
        start=2.0,
    )

    items = verify._junction_text_repetitions(
        [left, right],
        _junction_mapping(left, right),
    )

    assert any(
        item.get("kind") == "junction_retake"
        and item.get("clip_ids") == [98, 101]
        for item in items
    )


def test_verify_junction_tail_echo_long_clip_suggests_trim() -> None:
    left = _clip(
        97,
        "alpha bravo charlie delta echo foxtrot "
        "golf hotel india juliet kilo lima",
    )
    right = _clip(
        98,
        "juliet kilo lima mike november oscar papa",
        start=4.0,
    )

    items = verify._junction_text_repetitions(
        [left, right],
        _junction_mapping(left, right),
    )

    assert items
    action = items[0]["suggested_action"]
    assert "drop_clip_ids" not in action
    assert action["clip_id"] == 97
    assert action["trim_end_before_word_index"] == 9
    assert action["expected_end_before_word"] == "juliet"


def test_verify_junction_tail_echo_short_clip_keeps_drop() -> None:
    left = _clip(61, "gato preto dorme")
    right = _clip(
        62, "gato preto dorme tranquilo agora", start=2.0
    )

    items = verify._junction_text_repetitions(
        [left, right],
        _junction_mapping(left, right),
    )

    assert items
    assert items[0]["suggested_action"] == {
        "drop_clip_ids": [61]
    }


def test_verify_junction_tail_echo_five_word_clip_suggests_trim() -> None:
    left = _clip(70, "alpha bravo charlie delta echo")
    right = _clip(
        71,
        "delta echo foxtrot golf hotel",
        start=2.0,
    )

    items = verify._junction_text_repetitions(
        [left, right],
        _junction_mapping(left, right),
    )

    assert items
    action = items[0]["suggested_action"]
    assert "drop_clip_ids" not in action
    assert action["clip_id"] == 70
    assert action["trim_end_before_word_index"] == 3
    assert action["expected_end_before_word"] == "delta"


def test_verify_heard_boundary_long_clip_suggests_trim() -> None:
    left = _clip(
        97,
        "alpha bravo charlie delta echo foxtrot",
    )
    right = _clip(
        98,
        "delta echo foxtrot golf hotel india juliet",
        start=2.0,
    )
    mapping = [
        {
            "edit_start_sample": 0,
            "edit_end_sample": 16000,
            "source_start_sample": int(
                left.start_sample
                * verify.VERIFY_SAMPLE_RATE
                / models.SAMPLE_RATE
            ),
            "source_end_sample": int(
                left.end_sample
                * verify.VERIFY_SAMPLE_RATE
                / models.SAMPLE_RATE
            ),
            "clip_ids": [97],
        },
        {
            "edit_start_sample": 16000,
            "edit_end_sample": 48000,
            "source_start_sample": int(
                right.start_sample
                * verify.VERIFY_SAMPLE_RATE
                / models.SAMPLE_RATE
            ),
            "source_end_sample": int(
                right.end_sample
                * verify.VERIFY_SAMPLE_RATE
                / models.SAMPLE_RATE
            ),
            "clip_ids": [98],
        },
    ]
    heard = _heard(
        "alpha bravo charlie delta echo foxtrot "
        "delta echo foxtrot golf hotel india juliet"
    )

    items = verify._heard_repetitions(heard, mapping, [left, right])

    repeated = next(
        item
        for item in items
        if item.get("kind") == "ngram_repeat"
        and "delta echo foxtrot" in str(item.get("words"))
    )
    action = repeated["suggested_action"]
    assert "drop_clip_ids" not in action
    assert action["clip_id"] == 97
    assert action["trim_end_before_word_index"] == 3
    assert action["expected_end_before_word"] == "delta"


def test_aligned_tail_uses_shallow_valley_and_stops_before_peak() -> None:
    clip = _clip(80, "palpiteiro novo", end=1.5)
    lower = models.seconds_to_samples(0.8)
    upper = models.seconds_to_samples(0.9)
    rms = np.full(200, -20.0, dtype=np.float64)
    rms[82:86] = -22.5
    rms[86:90] = -12.0

    result = planner._tail_protected_cut(
        clip,
        lower,
        lower,
        upper,
        rms,
        None,
        noise_floor_db=-60.0,
        hf_floor_db=-75.0,
        aligned=True,
    )

    assert result >= lower + models.seconds_to_samples(0.02)
    assert result < models.seconds_to_samples(0.86)
    assert result <= upper


def test_internal_restart_chain_tail_uses_single_trim_end() -> None:
    from vf_cut import planner_gates

    text = (
        "abertura longa com contexto suficiente, "
        "repeticao final clara, "
        "repeticao final clara, "
        "repeticao final clara"
    )
    clip = _clip(114, text).model_copy(
        update={"flags": ["INTERNAL_RESTART"]}
    )

    residuals = planner_gates._internal_restart_residuals([clip], set())

    assert len(residuals) == 1
    action = residuals[0].suggested_action or {}
    assert "excise_ranges" not in action
    assert action["trim_end_before_word_index"] == 5
    assert action["expected_end_before_word"] == "repeticao"


def test_verify_ignores_broken_decimals_and_short_connectives() -> None:
    seen = _heard("terminal bench 4 .1")
    seen2 = _heard("versão 2 .2 e 4 .1 funcionando")
    connective = _heard("a gente falou de de novo")

    assert not any(
        item.get("kind") == "consecutive_word"
        for item in verify._heard_repetitions(seen, _mapping(), [])
    )
    assert not any(
        item.get("kind") == "consecutive_word"
        for item in verify._heard_repetitions(seen2, _mapping(), [])
    )
    assert not any(
        item.get("kind") == "consecutive_word"
        for item in verify._heard_repetitions(connective, _mapping(), [])
    )


def test_verify_ignores_repetition_already_covered_by_discard_range() -> None:
    text = (
        "cuidando para que ninguém precisasse "
        "cuidando para ninguém usar"
    )
    clip = _clip(81, text)

    repetitions = verify._heard_repetitions(
        _heard(text),
        _mapping(),
        [clip],
        discard_ranges=[
            {"start_sec": 100.0, "end_sec": 101.0, "reason": "range"}
        ],
    )

    assert not any(
        item.get("kind") == "fuzzy_restart" for item in repetitions
    )
    assert all(
        item.get("suggested_action") or item.get("discard_range_suggestion")
        for item in repetitions
    )


def test_trim_boundary_concatenated_silences_cut_reduces_700ms_to_520ms() -> None:
    from vf_cut import planner_build

    fps_num = 30
    frames = 36
    duration_samples = models.seconds_to_samples(1.2)
    first = models.CutSegment(
        clip_id="clip-000",
        source_in_frame=0,
        source_out_frame=frames,
        timeline_in_frame=0,
        timeline_out_frame=frames,
        audio_source_in_sample=0,
        audio_source_out_sample=duration_samples,
        audio_timeline_in_sample=0,
        audio_timeline_out_sample=duration_samples,
        fade_in_samples=0,
        fade_out_samples=0,
        first_word_start_sample=2400,
        last_word_end_sample=models.seconds_to_samples(0.85),
        applied_join_in="hard",
    )
    second = models.CutSegment(
        clip_id="clip-001",
        source_in_frame=frames,
        source_out_frame=frames * 2,
        timeline_in_frame=frames,
        timeline_out_frame=frames * 2,
        audio_source_in_sample=duration_samples,
        audio_source_out_sample=duration_samples * 2,
        audio_timeline_in_sample=duration_samples,
        audio_timeline_out_sample=duration_samples * 2,
        fade_in_samples=0,
        fade_out_samples=0,
        first_word_start_sample=duration_samples
        + models.seconds_to_samples(0.35),
        last_word_end_sample=duration_samples
        + models.seconds_to_samples(1.10),
        applied_join_in="hard",
    )
    rms = np.full(240, -20.0, dtype=np.float64)
    rms[85:120] = -60.0
    rms[120:155] = -60.0

    trimmed = planner_build._trim_boundary_concatenated_silences_cut(
        [first, second],
        rms,
        media=models.MediaInfo(
            path="source.mp4",
            duration_sec=2.4,
            width=640,
            height=360,
            fps_num=fps_num,
            fps_den=1,
            sample_rate=models.SAMPLE_RATE,
            channels=2,
            total_frames=frames * 2,
            has_audio=True,
        ),
    )

    assert len(trimmed) == 2
    assert trimmed[0].audio_source_out_sample < first.audio_source_out_sample
    assert trimmed[1].audio_source_in_sample > second.audio_source_in_sample
    assert trimmed[0].audio_source_out_sample >= first.last_word_end_sample
    assert trimmed[1].audio_source_in_sample <= second.first_word_start_sample
    threshold = (
        planner_build.estimate_noise_floor_db(rms)
        + planner_build.CUT_DEAD_SILENCE_MARGIN_DB
    )
    silent_mask = np.isfinite(rms) & (rms <= threshold)
    remaining = planner_build._cut_segment_edge_silence_samples(
        trimmed[0],
        silent_mask,
        leading=False,
    ) + planner_build._cut_segment_edge_silence_samples(
        trimmed[1],
        silent_mask,
        leading=True,
    )
    assert remaining <= int(round(0.520 * models.SAMPLE_RATE)) + 1


def test_split_internal_dead_silences_cut_removes_long_silence() -> None:
    from vf_cut import planner_build

    media = models.MediaInfo(
        path="source.mp4",
        duration_sec=4.0,
        width=640,
        height=360,
        fps_num=30,
        fps_den=1,
        sample_rate=models.SAMPLE_RATE,
        channels=2,
        total_frames=120,
        has_audio=True,
    )
    segment = models.CutSegment(
        clip_id="clip-000",
        source_in_frame=0,
        source_out_frame=60,
        timeline_in_frame=0,
        timeline_out_frame=60,
        audio_source_in_sample=0,
        audio_source_out_sample=models.seconds_to_samples(2.0),
        audio_timeline_in_sample=0,
        audio_timeline_out_sample=models.seconds_to_samples(2.0),
        fade_in_samples=0,
        fade_out_samples=0,
        first_word_start_sample=models.seconds_to_samples(0.1),
        last_word_end_sample=models.seconds_to_samples(1.9),
        applied_join_in="hard",
    )
    rms = np.full(400, -20.0, dtype=np.float64)
    rms[85:170] = -60.0

    split = planner_build._split_internal_dead_silences_cut(
        [segment],
        rms,
        media=media,
    )

    assert len(split) == 2
    assert split[0].timeline_out_frame == split[1].timeline_in_frame
    assert split[0].fade_out_samples > 0
    assert split[1].fade_in_samples > 0
    kept_seconds = sum(
        (item.audio_source_out_sample - item.audio_source_in_sample)
        / models.SAMPLE_RATE
        for item in split
    )
    assert kept_seconds <= 2.0 - 0.5

    breath = np.full(400, -20.0, dtype=np.float64)
    breath[100:135] = -60.0
    kept = planner_build._split_internal_dead_silences_cut(
        [segment],
        breath,
        media=media,
    )
    assert len(kept) == 1
