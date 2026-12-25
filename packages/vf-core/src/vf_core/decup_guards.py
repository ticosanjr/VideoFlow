"""Shared deterministic decup guards for vf-cut and vf-decup.

The guards are deliberately duck-typed so both decup engines can share the
same post-processing behavior without importing each other's models.
"""

from __future__ import annotations

import copy
import math
import re
import unicodedata
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

SAMPLE_RATE = 48000
DEFAULT_MAX_SILENCE_MS = 550
DEFAULT_WORD_PAD_MS = 50
SOURCE_WORD_GUARD_MS = 40
MIN_SUBCLIP_MS = 250
DEFAULT_MIN_TOKEN_LEN = 3
UNIQUE_WORD_COVERAGE_THRESHOLD = 0.80
UNIQUE_WORD_WINDOW_SEC = 45.0
FRAGMENT_NEXT_KEPT_WINDOW_SEC = 15.0
FRAGMENT_COVERAGE_THRESHOLD = 0.65
FRAGMENT_MAX_SUBSTANTIVE_TOKENS = 2
_PREFIX_MATCH_MIN_TOKEN_LEN = 4
_TRUNCATED_SUFFIXES = ("...", "…")
_ABORTED_FLAGS = frozenset({"ABORTED", "RETAKE_CANDIDATE"})
_UNIQUE_WORD_FLAG_KIND = "unique_word_recall_guard"

_WORD_RE = re.compile(r"[^\W_]+", flags=re.UNICODE)

_STOPWORDS = frozenset(
    {
        "a",
        "as",
        "o",
        "os",
        "um",
        "uma",
        "uns",
        "umas",
        "de",
        "do",
        "da",
        "dos",
        "das",
        "e",
        "que",
        "em",
        "no",
        "na",
        "nos",
        "nas",
        "para",
        "pra",
        "pro",
        "por",
        "pelo",
        "pela",
        "pelos",
        "pelas",
        "com",
        "se",
        "ao",
        "aos",
        "eu",
        "voce",
        "voces",
        "ele",
        "ela",
        "eles",
        "elas",
        "isso",
        "isto",
        "esse",
        "essa",
        "este",
        "esta",
        "estes",
        "estas",
        "gente",
        "acho",
        "tem",
        "ter",
        "foi",
        "sao",
        "ser",
        "estar",
        "mais",
        "menos",
        "muito",
        "muita",
        "muitos",
        "muitas",
        "nao",
        "sim",
        "mas",
        "ou",
        "como",
        "quando",
        "onde",
        "porque",
        "entao",
        "tipo",
        "ai",
        "ne",
        "ta",
        "nem",
        "nunca",
        "sempre",
        "agora",
        "aqui",
        "ali",
        "la",
        "ja",
        "so",
        "tambem",
        "vai",
        "vao",
        "ate",
        "apos",
        "antes",
        "depois",
        "entre",
        "sobre",
        "sem",
        "seu",
        "sua",
        "seus",
        "suas",
        "meu",
        "minha",
        "meus",
        "minhas",
        "num",
        "numa",
        "dum",
        "duma",
    }
)
_VOCAL_NOISE_TOKENS = frozenset(
    {
        "ahem",
        "aham",
        "uhum",
        "hum",
        "hmm",
        "cof",
        "tosse",
        "ehem",
        "hem",
        "shh",
        "eh",
        "ahn",
    }
)


@dataclass(frozen=True, slots=True)
class _Envelope:
    values: np.ndarray
    hop_samples: int
    threshold_db: float
    silent_mask: np.ndarray
    has_active_audio: bool


@dataclass(frozen=True, slots=True)
class UniqueWordRecallResult:
    """Outcome of :func:`guard_unique_word_recall`."""

    kept_clips: list[Any]
    dropped_clips: list[Any]
    reverted_clips: list[Any]
    reverted_clip_ids: list[Any]
    review_flags: list[dict[str, Any]]

    @property
    def allowed_drops(self) -> list[Any]:
        return self.dropped_clips

    @property
    def blocked_drops(self) -> list[Any]:
        return self.reverted_clips

    @property
    def blocked_clip_ids(self) -> list[Any]:
        return self.reverted_clip_ids

    @property
    def kept(self) -> list[Any]:
        return self.kept_clips

    @property
    def dropped(self) -> list[Any]:
        return self.dropped_clips

    @property
    def reverted(self) -> list[Any]:
        return self.reverted_clips

    @property
    def flags(self) -> list[dict[str, Any]]:
        return self.review_flags

    def __iter__(self):
        yield self.kept_clips
        yield self.dropped_clips
        yield self.review_flags

    def __getitem__(self, index: int) -> Any:
        return (self.kept_clips, self.dropped_clips, self.review_flags)[index]


def _field(source: Any, name: str, default: Any = None) -> Any:
    if isinstance(source, Mapping):
        return source.get(name, default)
    return getattr(source, name, default)


def _first_field(source: Any, names: Sequence[str], default: Any = None) -> Any:
    for name in names:
        if isinstance(source, Mapping):
            if name in source and source[name] is not None:
                return source[name]
            continue
        if hasattr(source, name):
            value = getattr(source, name)
            if value is not None:
                return value
    return default


def _has_field(source: Any, name: str) -> bool:
    if isinstance(source, Mapping):
        return name in source
    return hasattr(source, name)


