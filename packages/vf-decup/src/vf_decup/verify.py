"""Read-only acoustic audit and surgical micro-verify for vf_decup v6.0."""

from __future__ import annotations

import hashlib
import json
import re
import threading
import time
from bisect import bisect_left
from collections.abc import Callable, Sequence
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

import numpy as np
from vf_core.ctc_utils import fold_text_for_ctc
from vf_core.decup_guards import is_cough_or_vocal_noise_clip
from vf_core.workspace import write_text_atomic

from . import asr, models
from .acoustic import (
    BIN_SAMPLES_16K,
    compute_rms_and_hf_10ms,
    estimate_hf_noise_floor_db,
    estimate_noise_floor_db,
    find_true_runs,
)
from .graph import _VOCAL_NOISE_TOKENS as _GRAPH_VOCAL_NOISE_TOKENS
from .graph import STOPWORDS as _GRAPH_STOPWORDS
from .graph import _is_enumeration_pair
from .models import (
    SAMPLE_RATE,
    CutPlan,
    VerifySummary,
    WordGraph,
)

detect_cuda_available = asr.detect_cuda_available
_MODEL_KEEP_LOADED = False
_VERIFY_KEPT_MODEL_CACHE: dict[tuple[object, ...], Any] = {}
_VERIFY_MODEL_LOCK = threading.Lock()

VERIFY_SAMPLE_RATE = 16000
SEAM_WINDOW_HALF_SEC = 1.5
FULL_VERIFY_CHUNK_SEC = 25.0
DEAD_RMS_MARGIN_DB = 6.0
DEAD_SILENCE_MIN_SEC = 0.70
SEAM_RISKY_TOLERANCE_SEC = 0.35
WINDOW_MERGE_TOLERANCE_SEC = 0.25
_WORD_RE = re.compile(r"[a-z0-9]+")
_STUTTER_STOPWORDS = frozenset(
    {"que", "muito", "bem", "mais", "ja", "devagar", "pouco", "nao", "sem", "nem", "nunca"}
)


def adaptive_dead_silence_threshold_db(noise_floor_db: float) -> float:
    """Match the Golden adaptive silence floor (clamped to -55..-35 dB)."""
    floor = float(noise_floor_db)
    if not np.isfinite(floor):
        floor = -55.0
    return round(max(-55.0, min(-35.0, floor + DEAD_RMS_MARGIN_DB)), 3)


def _fold(text: str) -> str:
    return fold_text_for_ctc(str(text))


def _tokens(text: str) -> list[str]:
    return _WORD_RE.findall(_fold(text))


def compute_plan_signature(plan: CutPlan) -> str:
    """Return a deterministic SHA-256 of plan version and cut segments."""
    payload = {
        "version": plan.version,
        "segments": [
            {
                "source_in_frame": segment.source_in_frame,
                "source_out_frame": segment.source_out_frame,
                "audio_source_in_sample": segment.audio_source_in_sample,
                "audio_source_out_sample": segment.audio_source_out_sample,
                "fade_in_samples": segment.fade_in_samples,
                "fade_out_samples": segment.fade_out_samples,
                "force_fade_in": segment.force_fade_in,
                "force_fade_out": segment.force_fade_out,
            }
            for segment in plan.segments
        ],
    }
    encoded = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _sample_16k(sample_48k: int, audio_size: int) -> int:
    converted = int(round(sample_48k * VERIFY_SAMPLE_RATE / SAMPLE_RATE))
    return max(0, min(converted, audio_size))


def _apply_linear_fades(
    chunk: np.ndarray,
    *,
    fade_in_samples: int,
    fade_out_samples: int,
) -> np.ndarray:
    result = np.asarray(chunk, dtype=np.float32).copy()
    size = result.size
    if size <= 0:
        return result
    fade_in = min(
        max(0, int(round(fade_in_samples * VERIFY_SAMPLE_RATE / SAMPLE_RATE))),
        size,
    )
    fade_out = min(
        max(0, int(round(fade_out_samples * VERIFY_SAMPLE_RATE / SAMPLE_RATE))),
        size - fade_in if size > fade_in else size,
    )
    if fade_in > 0:
        ramp = np.linspace(0.0, 1.0, fade_in, dtype=np.float32)
        result[:fade_in] *= ramp
    if fade_out > 0:
        ramp = np.linspace(1.0, 0.0, fade_out, dtype=np.float32)
        result[size - fade_out :] *= ramp
    return result


def render_edited_audio_16k(
    plan: CutPlan,
    audio_16k: np.ndarray,
) -> tuple[np.ndarray, list[dict[str, object]]]:
    """Concatenate edited audio applying linear fades and returning seams."""
    audio = np.asarray(audio_16k, dtype=np.float32)
    if audio.ndim != 1:
        raise ValueError("audio_16k must be one-dimensional")
    parts: list[np.ndarray] = []
    segment_specs: list[tuple[Any, int]] = []
    for segment in plan.segments:
        start = _sample_16k(segment.audio_source_in_sample, audio.size)
        end = _sample_16k(segment.audio_source_out_sample, audio.size)
        if end <= start:
            continue
        chunk = _apply_linear_fades(
            audio[start:end],
            fade_in_samples=segment.fade_in_samples,
            fade_out_samples=segment.fade_out_samples,
        )
        parts.append(chunk)
        segment_specs.append((segment, chunk.size))
    if not parts:
        return np.empty(0, dtype=np.float32), []

    rendered = np.ascontiguousarray(np.concatenate(parts), dtype=np.float32)
    seams: list[dict[str, object]] = []
    cumulative = 0
    previous_clip_id = ""
    previous_segment = None
    for index, (segment, size) in enumerate(segment_specs):
        if index > 0 and previous_segment is not None:
            seam_edit_sec = cumulative / VERIFY_SAMPLE_RATE
            risky = bool(
                previous_segment.force_fade_out
                or segment.force_fade_in
                or any(
                    abs(item.edit_sec - seam_edit_sec) <= SEAM_RISKY_TOLERANCE_SEC
                    or item.clip_id in {previous_clip_id, segment.clip_id}
                    for item in plan.risky_cuts
                )
            )
            seams.append(
                {
                    "seam_edit_sec": round(seam_edit_sec, 6),
                    "left_clip_id": previous_clip_id,
                    "right_clip_id": segment.clip_id,
                    "risky": risky,
                }
            )
        cumulative += size
        previous_clip_id = segment.clip_id
        previous_segment = segment
    return rendered, seams


def detect_dead_silences(
    edited_audio_16k: np.ndarray,
    *,
    noise_floor_db: float,
    hf_floor_db: float,
    max_allowed_silence_ms: int,
) -> list[dict[str, object]]:
    """Scan 100% of edited audio for continuous dead silences in both bands."""
    _ = hf_floor_db
    if max_allowed_silence_ms <= 0:
        raise ValueError("max_allowed_silence_ms must be positive")
    audio = np.asarray(edited_audio_16k, dtype=np.float32)
    if audio.ndim != 1:
        raise ValueError("audio_16k must be one-dimensional")
    if not bool(np.isfinite(audio).all()):
        audio = np.nan_to_num(audio, nan=0.0, posinf=0.0, neginf=0.0)
    if audio.size < BIN_SAMPLES_16K:
        return []
    rms, hf_rms = compute_rms_and_hf_10ms(audio)
    size = min(rms.size, hf_rms.size)
    if size == 0:
        return []
    rms = rms[:size]
    threshold_db = adaptive_dead_silence_threshold_db(noise_floor_db)
    silent = rms <= threshold_db
    min_bins = max(1, int(round(max_allowed_silence_ms / 10.0)))
    dead: list[dict[str, object]] = []
    for start, end in find_true_runs(silent):
        if end - start < min_bins:
            continue
        start_sec = start * 0.01
        duration_sec = (end - start) * 0.01
        dead.append(
            {
                "edit_sec": round(start_sec, 3),
                "start_sec": round(start_sec, 3),
                "end_sec": round(end * 0.01, 3),
                "duration_sec": round(duration_sec, 3),
            }
        )
    return dead


