"""Selective word-range chunking for karaoke captions."""

from __future__ import annotations

import math
import re
from bisect import bisect_right
from collections.abc import Mapping, Sequence
from typing import Any

from vf_core.contracts import (
    CaptionPosition,
    CaptionSize,
    EditedSentence,
    EditedTranscript,
)
from vf_core.themes import BrandTheme

from .models import CaptionChunk, CaptionRange, CaptionWordTiming
from .presets import (
    CaptionStylePreset,
    apply_size_and_position,
    apply_theme_to_preset,
    resolve_preset,
)

MIN_WORD_SEC = 0.12
MIN_WORD_CS_SEC = 0.01
MAX_LAST_WORD_EXTENSION_SEC = 0.45
CHUNK_TAIL_EPS_SEC = 0.02
RANGE_TAIL_EPS_SEC = 0.35


def _normalise_ranges(
    ranges: Sequence[CaptionRange | dict[str, Any]],
) -> list[CaptionRange]:
    parsed = [
        item if isinstance(item, CaptionRange) else CaptionRange.model_validate(item)
        for item in ranges
    ]
    ordered = sorted(parsed, key=lambda item: item.start_sec)
    for previous, following in zip(ordered, ordered[1:], strict=False):
        if following.start_sec < previous.end_sec:
            raise ValueError("overlapping_caption_ranges")
    return ordered


def _chosen_range(
    midpoint: float,
    ranges: list[CaptionRange],
    range_starts: Sequence[float] | None = None,
) -> CaptionRange | None:
    if range_starts is None:
        for item in ranges:
            if item.start_sec <= midpoint <= item.end_sec:
                return item
        return None
    index = bisect_right(range_starts, midpoint) - 1
    if index < 0:
        return None
    chosen = ranges[index]
    if chosen.start_sec <= midpoint <= chosen.end_sec:
        if (
            index > 0
            and chosen.start_sec == midpoint
            and ranges[index - 1].end_sec >= midpoint
        ):
            return ranges[index - 1]
        return chosen
    return None


def _apply_overrides(
    style: CaptionStylePreset,
    *,
    max_words_per_line: int,
    max_lines: int,
    uppercase: bool | None,
) -> CaptionStylePreset:
    update: dict[str, object] = {}
    if max_words_per_line > 0:
        update["max_words_per_line"] = max_words_per_line
    if max_lines > 0:
        update["max_lines"] = max_lines
    if uppercase is not None:
        update["uppercase"] = uppercase
    return style.model_copy(update=update) if update else style


def _sentence_words(
    sentence: EditedSentence,
) -> list[tuple[str, float, float]]:
    if sentence.words:
        return [
            (
                word.word.strip(),
                word.edited_start_sec,
                word.edited_end_sec,
            )
            for word in sentence.words
            if word.word.strip()
        ]
    text = sentence.text.strip()
    if not text:
        return []
    tokens = text.split()
    total_chars = sum(len(token) for token in tokens) or 1
    start = sentence.edited_start_sec
    end = sentence.edited_end_sec
    duration = max(0.0, end - start)
    result: list[tuple[str, float, float]] = []
    elapsed = 0.0
    for token in tokens:
        share = len(token) / total_chars * duration
        word_start = start + elapsed
        elapsed += share
        result.append((token, word_start, start + elapsed))
    return result


def _merge_hyphen_tokens(
    words: Sequence[tuple[str, float, float]],
) -> list[tuple[str, float, float]]:
    """Merge ASR-split hyphenated tokens, preserving the joined span."""
    merged: list[tuple[str, float, float]] = []
    index = 0
    items = list(words)
    while index < len(items):
        text, start, end = items[index]
        if index + 2 < len(items) and items[index + 1][0] == "-" and items[index + 2][0]:
            merged.append(
                (
                    f"{text}-{items[index + 2][0]}",
                    start,
                    items[index + 2][2],
                )
            )
            index += 3
            continue
        if (
            index + 1 < len(items)
            and items[index + 1][0].startswith("-")
            and len(items[index + 1][0]) > 1
            and items[index + 1][0][1:2].isalpha()
        ):
            merged.append((text + items[index + 1][0], start, items[index + 1][2]))
            index += 2
            continue
        if text.endswith("-") and index + 1 < len(items):
            merged.append((text + items[index + 1][0], start, items[index + 1][2]))
            index += 2
            continue
        merged.append((text, start, end))
        index += 1
    return merged


