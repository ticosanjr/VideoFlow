from __future__ import annotations

from difflib import SequenceMatcher

import numpy as np

from vf_core.contracts import EditedSentence, EditedTranscript, EditedWord
from vf_core.ctc_utils import viterbi_align_tokens
from vf_core.timeline_occupancy import subtract_windows
from vf_core.transcript import _match_tokens, locate_phrase, sanitize_transcript_text


def _reference_viterbi(
    log_probs: np.ndarray,
    token_ids: list[int],
    blank_id: int,
) -> list[tuple[int, int]]:
    probs = np.asarray(log_probs, dtype=np.float64)
    if np.isnan(probs).any():
        return []
    if probs.ndim != 2 or probs.shape[0] == 0 or not token_ids:
        return []
    frames, vocab_size = probs.shape
    if vocab_size <= 0:
        return []
    states = [int(blank_id)]
    for token in token_ids:
        states.extend([int(token), int(blank_id)])
    state_count = len(states)
    if state_count > frames:
        return []
    score = np.full((frames, state_count), -np.inf, dtype=np.float64)
    back = np.full((frames, state_count), -1, dtype=np.int32)
    if 0 <= blank_id < vocab_size:
        score[0, 0] = probs[0, blank_id]
    if state_count > 1 and 0 <= token_ids[0] < vocab_size:
        score[0, 1] = probs[0, token_ids[0]]
    states_arr = np.asarray(states, dtype=np.int64)
    state_indices = np.arange(state_count, dtype=np.int64)
    skip_mask = np.zeros(state_count, dtype=bool)
    skip_mask[2:] = states_arr[2:] != states_arr[:-2]
    valid_states = (states_arr >= 0) & (states_arr < vocab_size)
    clipped_states = np.clip(states_arr, 0, vocab_size - 1)
    for frame in range(1, frames):
        previous_scores = score[frame - 1]
        stay = previous_scores
        step1 = np.full(state_count, -np.inf, dtype=np.float64)
        step1[1:] = previous_scores[:-1]
        step2 = np.full(state_count, -np.inf, dtype=np.float64)
        step2[2:] = np.where(skip_mask[2:], previous_scores[:-2], -np.inf)
        candidates = np.stack((stay, step1, step2), axis=0)
        best_index = np.argmax(candidates, axis=0)
        best = np.take_along_axis(candidates, best_index[None, :], axis=0)[0]
        previous = state_indices - best_index
        valid = np.isfinite(best) & valid_states
        score[frame] = np.where(
            valid,
            best + probs[frame, clipped_states],
            -np.inf,
        )
        back[frame] = np.where(valid, previous, -1).astype(np.int32)
    end_state = max(
        [state_count - 1, state_count - 2]
        if state_count > 1
        else [state_count - 1],
        key=lambda state: score[frames - 1, state],
    )
    if not np.isfinite(score[frames - 1, end_state]):
        return []
    path = [0] * frames
    path[-1] = end_state
    for frame in range(frames - 1, 0, -1):
        previous_state = int(back[frame, path[frame]])
        if previous_state < 0:
            return []
        path[frame - 1] = previous_state
    path_arr = np.asarray(path, dtype=np.int64)
    spans: list[tuple[int, int]] = []
    for token_index in range(len(token_ids)):
        token_frames = np.flatnonzero(path_arr == 2 * token_index + 1)
        if token_frames.size == 0:
            return []
        spans.append((int(token_frames[0]), int(token_frames[-1]) + 1))
    return spans


def test_viterbi_optimized_matches_reference_on_ties_and_repeats() -> None:
    cases = [
        (np.zeros((11, 4), dtype=np.float64), [1, 1, 2, 2], 0),
        (
            np.array(
                [
                    [0.0, 0.0, 0.0, -np.inf],
                    [0.0, 0.0, 0.0, 0.0],
                    [0.0, 0.0, -np.inf, 0.0],
                    [0.0, 0.0, 0.0, 0.0],
                    [0.0, 0.0, 0.0, 0.0],
                    [0.0, 0.0, 0.0, 0.0],
                    [0.0, 0.0, 0.0, 0.0],
                ],
                dtype=np.float64,
            ),
            [1, 2, 1],
            0,
        ),
        (
            np.array(
                [
                    [0.0, -1.0, -1.0],
                    [0.0, 0.0, -2.0],
                    [0.0, -2.0, 0.0],
                    [0.0, 0.0, 0.0],
                    [0.0, 0.0, 0.0],
                    [0.0, 0.0, 0.0],
                ],
                dtype=np.float64,
            ),
            [1, 1],
            0,
        ),
    ]
    for log_probs, tokens, blank_id in cases:
        optimized = viterbi_align_tokens(log_probs, tokens, blank_id)
        expected = _reference_viterbi(log_probs, tokens, blank_id)
        assert optimized == expected
    assert viterbi_align_tokens(
        np.zeros((5, 4), dtype=np.float64),
        [1],
        0,
    ) == _reference_viterbi(
        np.zeros((5, 4), dtype=np.float64),
        [1],
        0,
    )