def _segment_edit_windows(
    plan: CutPlan,
    audio_size_16k: int,
) -> list[tuple[Any, float, float]]:
    windows: list[tuple[Any, float, float]] = []
    cursor = 0
    for segment in plan.segments:
        start = _sample_16k(segment.audio_source_in_sample, audio_size_16k)
        end = _sample_16k(segment.audio_source_out_sample, audio_size_16k)
        if end <= start:
            continue
        window_start_sec = cursor / VERIFY_SAMPLE_RATE
        cursor += end - start
        windows.append(
            (segment, window_start_sec, cursor / VERIFY_SAMPLE_RATE)
        )
    return windows


def _source_sample_for_edit_sec(
    segment: Any,
    window_start_sec: float,
    edit_sec: float,
) -> int:
    local_sec = max(0.0, float(edit_sec) - window_start_sec)
    source_start = int(segment.audio_source_in_sample)
    source_end = int(segment.audio_source_out_sample)
    due = int(round(source_start + local_sec * SAMPLE_RATE))
    if source_end > source_start:
        return max(source_start, min(due, source_end))
    return max(0, due)


def _dead_silence_payload(
    *,
    segment: Any,
    edit_start_sec: float,
    edit_end_sec: float,
    source_start_sample: int,
    source_end_sample: int,
) -> dict[str, object]:
    source_start_sec = round(source_start_sample / SAMPLE_RATE, 6)
    source_end_sec = round(source_end_sample / SAMPLE_RATE, 6)
    edited_start_sec = round(edit_start_sec, 3)
    edited_end_sec = round(edit_end_sec, 3)
    return {
        "edit_sec": edited_start_sec,
        "start_sec": edited_start_sec,
        "end_sec": edited_end_sec,
        "edited_start_sec": edited_start_sec,
        "edited_end_sec": edited_end_sec,
        "duration_sec": round(max(0.0, edit_end_sec - edit_start_sec), 3),
        "segment_id": str(segment.clip_id),
        "source_start_sec": source_start_sec,
        "source_end_sec": source_end_sec,
        "source_start_sample": int(source_start_sample),
        "source_end_sample": int(source_end_sample),
        "discard_range_suggestion": [source_start_sec, source_end_sec],
    }


def _split_dead_silence_segment(
    *,
    segment: Any,
    window_start_sec: float,
    window_end_sec: float,
    edit_start_sec: float,
    edit_end_sec: float,
) -> dict[str, object] | None:
    overlap_start = max(edit_start_sec, window_start_sec)
    overlap_end = min(edit_end_sec, window_end_sec)
    if overlap_end <= overlap_start:
        return None
    source_start = _source_sample_for_edit_sec(
        segment,
        window_start_sec,
        overlap_start,
    )
    source_end = _source_sample_for_edit_sec(
        segment,
        window_start_sec,
        overlap_end,
    )
    source_limit = int(segment.audio_source_out_sample)
    if source_end <= source_start and source_start < source_limit:
        source_end = min(source_limit, source_start + 1)
    if source_end <= source_start:
        return None
    return _dead_silence_payload(
        segment=segment,
        edit_start_sec=overlap_start,
        edit_end_sec=overlap_end,
        source_start_sample=source_start,
        source_end_sample=source_end,
    )


def map_dead_silences_to_source(
    dead_silences: Sequence[dict[str, object]],
    plan: CutPlan,
    audio_size_16k: int,
) -> list[dict[str, object]]:
    """Map edited-timeline dead silences back to exact source intervals."""
    windows = _segment_edit_windows(plan, audio_size_16k)
    mapped: list[dict[str, object]] = []
    for item in dead_silences:
        start_sec = float(
            item.get("edited_start_sec", item.get("start_sec", 0.0)) or 0.0
        )
        end_sec = float(
            item.get("edited_end_sec", item.get("end_sec", 0.0)) or 0.0
        )
        if end_sec <= start_sec:
            start_sec = float(item.get("edit_sec", start_sec) or 0.0)
            end_sec = start_sec + max(
                0.0, float(item.get("duration_sec", 0.0) or 0.0)
            )
        if end_sec <= start_sec:
            continue
        pieces: list[dict[str, object]] = []
        for segment, window_start_sec, window_end_sec in windows:
            piece = _split_dead_silence_segment(
                segment=segment,
                window_start_sec=window_start_sec,
                window_end_sec=window_end_sec,
                edit_start_sec=start_sec,
                edit_end_sec=end_sec,
            )
            if piece is not None:
                pieces.append(piece)
        if pieces:
            mapped.extend(pieces)
            continue
        source_start = max(0, int(round(start_sec * SAMPLE_RATE)))
        source_end = max(source_start + 1, int(round(end_sec * SAMPLE_RATE)))
        fallback_segment = plan.segments[0] if plan.segments else None
        source_start_sec = round(source_start / SAMPLE_RATE, 6)
        source_end_sec = round(source_end / SAMPLE_RATE, 6)
        mapped.append(
            {
                "edit_sec": round(start_sec, 3),
                "start_sec": round(start_sec, 3),
                "end_sec": round(end_sec, 3),
                "edited_start_sec": round(start_sec, 3),
                "edited_end_sec": round(end_sec, 3),
                "duration_sec": round(end_sec - start_sec, 3),
                "segment_id": (
                    str(fallback_segment.clip_id)
                    if fallback_segment is not None
                    else ""
                ),
                "source_start_sec": source_start_sec,
                "source_end_sec": source_end_sec,
                "source_start_sample": source_start,
                "source_end_sample": source_end,
                "discard_range_suggestion": [source_start_sec, source_end_sec],
            }
        )
    return mapped


def _interval_lookup(
    intervals: Sequence[tuple[int, int]],
) -> tuple[list[int], list[int]]:
    ordered = sorted((int(start), int(end)) for start, end in intervals)
    starts = [start for start, _end in ordered]
    prefix_max_end: list[int] = []
    running_max: int | None = None
    for _start, end in ordered:
        running_max = end if running_max is None else max(running_max, end)
        prefix_max_end.append(running_max)
    return starts, prefix_max_end


def _intervals_overlap(
    lookup: tuple[list[int], list[int]],
    low: int,
    high: int,
) -> bool:
    starts, prefix_max_end = lookup
    limit = bisect_left(starts, high)
    if limit <= 0:
        return False
    return prefix_max_end[limit - 1] > low


