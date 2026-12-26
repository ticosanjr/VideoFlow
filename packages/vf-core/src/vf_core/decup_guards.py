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
from difflib import SequenceMatcher
from typing import Any

import numpy as np

SAMPLE_RATE = 48000
DEFAULT_MAX_SILENCE_MS = 550
DEFAULT_WORD_PAD_MS = 50
PHRASE_REPETITION_MIN_COVERAGE = 0.72
PHRASE_REPETITION_MAX_UNCOVERED = 2
PURE_STUTTER_MIN_REPETITIONS = 3
SOURCE_WORD_GUARD_MS = 40
MIN_SUBCLIP_MS = 250
FRAME_QUANTIZATION_MARGIN_MS = 200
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
        "ah",
        "eh",
        "uh",
        "hm",
        "hum",
        "hmm",
        "aham",
        "uhum",
        "ahem",
        "ehem",
        "hem",
        "ahn",
        "cof",
        "cough",
        "tosse",
        "pigarro",
        "atchim",
        "uff",
        "pff",
        "tsk",
        "shh",
    }
)
_FILLER_HESITATION_TOKENS = _VOCAL_NOISE_TOKENS | frozenset(
    {
        "ne",
        "gente",
        "ta",
        "entao",
        "tipo",
        "sabe",
        "cara",
        "ok",
        "okay",
        "ha",
        "uhm",
        "humm",
        "ahm",
        "m",
        "mmm",
    }
)
_ORDINAL_TOKENS = frozenset(
    {
        "primeiro",
        "primeira",
        "segundo",
        "segunda",
        "terceiro",
        "terceira",
        "quarto",
        "quarta",
        "quinto",
        "quinta",
        "sexto",
        "sexta",
        "setimo",
        "setima",
        "oitavo",
        "oitava",
        "nono",
        "nona",
        "decimo",
        "decima",
    }
)
_PHRASE_EXCLUDED_CONTRASTS = (
    (("de", "um", "lado"), ("de", "outro")),
    (("por", "um", "lado"), ("por", "outro")),
    (("nao", "so"), ("mas", "tambem")),
    (("nao", "apenas"), ("mas", "tambem")),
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
    if _has_field(clip, "trimmed_left") and new_start > old_start:
        updates["trimmed_left"] = True
    if _has_field(clip, "trimmed_right") and new_end < old_end:
        updates["trimmed_right"] = True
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
        if isinstance(clip, Mapping) or _has_field(clip, "fade_in_samples"):
            old_fade = int(_field(clip, "fade_in_samples", 0) or 0)
            limit = max(0, new_end - new_start - 1)
            updates["fade_in_samples"] = min(max(old_fade, min_cut_fade), limit)
        if isinstance(clip, Mapping) or _has_field(clip, "force_fade_in"):
            updates["force_fade_in"] = True
    if new_end < old_end:
        if isinstance(clip, Mapping) or _has_field(clip, "fade_out_samples"):
            old_fade = int(_field(clip, "fade_out_samples", 0) or 0)
            limit = max(0, new_end - new_start - 1)
            updates["fade_out_samples"] = min(max(old_fade, min_cut_fade), limit)
        if isinstance(clip, Mapping) or _has_field(clip, "force_fade_out"):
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


def _boundary_edge_metrics(
    clip: Any,
    *,
    envelope: _Envelope | None,
    global_word_spans: Sequence[tuple[int, int]],
    guard_samples: int,
    pad_samples: int,
) -> dict[str, int | bool]:
    """Return bounds, silence and protected trim floors for one clip edge."""
    bounds = _clip_bounds(clip)
    if bounds is None:
        return {}
    start, end = bounds
    words = _clip_word_spans(clip, start, end, global_word_spans)
    if envelope is not None and envelope.has_active_audio:
        leading, trailing = _envelope_edge_silence(envelope, start, end)
        active_start = min(end, start + leading)
        active_end = max(start, end - trailing)
    else:
        leading, trailing, active_start, active_end = _fallback_edge_silence(
            words,
            start,
            end,
        )
    first_word_start = (
        min(max(start, word_start) for word_start, _word_end in words)
        if words
        else None
    )
    last_word_end = (
        max(min(end, word_end) for _word_start, word_end in words)
        if words
        else None
    )
    floor_start = min(end - 1, max(start, active_start - guard_samples))
    if first_word_start is not None:
        floor_start = min(
            floor_start,
            max(start, first_word_start - guard_samples),
        )
    preferred_start = min(end - 1, max(start, active_start - pad_samples))
    if first_word_start is not None:
        preferred_start = min(
            preferred_start,
            max(start, first_word_start - pad_samples),
        )
    floor_end = max(start + 1, min(end, active_end))
    if last_word_end is not None:
        floor_end = max(floor_end, min(end, last_word_end + guard_samples))
    preferred_end = min(end, max(start + 1, active_end + pad_samples))
    if last_word_end is not None:
        preferred_end = max(
            preferred_end,
            min(end, last_word_end + pad_samples),
        )
    return {
        "start": start,
        "end": end,
        "leading": leading,
        "trailing": trailing,
        "floor_start": floor_start,
        "preferred_start": preferred_start,
        "floor_end": floor_end,
        "preferred_end": preferred_end,
        "has_words": bool(words),
    }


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
    guard_samples = max(
        1,
        int(round(SOURCE_WORD_GUARD_MS * SAMPLE_RATE / 1000.0)),
    )
    target_limit = max(
        0,
        max_silence_samples
        - min(
            max_silence_samples,
            int(round(FRAME_QUANTIZATION_MARGIN_MS * SAMPLE_RATE / 1000.0)),
        ),
    )
    current_left = left
    current_right = right
    for attempt in range(2):
        left_metrics = _boundary_edge_metrics(
            current_left,
            envelope=envelope,
            global_word_spans=global_word_spans,
            guard_samples=guard_samples,
            pad_samples=pad_samples,
        )
        right_metrics = _boundary_edge_metrics(
            current_right,
            envelope=envelope,
            global_word_spans=global_word_spans,
            guard_samples=guard_samples,
            pad_samples=pad_samples,
        )
        if not left_metrics or not right_metrics:
            return current_left, current_right
        left_trailing = int(left_metrics["trailing"])
        right_leading = int(right_metrics["leading"])
        combined = left_trailing + right_leading
        if attempt == 0:
            if combined <= target_limit:
                return current_left, current_right
        elif combined <= target_limit:
            return current_left, current_right
        left_start = int(left_metrics["start"])
        left_end = int(left_metrics["end"])
        right_start = int(right_metrics["start"])
        right_end = int(right_metrics["end"])
        if attempt == 0:
            desired_left_end = int(left_metrics["preferred_end"])
            desired_right_start = int(right_metrics["preferred_start"])
            boundary_min_clip = min_clip_samples
        else:
            desired_left_end = max(
                int(left_metrics["floor_end"]),
                left_end - max(0, left_trailing - pad_samples),
            )
            desired_right_start = min(
                int(right_metrics["floor_start"]),
                right_start + max(0, right_leading - pad_samples),
            )
            boundary_min_clip = 1
        desired_left_end = min(left_end, max(left_start + 1, desired_left_end))
        desired_right_start = max(
            right_start,
            min(right_end - 1, desired_right_start),
        )
        trim_left = max(0, left_end - desired_left_end)
        trim_right = max(0, desired_right_start - right_start)
        if trim_left <= 0 and trim_right <= 0:
            if attempt == 1:
                break
            continue
        updated_left = _trim_clip_edge(
            current_left,
            trim_start=0,
            trim_end=trim_left,
            old_start=left_start,
            old_end=left_end,
            min_cut_fade=min_cut_fade,
            min_clip_samples=boundary_min_clip,
        )
        updated_right = _trim_clip_edge(
            current_right,
            trim_start=trim_right,
            trim_end=0,
            old_start=right_start,
            old_end=right_end,
            min_cut_fade=min_cut_fade,
            min_clip_samples=boundary_min_clip,
        )
        if updated_left == current_left and updated_right == current_right:
            if attempt == 1:
                break
            continue
        current_left, current_right = updated_left, updated_right
    return current_left, current_right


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
# Cough/vocal-noise and phrase-repetition guards
# ---------------------------------------------------------------------------


def _clip_text_for_guard(clip: Any) -> str:
    parts = _clip_text_parts(clip)
    text = " ".join(str(part).strip() for part in parts if str(part).strip())
    if text:
        return text
    raw = _first_field(clip, ("text", "snippet", "word"))
    return str(raw).strip() if raw else ""


def _raw_tokens(value: Any) -> list[str]:
    return _WORD_RE.findall(_fold_text(value))


def is_cough_or_vocal_noise_clip(
    clip: Any,
    rms_db_10ms: Any = None,
    *,
    max_duration_sec: float = 2.5,
) -> bool:
    """Return True for short cough, throat-clearing or vocal-noise clips."""
    try:
        limit = float(max_duration_sec)
    except (TypeError, ValueError):
        return False
    if not math.isfinite(limit) or limit <= 0.0:
        return False
    bounds = _clip_bounds(clip)
    if bounds is None:
        return False
    start, end = bounds
    duration = (end - start) / float(SAMPLE_RATE)
    if duration > limit + 1e-9:
        return False
    kind = str(_field(clip, "kind", "speech") or "speech")
    flags = _clip_flag_names(clip)
    if kind == "non_speech_audio" or "NON_SPEECH_AUDIO" in flags:
        return True
    text = _clip_text_for_guard(clip)
    tokens = _raw_tokens(text) if text else []
    if tokens and all(token in _VOCAL_NOISE_TOKENS for token in tokens):
        return True
    if text or tokens:
        return False
    vad_raw = _field(clip, "vad_speech_prob")
    if (
        isinstance(vad_raw, (int, float))
        and not isinstance(vad_raw, bool)
        and math.isfinite(float(vad_raw))
        and float(vad_raw) < 0.65
    ):
        return True
    values, hop_samples, _noise_floor = _envelope_values(rms_db_10ms)
    if values.size == 0 or hop_samples <= 0:
        return False
    start_bin = max(0, start // hop_samples)
    end_bin = min(
        int(values.size),
        max(start_bin + 1, (end + hop_samples - 1) // hop_samples),
    )
    window = values[start_bin:end_bin]
    finite = window[np.isfinite(window)]
    if finite.size < 2:
        return False
    p95 = float(np.percentile(finite, 95))
    median = float(np.median(finite))
    return (p95 - median) >= 10.0


def _burst_runs_in_window(
    active_mask: np.ndarray,
    hop_samples: int,
    window_start: int,
    window_end: int,
    min_gap_samples: int,
) -> list[tuple[int, int]]:
    if active_mask.size == 0 or window_end <= window_start:
        return []
    start_bin = max(0, window_start // hop_samples)
    end_bin = min(
        int(active_mask.size),
        max(start_bin + 1, (window_end + hop_samples - 1) // hop_samples),
    )
    if start_bin >= end_bin:
        return []
    raw_runs: list[tuple[int, int]] = []
    run_start: int | None = None
    last_active: int | None = None
    for bin_index in range(start_bin, end_bin):
        if bool(active_mask[bin_index]):
            if run_start is None:
                run_start = bin_index
            last_active = bin_index
        elif run_start is not None:
            raw_runs.append(
                (
                    max(window_start, run_start * hop_samples),
                    min(window_end, (int(last_active) + 1) * hop_samples),
                )
            )
            run_start = None
            last_active = None
    if run_start is not None:
        raw_runs.append(
            (
                max(window_start, run_start * hop_samples),
                min(window_end, (int(last_active) + 1) * hop_samples),
            )
        )
    merged: list[tuple[int, int]] = []
    for run_left, run_right in raw_runs:
        if run_right <= run_left:
            continue
        if (
            merged
            and run_left - merged[-1][1] < min_gap_samples
        ):
            merged[-1] = (merged[-1][0], max(merged[-1][1], run_right))
            continue
        merged.append((run_left, run_right))
    return merged


def _quiet_valley_samples(
    active_mask: np.ndarray,
    hop_samples: int,
    start_sample: int,
    end_sample: int,
    *,
    from_end: bool,
) -> int:
    if (
        active_mask.size == 0
        or hop_samples <= 0
        or end_sample <= start_sample
    ):
        return 0
    start_bin = max(0, start_sample // hop_samples)
    end_bin = min(
        int(active_mask.size),
        max(start_bin + 1, (end_sample + hop_samples - 1) // hop_samples),
    )
    if start_bin >= end_bin:
        return 0
    count = 0
    if from_end:
        for bin_index in range(end_bin - 1, start_bin - 1, -1):
            if bool(active_mask[bin_index]):
                break
            count += 1
    else:
        for bin_index in range(start_bin, end_bin):
            if bool(active_mask[bin_index]):
                break
            count += 1
    return min(count * hop_samples, end_sample - start_sample)


def excise_unaligned_acoustic_bursts(
    clips: Sequence[Any],
    audio_envelope: Any,
    *,
    word_pad_ms: int = 50,
    min_gap_ms: int = 220,
    min_valley_ms: int = 50,
) -> list[Any]:
    """Split/trim clips around non-verbal bursts outside aligned words."""
    values, hop_samples, noise_floor = _envelope_values(audio_envelope)
    if values.size == 0 or hop_samples <= 0 or not bool(np.any(np.isfinite(values))):
        return list(clips)
    floor = (
        float(noise_floor)
        if noise_floor is not None
        else _estimate_noise_floor(values)
    )
    active_mask = np.isfinite(values) & (values > floor + 6.0)
    if not bool(np.any(active_mask)):
        return list(clips)
    pad_ms = max(int(word_pad_ms), SOURCE_WORD_GUARD_MS)
    pad_samples = max(1, int(round(pad_ms * SAMPLE_RATE / 1000.0)))
    min_gap_samples = max(1, int(round(max(0, int(min_gap_ms)) * SAMPLE_RATE / 1000.0)))
    min_valley_samples = max(
        1,
        int(round(max(0, int(min_valley_ms)) * SAMPLE_RATE / 1000.0)),
    )
    guard_samples = max(
        1,
        int(round(SOURCE_WORD_GUARD_MS * SAMPLE_RATE / 1000.0)),
    )
    min_cut_fade = int(round(15 * SAMPLE_RATE / 1000.0))
    ordered = [
        clip
        for clip in clips
        if _clip_bounds(clip) is not None
    ]
    result: list[Any] = []
    for clip in ordered:
        bounds = _clip_bounds(clip)
        if bounds is None:
            continue
        start, end = bounds
        explicit_words = _field(clip, "words")
        if not isinstance(explicit_words, Sequence) or isinstance(
            explicit_words, (str, bytes)
        ):
            result.append(clip)
            continue
        word_spans = sorted(
            span
            for word in explicit_words
            if (span := _word_bounds(word)) is not None
            and span[1] > start
            and span[0] < end
        )
        if not word_spans:
            result.append(clip)
            continue
        clipped_words = [
            (max(start, word_start), min(end, word_end))
            for word_start, word_end in word_spans
            if min(end, word_end) > max(start, word_start)
        ]
        if not clipped_words:
            result.append(clip)
            continue
        first_word_start = min(word_start for word_start, _ in clipped_words)
        last_word_end = max(word_end for _, word_end in clipped_words)
        windows: list[tuple[int, int, int | None, int | None]] = []
        leading_end = first_word_start - pad_samples
        if leading_end - start >= min_gap_samples:
            windows.append((start, leading_end, None, first_word_start))
        for (prev_start, prev_end), (next_start, next_end) in zip(
            clipped_words,
            clipped_words[1:],
            strict=False,
        ):
            del prev_start, next_end
            gap_start = prev_end + pad_samples
            gap_end = next_start - pad_samples
            if gap_end - gap_start >= min_gap_samples:
                windows.append((gap_start, gap_end, prev_end, next_start))
        trailing_start = last_word_end + pad_samples
        if end - trailing_start >= min_gap_samples:
            windows.append((trailing_start, end, last_word_end, None))
        protected = _protected_intervals(clipped_words, start, end, guard_samples)
        cut_ranges: list[tuple[int, int]] = []
        for (
            window_start,
            window_end,
            previous_word_end,
            next_word_start,
        ) in windows:
            for run_start, run_end in _burst_runs_in_window(
                active_mask,
                hop_samples,
                window_start,
                window_end,
                max(min_valley_samples, 1),
            ):
                valley_ok = True
                if previous_word_end is not None:
                    valley_before = _quiet_valley_samples(
                        active_mask,
                        hop_samples,
                        previous_word_end,
                        run_start,
                        from_end=True,
                    )
                    if valley_before < min_valley_samples:
                        valley_ok = False
                if next_word_start is not None:
                    valley_after = _quiet_valley_samples(
                        active_mask,
                        hop_samples,
                        run_end,
                        next_word_start,
                        from_end=False,
                    )
                    if valley_after < min_valley_samples:
                        valley_ok = False
                fills_window = bool(
                    run_start <= window_start + hop_samples
                    and run_end >= window_end - hop_samples
                )
                if not valley_ok and fills_window:
                    continue
                for cut_start, cut_end in _subtract_intervals(
                    run_start,
                    run_end,
                    protected,
                ):
                    if cut_end > cut_start:
                        cut_ranges.append((cut_start, cut_end))
        cut_ranges = _merge_intervals(cut_ranges)
        if not cut_ranges:
            result.append(clip)
            continue
        pieces = _subtract_intervals(start, end, cut_ranges)
        piece_clips: list[Any] = []
        for piece_start, piece_end in pieces:
            if piece_end <= piece_start:
                continue
            overlapping = _overlapping_words(clipped_words, piece_start, piece_end)
            if not overlapping:
                continue
            piece_clip = _copy_clip_with_bounds(
                clip,
                piece_start,
                piece_end,
                old_start=start,
                old_end=end,
                min_cut_fade=min_cut_fade,
            )
            if _has_field(piece_clip, "first_word_start_sample"):
                first_in_piece = min(ws for ws, _we in overlapping)
                last_in_piece = max(we for _ws, we in overlapping)
                updates = {
                    "first_word_start_sample": max(
                        piece_start,
                        min(first_in_piece, piece_end),
                    ),
                    "last_word_end_sample": max(
                        piece_start,
                        min(last_in_piece, piece_end),
                    ),
                }
                if isinstance(piece_clip, Mapping):
                    updated = dict(piece_clip)
                    updated.update(updates)
                    piece_clip = updated
                else:
                    model_copy = getattr(piece_clip, "model_copy", None)
                    if callable(model_copy):
                        piece_clip = model_copy(update=updates)
            piece_clips.append(piece_clip)
        result.extend(piece_clips or [clip])
    return _normalize_cut_segments_if_needed(result)


def _clip_is_short_filler_or_noise(clip: Any) -> bool:
    bounds = _clip_bounds(clip)
    if bounds is None:
        return False
    kind = str(_field(clip, "kind", "speech") or "speech")
    flags = _clip_flag_names(clip)
    if kind == "non_speech_audio" or flags & {
        "NON_SPEECH_AUDIO",
        "COUGH_OR_VOCAL_NOISE",
        "EMPTY_ASR_CHECK",
    }:
        return True
    text = _clip_text_for_guard(clip)
    tokens = _raw_tokens(text) if text else []
    if not tokens:
        return True
    if len(tokens) > 2:
        return False
    return all(token in _FILLER_HESITATION_TOKENS for token in tokens)


def _substantive_phrase_tokens(tokens: Sequence[str]) -> list[str]:
    return [
        token
        for token in tokens
        if len(token) >= 2
        and token not in _STOPWORDS
        and token not in _VOCAL_NOISE_TOKENS
    ]


def _phrase_token_match(left: str, right: str) -> bool:
    if left == right:
        return True
    if len(left) >= 4 and len(right) >= 4:
        if left[:5] == right[:5] and min(len(left), len(right)) >= 5:
            return True
        if SequenceMatcher(None, left, right).ratio() >= 0.85:
            return True
    return False


def _phrase_overlap_counts(
    left_tokens: Sequence[str],
    right_tokens: Sequence[str],
) -> tuple[int, int]:
    matched_left = sum(
        1
        for token in left_tokens
        if any(_phrase_token_match(token, other) for other in right_tokens)
    )
    matched_right = sum(
        1
        for token in right_tokens
        if any(_phrase_token_match(token, other) for other in left_tokens)
    )
    return matched_left, matched_right


def _phrase_repetition_excluded(
    left_tokens: Sequence[str],
    right_tokens: Sequence[str],
) -> bool:
    combined = [*left_tokens, *right_tokens]
    ordinals = {
        token
        for token in combined
        if token in _ORDINAL_TOKENS
    }
    digits = {token for token in combined if token.isdigit()}
    if len(ordinals | digits) >= 2:
        return True
    joined = " " + " ".join(combined) + " "
    for left_pattern, right_pattern in _PHRASE_EXCLUDED_CONTRASTS:
        left_text = " " + " ".join(left_pattern) + " "
        right_text = " " + " ".join(right_pattern) + " "
        if left_text in joined and right_text in joined:
            return True
    return False


def _word_for_token_index(
    clip: Any,
    token_index: int,
) -> tuple[Any, str] | None:
    words = _field(clip, "words")
    if not isinstance(words, Sequence) or isinstance(words, (str, bytes)):
        return None
    cursor = 0
    last: tuple[Any, str] | None = None
    for position, word in enumerate(words):
        if isinstance(word, str):
            text = word
            raw_index: Any = position
        else:
            text = str(
                _first_field(word, ("text", "word", "norm_text"), default="") or ""
            )
            raw_index = _first_field(word, ("index",), default=position)
        tokens = _raw_tokens(text)
        last = (raw_index, text)
        if token_index < cursor + len(tokens):
            return raw_index, text
        cursor += len(tokens)
    return last


def _phrase_suffix_prefix_overlap(
    left_tokens: Sequence[str],
    right_tokens: Sequence[str],
) -> tuple[int, int] | None:
    maximum = min(len(left_tokens), len(right_tokens))
    for length in range(maximum, 1, -1):
        left_slice = left_tokens[-length:]
        right_slice = right_tokens[:length]
        if not all(
            _phrase_token_match(left_token, right_token)
            for left_token, right_token in zip(left_slice, right_slice, strict=False)
        ):
            continue
        substantive = _substantive_phrase_tokens(left_slice)
        if length < 3 and len(substantive) < 2:
            continue
        return len(left_tokens) - length, length
    return None


def _phrase_suffix_trim_action(
    clip: Any,
    left_tokens: Sequence[str],
    right_substantive: Sequence[str],
) -> tuple[Any, str] | None:
    """Find the earliest repeated suffix safe to trim from ``clip``."""
    if not left_tokens or not right_substantive:
        return None
    reference = set(right_substantive)
    for start_index in range(1, len(left_tokens)):
        suffix_substantive = _substantive_phrase_tokens(
            left_tokens[start_index:]
        )
        if len(suffix_substantive) < 2:
            continue
        matched = sum(
            1
            for token in suffix_substantive
            if _token_is_covered(token, reference)
        )
        coverage = matched / len(suffix_substantive)
        uncovered = len(
            {
                token
                for token in suffix_substantive
                if not _token_is_covered(token, reference)
            }
        )
        if (
            uncovered > PHRASE_REPETITION_MAX_UNCOVERED
            or coverage + 1e-9 < PHRASE_REPETITION_MIN_COVERAGE
        ):
            continue
        starts_new_phrase = _token_is_covered(
            left_tokens[start_index],
            reference,
        )
        previous_located = _word_for_token_index(clip, start_index - 1)
        previous_text = (
            str(previous_located[1]).strip()
            if previous_located is not None
            else ""
        )
        if not starts_new_phrase and not previous_text.endswith(
            (".", "!", "?", "…", ",", ";", ":")
        ):
            continue
        located = _word_for_token_index(clip, start_index)
        if located is not None:
            return located
    return None


def is_pure_stutter_clip(clip: Any) -> bool:
    """True for clips made only of >=3 repeated short hesitation/function words."""
    tokens = _raw_tokens(_clip_text_for_guard(clip))
    if len(tokens) < PURE_STUTTER_MIN_REPETITIONS:
        return False
    if len(set(tokens)) != 1:
        return False
    token = tokens[0]
    if len(token) > 2:
        return False
    return bool(
        token in _FILLER_HESITATION_TOKENS
        or token in _STOPWORDS
        or len(token) == 1
    )


def detect_phrase_repetitions(
    kept_clips: Sequence[Any],
    *,
    max_clip_distance: int = 4,
    max_window_sec: float = 45.0,
    min_similarity: float = 0.65,
) -> list[dict[str, Any]]:
    """Detect multi-clip repeated/paraphrased phrases preserving the last take."""
    if max_clip_distance <= 0:
        return []
    ordered = [
        clip
        for clip in kept_clips
        if _clip_bounds(clip) is not None
    ]
    ordered.sort(key=lambda clip: _clip_bounds(clip)[0])  # type: ignore[index]
    entries: list[dict[str, Any]] = []
    for original_index, clip in enumerate(ordered):
        bounds = _clip_bounds(clip)
        if bounds is None:
            continue
        start, end = bounds
        text = _clip_text_for_guard(clip)
        tokens = _raw_tokens(text) if text else []
        if not tokens:
            continue
        if _clip_is_short_filler_or_noise(clip):
            continue
        entries.append(
            {
                "clip": clip,
                "clip_id": _clip_id(clip),
                "original_index": original_index,
                "start_sample": start,
                "end_sample": end,
                "tokens": tokens,
                "substantive": _substantive_phrase_tokens(tokens),
            }
        )
    findings: list[dict[str, Any]] = []
    for left_pos, left_entry in enumerate(entries):
        left_clip = left_entry["clip"]
        left_id = left_entry["clip_id"]
        left_tokens = left_entry["tokens"]
        left_sub = left_entry["substantive"]
        for right_pos in range(
            min(len(entries) - 1, left_pos + max_clip_distance),
            left_pos,
            -1,
        ):
            right_entry = entries[right_pos]
            right_start = right_entry["start_sample"]
            left_end = left_entry["end_sample"]
            if (right_start - left_end) / float(SAMPLE_RATE) > float(max_window_sec):
                continue
            right_id = right_entry["clip_id"]
            if left_id == right_id:
                continue
            right_tokens = right_entry["tokens"]
            right_sub = right_entry["substantive"]
            if not right_tokens:
                continue
            if _phrase_repetition_excluded(left_tokens, right_tokens):
                continue
            prefix_len = 0
            for left_token, right_token in zip(
                left_tokens, right_tokens, strict=False
            ):
                if not _phrase_token_match(left_token, right_token):
                    break
                prefix_len += 1
            prefix_sub = sum(
                1
                for token in left_tokens[:prefix_len]
                if token in _substantive_phrase_tokens(left_tokens[:prefix_len])
            )
            matched_left, matched_right = _phrase_overlap_counts(
                left_sub, right_sub
            )
            phrase_similarity = 0.0
            if left_sub or right_sub:
                joined_left = " ".join(left_sub)
                joined_right = " ".join(right_sub)
                exact_ratio = (
                    SequenceMatcher(
                        None,
                        joined_left,
                        joined_right,
                        autojunk=False,
                    ).ratio()
                    if joined_left and joined_right
                    else 0.0
                )
                overlap_ratio = (
                    2.0 * min(matched_left, matched_right)
                    / max(1, len(left_sub) + len(right_sub))
                )
                min_overlap = (
                    min(matched_left, matched_right)
                    / max(1, min(len(left_sub), len(right_sub)))
                    if left_sub and right_sub
                    else 0.0
                )
                phrase_similarity = max(
                    exact_ratio,
                    overlap_ratio,
                    min_overlap,
                )
            containment = (
                matched_left / len(left_sub) if left_sub else 0.0
            )
            prefix_match = prefix_len >= 3 or prefix_sub >= 2
            similarity_match = (
                phrase_similarity + 1e-9 >= float(min_similarity)
                and min(matched_left, matched_right) >= 2
            )
            containment_match = (
                containment + 1e-9 >= 0.75
                and (
                    matched_left >= 2
                    or len(left_sub) == 1
                    and _clip_is_truncated_or_aborted(left_clip)
                )
            )
            suffix_trim_precomputed: tuple[Any, str] | None = None
            if not (prefix_match or similarity_match or containment_match):
                if _clip_is_truncated_or_aborted(left_clip):
                    suffix_trim_precomputed = _phrase_suffix_trim_action(
                        left_clip,
                        left_tokens,
                        right_sub,
                    )
                if suffix_trim_precomputed is None:
                    continue
            right_reference = set(right_sub)
            uncovered_tokens = list(
                dict.fromkeys(
                    token
                    for token in left_sub
                    if not _token_is_covered(token, right_reference)
                )
            )
            matched_left_count = sum(
                1
                for token in left_sub
                if _token_is_covered(token, right_reference)
            )
            left_coverage = (
                matched_left_count / len(left_sub)
                if left_sub
                else 1.0
            )
            drop_guard_failed = bool(
                len(uncovered_tokens) > PHRASE_REPETITION_MAX_UNCOVERED
                or left_coverage + 1e-9 < PHRASE_REPETITION_MIN_COVERAGE
            )
            right_clip = right_entry["clip"]
            original_left_index = int(left_entry["original_index"])
            original_right_index = int(right_entry["original_index"])
            intermediate_ids: list[Any] = []
            for between in ordered[original_left_index + 1 : original_right_index]:
                if _clip_is_short_filler_or_noise(
                    between
                ) or _clip_is_truncated_or_aborted(between):
                    between_id = _clip_id(between)
                    if between_id is not None and between_id not in intermediate_ids:
                        intermediate_ids.append(between_id)
            overlap = _phrase_suffix_prefix_overlap(
                left_tokens,
                right_tokens,
            )
            trim_start_token = overlap[0] if overlap is not None else None
            trim_position: Any = None
            trim_expected = ""
            if suffix_trim_precomputed is not None:
                trim_position, trim_expected = suffix_trim_precomputed
            if (
                trim_position is None
                and trim_start_token is not None
                and 0 < trim_start_token < len(left_tokens)
            ):
                located_word = _word_for_token_index(
                    left_clip,
                    trim_start_token,
                )
                if located_word is not None:
                    trim_position, trim_expected = located_word
            action_type = "trim_end" if trim_position is not None else "drop"
            if action_type == "drop" and drop_guard_failed:
                fallback_trim = _phrase_suffix_trim_action(
                    left_clip,
                    left_tokens,
                    right_sub,
                )
                if fallback_trim is None:
                    continue
                trim_position, trim_expected = fallback_trim
                action_type = "trim_end"
            drop_ids: list[Any] = []
            if action_type == "drop":
                if left_id is not None:
                    drop_ids.append(left_id)
                for intermediate_id in intermediate_ids:
                    if intermediate_id not in drop_ids:
                        drop_ids.append(intermediate_id)
                suggested_action: dict[str, Any] = {
                    "drop_clip_ids": drop_ids,
                    "discard_clip_ids": list(drop_ids),
                    "bypass_unique_word_recall": True,
                    "bypass_clip_ids": list(drop_ids),
                    "remediation": True,
                    "remediation_source": "phrase_repetition",
                    "confirm_drop": True,
                    "keep_last_take": True,
                    "keep_last_take_clip_id": right_id,
                }
            else:
                for intermediate_id in intermediate_ids:
                    if intermediate_id not in drop_ids:
                        drop_ids.append(intermediate_id)
                suggested_action = {
                    "clip_id": left_id,
                    "trim_end_before_word_index": trim_position,
                    "expected_end_before_word": trim_expected,
                    "force": True,
                    "bypass_unique_word_recall": True,
                    "remediation": True,
                    "remediation_source": "phrase_repetition",
                    "keep_last_take": True,
                    "keep_last_take_clip_id": right_id,
                }
                if drop_ids:
                    suggested_action["drop_clip_ids"] = drop_ids
                    suggested_action["discard_clip_ids"] = list(drop_ids)
            similarity_value = round(
                max(phrase_similarity, containment),
                3,
            )
            reason = (
                "aborted_retake"
                if (
                    suffix_trim_precomputed is not None
                    or (
                        containment_match
                        and not similarity_match
                        and not prefix_match
                    )
                )
                else "paraphrase_repetition"
                if similarity_match and not prefix_match
                else "phrase_repetition"
            )
            clip_ids = [
                item
                for item in [left_id, *intermediate_ids, right_id]
                if item is not None
            ]
            finding: dict[str, Any] = {
                "action_type": action_type,
                "clip_ids": clip_ids,
                "left_clip_id": left_id,
                "right_clip_id": right_id,
                "keep_clip_id": right_id,
                "intermediate_clip_ids": list(intermediate_ids),
                "drop_clip_ids": list(drop_ids),
                "discard_clip_ids": list(drop_ids),
                "similarity": similarity_value,
                "prefix_tokens": prefix_len,
                "containment": round(containment, 3),
                "coverage_ratio": round(left_coverage, 3),
                "uncovered_tokens": uncovered_tokens[:20],
                "reason": reason,
                "snippet": (
                    f"{_clip_text_for_guard(left_clip)} | "
                    f"{_clip_text_for_guard(right_clip)}"
                ),
                "suggested_action": suggested_action,
                "action": dict(suggested_action),
            }
            if action_type == "trim_end":
                finding.update(
                    {
                        "clip_id": left_id,
                        "trim_end_before_word_index": trim_position,
                        "expected_end_before_word": trim_expected,
                        "trim_end": {
                            "clip_id": left_id,
                            "trim_end_before_word_index": trim_position,
                            "expected_end_before_word": trim_expected,
                            "force": True,
                        },
                    }
                )
            findings.append(finding)
            break
    return findings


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


def _candidate_parent_clip_ids(candidate: Any) -> set[Any]:
    parent_ids: set[Any] = set()
    for field_name in (
        "source_clip_id",
        "parent_clip_id",
        "origin_clip_id",
        "original_clip_id",
        "internal_restart_clip_id",
    ):
        value = _field(candidate, field_name)
        if value is not None:
            parent_ids.add(value)
    return parent_ids


def _reference_tokens(
    kept_clips: Sequence[Any],
    *,
    candidate_start: int,
    candidate_end: int,
    candidate_id: Any,
    candidate_clip: Any,
    parent_clip_ids: Collection[Any],
    min_token_len: int,
) -> set[str]:
    window = int(round(UNIQUE_WORD_WINDOW_SEC * SAMPLE_RATE))
    reference: set[str] = set()
    for clip in kept_clips:
        other_id = _clip_id(clip)
        same_candidate_object = clip is candidate_clip
        if same_candidate_object:
            continue
        same_clip_remainder = (
            candidate_id is not None and other_id == candidate_id
        ) or (other_id is not None and other_id in parent_clip_ids)
        kind = str(_field(clip, "kind", "speech") or "speech")
        if kind == "non_speech_audio" and not same_clip_remainder:
            continue
        other_start, other_end = _clip_window(clip)
        if same_clip_remainder:
            reference.update(_clip_tokens(clip, min_token_len=min_token_len))
            continue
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
    drop_reasons: Mapping[Any, str] | Collection[Any] | None = None,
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
    if drop_reasons is not None:
        if isinstance(drop_reasons, Mapping):
            bypass_ids.extend(
                key
                for key, reason in drop_reasons.items()
                if str(reason or "").strip()
            )
        else:
            bypass_ids.extend(drop_reasons)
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
            candidate_clip=clip,
            parent_clip_ids=_candidate_parent_clip_ids(clip),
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