def _repair_sentence_words(
    sentence: EditedSentence,
    next_sentence_start: float | None,
    edited_duration_sec: float,
    *,
    min_last_word_sec: float = 0.22,
    timing_offset_ms: int = 0,
    max_last_word_extension_sec: float = MAX_LAST_WORD_EXTENSION_SEC,
    alignment_applied: bool = False,
) -> list[tuple[str, float, float]]:
    words = _merge_hyphen_tokens(_sentence_words(sentence))
    if not words:
        return []
    delta = timing_offset_ms / 1000.0
    shifted = [
        (
            text,
            max(0.0, min(start + delta, edited_duration_sec)),
            max(0.0, min(end + delta, edited_duration_sec)),
        )
        for text, start, end in words
    ]
    upper_cap = edited_duration_sec
    if next_sentence_start is not None:
        upper_cap = max(
            0.0,
            min(edited_duration_sec, next_sentence_start - CHUNK_TAIL_EPS_SEC),
        )
    text, last_start, last_end = shifted[-1]
    sentence_end = sentence.edited_end_sec + delta
    if not alignment_applied and sentence_end > last_end:
        extended = min(
            sentence_end,
            last_end + max_last_word_extension_sec,
            upper_cap,
        )
        if extended > last_end:
            last_end = extended
    if last_end - last_start < min_last_word_sec:
        extended = min(last_start + min_last_word_sec, upper_cap)
        if extended > last_end:
            last_end = extended
    if next_sentence_start is not None and (next_sentence_start - last_end >= 0.25):
        stretched_cap = last_start + max(0.38, len(text) * 0.12 + 0.24)
        if last_end > stretched_cap:
            last_end = max(last_start + MIN_WORD_SEC, stretched_cap)
    shifted[-1] = (text, last_start, last_end)

    repaired: list[tuple[str, float, float]] = []
    previous_end = 0.0
    for index, (text, start, end) in enumerate(shifted):
        start = max(start, previous_end)
        start = min(start, edited_duration_sec)
        end = max(end, start + MIN_WORD_SEC)
        if index + 1 < len(shifted):
            next_start = shifted[index + 1][1]
            end = min(end, max(start + MIN_WORD_CS_SEC, next_start))
        end = min(end, edited_duration_sec)
        if end <= start:
            end = min(edited_duration_sec, start + MIN_WORD_CS_SEC)
        repaired.append((text, start, end))
        previous_end = end
    return repaired


def _correction_token(token: str) -> str:
    return token.casefold().strip(".,;:!?()[]{}\"'…")


def _compile_text_corrections(
    corrections: Mapping[str, str] | None,
) -> dict[str, list[tuple[list[str], str]]]:
    compiled: dict[str, list[tuple[list[str], str]]] = {}
    if not corrections:
        return compiled
    for source, replacement in corrections.items():
        source_tokens = [
            normalized
            for normalized in (
                _correction_token(token) for token in source.split()
            )
            if normalized
        ]
        if source_tokens:
            compiled.setdefault(source_tokens[0], []).append(
                (source_tokens, replacement.strip())
            )
    for patterns in compiled.values():
        patterns.sort(key=lambda item: -len(item[0]))
    return compiled