def _risky_seams(
    plan: CutPlan,
    graph: WordGraph,
    seams: Sequence[dict[str, object]],
) -> set[int]:
    risky_indices: set[int] = set()
    segments_by_clip = {segment.clip_id: segment for segment in plan.segments}
    dropped_clip_ids = set(plan.dropped_clip_ids)
    dropped_word_ids = set(plan.dropped_word_ids)
    retake_clip_ids = {
        clip.clip_id
        for clip in graph.clips
        if "RETAKE_CANDIDATE" in clip.flags
    }
    retake_words = {
        word.word_id
        for word in graph.words
        if "RETAKE_CANDIDATE" in word.flags
    }
    trim_clip_ids = {trim.clip_id for trim in plan.applied_trims}
    trim_words = [
        word
        for word in graph.words
        if (
            word.dropped
            and (
                word.drop_reason in {"trim", "range"}
                or word.clip_id in trim_clip_ids
            )
        )
        or word.word_id in dropped_word_ids
    ]
    trim_lookup = _interval_lookup(
        [
            (word.acoustic_start_sample, word.acoustic_end_sample)
            for word in trim_words
        ]
    )
    retake_dropped_clip_ids = {
        word.clip_id
        for word in graph.words
        if word.word_id in retake_words and word.dropped
    }
    dropped_retake_clips = [
        clip
        for clip in graph.clips
        if clip.clip_id in retake_clip_ids
        and (
            clip.clip_id in dropped_clip_ids
            or clip.clip_id in retake_dropped_clip_ids
        )
    ]
    dropped_retake_clip_lookup = _interval_lookup(
        [(clip.start_sample, clip.end_sample) for clip in dropped_retake_clips]
    )
    dropped_retake_word_lookup = _interval_lookup(
        [
            (word.acoustic_start_sample, word.acoustic_end_sample)
            for word in graph.words
            if word.word_id in retake_words and word.dropped
        ]
    )
    risky_by_clip = {item.clip_id for item in plan.risky_cuts}
    risky_edit_secs = sorted(item.edit_sec for item in plan.risky_cuts)
    risky_edit_count = len(risky_edit_secs)

    def _risk_near(seam_sec: float) -> bool:
        index = bisect_left(risky_edit_secs, seam_sec)
        if (
            index < risky_edit_count
            and abs(risky_edit_secs[index] - seam_sec)
            <= SEAM_RISKY_TOLERANCE_SEC
        ):
            return True
        if (
            index > 0
            and abs(risky_edit_secs[index - 1] - seam_sec)
            <= SEAM_RISKY_TOLERANCE_SEC
        ):
            return True
        return False

    for index, seam in enumerate(seams):
        seam_sec = float(seam["seam_edit_sec"])
        left_clip_id = seam["left_clip_id"]
        right_clip_id = seam["right_clip_id"]
        left = segments_by_clip.get(str(left_clip_id))
        right = segments_by_clip.get(str(right_clip_id))
        risky = False
        if left is not None and right is not None:
            if left.force_fade_out or right.force_fade_in:
                risky = True
        if not risky and plan.risky_cuts:
            if (
                left_clip_id in risky_by_clip
                or right_clip_id in risky_by_clip
                or _risk_near(seam_sec)
            ):
                risky = True
        if not risky and plan.applied_trims and not trim_words:
            risky = True
        if not risky and left is not None and right is not None:
            gap_start = left.audio_source_out_sample
            gap_end = right.audio_source_in_sample
            low = min(gap_start, gap_end) - 4800
            high = max(gap_start, gap_end) + 4800
            if _intervals_overlap(trim_lookup, low, high):
                risky = True
            if not risky:
                clip_low = min(gap_start, gap_end) - 48000
                clip_high = max(gap_start, gap_end) + 48000
                if _intervals_overlap(
                    dropped_retake_clip_lookup,
                    clip_low,
                    clip_high,
                ):
                    risky = True
            if not risky:
                low_gap = min(gap_start, gap_end) - 48000
                high_gap = max(gap_start, gap_end) + 48000
                if _intervals_overlap(
                    dropped_retake_word_lookup,
                    low_gap,
                    high_gap,
                ):
                    risky = True
        if risky:
            risky_indices.add(index)
    return risky_indices


def _select_windows(
    plan: CutPlan,
    graph: WordGraph,
    rendered: np.ndarray,
    seams: Sequence[dict[str, object]],
    *,
    full_verify: bool,
) -> list[tuple[int, int]]:
    total = int(rendered.size)
    if total <= 0:
        return []
    if full_verify:
        chunk = max(1, int(round(FULL_VERIFY_CHUNK_SEC * VERIFY_SAMPLE_RATE)))
        return [
            (start, min(total, start + chunk))
            for start in range(0, total, chunk)
            if min(total, start + chunk) > start
        ]
    risky_indices = _risky_seams(plan, graph, seams)
    if not risky_indices:
        return []
    half = int(round(SEAM_WINDOW_HALF_SEC * VERIFY_SAMPLE_RATE))
    tolerance = int(round(WINDOW_MERGE_TOLERANCE_SEC * VERIFY_SAMPLE_RATE))
    intervals: list[tuple[int, int]] = []
    for index in sorted(risky_indices):
        seam_sec = float(seams[index]["seam_edit_sec"])
        center = int(round(seam_sec * VERIFY_SAMPLE_RATE))
        start = max(0, center - half)
        end = min(total, center + half)
        if end <= start:
            continue
        if intervals and start - intervals[-1][1] <= tolerance:
            intervals[-1] = (intervals[-1][0], max(intervals[-1][1], end))
        else:
            intervals.append((start, end))
    return intervals


def _value(obj: object, name: str, default: object = None) -> object:
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


_VERIFY_WINDOW_CACHE_VERSION = "1.0"
_VERIFY_WINDOW_CACHE_NAME = "verify_window_cache.json"
_VERIFY_CHUNKS_CACHE_VERSION = "1.0"
_VERIFY_CHUNKS_CACHE_NAME = "verify_chunks_cache.json"
_VERIFY_CHUNK_CACHE_ALIAS_NAME = "verify_chunk_cache.json"
_VERIFY_CHUNKS_CACHE_NAMES = (
    _VERIFY_CHUNKS_CACHE_NAME,
    _VERIFY_CHUNK_CACHE_ALIAS_NAME,
)


def _window_asr_key(
    language: str,
    model_size: str,
    hotwords: str | None,
) -> str:
    payload = json.dumps(
        [
            str(language or ""),
            str(model_size or ""),
            str(hotwords or ""),
        ],
        ensure_ascii=False,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _window_audio_sha(window_audio: np.ndarray) -> str:
    return hashlib.sha256(
        np.ascontiguousarray(window_audio, dtype=np.float32).tobytes()
    ).hexdigest()


def _window_cache_key(
    audio_sha_prefix: str,
    start_sample: int,
    end_sample: int,
    model_name: str,
) -> str:
    return (
        f"{audio_sha_prefix}:{int(start_sample)}:"
        f"{int(end_sample)}:{model_name}"
    )


def _load_verify_window_cache(
    work: Path,
) -> tuple[dict[str, Any], bool]:
    path = work / _VERIFY_WINDOW_CACHE_NAME
    if not path.is_file():
        return {}, False
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, json.JSONDecodeError):
        return {}, True
    if not isinstance(payload, dict):
        return {}, True
    if not isinstance(payload.get("windows"), dict):
        return {}, True
    return payload, False


def _load_verify_chunks_cache(work: Path) -> dict[str, Any]:
    loaded: dict[str, Any] | None = None
    for name in _VERIFY_CHUNKS_CACHE_NAMES:
        path = work / name
        if not path.is_file():
            continue
        try:
            payload = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError, json.JSONDecodeError):
            return {}
        if not isinstance(payload, dict):
            return {}
        if loaded is None:
            loaded = payload
        elif payload != loaded:
            return {}
    return loaded or {}


def _write_verify_window_caches(
    work: Path,
    payload: dict[str, Any],
) -> None:
    entries = payload.get("windows")
    encoded = (
        json.dumps(
            payload,
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )
        + "\n"
    )
    write_text_atomic(work / _VERIFY_WINDOW_CACHE_NAME, encoded)
    chunks_payload = {
        "version": _VERIFY_CHUNKS_CACHE_VERSION,
        "asr_key": payload.get("asr_key"),
        "plan_signature": str(payload.get("plan_signature") or ""),
        "chunks": entries if isinstance(entries, dict) else {},
    }
    chunks_encoded = (
        json.dumps(
            chunks_payload,
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )
        + "\n"
    )
    for name in _VERIFY_CHUNKS_CACHE_NAMES:
        write_text_atomic(work / name, chunks_encoded)


def _window_cache_entry(
    entries: dict[str, Any],
    *,
    audio_sha_prefix: str,
    start_sample: int,
    end_sample: int,
    model_name: str,
    asr_key: str,
) -> dict[str, Any] | None:
    key = _window_cache_key(
        audio_sha_prefix,
        start_sample,
        end_sample,
        model_name,
    )
    entry = entries.get(key)
    if not isinstance(entry, dict):
        return None
    if entry.get("audio_sha_prefix") != audio_sha_prefix:
        return None
    if int(entry.get("start_sample", -1)) != int(start_sample):
        return None
    if int(entry.get("end_sample", -1)) != int(end_sample):
        return None
    if entry.get("model_name") != model_name:
        return None
    if entry.get("asr_key") != asr_key:
        return None
    return entry


