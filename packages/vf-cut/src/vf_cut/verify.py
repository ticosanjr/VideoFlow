"""Read-only verification of the edited audio and heard script."""

from __future__ import annotations

import hashlib
import json
import re
import time
from collections.abc import Callable, Mapping, Sequence
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

import numpy as np
from vf_core.decup_guards import detect_phrase_repetitions
from vf_core.workspace import write_text_atomic

from . import asr
from .acoustic import (
    compute_hf_rms_db_10ms,
    estimate_hf_noise_floor_db,
    estimate_noise_floor_db,
    find_valley_midpoint,
)
from .models import (
    SAMPLE_RATE,
    AsrBackend,
    AtomicClip,
    CutPlan,
    VerifySummary,
)

detect_cuda_available = asr.detect_cuda_available

VERIFY_SAMPLE_RATE = 16000
SCALE_48K = SAMPLE_RATE // VERIFY_SAMPLE_RATE
_GENERIC_VERIFY_WORDS = frozenset(
    {
        "proprio",
        "propria",
        "proprios",
        "proprias",
        "mesmo",
        "mesma",
        "coisa",
        "coisas",
        "forma",
        "jeito",
        "tempo",
        "mundo",
        "gente",
    }
)
VERIFY_BATCH_SEC = 25.0
DEAD_SILENCE_MIN_SEC = 0.45
DEAD_RMS_MARGIN_DB = 4.5
DEAD_HF_MARGIN_DB = 9.0
VERIFY_FADE_SEC = 0.005
VERIFY_LOW_CONFIDENCE_PROB = 0.45
VERIFY_DUPLICATE_ENERGY_MARGIN_DB = 6.0
_WORD_RE = re.compile(r"[^\W_]+", re.UNICODE)
_LEADING_ARTICLES = frozenset({"o", "a", "os", "as", "um", "uma"})


def _accent_token(text: str) -> str:
    tokens = _WORD_RE.findall(text.casefold())
    return tokens[0] if tokens else ""


def _decimal_fragment_indices(
    heard: Sequence[Mapping[str, object]],
) -> set[int]:
    """Indices belonging to split numeric fragments like ``1 .1``."""
    raw = [str(item.get("word", "")).strip() for item in heard]
    marked: set[int] = set()
    for index in range(len(raw) - 1):
        left = raw[index]
        right = raw[index + 1]
        left_num_with_sep = bool(re.fullmatch(r"\d+[.,]", left))
        right_num_with_sep = bool(re.fullmatch(r"[.,]\d+", right))
        left_plain = bool(re.fullmatch(r"\d+", left))
        right_plain = bool(re.fullmatch(r"\d+", right))
        if (left_plain and right_num_with_sep) or (
            left_num_with_sep and right_plain
        ):
            marked.add(index)
            marked.add(index + 1)
    return marked


def _is_short_connective_repeat(token: str) -> bool:
    return bool(
        token
        and (
            token in _VERIFY_STOPWORDS
            or token in _VERIFY_INTENSIFIERS
        )
    )


def _discard_range_seconds(raw: object) -> tuple[float, float] | None:
    if hasattr(raw, "to_samples"):
        try:
            start, end = raw.to_samples(SAMPLE_RATE)  # type: ignore[attr-defined]
            if end > start >= 0:
                return start / SAMPLE_RATE, end / SAMPLE_RATE
        except (TypeError, ValueError):
            pass
    if isinstance(raw, Mapping):
        raw_start = raw.get("start_sec")
        raw_end = raw.get("end_sec")
        if (
            isinstance(raw_start, (int, float))
            and not isinstance(raw_start, bool)
            and isinstance(raw_end, (int, float))
            and not isinstance(raw_end, bool)
            and float(raw_end) > float(raw_start) >= 0.0
        ):
            return float(raw_start), float(raw_end)
        raw_start_sample = raw.get("start_sample")
        raw_end_sample = raw.get("end_sample")
        if (
            isinstance(raw_start_sample, int)
            and not isinstance(raw_start_sample, bool)
            and isinstance(raw_end_sample, int)
            and not isinstance(raw_end_sample, bool)
            and raw_end_sample > raw_start_sample >= 0
        ):
            return (
                raw_start_sample / SAMPLE_RATE,
                raw_end_sample / SAMPLE_RATE,
            )
        return None
    if isinstance(raw, (list, tuple)) and len(raw) == 2:
        start_raw, end_raw = raw
        if (
            isinstance(start_raw, (int, float))
            and not isinstance(start_raw, bool)
            and isinstance(end_raw, (int, float))
            and not isinstance(end_raw, bool)
            and float(end_raw) > float(start_raw) >= 0.0
        ):
            return float(start_raw), float(end_raw)
    return None


def _repetition_source_range_seconds(
    item: Mapping[str, object],
) -> tuple[float, float] | None:
    suggestion = _discard_range_seconds(
        item.get("discard_range_suggestion")
    )
    if suggestion is not None:
        return suggestion
    raw_start = item.get("source_start_sec")
    raw_end = item.get("source_end_sec")
    if (
        isinstance(raw_start, (int, float))
        and not isinstance(raw_start, bool)
        and isinstance(raw_end, (int, float))
        and not isinstance(raw_end, bool)
        and float(raw_end) > float(raw_start) >= 0.0
    ):
        return float(raw_start), float(raw_end)
    return None


def _filter_covered_repetitions(
    repetitions: list[dict[str, object]],
    ranges: Sequence[object],
) -> list[dict[str, object]]:
    range_seconds = [
        parsed
        for raw in ranges
        if (parsed := _discard_range_seconds(raw)) is not None
    ]
    if not range_seconds:
        return repetitions
    filtered: list[dict[str, object]] = []
    for item in repetitions:
        source_range = _repetition_source_range_seconds(item)
        if source_range is not None and any(
            start < source_range[1] and end > source_range[0]
            for start, end in range_seconds
        ):
            continue
        filtered.append(item)
    return filtered