def _apply_compiled_text_corrections(
    words: list[tuple[str, float, float]],
    word_keys: list[str],
    compiled: Mapping[str, Sequence[tuple[list[str], str]]],
) -> list[tuple[str, float, float]]:
    if not compiled:
        return words
    corrected: list[tuple[str, float, float]] = []
    index = 0
    while index < len(words):
        matched = False
        patterns = compiled.get(word_keys[index])
        if patterns:
            for source_tokens, replacement in patterns:
                width = len(source_tokens)
                if index + width > len(words):
                    continue
                if word_keys[index : index + width] != source_tokens:
                    continue
                span_start = words[index][1]
                span_end = words[index + width - 1][2]
                if replacement:
                    replacement_words = replacement.split()
                    share = (span_end - span_start) / len(
                        replacement_words
                    )
                    for position, word_text in enumerate(
                        replacement_words
                    ):
                        corrected.append(
                            (
                                word_text,
                                span_start + position * share,
                                span_start + (position + 1) * share,
                            )
                        )
                index += width
                matched = True
                break
        if not matched:
            corrected.append(words[index])
            index += 1
    return corrected


def _apply_text_corrections(
    words: list[tuple[str, float, float]],
    corrections: Mapping[str, str] | None,
) -> list[tuple[str, float, float]]:
    """Replace ASR phrases case-insensitively, preserving word spans.

    A multi-word source (``"team minis"``) merges into the replacement
    span ``[first.start, last.end]``; a multi-word replacement splits
    that span evenly across its tokens, keeping monotonic timings.
    """
    if not corrections:
        return words
    compiled = _compile_text_corrections(corrections)
    if not compiled:
        return words
    word_keys = [
        _correction_token(text) for text, _start, _end in words
    ]
    return _apply_compiled_text_corrections(
        words,
        word_keys,
        compiled,
    )


def _selected_words(
    transcript: EditedTranscript,
    ranges: list[CaptionRange],
    *,
    preset: str,
    width: int,
    height: int,
    max_words_per_line: int,
    max_lines: int,
    uppercase: bool | None,
    min_last_word_sec: float,
    timing_offset_ms: int,
    max_sentence_tail_expand_sec: float = MAX_LAST_WORD_EXTENSION_SEC,
    text_corrections: Mapping[str, str] | None = None,
    alignment_applied: bool = False,
    theme: BrandTheme | None = None,
    caption_size: CaptionSize | None = None,
    caption_position: CaptionPosition | None = None,
) -> list[tuple[str, float, float, CaptionStylePreset, CaptionSize, CaptionPosition]]:
    selected: list[
        tuple[
            str,
            float,
            float,
            CaptionStylePreset,
            CaptionSize,
            CaptionPosition,
        ]
    ] = []
    ordered_sentences = sorted(
        transcript.sentences,
        key=lambda sentence: sentence.edited_start_sec,
    )
    range_starts = [item.start_sec for item in ranges]
    compiled_corrections = _compile_text_corrections(text_corrections)
    style_cache: dict[
        tuple[str, CaptionSize, CaptionPosition],
        CaptionStylePreset,
    ] = {}
    for index, sentence in enumerate(ordered_sentences):
        next_sentence_start = (
            ordered_sentences[index + 1].edited_start_sec
            if index + 1 < len(ordered_sentences)
            else None
        )
        repaired = _repair_sentence_words(
            sentence,
            next_sentence_start,
            transcript.edited_duration_sec,
            min_last_word_sec=min_last_word_sec,
            timing_offset_ms=timing_offset_ms,
            max_last_word_extension_sec=max_sentence_tail_expand_sec,
            alignment_applied=alignment_applied,
        )
        if compiled_corrections:
            word_keys = [
                _correction_token(text) for text, _start, _end in repaired
            ]
            repaired = _apply_compiled_text_corrections(
                repaired,
                word_keys,
                compiled_corrections,
            )
        for text, start, end in repaired:
            midpoint = (start + end) / 2.0
            chosen = _chosen_range(midpoint, ranges, range_starts)
            if chosen is None:
                continue
            preset_key = chosen.preset or preset
            effective_size: CaptionSize = chosen.caption_size or caption_size or "pequena"
            effective_position: CaptionPosition = (
                chosen.caption_position or caption_position or "bottom"
            )
            style_key = (
                preset_key,
                effective_size,
                effective_position,
            )
            overridden = style_cache.get(style_key)
            if overridden is None:
                style = resolve_preset(
                    preset_key,
                    width,
                    height,
                )
                sized = apply_size_and_position(
                    style,
                    size=effective_size,
                    position=effective_position,
                )
                overridden = _apply_overrides(
                    sized,
                    max_words_per_line=max_words_per_line,
                    max_lines=max_lines,
                    uppercase=uppercase,
                )
                if theme is not None:
                    overridden = apply_theme_to_preset(
                        overridden,
                        theme,
                    )
                style_cache[style_key] = overridden
            selected.append(
                (
                    text,
                    start,
                    end,
                    overridden,
                    effective_size,
                    effective_position,
                )
            )
    selected.sort(key=lambda item: item[1])
    return selected