def _cached_window_payload(
    entry: Any,
    window_start_sec: float,
) -> tuple[list[dict[str, object]], list[str]] | None:
    if not isinstance(entry, dict):
        return None
    raw_words = entry.get("words")
    if not isinstance(raw_words, list):
        return None
    words: list[dict[str, object]] = []
    for raw in raw_words:
        if not isinstance(raw, dict):
            continue
        word = str(raw.get("word") or raw.get("text") or "").strip()
        if not word:
            continue
        try:
            rel_start = float(raw.get("rel_start_sec", 0.0) or 0.0)
            rel_end = float(raw.get("rel_end_sec", rel_start) or rel_start)
        except (TypeError, ValueError):
            continue
        if not np.isfinite(rel_start) or not np.isfinite(rel_end):
            continue
        words.append(
            {
                "word": word,
                "start_sec": round(window_start_sec + rel_start, 3),
                "end_sec": round(window_start_sec + rel_end, 3),
            }
        )
    raw_texts = entry.get("texts")
    if isinstance(raw_texts, list):
        texts = [str(item) for item in raw_texts if str(item)]
    else:
        text = str(entry.get("text") or "")
        texts = [text] if text else []
    return words, texts


def _transcribe_windows(
    windows: Sequence[tuple[int, int]],
    rendered: np.ndarray,
    *,
    plan: CutPlan | None,
    language: str,
    model_size: str,
    hotwords: str | None,
    model_factory: Callable[..., Any] | None,
    keep_model_loaded: bool = False,
    work_dir: Path | None = None,
    force_verify: bool = False,
    stats_out: dict[str, int] | None = None,
) -> tuple[list[dict[str, object]], list[str]]:
    if stats_out is not None:
        stats_out["reused"] = 0
        stats_out["transcribed"] = 0
    if not windows:
        return [], []
    work_path = Path(work_dir) if work_dir is not None else None
    asr_key = _window_asr_key(language, model_size, hotwords)
    plan_signature = (
        compute_plan_signature(plan) if plan is not None else ""
    )
    window_cache_entries: dict[str, Any] = {}
    bypass_cache = False
    if work_path is not None:
        loaded_windows, window_corrupt = _load_verify_window_cache(work_path)
        if window_corrupt:
            bypass_cache = True
        else:
            same_cache = (
                loaded_windows.get("version")
                == _VERIFY_WINDOW_CACHE_VERSION
                and loaded_windows.get("asr_key") == asr_key
                and isinstance(loaded_windows.get("windows"), dict)
            )
            if same_cache:
                window_cache_entries = dict(
                    loaded_windows.get("windows") or {}
                )
                if (
                    force_verify
                    and plan_signature
                    and str(loaded_windows.get("plan_signature") or "")
                    == plan_signature
                ):
                    bypass_cache = True
            if not bypass_cache and work_path is not None:
                chunks_present = any(
                    (work_path / name).is_file()
                    for name in _VERIFY_CHUNKS_CACHE_NAMES
                )
                chunks_cache = _load_verify_chunks_cache(work_path)
                chunks_valid = (
                    chunks_cache.get("version")
                    == _VERIFY_CHUNKS_CACHE_VERSION
                    and chunks_cache.get("asr_key") == asr_key
                )
                if chunks_present and not chunks_valid:
                    window_cache_entries = {}
                    bypass_cache = True
    hashes = [
        _window_audio_sha(rendered[start:end])
        for start, end in windows
    ]
    per_window: list[
        tuple[list[dict[str, object]], list[str]] | None
    ] = [None] * len(windows)
    dirty: list[int] = []
    reused = 0
    for index, (start, end) in enumerate(windows):
        if bypass_cache:
            dirty.append(index)
            continue
        sha = hashes[index]
        entry = _window_cache_entry(
            window_cache_entries,
            audio_sha_prefix=sha[:16],
            start_sample=start,
            end_sample=end,
            model_name=model_size,
            asr_key=asr_key,
        )
        cached = (
            _cached_window_payload(
                entry,
                start / VERIFY_SAMPLE_RATE,
            )
            if entry is not None
            else None
        )
        if cached is None:
            dirty.append(index)
            continue
        per_window[index] = cached
        reused += 1
    transcribed: dict[
        int, tuple[list[dict[str, object]], list[str]]
    ] = {}
    if dirty:
        requested_device = "cuda" if detect_cuda_available() else "cpu"
        compute_type = "float16" if requested_device == "cuda" else "int8"
        model_key = (
            model_size,
            requested_device,
            compute_type,
            id(model_factory) if model_factory is not None else None,
        )
        model = None
        if keep_model_loaded:
            with _VERIFY_MODEL_LOCK:
                model = _VERIFY_KEPT_MODEL_CACHE.get(model_key)
        if model is None:
            model = asr._transcription_model(
                model_size,
                device=requested_device,
                compute_type=compute_type,
                model_factory=model_factory,
            )
            if keep_model_loaded:
                with _VERIFY_MODEL_LOCK:
                    _VERIFY_KEPT_MODEL_CACHE[model_key] = model
        for index in dirty:
            start, end = windows[index]
            window_audio = rendered[start:end]
            if window_audio.size == 0:
                transcribed[index] = ([], [])
                continue
            candidates: dict[str, object] = {
                "language": language or None,
                "word_timestamps": True,
                "condition_on_previous_text": False,
            }
            if hotwords:
                candidates["hotwords"] = hotwords
            kwargs = asr._supported_transcribe_kwargs(
                model.transcribe,
                candidates,
            )
            segments, _info = model.transcribe(window_audio, **kwargs)
            window_offset_sec = start / VERIFY_SAMPLE_RATE
            window_heard: list[dict[str, object]] = []
            window_texts: list[str] = []
            relative_words: list[dict[str, object]] = []
            for segment in segments:
                text = str(_value(segment, "text", "") or "").strip()
                if text:
                    window_texts.append(text)
                seg_start_raw = _value(segment, "start", 0.0) or 0.0
                try:
                    seg_start = float(seg_start_raw)
                except (TypeError, ValueError):
                    seg_start = 0.0
                if not np.isfinite(seg_start):
                    seg_start = 0.0
                raw_segment_words = (
                    _value(segment, "words", None) or []
                )
                for raw_word in raw_segment_words:
                    word = str(
                        _value(raw_word, "word", "") or ""
                    ).strip()
                    if not word:
                        continue
                    raw_word_start = _value(
                        raw_word,
                        "start",
                        seg_start,
                    )
                    if not raw_word_start:
                        word_start = seg_start
                    else:
                        try:
                            parsed_word_start = float(raw_word_start)
                        except (TypeError, ValueError):
                            parsed_word_start = seg_start
                        word_start = (
                            parsed_word_start
                            if np.isfinite(parsed_word_start)
                            else seg_start
                        )
                    raw_word_end = _value(
                        raw_word,
                        "end",
                        word_start,
                    )
                    if not raw_word_end:
                        word_end = word_start
                    else:
                        try:
                            parsed_word_end = float(raw_word_end)
                        except (TypeError, ValueError):
                            word_end = word_start
                        word_end = (
                            parsed_word_end
                            if np.isfinite(parsed_word_end)
                            else word_start
                        )
                    window_heard.append(
                        {
                            "word": word,
                            "start_sec": round(
                                window_offset_sec + word_start,
                                3,
                            ),
                            "end_sec": round(
                                window_offset_sec + word_end,
                                3,
                            ),
                        }
                    )
                    relative_words.append(
                        {
                            "word": word,
                            "rel_start_sec": round(word_start, 3),
                            "rel_end_sec": round(word_end, 3),
                        }
                    )
                if not raw_segment_words:
                    for token in _tokens(text):
                        window_heard.append(
                            {
                                "word": token,
                                "start_sec": round(
                                    window_offset_sec + seg_start,
                                    3,
                                ),
                                "end_sec": round(
                                    window_offset_sec + seg_start,
                                    3,
                                ),
                            }
                        )
                        relative_words.append(
                            {
                                "word": token,
                                "rel_start_sec": round(seg_start, 3),
                                "rel_end_sec": round(seg_start, 3),
                            }
                        )
            transcribed[index] = (window_heard, window_texts)
            if work_path is not None:
                sha = hashes[index]
                window_cache_entries[
                    _window_cache_key(
                        sha[:16],
                        start,
                        end,
                        model_size,
                    )
                ] = {
                    "audio_sha_prefix": sha[:16],
                    "start_sample": int(start),
                    "end_sample": int(end),
                    "model_name": model_size,
                    "asr_key": asr_key,
                    "words": relative_words,
                    "text": " ".join(window_texts),
                    "texts": list(window_texts),
                }
    heard: list[dict[str, object]] = []
    texts: list[str] = []
    for index in range(len(windows)):
        result = per_window[index]
        if result is None:
            result = transcribed.get(index, ([], []))
        window_words, window_texts = result
        heard.extend(dict(item) for item in window_words)
        texts.extend(str(item) for item in window_texts)
    if stats_out is not None:
        stats_out["reused"] = reused
        stats_out["transcribed"] = len(dirty)
    if work_path is not None and (
        dirty or plan_signature or window_cache_entries
    ):
        _write_verify_window_caches(
            work_path,
            {
                "version": _VERIFY_WINDOW_CACHE_VERSION,
                "asr_key": asr_key,
                "plan_signature": plan_signature,
                "windows": window_cache_entries,
            },
        )
    return heard, texts


