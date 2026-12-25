from __future__ import annotations

from difflib import SequenceMatcher

from vf_core.contracts import EditedSentence, EditedTranscript, EditedWord

from vf_captions.aligner import (
    CUT_MATCH_TOLERANCE_SEC,
    _cut_reuse_spans,
    _textual_reuse_spans,
)
from vf_captions.chunker import (
    _apply_compiled_text_corrections,
    _apply_text_corrections,
    _chosen_range,
    _compile_text_corrections,
)
from vf_captions.models import CaptionRange, SmartCaptionMoment
from vf_captions.smart_selector import (
    _candidate_windows,
    _merge_windows,
    _overlaps_windows,
    select_smart_caption_ranges,
)


def _word(text: str, start: float, end: float) -> EditedWord:
    return EditedWord(
        word=text,
        edited_start_sec=start,
        edited_end_sec=end,
        source_start_sec=start,
        source_end_sec=end,
    )


def _sentence(
    sentence_id: int,
    start: float,
    end: float,
    tokens: list[str],
) -> EditedSentence:
    span = (end - start) / max(1, len(tokens))
    words = [
        _word(token, start + index * span, start + (index + 1) * span)
        for index, token in enumerate(tokens)
    ]
    return EditedSentence(
        id=sentence_id,
        edited_start_sec=start,
        edited_end_sec=end,
        source_start_sec=start,
        source_end_sec=end,
        text=" ".join(tokens),
        words=words,
    )


def test_chosen_range_bisect_matches_linear_on_adjacent_boundaries() -> None:
    ranges = [
        CaptionRange(start_sec=0.0, end_sec=5.0),
        CaptionRange(start_sec=5.0, end_sec=10.0),
        CaptionRange(start_sec=12.0, end_sec=20.0),
    ]
    starts = [item.start_sec for item in ranges]

    def linear(midpoint: float) -> CaptionRange | None:
        for item in ranges:
            if item.start_sec <= midpoint <= item.end_sec:
                return item
        return None

    for midpoint in (
        -1.0,
        0.0,
        2.5,
        5.0,
        7.5,
        10.0,
        11.0,
        12.0,
        15.0,
        20.0,
        21.0,
    ):
        assert _chosen_range(midpoint, ranges, starts) == linear(midpoint)
        assert _chosen_range(midpoint, ranges) == linear(midpoint)
    assert _chosen_range(5.0, ranges, starts) is ranges[0]


def test_compiled_text_corrections_longest_match_wins() -> None:
    corrections = {
        "team": "grupo",
        "team minis": "equipe minima",
    }
    compiled = _compile_text_corrections(corrections)
    assert list(compiled) == ["team"]
    assert [len(pattern[0]) for pattern in compiled["team"]] == [2, 1]
    words = [
        ("team", 0.0, 0.5),
        ("minis", 0.5, 1.0),
        ("outro", 1.0, 1.5),
    ]
    keys = ["team", "minis", "outro"]
    expected = _apply_text_corrections(words, corrections)
    assert expected == _apply_compiled_text_corrections(
        words,
        keys,
        compiled,
    )
    assert [item[0] for item in expected] == [
        "equipe",
        "minima",
        "outro",
    ]
    assert expected[0][1] == 0.0
    assert expected[1][2] == 1.0
    assert expected[2][0] == "outro"


def _smart_transcript() -> EditedTranscript:
    texts = [
        "cidade grande carro azul",
        "mercado subiu muito com 3 carros",
        "pessoa trabalha escritorio notebook",
        "praia barco floresta montanha",
        "projeto segue linha reta cidade",
        "IA GPU dados nuvem servidor",
        "show musica noite cidade",
        "comida restaurante mesa familia",
    ]
    sentences = [
        _sentence(
            index,
            index * 9.0,
            index * 9.0 + 4.0,
            f"{texts[index % len(texts)]} numero {index}".split(),
        )
        for index in range(30)
    ]
    return EditedTranscript(
        source_video="/tmp/source.mp4",
        width=1920,
        height=1080,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=30 * 9.0 - 5.0,
        sentences=sentences,
    )