def _normalise_words(
    selected: list[
        tuple[
            str,
            float,
            float,
            CaptionStylePreset,
            CaptionSize,
            CaptionPosition,
        ]
    ],
) -> list[tuple[str, float, float, CaptionStylePreset, CaptionSize, CaptionPosition]]:
    normalised: list[
        tuple[
            str,
            float,
            float,
            CaptionStylePreset,
            CaptionSize,
            CaptionPosition,
        ]
    ] = []
    previous_end = 0.0
    for index, (text, start, end, style, size, position) in enumerate(selected):
        start = max(start, previous_end)
        end = max(end, start + MIN_WORD_SEC)
        if index + 1 < len(selected):
            next_start = selected[index + 1][1]
            end = min(end, max(start + MIN_WORD_CS_SEC, next_start))
        if end <= start:
            end = start + MIN_WORD_CS_SEC
        normalised.append((text, start, end, style, size, position))
        previous_end = end
    return normalised


def _new_chunk(
    words: list[CaptionWordTiming],
    style: CaptionStylePreset,
    caption_size: CaptionSize,
    caption_position: CaptionPosition,
) -> CaptionChunk:
    return CaptionChunk(
        words=words,
        start_sec=words[0].start_sec,
        end_sec=words[-1].end_sec,
        preset=style,
        caption_size=caption_size,
        caption_position=caption_position,
    )


def _active_tail_range(
    chunk: CaptionChunk,
    ranges: list[CaptionRange],
) -> CaptionRange | None:
    for item in ranges:
        if item.start_sec <= chunk.start_sec <= item.end_sec:
            return item
    for item in ranges:
        if chunk.start_sec < item.end_sec and chunk.end_sec > item.start_sec:
            return item
    return None


def _apply_chunk_tail_linger(
    chunks: list[CaptionChunk],
    *,
    edited_duration_sec: float,
    ranges: list[CaptionRange] | None,
    tail_linger_sec: float = 0.22,
) -> tuple[bool, str]:
    """Extend chunk tails; return ``(clamped, reason)`` when limited."""
    if tail_linger_sec <= 0 or not chunks:
        return False, ""
    clamped = False
    clamp_reason = ""
    for index, chunk in enumerate(chunks):
        next_limit = (
            chunks[index + 1].start_sec - CHUNK_TAIL_EPS_SEC
            if index + 1 < len(chunks)
            else edited_duration_sec
        )
        limit = min(next_limit, edited_duration_sec)
        if ranges:
            active = _active_tail_range(chunk, ranges)
            if active is not None:
                limit = min(limit, active.end_sec + RANGE_TAIL_EPS_SEC)
        desired = chunk.end_sec + tail_linger_sec
        target = min(limit, desired)
        if target < desired and not clamped:
            clamped = True
            if (
                ranges
                and active is not None
                and limit == active.end_sec + RANGE_TAIL_EPS_SEC
                and limit < next_limit
            ):
                clamp_reason = "range_end"
            elif limit >= edited_duration_sec:
                clamp_reason = "edited_duration"
            else:
                clamp_reason = "next_chunk_gap"
        if target > chunk.end_sec:
            chunk.end_sec = target
            if chunk.words:
                chunk.words[-1].end_sec = target
    return clamped, clamp_reason