def _rms_db_10ms(audio: np.ndarray) -> np.ndarray:
    frame = 160
    if audio.size < frame:
        return np.empty(0, dtype=np.float64)
    usable = (audio.size // frame) * frame
    frames = audio[:usable].astype(np.float64).reshape(-1, frame)
    rms = np.sqrt(np.mean(frames * frames, axis=1))
    return np.maximum(20.0 * np.log10(np.maximum(rms, 1e-9)), -80.0)


def compute_plan_signature(plan: CutPlan) -> str:
    """Return a deterministic signature for plan changes that affect verify."""
    payload = {
        "segments": [
            segment.model_dump(mode="json") for segment in plan.segments
        ],
        "dropped_clip_ids": sorted(plan.dropped_clip_ids),
        "applied_trims": [
            trim.model_dump(mode="json") for trim in plan.applied_trims
        ],
    }
    encoded = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _kept_clips(
    clips: Sequence[AtomicClip],
    plan: CutPlan,
) -> list[AtomicClip]:
    dropped = set(plan.dropped_clip_ids)
    return [clip for clip in clips if clip.clip_id not in dropped]


def _build_verify_chunks(
    audio: np.ndarray,
    mapping: Sequence[dict[str, object]],
    *,
    max_sec: float = VERIFY_BATCH_SEC,
) -> list[tuple[int, int]]:
    if not mapping:
        return []
    max_samples = max(1, int(round(max_sec * VERIFY_SAMPLE_RATE)))
    groups: list[tuple[int, int]] = []
    current_start: int | None = None
    current_end = 0
    for item in mapping:
        start = int(item["edit_start_sample"])
        end = int(item["edit_end_sample"])
        if end <= start:
            continue
        if current_start is None:
            current_start = start
            current_end = end
            continue
        if end - current_start <= max_samples:
            current_end = end
            continue
        groups.append((current_start, current_end))
        current_start = start
        current_end = end
    if current_start is not None:
        groups.append((current_start, current_end))

    chunks: list[tuple[int, int]] = []
    rms: np.ndarray | None = None
    for start, end in groups:
        if end - start <= max_samples:
            chunks.append((start, end))
            continue
        cursor = start
        while end - cursor > max_samples:
            window_start_sec = (
                cursor + int(18.0 * VERIFY_SAMPLE_RATE)
            ) / VERIFY_SAMPLE_RATE
            window_end_sec = min(
                end,
                cursor + max_samples,
            ) / VERIFY_SAMPLE_RATE
            if rms is None:
                rms = _rms_db_10ms(audio)
            valley = find_valley_midpoint(
                rms,
                window_start_sec,
                window_end_sec,
                min_margin_sec=0.0,
            )
            split = int(round(valley.split_sec * VERIFY_SAMPLE_RATE))
            split = max(cursor + 1, min(split, end - 1))
            chunks.append((cursor, split))
            cursor = split
        if end > cursor:
            chunks.append((cursor, end))
    return [chunk for chunk in chunks if chunk[1] > chunk[0]]


def _clip_ids_for_range(
    clips: Sequence[AtomicClip],
    source_in: int,
    source_out: int,
) -> list[int]:
    return [
        clip.clip_id
        for clip in clips
        if clip.start_sample < source_out and clip.end_sample > source_in
    ]


def _stitch_audio(
    plan: CutPlan,
    clips: Sequence[AtomicClip],
    audio_16k: np.ndarray,
) -> tuple[np.ndarray, list[dict[str, object]]]:
    audio = np.asarray(audio_16k, dtype=np.float32)
    parts: list[np.ndarray] = []
    mapping: list[dict[str, object]] = []
    edit_cursor = 0
    fade = max(1, int(round(VERIFY_FADE_SEC * VERIFY_SAMPLE_RATE)))
    for segment in plan.segments:
        start = min(
            audio.size,
            max(0, (segment.audio_source_in_sample * VERIFY_SAMPLE_RATE) // 48000),
        )
        end = min(
            audio.size,
            max(start, (segment.audio_source_out_sample * VERIFY_SAMPLE_RATE) // 48000),
        )
        if end <= start:
            continue
        chunk = audio[start:end].copy()
        local_fade = min(fade, chunk.size // 2)
        if local_fade > 0:
            ramp = np.linspace(0.0, 1.0, local_fade, dtype=np.float32)
            chunk[:local_fade] *= ramp
            chunk[-local_fade:] *= ramp[::-1]
        edit_start = edit_cursor
        edit_cursor += chunk.size
        parts.append(chunk)
        mapping.append(
            {
                "edit_start_sample": edit_start,
                "edit_end_sample": edit_cursor,
                "source_start_sample": start,
                "source_end_sample": end,
                "clip_ids": _clip_ids_for_range(
                    clips,
                    segment.audio_source_in_sample,
                    segment.audio_source_out_sample,
                ),
            }
        )
    if not parts:
        return np.empty(0, dtype=np.float32), []
    return np.concatenate(parts), mapping


def _clip_ids_at(
    mapping: Sequence[dict[str, object]],
    edit_sec: float,
) -> list[int]:
    sample = int(round(edit_sec * VERIFY_SAMPLE_RATE))
    for item in mapping:
        if (
            int(item["edit_start_sample"])
            <= sample
            <= int(item["edit_end_sample"])
        ):
            return list(item["clip_ids"])  # type: ignore[arg-type]
    return []


def _clip_ids_at_half_open(
    mapping: Sequence[dict[str, object]],
    edit_sec: float,
) -> list[int]:
    sample = int(round(edit_sec * VERIFY_SAMPLE_RATE))
    for item in mapping:
        if (
            int(item["edit_start_sample"])
            <= sample
            < int(item["edit_end_sample"])
        ):
            return list(item["clip_ids"])  # type: ignore[arg-type]
    return _clip_ids_at(mapping, edit_sec)


def _dead_silences(
    audio: np.ndarray,
    mapping: Sequence[dict[str, object]],
    *,
    source_noise_floor_db: float | None = None,
    source_hf_floor_db: float | None = None,
) -> list[dict[str, object]]:
    if audio.size == 0:
        return []
    rms = _rms_db_10ms(audio)
    hf = np.asarray(compute_hf_rms_db_10ms(audio), dtype=np.float64)
    size = min(rms.size, hf.size)
    if size == 0:
        return []
    rms = rms[:size]
    hf = hf[:size]
    rms_floor = (
        float(source_noise_floor_db)
        if source_noise_floor_db is not None
        else estimate_noise_floor_db(rms)
    )
    hf_floor = (
        float(source_hf_floor_db)
        if source_hf_floor_db is not None
        else estimate_hf_noise_floor_db(hf)
    )
    silent = (rms <= rms_floor + DEAD_RMS_MARGIN_DB) & (
        hf <= hf_floor + DEAD_HF_MARGIN_DB
    )
    runs: list[tuple[int, int]] = []
    start: int | None = None
    for index, value in enumerate(silent):
        if value and start is None:
            start = index
        elif not value and start is not None:
            runs.append((start, index))
            start = None
    if start is not None:
        runs.append((start, size))
    dead: list[dict[str, object]] = []
    for start, end in runs:
        duration = (end - start) * 0.01
        if duration < DEAD_SILENCE_MIN_SEC:
            continue
        edit_sec = start * 0.01
        item: dict[str, object] = {
            "edit_sec": round(edit_sec, 3),
            "duration_sec": round(duration, 3),
            "nearby_clip_ids": _clip_ids_at(
                mapping,
                edit_sec + duration / 2.0,
            ),
        }
        start_located = _edit_sec_to_source(mapping, edit_sec)
        end_located = _edit_sec_to_source(mapping, edit_sec + duration)
        if (
            start_located is not None
            and end_located is not None
            and end_located[0] > start_located[0]
        ):
            source_start = round(start_located[0], 3)
            source_end = round(end_located[0], 3)
            item["source_start_sec"] = source_start
            item["source_end_sec"] = source_end
            item["discard_range_suggestion"] = {
                "start_sec": source_start,
                "end_sec": source_end,
                "reason": "dead_silence",
            }
        dead.append(item)
    return dead


VERIFY_INCREMENTAL_MARGIN_SEC = 3.0
_VERIFY_CHUNKS_CACHE_VERSION = "5.0"
_VERIFY_CHUNKS_CACHE_NAME = "verify_chunks_cache.json"
_VERIFY_CHUNK_CACHE_ALIAS_NAME = "verify_chunk_cache.json"
_VERIFY_CHUNKS_CACHE_NAMES = (
    _VERIFY_CHUNKS_CACHE_NAME,
    _VERIFY_CHUNK_CACHE_ALIAS_NAME,
)
_VERIFY_WINDOW_CACHE_VERSION = "1.0"
_VERIFY_WINDOW_CACHE_NAME = "verify_window_cache.json"


def _verify_asr_key(
    language: str | None,
    model_size: str,
    asr_backend: AsrBackend,
    hotwords: str | None,
) -> str:
    payload = json.dumps(
        [language or "", model_size, str(asr_backend), hotwords or ""],
        ensure_ascii=False,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _chunk_audio_sha(chunk_audio: np.ndarray) -> str:
    return hashlib.sha256(
        np.ascontiguousarray(chunk_audio, dtype=np.float32).tobytes()
    ).hexdigest()


def _segment_fingerprints(
    mapping: Sequence[dict[str, object]],
) -> list[tuple[int, int, int, int]]:
    return [
        (
            int(item["edit_start_sample"]),
            int(item["edit_end_sample"]),
            int(item["source_start_sample"]),
            int(item["source_end_sample"]),
        )
        for item in mapping
    ]


def _changed_edit_windows(
    prev_fingerprints: Sequence[tuple[int, int, int, int]],
    curr_fingerprints: Sequence[tuple[int, int, int, int]],
) -> list[tuple[float, float]]:
    """Dirty edited windows from *source* changes, in current coordinates.

    Fingerprints are ``(edit_start, edit_end, source_in, source_out)``
    sample tuples. A chunk must be re-transcribed when its segment is
    new/changed, when a *junction* (``source_out`` of one segment to
    ``source_in`` of the next) is new -- e.g. a middle clip dropped
    together with an earlier trim, even though the edited shift alone
    would misalign windows computed in previous coordinates -- or when
    the first/last source boundary moved. Every returned window is
    expressed in the *current* edited timeline (``curr_fingerprints``)
    with the ±3 s margin, merged when overlapping.
    """
    margin = VERIFY_INCREMENTAL_MARGIN_SEC
    rate = VERIFY_SAMPLE_RATE

    def _edit_window(start_sample: int, end_sample: int) -> tuple[float, float]:
        return (
            max(0.0, start_sample / rate - margin),
            end_sample / rate + margin,
        )

    prev_segments = {
        (fingerprint[2], fingerprint[3]) for fingerprint in prev_fingerprints
    }
    prev_junctions = {
        (
            prev_fingerprints[index][3],
            prev_fingerprints[index + 1][2],
        )
        for index in range(len(prev_fingerprints) - 1)
    }
    windows: list[tuple[float, float]] = []
    for fingerprint in curr_fingerprints:
        if (fingerprint[2], fingerprint[3]) not in prev_segments:
            windows.append(
                _edit_window(fingerprint[0], fingerprint[1])
            )
    for index in range(len(curr_fingerprints) - 1):
        junction = (
            curr_fingerprints[index][3],
            curr_fingerprints[index + 1][2],
        )
        if junction not in prev_junctions:
            junction_sample = curr_fingerprints[index][1]
            windows.append(
                _edit_window(junction_sample, junction_sample)
            )
    if prev_fingerprints and curr_fingerprints:
        if curr_fingerprints[0][2] != prev_fingerprints[0][2]:
            windows.append((0.0, margin))
        if curr_fingerprints[-1][3] != prev_fingerprints[-1][3]:
            last_end = curr_fingerprints[-1][1] / rate
            windows.append((max(0.0, last_end - margin), last_end))
    windows.sort()
    merged: list[tuple[float, float]] = []
    for start, end in windows:
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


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
            # Divergent cache aliases (version/model/corruption):
            # fail closed and rebuild both atomically.
            return {}
    return loaded or {}


def _write_verify_chunks_cache(
    work: Path,
    payload: Mapping[str, Any],
) -> None:
    encoded = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    for name in _VERIFY_CHUNKS_CACHE_NAMES:
        write_text_atomic(work / name, encoded)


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


def _window_cache_entry(
    cache: Mapping[str, Any],
    *,
    audio_sha_prefix: str,
    start_sample: int,
    end_sample: int,
    model_name: str,
    asr_key: str,
) -> dict[str, Any] | None:
    raw_windows = cache.get("windows")
    if not isinstance(raw_windows, Mapping):
        return None
    key = _window_cache_key(
        audio_sha_prefix,
        start_sample,
        end_sample,
        model_name,
    )
    entry = raw_windows.get(key)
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


def _cached_chunk_words(
    entry: Any, chunk_start_sec: float
) -> tuple[list[dict[str, object]], str] | None:
    if not isinstance(entry, dict):
        return None
    raw_words = entry.get("words")
    if not isinstance(raw_words, list):
        return None
    words: list[dict[str, object]] = []
    for raw in raw_words:
        if not isinstance(raw, dict) or "word" not in raw:
            continue
        try:
            rel_start = float(raw["rel_start_sec"])
            rel_end = float(raw["rel_end_sec"])
        except (KeyError, TypeError, ValueError):
            continue
        word_entry: dict[str, object] = {
            "word": str(raw["word"]),
            "start_sec": round(chunk_start_sec + rel_start, 3),
            "end_sec": round(chunk_start_sec + rel_end, 3),
        }
        probability = raw.get("probability")
        if (
            isinstance(probability, (int, float))
            and not isinstance(probability, bool)
        ):
            word_entry["probability"] = float(probability)
            word_entry["prob"] = float(probability)
        words.append(word_entry)
    text = str(entry.get("text") or "")
    return words, text


def _transcribe_stitched(
    audio: np.ndarray,
    mapping: Sequence[dict[str, object]],
    *,
    language: str | None,
    model_size: str,
    asr_backend: AsrBackend,
    hotwords: str | None,
    model_factory: Callable[..., Any] | None,
    work_dir: Path | None = None,
    force_verify: bool = False,
    stats_out: dict[str, int] | None = None,
) -> tuple[list[dict[str, object]], list[str]]:
    if stats_out is not None:
        stats_out["reused"] = 0
        stats_out["transcribed"] = 0
    if audio.size == 0:
        return [], []
    requested_device = (
        "cuda" if detect_cuda_available() else "cpu"
    )
    compute_type = "float16" if requested_device == "cuda" else "int8"
    chunks = _build_verify_chunks(audio, mapping)

    curr_fingerprints = _segment_fingerprints(mapping)
    cache_valid = False
    cached_chunks: dict[str, Any] = {}
    entries: dict[str, Any] = {}
    windows: list[tuple[float, float]] = []
    work_path = Path(work_dir) if work_dir is not None else None
    asr_key = _verify_asr_key(
        language, model_size, asr_backend, hotwords
    )
    window_cache: dict[str, Any] = {
        "version": _VERIFY_WINDOW_CACHE_VERSION,
        "asr_key": asr_key,
        "windows": {},
    }
    window_corrupt = False
    chunks_present = False
    if work_path is not None:
        chunks_present = any(
            (work_path / name).is_file()
            for name in _VERIFY_CHUNKS_CACHE_NAMES
        )
        raw_cache = _load_verify_chunks_cache(work_path)
        loaded_windows, window_corrupt = _load_verify_window_cache(
            work_path
        )
        if not window_corrupt:
            raw_windows = loaded_windows.get("windows")
            same_window_cache = (
                loaded_windows.get("version")
                == _VERIFY_WINDOW_CACHE_VERSION
                and loaded_windows.get("asr_key") == asr_key
                and isinstance(raw_windows, dict)
            )
            window_cache = {
                "version": _VERIFY_WINDOW_CACHE_VERSION,
                "asr_key": asr_key,
                "windows": (
                    dict(raw_windows)
                    if same_window_cache
                    else {}
                ),
            }
        if not window_corrupt and (
            raw_cache.get("version") == _VERIFY_CHUNKS_CACHE_VERSION
            and raw_cache.get("asr_key") == asr_key
        ):
            cache_valid = True
            raw_chunks = raw_cache.get("chunks")
            if isinstance(raw_chunks, dict):
                cached_chunks = raw_chunks
                entries = dict(raw_chunks)
            if not force_verify:
                prev_fingerprints: list[tuple[int, int, int, int]] = []
                for item in raw_cache.get("prev_segments", []):
                    if isinstance(item, (list, tuple)) and len(item) == 4:
                        try:
                            prev_fingerprints.append(
                                tuple(int(v) for v in item)  # type: ignore[arg-type]
                            )
                        except (TypeError, ValueError):
                            prev_fingerprints = []
                            break
                windows = _changed_edit_windows(
                    prev_fingerprints,
                    curr_fingerprints,
                )
        elif window_corrupt:
            cache_valid = False
            cached_chunks = {}
            entries = {}
            windows = []

    per_chunk: list[tuple[list[dict[str, object]], list[str]] | None] = [
        None
    ] * len(chunks)
    dirty: list[int] = []
    shas = [
        _chunk_audio_sha(audio[start:end]) for start, end in chunks
    ]
    window_entries = window_cache["windows"]
    for index, (chunk_start, chunk_end) in enumerate(chunks):
        chunk_start_sec = chunk_start / VERIFY_SAMPLE_RATE
        chunk_end_sec = chunk_end / VERIFY_SAMPLE_RATE
        in_changed_window = any(
            chunk_start_sec < window_end
            and chunk_end_sec > window_start
            for window_start, window_end in windows
        )
        cached = None
        if not force_verify and not in_changed_window:
            if cache_valid:
                cached = _cached_chunk_words(
                    cached_chunks.get(shas[index]),
                    chunk_start_sec,
                )
            if (
                cached is None
                and not window_corrupt
                and (cache_valid or not chunks_present)
            ):
                entry = _window_cache_entry(
                    window_cache,
                    audio_sha_prefix=shas[index][:16],
                    start_sample=chunk_start,
                    end_sample=chunk_end,
                    model_name=model_size,
                    asr_key=asr_key,
                )
                cached = _cached_chunk_words(entry, chunk_start_sec)
                if cached is not None and entry is not None:
                    entries.setdefault(
                        shas[index],
                        {
                            "words": entry.get("words", []),
                            "text": str(entry.get("text") or ""),
                        },
                    )
        if cached is not None and not in_changed_window:
            words, text = cached
            per_chunk[index] = (words, [text] if text else [])
        else:
            dirty.append(index)

    transcribed: dict[
        int, tuple[list[dict[str, object]], list[str]]
    ] = {}

    def attempt(device: str, selected_compute: str):
        model = asr._build_clip_model(
            model_size=model_size,
            asr_backend=asr_backend,
            device=device,
            compute_type=selected_compute,
            model_factory=model_factory,
        )
        results: dict[
            int, tuple[list[dict[str, object]], list[str]]
        ] = {}
        for index in dirty:
            chunk_start, chunk_end = chunks[index]
            chunk = audio[chunk_start:chunk_end]
            kwargs: dict[str, object] = {
                "language": language,
                "word_timestamps": True,
                "vad_filter": False,
                "condition_on_previous_text": False,
                "beam_size": 5,
            }
            if hotwords:
                kwargs["hotwords"] = hotwords
            segments, _info = model.transcribe(chunk, **kwargs)
            chunk_offset = chunk_start / VERIFY_SAMPLE_RATE
            heard: list[dict[str, object]] = []
            texts: list[str] = []
            rel_words: list[dict[str, object]] = []
            for segment in segments:
                text = str(getattr(segment, "text", "")).strip()
                if text and asr._CREDIT_RE.search(text):
                    continue
                if text:
                    texts.append(text)
                raw_words = list(getattr(segment, "words", None) or [])
                if raw_words:
                    for raw in raw_words:
                        word = str(getattr(raw, "word", "")).strip()
                        if not word:
                            continue
                        start = float(
                            getattr(raw, "start", 0.0) or 0.0
                        )
                        end = float(
                            getattr(raw, "end", start) or start
                        )
                        probability = getattr(
                            raw,
                            "probability",
                            getattr(raw, "prob", None),
                        )
                        heard_entry: dict[str, object] = {
                            "word": word,
                            "start_sec": round(chunk_offset + start, 3),
                            "end_sec": round(chunk_offset + end, 3),
                        }
                        rel_entry: dict[str, object] = {
                            "word": word,
                            "rel_start_sec": round(start, 3),
                            "rel_end_sec": round(end, 3),
                        }
                        if (
                            isinstance(probability, (int, float))
                            and not isinstance(probability, bool)
                        ):
                            heard_entry["probability"] = float(
                                probability
                            )
                            heard_entry["prob"] = float(probability)
                            rel_entry["probability"] = float(
                                probability
                            )
                        heard.append(heard_entry)
                        rel_words.append(rel_entry)
                elif text:
                    tokens = _WORD_RE.findall(text)
                    for token in tokens:
                        heard.append(
                            {
                                "word": token,
                                "start_sec": round(chunk_offset, 3),
                                "end_sec": round(chunk_offset, 3),
                            }
                        )
                        rel_words.append(
                            {
                                "word": token,
                                "rel_start_sec": 0.0,
                                "rel_end_sec": 0.0,
                            }
                        )
            results[index] = (heard, texts)
            entry_text = " ".join(texts)
            entries[shas[index]] = {
                "words": rel_words,
                "text": entry_text,
            }
            window_entries[
                _window_cache_key(
                    shas[index][:16],
                    chunk_start,
                    chunk_end,
                    model_size,
                )
            ] = {
                "audio_sha_prefix": shas[index][:16],
                "start_sample": int(chunk_start),
                "end_sample": int(chunk_end),
                "model_name": model_size,
                "asr_key": asr_key,
                "words": rel_words,
                "text": entry_text,
            }
        return results

    if dirty:
        transcribed = asr._run_with_cpu_fallback(
            requested_device,
            compute_type,
            attempt,
        )[0]

    heard_all: list[dict[str, object]] = []
    texts_all: list[str] = []
    for index in range(len(chunks)):
        result = per_chunk[index]
        if result is None:
            result = transcribed[index]
        chunk_words, chunk_texts = result
        if chunk_words:
            chunk_words = [dict(item) for item in chunk_words]
            if index > 0:
                chunk_words[0]["_chunk_boundary"] = True
        heard_all.extend(chunk_words)
        texts_all.extend(chunk_texts)
    if stats_out is not None:
        stats_out["reused"] = len(chunks) - len(dirty)
        stats_out["transcribed"] = len(dirty)
    if work_path is not None:
        for index, (chunk_start, chunk_end) in enumerate(chunks):
            sha = shas[index]
            raw_entry = entries.get(sha)
            if not isinstance(raw_entry, dict):
                continue
            key = _window_cache_key(
                sha[:16],
                chunk_start,
                chunk_end,
                model_size,
            )
            if key in window_entries and isinstance(
                window_entries.get(key), dict
            ):
                continue
            window_entries[key] = {
                "audio_sha_prefix": sha[:16],
                "start_sample": int(chunk_start),
                "end_sample": int(chunk_end),
                "model_name": model_size,
                "asr_key": asr_key,
                "words": raw_entry.get("words", []),
                "text": str(raw_entry.get("text") or ""),
            }
        _write_verify_chunks_cache(
            work_path,
            {
                "version": _VERIFY_CHUNKS_CACHE_VERSION,
                "asr_key": asr_key,
                "prev_segments": [
                    list(fingerprint)
                    for fingerprint in curr_fingerprints
                ],
                "chunks": entries,
            },
        )
        write_text_atomic(
            work_path / _VERIFY_WINDOW_CACHE_NAME,
            json.dumps(
                {
                    "version": _VERIFY_WINDOW_CACHE_VERSION,
                    "asr_key": asr_key,
                    "windows": window_entries,
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
        )
    return heard_all, texts_all

def _repetition_action(
    mapping: Sequence[dict[str, object]],
    edit_sec: float,
) -> dict[str, object]:
    clip_ids = _clip_ids_at(mapping, edit_sec)
    if clip_ids:
        return {"drop_clip_ids": clip_ids}
    return {"inspect_edit_sec": round(edit_sec, 3)}


def _is_rhetorical_contrast(
    tokens: Sequence[str],
    index: int,
    length: int,
) -> bool:
    window = tokens[max(0, index - 12) : index + length + 12]
    return (
        window.count("quem") >= 2
        and ("usa" in window or "usam" in window)
        and "de" in window
    )


_NON_CONTENT_VERIFY_WORDS = frozenset(
    {
        "estao",
        "eles",
        "elas",
        "isso",
        "esse",
        "essa",
        "aqui",
        "ali",
        "fazer",
        "tava",
    }
)
_VERIFY_INTENSIFIERS = frozenset(
    asr._EMPHATIC_ECHO_STOPLIST
    | getattr(asr, "_RHETORICAL_INTENSIFIERS", frozenset())
)
_VERIFY_STOPWORDS = frozenset(
    asr._STOPWORDS
    | _GENERIC_VERIFY_WORDS
    | _NON_CONTENT_VERIFY_WORDS
    | _VERIFY_INTENSIFIERS
    | {
        "como",
        "quando",
        "onde",
        "porque",
        "entao",
        "tambem",
        "sobre",
        "entre",
        "sem",
        "nem",
        "mas",
        "ou",
        "pelo",
        "pela",
        "pelos",
        "pelas",
        "num",
        "numa",
        "pra",
        "pro",
        "dos",
        "das",
        "ao",
        "aos",
        "seu",
        "sua",
        "seus",
        "suas",
        "nos",
        "nas",
        "meu",
        "minha",
        "voce",
        "voces",
        "ele",
        "ela",
        "eles",
        "elas",
        "este",
        "esta",
        "estes",
        "estas",
        "aquele",
        "aquela",
        "aquilo",
        "isto",
        "esses",
        "essas",
        "la",
        "hoje",
        "ontem",
        "amanha",
        "depois",
        "antes",
        "sempre",
        "nunca",
        "jamais",
        "ainda",
        "ja",
        "quase",
        "tudo",
        "nada",
        "tipo",
        "coisa",
        "coisas",
        "forma",
        "jeito",
        "tempo",
        "mundo",
        "gente",
        "fala",
        "falava",
        "usando",
        "fazendo",
        "vamos",
        "pode",
        "quer",
        "sabe",
        "dia",
        "dias",
    }
)
_AUTOCORRECTION_MAX_WORD_DISTANCE = 6


def _is_content_word(token: str) -> bool:
    if len(token) < 4:
        return False
    normalized = asr._normalize_tokens(token)
    key = normalized[0] if normalized else token
    return key not in _VERIFY_STOPWORDS


def _is_fuzzy_content(token: str) -> bool:
    return len(token) >= 5 and _is_content_word(token)


def _tokens_match(left: str, right: str) -> bool:
    if left == right:
        return True
    if len(left) >= 5 and len(right) >= 5 and left[:5] == right[:5]:
        return True
    return SequenceMatcher(None, left, right).ratio() >= 0.80


def _edit_sec_to_source(
    mapping: Sequence[dict[str, object]],
    edit_sec: float,
) -> tuple[float, int] | None:
    sample = int(round(edit_sec * VERIFY_SAMPLE_RATE))
    for index, item in enumerate(mapping):
        edit_start_raw = item.get("edit_start_sample")
        edit_end_raw = item.get("edit_end_sample")
        source_start_raw = item.get("source_start_sample")
        if (
            edit_start_raw is None
            or edit_end_raw is None
            or source_start_raw is None
        ):
            continue
        edit_start = int(edit_start_raw)
        edit_end = int(edit_end_raw)
        if edit_start <= sample <= edit_end:
            source_start = int(source_start_raw)
            return (
                (
                    source_start + (sample - edit_start)
                )
                / VERIFY_SAMPLE_RATE,
                index,
            )
    return None


def _edit_sec_to_source_sec(
    mapping: Sequence[dict[str, object]],
    edit_sec: float,
) -> float | None:
    located = _edit_sec_to_source(mapping, edit_sec)
    return located[0] if located is not None else None


def _discard_range_suggestion(
    mapping: Sequence[dict[str, object]],
    first_sec: float,
    second_sec: float,
) -> dict[str, object] | None:
    first = _edit_sec_to_source(mapping, first_sec)
    second = _edit_sec_to_source(mapping, second_sec)
    if first is None or second is None:
        return None
    if first[1] != second[1] or second[0] <= first[0]:
        return None
    return {
        "start_sec": round(first[0], 3),
        "end_sec": round(second[0], 3),
        "reason": "verify_heard_repetition",
    }


def _attach_discard_suggestion(
    item: dict[str, object],
    mapping: Sequence[dict[str, object]],
    first_sec: float,
    second_sec: float,
) -> None:
    suggestion = _discard_range_suggestion(
        mapping,
        first_sec,
        second_sec,
    )
    if suggestion is not None:
        item["discard_range_suggestion"] = suggestion


def _is_autocorrection(
    tokens: Sequence[str],
    first_start: int,
    first_end: int,
    second_start: int,
    second_end: int,
) -> bool:
    if abs(second_start - first_start) > _AUTOCORRECTION_MAX_WORD_DISTANCE:
        return False
    first_content = [
        token
        for token in tokens[first_start:first_end]
        if _is_content_word(token)
    ]
    second_content = [
        token
        for token in tokens[second_start:second_end]
        if _is_content_word(token)
    ]
    if not first_content or not second_content:
        return False
    if not any(
        _tokens_match(left, right)
        for left in first_content
        for right in second_content
    ):
        return False
    after_first = tokens[first_end : first_end + 2]
    after_second = tokens[second_end : second_end + 2]
    if not after_first or not after_second:
        return False
    return set(after_first).isdisjoint(after_second)


def _numbered_words_for_ids(
    clip_ids: Sequence[int],
    clips_by_id: dict[int, AtomicClip],
) -> dict[int, str]:
    numbered: dict[int, str] = {}
    for clip_id in clip_ids:
        clip = clips_by_id.get(clip_id)
        if clip is None:
            continue
        numbered[clip_id] = " ".join(
            f"{word.index}:{word.text}"
            for word in clip.words[:80]
        )
    return numbered


def _is_ia_acronym_verb_pair(
    previous_raw: str,
    current_raw: str,
) -> bool:
    def _clean(raw: str) -> str:
        return raw.strip().strip(".,;:!?…\"'()[]{}")

    return {
        _clean(previous_raw),
        _clean(current_raw),
    } == {"IA", "ia"}


def _is_isolated_terminal_echo(
    heard: Sequence[dict[str, object]],
    tokens: Sequence[str],
    index: int,
) -> bool:
    """True for a lone repeated token right after strong punctuation.

    ``"Acabou. Acabou a reunião"`` heard across a stitch/ASR chunk
    boundary is a false positive: the previous word ends with ``.!?``
    and only that single token repeats (neighbours on both sides
    differ), so no content phrase is actually repeated.
    """
    if index <= 0 or index >= len(tokens):
        return False
    previous_raw = str(heard[index - 1].get("word", "")).rstrip()
    if not previous_raw.endswith((".", "!", "?")):
        return False
    token = tokens[index]
    if not token or token != tokens[index - 1]:
        return False
    if index + 1 < len(tokens) and tokens[index + 1] == token:
        return False
    return not (index >= 2 and tokens[index - 2] == token)


def _heard_probability(item: dict[str, object]) -> float | None:
    for key in ("probability", "prob"):
        value = item.get(key)
        if (
            isinstance(value, (int, float))
            and not isinstance(value, bool)
        ):
            return float(value)
    return None


def _heard_interval_sec(item: dict[str, object]) -> tuple[float, float]:
    start = float(item.get("start_sec", 0.0) or 0.0)
    raw_end = item.get("end_sec")
    end = (
        float(raw_end)
        if isinstance(raw_end, (int, float))
        and not isinstance(raw_end, bool)
        else start + 0.1
    )
    if end <= start:
        end = start + 0.1
    return start, end


def _indices_interval_sec(
    heard: Sequence[dict[str, object]],
    indices: Sequence[int],
) -> tuple[float, float] | None:
    valid = [index for index in indices if 0 <= index < len(heard)]
    if not valid:
        return None
    start, _ = _heard_interval_sec(heard[valid[0]])
    _, end = _heard_interval_sec(heard[valid[-1]])
    if end <= start:
        end = start + 0.1
    return start, end


def _interval_source_energy_db(
    rms_db_10ms: np.ndarray,
    mapping: Sequence[dict[str, object]],
    start_edit_sec: float,
    end_edit_sec: float,
) -> float | None:
    if rms_db_10ms.size == 0 or not mapping:
        return None
    start_located = _edit_sec_to_source(mapping, start_edit_sec)
    end_located = _edit_sec_to_source(mapping, end_edit_sec)
    if start_located is None or end_located is None:
        return None
    if start_located[1] == end_located[1]:
        start_sec = min(start_located[0], end_located[0])
        end_sec = max(start_located[0], end_located[0])
    else:
        start_sec = start_located[0]
        end_sec = start_sec + max(0.02, end_edit_sec - start_edit_sec)
    if end_sec <= start_sec:
        end_sec = start_sec + 0.01
    start_bin = max(0, int(start_sec * 100.0))
    end_bin = min(int(rms_db_10ms.size), int(end_sec * 100.0) + 1)
    if end_bin <= start_bin:
        return None
    window = np.asarray(rms_db_10ms[start_bin:end_bin], dtype=np.float64)
    finite = window[np.isfinite(window)]
    if finite.size == 0:
        return None
    return float(np.max(finite))


def _is_false_echo_repetition(
    *,
    heard: Sequence[dict[str, object]],
    first_indices: Sequence[int],
    second_indices: Sequence[int],
    low_confidence_indices: set[int],
    mapping: Sequence[dict[str, object]],
    rms_db: np.ndarray | None,
    noise_floor_db: float | None,
) -> bool:
    if any(
        index in low_confidence_indices
        for index in (*first_indices, *second_indices)
    ):
        return True
    if rms_db is None or rms_db.size == 0 or not mapping:
        return False
    first_interval = _indices_interval_sec(heard, first_indices)
    second_interval = _indices_interval_sec(heard, second_indices)
    if first_interval is None or second_interval is None:
        return False
    first_energy = _interval_source_energy_db(
        rms_db,
        mapping,
        first_interval[0],
        first_interval[1],
    )
    second_energy = _interval_source_energy_db(
        rms_db,
        mapping,
        second_interval[0],
        second_interval[1],
    )
    if first_energy is None or second_energy is None:
        return False
    floor = (
        float(noise_floor_db)
        if noise_floor_db is not None and np.isfinite(noise_floor_db)
        else float(estimate_noise_floor_db(rms_db))
    )
    threshold = floor + VERIFY_DUPLICATE_ENERGY_MARGIN_DB
    return bool(
        first_energy > threshold
        and second_energy <= threshold
        and first_energy - second_energy
        >= VERIFY_DUPLICATE_ENERGY_MARGIN_DB
    )


_VERIFY_TRIM_ACTION_KEYS = (
    "trim_start_at_word_index",
    "trim_end_before_word_index",
    "excise_ranges",
)


def _verify_suggested_action_is_actionable(item: Mapping[str, object]) -> bool:
    action = item.get("suggested_action")
    if not isinstance(action, Mapping):
        return False
    raw_drops = action.get("drop_clip_ids") or action.get("discard_clip_ids")
    if isinstance(raw_drops, (list, tuple)) and any(
        isinstance(value, int) and not isinstance(value, bool)
        for value in raw_drops
    ):
        return True
    if not any(
        action.get(key) not in (None, (), [])
        for key in _VERIFY_TRIM_ACTION_KEYS
    ):
        return False
    clip_id = action.get("clip_id")
    if isinstance(clip_id, int) and not isinstance(clip_id, bool):
        return True
    clip_ids = item.get("clip_ids")
    return isinstance(clip_ids, (list, tuple)) and any(
        isinstance(value, int) and not isinstance(value, bool)
        for value in clip_ids
    )


def _ensure_actionable_verify_item(
    item: dict[str, object],
    mapping: Sequence[dict[str, object]] | None,
) -> None:
    if _verify_suggested_action_is_actionable(item):
        return
    if _discard_range_seconds(item.get("discard_range_suggestion")) is not None:
        return
    raw_clip_ids = item.get("clip_ids")
    clip_ids = [
        value
        for value in raw_clip_ids
        if isinstance(value, int) and not isinstance(value, bool)
    ] if isinstance(raw_clip_ids, (list, tuple)) else []
    if clip_ids:
        raw_action = item.get("suggested_action")
        action = dict(raw_action) if isinstance(raw_action, Mapping) else {}
        action["drop_clip_ids"] = clip_ids
        item["suggested_action"] = action
        return
    if not mapping:
        return
    raw_edit_sec = item.get("edit_sec")
    if isinstance(raw_edit_sec, bool) or not isinstance(
        raw_edit_sec, (int, float)
    ):
        return
    edit_sec = float(raw_edit_sec)
    located = _edit_sec_to_source(mapping, edit_sec)
    if located is None:
        return
    suggestion = _discard_range_suggestion(
        mapping,
        edit_sec,
        edit_sec + 0.05,
    )
    if suggestion is None:
        start_sec = round(located[0], 3)
        suggestion = {
            "start_sec": start_sec,
            "end_sec": round(start_sec + 0.05, 3),
            "reason": "verify_heard_repetition",
        }
    item["discard_range_suggestion"] = suggestion


def _finalize_verify_repetition(
    item: dict[str, object],
    mapping: Sequence[dict[str, object]] | None = None,
) -> dict[str, object]:
    item["safe"] = True
    action = item.get("suggested_action")
    if isinstance(action, dict):
        safe_action = dict(action)
        safe_action.setdefault("safe", True)
        item["suggested_action"] = safe_action
    _ensure_actionable_verify_item(item, mapping)
    return item


def _clip_is_pure_token_repetition(clip: AtomicClip, token: str) -> bool:
    raw = str(getattr(clip, "text", "") or "")
    if not raw.strip() and getattr(clip, "words", None):
        raw = " ".join(str(word.text) for word in clip.words)
    clip_tokens = asr._normalize_tokens(raw)
    token_tokens = asr._normalize_tokens(token)
    if not token_tokens or len(clip_tokens) < 2:
        return False
    expected = token_tokens[0]
    return all(item == expected for item in clip_tokens)


def _stutter_chain_action(
    *,
    heard: Sequence[dict[str, object]],
    tokens: Sequence[str],
    mapping: Sequence[dict[str, object]],
    clips_by_id: dict[int, AtomicClip],
    start_index: int,
    end_index: int,
) -> tuple[dict[str, object], bool, float, float]:
    start_sec, _end_sec = _heard_interval_sec(heard[start_index])
    edit_sec = float(heard[start_index + 1].get("start_sec", start_sec) or start_sec)
    clip_ids = _clip_ids_at(mapping, edit_sec)
    token = tokens[start_index]
    pure_clip = bool(
        clip_ids
        and all(
            clip_id in clips_by_id
            and _clip_is_pure_token_repetition(clips_by_id[clip_id], token)
            for clip_id in clip_ids
        )
    )
    last_start, _last_end = _heard_interval_sec(heard[end_index - 1])
    if pure_clip:
        action: dict[str, object] = {"drop_clip_ids": list(clip_ids)}
    else:
        boundary_action = None
        if len(clip_ids) == 2 or start_index < end_index:
            boundary_action = _boundary_heard_tail_action(
                mapping,
                clips_by_id,
                first_sec=start_sec,
                second_sec=edit_sec,
                phrase_tokens=[token],
            )
        action = boundary_action or _repetition_action(mapping, edit_sec)
    return action, pure_clip, start_sec, last_start


def _heard_repetitions(
    heard: Sequence[dict[str, object]],
    mapping: Sequence[dict[str, object]],
    clips: Sequence[AtomicClip] = (),
    *,
    audio_16k: np.ndarray | None = None,
    noise_floor_db: float | None = None,
    discard_ranges: Sequence[object] = (),
    applied_discard_ranges: Sequence[object] = (),
) -> list[dict[str, object]]:
    repetitions: list[dict[str, object]] = []
    clips_by_id = {clip.clip_id: clip for clip in clips}
    low_confidence_indices = {
        index
        for index, item in enumerate(heard)
        if (
            probability := _heard_probability(item)
        ) is not None
        and probability < VERIFY_LOW_CONFIDENCE_PROB
    }
    rms_db = (
        _rms_db_10ms(np.asarray(audio_16k, dtype=np.float32))
        if audio_16k is not None
        else None
    )

    def _is_chunk_boundary(index: int) -> bool:
        if index < 0 or index >= len(heard):
            return False
        item = heard[index]
        return bool(
            item.get("chunk_boundary") is True
            or item.get("_chunk_boundary") is True
        )

    def _skip_false_echo(
        first_indices: Sequence[int],
        second_indices: Sequence[int],
    ) -> bool:
        return _is_false_echo_repetition(
            heard=heard,
            first_indices=first_indices,
            second_indices=second_indices,
            low_confidence_indices=low_confidence_indices,
            mapping=mapping,
            rms_db=rms_db,
            noise_floor_db=noise_floor_db,
        )

    tokens = [
        _accent_token(str(item.get("word", "")))
        for item in heard
    ]
    decimal_fragments = _decimal_fragment_indices(heard)
    chain_indices: set[int] = set()
    chain_start = 0
    while chain_start < len(tokens):
        token = tokens[chain_start]
        if not token or token.isdigit():
            chain_start += 1
            continue
        chain_end = chain_start + 1
        while chain_end < len(tokens) and tokens[chain_end] == token:
            if _is_chunk_boundary(chain_end):
                break
            chain_end += 1
        if chain_end - chain_start < 3:
            chain_start += 1
            continue
        chain_positions = range(chain_start, chain_end)
        if any(position in decimal_fragments for position in chain_positions):
            chain_start = chain_end
            continue
        action, pure_clip, first_chain_sec, last_chain_start = _stutter_chain_action(
            heard=heard,
            tokens=tokens,
            mapping=mapping,
            clips_by_id=clips_by_id,
            start_index=chain_start,
            end_index=chain_end,
        )
        edit_sec = float(
            heard[chain_start + 1].get("start_sec", first_chain_sec)
            or first_chain_sec
        )
        clip_ids = _clip_ids_at(mapping, edit_sec)
        phrase = " ".join(
            str(heard[position].get("word", ""))
            for position in chain_positions
        )
        item: dict[str, object] = {
            "kind": "consecutive_word",
            "words": phrase,
            "snippet": phrase,
            "edit_sec": round(edit_sec, 3),
            "clip_ids": clip_ids,
            "numbered_words": _numbered_words_for_ids(
                clip_ids,
                clips_by_id,
            ),
            "suggested_action": action,
        }
        if not pure_clip:
            _attach_discard_suggestion(
                item,
                mapping,
                first_chain_sec,
                last_chain_start,
            )
        repetitions.append(_finalize_verify_repetition(item, mapping))
        chain_indices.update(chain_positions)
        chain_start = chain_end
    for index in range(1, len(heard)):
        token = tokens[index]
        if index in chain_indices:
            continue
        if _is_isolated_terminal_echo(heard, tokens, index):
            continue
        if _is_chunk_boundary(index):
            continue
        if index in decimal_fragments or (index - 1) in decimal_fragments:
            continue
        if (
            token
            and token == tokens[index - 1]
            and token != "que"
            and token not in asr._EMPHATIC_ECHO_STOPLIST
            and not _is_short_connective_repeat(token)
        ):
            if token.isdigit():
                raw_prev = str(heard[index - 1].get("word", ""))
                raw_curr = str(heard[index].get("word", ""))
                if raw_curr.lstrip().startswith(
                    (".", ",")
                ) or raw_prev.rstrip().endswith((".", ",")):
                    continue
            if token == "ia" and _is_ia_acronym_verb_pair(
                str(heard[index - 1].get("word", "")),
                str(heard[index].get("word", "")),
            ):
                continue
            if _skip_false_echo([index - 1], [index]):
                continue
            previous_sec = float(
                heard[index - 1].get("start_sec", 0.0) or 0.0
            )
            edit_sec = float(heard[index].get("start_sec", 0.0) or 0.0)
            phrase = (
                f"{heard[index - 1].get('word')} "
                f"{heard[index].get('word')}"
            )
            clip_ids = _clip_ids_at(mapping, edit_sec)
            boundary_action = _boundary_heard_tail_action(
                mapping,
                clips_by_id,
                first_sec=previous_sec,
                second_sec=edit_sec,
                phrase_tokens=[token],
            )
            item: dict[str, object] = {
                "kind": "consecutive_word",
                "words": phrase,
                "snippet": phrase,
                "edit_sec": round(edit_sec, 3),
                "clip_ids": clip_ids,
                "numbered_words": _numbered_words_for_ids(
                    clip_ids,
                    clips_by_id,
                ),
                "suggested_action": boundary_action
                or _repetition_action(mapping, edit_sec),
            }
            _attach_discard_suggestion(
                item,
                mapping,
                previous_sec,
                edit_sec,
            )
            repetitions.append(_finalize_verify_repetition(item, mapping))

    content_positions: list[
        tuple[tuple[str, ...], float, str, int]
    ] = []
    for index in range(len(tokens)):
        for length in (3, 4, 5):
            end = index + length
            if end > len(tokens):
                continue
            gram = tuple(tokens[index:end])
            if length == 3:
                legacy_content = [
                    token
                    for token in gram
                    if len(token) >= 5
                    and token not in asr._STOPWORDS
                    and token not in _GENERIC_VERIFY_WORDS
                ]
                if len(set(legacy_content)) < 2:
                    continue
                if not any(
                    token not in _VERIFY_INTENSIFIERS
                    and token not in _GENERIC_VERIFY_WORDS
                    for token in legacy_content
                ):
                    continue
            else:
                content = [
                    token for token in gram if _is_content_word(token)
                ]
                if not (
                    any(
                        len(token) >= 5
                        and token not in _VERIFY_INTENSIFIERS
                        for token in content
                    )
                    or len(set(content)) >= 2
                ):
                    continue
            edit_sec = float(
                heard[index].get("start_sec", 0.0) or 0.0
            )
            phrase = " ".join(
                str(heard[index + offset].get("word", ""))
                for offset in range(length)
            )
            content_positions.append(
                (gram, edit_sec, phrase, index)
            )
    seen: set[tuple[tuple[str, ...], int]] = set()
    for left_index, (gram, edit_sec, phrase, index) in enumerate(
        content_positions
    ):
        if any(
            pos in decimal_fragments
            for pos in range(index, index + len(gram))
        ):
            continue
        if _is_rhetorical_contrast(tokens, index, len(gram)):
            continue
        for right_gram, right_sec, _, right_index in content_positions[
            left_index + 1 :
        ]:
            if right_gram != gram or abs(right_sec - edit_sec) > 12.0:
                continue
            if _is_chunk_boundary(right_index):
                continue
            if any(
                pos in decimal_fragments
                for pos in range(right_index, right_index + len(gram))
            ):
                continue
            if _is_rhetorical_contrast(
                tokens,
                right_index,
                len(gram),
            ):
                continue
            if _skip_false_echo(
                list(range(index, index + len(gram))),
                list(range(right_index, right_index + len(gram))),
            ):
                continue
            key = (gram, int(round(right_sec * 10)))
            if key in seen:
                continue
            seen.add(key)
            clip_ids = _clip_ids_at(mapping, right_sec)
            boundary_action = _boundary_heard_tail_action(
                mapping,
                clips_by_id,
                first_sec=edit_sec,
                second_sec=right_sec,
                phrase_tokens=list(gram),
            )
            item = {
                "kind": "ngram_repeat",
                "words": phrase,
                "snippet": phrase,
                "edit_sec": round(right_sec, 3),
                "clip_ids": clip_ids,
                "numbered_words": _numbered_words_for_ids(
                    clip_ids,
                    clips_by_id,
                ),
                "suggested_action": boundary_action
                or _repetition_action(mapping, right_sec),
            }
            _attach_discard_suggestion(
                item,
                mapping,
                edit_sec,
                right_sec,
            )
            if item.get(
                "discard_range_suggestion"
            ) and _is_autocorrection(
                tokens,
                index,
                index + len(gram),
                right_index,
                right_index + len(gram),
            ):
                item["autocorrection"] = True
            repetitions.append(_finalize_verify_repetition(item, mapping))
            break

    starts = [
        float(item.get("start_sec", 0.0) or 0.0)
        for item in heard
    ]
    for index in range(len(tokens)):
        if not _is_fuzzy_content(tokens[index]):
            continue
        if _is_chunk_boundary(index):
            continue
        for second in range(
            index + 2,
            min(len(tokens), index + 9),
        ):
            if starts[second] - starts[index] > 10.0:
                break
            if _is_chunk_boundary(second):
                continue
            if not _tokens_match(tokens[index], tokens[second]):
                continue
            second_pair = False
            for inner in range(index + 1, second):
                if not _is_fuzzy_content(tokens[inner]):
                    continue
                for inner_second in range(
                    second + 1,
                    min(len(tokens), second + 5),
                ):
                    if _tokens_match(
                        tokens[inner],
                        tokens[inner_second],
                    ):
                        second_pair = True
                        break
                if second_pair:
                    break
            if not second_pair:
                continue
            if _is_rhetorical_contrast(
                tokens, index, second - index + 1
            ) or _is_rhetorical_contrast(tokens, second, 1):
                continue
            distinct_content = {
                token
                for token in tokens[index : second + 1]
                if _is_content_word(token)
            }
            if len(distinct_content) < 2:
                continue
            if any(
                item["kind"] == "ngram_repeat"
                and abs(float(item["edit_sec"]) - starts[second])
                <= 1.0
                for item in repetitions
            ):
                continue
            if _skip_false_echo([index], [second]):
                continue
            phrase = " ".join(
                str(heard[offset].get("word", ""))
                for offset in range(index, second + 1)
            )
            second_start_sec = starts[second]
            clip_ids = _clip_ids_at(mapping, second_start_sec)
            boundary_action = _boundary_heard_tail_action(
                mapping,
                clips_by_id,
                first_sec=starts[index],
                second_sec=second_start_sec,
                phrase_tokens=tokens[index : second + 1],
            )
            item = {
                "kind": "fuzzy_restart",
                "words": phrase,
                "snippet": phrase,
                "edit_sec": round(second_start_sec, 3),
                "clip_ids": clip_ids,
                "numbered_words": _numbered_words_for_ids(
                    clip_ids,
                    clips_by_id,
                ),
                "suggested_action": boundary_action
                or _repetition_action(mapping, second_start_sec),
            }
            _attach_discard_suggestion(
                item,
                mapping,
                starts[index],
                second_start_sec,
            )
            if item.get(
                "discard_range_suggestion"
            ) and _is_autocorrection(
                tokens,
                index,
                index + 1,
                second,
                second + 1,
            ):
                item["autocorrection"] = True
            repetitions.append(_finalize_verify_repetition(item, mapping))
            break
    if clips:
        for finding in detect_phrase_repetitions(
            list(clips),
            max_clip_distance=4,
            max_window_sec=20.0,
            min_similarity=0.65,
        ):
            left_id = finding.get("left_clip_id")
            right_id = finding.get("right_clip_id")
            if not isinstance(left_id, int) or isinstance(left_id, bool):
                continue
            if not isinstance(right_id, int) or isinstance(right_id, bool):
                continue
            if any(
                left_id in existing_ids and right_id in existing_ids
                for existing_ids in (
                    {
                        int(value)
                        for value in (item.get("clip_ids") or [])
                        if isinstance(value, int) and not isinstance(value, bool)
                    }
                    for item in repetitions
                )
            ):
                continue
            raw_clip_ids = finding.get("clip_ids") or []
            clip_ids = [
                int(value)
                for value in raw_clip_ids
                if isinstance(value, int) and not isinstance(value, bool)
            ]
            if left_id not in clip_ids:
                clip_ids.append(left_id)
            if right_id not in clip_ids:
                clip_ids.append(right_id)
            right_clip = clips_by_id.get(right_id)
            edit_sec = (
                right_clip.start_sample / float(SAMPLE_RATE)
                if right_clip is not None
                else 0.0
            )
            suggested_action = finding.get("suggested_action")
            if not isinstance(suggested_action, dict):
                continue
            item = {
                "kind": "similar_sentence",
                "words": str(finding.get("snippet") or ""),
                "snippet": str(finding.get("snippet") or ""),
                "edit_sec": round(edit_sec, 3),
                "clip_ids": clip_ids,
                "numbered_words": _numbered_words_for_ids(
                    clip_ids,
                    clips_by_id,
                ),
                "suggested_action": dict(suggested_action),
            }
            repetitions.append(
                _finalize_verify_repetition(item, mapping)
            )
    all_applied_ranges: list[object] = [
        *discard_ranges,
        *applied_discard_ranges,
    ]
    if all_applied_ranges:
        repetitions = _filter_covered_repetitions(
            repetitions,
            all_applied_ranges,
        )
    return repetitions


def _clip_text_in_range(
    clip: AtomicClip,
    start_sample: int,
    end_sample: int,
) -> str:
    """Slice clip words; both bounds must be in 48 kHz samples."""
    if not clip.words:
        return clip.text
    return " ".join(
        word.text
        for word in clip.words
        if word.end_sample > start_sample
        and word.start_sample < end_sample
    )


def _ordered_token_match_count(
    small: Sequence[str],
    large: Sequence[str],
) -> int:
    if not small:
        return 0
    matched = 0
    cursor = 0
    for token in large:
        if cursor < len(small) and _tokens_match(small[cursor], token):
            matched += 1
            cursor += 1
    return matched


def _junction_tail_action(
    left_clip: AtomicClip | None,
    phrase_tokens: Sequence[str],
    fallback: dict[str, object],
) -> dict[str, object]:
    if left_clip is not None:
        trim_action = _boundary_prev_tail_trim_action(
            left_clip, phrase_tokens
        )
        if trim_action:
            return trim_action
    return fallback


def _boundary_prev_tail_trim_action(
    left_clip: AtomicClip,
    phrase_tokens: Sequence[str],
) -> dict[str, object]:
    """Trim suggestion for a repeated tail on a long previous clip.

    A previous clip with at least 5 words is trimmed before the
    repeated tail instead of dropping the whole clip. Returns an
    empty dict when the clip is short or the tail cannot be located.
    """
    words = list(getattr(left_clip, "words", None) or [])
    if len(words) < 5:
        return {}
    normalized_words = [
        _accent_token(word.text) for word in words
    ]
    phrase = [
        token
        for token in (
            _accent_token(str(raw_token))
            for raw_token in phrase_tokens
        )
        if token
    ]
    if not phrase:
        return {}
    cut_index: int | None = None
    if (
        len(phrase) <= len(normalized_words)
        and normalized_words[-len(phrase):] == phrase
    ):
        cut_index = len(words) - len(phrase)
    if cut_index is None:
        max_len = min(len(words) - 1, len(phrase))
        for length in range(max_len, 0, -1):
            if normalized_words[-length:] == phrase[:length]:
                cut_index = len(words) - length
                break
    if cut_index is None:
        for start in range(
            len(normalized_words) - len(phrase), -1, -1
        ):
            if (
                normalized_words[start : start + len(phrase)]
                == phrase
            ):
                cut_index = start
                break
    if cut_index is None and 0 < len(phrase) < len(words):
        last_token = phrase[-1]
        for start in range(len(normalized_words) - 1, 0, -1):
            if normalized_words[start] == last_token:
                cut_index = start
                break
    if cut_index is None or not 0 < cut_index < len(words):
        return {}
    cut_word = words[cut_index]
    return {
        "clip_id": left_clip.clip_id,
        "trim_end_before_word_index": cut_word.index,
        "expected_end_before_word": cut_word.text,
        "force": True,
    }


def _boundary_heard_tail_action(
    mapping: Sequence[dict[str, object]],
    clips_by_id: dict[int, AtomicClip],
    *,
    first_sec: float,
    second_sec: float,
    phrase_tokens: Sequence[str],
) -> dict[str, object] | None:
    first_ids = _clip_ids_at_half_open(mapping, first_sec)
    second_ids = _clip_ids_at_half_open(mapping, second_sec)
    if not first_ids or not second_ids:
        return None
    left_id = first_ids[-1]
    if left_id == second_ids[0]:
        return None
    left_clip = clips_by_id.get(left_id)
    if left_clip is None:
        return None
    trim_action = _boundary_prev_tail_trim_action(
        left_clip, phrase_tokens
    )
    if trim_action:
        return trim_action
    return {"drop_clip_ids": [left_id]}


def _junction_text_repetitions(
    clips: Sequence[AtomicClip],
    mapping: Sequence[dict[str, object]],
) -> list[dict[str, object]]:
    by_id = {clip.clip_id: clip for clip in clips}
    items: list[dict[str, object]] = []
    for index in range(1, len(mapping)):
        left_entry = mapping[index - 1]
        right_entry = mapping[index]
        left_ids = list(left_entry["clip_ids"])  # type: ignore[arg-type]
        right_ids = list(right_entry["clip_ids"])  # type: ignore[arg-type]
        if not left_ids or not right_ids:
            continue
        left_text = " ".join(
            _clip_text_in_range(
                by_id[clip_id],
                int(left_entry["source_start_sample"]) * SCALE_48K,
                int(left_entry["source_end_sample"]) * SCALE_48K,
            )
            for clip_id in left_ids
            if clip_id in by_id
        )
        right_text = " ".join(
            _clip_text_in_range(
                by_id[clip_id],
                int(right_entry["source_start_sample"]) * SCALE_48K,
                int(right_entry["source_end_sample"]) * SCALE_48K,
            )
            for clip_id in right_ids
            if clip_id in by_id
        )
        left_tokens = asr._normalize_tokens(left_text)
        right_tokens = asr._normalize_tokens(right_text)
        if not left_tokens or not right_tokens:
            continue
        pair_ids = sorted({left_ids[-1], right_ids[0]})
        edit_sec = (
            int(mapping[index]["edit_start_sample"])
            / VERIFY_SAMPLE_RATE
        )
        numbered = _numbered_words_for_ids(pair_ids, by_id)
        action = {"drop_clip_ids": [left_ids[-1]]}
        left_clip = by_id.get(left_ids[-1])

        if len(left_tokens) >= 5:
            left_content = [
                token for token in left_tokens if _is_content_word(token)
            ]
            if len(left_content) >= 2:
                right_head = right_tokens[: len(left_tokens) + 3]
                matched = _ordered_token_match_count(
                    left_tokens,
                    right_head,
                )
                ratio = matched / len(left_tokens)
                if ratio >= 0.85:
                    phrase = " ".join(
                        right_text.split()[: len(left_tokens) + 3]
                    )
                    items.append(
                        {
                            "kind": "junction_retake",
                            "words": phrase,
                            "snippet": phrase,
                            "edit_sec": round(edit_sec, 3),
                            "clip_ids": pair_ids,
                            "numbered_words": numbered,
                            "suggested_action": action,
                        }
                    )
                    continue

        left_content = [
            token for token in left_tokens[-14:]
            if _is_content_word(token)
        ]
        right_content = [
            token for token in right_tokens[:24]
            if _is_content_word(token)
        ]
        _overlap_matched = _ordered_token_match_count(
            left_content,
            right_content,
        )
        if _overlap_matched >= 3:
            phrase = " ".join(right_text.split()[:24])
            items.append(
                {
                    "kind": "junction_retake",
                    "words": phrase,
                    "snippet": phrase,
                    "edit_sec": round(edit_sec, 3),
                    "clip_ids": pair_ids,
                    "numbered_words": numbered,
                    "suggested_action": _junction_tail_action(
                        left_clip,
                        left_tokens[-_overlap_matched:],
                        action,
                    ),
                }
            )
            continue

        if (
            2 <= len(left_tokens) <= 4
            and left_tokens == right_tokens[: len(left_tokens)]
        ):
            phrase = " ".join(
                right_text.split()[: len(left_tokens)]
            )
            items.append(
                {
                    "kind": "junction_retake",
                    "words": phrase,
                    "snippet": phrase,
                    "edit_sec": round(edit_sec, 3),
                    "clip_ids": pair_ids,
                    "numbered_words": numbered,
                    "suggested_action": _junction_tail_action(
                        left_clip, left_tokens, action
                    ),
                }
            )
            continue

        matched_subsequence = False
        if (
            3 <= len(left_tokens) <= 4
            and any(
                token not in asr._STOPWORDS and len(token) >= 3
                for token in left_tokens
            )
        ):
            for offset in range(
                0,
                len(right_tokens) - len(left_tokens) + 1,
            ):
                if (
                    right_tokens[offset : offset + len(left_tokens)]
                    != left_tokens
                ):
                    continue
                phrase = " ".join(
                    right_text.split()[: offset + len(left_tokens)]
                )
                items.append(
                    {
                        "kind": "junction_retake",
                        "words": phrase,
                        "snippet": phrase,
                        "edit_sec": round(edit_sec, 3),
                        "clip_ids": pair_ids,
                        "numbered_words": numbered,
                        "suggested_action": _junction_tail_action(
                            left_clip, left_tokens, action
                        ),
                    }
                )
                matched_subsequence = True
                break
        if matched_subsequence:
            continue

        if (
            len(right_tokens) >= 2
            and right_tokens[0] in _LEADING_ARTICLES
            and left_tokens[-1] == right_tokens[1]
            and (
                len(left_tokens[-1]) >= 4
                or any(ch.isdigit() for ch in left_tokens[-1])
            )
        ):
            phrase = " ".join(right_text.split()[:2])
            items.append(
                {
                    "kind": "junction_echo",
                    "words": phrase,
                    "snippet": phrase,
                    "edit_sec": round(edit_sec, 3),
                    "clip_ids": pair_ids,
                    "numbered_words": numbered,
                    "suggested_action": _junction_tail_action(
                        left_clip, left_tokens[-2:], action
                    ),
                }
            )
            continue

        best = 0
        if 2 <= len(left_tokens) <= 4:
            for length in range(len(left_tokens), 1, -1):
                if left_tokens[-length:] == right_tokens[:length]:
                    best = length
                    break
        if not best:
            for length in range(
                min(8, len(left_tokens), len(right_tokens)),
                1,
                -1,
            ):
                left_slice = left_tokens[-length:]
                if left_slice != right_tokens[:length]:
                    continue
                if not any(
                    _is_content_word(token) for token in left_slice
                ):
                    continue
                best = length
                break
        if best:
            phrase = " ".join(right_text.split()[:best])
            items.append(
                {
                    "kind": "junction_echo",
                    "words": phrase,
                    "snippet": phrase,
                    "edit_sec": round(edit_sec, 3),
                    "clip_ids": pair_ids,
                    "numbered_words": numbered,
                    "suggested_action": _junction_tail_action(
                        left_clip, left_tokens[-best:], action
                    ),
                }
            )
    return items


def _junction_lines(
    clips: Sequence[AtomicClip],
    mapping: Sequence[dict[str, object]],
) -> list[str]:
    by_id = {clip.clip_id: clip for clip in clips}
    lines: list[str] = []
    for index in range(1, len(mapping)):
        left_entry = mapping[index - 1]
        right_entry = mapping[index]
        left_ids = list(left_entry["clip_ids"])  # type: ignore[arg-type]
        right_ids = list(right_entry["clip_ids"])  # type: ignore[arg-type]
        left_text = " ".join(
            _clip_text_in_range(
                by_id[clip_id],
                int(left_entry["source_start_sample"]) * SCALE_48K,
                int(left_entry["source_end_sample"]) * SCALE_48K,
            )
            for clip_id in left_ids
            if clip_id in by_id
        )
        right_text = " ".join(
            _clip_text_in_range(
                by_id[clip_id],
                int(right_entry["source_start_sample"]) * SCALE_48K,
                int(right_entry["source_end_sample"]) * SCALE_48K,
            )
            for clip_id in right_ids
            if clip_id in by_id
        )
        left_tail = " ".join(left_text.split()[-6:]) or "[sem texto]"
        right_head = " ".join(right_text.split()[:6]) or "[sem texto]"
        edit_sec = (
            int(mapping[index]["edit_start_sample"])
            / VERIFY_SAMPLE_RATE
        )
        left_label = (
            f"C{left_ids[-1]}" if left_ids else "[sem clipe]"
        )
        right_label = (
            f"C{right_ids[0]}" if right_ids else "[sem clipe]"
        )
        lines.append(
            f"J{index} [EDIT {edit_sec:07.2f}] {left_label} "
            f"\"...{left_tail}\" || {right_label} \"{right_head}...\""
        )
    return lines


def _continuous_script(texts: Sequence[str]) -> str:
    joined = " ".join(text.strip() for text in texts if text.strip())
    if not joined:
        return "Nenhuma fala ouvida no áudio editado."
    sentences = re.split(r"(?<=[.!?])\s+", joined)
    paragraphs: list[str] = []
    for index in range(0, len(sentences), 3):
        paragraphs.append(
            " ".join(sentences[index : index + 3]).strip()
        )
    return "\n\n".join(paragraph for paragraph in paragraphs if paragraph)


def _local_probe_refine_repetitions(
    repetitions: list[dict[str, object]],
    *,
    clips: Sequence[AtomicClip],
    mapping: Sequence[dict[str, object]],
    audio_16k: np.ndarray,
    language: str | None,
    model_size: str,
    asr_backend: AsrBackend,
    model_factory: Callable[..., Any] | None,
) -> None:
    """Refine discard suggestions via a local word-level probe.

    When a heard repetition's phrase is absent from the clip's own
    words (restart inaudible to the main ASR pass), re-transcribe
    the source window around the edit point with word timestamps
    and pin ``discard_range_suggestion`` to the exact word edges.
    Any failure (no match, unsupported factory, empty audio)
    leaves the original suggestion untouched.
    """
    audio = np.asarray(audio_16k, dtype=np.float32)
    if audio.size == 0:
        return
    clips_by_id = {clip.clip_id: clip for clip in clips}
    model: Any = None
    probe_failed = False
    for item in repetitions:
        if probe_failed:
            break
        clip_ids_raw = item.get("clip_ids")
        clip_ids = (
            [
                value
                for value in clip_ids_raw
                if isinstance(value, int)
            ]
            if isinstance(clip_ids_raw, list)
            else []
        )
        if not clip_ids:
            continue
        phrase_raw = str(item.get("words") or item.get("snippet") or "")
        phrase_tokens = [
            token
            for token in (
                _accent_token(part) for part in phrase_raw.split()
            )
            if token
        ]
        if not phrase_tokens:
            continue

        def _clip_contains(
            clip: AtomicClip,
            _phrase_tokens: list[str] = phrase_tokens,
        ) -> bool:
            clip_tokens = [
                _accent_token(word.text) for word in clip.words
            ]
            span = len(_phrase_tokens)
            return any(
                clip_tokens[index : index + span] == _phrase_tokens
                for index in range(
                    len(clip_tokens) - span + 1
                )
            )

        if any(
            clip_id in clips_by_id
            and _clip_contains(clips_by_id[clip_id])
            for clip_id in clip_ids
        ):
            continue
        try:
            edit_sec = float(item.get("edit_sec") or 0.0)
        except (TypeError, ValueError):
            continue
        located = _edit_sec_to_source(mapping, edit_sec)
        if located is None:
            continue
        source_sec = located[0]
        window_start_sec = max(0.0, source_sec - 4.0)
        window_end_sec = source_sec + 4.0
        start_sample = int(round(window_start_sec * VERIFY_SAMPLE_RATE))
        end_sample = min(
            audio.size,
            int(round(window_end_sec * VERIFY_SAMPLE_RATE)),
        )
        if end_sample - start_sample < int(
            0.2 * VERIFY_SAMPLE_RATE
        ):
            continue
        try:
            if model is None:
                device = (
                    "cuda" if detect_cuda_available() else "cpu"
                )
                model = asr._build_clip_model(
                    model_size=model_size,
                    asr_backend=asr_backend,
                    device=device,
                    compute_type=(
                        "float16" if device == "cuda" else "int8"
                    ),
                    model_factory=model_factory,
                )
            window_audio = audio[start_sample:end_sample]
            segments, _info = model.transcribe(
                window_audio,
                word_timestamps=True,
                vad_filter=False,
                condition_on_previous_text=False,
                beam_size=5,
            )
            probe_words: list[tuple[str, float, float]] = []
            for segment in segments:
                for raw_word in getattr(segment, "words", None) or []:
                    text = str(
                        getattr(raw_word, "word", None)
                        or getattr(raw_word, "text", "")
                    ).strip()
                    if not text:
                        continue
                    probe_words.append(
                        (
                            text,
                            float(getattr(raw_word, "start", 0.0) or 0.0),
                            float(getattr(raw_word, "end", 0.0) or 0.0),
                        )
                    )
        except Exception:  # noqa: BLE001 - probe is best-effort refinement
            probe_failed = True
            break
        probe_tokens = [
            _accent_token(text) for text, _start, _end in probe_words
        ]
        span = len(phrase_tokens)
        match_at = next(
            (
                index
                for index in range(len(probe_tokens) - span + 1)
                if probe_tokens[index : index + span] == phrase_tokens
            ),
            None,
        )
        if match_at is None:
            continue
        first_word = probe_words[match_at]
        last_word = probe_words[match_at + span - 1]
        item["discard_range_suggestion"] = {
            "start_sec": round(window_start_sec + first_word[1], 3),
            "end_sec": round(window_start_sec + last_word[2], 3),
            "reason": "verify_heard_repetition",
        }
        item["local_probe_words"] = [
            text for text, _start, _end in probe_words
        ]


def run_read_only_verify(
    plan: CutPlan,
    clips: Sequence[AtomicClip],
    audio_16k: np.ndarray,
    work_dir: Path,
    *,
    language: str | None = "pt",
    model_size: str = "large-v3",
    asr_backend: AsrBackend = "faster_whisper",
    hotwords: str | None = None,
    source_noise_floor_db: float | None = None,
    source_hf_floor_db: float | None = None,
    model_factory: Callable[..., Any] | None = None,
    force_verify: bool = False,
) -> VerifySummary:
    """Audit the edited audio without mutating the cut plan."""
    started = time.perf_counter()
    work = Path(work_dir)
    work.mkdir(parents=True, exist_ok=True)
    audio = np.asarray(audio_16k, dtype=np.float32)
    if audio.ndim != 1:
        raise ValueError("audio_16k must be one-dimensional")

    kept_clips = _kept_clips(clips, plan)
    stitched, mapping = _stitch_audio(plan, kept_clips, audio)
    dead = _dead_silences(
        stitched,
        mapping,
        source_noise_floor_db=source_noise_floor_db,
        source_hf_floor_db=source_hf_floor_db,
    )
    incremental_stats: dict[str, int] = {}
    heard, texts = _transcribe_stitched(
        stitched,
        mapping,
        language=language,
        model_size=model_size,
        asr_backend=asr_backend,
        hotwords=hotwords,
        model_factory=model_factory,
        work_dir=work,
        force_verify=force_verify,
        stats_out=incremental_stats,
    )
    applied_ranges: list[object] = list(
        plan.applied_discard_ranges or ()
    )
    repetitions = _heard_repetitions(
        heard,
        mapping,
        kept_clips,
        audio_16k=audio,
        noise_floor_db=source_noise_floor_db,
        applied_discard_ranges=applied_ranges,
    )
    existing_pairs: set[tuple[int, ...]] = set()
    for item in repetitions:
        clip_ids = item.get("clip_ids")
        if isinstance(clip_ids, list):
            existing_pairs.add(
                tuple(sorted(int(value) for value in clip_ids))
            )
    for item in _junction_text_repetitions(kept_clips, mapping):
        clip_ids = item.get("clip_ids")
        pair = (
            tuple(sorted(int(value) for value in clip_ids))
            if isinstance(clip_ids, list)
            else ()
        )
        if pair and pair in existing_pairs:
            continue
        repetitions.append(item)
        if pair:
            existing_pairs.add(pair)
    _local_probe_refine_repetitions(
        repetitions,
        clips=kept_clips + list(clips),
        mapping=mapping,
        audio_16k=audio,
        language=language,
        model_size=model_size,
        asr_backend=asr_backend,
        model_factory=model_factory,
    )
    repetitions = _filter_covered_repetitions(
        repetitions,
        applied_ranges,
    )
    confirmed_ids = set(plan.confirm_verify_clip_ids)
    for item in repetitions:
        clip_ids = item.get("clip_ids")
        ids = (
            [value for value in clip_ids if isinstance(value, int)]
            if isinstance(clip_ids, list)
            else []
        )
        autocorrection_pending = bool(
            item.get("autocorrection") is True
            and item.get("discard_range_suggestion")
        )
        item["status"] = (
            "confirmed"
            if ids
            and any(clip_id in confirmed_ids for clip_id in ids)
            and not autocorrection_pending
            else "pending"
        )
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
        plan_signature=compute_plan_signature(plan),
        incremental_chunks_reused=int(
            incremental_stats.get("reused", 0)
        ),
        incremental_chunks_transcribed=int(
            incremental_stats.get("transcribed", 0)
        ),
    )
    write_text_atomic(
        report_path,
        json.dumps(
            summary.model_dump(mode="json"),
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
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
                f"({float(item['duration_sec']):.2f} s): "
                f"C{item['nearby_clip_ids']}"
            )
    else:
        lines.append("- Nenhum silêncio morto >= 0.45 s.")
    if repetitions:
        for item in repetitions:
            line = (
                f"- {item['kind']}: \"{item['words']}\" em "
                f"EDIT {float(item['edit_sec']):.2f} s "
                f"(C{item['clip_ids']})"
            )
            suggestion = item.get("discard_range_suggestion")
            if isinstance(suggestion, dict):
                line += (
                    " | discard_ranges: "
                    f"{float(suggestion['start_sec']):.3f}–"
                    f"{float(suggestion['end_sec']):.3f}"
                )
            lines.append(line)
    else:
        lines.append("- Nenhuma repetição ouvida.")
    lines.extend(["", "## Emendas para Conferência", ""])
    junction_lines = _junction_lines(kept_clips, mapping)
    lines.extend(junction_lines or ["Nenhuma emenda interna."])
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