def _clip_id_confirmation_candidates(value: object) -> set[str]:
    if isinstance(value, bool) or value is None:
        return set()
    if isinstance(value, (int, float)):
        number = float(value)
        candidates = {
            str(value),
            f"{number:.3f}",
            f"{number:.2f}",
            str(int(number)) if number.is_integer() else str(number),
        }
        return {item.strip().lower() for item in candidates if item}
    text = str(value).strip().lower()
    if not text:
        return set()
    candidates = {text}
    if text.isdigit():
        candidates.add(str(int(text)))
    elif len(text) >= 2 and text[-1].isdigit():
        digits = "".join(
            character
            for character in text
            if character.isdigit()
        )
        if digits and text.rstrip("0123456789").endswith("s"):
            candidates.add(str(int(digits)))
    return candidates


def _item_confirmation_candidates(
    item: dict[str, object],
) -> set[str]:
    candidates: set[str] = set()
    raw_clip_ids = item.get("clip_ids")
    if isinstance(raw_clip_ids, list):
        for clip_id in raw_clip_ids:
            candidates.update(
                _clip_id_confirmation_candidates(clip_id)
            )
    for key in (
        "clip_id",
        "item_id",
        "window_key",
        "window_id",
        "id",
        "start_sec",
        "end_sec",
        "edit_sec",
    ):
        if key in item:
            candidates.update(
                _clip_id_confirmation_candidates(item.get(key))
            )
    start = item.get("start_sec", item.get("edit_sec"))
    end = item.get("end_sec", item.get("edit_sec"))
    if isinstance(start, (int, float)) and isinstance(
        end, (int, float)
    ):
        start_f = float(start)
        end_f = float(end)
        for separator in ("..", "-", "_", ":"):
            candidates.add(
                f"{start_f:.3f}{separator}{end_f:.3f}".lower()
            )
            candidates.add(
                f"{start_f:.2f}{separator}{end_f:.2f}".lower()
            )
    return {item for item in candidates if item}


def _confirmation_value_candidates(value: object) -> set[str]:
    if isinstance(value, str) and ".." in value:
        left, _, right = value.partition("..")
        candidates = _clip_id_confirmation_candidates(value)
        candidates.update(_clip_id_confirmation_candidates(left))
        candidates.update(_clip_id_confirmation_candidates(right))
        return candidates
    if isinstance(value, str) and "-" in value:
        left, _, right = value.partition("-")
        if left.strip() and right.strip():
            candidates = _clip_id_confirmation_candidates(value)
            candidates.update(_clip_id_confirmation_candidates(left))
            candidates.update(_clip_id_confirmation_candidates(right))
            return candidates
    return _clip_id_confirmation_candidates(value)


def item_matches_confirmation(
    item: dict[str, object],
    confirmed_values: Sequence[object],
) -> bool:
    item_candidates = _item_confirmation_candidates(item)
    if not item_candidates:
        return False
    for value in confirmed_values:
        candidates = _confirmation_value_candidates(value)
        if item_candidates & candidates:
            return True
    return False


def split_verify_repetitions(
    plan: CutPlan,
    *,
    confirm_verify_all: bool = False,
) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    summary = plan.verify_summary
    if summary is None:
        return [], []
    confirmed_values = list(plan.confirm_verify_clip_ids)
    confirm_all = bool(
        confirm_verify_all
        or getattr(plan, "confirm_verify_all", False)
    )
    pending: list[dict[str, object]] = []
    confirmed: list[dict[str, object]] = []
    for item in summary.heard_repetitions:
        if (
            item.get("autocorrection") is True
            and item.get("discard_range_suggestion")
        ):
            pending.append(item)
            continue
        if confirm_all or item_matches_confirmation(
            item, confirmed_values
        ):
            confirmed.append(item)
        else:
            pending.append(item)
    return pending, confirmed


_split_verify_repetitions = split_verify_repetitions


def _segment_edit_ranges(plan: CutPlan) -> list[tuple[float, float, str]]:
    ranges: list[tuple[float, float, str]] = []
    for segment in plan.segments:
        start = float(segment.audio_timeline_in_sample) / SAMPLE_RATE
        end = float(segment.audio_timeline_out_sample) / SAMPLE_RATE
        if end <= start:
            start = (
                float(
                    models_frame_to_sample(
                        segment.timeline_in_frame,
                        plan.media.fps_num,
                        plan.media.fps_den,
                    )
                )
                / SAMPLE_RATE
            )
            end = (
                float(
                    models_frame_to_sample(
                        segment.timeline_out_frame,
                        plan.media.fps_num,
                        plan.media.fps_den,
                    )
                )
                / SAMPLE_RATE
            )
        if end > start:
            ranges.append((start, end, str(segment.clip_id)))
    return ranges


def models_frame_to_sample(
    frame: int,
    fps_num: int,
    fps_den: int,
) -> int:
    if fps_num <= 0 or fps_den <= 0:
        return 0
    return models.frame_to_sample(int(frame), fps_num, fps_den, SAMPLE_RATE)


def _active_clip_ids_between(
    edit_ranges: Sequence[tuple[float, float, str]],
    start_sec: float,
    end_sec: float,
) -> list[str]:
    if not edit_ranges:
        return []
    low = min(start_sec, end_sec)
    high = max(start_sec, end_sec)
    ids: list[str] = []
    for start, end, clip_id in edit_ranges:
        if end <= low or start >= high:
            continue
        if clip_id not in ids:
            ids.append(clip_id)
    if ids:
        return ids
    midpoint = (low + high) / 2.0
    nearest: tuple[float, str] | None = None
    for start, end, clip_id in edit_ranges:
        distance = (
            start - midpoint
            if midpoint < start
            else midpoint - end
            if midpoint > end
            else 0.0
        )
        if nearest is None or distance < nearest[0]:
            nearest = (distance, clip_id)
    return [nearest[1]] if nearest is not None else []


def _edit_sec_to_source_sec(plan: CutPlan, edit_sec: float) -> float:
    target = max(0.0, float(edit_sec))
    for segment in plan.segments:
        timeline_in = float(segment.audio_timeline_in_sample) / SAMPLE_RATE
        timeline_out = float(segment.audio_timeline_out_sample) / SAMPLE_RATE
        if timeline_out <= timeline_in:
            continue
        if timeline_in - 1e-6 <= target <= timeline_out + 1e-6:
            local = max(0.0, min(target - timeline_in, timeline_out - timeline_in))
            return float(segment.audio_source_in_sample) / SAMPLE_RATE + local
    return target


def _source_range_payload(
    plan: CutPlan,
    start_sec: float,
    end_sec: float,
) -> dict[str, object]:
    low = max(0.0, min(float(start_sec), float(end_sec)))
    high = max(low, max(float(start_sec), float(end_sec)))
    source_start = _edit_sec_to_source_sec(plan, low)
    source_end = _edit_sec_to_source_sec(plan, high)
    if source_end <= source_start:
        source_end = source_start + max(0.02, high - low)
    duration = max(0.02, float(plan.media.duration_sec))
    source_start = max(0.0, min(source_start, duration - 0.001))
    source_end = max(source_start + 0.001, min(source_end, duration))
    return {
        "source_start_sec": round(source_start, 6),
        "source_end_sec": round(source_end, 6),
        "source_start_sample": int(round(source_start * SAMPLE_RATE)),
        "source_end_sample": int(round(source_end * SAMPLE_RATE)),
    }


