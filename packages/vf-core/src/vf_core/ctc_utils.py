"""Pure CTC alignment helpers shared by aligners (no torch/transformers imports)."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping, Sequence

import numpy as np

_PT_DIGITS = (
    "zero",
    "um",
    "dois",
    "tres",
    "quatro",
    "cinco",
    "seis",
    "sete",
    "oito",
    "nove",
    "dez",
    "onze",
    "doze",
    "treze",
    "quatorze",
    "quinze",
    "dezesseis",
    "dezessete",
    "dezoito",
    "dezenove",
)
_PT_TENS = {
    2: "vinte",
    3: "trinta",
    4: "quarenta",
    5: "cinquenta",
    6: "sessenta",
    7: "setenta",
    8: "oitenta",
    9: "noventa",
}


def fold_text_for_ctc(text: str) -> str:
    """Casefold and strip combining marks for CTC vocabulary matching."""
    normalized = unicodedata.normalize("NFKD", str(text).casefold())
    return "".join(
        character
        for character in normalized
        if not unicodedata.combining(character)
    )


def number_to_pt(value: int) -> str:
    """Spell an integer in Portuguese as used by the CTC prompt text."""
    number = int(value)
    if 0 <= number < len(_PT_DIGITS):
        return _PT_DIGITS[number]
    if 20 <= number < 100:
        tens, remainder = divmod(number, 10)
        prefix = _PT_TENS[tens]
        if remainder == 0:
            return prefix
        return f"{prefix} e {_PT_DIGITS[remainder]}"
    return " ".join(_PT_DIGITS[int(digit)] for digit in str(number))


def normalize_word_for_ctc(text: str) -> str:
    """Keep letters and accents, spelling digits in Portuguese."""
    parts: list[str] = []
    for match in re.finditer(r"\d+|[^\W\d_]+", str(text), re.UNICODE):
        chunk = match.group()
        if chunk.isdigit():
            parts.append(number_to_pt(int(chunk)))
        else:
            parts.append(chunk.casefold())
    return "".join(parts)


def ctc_char_id(
    character: str,
    vocab: Mapping[str, object],
    blank_id: int,
) -> int | None:
    """Resolve a character to a CTC token id, tolerating case/accents."""
    folded = fold_text_for_ctc(character)
    candidates = (
        character,
        character.lower(),
        character.upper(),
        folded,
        folded.upper(),
    )
    seen: set[str] = set()
    for candidate in candidates:
        if not candidate or candidate in seen:
            continue
        seen.add(candidate)
        raw_id = vocab.get(candidate)
        if raw_id is None:
            continue
        try:
            token_id = int(raw_id)
        except (TypeError, ValueError):
            continue
        if token_id != int(blank_id):
            return token_id
    return None


def _viterbi_align_tokens_guarded(
    probs: np.ndarray,
    tokens: list[int],
    blank_id: int,
) -> list[tuple[int, int]]:
    """Fallback path preserving finite checking when log-probs contain +inf."""
    frames, vocab_size = probs.shape
    states = [int(blank_id)]
    for token in tokens:
        states.extend([token, int(blank_id)])
    size = len(states)
    if size > frames:
        return []
    score = np.full((frames, size), -np.inf, dtype=np.float64)
    back = np.full((frames, size), -1, dtype=np.int32)
    if 0 <= blank_id < vocab_size:
        score[0, 0] = probs[0, blank_id]
    if size > 1 and 0 <= tokens[0] < vocab_size:
        score[0, 1] = probs[0, tokens[0]]
    states_arr = np.asarray(states, dtype=np.int64)
    state_indices = np.arange(size, dtype=np.int64)
    skip_mask = np.zeros(size, dtype=bool)
    skip_mask[2:] = states_arr[2:] != states_arr[:-2]
    valid_states = (states_arr >= 0) & (states_arr < vocab_size)
    clipped_states = np.clip(states_arr, 0, vocab_size - 1)
    best = np.empty(size, dtype=np.float64)
    best_index = np.zeros(size, dtype=np.int64)
    step1 = np.empty(size, dtype=np.float64)
    step2 = np.empty(size, dtype=np.float64)
    mask = np.empty(size, dtype=bool)
    invalid = np.empty(size, dtype=bool)
    for frame in range(1, frames):
        previous_scores = score[frame - 1]
        np.copyto(best, previous_scores)
        best_index.fill(0)
        step1[0] = -np.inf
        step1[1:] = previous_scores[:-1]
        np.greater(step1, best, out=mask)
        np.copyto(best, step1, where=mask)
        best_index[mask] = 1
        step2.fill(-np.inf)
        np.copyto(step2[2:], previous_scores[:-2], where=skip_mask[2:])
        np.greater(step2, best, out=mask)
        np.copyto(best, step2, where=mask)
        best_index[mask] = 2
        previous = state_indices - best_index
        np.isfinite(best, out=mask)
        np.logical_and(mask, valid_states, out=mask)
        np.logical_not(mask, out=invalid)
        np.add(best, probs[frame, clipped_states], out=score[frame])
        np.copyto(score[frame], -np.inf, where=invalid)
        np.copyto(back[frame], previous, where=mask)
        np.copyto(back[frame], -1, where=invalid)
    end_state = size - 1
    if size > 1 and score[frames - 1, size - 2] > score[frames - 1, end_state]:
        end_state = size - 2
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
    for token_index in range(len(tokens)):
        token_state = 2 * token_index + 1
        token_frames = np.flatnonzero(path_arr == token_state)
        if token_frames.size == 0:
            return []
        spans.append((int(token_frames[0]), int(token_frames[-1]) + 1))
    return spans


def viterbi_align_tokens(
    log_probs: np.ndarray,
    token_ids: Sequence[int],
    blank_id: int,
) -> list[tuple[int, int]]:
    """Vectorized NumPy Viterbi returning one (start, end_exclusive) per token."""
    probs = np.asarray(log_probs, dtype=np.float64)
    if np.isnan(probs).any():
        return []
    tokens = [int(token) for token in token_ids]
    if probs.ndim != 2 or probs.shape[0] == 0 or not tokens:
        return []
    frames, vocab_size = probs.shape
    if vocab_size <= 0:
        return []
    states = [int(blank_id)]
    for token in tokens:
        states.extend([token, int(blank_id)])
    state_count = len(states)
    if state_count > frames:
        return []
    if np.isposinf(probs).any():
        return _viterbi_align_tokens_guarded(probs, tokens, int(blank_id))

    states_arr = np.asarray(states, dtype=np.int64)
    state_indices = np.arange(state_count, dtype=np.int32)
    skip_mask = np.zeros(state_count, dtype=bool)
    skip_mask[2:] = states_arr[2:] != states_arr[:-2]
    valid_states = (states_arr >= 0) & (states_arr < vocab_size)
    clipped_states = np.clip(states_arr, 0, vocab_size - 1)
    emit = np.where(valid_states[None, :], probs[:, clipped_states], -np.inf)
    back = np.full((frames, state_count), -1, dtype=np.int32)
    back[:] = state_indices

    prev = np.full(state_count, -np.inf, dtype=np.float64)
    prev[0] = emit[0, 0]
    prev[1] = emit[0, 1]
    curr = np.empty(state_count, dtype=np.float64)
    win1 = np.empty(state_count - 1, dtype=bool)
    win2 = np.empty(state_count, dtype=bool)
    cand2 = np.full(state_count, -np.inf, dtype=np.float64)
    idx_step1 = state_indices[:-1]
    idx_m2 = state_indices - 2
    mask2 = skip_mask[2:]
    cand2_tail = cand2[2:]
    prev_h, prev_t, prev2 = prev[:-1], prev[1:], prev[:-2]
    curr_h, curr_t, curr2 = curr[:-1], curr[1:], curr[:-2]
    copyto = np.copyto
    greater = np.greater
    add = np.add
    maximum = np.maximum
    for back_row, emit_row in zip(back[1:], emit[1:], strict=False):
        copyto(curr, prev)
        greater(prev_h, curr_t, out=win1)
        maximum(curr_t, prev_h, out=curr_t)
        copyto(cand2_tail, prev2, where=mask2)
        greater(cand2, curr, out=win2)
        maximum(curr, cand2, out=curr)
        add(curr, emit_row, out=curr)
        copyto(back_row[1:], idx_step1, where=win1)
        copyto(back_row, idx_m2, where=win2)
        prev, curr = curr, prev
        prev_h, curr_h = curr_h, prev_h
        prev_t, curr_t = curr_t, prev_t
        prev2, curr2 = curr2, prev2

    end_state = state_count - 1
    if state_count > 1 and prev[state_count - 2] > prev[end_state]:
        end_state = state_count - 2
    if not np.isfinite(prev[end_state]):
        return []

    token_count = len(tokens)
    span_starts = [-1] * token_count
    span_ends = [-1] * token_count
    current_state = end_state
    last_frame = frames - 1
    if current_state > 0 and (current_state & 1) == 1:
        token_index = current_state // 2
        span_starts[token_index] = last_frame
        span_ends[token_index] = last_frame + 1
    for frame in range(last_frame, 0, -1):
        previous_state = int(back[frame, current_state])
        if previous_state < 0:
            return []
        current_state = previous_state
        if current_state > 0 and (current_state & 1) == 1:
            token_index = current_state // 2
            if span_ends[token_index] < 0:
                span_ends[token_index] = frame
            span_starts[token_index] = frame - 1
    if any(start < 0 for start in span_starts):
        return []
    return list(zip(span_starts, span_ends, strict=False))


def release_cuda_cache() -> None:
    """Best-effort torch.cuda.empty_cache(); safe no-op without torch/CUDA."""
    try:
        import torch
    except (ImportError, OSError):
        return
    cuda = getattr(torch, "cuda", None)
    if cuda is None:
        return
    is_available = getattr(cuda, "is_available", None)
    if callable(is_available):
        try:
            if not bool(is_available()):
                return
        except (RuntimeError, OSError, AttributeError):
            return
    empty_cache = getattr(cuda, "empty_cache", None)
    if callable(empty_cache):
        try:
            empty_cache()
        except (RuntimeError, OSError, AttributeError):
            return


__all__ = [
    "ctc_char_id",
    "fold_text_for_ctc",
    "normalize_word_for_ctc",
    "number_to_pt",
    "release_cuda_cache",
    "viterbi_align_tokens",
]