def test_smart_selector_merged_windows_bisect_handles_overlaps() -> None:
    transcript = _smart_transcript()
    overlapping = [(10.0, 20.0), (5.0, 15.0), (30.0, 35.0)]
    merged_equivalent = [(5.0, 20.0), (30.0, 35.0)]
    assert _merge_windows(overlapping) == (
        (5.0, 20.0),
        (30.0, 35.0),
    )
    probe = SmartCaptionMoment(
        start_sec=10.0,
        end_sec=15.0,
        score=0.0,
        text="probe",
    )
    assert _overlaps_windows(probe, ((5.0, 20.0),))
    assert not _overlaps_windows(probe, ((20.0, 30.0),))
    payload_a = [
        moment.model_dump(mode="json")
        for moment in select_smart_caption_ranges(
            transcript,
            max_moments=8,
            blocked_windows=overlapping,
            soft_windows=[(40.0, 45.0), (42.0, 50.0)],
        )
    ]
    payload_b = [
        moment.model_dump(mode="json")
        for moment in select_smart_caption_ranges(
            transcript,
            max_moments=8,
            blocked_windows=merged_equivalent,
            soft_windows=[(40.0, 50.0)],
        )
    ]
    assert payload_a == payload_b


def test_precomputed_candidates_matches_fresh_selection() -> None:
    transcript = _smart_transcript()
    candidates = _candidate_windows(
        transcript,
        hook_window_sec=30.0,
        min_moment_sec=2.2,
        max_moment_sec=8.5,
        exclude_terms=("porra", "caralho"),
    )
    fresh = select_smart_caption_ranges(
        transcript,
        max_moments=8,
        blocked_windows=[(5.0, 20.0)],
    )
    reused = select_smart_caption_ranges(
        transcript,
        max_moments=8,
        blocked_windows=[(5.0, 20.0)],
        precomputed_candidates=candidates,
    )
    assert [item.model_dump(mode="json") for item in reused] == [
        item.model_dump(mode="json") for item in fresh
    ]


def _linear_cut_reuse_spans(
    sentence: EditedSentence,
    pool: list[tuple[str, float, float]],
    used: set[int],
    window_start: float,
) -> list[tuple[float, float]] | None:
    from vf_captions.aligner import _cut_word_key

    spans: list[tuple[float, float]] = []
    chosen: list[int] = []
    taken: set[int] = set()
    for word in sentence.words:
        key = _cut_word_key(word.word)
        best_index: int | None = None
        best_cost = CUT_MATCH_TOLERANCE_SEC * 2 + 1.0
        for pool_index, (pool_key, start, end) in enumerate(pool):
            if pool_index in used or pool_index in taken:
                continue
            if pool_key != key:
                continue
            start_diff = abs(start - word.source_start_sec)
            end_diff = abs(end - word.source_end_sec)
            if (
                start_diff > CUT_MATCH_TOLERANCE_SEC
                or end_diff > CUT_MATCH_TOLERANCE_SEC
            ):
                continue
            cost = start_diff + end_diff
            if cost < best_cost:
                best_cost = cost
                best_index = pool_index
        if best_index is None:
            return None
        taken.add(best_index)
        chosen.append(best_index)
        _key, start, end = pool[best_index]
        spans.append((start - window_start, end - window_start))
    used.update(chosen)
    return spans


def test_cut_reuse_bisect_matches_linear_with_ties() -> None:
    sentence = EditedSentence(
        id=0,
        edited_start_sec=10.0,
        edited_end_sec=11.0,
        source_start_sec=10.0,
        source_end_sec=11.0,
        text="cidade noite",
        words=[
            _word("cidade", 10.0, 10.5),
            _word("noite", 10.5, 11.0),
        ],
    )
    pool = [
        ("cidade", 9.5, 10.0),
        ("noite", 10.0, 10.5),
        ("cidade", 10.5, 11.0),
        ("noite", 11.0, 11.5),
        ("cidade", 20.0, 20.5),
        ("noite", 20.5, 21.0),
    ]
    starts = [item[1] for item in pool]
    keys = [item[0] for item in pool]
    for used_state in (set(), {0, 1}, {0, 1, 2, 3}):
        new_used = set(used_state)
        linear_used = set(used_state)
        new_result = _cut_reuse_spans(
            sentence,
            pool,
            new_used,
            0.0,
            pool_starts=starts,
            pool_keys=keys,
        )
        linear_result = _linear_cut_reuse_spans(
            sentence,
            pool,
            linear_used,
            0.0,
        )
        if linear_result is None:
            linear_result = _linear_textual_reuse_spans(
                sentence,
                pool,
                linear_used,
                0.0,
            )
        assert new_result == linear_result
        assert new_used == linear_used