def _heard_item(
    items: list[dict[str, object]],
    edit_ranges: Sequence[tuple[float, float, str]],
    confirmed_values: Sequence[object],
    kind: str,
    phrase: str,
    edit_sec: float,
    start_sec: float,
    end_sec: float,
    *,
    plan: CutPlan | None = None,
    autocorrection: bool = False,
) -> dict[str, object]:
    clip_ids = _active_clip_ids_between(edit_ranges, start_sec, end_sec)
    start_rounded = round(float(start_sec), 3)
    end_rounded = round(max(float(end_sec), float(start_sec)), 3)
    item: dict[str, object] = {
        "kind": kind,
        "words": phrase,
        "snippet": phrase,
        "edit_sec": round(edit_sec, 3),
        "start_sec": start_rounded,
        "end_sec": end_rounded,
        "edited_start_sec": start_rounded,
        "edited_end_sec": end_rounded,
        "clip_ids": clip_ids,
        "window_id": f"{start_rounded:.3f}..{end_rounded:.3f}",
        "window_key": f"{start_rounded:.3f}..{end_rounded:.3f}",
        "autocorrection": autocorrection,
        "suggested_action": {"inspect_edit_sec": round(edit_sec, 3)},
    }
    if plan is not None:
        item.update(_source_range_payload(plan, start_sec, end_sec))
    item["item_id"] = len(items) + 1
    item["status"] = (
        "confirmed"
        if item_matches_confirmation(item, confirmed_values)
        else "pending"
    )
    return item


def _append_consecutive_heard_repetitions(
    items: list[dict[str, object]],
    heard: Sequence[dict[str, object]],
    flat_tokens: Sequence[str],
    plan: CutPlan,
    edit_ranges: Sequence[tuple[float, float, str]],
    confirmed_values: Sequence[object],
) -> None:
    for index in range(1, len(heard)):
        token = flat_tokens[index]
        if not token or token != flat_tokens[index - 1]:
            continue
        edit_sec = float(heard[index].get("start_sec", 0.0) or 0.0)
        previous_sec = float(
            heard[index - 1].get("start_sec", edit_sec) or edit_sec
        )
        previous_end = float(
            heard[index - 1].get("end_sec", previous_sec) or previous_sec
        )
        end_sec = float(heard[index].get("end_sec", edit_sec) or edit_sec)
        phrase = f"{heard[index - 1]['word']} {heard[index]['word']}"
        item = _heard_item(
            items,
            edit_ranges,
            confirmed_values,
            "consecutive_word",
            phrase,
            edit_sec,
            previous_sec,
            max(end_sec, edit_sec),
            plan=plan,
        )
        first_end = max(previous_end, previous_sec + 0.02)
        source_fields = _source_range_payload(
            plan, previous_sec, first_end
        )
        source_start_sec = float(source_fields["source_start_sec"])
        source_end_sec = float(source_fields["source_end_sec"])
        item.update(source_fields)
        item["discard_range_suggestion"] = [
            source_start_sec,
            source_end_sec,
        ]
        item["suggested_action"] = {
            "action": "discard_range",
            "reason": "consecutive_word",
            "safe": True,
            **source_fields,
        }
        item["repeated_token"] = token
        item["gap_sec"] = round(max(0.0, edit_sec - previous_end), 3)
        items.append(item)


def _append_ngram_heard_repetitions(
    items: list[dict[str, object]],
    heard: Sequence[dict[str, object]],
    flat_tokens: Sequence[str],
    plan: CutPlan,
    edit_ranges: Sequence[tuple[float, float, str]],
    confirmed_values: Sequence[object],
    ngram_size: int,
) -> None:
    for position in range(0, len(flat_tokens) - 2 * ngram_size + 1):
        left = flat_tokens[position : position + ngram_size]
        right = flat_tokens[
            position + ngram_size : position + 2 * ngram_size
        ]
        if any(not token for token in [*left, *right]):
            continue
        if left != right:
            continue
        if not any(token not in _STUTTER_STOPWORDS for token in left):
            continue
        right_start = float(
            heard[position + ngram_size].get("start_sec", 0.0) or 0.0
        )
        right_end = float(
            heard[position + 2 * ngram_size - 1].get(
                "end_sec", right_start
            )
            or right_start
        )
        left_start = float(
            heard[position].get("start_sec", right_start)
            or right_start
        )
        left_end = float(
            heard[position + ngram_size - 1].get(
                "end_sec", left_start
            )
            or left_start
        )
        phrase = " ".join(
            str(heard[index].get("word", ""))
            for index in range(
                position + ngram_size,
                position + 2 * ngram_size,
            )
        )
        content = [
            token for token in left if token not in _STUTTER_STOPWORDS
        ]
        autocorrection = bool(
            len(content) >= 2
            and content[0][:5] == content[-1][:5]
        )
        item = _heard_item(
            items,
            edit_ranges,
            confirmed_values,
            "ngram_repeat",
            phrase,
            right_start,
            left_start,
            max(right_end, right_start),
            plan=plan,
            autocorrection=autocorrection,
        )
        source_fields = _source_range_payload(
            plan, left_start, max(left_end, left_start + 0.02)
        )
        item.update(source_fields)
        item["discard_range_suggestion"] = [
            float(source_fields["source_start_sec"]),
            float(source_fields["source_end_sec"]),
        ]
        item["suggested_action"] = {
            "action": "discard_range",
            "reason": "ngram_repeat",
            "safe": True,
            **source_fields,
        }
        items.append(item)


_PARAPHRASE_STOPWORDS = (
    _GRAPH_STOPWORDS
    | _STUTTER_STOPWORDS
    | frozenset(
        {
            "pra",
            "pro",
            "ai",
            "ne",
            "ta",
            "vai",
            "vao",
            "foi",
            "sao",
            "ser",
            "estar",
            "ter",
            "tem",
            "fazer",
            "pode",
            "quer",
            "voce",
            "voces",
            "aqui",
            "ali",
            "la",
            "nao",
            "sim",
            "um",
            "uma",
            "uns",
            "umas",
            "seu",
            "sua",
            "seus",
            "suas",
            "meu",
            "minha",
            "nosso",
            "nossa",
            "pelo",
            "pela",
            "pelos",
            "pelas",
            "para",
            "por",
            "com",
            "sem",
            "que",
            "como",
            "quando",
            "onde",
            "porque",
            "entao",
            "tambem",
            "ja",
            "so",
            "mais",
            "muito",
            "bem",
            "tudo",
            "nada",
            "isso",
            "esse",
            "essa",
            "este",
            "esta",
            "eu",
            "ele",
            "ela",
            "gente",
            "tipo",
            "coisa",
            "coisas",
        }
    )
)
_PARAPHRASE_CONTRASTS = (
    (("de", "um", "lado"), ("de", "outro")),
    (("por", "um", "lado"), ("por", "outro")),
    (("nao", "so"), ("mas", "tambem")),
    (("nao", "apenas"), ("mas", "tambem")),
)


def _paraphrase_token_match(left: str, right: str) -> bool:
    if left == right:
        return True
    if len(left) >= 4 and len(right) >= 4:
        if left[:5] == right[:5] and min(len(left), len(right)) >= 5:
            return True
        if SequenceMatcher(None, left, right).ratio() >= 0.78:
            return True
    return False


def _paraphrase_content_tokens(tokens: Sequence[str]) -> list[str]:
    return [
        token
        for token in tokens
        if len(token) >= 2
        and token not in _PARAPHRASE_STOPWORDS
        and token not in _GRAPH_VOCAL_NOISE_TOKENS
    ]


def _paraphrase_left_coverage(
    left_content: Sequence[str],
    right_content: Sequence[str],
) -> tuple[float, int]:
    if not left_content:
        return 1.0, 0
    matched = sum(
        1
        for token in left_content
        if any(
            _paraphrase_token_match(token, other)
            for other in right_content
        )
    )
    return matched / len(left_content), len(left_content) - matched