def _reference_subtract(
    windows: list[tuple[float, float]],
    blockers: list[tuple[float, float]],
) -> list[tuple[float, float]]:
    blocking = sorted(
        (float(start), float(end))
        for start, end in blockers
        if end > start
    )
    merged: list[tuple[float, float]] = []
    for start, end in blocking:
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    remaining: list[tuple[float, float]] = []
    for start, end in windows:
        segments = [(float(start), float(end))]
        for block_start, block_end in merged:
            pieces: list[tuple[float, float]] = []
            for seg_start, seg_end in segments:
                if block_end <= seg_start or block_start >= seg_end:
                    pieces.append((seg_start, seg_end))
                    continue
                if block_start > seg_start:
                    pieces.append((seg_start, min(block_start, seg_end)))
                if block_end < seg_end:
                    pieces.append((max(block_end, seg_start), seg_end))
            segments = pieces
            if not segments:
                break
        remaining.extend(seg for seg in segments if seg[1] > seg[0])
    return remaining


def test_subtract_windows_bisect_handles_exact_edges_and_overlaps() -> None:
    assert subtract_windows(
        [(0.0, 10.0)],
        [(0.0, 3.0), (3.0, 7.0), (10.0, 12.0)],
    ) == [(7.0, 10.0)]
    windows = [(0.0, 10.0), (5.0, 8.0), (12.0, 15.0)]
    blockers = [(8.0, 12.0), (3.0, 5.0), (1.0, 2.0), (2.0, 6.0), (20.0, 21.0)]
    optimized = subtract_windows(windows, blockers)
    assert optimized == _reference_subtract(windows, blockers)


def _sentence_with_words(words: list[str]) -> EditedTranscript:
    edited_words = []
    for index, word in enumerate(words):
        start = index * 0.2
        edited_words.append(
            EditedWord(
                word=word,
                edited_start_sec=start,
                edited_end_sec=start + 0.18,
                source_start_sec=start,
                source_end_sec=start + 0.18,
            )
        )
    sentence = EditedSentence(
        id=0,
        edited_start_sec=0.0,
        edited_end_sec=max(1.0, len(words) * 0.2),
        source_start_sec=0.0,
        source_end_sec=max(1.0, len(words) * 0.2),
        text=" ".join(words),
        words=edited_words,
    )
    return EditedTranscript(
        source_video="/tmp/source.mp4",
        fps_num=30,
        fps_den=1,
        width=320,
        height=180,
        edited_duration_sec=2.0,
        sentences=[sentence],
    )


def test_sanitize_multi_word_indexed_prefers_longest_match() -> None:
    transcript = _sentence_with_words(["Agent", "Tab", "Pro", "fim"])
    cleaned = sanitize_transcript_text(
        transcript,
        replacements={
            "Agent Tab": "AgentTab",
            "Agent Tab Pro": "AgentTabPro",
        },
    )
    words = [word.word for word in cleaned.sentences[0].words]
    assert words == ["AgentTabPro", "fim"]
    assert cleaned.sentences[0].text == "AgentTabPro fim"


def _reference_locate(
    transcript: EditedTranscript,
    query: str,
) -> list[tuple[int, int, float, float, float]]:
    query_tokens = _match_tokens(query)
    if not query_tokens:
        return []
    stream: list[tuple[str, int, EditedSentence, EditedWord]] = []
    global_index = 0
    for sentence in transcript.sentences:
        for word in sentence.words:
            for token in _match_tokens(word.word):
                stream.append((token, global_index, sentence, word))
            global_index += 1
    width = len(query_tokens)
    joined_query = " ".join(query_tokens)

    def build(start_pos: int, score: float) -> tuple[int, int, float, float, float]:
        first_word = stream[start_pos][3]
        last_word = stream[start_pos + width - 1][3]
        return (
            stream[start_pos][1],
            stream[start_pos + width - 1][1],
            float(first_word.edited_start_sec),
            float(last_word.edited_end_sec),
            round(float(score), 4),
        )

    scored: list[tuple[int, tuple[int, int, float, float, float]]] = []
    for start_pos in range(0, len(stream) - width + 1):
        window = [item[0] for item in stream[start_pos : start_pos + width]]
        if window == query_tokens:
            scored.append((start_pos, build(start_pos, 1.0)))
            continue
        matcher = SequenceMatcher(None, joined_query, " ".join(window))
        if (
            matcher.real_quick_ratio() >= 0.72
            and matcher.quick_ratio() >= 0.72
        ):
            ratio = matcher.ratio()
            if ratio >= 0.72:
                scored.append((start_pos, build(start_pos, ratio)))
    scored.sort(key=lambda item: (-item[1][4], item[0]))
    claimed: list[tuple[int, int]] = []
    matches: list[tuple[int, int, float, float, float]] = []
    for start_pos, match in scored:
        span = (start_pos, start_pos + width)
        if any(span[0] < end and span[1] > start for start, end in claimed):
            continue
        claimed.append(span)
        matches.append(match)
    matches.sort(key=lambda item: (item[2], item[3]))
    return matches[:5]


def test_locate_phrase_fuzzy_matches_reference_matcher() -> None:
    transcript = _sentence_with_words(
        ["tecnologia", "moderna", "video", "audio", "final"]
    )
    query = "tecnologias modernas"
    optimized = locate_phrase(transcript, query)
    expected = _reference_locate(transcript, query)
    assert [
        (
            match.word_start_index,
            match.word_end_index,
            match.start_sec,
            match.end_sec,
            match.score,
        )
        for match in optimized
    ] == expected