def _apply_last_word_ceiling(chunks: list[CaptionChunk]) -> None:
    """Cap word durations at the physical anti-stuck ceiling.

    Applies to every word followed by silence (>= 0.40 s gap) or
    ending a chunk: ``max(0.45, min(1.25, len*0.11 + 0.22))`` s.
    Also guarantees ``chunk.end_sec <= last_word.end_sec + 0.12``.
    """
    for chunk in chunks:
        if not chunk.words:
            continue
        for index, word in enumerate(chunk.words):
            is_last = index == len(chunk.words) - 1
            gap_after = chunk.words[index + 1].start_sec - word.end_sec if not is_last else 0.40
            if not is_last and gap_after < 0.40:
                continue
            cap = max(
                0.45,
                min(1.25, len(word.text) * 0.11 + 0.22),
            )
            if word.end_sec - word.start_sec > cap:
                word.end_sec = round(word.start_sec + cap, 6)
        last = chunk.words[-1]
        if chunk.end_sec > last.end_sec + 0.12:
            chunk.end_sec = round(last.end_sec + 0.12, 6)


_PUNCT_ONLY = {",", ".", ";", ":", "!", "?"}


def _capitalize_first_token(text: str) -> str:
    """Capitalize a lowercase first token, preserving brands.

    Tokens with digits (``n8n``) or a camelCase second character
    (``iPhone``) and all-caps acronyms are left untouched.
    """
    if not text or not text[0].islower():
        return text
    if len(text) > 1 and text[1].isupper():
        return text
    if any(character.isdigit() for character in text):
        return text
    return text[0].upper() + text[1:]


def _hygiene_chunk(chunk: CaptionChunk) -> CaptionChunk:
    """Collapse spaces, glue loose punctuation, capitalize start."""
    new_words: list[CaptionWordTiming] = []
    for word in chunk.words:
        cleaned = " ".join(word.text.split())
        cleaned = re.sub(r"\s+([,.;:!?])", r"\1", cleaned)
        if not cleaned:
            continue
        if cleaned in _PUNCT_ONLY and new_words:
            previous = new_words[-1]
            new_words[-1] = previous.model_copy(
                update={
                    "text": previous.text + cleaned,
                    "end_sec": max(previous.end_sec, word.end_sec),
                }
            )
            continue
        new_words.append(word.model_copy(update={"text": cleaned}))
    if not new_words:
        return chunk
    first = new_words[0]
    new_words[0] = first.model_copy(
        update={"text": _capitalize_first_token(first.text)}
    )
    return chunk.model_copy(update={"words": new_words})


_ORPHAN_MAX_VISIBLE_CHARS = 2
_ORPHAN_STRIP_CHARS = ".,;:!?…\"'()[]{}"


def _visible_word_chars(text: str) -> int:
    return len(text.strip().strip(_ORPHAN_STRIP_CHARS))


def _line_is_orphan(
    indices: Sequence[int],
    words: Sequence[CaptionWordTiming],
) -> bool:
    if not indices:
        return False
    visible = sum(_visible_word_chars(words[index].text) for index in indices)
    return 0 < visible <= _ORPHAN_MAX_VISIBLE_CHARS


def _line_fits(
    indices: Sequence[int],
    words: Sequence[CaptionWordTiming],
    max_chars: int,
) -> bool:
    if not indices:
        return False
    length = sum(len(words[index].text) for index in indices) + len(indices) - 1
    return length <= max_chars