def _paraphrase_excluded(
    left_tokens: Sequence[str],
    right_tokens: Sequence[str],
) -> bool:
    if _is_enumeration_pair(list(left_tokens), list(right_tokens)):
        return True
    joined = " " + " ".join([*left_tokens, *right_tokens]) + " "
    for left_pattern, right_pattern in _PARAPHRASE_CONTRASTS:
        left_text = " " + " ".join(left_pattern) + " "
        right_text = " " + " ".join(right_pattern) + " "
        if left_text in joined and right_text in joined:
            return True
    return False


def _paraphrase_score(
    left_tokens: Sequence[str],
    right_tokens: Sequence[str],
    left_content: Sequence[str],
    right_content: Sequence[str],
) -> float:
    if not left_content or not right_content:
        return 0.0
    matched_left = sum(
        1
        for token in left_content
        if any(_paraphrase_token_match(token, other) for other in right_content)
    )
    matched_right = sum(
        1
        for token in right_content
        if any(_paraphrase_token_match(token, other) for other in left_content)
    )
    if min(matched_left, matched_right) < 2:
        return 0.0
    exact_ratio = SequenceMatcher(
        None,
        " ".join(left_tokens),
        " ".join(right_tokens),
        autojunk=False,
    ).ratio()
    overlap_ratio = (
        2.0
        * min(matched_left, matched_right)
        / max(1, len(left_content) + len(right_content))
    )
    min_overlap = min(matched_left, matched_right) / max(
        1, min(len(left_content), len(right_content))
    )
    return max(exact_ratio, overlap_ratio, min_overlap)


def _append_paraphrase_heard_repetitions(
    items: list[dict[str, object]],
    heard: Sequence[dict[str, object]],
    flat_tokens: Sequence[str],
    plan: CutPlan,
    edit_ranges: Sequence[tuple[float, float, str]],
    confirmed_values: Sequence[object],
) -> None:
    total = len(flat_tokens)
    if total < 6:
        return
    starts = [
        float(item.get("start_sec", 0.0) or 0.0)
        for item in heard
    ]
    ends = [
        float(
            item.get(
                "end_sec",
                item.get("start_sec", 0.0) or 0.0,
            )
            or item.get("start_sec", 0.0)
            or 0.0
        )
        for item in heard
    ]
    used: set[int] = set()
    for left_start_index in range(total):
        if left_start_index in used:
            continue
        if not flat_tokens[left_start_index]:
            continue
        best: tuple[float, int, int, int, int, float, int] | None = None
        max_left_len = min(10, total - left_start_index)
        for left_len in range(3, max_left_len + 1):
            left_slice = flat_tokens[
                left_start_index : left_start_index + left_len
            ]
            if any(not token for token in left_slice):
                continue
            left_content = _paraphrase_content_tokens(left_slice)
            if len(left_content) < 2:
                continue
            left_time = starts[left_start_index]
            for right_start_index in range(
                left_start_index + left_len,
                total,
            ):
                if starts[right_start_index] - left_time > 20.0:
                    break
                if right_start_index in used:
                    continue
                max_right_len = min(10, total - right_start_index)
                for right_len in range(3, max_right_len + 1):
                    right_slice = flat_tokens[
                        right_start_index : right_start_index + right_len
                    ]
                    if any(not token for token in right_slice):
                        continue
                    if left_slice == right_slice:
                        continue
                    right_content = _paraphrase_content_tokens(right_slice)
                    if len(right_content) < 2:
                        continue
                    if _paraphrase_excluded(left_slice, right_slice):
                        continue
                    left_coverage, uncovered = _paraphrase_left_coverage(
                        left_content,
                        right_content,
                    )
                    if left_coverage + 1e-9 < 0.75 or uncovered > 2:
                        continue
                    score = _paraphrase_score(
                        left_slice,
                        right_slice,
                        left_content,
                        right_content,
                    )
                    if score + 1e-9 < 0.65:
                        continue
                    candidate = (
                        score,
                        left_len,
                        right_start_index,
                        right_len,
                        left_start_index,
                        float(left_coverage),
                        int(uncovered),
                    )
                    if best is None or candidate[0] > best[0]:
                        best = candidate
                        break
        if best is None:
            continue
        (
            score,
            left_len,
            right_start_index,
            right_len,
            _,
            best_coverage,
            best_uncovered,
        ) = best
        left_end_index = left_start_index + left_len - 1
        right_end_index = right_start_index + right_len - 1
        left_phrase = " ".join(
            str(heard[index].get("word", ""))
            for index in range(left_start_index, left_end_index + 1)
        )
        right_phrase = " ".join(
            str(heard[index].get("word", ""))
            for index in range(right_start_index, right_end_index + 1)
        )
        right_start = starts[right_start_index]
        right_end = max(ends[right_end_index], right_start)
        left_start = starts[left_start_index]
        left_end = max(ends[left_end_index], left_start + 0.02)
        item = _heard_item(
            items,
            edit_ranges,
            confirmed_values,
            "paraphrase_repeat",
            right_phrase,
            right_start,
            right_start,
            right_end,
            plan=plan,
        )
        source_fields = _source_range_payload(plan, left_start, left_end)
        item.update(source_fields)
        item["discard_range_suggestion"] = [
            float(source_fields["source_start_sec"]),
            float(source_fields["source_end_sec"]),
        ]
        item["suggested_action"] = {
            "action": "discard_range",
            "reason": "paraphrase_repeat",
            "safe": True,
            **source_fields,
        }
        item["similarity"] = round(float(score), 3)
        item["coverage_ratio"] = round(float(best_coverage), 4)
        item["uncovered_tokens"] = int(best_uncovered)
        item["left_words"] = left_phrase
        item["right_words"] = right_phrase
        item["snippet"] = f"{left_phrase} | {right_phrase}"
        items.append(item)
        used.update(range(left_start_index, left_end_index + 1))
        used.update(range(right_start_index, right_end_index + 1))


def _append_transient_heard_items(
    items: list[dict[str, object]],
    plan: CutPlan,
    graph: WordGraph,
    edit_ranges: Sequence[tuple[float, float, str]],
    confirmed_values: Sequence[object],
) -> None:
    dropped_clips = set(plan.dropped_clip_ids)
    dropped_words = set(plan.dropped_word_ids)
    words_by_clip: dict[int, list[Any]] = {}
    for word in graph.words:
        words_by_clip.setdefault(int(word.clip_id), []).append(word)
    for clip in graph.clips:
        if clip.clip_id in dropped_clips:
            continue
        clip_nodes = words_by_clip.get(int(clip.clip_id), [])
        if clip.kind == "speech" and clip_nodes and all(
            word.word_id in dropped_words or word.dropped
            for word in clip_nodes
        ):
            continue
        if not is_cough_or_vocal_noise_clip(clip, None):
            continue
        overlapping_segment = next(
            (
                segment
                for segment in plan.segments
                if segment.audio_source_in_sample < clip.end_sample
                and segment.audio_source_out_sample > clip.start_sample
            ),
            None,
        )
        if overlapping_segment is None:
            continue
        overlap_start = max(
            clip.start_sample,
            overlapping_segment.audio_source_in_sample,
        )
        overlap_end = min(
            clip.end_sample,
            overlapping_segment.audio_source_out_sample,
        )
        if overlap_end <= overlap_start:
            continue
        edit_start = (
            overlapping_segment.audio_timeline_in_sample / SAMPLE_RATE
            + (overlap_start - overlapping_segment.audio_source_in_sample)
            / SAMPLE_RATE
        )
        edit_end = edit_start + (overlap_end - overlap_start) / SAMPLE_RATE
        total_edit = sum(max(0.0, end - start) for start, end, _ in edit_ranges)
        if total_edit <= 0.0 or total_edit - (edit_end - edit_start) <= 1e-6:
            # Never propose discarding the only remaining timeline content.
            continue
        phrase = clip.text.strip() or "[transiente não verbal]"
        item = _heard_item(
            items,
            edit_ranges,
            confirmed_values,
            "non_verbal_transient",
            phrase,
            edit_start,
            edit_start,
            edit_end,
            plan=plan,
        )
        source_fields = _source_range_payload(plan, edit_start, edit_end)
        item.update(source_fields)
        item["discard_range_suggestion"] = [
            float(source_fields["source_start_sec"]),
            float(source_fields["source_end_sec"]),
        ]
        item["suggested_action"] = {
            "action": "discard_range",
            "reason": "non_verbal_transient",
            "safe": True,
            **source_fields,
        }
        items.append(item)