def _as_int(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if not math.isfinite(float(value)):
        return None
    return int(round(value))


def _seconds_to_samples(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if not math.isfinite(float(value)):
        return None
    return int(round(float(value) * SAMPLE_RATE))


def _clip_bounds(clip: Any) -> tuple[int, int] | None:
    start = _as_int(_field(clip, "start_sample"))
    end = _as_int(_field(clip, "end_sample"))
    if start is not None and end is not None:
        return (start, end) if end > start >= 0 else None
    start = _as_int(_field(clip, "audio_source_in_sample"))
    end = _as_int(_field(clip, "audio_source_out_sample"))
    if start is not None and end is not None:
        return (start, end) if end > start >= 0 else None
    start = _as_int(_field(clip, "acoustic_start_sample"))
    end = _as_int(_field(clip, "acoustic_end_sample"))
    if start is not None and end is not None:
        return (start, end) if end > start >= 0 else None
    start = _seconds_to_samples(_field(clip, "start_sec"))
    end = _seconds_to_samples(_field(clip, "end_sec"))
    if start is not None and end is not None:
        return (start, end) if end > start >= 0 else None
    raw_start = _field(clip, "start")
    raw_end = _field(clip, "end")
    if (
        isinstance(raw_start, (int, float))
        and not isinstance(raw_start, bool)
        and isinstance(raw_end, (int, float))
        and not isinstance(raw_end, bool)
    ):
        looks_like_seconds = (
            isinstance(raw_start, float)
            or isinstance(raw_end, float)
            or max(float(raw_start), float(raw_end)) <= 1000.0
        )
        if looks_like_seconds:
            start = _seconds_to_samples(raw_start)
            end = _seconds_to_samples(raw_end)
        else:
            start = _as_int(raw_start)
            end = _as_int(raw_end)
        if start is not None and end is not None:
            return (start, end) if end > start >= 0 else None
    return None


def _word_bounds(word: Any) -> tuple[int, int] | None:
    for start_key, end_key in (
        ("acoustic_start_sample", "acoustic_end_sample"),
        ("start_sample", "end_sample"),
        ("phonetic_start_sample", "phonetic_end_sample"),
    ):
        start = _as_int(_field(word, start_key))
        end = _as_int(_field(word, end_key))
        if start is not None and end is not None and end > start >= 0:
            return start, end
    for start_key, end_key in (("start_sec", "end_sec"),):
        start = _seconds_to_samples(_field(word, start_key))
        end = _seconds_to_samples(_field(word, end_key))
        if start is not None and end is not None and end > start >= 0:
            return start, end
    start_raw = _field(word, "start")
    end_raw = _field(word, "end")
    if (
        isinstance(start_raw, (int, float))
        and not isinstance(start_raw, bool)
        and isinstance(end_raw, (int, float))
        and not isinstance(end_raw, bool)
    ):
        is_seconds = (
            isinstance(start_raw, float)
            or isinstance(end_raw, float)
            or max(float(start_raw), float(end_raw)) <= 1000.0
        )
        if is_seconds:
            start = _seconds_to_samples(start_raw)
            end = _seconds_to_samples(end_raw)
        else:
            start = _as_int(start_raw)
            end = _as_int(end_raw)
        if start is not None and end is not None and end > start >= 0:
            return start, end
    return None


def _clip_word_spans(
    clip: Any,
    start: int,
    end: int,
    global_word_spans: Sequence[tuple[int, int]],
) -> list[tuple[int, int]]:
    explicit = _field(clip, "words")
    spans: list[tuple[int, int]] = []
    if isinstance(explicit, Sequence) and not isinstance(explicit, (str, bytes)):
        for word in explicit:
            bounds = _word_bounds(word)
            if bounds is None:
                continue
            word_start, word_end = bounds
            if word_end > start and word_start < end:
                spans.append((word_start, word_end))
    if spans:
        return spans
    spans.extend(
        (word_start, word_end)
        for word_start, word_end in global_word_spans
        if word_end > start and word_start < end
    )
    if spans:
        return spans
    first = _as_int(_field(clip, "first_word_start_sample"))
    last = _as_int(_field(clip, "last_word_end_sample"))
    if first is not None and last is not None and last > first:
        clipped_start = max(start, min(first, end))
        clipped_end = min(end, max(last, clipped_start + 1))
        if clipped_end > clipped_start:
            spans.append((clipped_start, clipped_end))
    return spans


def _merge_intervals(
    intervals: Sequence[tuple[int, int]],
) -> list[tuple[int, int]]:
    cleaned = sorted(
        (int(start), int(end))
        for start, end in intervals
        if int(end) > int(start)
    )
    merged: list[tuple[int, int]] = []
    for start, end in cleaned:
        if not merged or start > merged[-1][1]:
            merged.append((start, end))
            continue
        previous_start, previous_end = merged[-1]
        merged[-1] = (previous_start, max(previous_end, end))
    return merged


def _subtract_intervals(
    start: int,
    end: int,
    cuts: Sequence[tuple[int, int]],
) -> list[tuple[int, int]]:
    pieces: list[tuple[int, int]] = [(start, end)]
    for cut_start, cut_end in _merge_intervals(cuts):
        if cut_end <= start or cut_start >= end:
            continue
        updated: list[tuple[int, int]] = []
        for piece_start, piece_end in pieces:
            if cut_end <= piece_start or cut_start >= piece_end:
                updated.append((piece_start, piece_end))
                continue
            if piece_start < cut_start:
                updated.append((piece_start, min(piece_end, cut_start)))
            if cut_end < piece_end:
                updated.append((max(piece_start, cut_end), piece_end))
        pieces = updated
    return [(a, b) for a, b in pieces if b > a]


def _envelope_values(audio_envelope: Any) -> tuple[np.ndarray, int, float | None]:
    if audio_envelope is None:
        return np.empty(0, dtype=np.float64), 480, None
    raw_values = _field(audio_envelope, "rms_db_10ms")
    if raw_values is None and not isinstance(audio_envelope, Mapping):
        raw_values = audio_envelope
    if isinstance(raw_values, np.ndarray):
        values = raw_values.astype(np.float64, copy=False).ravel()
    elif isinstance(raw_values, (list, tuple)):
        values = np.asarray(raw_values, dtype=np.float64).ravel()
    else:
        return np.empty(0, dtype=np.float64), 480, None
    if values.size == 0:
        return values, 480, None
    hop_ms_raw = _field(audio_envelope, "hop_ms", 10)
    hop_ms = max(1, int(hop_ms_raw)) if isinstance(hop_ms_raw, (int, float)) else 10
    hop_samples = max(1, int(round(SAMPLE_RATE * hop_ms / 1000.0)))
    noise_floor_raw = _field(audio_envelope, "noise_floor_db")
    noise_floor: float | None = None
    if isinstance(noise_floor_raw, (int, float)) and not isinstance(noise_floor_raw, bool):
        if math.isfinite(float(noise_floor_raw)):
            noise_floor = float(noise_floor_raw)
    return values, hop_samples, noise_floor


def _estimate_noise_floor(values: np.ndarray) -> float:
    finite = values[np.isfinite(values)]
    valid = finite[finite > -75.0]
    if valid.size == 0:
        return -65.0
    percentile = float(np.percentile(valid, 8))
    return max(-65.0, min(percentile, -45.0))


def _build_envelope(audio_envelope: Any) -> _Envelope | None:
    values, hop_samples, noise_floor = _envelope_values(audio_envelope)
    if values.size == 0 or not bool(np.any(np.isfinite(values))):
        return None
    noise = noise_floor if noise_floor is not None else _estimate_noise_floor(values)
    adaptive = max(-55.0, min(-35.0, noise + 6.0))
    threshold = max(-42.0, adaptive)
    silent_mask = np.isfinite(values) & (values <= threshold)
    has_active = bool(np.any(np.isfinite(values) & (values > threshold)))
    return _Envelope(
        values=values,
        hop_samples=hop_samples,
        threshold_db=threshold,
        silent_mask=silent_mask,
        has_active_audio=has_active,
    )


def _silent_runs(
    mask: np.ndarray,
    hop_samples: int,
    start: int,
    end: int,
) -> list[tuple[int, int]]:
    if end <= start or mask.size == 0:
        return []
    start_bin = max(0, start // hop_samples)
    end_bin = min(
        int(mask.size),
        max(start_bin + 1, (end + hop_samples - 1) // hop_samples),
    )
    if start_bin >= end_bin:
        return []
    runs: list[tuple[int, int]] = []
    run_start: int | None = None
    for bin_index in range(start_bin, end_bin):
        if bool(mask[bin_index]):
            if run_start is None:
                run_start = bin_index
            continue
        if run_start is not None:
            runs.append((run_start, bin_index))
            run_start = None
    if run_start is not None:
        runs.append((run_start, end_bin))
    clipped: list[tuple[int, int]] = []
    for first_bin, last_bin in runs:
        run_start_sample = max(start, first_bin * hop_samples)
        run_end_sample = min(end, last_bin * hop_samples)
        if run_end_sample > run_start_sample:
            clipped.append((run_start_sample, run_end_sample))
    return clipped


def _word_gap_intervals(
    words: Sequence[tuple[int, int]],
    start: int,
    end: int,
    max_silence_samples: int,
) -> list[tuple[int, int]]:
    if not words:
        return []
    clipped = sorted(
        (
            max(start, word_start),
            min(end, word_end),
        )
        for word_start, word_end in words
        if word_end > start and word_start < end
    )
    if not clipped:
        return []
    gaps: list[tuple[int, int]] = []
    if clipped[0][0] > start:
        gap = (start, clipped[0][0])
        if gap[1] - gap[0] > max_silence_samples:
            gaps.append(gap)
    for previous, following in zip(clipped, clipped[1:], strict=False):
        if following[0] > previous[1]:
            gap = (previous[1], following[0])
            if gap[1] - gap[0] > max_silence_samples:
                gaps.append(gap)
    if end > clipped[-1][1]:
        gap = (clipped[-1][1], end)
        if gap[1] - gap[0] > max_silence_samples:
            gaps.append(gap)
    return gaps


def _protected_intervals(
    words: Sequence[tuple[int, int]],
    start: int,
    end: int,
    pad_samples: int,
) -> list[tuple[int, int]]:
    intervals = [
        (
            max(start, word_start - pad_samples),
            min(end, word_end + pad_samples),
        )
        for word_start, word_end in words
        if word_end > start and word_start < end
    ]
    return _merge_intervals(intervals)


def _unprotected_cut_zones(
    silence_intervals: Sequence[tuple[int, int]],
    protected: Sequence[tuple[int, int]],
) -> list[tuple[int, int]]:
    zones: list[tuple[int, int]] = []
    for run_start, run_end in silence_intervals:
        for cut_start, cut_end in _subtract_intervals(
            run_start,
            run_end,
            protected,
        ):
            zones.append((cut_start, cut_end))
    return _merge_intervals(zones)


def _overlapping_words(
    words: Sequence[tuple[int, int]],
    start: int,
    end: int,
) -> list[tuple[int, int]]:
    return [
        (word_start, word_end)
        for word_start, word_end in words
        if word_end > start and word_start < end
    ]


def _filter_words(
    clip: Any,
    new_start: int,
    new_end: int,
) -> Any | None:
    explicit = _field(clip, "words")
    if not isinstance(explicit, Sequence) or isinstance(explicit, (str, bytes)):
        return None
    kept: list[Any] = []
    touched = False
    for word in explicit:
        bounds = _word_bounds(word)
        if bounds is None:
            kept.append(word)
            continue
        word_start, word_end = bounds
        if word_end > new_start and word_start < new_end:
            kept.append(word)
        else:
            touched = True
    if not touched:
        return None
    return kept


def _copy_clip_with_bounds(
    clip: Any,
    new_start: int,
    new_end: int,
    *,
    old_start: int,
    old_end: int,
    min_cut_fade: int,
) -> Any:
    if new_end <= new_start:
        new_end = new_start + 1
    updates: dict[str, Any] = {}
    if _has_field(clip, "start_sample") or _has_field(clip, "end_sample"):
        updates["start_sample"] = int(new_start)
        updates["end_sample"] = int(new_end)
    if _has_field(clip, "audio_source_in_sample") or _has_field(
        clip,
        "audio_source_out_sample",
    ):
        updates["audio_source_in_sample"] = int(new_start)
        updates["audio_source_out_sample"] = int(new_end)
    if _has_field(clip, "source_in_frame") and _has_field(clip, "source_out_frame"):
        old_frame_in = int(_field(clip, "source_in_frame"))
        old_frame_out = int(_field(clip, "source_out_frame"))
        audio_span = max(1, old_end - old_start)
        frame_span = max(1, old_frame_out - old_frame_in)
        if new_start <= old_start:
            frame_in = old_frame_in
        else:
            frame_in = old_frame_in + int(
                round((new_start - old_start) * frame_span / audio_span)
            )
            frame_in = max(old_frame_in, min(frame_in, old_frame_out - 1))
        if new_end >= old_end:
            frame_out = old_frame_out
        else:
            frame_out = old_frame_in + int(
                round((new_end - old_start) * frame_span / audio_span)
            )
            frame_out = min(old_frame_out, max(frame_out, old_frame_in + 1))
        if frame_out <= frame_in:
            frame_out = min(old_frame_out, frame_in + 1)
            if frame_out <= frame_in:
                frame_in = max(old_frame_in, frame_out - 1)
        updates["source_in_frame"] = frame_in
        updates["source_out_frame"] = frame_out
    for field_name in ("first_word_start_sample", "last_word_end_sample"):
        if not _has_field(clip, field_name):
            continue
        value = _as_int(_field(clip, field_name))
        if value is None:
            continue
        updates[field_name] = max(int(new_start), min(value, int(new_end)))
    if (
        "first_word_start_sample" in updates
        and "last_word_end_sample" in updates
        and updates["last_word_end_sample"] < updates["first_word_start_sample"]
    ):
        updates["last_word_end_sample"] = updates["first_word_start_sample"]
    if new_start > old_start:
        if _has_field(clip, "fade_in_samples"):
            old_fade = int(_field(clip, "fade_in_samples", 0) or 0)
            limit = max(0, new_end - new_start - 1)
            updates["fade_in_samples"] = min(max(old_fade, min_cut_fade), limit)
        if _has_field(clip, "force_fade_in"):
            updates["force_fade_in"] = True
    if new_end < old_end:
        if _has_field(clip, "fade_out_samples"):
            old_fade = int(_field(clip, "fade_out_samples", 0) or 0)
            limit = max(0, new_end - new_start - 1)
            updates["fade_out_samples"] = min(max(old_fade, min_cut_fade), limit)
        if _has_field(clip, "force_fade_out"):
            updates["force_fade_out"] = True
    filtered_words = _filter_words(clip, new_start, new_end)
    if filtered_words is not None:
        updates["words"] = filtered_words
    if isinstance(clip, Mapping):
        updated = dict(clip)
        updated.update(updates)
        return updated
    model_copy = getattr(clip, "model_copy", None)
    if callable(model_copy):
        return model_copy(update=updates)
    updated_clip = copy.copy(clip)
    for key, value in updates.items():
        try:
            setattr(updated_clip, key, value)
        except (AttributeError, TypeError):
            continue
    return updated_clip


def _fallback_edge_silence(
    words: Sequence[tuple[int, int]],
    start: int,
    end: int,
) -> tuple[int, int, int, int]:
    clipped = _overlapping_words(words, start, end)
    if not clipped:
        return 0, 0, start, end
    first_start = min(word_start for word_start, _ in clipped)
    last_end = max(word_end for _, word_end in clipped)
    leading = max(0, first_start - start)
    trailing = max(0, end - last_end)
    return leading, trailing, first_start, last_end


def _envelope_edge_silence(
    envelope: _Envelope,
    start: int,
    end: int,
) -> tuple[int, int]:
    mask = envelope.silent_mask
    hop = envelope.hop_samples
    start_bin = max(0, start // hop)
    end_bin = min(
        int(mask.size),
        max(start_bin + 1, (end + hop - 1) // hop),
    )
    if start_bin >= end_bin:
        return 0, 0
    first_active: int | None = None
    last_active: int | None = None
    for bin_index in range(start_bin, end_bin):
        if not bool(mask[bin_index]):
            first_active = bin_index
            break
    if first_active is None:
        leading = end - start
    else:
        leading_start = max(start, first_active * hop)
        leading = max(0, leading_start - start)
    for bin_index in range(end_bin - 1, start_bin - 1, -1):
        if not bool(mask[bin_index]):
            last_active = bin_index
            break
    if last_active is None:
        trailing = end - start
    else:
        trailing_start = min(end, (last_active + 1) * hop)
        trailing = max(0, end - trailing_start)
    return leading, trailing


def _trim_clip_edge(
    clip: Any,
    *,
    trim_start: int,
    trim_end: int,
    old_start: int,
    old_end: int,
    min_cut_fade: int,
    min_clip_samples: int,
) -> Any:
    new_start = old_start + max(0, trim_start)
    new_end = old_end - max(0, trim_end)
    if new_end <= new_start:
        return clip
    original_duration = old_end - old_start
    if new_end - new_start < min_clip_samples and original_duration >= min_clip_samples:
        deficit = min_clip_samples - (new_end - new_start)
        give_start = min(trim_start, deficit)
        new_start -= give_start
        deficit -= give_start
        if deficit > 0:
            new_end = min(old_end, new_end + min(trim_end, deficit))
    if new_start == old_start and new_end == old_end:
        return clip
    return _copy_clip_with_bounds(
        clip,
        new_start,
        new_end,
        old_start=old_start,
        old_end=old_end,
        min_cut_fade=min_cut_fade,
    )


def _trim_boundary_pair(
    left: Any,
    right: Any,
    *,
    envelope: _Envelope | None,
    global_word_spans: Sequence[tuple[int, int]],
    max_silence_samples: int,
    pad_samples: int,
    min_cut_fade: int,
    min_clip_samples: int,
) -> tuple[Any, Any]:
    left_bounds = _clip_bounds(left)
    right_bounds = _clip_bounds(right)
    if left_bounds is None or right_bounds is None:
        return left, right
    left_start, left_end = left_bounds
    right_start, right_end = right_bounds
    left_words = _clip_word_spans(left, left_start, left_end, global_word_spans)
    right_words = _clip_word_spans(right, right_start, right_end, global_word_spans)
    left_protected = _protected_intervals(
        left_words,
        left_start,
        left_end,
        pad_samples,
    )
    right_protected = _protected_intervals(
        right_words,
        right_start,
        right_end,
        pad_samples,
    )
    if envelope is not None and envelope.has_active_audio:
        left_leading, left_trailing = _envelope_edge_silence(
            envelope,
            left_start,
            left_end,
        )
        right_leading, right_trailing = _envelope_edge_silence(
            envelope,
            right_start,
            right_end,
        )
        left_lead_end = left_start + left_leading
        left_trail_start = left_end - left_trailing
        right_lead_end = right_start + right_leading
        right_trail_start = right_end - right_trailing
    else:
        left_leading, left_trailing, left_lead_end, left_trail_start = (
            _fallback_edge_silence(left_words, left_start, left_end)
        )
        right_leading, right_trailing, right_lead_end, right_trail_start = (
            _fallback_edge_silence(right_words, right_start, right_end)
        )
    if left_trailing + right_leading <= max_silence_samples:
        return left, right
    left_min_end = max(left_trail_start + pad_samples, left_start + 1)
    if left_protected:
        left_min_end = max(left_min_end, left_protected[-1][1])
    left_min_end = min(left_end, left_min_end)
    right_max_start = min(right_lead_end - pad_samples, right_end - 1)
    if right_protected:
        right_max_start = min(right_max_start, right_protected[0][0])
    right_max_start = max(right_start, right_max_start)
    desired_left_end = max(left_min_end, left_end - max(0, left_trailing - pad_samples))
    desired_right_start = min(
        right_max_start,
        right_start + max(0, right_leading - pad_samples),
    )
    trim_left = max(0, left_end - desired_left_end)
    trim_right = max(0, desired_right_start - right_start)
    updated_left = _trim_clip_edge(
        left,
        trim_start=0,
        trim_end=trim_left,
        old_start=left_start,
        old_end=left_end,
        min_cut_fade=min_cut_fade,
        min_clip_samples=min_clip_samples,
    )
    updated_right = _trim_clip_edge(
        right,
        trim_start=trim_right,
        trim_end=0,
        old_start=right_start,
        old_end=right_end,
        min_cut_fade=min_cut_fade,
        min_clip_samples=min_clip_samples,
    )
    return updated_left, updated_right


def _normalize_cut_segments_if_needed(pieces: Sequence[Any]) -> list[Any]:
    required = {
        "source_in_frame",
        "source_out_frame",
        "timeline_in_frame",
        "timeline_out_frame",
        "audio_timeline_in_sample",
        "audio_timeline_out_sample",
    }
    if not pieces or not all(
        all(_has_field(piece, field_name) for field_name in required)
        for piece in pieces
    ):
        return list(pieces)
    normalized: list[Any] = []
    cursor_frame = 0
    audio_cursor = 0
    for piece in pieces:
        source_in = int(_field(piece, "source_in_frame"))
        source_out = int(_field(piece, "source_out_frame"))
        duration_frames = max(1, source_out - source_in)
        audio_in = int(_field(piece, "audio_source_in_sample"))
        audio_out = int(_field(piece, "audio_source_out_sample"))
        duration_audio = max(1, audio_out - audio_in)
        updates = {
            "timeline_in_frame": cursor_frame,
            "timeline_out_frame": cursor_frame + duration_frames,
            "audio_timeline_in_sample": audio_cursor,
            "audio_timeline_out_sample": audio_cursor + duration_audio,
        }
        if _has_field(piece, "fade_in_samples"):
            updates["fade_in_samples"] = min(
                int(_field(piece, "fade_in_samples", 0) or 0),
                max(0, duration_audio - 1),
            )
        if _has_field(piece, "fade_out_samples"):
            updates["fade_out_samples"] = min(
                int(_field(piece, "fade_out_samples", 0) or 0),
                max(0, duration_audio - 1 - updates.get("fade_in_samples", 0)),
            )
        if isinstance(piece, Mapping):
            updated = dict(piece)
            updated.update(updates)
        else:
            model_copy = getattr(piece, "model_copy", None)
            if callable(model_copy):
                updated = model_copy(update=updates)
            else:
                updated = copy.copy(piece)
                for key, value in updates.items():
                    try:
                        setattr(updated, key, value)
                    except (AttributeError, TypeError):
                        continue
        normalized.append(updated)
        cursor_frame += duration_frames
        audio_cursor += duration_audio
    return normalized


def split_internal_silences(
    clips: Sequence[Any],
    audio_envelope: Any,
    word_timings: Sequence[Any] | None = None,
    *,
    max_silence_ms: int = DEFAULT_MAX_SILENCE_MS,
    word_pad_ms: int = DEFAULT_WORD_PAD_MS,
) -> list[Any]:
    """Trim/split silences longer than ``max_silence_ms`` in kept clips.

    Internal silences split a clip into clean pieces; edge silences are
    trimmed while preserving ``word_pad_ms`` around aligned words.  Adjacent
    clip edges whose combined silence exceeds ``max_silence_ms`` are trimmed
    to preserve breath around the junction.  Sub-clips shorter than 0.25 s
    without words are absorbed/removed instead of being emitted.
    """
    ordered_clips = [
        clip
        for clip in clips
        if _clip_bounds(clip) is not None
    ]
    if not ordered_clips:
        return []
    ordered_clips.sort(
        key=lambda clip: (
            _clip_bounds(clip)[0],  # type: ignore[index]
            _clip_bounds(clip)[1],  # type: ignore[index]
        )
    )
    max_silence_samples = max(
        0,
        int(round(max(0.0, float(max_silence_ms)) * SAMPLE_RATE / 1000.0)),
    )
    pad_ms = max(int(word_pad_ms), SOURCE_WORD_GUARD_MS)
    pad_samples = int(round(pad_ms * SAMPLE_RATE / 1000.0))
    min_clip_samples = int(round(MIN_SUBCLIP_MS * SAMPLE_RATE / 1000.0))
    min_cut_fade = int(round(15 * SAMPLE_RATE / 1000.0))
    envelope = _build_envelope(audio_envelope)
    global_word_spans: list[tuple[int, int]] = []
    for word in word_timings or ():
        bounds = _word_bounds(word)
        if bounds is not None:
            global_word_spans.append(bounds)
    global_word_spans.sort()

    processed: list[Any] = []
    for clip in ordered_clips:
        bounds = _clip_bounds(clip)
        if bounds is None:
            continue
        start, end = bounds
        words = _clip_word_spans(clip, start, end, global_word_spans)
        protected = _protected_intervals(words, start, end, pad_samples)
        kind = str(_field(clip, "kind", "speech") or "speech")
        original_duration = end - start
        if envelope is not None:
            if not envelope.has_active_audio:
                if (
                    kind == "non_speech_audio"
                    and original_duration > max_silence_samples
                ):
                    continue
                processed.append(clip)
                continue
            runs = _silent_runs(envelope.silent_mask, envelope.hop_samples, start, end)
            long_runs = [
                (run_start, run_end)
                for run_start, run_end in runs
                if run_end - run_start > max_silence_samples
            ]
            if not long_runs:
                processed.append(clip)
                continue
            cut_zones = _unprotected_cut_zones(long_runs, protected)
        else:
            if not words:
                processed.append(clip)
                continue
            long_gaps = _word_gap_intervals(
                words,
                start,
                end,
                max_silence_samples,
            )
            if not long_gaps:
                processed.append(clip)
                continue
            cut_zones = _unprotected_cut_zones(long_gaps, protected)
        if not cut_zones:
            processed.append(clip)
            continue
        pieces = _subtract_intervals(start, end, cut_zones)
        kept_pieces = [
            (piece_start, piece_end)
            for piece_start, piece_end in pieces
            if piece_end - piece_start > 0
        ]
        piece_clips: list[Any] = []
        for piece_start, piece_end in kept_pieces:
            piece_words = _overlapping_words(words, piece_start, piece_end)
            piece_duration = piece_end - piece_start
            if (
                piece_duration < min_clip_samples
                and original_duration >= min_clip_samples
                and not piece_words
            ):
                continue
            if (
                piece_duration < min_clip_samples
                and original_duration >= min_clip_samples
                and piece_words
            ):
                deficit = min_clip_samples - piece_duration
                expand_left = min(deficit, piece_start - start)
                piece_start -= expand_left
                deficit -= expand_left
                if deficit > 0:
                    piece_end = min(end, piece_end + deficit)
            piece_clips.append(
                _copy_clip_with_bounds(
                    clip,
                    piece_start,
                    piece_end,
                    old_start=start,
                    old_end=end,
                    min_cut_fade=min_cut_fade,
                )
            )
        if not piece_clips:
            if kind == "non_speech_audio" or not words:
                continue
            piece_clips.append(clip)
        processed.extend(piece_clips)

    for index in range(len(processed) - 1):
        left = processed[index]
        right = processed[index + 1]
        updated_left, updated_right = _trim_boundary_pair(
            left,
            right,
            envelope=envelope,
            global_word_spans=global_word_spans,
            max_silence_samples=max_silence_samples,
            pad_samples=pad_samples,
            min_cut_fade=min_cut_fade,
            min_clip_samples=min_clip_samples,
        )
        processed[index] = updated_left
        processed[index + 1] = updated_right

    final_clips: list[Any] = []
    for clip in processed:
        bounds = _clip_bounds(clip)
        if bounds is None:
            continue
        start, end = bounds
        final_clips.append(clip)
    return _normalize_cut_segments_if_needed(final_clips)


# ---------------------------------------------------------------------------
# Unique-word recall guard
# ---------------------------------------------------------------------------


def _fold_text(value: Any) -> str:
    text = unicodedata.normalize("NFKD", str(value or "").casefold())
    return "".join(
        character for character in text if not unicodedata.combining(character)
    )


def _text_tokens(value: Any, *, min_token_len: int) -> list[str]:
    tokens = _WORD_RE.findall(_fold_text(value))
    return [
        token
        for token in tokens
        if len(token) >= min_token_len
    ]


def _clip_text_parts(clip: Any) -> list[str]:
    words = _field(clip, "words")
    parts: list[str] = []
    if isinstance(words, Sequence) and not isinstance(words, (str, bytes)):
        for word in words:
            if isinstance(word, str):
                if word.strip():
                    parts.append(word)
                continue
            text = _first_field(word, ("text", "word", "norm_text"))
            if text:
                parts.append(str(text))
    if parts:
        return parts
    text = _first_field(clip, ("text", "snippet", "word"))
    return [str(text)] if text else []


def _clip_tokens(clip: Any, *, min_token_len: int) -> list[str]:
    tokens: list[str] = []
    for part in _clip_text_parts(clip):
        tokens.extend(_text_tokens(part, min_token_len=min_token_len))
    return tokens


def _substantive_tokens(tokens: Sequence[str], *, min_token_len: int) -> list[str]:
    return [
        token
        for token in tokens
        if len(token) >= min_token_len
        and token not in _STOPWORDS
        and token not in _VOCAL_NOISE_TOKENS
    ]


def _clip_id(clip: Any) -> Any:
    value = _first_field(clip, ("clip_id", "id", "word_id"))
    return value


def _clip_flag_names(clip: Any) -> set[str]:
    raw = _first_field(
        clip,
        ("flags", "review_flags", "flag_codes"),
        default=(),
    )
    names: set[str] = set()
    if isinstance(raw, Mapping):
        for key, value in raw.items():
            if value:
                names.add(str(key).strip().upper())
        return names
    if isinstance(raw, str):
        if raw.strip():
            names.add(raw.strip().upper())
        return names
    if not isinstance(raw, Sequence) or isinstance(raw, (bytes, bytearray)):
        return names
    for item in raw:
        if isinstance(item, str):
            value = item
        elif isinstance(item, Mapping):
            value = next(
                (
                    str(item.get(key))
                    for key in ("code", "name", "flag", "kind", "value")
                    if item.get(key)
                ),
                "",
            )
        else:
            value = next(
                (
                    str(candidate)
                    for attr in ("code", "name", "flag", "kind", "value")
                    if (candidate := getattr(item, attr, None))
                ),
                str(item),
            )
        normalized = value.strip().upper()
        if normalized:
            names.add(normalized)
    return names


def _clip_is_truncated_or_aborted(clip: Any) -> bool:
    if _clip_flag_names(clip) & _ABORTED_FLAGS:
        return True
    for field_name in ("snippet", "text"):
        raw = _field(clip, field_name)
        if isinstance(raw, str) and raw.strip().endswith(_TRUNCATED_SUFFIXES):
            return True
    return False


def _token_is_covered(token: str, reference: Collection[str]) -> bool:
    if token in reference:
        return True
    if len(token) < _PREFIX_MATCH_MIN_TOKEN_LEN:
        return False
    for ref in reference:
        if ref.startswith(token) or token.startswith(ref):
            return True
        if len(ref) < _PREFIX_MATCH_MIN_TOKEN_LEN:
            continue
        shared = 0
        for token_char, ref_char in zip(token, ref, strict=False):
            if token_char != ref_char:
                break
            shared += 1
        if (
            shared >= _PREFIX_MATCH_MIN_TOKEN_LEN
            and shared >= min(len(token), len(ref)) - 1
        ):
            return True
    return False


def _coverage_against_reference(
    substantive: Sequence[str],
    reference: Collection[str],
) -> tuple[float, list[str]]:
    if not substantive:
        return 1.0, []
    matched = sum(
        1 for token in substantive if _token_is_covered(token, reference)
    )
    missing = sorted(
        {
            token
            for token in substantive
            if not _token_is_covered(token, reference)
        }
    )
    return matched / len(substantive), missing


def _next_kept_clip_tokens(
    kept_clips: Sequence[Any],
    *,
    candidate_start: int,
    candidate_end: int,
    candidate_id: Any,
    min_token_len: int,
) -> set[str]:
    window = int(round(FRAGMENT_NEXT_KEPT_WINDOW_SEC * SAMPLE_RATE))
    next_clip: Any | None = None
    next_start: int | None = None
    for clip in kept_clips:
        other_id = _clip_id(clip)
        if candidate_id is not None and other_id == candidate_id:
            continue
        kind = str(_field(clip, "kind", "speech") or "speech")
        if kind == "non_speech_audio":
            continue
        other_start, _other_end = _clip_window(clip)
        if other_start < candidate_start:
            continue
        if other_start > candidate_end + window:
            continue
        if next_start is None or other_start < next_start:
            next_start = other_start
            next_clip = clip
    if next_clip is None:
        return set()
    return set(
        _clip_tokens(next_clip, min_token_len=min_token_len)
    )


def _is_pure_internal_stutter(tokens: Sequence[str]) -> bool:
    if not tokens:
        return True
    if len(tokens) >= 2 and len(set(tokens)) == 1:
        return True
    if tokens and all(token in _VOCAL_NOISE_TOKENS for token in tokens):
        return True
    return False


def _is_non_speech_without_vocal_energy(clip: Any) -> bool:
    kind = str(_field(clip, "kind", "speech") or "speech")
    if kind != "non_speech_audio":
        return False
    words = _field(clip, "words")
    if isinstance(words, Sequence) and not isinstance(words, (str, bytes)) and words:
        vad = _field(clip, "vad_speech_prob")
        if isinstance(vad, (int, float)) and not isinstance(vad, bool):
            return float(vad) <= 0.25
        return False
    return True


def _clip_window(clip: Any) -> tuple[int, int]:
    bounds = _clip_bounds(clip)
    if bounds is not None:
        return bounds
    start = _as_int(_field(clip, "start_sample"))
    end = _as_int(_field(clip, "end_sample"))
    if start is not None and end is not None:
        return start, end
    return 0, 0


def _reference_tokens(
    kept_clips: Sequence[Any],
    *,
    candidate_start: int,
    candidate_end: int,
    candidate_id: Any,
    min_token_len: int,
) -> set[str]:
    window = int(round(UNIQUE_WORD_WINDOW_SEC * SAMPLE_RATE))
    reference: set[str] = set()
    for clip in kept_clips:
        other_id = _clip_id(clip)
        if candidate_id is not None and other_id == candidate_id:
            continue
        kind = str(_field(clip, "kind", "speech") or "speech")
        if kind == "non_speech_audio":
            continue
        other_start, other_end = _clip_window(clip)
        if other_end < candidate_start - window:
            continue
        if other_start > candidate_end + window:
            continue
        reference.update(_clip_tokens(clip, min_token_len=min_token_len))
    return reference


def guard_unique_word_recall(
    kept_clips: Sequence[Any],
    dropped_clips: Sequence[Any],
    *,
    min_token_len: int = DEFAULT_MIN_TOKEN_LEN,
    bypass_clip_ids: Collection[Any] = (),
) -> UniqueWordRecallResult:
    """Revert automatic drops that would lose unique substantive words.

    A candidate drop is allowed when it is a pure stutter, silent/non-speech
    audio without vocal words, contains no substantive tokens, is explicitly
    bypassed by the caller, or when at least 80% of its substantive tokens are
    covered by kept clips within a ±45 s neighborhood (with prefix matching
    for truncated tokens of 4+ characters).  Short truncated/aborted
    fragments can also be dropped when their tokens are covered by the next
    kept take within 15 s.  Every reverted drop is returned as ``keep``
    together with a review-flag note suitable for both engine contracts.
    """
    kept_list = list(kept_clips)
    bypass_ids = list(bypass_clip_ids)
    dropped_list: list[Any] = []
    reverted: list[Any] = []
    reverted_ids: list[Any] = []
    review_flags: list[dict[str, Any]] = []
    for clip in dropped_clips:
        candidate_id = _clip_id(clip)
        if candidate_id in bypass_ids:
            dropped_list.append(clip)
            continue
        tokens = _clip_tokens(clip, min_token_len=min_token_len)
        substantive = _substantive_tokens(
            tokens,
            min_token_len=min_token_len,
        )
        if (
            _is_non_speech_without_vocal_energy(clip)
            or _is_pure_internal_stutter(tokens)
            or not substantive
        ):
            dropped_list.append(clip)
            continue
        candidate_start, candidate_end = _clip_window(clip)
        reference = _reference_tokens(
            kept_list,
            candidate_start=candidate_start,
            candidate_end=candidate_end,
            candidate_id=candidate_id,
            min_token_len=min_token_len,
        )
        coverage, missing = _coverage_against_reference(
            substantive,
            reference,
        )
        if coverage + 1e-9 >= UNIQUE_WORD_COVERAGE_THRESHOLD:
            dropped_list.append(clip)
            continue
        if (
            len(substantive) <= FRAGMENT_MAX_SUBSTANTIVE_TOKENS
            and _clip_is_truncated_or_aborted(clip)
        ):
            next_reference = _next_kept_clip_tokens(
                kept_list,
                candidate_start=candidate_start,
                candidate_end=candidate_end,
                candidate_id=candidate_id,
                min_token_len=min_token_len,
            )
            if next_reference:
                next_coverage, _ = _coverage_against_reference(
                    substantive,
                    next_reference,
                )
                if next_coverage + 1e-9 >= FRAGMENT_COVERAGE_THRESHOLD:
                    dropped_list.append(clip)
                    continue
        reverted.append(clip)
        kept_list.append(clip)
        if candidate_id is not None:
            reverted_ids.append(candidate_id)
        start_sec = round(max(0, candidate_start) / SAMPLE_RATE, 6)
        end_sec = round(max(candidate_start + 1, candidate_end) / SAMPLE_RATE, 6)
        snippet = " ".join(_clip_text_parts(clip)).strip()[:240]
        review_flags.append(
            {
                "kind": _UNIQUE_WORD_FLAG_KIND,
                "clip_ids": [candidate_id] if candidate_id is not None else [],
                "source_start_sec": start_sec,
                "source_end_sec": max(start_sec + 1e-6, end_sec),
                "snippet": snippet,
                "note": (
                    "descarte automático revertido para keep pelo guard de "
                    f"palavras únicas (cobertura {coverage:.0%} < "
                    f"{int(round(UNIQUE_WORD_COVERAGE_THRESHOLD * 100))}%)"
                ),
                "coverage_ratio": round(coverage, 4),
                "missing_tokens": missing[:20],
            }
        )
    return UniqueWordRecallResult(
        kept_clips=kept_list,
        dropped_clips=dropped_list,
        reverted_clips=reverted,
        reverted_clip_ids=reverted_ids,
        review_flags=review_flags,
    )