def _rebalance_orphan_lines(chunk: CaptionChunk) -> CaptionChunk:
    """Rebalance short isolated lines with the adjacent line when it fits."""
    groups: dict[int, list[int]] = {}
    for index, word in enumerate(chunk.words):
        groups.setdefault(word.line_index, []).append(index)
    lines = [groups[key] for key in sorted(groups)]
    if len(lines) <= 1 or not chunk.words:
        return chunk
    max_chars = max(1, int(chunk.preset.max_chars_per_line))
    words = chunk.words
    for _ in range(len(words) + 2):
        changed = False
        for line_index in range(len(lines) - 1, -1, -1):
            if line_index >= len(lines):
                continue
            current = lines[line_index]
            if not _line_is_orphan(current, words):
                continue
            if line_index > 0:
                previous = lines[line_index - 1]
                if len(previous) > 1:
                    moved = previous[-1]
                    new_previous = previous[:-1]
                    new_current = [moved, *current]
                    if _line_fits(new_previous, words, max_chars) and _line_fits(
                        new_current, words, max_chars
                    ):
                        lines[line_index - 1] = new_previous
                        lines[line_index] = new_current
                        changed = True
                        break
                merged = [*previous, *current]
                if _line_fits(merged, words, max_chars):
                    lines[line_index - 1] = merged
                    del lines[line_index]
                    changed = True
                    break
            elif line_index + 1 < len(lines):
                following = lines[line_index + 1]
                if len(following) > 1:
                    moved = following[0]
                    new_current = [*current, moved]
                    new_following = following[1:]
                    if _line_fits(new_current, words, max_chars) and _line_fits(
                        new_following, words, max_chars
                    ):
                        lines[line_index] = new_current
                        lines[line_index + 1] = new_following
                        changed = True
                        break
                merged = [*current, *following]
                if _line_fits(merged, words, max_chars):
                    lines[line_index] = merged
                    del lines[line_index + 1]
                    changed = True
                    break
        if not changed:
            break
    line_of_word: dict[int, int] = {}
    for new_line_index, indices in enumerate(lines):
        for word_index in indices:
            line_of_word[word_index] = new_line_index
    if all(
        word.line_index == line_of_word[index]
        for index, word in enumerate(chunk.words)
    ):
        return chunk
    return chunk.model_copy(
        update={
            "words": [
                word.model_copy(update={"line_index": line_of_word[index]})
                for index, word in enumerate(chunk.words)
            ]
        }
    )