def _heard_repetitions(
    heard: Sequence[dict[str, object]],
    plan: CutPlan,
    *,
    graph: WordGraph | None = None,
) -> list[dict[str, object]]:
    items: list[dict[str, object]] = []
    tokens = [_tokens(str(item.get("word", ""))) for item in heard]
    flat_tokens = [token[0] if token else "" for token in tokens]
    confirmed_values = list(plan.confirm_verify_clip_ids)
    edit_ranges = _segment_edit_ranges(plan)
    _append_consecutive_heard_repetitions(
        items,
        heard,
        flat_tokens,
        plan,
        edit_ranges,
        confirmed_values,
    )
    for ngram_size in (2, 3):
        _append_ngram_heard_repetitions(
            items,
            heard,
            flat_tokens,
            plan,
            edit_ranges,
            confirmed_values,
            ngram_size,
        )
    _append_paraphrase_heard_repetitions(
        items,
        heard,
        flat_tokens,
        plan,
        edit_ranges,
        confirmed_values,
    )
    if graph is not None:
        _append_transient_heard_items(
            items,
            plan,
            graph,
            edit_ranges,
            confirmed_values,
        )
    return items


def _cache_summary(work: Path, signature: str) -> VerifySummary | None:
    report_path = work / "verify_report.json"
    if not report_path.is_file():
        return None
    try:
        summary = VerifySummary.model_validate_json(
            report_path.read_text(encoding="utf-8-sig")
        )
    except (OSError, ValueError):
        return None
    if summary.plan_signature != signature:
        return None
    return summary


def _continuous_script(texts: Sequence[str]) -> str:
    joined = " ".join(text.strip() for text in texts if text.strip())
    if not joined:
        return "Nenhuma fala ouvida no áudio editado."
    sentences = re.split(r"(?<=[.!?])\s+", joined)
    paragraphs: list[str] = []
    for index in range(0, len(sentences), 3):
        paragraphs.append(" ".join(sentences[index : index + 3]).strip())
    return "\n\n".join(paragraph for paragraph in paragraphs if paragraph)


def set_model_keep_loaded(value: bool) -> None:
    """Toggle cross-call Whisper cache retention for convergence loops."""
    global _MODEL_KEEP_LOADED
    with _VERIFY_MODEL_LOCK:
        _MODEL_KEEP_LOADED = bool(value)
        if not _MODEL_KEEP_LOADED:
            _VERIFY_KEPT_MODEL_CACHE.clear()


def run_read_only_verify(
    plan: CutPlan,
    graph: WordGraph,
    audio_16k: np.ndarray,
    work_dir: Path,
    *,
    language: str = "pt",
    model_size: str = "large-v3",
    hotwords: str | None = None,
    force_verify: bool = False,
    full_verify: bool = False,
    keep_model_loaded: bool = False,
    model_factory: Callable[..., Any] | None = None,
) -> VerifySummary:
    """Audit the edited audio with deterministic silence checks and surgical ASR."""
    started = time.perf_counter()
    work = Path(work_dir)
    work.mkdir(parents=True, exist_ok=True)
    audio = np.asarray(audio_16k, dtype=np.float32)
    if audio.ndim != 1:
        raise ValueError("audio_16k must be one-dimensional")
    signature = compute_plan_signature(plan)
    with _VERIFY_MODEL_LOCK:
        keep_loaded = bool(keep_model_loaded or _MODEL_KEEP_LOADED)
        if not keep_loaded:
            _VERIFY_KEPT_MODEL_CACHE.clear()

    if not force_verify:
        cached = _cache_summary(work, signature)
        if cached is not None:
            if not keep_loaded:
                asr.unload_asr_models()
            return cached

    dead: list[dict[str, object]] = []
    heard: list[dict[str, object]] = []
    texts: list[str] = []
    try:
        rendered, seams = render_edited_audio_16k(plan, audio)
        max_allowed_ms = max(
            int(round(DEAD_SILENCE_MIN_SEC * 1000.0)),
            int(plan.spacing.sentence_gap_ms),
        )
        noise_floor_db = (
            graph.noise_floor_db
            if np.isfinite(graph.noise_floor_db)
            else estimate_noise_floor_db(np.empty(0, dtype=np.float64))
        )
        hf_floor_db = (
            graph.hf_noise_floor_db
            if np.isfinite(graph.hf_noise_floor_db)
            else estimate_hf_noise_floor_db(np.empty(0, dtype=np.float64))
        )
        dead = detect_dead_silences(
            rendered,
            noise_floor_db=noise_floor_db,
            hf_floor_db=hf_floor_db,
            max_allowed_silence_ms=max_allowed_ms,
        )
        dead = map_dead_silences_to_source(
            dead,
            plan,
            audio.size,
        )
        windows = _select_windows(
            plan,
            graph,
            rendered,
            seams,
            full_verify=full_verify,
        )
        transcribe_stats: dict[str, int] = {
            "reused": 0,
            "transcribed": len(windows),
        }
        heard, texts = _transcribe_windows(
            windows,
            rendered,
            plan=plan,
            language=language,
            model_size=model_size,
            hotwords=hotwords,
            model_factory=model_factory,
            keep_model_loaded=keep_loaded,
            work_dir=work,
            force_verify=force_verify,
            stats_out=transcribe_stats,
        )
    finally:
        if not keep_loaded:
            asr.unload_asr_models()
    repetitions = _heard_repetitions(heard, plan, graph=graph)
    elapsed = time.perf_counter() - started

    report_path = work / "verify_report.json"
    script_path = work / "verify_script.md"
    summary = VerifySummary(
        dead_silences_count=len(dead),
        dead_silences=dead,
        heard_repetitions_count=len(repetitions),
        heard_repetitions=repetitions,
        elapsed_sec=round(elapsed, 3),
        verify_script_path=str(script_path),
        verify_report_path=str(report_path),
        plan_signature=signature,
        incremental_chunks_reused=max(
            0,
            int(transcribe_stats.get("reused", 0) or 0),
        ),
        incremental_chunks_transcribed=max(
            0,
            int(transcribe_stats.get("transcribed", 0) or 0),
        ),
    )
    write_text_atomic(
        report_path,
        json.dumps(summary.model_dump(mode="json"), ensure_ascii=False, indent=2) + "\n",
    )

    lines = [
        "# Verify Script",
        "",
        "## Problemas Ouvidos no Áudio Editado",
        "",
    ]
    if dead:
        for item in dead:
            lines.append(
                f"- Silêncio morto em EDIT {float(item['edit_sec']):.2f} s "
                f"({float(item['duration_sec']):.2f} s)"
            )
    else:
        lines.append(f"- Nenhum silêncio morto >= {max_allowed_ms} ms.")
    if repetitions:
        for item in repetitions:
            lines.append(
                f"- {item['kind']}: \"{item['words']}\" em "
                f"EDIT {float(item['edit_sec']):.2f} s"
            )
    else:
        lines.append("- Nenhuma repetição ouvida.")
    lines.extend(["", "## Emendas para Conferência", ""])
    if seams:
        for index, seam in enumerate(seams, start=1):
            lines.append(
                f"J{index} [EDIT {float(seam['seam_edit_sec']):07.2f}] "
                f"{seam['left_clip_id']} || {seam['right_clip_id']}"
            )
    else:
        lines.append("Nenhuma emenda interna.")
    lines.extend(
        [
            "",
            "## Roteiro Contínuo Ouvido (Passada 2 da LLM)",
            "",
            _continuous_script(texts),
            "",
        ]
    )
    write_text_atomic(script_path, "\n".join(lines))
    return summary