def _linear_textual_reuse_spans(
    sentence: EditedSentence,
    pool: list[tuple[str, float, float]],
    used: set[int],
    window_start: float,
) -> list[tuple[float, float]] | None:
    from vf_captions.aligner import _cut_word_key

    keys = [_cut_word_key(word.word) for word in sentence.words]
    count = len(keys)
    if count == 0 or len(pool) < count:
        return None
    pool_keys = [entry[0] for entry in pool]

    def is_free(start: int) -> bool:
        return all(start + offset not in used for offset in range(count))

    exact_runs = [
        start
        for start in range(len(pool) - count + 1)
        if pool_keys[start : start + count] == keys
        and is_free(start)
    ]
    chosen: int | None = None
    if exact_runs:
        chosen = min(
            exact_runs,
            key=lambda start: abs(pool[start][1] - sentence.source_start_sec),
        )
    else:
        occurrences = sum(
            1
            for start in range(len(pool) - count + 1)
            if pool_keys[start : start + count] == keys
        )
        unique_long = count >= 4 and occurrences == 1
        best_ratio = 0.0
        best_distance = 0.0
        for start in range(len(pool) - count + 1):
            if not is_free(start):
                continue
            distance = abs(pool[start][1] - sentence.source_start_sec)
            if distance > 15.0 and not unique_long:
                continue
            matcher = SequenceMatcher(
                None,
                keys,
                pool_keys[start : start + count],
            )
            if matcher.quick_ratio() < 0.85:
                continue
            ratio = matcher.ratio()
            if ratio >= 0.85 and (
                ratio > best_ratio
                or (ratio == best_ratio and distance < best_distance)
            ):
                best_ratio = ratio
                best_distance = distance
                chosen = start
    if chosen is None:
        return None
    shift = sentence.words[0].source_start_sec - pool[chosen][1]
    spans = [
        (
            pool[chosen + offset][1] + shift - window_start,
            pool[chosen + offset][2] + shift - window_start,
        )
        for offset in range(count)
    ]
    used.update(range(chosen, chosen + count))
    return spans


def test_textual_reuse_bisect_matches_linear_reference() -> None:
    sentence = EditedSentence(
        id=0,
        edited_start_sec=100.0,
        edited_end_sec=102.0,
        source_start_sec=100.0,
        source_end_sec=102.0,
        text="cidade grande carro azul",
        words=[
            _word("cidade", 100.0, 100.5),
            _word("grande", 100.5, 101.0),
            _word("carro", 101.0, 101.5),
            _word("azul", 101.5, 102.0),
        ],
    )
    pool = [
        ("cidade", 88.0, 88.5),
        ("grande", 88.5, 89.0),
        ("carro", 89.0, 89.5),
        ("azul", 89.5, 90.0),
        ("cidade", 110.0, 110.5),
        ("grande", 110.5, 111.0),
        ("carro", 111.0, 111.5),
        ("azul", 111.5, 112.0),
        ("cidade", 130.0, 130.5),
        ("grande", 130.5, 131.0),
        ("carro", 131.0, 131.5),
        ("azul", 131.5, 132.0),
    ]
    starts = [item[1] for item in pool]
    keys = [item[0] for item in pool]
    new_used: set[int] = set()
    linear_used: set[int] = set()
    new_result = _textual_reuse_spans(
        sentence,
        pool,
        new_used,
        0.0,
        pool_starts=starts,
        pool_keys=keys,
    )
    linear_result = _linear_textual_reuse_spans(
        sentence,
        pool,
        linear_used,
        0.0,
    )
    assert new_result == linear_result
    assert new_used == linear_used
    assert new_result is not None