def build_caption_chunks(
    transcript: EditedTranscript,
    ranges: Sequence[CaptionRange | dict[str, Any]] = (),
    *,
    preset: str = "auto",
    width: int | None = None,
    height: int | None = None,
    max_words_per_line: int = 0,
    max_lines: int = 0,
    uppercase: bool | None = None,
    tail_linger_sec: float = 0.22,
    min_last_word_sec: float = 0.22,
    timing_offset_ms: int = 0,
    max_sentence_tail_expand_sec: float = MAX_LAST_WORD_EXTENSION_SEC,
    text_corrections: Mapping[str, str] | None = None,
    alignment_applied: bool = False,
    warnings_out: list[str] | None = None,
    tail_linger_note_out: list[str] | None = None,
    theme: BrandTheme | None = None,
    smart_hygiene: bool = False,
    caption_size: CaptionSize | None = None,
    caption_position: CaptionPosition | None = None,
) -> list[CaptionChunk]:
    """Filter transcript words by ranges and group them into caption chunks."""
    if (
        not math.isfinite(float(tail_linger_sec))
        or tail_linger_sec < 0.0
        or not math.isfinite(float(min_last_word_sec))
        or min_last_word_sec < 0.0
        or not math.isfinite(float(max_sentence_tail_expand_sec))
        or max_sentence_tail_expand_sec < 0.0
        or not math.isfinite(float(max_words_per_line))
        or max_words_per_line < 0
        or not math.isfinite(float(max_lines))
        or max_lines < 0
    ):
        raise ValueError("invalid_chunker_params")
    project_width = width or transcript.width
    project_height = height or transcript.height
    explicit_ranges = bool(ranges)
    parsed_ranges = _normalise_ranges(ranges)
    if not parsed_ranges:
        parsed_ranges = [
            CaptionRange(
                start_sec=0.0,
                end_sec=max(0.01, transcript.edited_duration_sec),
            )
        ]
    selected = _selected_words(
        transcript,
        parsed_ranges,
        preset=preset,
        width=project_width,
        height=project_height,
        max_words_per_line=max_words_per_line,
        max_lines=max_lines,
        uppercase=uppercase,
        min_last_word_sec=min_last_word_sec,
        timing_offset_ms=timing_offset_ms,
        max_sentence_tail_expand_sec=max_sentence_tail_expand_sec,
        text_corrections=text_corrections,
        alignment_applied=alignment_applied,
        theme=theme,
        caption_size=caption_size,
        caption_position=caption_position,
    )
    requested_tail_linger_sec = float(tail_linger_sec)
    effective_tail_linger_sec = min(requested_tail_linger_sec, 0.25)
    normalised = _normalise_words(selected)
    if not normalised:
        return []

    chunks: list[CaptionChunk] = []
    current_words: list[CaptionWordTiming] = []
    current_style: CaptionStylePreset | None = None
    current_size: CaptionSize = "pequena"
    current_position: CaptionPosition = "bottom"
    line_index = 0
    line_words = 0
    line_chars = 0

    def flush() -> None:
        nonlocal current_words, current_style, line_index
        nonlocal line_words, line_chars
        if current_words and current_style is not None:
            chunks.append(
                _new_chunk(
                    current_words,
                    current_style,
                    current_size,
                    current_position,
                )
            )
        current_words = []
        current_style = None
        line_index = 0
        line_words = 0
        line_chars = 0

    for text, start, end, style, size, position in normalised:
        if current_style is not None and style != current_style:
            flush()
        if current_words and start - current_words[-1].end_sec >= 0.40:
            flush()
        current_style = style
        current_size = size
        current_position = position
        separator = 1 if line_words > 0 else 0
        line_too_long = (
            line_words > 0 and line_chars + separator + len(text) > style.max_chars_per_line
        )
        if line_words >= style.max_words_per_line or line_too_long:
            if line_index + 1 >= style.max_lines:
                flush()
                current_style = style
            else:
                line_index += 1
                line_words = 0
                line_chars = 0
        current_words.append(
            CaptionWordTiming(
                text=text,
                start_sec=round(start, 6),
                end_sec=round(end, 6),
                line_index=line_index,
            )
        )
        line_words += 1
        line_chars += len(text) + (1 if line_words > 1 else 0)
    flush()
    covers_all = (
        len(parsed_ranges) == 1
        and parsed_ranges[0].start_sec <= 0.0
        and parsed_ranges[0].end_sec >= transcript.edited_duration_sec - 1e-6
    )
    gap_clamped, gap_reason = _apply_chunk_tail_linger(
        chunks,
        edited_duration_sec=transcript.edited_duration_sec,
        ranges=(parsed_ranges if explicit_ranges and not covers_all else None),
        tail_linger_sec=effective_tail_linger_sec,
    )
    _apply_last_word_ceiling(chunks)
    if smart_hygiene:
        chunks = [_hygiene_chunk(chunk) for chunk in chunks]
    chunks = [_rebalance_orphan_lines(chunk) for chunk in chunks]
    capped_by_max = effective_tail_linger_sec < requested_tail_linger_sec
    if gap_clamped or capped_by_max:
        if warnings_out is not None and ("tail_linger_clamped" not in warnings_out):
            warnings_out.append("tail_linger_clamped")
        if tail_linger_note_out is not None:
            reason = "max_0.25" if capped_by_max and not gap_clamped else gap_reason
            tail_linger_note_out.append(
                f"tail_linger_clamped: requested "
                f"{requested_tail_linger_sec:.2f}s, effective "
                f"{effective_tail_linger_sec:.2f}s ({reason})"
            )
    return chunks
