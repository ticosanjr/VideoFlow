"""Word-Atomic v6.0 cut planner with spacing engine and editorial gates."""

from __future__ import annotations

import copy
import json
import math
import re
import unicodedata
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

import numpy as np
from vf_core.decup_guards import (
    DEFAULT_MAX_SILENCE_MS,
    DEFAULT_WORD_PAD_MS,
    SOURCE_WORD_GUARD_MS,
    detect_phrase_repetitions,
    excise_unaligned_acoustic_bursts,
    guard_unique_word_recall,
    is_cough_or_vocal_noise_clip,
    is_pure_stutter_clip,
    split_internal_silences,
)
from vf_core.video_cache import compute_video_fingerprint
from vf_core.workspace import write_text_atomic

from . import reports, verify
from .acoustic import (
    BIN_SAMPLES_48K,
    clamp_stretched_word_bounds,
    estimate_noise_floor_db,
    snap_coarticulation_cut,
    trim_dead_tail_bounds,
)
from .graph import (
    _RHETORICAL_INTENSIFIERS,
    _VOCAL_NOISE_TOKENS,
    BALANCED_RETAKE_WINDOW_SEC,
    CONTENT_PROTECTION_WINDOW_SEC,
    STOPWORDS,
    STUTTER_STOPLIST,
    _is_enumeration_pair,
    _numbers_match,
    _opening_block_word_indices,
    _opening_retake_proven_after,
    _ordinals_match,
    _tokens,
    _word_token,
    clip_has_active_internal_stutter,
    opening_retake_is_proven,
    retake_content_preserved,
    sanitize_internal_stutter_flags,
    should_protect_content_node,
)
from .media import load_wav_16k_float32, probe_gap_visual_motion
from .models import (
    SAMPLE_RATE,
    AtomicClip,
    ClipTrim,
    CutMode,
    CutPlan,
    CutSegment,
    CutStats,
    DestructiveDropWarning,
    DiscardRange,
    LongSilentGap,
    MediaInfo,
    PlanStatus,
    RemovedSegment,
    ResidualRepetition,
    ReviewFlag,
    ReviewFlagKind,
    WordGraph,
    WordNode,
    frame_to_sample,
    resolve_spacing,
    sample_to_frame,
)

FRAME_THIRTY_MS_SAMPLES = 30 * (SAMPLE_RATE // 1000)
COARTICULATION_FADE_MIN_MS = 15
BOUNDARY_ECHO_FADE_MIN_MS = 15
DEAD_TAIL_FADE_MS = 15
DEAD_SILENCE_FADE_MS = 15
DEAD_SILENCE_EDGE_MARGIN_MS = 80
AUTO_DEAD_SILENCE_MARGIN_MS = 60
AUTO_DEAD_SILENCE_MIN_SEC = 0.25
DEAD_SILENCE_RMS_MARGIN_DB = 6.0
INTERNAL_SILENCE_SPLIT_SEC = 0.75
COALESCE_MAX_BRIDGE_SEC = 0.45
COALESCE_HARD_MAX_BRIDGE_SEC = 0.32
COALESCE_SILENT_RUN_MAX_SEC = 0.40
DEAD_SILENCE_ACOUSTIC_MARGIN_DB = 4.5
DEAD_SILENCE_VAD_MAX = 0.25
DEAD_SILENCE_SPLIT_MAX_SEC = 0.55
BOUNDARY_SILENCE_MAX_COMBINED_MS = 520
BOUNDARY_SILENCE_MIN_BREATH_MS = 60
COALESCE_BRIDGE_SEC_BY_PROFILE = {
    "relaxed": 0.42,
    "balanced": 0.32,
    "tight": 0.22,
}
_EDITORIAL_MIN_SEGMENT_SEC = 0.35
_EDITORIAL_MERGE_GAP_SEC = 0.15
_EDITORIAL_FILLER_TOKENS = frozenset(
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
        "eh",
        "uh",
        "ah",
        "ahn",
        "uhm",
        "humm",
        "ahm",
        "m",
        "mmm",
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
    }
)
_EDITORIAL_FILLER_RE = re.compile(r"(?:h+u*m*|h+m+|m+|u+m{2,}|e+|a+|n+)")
_EDITORIAL_TOKEN_RE = re.compile(r"[A-Za-zÀ-ÿ0-9]+")
WORD_HIGH_CONFIDENCE_MIN = 0.5
WORD_HIGH_CONFIDENCE_ALIGN_MIN = 0.15
CONSECUTIVE_HESITATION_SEC = 0.15
AUTO_APPLY_MAX_PASSES = 4
GAP_VISUAL_CACHE_VERSION = "1.0"
GAP_VISUAL_CACHE_NAME = "gap_visual_cache.json"
AUTO_CONSECUTIVE_SHORT_WORDS = frozenset(
    {
        "o",
        "a",
        "os",
        "as",
        "um",
        "uma",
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
        "por",
        "com",
        "se",
        "ao",
        "aos",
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
    }
)
HOTWORD_ECHO_STOPWORDS = STOPWORDS | frozenset({"nao", "sem", "nem", "nunca"})
ANAPHORIC_PRONOUNS = frozenset(
    {"ele", "ela", "eles", "elas", "isso", "isto", "esse", "essa", "este", "esta"}
)
REVIEW_FLAG_BY_CLIP_FLAG = {
    "INTERNAL_STUTTER": "internal_stutter",
    "NON_SPEECH_AUDIO": "non_speech_audio",
    "INTERNAL_RESTART": "internal_restart",
    "EMPTY_ASR_CHECK": "empty_asr_check",
}


class PlannerError(RuntimeError):
    """Raised when a plan cannot be built from the work directory."""


def probe_gap_visual_activity(
    video_path: str,
    start_sec: float,
    end_sec: float,
) -> tuple[float | None, str]:
    """Classify a removed gap as static_pause or active_visual_broll."""
    return probe_gap_visual_motion(video_path, start_sec, end_sec)


def _gap_visual_key(start_sec: float, end_sec: float) -> str:
    return f"{float(start_sec):.3f}_{float(end_sec):.3f}"


def _gap_visual_source_metadata(source: Path) -> tuple[int, int]:
    try:
        stat = source.stat()
    except OSError:
        return 0, 0
    return int(stat.st_size), int(stat.st_mtime_ns)


def _load_gap_visual_cache(
    work: Path,
    source: Path,
) -> dict[str, tuple[float | None, str]]:
    path = Path(work) / GAP_VISUAL_CACHE_NAME
    if not path.is_file():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, json.JSONDecodeError):
        return {}
    if not isinstance(payload, dict):
        return {}
    source_size, source_mtime_ns = _gap_visual_source_metadata(source)
    if (
        payload.get("version") != GAP_VISUAL_CACHE_VERSION
        or payload.get("source_size") != source_size
        or payload.get("source_mtime_ns") != source_mtime_ns
    ):
        return {}
    raw_gaps = payload.get("gaps")
    if not isinstance(raw_gaps, dict):
        return {}
    cache: dict[str, tuple[float | None, str]] = {}
    allowed_kinds = {"static_pause", "active_visual_broll", "unchecked"}
    for key, raw in raw_gaps.items():
        if not isinstance(key, str) or not isinstance(raw, (list, tuple)):
            continue
        if len(raw) != 2:
            continue
        score, kind = raw
        if score is not None and (
            not isinstance(score, (int, float)) or isinstance(score, bool)
        ):
            continue
        if kind not in allowed_kinds:
            continue
        cache[key] = (
            None if score is None else float(score),
            str(kind),
        )
    return cache


def _save_gap_visual_cache(
    work: Path,
    source: Path,
    cache: Mapping[str, tuple[float | None, str]],
) -> None:
    if not cache:
        return
    source_size, source_mtime_ns = _gap_visual_source_metadata(source)
    payload = {
        "version": GAP_VISUAL_CACHE_VERSION,
        "source_size": source_size,
        "source_mtime_ns": source_mtime_ns,
        "gaps": {
            key: [score, kind]
            for key, (score, kind) in sorted(cache.items())
        },
    }
    try:
        write_text_atomic(
            Path(work) / GAP_VISUAL_CACHE_NAME,
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        )
    except OSError:
        return


def resolve_plan_status(
    *,
    blocking_reasons: Sequence[str],
    review_flags: Sequence[object],
    risky_cuts: Sequence[object],
) -> PlanStatus:
    """Return the tripartite plan status contract for plan payloads."""
    if blocking_reasons:
        return "needs_review"
    if review_flags or risky_cuts:
        return "ok_with_advisories"
    return "ok"


def _plan_media_matches(planned: MediaInfo, current: MediaInfo) -> bool:
    return (
        planned.width == current.width
        and planned.height == current.height
        and planned.fps_num == current.fps_num
        and planned.fps_den == current.fps_den
        and planned.total_frames == current.total_frames
        and planned.has_audio == current.has_audio
        and abs(float(planned.duration_sec) - float(current.duration_sec))
        <= 1e-3
    )


def _stored_plan_fingerprints(
    work: Path,
    output_dir: str | Path | None,
) -> list[str]:
    candidates: list[Path] = [
        work / "job_state.json",
        work / "manifest.json",
    ]
    if output_dir is not None and str(output_dir).strip():
        output = Path(output_dir).expanduser().resolve()
        state_dir = output / "_dados" / "state"
        if state_dir.is_dir():
            candidates.extend(sorted(state_dir.glob("*_job_state.json")))
        candidates.append(output / "job_state.json")
    fingerprints: list[str] = []
    for candidate in candidates:
        if not candidate.is_file():
            continue
        try:
            payload = json.loads(candidate.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            continue
        if not isinstance(payload, dict):
            continue
        raw = payload.get("video_fingerprint")
        if isinstance(raw, str) and raw.strip():
            fingerprints.append(raw.strip())
    return fingerprints


def previous_plan_matches_video(
    work: Path,
    video_path: str | Path,
    *,
    output_dir: str | Path | None = None,
) -> bool:
    """Return whether ``work/cut_plan.json`` belongs to this video and media."""
    try:
        previous = _load_previous_plan(work)
    except PlannerError:
        return False
    if previous is None:
        return False
    media: MediaInfo | None = None
    media_path = work / "media.json"
    if media_path.is_file():
        try:
            media = MediaInfo.model_validate_json(
                media_path.read_text(encoding="utf-8-sig")
            )
        except (OSError, ValueError):
            return False
    try:
        plan_source = Path(previous.source_path).expanduser().resolve()
        expected_source = (
            Path(media.path).expanduser().resolve()
            if media is not None
            else Path(video_path).expanduser().resolve()
        )
    except OSError:
        return False
    if plan_source != expected_source:
        return False
    if media is not None and not _plan_media_matches(previous.media, media):
        return False
    source_file = Path(previous.source_path).expanduser()
    if not source_file.is_file():
        source_file = Path(video_path).expanduser()
    if not source_file.is_file():
        return False
    try:
        current_fingerprint = compute_video_fingerprint(source_file)
    except OSError:
        return False
    stored = _stored_plan_fingerprints(work, output_dir)
    if stored and any(item != current_fingerprint for item in stored):
        return False
    return True


@dataclass
class _NonSpeechUnit:
    clip_id: int
    start_sample: int
    end_sample: int
    peak_db: float = -20.0
    dropped: bool = False
    drop_reason: str | None = None

    @property
    def acoustic_start_sample(self) -> int:
        return self.start_sample

    @property
    def acoustic_end_sample(self) -> int:
        return self.end_sample

    @property
    def is_sentence_end(self) -> bool:
        return False

    @property
    def is_non_speech(self) -> bool:
        return True


@dataclass
class _Span:
    unit_indices: list[int]
    start_sample: int
    end_sample: int
    first_word_start_sample: int
    last_word_end_sample: int
    fade_in_samples: int = 0
    fade_out_samples: int = 0
    forced_cut_in: bool = False
    forced_cut_out: bool = False


@dataclass
class _DroppedGapUnit:
    start_sample: int
    end_sample: int
    clip_id: int = -1
    dropped: bool = True
    drop_reason: str = "range"

    @property
    def acoustic_start_sample(self) -> int:
        return self.start_sample

    @property
    def acoustic_end_sample(self) -> int:
        return self.end_sample

    @property
    def is_sentence_end(self) -> bool:
        return False


@dataclass
class _PlannerState:
    manual_drop_ids: set[int] = field(default_factory=set)
    manual_drop_word_ids: set[int] = field(default_factory=set)
    keep_clip_ids: set[int] = field(default_factory=set)
    confirm_drop_clip_ids: set[int] = field(default_factory=set)
    confirm_verify_clip_ids: set[int] = field(default_factory=set)
    trims: list[ClipTrim] = field(default_factory=list)
    discard_ranges: list[DiscardRange] = field(default_factory=list)
    dead_silence_ranges: list[DiscardRange] = field(default_factory=list)
    extra_dropped_word_ids: set[int] = field(default_factory=set)
    bypass_clip_ids: set[int] = field(default_factory=set)
    review_patch_path: str = ""
    revision_origin: str = ""
    guard_notes: list[dict[str, object]] = field(default_factory=list)


def _ms_to_samples(ms: int) -> int:
    return int(ms) * (SAMPLE_RATE // 1000)


def _clamp_sample(value: int, upper: int) -> int:
    return max(0, min(int(value), max(0, upper)))


def _is_non_speech_unit(unit: object) -> bool:
    return isinstance(unit, _NonSpeechUnit)


def _unit_is_sentence_end(unit: object) -> bool:
    if _is_non_speech_unit(unit):
        return False
    return bool(getattr(unit, "is_sentence_end", False))


def _row_tokens(text: str) -> list[str]:
    return _tokens(text)


def _word_text_tokens(word: WordNode) -> list[str]:
    tokens = _tokens(word.text)
    if tokens:
        return tokens
    return _tokens(word.norm_text)


def _normalize_expected(text: str) -> str:
    return "".join(_row_tokens(text))


def _word_matches_expected(word: WordNode, expected: str | None) -> bool:
    if expected is None:
        return True
    expected_norm = _normalize_expected(expected)
    candidates = {
        _normalize_expected(word.text),
        _normalize_expected(word.norm_text),
        "".join(_word_text_tokens(word)),
    }
    return expected_norm in candidates


def _is_markup_word(word: WordNode) -> bool:
    return bool(_normalize_expected(word.text))


def _upsert_trims(trims: Sequence[ClipTrim], incoming: Sequence[ClipTrim]) -> list[ClipTrim]:
    order: list[int] = []
    mapping: dict[int, ClipTrim] = {}
    for trim in trims:
        if trim.clip_id not in mapping:
            order.append(trim.clip_id)
        mapping[trim.clip_id] = trim
    for trim in incoming:
        if trim.clip_id not in mapping:
            order.append(trim.clip_id)
        mapping[trim.clip_id] = trim
    return [mapping[clip_id] for clip_id in order]


def _verify_settings(work: Path) -> tuple[str, str, str | None]:
    language = "pt"
    model_size = "large-v3"
    hotwords: str | None = None
    transcript_path = work / "transcript.json"
    if not transcript_path.is_file():
        return language, model_size, hotwords
    try:
        payload = json.loads(transcript_path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return language, model_size, hotwords
    if not isinstance(payload, dict):
        return language, model_size, hotwords
    raw_language = payload.get("language")
    if isinstance(raw_language, str) and raw_language:
        language = raw_language
    raw_model = payload.get("model_size")
    if isinstance(raw_model, str) and raw_model:
        model_size = raw_model
    raw_hotwords = payload.get("hotwords_used")
    if isinstance(raw_hotwords, str) and raw_hotwords:
        hotwords = raw_hotwords
    return language, model_size, hotwords


def _verify_cached_hit(work: Path, signature: str, *, force_verify: bool) -> bool:
    if force_verify:
        return False
    report_path = work / "verify_report.json"
    if not report_path.is_file():
        return False
    try:
        payload = json.loads(report_path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return False
    return isinstance(payload, dict) and payload.get("plan_signature") == signature


def _load_work(work: Path) -> tuple[MediaInfo, WordGraph, np.ndarray, np.ndarray]:
    if not work.is_dir():
        raise PlannerError(f"work_dir does not exist: {work}")
    media_path = work / "media.json"
    graph_path = work / "word_graph.json"
    if not media_path.is_file():
        raise PlannerError(f"media.json not found in {work}; run cut_analyze first")
    if not graph_path.is_file():
        raise PlannerError(
            f"word_graph.json not found in {work}; run cut_analyze first"
        )
    try:
        media = MediaInfo.model_validate_json(
            media_path.read_text(encoding="utf-8-sig")
        )
        graph = WordGraph.model_validate_json(
            graph_path.read_text(encoding="utf-8-sig")
        )
        sanitize_internal_stutter_flags(graph.words, graph.clips)
    except (OSError, ValueError) as exc:
        raise PlannerError(f"invalid work directory metadata: {exc}") from exc

    rms_path = work / "rms_10ms.npy"
    if rms_path.is_file():
        rms = np.asarray(
            np.load(rms_path, allow_pickle=False),
            dtype=np.float64,
        ).ravel()
    else:
        bins = max(1, (graph.duration_samples + BIN_SAMPLES_48K - 1) // BIN_SAMPLES_48K)
        rms = np.full(bins, -80.0, dtype=np.float64)
    hf_path = work / "hf_rms_10ms.npy"
    if hf_path.is_file():
        hf_rms = np.asarray(
            np.load(hf_path, allow_pickle=False),
            dtype=np.float64,
        ).ravel()
    else:
        hf_rms = np.full(len(rms), -80.0, dtype=np.float64)
    return media, graph, rms, hf_rms


def _load_previous_plan(work: Path) -> CutPlan | None:
    plan_path = work / "cut_plan.json"
    if not plan_path.is_file():
        return None
    try:
        return CutPlan.model_validate_json(plan_path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise PlannerError(f"cannot merge invalid cut_plan.json: {exc}") from exc


def _prepare_state(
    *,
    work: Path,
    update_mode: str,
    discard_clip_ids: Sequence[int] | None,
    discard_word_ids: Sequence[int] | None = None,
    confirm_keep_clip_ids: Sequence[int] | None,
    add_discard_clip_ids: Sequence[int],
    remove_discard_clip_ids: Sequence[int],
    add_discard_word_ids: Sequence[int] = (),
    remove_discard_word_ids: Sequence[int] = (),
    add_confirm_keep_clip_ids: Sequence[int],
    confirm_drop_clip_ids: Sequence[int] | None,
    add_confirm_drop_clip_ids: Sequence[int],
    confirm_verify_clip_ids: Sequence[int] | None,
    add_confirm_verify_clip_ids: Sequence[int],
    trim_clips: Sequence[ClipTrim] | None,
    add_trim_clips: Sequence[ClipTrim],
    remove_trim_clip_ids: Sequence[int],
    discard_ranges: Sequence[DiscardRange] | None,
) -> _PlannerState:
    if update_mode not in {"replace", "merge"}:
        raise PlannerError(f"unknown update_mode: {update_mode!r}")
    previous = _load_previous_plan(work) if update_mode == "merge" else None
    state = _PlannerState()
    if previous is not None:
        state.manual_drop_ids.update(previous.dropped_clip_ids)
        state.manual_drop_word_ids.update(previous.dropped_word_ids)
        state.keep_clip_ids.update(previous.confirmed_keep_clip_ids)
        state.confirm_drop_clip_ids.update(previous.confirm_drop_clip_ids)
        state.confirm_verify_clip_ids.update(previous.confirm_verify_clip_ids)
        state.trims = list(previous.applied_trims)
        state.review_patch_path = str(
            getattr(previous, "review_patch_path", "") or ""
        )
        state.revision_origin = str(
            getattr(previous, "revision_origin", "") or ""
        )
        state.discard_ranges = [
            DiscardRange(
                start_sample=item.source_in_sample,
                end_sample=item.source_out_sample,
                reason="range",
            )
            for item in previous.removed_segments
            if item.reason == "range"
        ]
        for action in previous.auto_applied_actions:
            action_name = action.get("action")
            if action_name not in {
                "trim_dead_silence",
                "drop_consecutive_word",
            }:
                continue
            start = action.get("source_start_sample")
            end = action.get("source_end_sample")
            if (
                isinstance(start, int)
                and not isinstance(start, bool)
                and isinstance(end, int)
                and not isinstance(end, bool)
                and end > start >= 0
            ):
                if action_name == "trim_dead_silence":
                    state.dead_silence_ranges.append(
                        DiscardRange(
                            start_sample=start,
                            end_sample=end,
                            reason="dead_silence",
                        )
                    )
                else:
                    state.discard_ranges.append(
                        DiscardRange(
                            start_sample=start,
                            end_sample=end,
                            reason="consecutive_word",
                        )
                    )
    else:
        state.manual_drop_ids.update(int(item) for item in (discard_clip_ids or ()))
        state.manual_drop_word_ids.update(
            int(item) for item in (discard_word_ids or ())
        )
        state.keep_clip_ids.update(int(item) for item in (confirm_keep_clip_ids or ()))
        state.confirm_drop_clip_ids.update(
            int(item) for item in (confirm_drop_clip_ids or ())
        )
        state.confirm_verify_clip_ids.update(
            int(item) for item in (confirm_verify_clip_ids or ())
        )
        state.trims = list(trim_clips or ())
        state.discard_ranges = list(discard_ranges or ())

    if update_mode == "merge":
        state.manual_drop_ids.update(int(item) for item in (discard_clip_ids or ()))
        state.manual_drop_word_ids.update(
            int(item) for item in (discard_word_ids or ())
        )
        if trim_clips:
            state.trims = _upsert_trims(state.trims, trim_clips)
        if discard_ranges:
            state.discard_ranges.extend(discard_ranges)
    state.manual_drop_ids.update(int(item) for item in add_discard_clip_ids)
    state.manual_drop_ids.difference_update(int(item) for item in remove_discard_clip_ids)
    state.manual_drop_word_ids.update(int(item) for item in add_discard_word_ids)
    state.manual_drop_word_ids.difference_update(
        int(item) for item in remove_discard_word_ids
    )
    state.keep_clip_ids.update(int(item) for item in add_confirm_keep_clip_ids)
    state.confirm_drop_clip_ids.update(int(item) for item in add_confirm_drop_clip_ids)
    state.confirm_verify_clip_ids.update(
        int(item) for item in add_confirm_verify_clip_ids
    )
    remove_trims = {int(item) for item in remove_trim_clip_ids}
    state.trims = [trim for trim in state.trims if trim.clip_id not in remove_trims]
    state.trims = _upsert_trims(state.trims, add_trim_clips)
    seen_ranges: set[tuple[int, int]] = set()
    unique_ranges: list[DiscardRange] = []
    for discard_range in state.discard_ranges:
        key = discard_range.to_samples(SAMPLE_RATE)
        if key in seen_ranges:
            continue
        seen_ranges.add(key)
        unique_ranges.append(discard_range)
    state.discard_ranges = unique_ranges
    state.manual_drop_ids.difference_update(state.keep_clip_ids)
    return state


def _valid_sample_pair(start: object, end: object) -> tuple[int, int] | None:
    if (
        isinstance(start, int)
        and not isinstance(start, bool)
        and isinstance(end, int)
        and not isinstance(end, bool)
        and end > start >= 0
    ):
        return start, end
    return None


def _dead_silence_source_samples(
    item: Mapping[str, object],
    media_samples: int,
) -> tuple[int, int] | None:
    pair = _valid_sample_pair(
        item.get("source_start_sample"),
        item.get("source_end_sample"),
    )
    if pair is None:
        suggestion = item.get("discard_range_suggestion")
        if isinstance(suggestion, (list, tuple)) and len(suggestion) == 2:
            start_sec, end_sec = suggestion
            if (
                isinstance(start_sec, (int, float))
                and not isinstance(start_sec, bool)
                and isinstance(end_sec, (int, float))
                and not isinstance(end_sec, bool)
                and float(end_sec) > float(start_sec) >= 0.0
            ):
                pair = (
                    int(round(float(start_sec) * SAMPLE_RATE)),
                    int(round(float(end_sec) * SAMPLE_RATE)),
                )
        elif isinstance(suggestion, Mapping):
            pair = _valid_sample_pair(
                suggestion.get("start_sample"),
                suggestion.get("end_sample"),
            )
            if pair is None:
                raw_start = suggestion.get("start_sec")
                raw_end = suggestion.get("end_sec")
                if (
                    isinstance(raw_start, (int, float))
                    and not isinstance(raw_start, bool)
                    and isinstance(raw_end, (int, float))
                    and not isinstance(raw_end, bool)
                    and float(raw_end) > float(raw_start) >= 0.0
                ):
                    pair = (
                        int(round(float(raw_start) * SAMPLE_RATE)),
                        int(round(float(raw_end) * SAMPLE_RATE)),
                    )
    if pair is None:
        raw_start = item.get("source_start_sec")
        raw_end = item.get("source_end_sec")
        if (
            isinstance(raw_start, (int, float))
            and not isinstance(raw_start, bool)
            and isinstance(raw_end, (int, float))
            and not isinstance(raw_end, bool)
            and float(raw_end) > float(raw_start) >= 0.0
        ):
            pair = (
                int(round(float(raw_start) * SAMPLE_RATE)),
                int(round(float(raw_end) * SAMPLE_RATE)),
            )
    if pair is None:
        return None
    start = max(0, min(pair[0], media_samples))
    end = max(0, min(pair[1], media_samples))
    if end <= start:
        return None
    return start, end


def _active_high_confidence_word_intersects(
    words: Sequence[WordNode],
    start_sample: int,
    end_sample: int,
    *,
    protected_word_ids: set[int] | None = None,
) -> bool:
    protected = protected_word_ids or set()
    for word in words:
        if word.dropped:
            continue
        if word.word_id not in protected:
            if (
                word.asr_prob is not None
                and word.asr_prob < WORD_HIGH_CONFIDENCE_MIN
            ):
                continue
            if word.align_score < WORD_HIGH_CONFIDENCE_ALIGN_MIN:
                continue
        if (
            word.acoustic_end_sample > start_sample
            and word.acoustic_start_sample < end_sample
        ):
            return True
    return False


def _rms_range_is_silent(
    rms: np.ndarray,
    start_sample: int,
    end_sample: int,
    noise_floor_db: float,
) -> bool:
    values = np.asarray(rms, dtype=np.float64)
    if values.size == 0 or not np.isfinite(noise_floor_db):
        return False
    start_bin = max(0, int(start_sample) // BIN_SAMPLES_48K)
    end_bin = (int(end_sample) + BIN_SAMPLES_48K - 1) // BIN_SAMPLES_48K
    if start_bin >= int(values.size) or end_bin > int(values.size):
        return False
    if end_bin <= start_bin:
        return False
    window = values[start_bin:end_bin]
    if window.size == 0 or not bool(np.all(np.isfinite(window))):
        return False
    threshold = float(noise_floor_db) + DEAD_SILENCE_RMS_MARGIN_DB
    return bool(np.all(window <= threshold))


def _safe_dead_silence_ranges(
    dead_silences: Sequence[Mapping[str, object]],
    *,
    active_words: Sequence[WordNode],
    rms: np.ndarray,
    noise_floor_db: float,
    media_samples: int,
    already_applied: Sequence[DiscardRange] = (),
    protected_word_ids: set[int] | None = None,
) -> list[tuple[int, int]]:
    """Return fail-closed source ranges safe for automatic dead-silence trim."""
    margin = _ms_to_samples(DEAD_SILENCE_EDGE_MARGIN_MS)
    applied_samples = [
        discard_range.to_samples(SAMPLE_RATE)
        for discard_range in already_applied
    ]
    safe: list[tuple[int, int]] = []
    for item in dead_silences:
        source_range = _dead_silence_source_samples(item, media_samples)
        if source_range is None:
            continue
        start, end = source_range
        if any(
            applied_start < end and applied_end > start
            for applied_start, applied_end in applied_samples
        ):
            continue
        check_start = max(0, start - margin)
        check_end = min(media_samples, end + margin)
        if check_end <= check_start:
            continue
        if _active_high_confidence_word_intersects(
            active_words,
            check_start,
            check_end,
            protected_word_ids=protected_word_ids,
        ):
            continue
        if not _rms_range_is_silent(
            rms,
            check_start,
            check_end,
            noise_floor_db,
        ):
            continue
        if any(
            existing_start < end and existing_end > start
            for existing_start, existing_end in safe
        ):
            continue
        safe.append((start, end))
    return safe


def _auto_safe_dead_silence_ranges(
    dead_silences: Sequence[Mapping[str, object]],
    *,
    active_words: Sequence[WordNode],
    rms: np.ndarray,
    noise_floor_db: float,
    media_samples: int,
    already_applied: Sequence[DiscardRange] = (),
) -> list[tuple[int, int]]:
    """Trim dead-silence suggestions away from active speech (60 ms margin)."""
    margin = _ms_to_samples(AUTO_DEAD_SILENCE_MARGIN_MS)
    min_duration = int(round(AUTO_DEAD_SILENCE_MIN_SEC * SAMPLE_RATE))
    applied_samples = [
        discard_range.to_samples(SAMPLE_RATE)
        for discard_range in already_applied
    ]
    words = sorted(
        (
            word
            for word in clamp_stretched_word_bounds(
                [word.model_copy(deep=True) for word in active_words if not word.dropped],
                rms,
                media_samples=media_samples,
            )
            if not word.dropped
        ),
        key=lambda item: (item.acoustic_start_sample, item.acoustic_end_sample),
    )
    safe: list[tuple[int, int]] = []
    for item in dead_silences:
        source_range = _dead_silence_source_samples(item, media_samples)
        if source_range is None:
            continue
        start, end = source_range
        if any(
            applied_start < end and applied_end > start
            for applied_start, applied_end in applied_samples
        ):
            continue
        changed = True
        while changed and end > start:
            changed = False
            for word in words:
                word_start = int(word.acoustic_start_sample)
                word_end = int(word.acoustic_end_sample)
                if word_end <= start:
                    if start - word_end < margin:
                        start = word_end + margin
                        changed = True
                elif word_start >= end:
                    if word_start - end < margin:
                        end = word_start - margin
                        changed = True
                else:
                    if word_start + word_end <= start + end:
                        start = word_end + margin
                    else:
                        end = word_start - margin
                    changed = True
                if end <= start:
                    break
        start = max(0, min(start, media_samples))
        end = max(0, min(end, media_samples))
        if end - start < min_duration:
            continue
        if any(
            applied_start < end and applied_end > start
            for applied_start, applied_end in applied_samples
        ):
            continue
        if any(
            word.acoustic_end_sample > start
            and word.acoustic_start_sample < end
            for word in words
        ):
            continue
        if not _rms_range_is_silent(
            rms,
            start,
            end,
            noise_floor_db,
        ):
            continue
        if any(
            existing_start < end and existing_end > start
            for existing_start, existing_end in safe
        ):
            continue
        safe.append((start, end))
    return safe


def _auto_consecutive_word_ranges(
    heard_repetitions: Sequence[Mapping[str, object]],
    *,
    active_words: Sequence[WordNode],
    media_samples: int,
    already_applied: Sequence[DiscardRange] = (),
    protected_word_ids: set[int] | None = None,
) -> list[tuple[int, int, str]]:
    """Return safe source ranges for adjacent consecutive-word repeats."""
    applied_samples = [
        discard_range.to_samples(SAMPLE_RATE)
        for discard_range in already_applied
    ]
    words = sorted(
        (word for word in active_words if not word.dropped),
        key=lambda item: (item.acoustic_start_sample, item.acoustic_end_sample),
    )
    eligible: list[tuple[int, int, str]] = []
    for raw_item in heard_repetitions:
        if not isinstance(raw_item, Mapping):
            continue
        if str(raw_item.get("kind") or "") != "consecutive_word":
            continue
        phrase_tokens = _tokens(
            str(raw_item.get("words") or raw_item.get("snippet") or "")
        )
        repeated = str(raw_item.get("repeated_token") or "").strip()
        if not repeated and phrase_tokens:
            repeated = phrase_tokens[0]
        if not repeated:
            continue
        raw_gap = raw_item.get("gap_sec", raw_item.get("hesitation_sec"))
        gap_sec: float | None = None
        if isinstance(raw_gap, (int, float)) and not isinstance(raw_gap, bool):
            gap_sec = float(raw_gap)
        if repeated not in AUTO_CONSECUTIVE_SHORT_WORDS and (
            gap_sec is None or gap_sec <= CONSECUTIVE_HESITATION_SEC
        ):
            continue
        source_range = _dead_silence_source_samples(raw_item, media_samples)
        if source_range is None:
            continue
        start, end = source_range
        if end <= start:
            continue
        if any(
            applied_start < end and applied_end > start
            for applied_start, applied_end in applied_samples
        ):
            continue
        overlapping = [
            word
            for word in words
            if word.acoustic_start_sample < end
            and word.acoustic_end_sample > start
        ]
        if len(overlapping) != 1:
            continue
        candidate = overlapping[0]
        if candidate.word_id in (protected_word_ids or set()):
            continue
        if _word_token(candidate) != repeated:
            continue
        has_later_pair = any(
            other.word_id != candidate.word_id
            and _word_token(other) == repeated
            and other.acoustic_start_sample >= end - 1
            and other.acoustic_start_sample - candidate.acoustic_end_sample
            <= 2 * SAMPLE_RATE
            for other in words
        )
        if not has_later_pair:
            continue
        if any(
            existing_start < end and existing_end > start
            for existing_start, existing_end, _token in eligible
        ):
            continue
        eligible.append((start, end, repeated))
    return eligible


def _apply_dead_silence_fades(
    segments: list[CutSegment],
    ranges: Sequence[DiscardRange],
) -> None:
    if not segments or not ranges:
        return
    minimum_fade = _ms_to_samples(DEAD_SILENCE_FADE_MS)
    for discard_range in ranges:
        start, end = discard_range.to_samples(SAMPLE_RATE)
        if end <= start:
            continue
        before = [
            (index, segment)
            for index, segment in enumerate(segments)
            if segment.audio_source_out_sample <= start
        ]
        if before:
            index, segment = max(
                before,
                key=lambda pair: pair[1].audio_source_out_sample,
            )
            duration = (
                segment.audio_source_out_sample
                - segment.audio_source_in_sample
            )
            limit = max(0, duration - 1 - segment.fade_in_samples)
            fade_out = min(max(segment.fade_out_samples, minimum_fade), limit)
            if (
                fade_out != segment.fade_out_samples
                or not segment.force_fade_out
            ):
                segments[index] = segment.model_copy(
                    update={
                        "fade_out_samples": fade_out,
                        "force_fade_out": True,
                    }
                )
        after = [
            (index, segment)
            for index, segment in enumerate(segments)
            if segment.audio_source_in_sample >= end
        ]
        if after:
            index, segment = min(
                after,
                key=lambda pair: pair[1].audio_source_in_sample,
            )
            duration = (
                segment.audio_source_out_sample
                - segment.audio_source_in_sample
            )
            limit = max(0, duration - 1 - segment.fade_out_samples)
            fade_in = min(max(segment.fade_in_samples, minimum_fade), limit)
            if (
                fade_in != segment.fade_in_samples
                or not segment.force_fade_in
            ):
                segments[index] = segment.model_copy(
                    update={
                        "fade_in_samples": fade_in,
                        "force_fade_in": True,
                    }
                )


def _apply_boundary_echo_fades(
    segments: Sequence[CutSegment],
    word_nodes: Sequence[WordNode],
    auto_applied_actions: Sequence[Mapping[str, object]],
) -> list[CutSegment]:
    if not segments:
        return list(segments)
    echo_word_ids: set[int] = set()
    for entry in auto_applied_actions:
        if not isinstance(entry, Mapping):
            continue
        if entry.get("kind") != "short_boundary_echo":
            continue
        word_id = entry.get("word_id")
        if isinstance(word_id, int) and not isinstance(word_id, bool):
            echo_word_ids.add(word_id)
    if not echo_word_ids:
        return list(segments)
    words_by_id = {int(word.word_id): word for word in word_nodes}
    minimum_fade = _ms_to_samples(BOUNDARY_ECHO_FADE_MIN_MS)
    updated = list(segments)
    for word_id in sorted(echo_word_ids):
        word = words_by_id.get(word_id)
        if word is None or not word.dropped:
            continue
        start = int(word.acoustic_start_sample)
        end = int(word.acoustic_end_sample)
        before = [
            (index, segment)
            for index, segment in enumerate(updated)
            if segment.audio_source_out_sample <= start
        ]
        if before:
            index, segment = max(
                before,
                key=lambda pair: pair[1].audio_source_out_sample,
            )
            duration = (
                segment.audio_source_out_sample
                - segment.audio_source_in_sample
            )
            limit = max(0, duration - 1 - segment.fade_in_samples)
            fade_out = min(
                max(segment.fade_out_samples, minimum_fade),
                limit,
            )
            if (
                fade_out != segment.fade_out_samples
                or not segment.force_fade_out
            ):
                updated[index] = segment.model_copy(
                    update={
                        "fade_out_samples": fade_out,
                        "force_fade_out": True,
                    }
                )
        after = [
            (index, segment)
            for index, segment in enumerate(updated)
            if segment.audio_source_in_sample >= end
        ]
        if after:
            index, segment = min(
                after,
                key=lambda pair: pair[1].audio_source_in_sample,
            )
            duration = (
                segment.audio_source_out_sample
                - segment.audio_source_in_sample
            )
            limit = max(0, duration - 1 - segment.fade_out_samples)
            fade_in = min(
                max(segment.fade_in_samples, minimum_fade),
                limit,
            )
            if (
                fade_in != segment.fade_in_samples
                or not segment.force_fade_in
            ):
                updated[index] = segment.model_copy(
                    update={
                        "fade_in_samples": fade_in,
                        "force_fade_in": True,
                    }
                )
    return updated


def _clip_words(
    word_nodes: Sequence[WordNode],
) -> dict[int, list[WordNode]]:
    by_clip: dict[int, list[WordNode]] = {}
    for word in word_nodes:
        by_clip.setdefault(word.clip_id, []).append(word)
    for clip_id, words in by_clip.items():
        by_clip[clip_id] = sorted(
            words,
            key=lambda item: (item.index_in_clip, item.word_id),
        )
    return by_clip


def _validate_and_apply_trims(
    word_nodes: list[WordNode],
    clips: Sequence[AtomicClip],
    trims: Sequence[ClipTrim],
) -> list[ClipTrim]:
    by_clip = _clip_words(word_nodes)
    known_clips = {clip.clip_id for clip in clips}
    validated: list[ClipTrim] = []
    for trim in trims:
        if trim.clip_id not in known_clips or trim.clip_id not in by_clip:
            raise PlannerError(
                f"trim_index_out_of_range: clip {trim.clip_id} has no words"
            )
        clip_words = by_clip[trim.clip_id]
        count = len(clip_words)
        start_index = trim.trim_start_at_word_index
        end_index = trim.trim_end_before_word_index
        if start_index is not None:
            if start_index < 0 or start_index >= count:
                raise PlannerError(
                    f"trim_index_out_of_range: clip {trim.clip_id} "
                    f"start={start_index} len={count}"
                )
            if not _word_matches_expected(
                clip_words[start_index],
                trim.expected_start_word,
            ):
                raise PlannerError(
                    f"trim_word_mismatch: clip {trim.clip_id} expected "
                    f"{trim.expected_start_word!r} at {start_index}, "
                    f"got {clip_words[start_index].text!r}"
                )
        if end_index is not None:
            if end_index < 0 or end_index > count:
                raise PlannerError(
                    f"trim_index_out_of_range: clip {trim.clip_id} "
                    f"end_before={end_index} len={count}"
                )
            if end_index < count:
                if not _word_matches_expected(
                    clip_words[end_index],
                    trim.expected_end_before_word,
                ):
                    raise PlannerError(
                        f"trim_word_mismatch: clip {trim.clip_id} expected "
                        f"{trim.expected_end_before_word!r} at {end_index}, "
                        f"got {clip_words[end_index].text!r}"
                    )
            elif trim.expected_end_before_word is not None:
                raise PlannerError(
                    f"trim_word_mismatch: clip {trim.clip_id} expected "
                    f"{trim.expected_end_before_word!r} at {end_index}, "
                    "but clip has no such word"
                )
        if (
            start_index is not None
            and end_index is not None
            and start_index >= end_index
        ):
            raise PlannerError(
                f"trim_bounds_conflict: clip {trim.clip_id} "
                f"start={start_index} end_before={end_index}"
            )
        exclusions: list[tuple[int, int]] = []
        for excision in trim.excise_ranges:
            start = excision.start_word_index
            end = excision.end_before_word_index
            if start < 0 or end > count or start >= end:
                raise PlannerError(
                    f"trim_index_out_of_range: clip {trim.clip_id} "
                    f"excision [{start}, {end}) len={count}"
                )
            if not _word_matches_expected(
                clip_words[start],
                excision.expected_start_word,
            ):
                raise PlannerError(
                    f"trim_word_mismatch: clip {trim.clip_id} expected "
                    f"{excision.expected_start_word!r} at {start}, "
                    f"got {clip_words[start].text!r}"
                )
            if excision.expected_end_before_word is not None:
                if end >= count or not _word_matches_expected(
                    clip_words[end],
                    excision.expected_end_before_word,
                ):
                    got = clip_words[end].text if end < count else None
                    raise PlannerError(
                        f"trim_word_mismatch: clip {trim.clip_id} expected "
                        f"{excision.expected_end_before_word!r} at {end}, "
                        f"got {got!r}"
                    )
            exclusions.append((start, end))
        exclusions.sort()
        for previous, current in zip(exclusions, exclusions[1:], strict=False):
            if current[0] < previous[1]:
                raise PlannerError(
                    f"overlapping_excisions: clip {trim.clip_id} "
                    f"{previous} overlaps {current}"
                )
        for index, word in enumerate(clip_words):
            dropped = False
            if start_index is not None and index < start_index:
                dropped = True
            if end_index is not None and index >= end_index:
                dropped = True
            if any(start <= index < end for start, end in exclusions):
                dropped = True
            if dropped and not word.dropped:
                word.dropped = True
                word.drop_reason = "trim"
        validated.append(trim)
    return validated


def _opening_protected_word_ids(
    graph: WordGraph,
    word_nodes: Sequence[WordNode],
) -> set[int]:
    """Word ids of the opening sentence protected from automatic drops."""
    tokens = [_word_token(word) for word in word_nodes]
    indices = _opening_block_word_indices(word_nodes, tokens, graph.clips)
    if not indices:
        return set()
    if _opening_retake_proven_after(word_nodes, graph.clips, indices):
        return set()
    return {word_nodes[index].word_id for index in indices}


def _auto_drop_retakes(
    word_nodes: list[WordNode],
    clips: Sequence[AtomicClip],
    keep_clip_ids: set[int],
    *,
    aggressiveness: str = "tight",
    protected_clip_ids: set[int] | None = None,
    guard_notes: list[dict[str, object]] | None = None,
    bypass_clip_ids: Sequence[int] = (),
) -> int:
    speech_clips = sorted(
        (clip for clip in clips if clip.kind == "speech"),
        key=lambda item: item.start_sample,
    )
    phrase_keep_by_drop: dict[int, set[int]] = {}
    for finding in detect_phrase_repetitions(
        speech_clips,
        max_clip_distance=4,
        max_window_sec=45.0,
        min_similarity=0.65,
    ):
        if finding.get("action_type") != "drop":
            continue
        if max(
            float(finding.get("similarity") or 0.0),
            float(finding.get("containment") or 0.0),
        ) < 0.65:
            continue
        keep_id = finding.get("keep_clip_id")
        if not isinstance(keep_id, int) or isinstance(keep_id, bool):
            continue
        for raw_drop in finding.get("drop_clip_ids") or []:
            if isinstance(raw_drop, int) and not isinstance(raw_drop, bool):
                phrase_keep_by_drop.setdefault(raw_drop, set()).add(keep_id)
    tokens_by_clip: dict[int, list[str]] = {}
    for clip in speech_clips:
        tokens_by_clip[clip.clip_id] = [
            token
            for word in word_nodes
            if word.clip_id == clip.clip_id
            for token in _word_text_tokens(word)
        ]
    word_tokens = [_word_token(word) for word in word_nodes]
    opening_indices = _opening_block_word_indices(
        word_nodes,
        word_tokens,
        clips,
    )
    opening_clip_id: int | None = None
    opening_tokens: list[str] = []
    opening_start_sample: int | None = None
    opening_text = ""
    opening_aborted = False
    if opening_indices:
        first_index = min(opening_indices)
        opening_clip_id = word_nodes[first_index].clip_id
        opening_tokens = [
            word_tokens[index]
            for index in sorted(opening_indices)
            if word_tokens[index]
        ]
        opening_start_sample = min(
            word_nodes[index].acoustic_start_sample
            for index in opening_indices
        )
        opening_text = " ".join(
            word_nodes[index].text
            for index in sorted(opening_indices)
            if word_nodes[index].text
        )
        opening_aborted = any(
            clip.clip_id == opening_clip_id
            and (
                "ABORTED" in clip.flags
                or clip.text.strip().endswith(("...", "…"))
            )
            for clip in speech_clips
        )
    protected = set(protected_clip_ids or ())
    groups: dict[int, list[AtomicClip]] = {}
    for clip in speech_clips:
        if clip.retake_group is not None:
            groups.setdefault(clip.retake_group, []).append(clip)
    dropped_clips = 0
    phrase_bypass_ids: set[int] = set()
    pending_word_ids: dict[int, list[int]] = {}
    pending_clips: dict[int, AtomicClip] = {}
    for group_clips in groups.values():
        if len(group_clips) < 2:
            continue
        last_clip = group_clips[-1]
        last_word_ids = [
            word.word_id for word in word_nodes if word.clip_id == last_clip.clip_id
        ]
        last_tokens = [
            token
            for word_id in last_word_ids
            for token in _word_text_tokens(word_nodes[word_id])
        ]
        for clip in group_clips[:-1]:
            if clip.clip_id in keep_clip_ids or clip.clip_id in protected:
                continue
            phrase_proven = last_clip.clip_id in phrase_keep_by_drop.get(
                clip.clip_id,
                set(),
            )
            if not phrase_proven and len(last_tokens) < 5:
                continue
            is_opening_clip = (
                opening_clip_id is not None
                and clip.clip_id == opening_clip_id
            )
            if is_opening_clip and not phrase_proven:
                if not opening_retake_is_proven(
                    opening_tokens,
                    last_tokens,
                    opening_start_sample=opening_start_sample,
                    later_start_sample=last_clip.start_sample,
                    opening_text=opening_text,
                    opening_aborted=opening_aborted,
                ):
                    continue
            clip_word_ids = [
                word.word_id for word in word_nodes if word.clip_id == clip.clip_id
            ]
            clip_tokens = [
                token
                for word_id in clip_word_ids
                for token in _word_text_tokens(word_nodes[word_id])
            ]
            if not phrase_proven and len(clip_tokens) < 5:
                continue
            if (
                not phrase_proven
                and not (
                    aggressiveness == "balanced" and is_opening_clip
                )
            ):
                ratio = SequenceMatcher(
                    None,
                    " ".join(clip_tokens),
                    " ".join(last_tokens),
                    autojunk=False,
                ).ratio()
                if ratio < 0.94:
                    continue
            if aggressiveness == "balanced":
                clip_words = [
                    word
                    for word in word_nodes
                    if word.clip_id == clip.clip_id
                ]
                last_words = [
                    word
                    for word in word_nodes
                    if word.clip_id == last_clip.clip_id
                ]
                clip_start = min(
                    (word.acoustic_start_sample for word in clip_words),
                    default=clip.start_sample,
                )
                clip_end = max(
                    (word.acoustic_end_sample for word in clip_words),
                    default=clip.end_sample,
                )
                last_start = min(
                    (
                        word.acoustic_start_sample
                        for word in last_words
                    ),
                    default=last_clip.start_sample,
                )
                last_end = max(
                    (word.acoustic_end_sample for word in last_words),
                    default=last_clip.end_sample,
                )
                clip_duration = max(1, clip_end - clip_start)
                last_duration = max(1, last_end - last_start)
                window_samples = int(
                    round(BALANCED_RETAKE_WINDOW_SEC * SAMPLE_RATE)
                )
                nearby_tokens = [
                    token
                    for word in word_nodes
                    if word.clip_id != clip.clip_id
                    and not word.dropped
                    and word.acoustic_end_sample
                    >= clip_start - window_samples
                    and word.acoustic_start_sample
                    <= clip_end + window_samples
                    for token in _word_text_tokens(word)
                ]
                if not retake_content_preserved(
                    clip_tokens,
                    nearby_tokens,
                    clip_duration_samples=clip_duration,
                    reference_duration_samples=last_duration,
                ):
                    continue
            dropped_word_ids: list[int] = []
            for word_id in clip_word_ids:
                word = word_nodes[word_id]
                if not word.dropped:
                    word.dropped = True
                    word.drop_reason = "retake"
                    dropped_word_ids.append(word_id)
            pending_word_ids[clip.clip_id] = dropped_word_ids
            pending_clips[clip.clip_id] = clip
            if phrase_proven:
                phrase_bypass_ids.add(clip.clip_id)
            dropped_clips += 1
    if pending_clips:

        def _proxy(
            clip: AtomicClip,
            *,
            only_active: bool,
        ) -> dict[str, Any]:
            clip_words = [
                word
                for word in word_nodes
                if word.clip_id == clip.clip_id
                and (not only_active or not word.dropped)
            ]
            text = (
                " ".join(word.text for word in clip_words).strip()
                or (clip.text if not only_active else "")
            )
            start = min(
                (word.acoustic_start_sample for word in clip_words),
                default=clip.start_sample,
            )
            end = max(
                (word.acoustic_end_sample for word in clip_words),
                default=clip.end_sample,
            )
            return {
                "clip_id": clip.clip_id,
                "kind": clip.kind,
                "flags": list(clip.flags),
                "text": text,
                "start_sample": int(start),
                "end_sample": int(max(start + 1, end)),
                "vad_speech_prob": clip.vad_speech_prob,
                "words": [
                    {
                        "text": word.text,
                        "start_sample": word.acoustic_start_sample,
                        "end_sample": word.acoustic_end_sample,
                    }
                    for word in clip_words
                ],
            }

        pending_ids = set(pending_clips)
        kept_proxies = [
            _proxy(clip, only_active=True)
            for clip in speech_clips
            if clip.clip_id not in pending_ids
            and any(
                word.clip_id == clip.clip_id and not word.dropped
                for word in word_nodes
            )
        ]
        dropped_proxies = [
            _proxy(pending_clips[clip_id], only_active=False)
            for clip_id in sorted(pending_ids)
        ]
        recall_result = guard_unique_word_recall(
            kept_proxies,
            dropped_proxies,
            bypass_clip_ids=tuple(
                dict.fromkeys(
                    [*bypass_clip_ids, *sorted(phrase_bypass_ids)]
                )
            ),
        )
        reverted_ids = {
            int(clip_id)
            for clip_id in recall_result.reverted_clip_ids
            if isinstance(clip_id, int) and not isinstance(clip_id, bool)
        }
        if reverted_ids:
            for clip_id in reverted_ids:
                for word_id in pending_word_ids.get(clip_id, ()):
                    word = word_nodes[word_id]
                    word.dropped = False
                    word.drop_reason = None
            dropped_clips = max(0, dropped_clips - len(reverted_ids))
            if guard_notes is not None:
                guard_notes.extend(recall_result.review_flags)
    return dropped_clips


def _mark_span_edges(
    *,
    first_unit: Any,
    last_unit: Any,
    dropped_before: Sequence[Any],
    dropped_after: Sequence[Any],
    edge_guard: int,
    crossfade_ms: int,
    rms: np.ndarray,
    media_samples: int,
) -> tuple[int, int, int, int, bool, bool]:
    crossfade = _ms_to_samples(crossfade_ms)
    left_ext = min(edge_guard, max(0, first_unit.acoustic_start_sample))
    fade_in = 0
    forced_in = False
    if dropped_before:
        previous_dropped = max(
            dropped_before,
            key=lambda item: item.acoustic_end_sample,
        )
        gap = (
            first_unit.acoustic_start_sample
            - previous_dropped.acoustic_end_sample
        )
        left_ext = min(edge_guard, max(0, gap))
        if gap < FRAME_THIRTY_MS_SAMPLES:
            min_sample = max(0, previous_dropped.acoustic_end_sample)
            max_sample = first_unit.acoustic_start_sample
            target = first_unit.acoustic_start_sample - left_ext
            if max_sample > min_sample:
                target = max(min_sample, min(target, max_sample))
                snapped = snap_coarticulation_cut(
                    target,
                    rms,
                    window_ms=25,
                    min_sample=min_sample,
                    max_sample=max_sample,
                )
                left_ext = max(0, first_unit.acoustic_start_sample - snapped)
            fade_in = max(crossfade, _ms_to_samples(COARTICULATION_FADE_MIN_MS))
            forced_in = True
        else:
            fade_in = 0
    start_sample = _clamp_sample(
        first_unit.acoustic_start_sample - left_ext,
        media_samples,
    )

    right_ext = min(
        edge_guard,
        max(0, media_samples - last_unit.acoustic_end_sample),
    )
    fade_out = 0
    forced_out = False
    if dropped_after:
        following_dropped = min(
            dropped_after,
            key=lambda item: item.acoustic_start_sample,
        )
        gap = (
            following_dropped.acoustic_start_sample
            - last_unit.acoustic_end_sample
        )
        right_ext = min(edge_guard, max(0, gap))
        if gap < FRAME_THIRTY_MS_SAMPLES:
            min_sample = last_unit.acoustic_end_sample
            max_sample = max(min_sample, following_dropped.acoustic_start_sample)
            target = last_unit.acoustic_end_sample + right_ext
            if max_sample > min_sample:
                target = max(min_sample, min(target, max_sample))
                snapped = snap_coarticulation_cut(
                    target,
                    rms,
                    window_ms=25,
                    min_sample=min_sample,
                    max_sample=max_sample,
                )
                right_ext = max(0, snapped - last_unit.acoustic_end_sample)
            fade_out = max(
                crossfade,
                _ms_to_samples(COARTICULATION_FADE_MIN_MS),
            )
            forced_out = True
        else:
            fade_out = 0
    end_sample = _clamp_sample(
        max(start_sample + 1, last_unit.acoustic_end_sample + right_ext),
        media_samples,
    )
    return start_sample, end_sample, fade_in, fade_out, forced_in, forced_out


def _build_spans(
    units: Sequence[Any],
    *,
    spacing: Any,
    rms: np.ndarray,
    media_samples: int,
    dead_tail_word_ids: set[int] | None = None,
) -> list[_Span]:
    kept_indices = [
        index for index, unit in enumerate(units) if not unit.dropped
    ]
    if not kept_indices:
        raise PlannerError("no kept units after discards")
    edge_guard = _ms_to_samples(spacing.edge_guard_ms)
    min_cut = _ms_to_samples(spacing.min_cut_silence_ms)
    word_min_cut = _ms_to_samples(spacing.word_gap_ms)
    sentence_min_cut = _ms_to_samples(spacing.sentence_gap_ms)
    crossfade_ms = int(spacing.crossfade_ms)

    first_index = kept_indices[0]
    first_unit = units[first_index]
    leading_dropped = [
        units[index]
        for index in range(0, first_index)
        if units[index].dropped
    ]
    span_start, _unused_end, fade_in, _unused_out, forced_in, _ = _mark_span_edges(
        first_unit=first_unit,
        last_unit=first_unit,
        dropped_before=leading_dropped,
        dropped_after=(),
        edge_guard=edge_guard,
        crossfade_ms=crossfade_ms,
        rms=rms,
        media_samples=media_samples,
    )
    current_indices = [first_index]
    current_start = span_start
    current_fade_in = fade_in
    current_forced_in = forced_in
    spans: list[_Span] = []

    for previous_index, current_index in zip(
        kept_indices,
        kept_indices[1:],
        strict=False,
    ):
        previous_unit = units[previous_index]
        current_unit = units[current_index]
        between = [
            units[index]
            for index in range(previous_index + 1, current_index)
            if units[index].dropped
        ]
        previous_end = int(previous_unit.acoustic_end_sample)
        current_start_sample = int(current_unit.acoustic_start_sample)
        raw_gap = current_start_sample - previous_end
        internal_silence_cut = int(
            round(INTERNAL_SILENCE_SPLIT_SEC * SAMPLE_RATE)
        )
        should_break = (
            bool(between)
            or raw_gap >= min_cut
            or raw_gap >= internal_silence_cut
        )
        if not should_break:
            current_indices.append(current_index)
            continue

        target_gap = (
            sentence_min_cut
            if (
                _unit_is_sentence_end(previous_unit)
                or _is_non_speech_unit(previous_unit)
                or _is_non_speech_unit(current_unit)
            )
            else word_min_cut
        )
        half = target_gap // 2
        if target_gap >= 2 * edge_guard:
            desired_left = half
            desired_right = target_gap - half
        else:
            desired_left = max(edge_guard, half)
            desired_right = max(edge_guard, target_gap - half)
        if between:
            first_dropped = min(
                between,
                key=lambda item: item.acoustic_start_sample,
            )
            last_dropped = max(
                between,
                key=lambda item: item.acoustic_end_sample,
            )
            available_right = max(
                0,
                int(first_dropped.acoustic_start_sample) - previous_end,
            )
            available_left = max(
                0,
                current_start_sample - int(last_dropped.acoustic_end_sample),
            )
        else:
            available_right = max(0, raw_gap)
            available_left = max(0, raw_gap)
        left_ext = min(desired_left, available_right)
        right_ext = min(desired_right, available_left)
        if not between and left_ext + right_ext > max(0, raw_gap):
            left_ext = min(left_ext, max(0, raw_gap))
            right_ext = max(0, min(right_ext, max(0, raw_gap) - left_ext))
        left_fade = _ms_to_samples(crossfade_ms)
        right_fade = _ms_to_samples(crossfade_ms)
        forced_out = False
        forced_in_next = False
        if between:
            first_dropped = min(
                between,
                key=lambda item: item.acoustic_start_sample,
            )
            last_dropped = max(
                between,
                key=lambda item: item.acoustic_end_sample,
            )
            if (
                int(first_dropped.acoustic_start_sample)
                - previous_end
                < FRAME_THIRTY_MS_SAMPLES
            ):
                min_sample = previous_end
                max_sample = max(
                    min_sample,
                    int(first_dropped.acoustic_start_sample),
                )
                target = previous_end + left_ext
                if max_sample > min_sample:
                    snapped = snap_coarticulation_cut(
                        max(min_sample, min(target, max_sample)),
                        rms,
                        window_ms=25,
                        min_sample=min_sample,
                        max_sample=max_sample,
                    )
                    left_ext = max(0, snapped - previous_end)
                left_fade = max(
                    left_fade,
                    _ms_to_samples(COARTICULATION_FADE_MIN_MS),
                )
                forced_out = True
            if (
                current_start_sample
                - int(last_dropped.acoustic_end_sample)
                < FRAME_THIRTY_MS_SAMPLES
            ):
                min_sample = max(0, int(last_dropped.acoustic_end_sample))
                max_sample = current_start_sample
                target = current_start_sample - right_ext
                if max_sample > min_sample:
                    snapped = snap_coarticulation_cut(
                        max(min_sample, min(target, max_sample)),
                        rms,
                        window_ms=25,
                        min_sample=min_sample,
                        max_sample=max_sample,
                    )
                    right_ext = max(0, current_start_sample - snapped)
                right_fade = max(
                    right_fade,
                    _ms_to_samples(COARTICULATION_FADE_MIN_MS),
                )
                forced_in_next = True
        span_end = _clamp_sample(
            max(
                current_start + 1,
                previous_end + left_ext,
            ),
            media_samples,
        )
        spans.append(
            _Span(
                unit_indices=list(current_indices),
                start_sample=current_start,
                end_sample=span_end,
                first_word_start_sample=int(
                    units[current_indices[0]].acoustic_start_sample
                ),
                last_word_end_sample=previous_end,
                fade_in_samples=current_fade_in,
                fade_out_samples=left_fade,
                forced_cut_in=current_forced_in,
                forced_cut_out=forced_out,
            )
        )
        current_indices = [current_index]
        current_start = _clamp_sample(
            current_start_sample - right_ext,
            media_samples,
        )
        current_fade_in = right_fade
        current_forced_in = forced_in_next

    last_index = kept_indices[-1]
    last_unit = units[last_index]
    trailing_dropped = [
        units[index]
        for index in range(last_index + 1, len(units))
        if units[index].dropped
    ]
    (
        _unused_start,
        span_end,
        _unused_in,
        fade_out,
        _,
        forced_out,
    ) = _mark_span_edges(
        first_unit=last_unit,
        last_unit=last_unit,
        dropped_before=(),
        dropped_after=trailing_dropped,
        edge_guard=edge_guard,
        crossfade_ms=crossfade_ms,
        rms=rms,
        media_samples=media_samples,
    )
    span_end = _clamp_sample(max(current_start + 1, span_end), media_samples)
    spans.append(
        _Span(
            unit_indices=list(current_indices),
            start_sample=current_start,
            end_sample=span_end,
            first_word_start_sample=int(
                units[current_indices[0]].acoustic_start_sample
            ),
            last_word_end_sample=int(last_unit.acoustic_end_sample),
            fade_in_samples=current_fade_in,
            fade_out_samples=fade_out,
            forced_cut_in=current_forced_in,
            forced_cut_out=forced_out,
        )
    )
    for span in spans:
        _unused_start, trimmed_end, fade_samples = trim_dead_tail_bounds(
            span.start_sample,
            span.end_sample,
            rms,
            media_samples=media_samples,
        )
        if trimmed_end < span.end_sample:
            span.end_sample = trimmed_end
            span.last_word_end_sample = min(
                span.last_word_end_sample, trimmed_end
            )
            span.fade_out_samples = max(
                span.fade_out_samples, fade_samples
            )
        if dead_tail_word_ids and span.unit_indices:
            last_unit = units[span.unit_indices[-1]]
            if (
                isinstance(last_unit, WordNode)
                and last_unit.word_id in dead_tail_word_ids
            ):
                span.fade_out_samples = max(
                    span.fade_out_samples,
                    _ms_to_samples(DEAD_TAIL_FADE_MS),
                )
    return spans


def _sample_to_frame_floor(sample: int, fps_num: int, fps_den: int) -> int:
    denominator = SAMPLE_RATE * fps_den
    return (max(0, int(sample)) * fps_num) // denominator


def _sample_to_frame_ceil(sample: int, fps_num: int, fps_den: int) -> int:
    denominator = SAMPLE_RATE * fps_den
    numerator = max(0, int(sample)) * fps_num
    return -(-numerator // denominator)


def _rms_at_sample(rms_db_10ms: np.ndarray, sample: int) -> float:
    if rms_db_10ms.size == 0:
        return float("-inf")
    index = max(
        0,
        min(int(sample) // BIN_SAMPLES_48K, rms_db_10ms.size - 1),
    )
    value = float(rms_db_10ms[index])
    return value if np.isfinite(value) else float("-inf")


def _merge_frame_spans(
    spans: Sequence[_Span],
    frames_in: Sequence[int],
    frames_out: Sequence[int],
) -> tuple[list[_Span], list[int], list[int]]:
    merged_spans: list[_Span] = []
    merged_in: list[int] = []
    merged_out: list[int] = []
    for span, frame_in, frame_out in zip(
        spans,
        frames_in,
        frames_out,
        strict=False,
    ):
        if merged_spans and merged_out[-1] >= frame_in:
            previous = merged_spans[-1]
            merged_spans[-1] = _Span(
                unit_indices=[*previous.unit_indices, *span.unit_indices],
                start_sample=min(previous.start_sample, span.start_sample),
                end_sample=max(previous.end_sample, span.end_sample),
                first_word_start_sample=previous.first_word_start_sample,
                last_word_end_sample=span.last_word_end_sample,
                fade_in_samples=previous.fade_in_samples,
                fade_out_samples=span.fade_out_samples,
                forced_cut_in=previous.forced_cut_in,
                forced_cut_out=span.forced_cut_out,
            )
            merged_in[-1] = min(merged_in[-1], frame_in)
            merged_out[-1] = max(merged_out[-1], frame_out)
        else:
            merged_spans.append(span)
            merged_in.append(frame_in)
            merged_out.append(frame_out)
    return merged_spans, merged_in, merged_out


def _quantize_spans(
    spans: Sequence[_Span],
    media: MediaInfo,
    *,
    rms: np.ndarray,
    spacing: Any,
    cut_mode: CutMode,
    cut_offset_ms: int,
    handle_check: bool,
) -> tuple[list[CutSegment], CutStats]:
    fps_num = media.fps_num
    fps_den = media.fps_den
    total_frames = media.total_frames
    media_samples = max(1, media.duration_samples)
    frames_in: list[int] = []
    frames_out: list[int] = []
    for span in spans:
        start = _clamp_sample(span.start_sample, media_samples)
        end = _clamp_sample(span.end_sample, media_samples)
        if end <= start:
            end = min(media_samples, start + 1)
        cand_in = sample_to_frame(start, fps_num, fps_den)
        if frame_to_sample(cand_in, fps_num, fps_den) > span.first_word_start_sample:
            start_frame = _sample_to_frame_floor(start, fps_num, fps_den)
        else:
            start_frame = cand_in
        cand_out = sample_to_frame(end, fps_num, fps_den)
        if frame_to_sample(cand_out, fps_num, fps_den) < span.last_word_end_sample:
            end_frame = _sample_to_frame_ceil(end, fps_num, fps_den)
        else:
            end_frame = cand_out
        if total_frames > 0:
            start_frame = max(0, min(start_frame, total_frames - 1))
            end_frame = max(0, min(end_frame, total_frames))
            if end_frame <= start_frame:
                end_frame = min(total_frames, start_frame + 1)
                if end_frame <= start_frame:
                    start_frame = max(0, end_frame - 1)
        else:
            start_frame = max(0, start_frame)
            end_frame = max(start_frame + 1, end_frame)
        if end_frame <= start_frame:
            end_frame = start_frame + 1
        frames_in.append(start_frame)
        frames_out.append(end_frame)

    quantized_spans, frames_in, frames_out = _merge_frame_spans(
        spans,
        frames_in,
        frames_out,
    )
    for index in range(1, len(quantized_spans)):
        removed = max(
            0,
            quantized_spans[index].start_sample
            - quantized_spans[index - 1].end_sample,
        )
        skip_frames = sample_to_frame(removed, fps_num, fps_den)
        current_skip = frames_in[index] - frames_out[index - 1]
        delta = skip_frames - current_skip
        if delta == 0:
            continue
        a_adj = (delta + 1) // 2
        b_adj = delta // 2
        frames_in[index] += a_adj
        frames_out[index - 1] -= b_adj
        frames_in[index] = max(
            0,
            min(frames_in[index], max(0, total_frames - 1)),
        )
        frames_out[index - 1] = max(
            0,
            min(frames_out[index - 1], total_frames),
        )
    for index, span in enumerate(quantized_spans):
        max_start_frame = _sample_to_frame_floor(
            max(0, span.first_word_start_sample),
            fps_num,
            fps_den,
        )
        min_end_frame = _sample_to_frame_ceil(
            max(0, span.last_word_end_sample),
            fps_num,
            fps_den,
        )
        if frames_in[index] > max_start_frame:
            frames_in[index] = max_start_frame
        if frames_out[index] < min_end_frame:
            frames_out[index] = min_end_frame
        if total_frames > 0:
            frames_in[index] = max(
                0,
                min(frames_in[index], max(0, total_frames - 1)),
            )
            frames_out[index] = max(
                0,
                min(frames_out[index], total_frames),
            )
            if frames_out[index] <= frames_in[index]:
                frames_out[index] = min(total_frames, frames_in[index] + 1)
                if frames_out[index] <= frames_in[index]:
                    frames_in[index] = max(0, frames_out[index] - 1)
        else:
            if frames_out[index] <= frames_in[index]:
                frames_out[index] = frames_in[index] + 1
        if index > 0 and frames_in[index] < frames_out[index - 1]:
            frames_in[index] = frames_out[index - 1]
            if frames_out[index] <= frames_in[index]:
                frames_out[index] = min(
                    total_frames,
                    frames_in[index] + 1,
                )
    quantized_spans, frames_in, frames_out = _merge_frame_spans(
        quantized_spans,
        frames_in,
        frames_out,
    )
    for index in range(len(quantized_spans)):
        if frames_out[index] <= frames_in[index]:
            frames_out[index] = min(total_frames, frames_in[index] + 1)
            if frames_out[index] <= frames_in[index]:
                frames_in[index] = max(0, frames_out[index] - 1)

    timeline_in_frames: list[int] = []
    timeline_out_frames: list[int] = []
    cursor_frame = 0
    for index in range(len(quantized_spans)):
        duration_frames = frames_out[index] - frames_in[index]
        timeline_in_frames.append(cursor_frame)
        timeline_out_frames.append(cursor_frame + duration_frames)
        cursor_frame += duration_frames

    noise_floor_db = estimate_noise_floor_db(rms)
    segments: list[CutSegment] = []
    previous_audio_out: int | None = None
    for index, span in enumerate(quantized_spans):
        timeline_in = timeline_in_frames[index]
        timeline_out = timeline_out_frames[index]
        source_in = frames_in[index]
        video_shift = frame_to_sample(
            timeline_in,
            fps_num,
            fps_den,
        ) - frame_to_sample(source_in, fps_num, fps_den)
        audio_timeline_in = 0 if previous_audio_out is None else previous_audio_out
        audio_source_in = audio_timeline_in - video_shift
        if audio_source_in < 0:
            audio_source_in = 0
        desired_duration = max(1, span.end_sample - span.start_sample)
        audio_source_out = min(media_samples, audio_source_in + desired_duration)
        if audio_source_out <= audio_source_in:
            audio_source_out = audio_source_in + 1
        audio_timeline_out = audio_source_out + (
            audio_timeline_in - audio_source_in
        )
        if audio_timeline_out <= audio_timeline_in:
            audio_timeline_out = audio_timeline_in + 1
            audio_source_out = audio_timeline_out - (
                audio_timeline_in - audio_source_in
            )
        duration_audio = audio_source_out - audio_source_in
        fade_in = min(span.fade_in_samples, max(0, duration_audio - 1))
        fade_out = min(span.fade_out_samples, max(0, duration_audio - fade_in))
        source_in_sample = frame_to_sample(source_in, fps_num, fps_den)
        source_out_sample = frame_to_sample(frames_out[index], fps_num, fps_den)
        force_fade_in = bool(span.forced_cut_in) or (
            _rms_at_sample(rms, source_in_sample)
            > noise_floor_db + 12.0
        )
        force_fade_out = bool(span.forced_cut_out) or (
            _rms_at_sample(rms, source_out_sample)
            > noise_floor_db + 12.0
        )
        segments.append(
            CutSegment(
                clip_id=f"s{index + 1}",
                source_in_frame=source_in,
                source_out_frame=frames_out[index],
                timeline_in_frame=timeline_in,
                timeline_out_frame=timeline_out,
                audio_source_in_sample=audio_source_in,
                audio_source_out_sample=audio_source_out,
                audio_timeline_in_sample=audio_timeline_in,
                audio_timeline_out_sample=audio_timeline_out,
                fade_in_samples=fade_in,
                fade_out_samples=fade_out,
                first_word_start_sample=max(0, span.first_word_start_sample),
                last_word_end_sample=max(
                    max(0, span.first_word_start_sample),
                    span.last_word_end_sample,
                ),
                applied_join_in="hard",
                force_fade_in=force_fade_in,
                force_fade_out=force_fade_out,
            )
        )
        previous_audio_out = audio_timeline_out

    total_timeline_samples = frame_to_sample(
        timeline_out_frames[-1],
        fps_num,
        fps_den,
    )
    if segments:
        last_segment = segments[-1]
        delta = total_timeline_samples - last_segment.audio_timeline_out_sample
        adjusted_out = last_segment.audio_source_out_sample + delta
        if (
            adjusted_out > last_segment.audio_source_in_sample
            and adjusted_out >= last_segment.last_word_end_sample
            and adjusted_out <= media_samples
        ):
            last_segment.audio_source_out_sample = adjusted_out
            last_segment.audio_timeline_out_sample = total_timeline_samples
            duration_audio = (
                last_segment.audio_source_out_sample
                - last_segment.audio_source_in_sample
            )
            last_segment.fade_out_samples = min(
                last_segment.fade_out_samples,
                max(0, duration_audio - last_segment.fade_in_samples),
            )

    applied_offsets = 0
    skipped_offsets = 0
    offset_samples = _ms_to_samples(cut_offset_ms)
    if cut_mode != "hard" and offset_samples > 0:
        for index in range(1, len(segments)):
            previous = segments[index - 1]
            current = segments[index]
            if cut_mode == "j_cut":
                new_boundary = previous.audio_timeline_out_sample - offset_samples
                new_previous_out = previous.audio_source_out_sample - offset_samples
                new_current_in = current.audio_source_in_sample - offset_samples
                can_apply = (
                    new_current_in >= 0
                    and new_previous_out >= previous.last_word_end_sample
                    and new_boundary > previous.audio_timeline_in_sample
                    and new_current_in < current.audio_source_out_sample
                )
                if can_apply:
                    previous.audio_source_out_sample = new_previous_out
                    previous.audio_timeline_out_sample = new_boundary
                    current.audio_source_in_sample = new_current_in
                    current.audio_timeline_in_sample = new_boundary
                    current.applied_join_in = "j_cut"
                    applied_offsets += 1
                else:
                    skipped_offsets += 1
            elif cut_mode == "l_cut":
                new_boundary = previous.audio_timeline_out_sample + offset_samples
                new_previous_out = previous.audio_source_out_sample + offset_samples
                new_current_in = current.audio_source_in_sample + offset_samples
                can_apply = (
                    new_previous_out <= media_samples
                    and new_current_in <= current.first_word_start_sample
                    and new_current_in < current.audio_source_out_sample
                    and new_boundary < current.audio_timeline_out_sample
                    and new_boundary > previous.audio_timeline_in_sample
                )
                if can_apply:
                    previous.audio_source_out_sample = new_previous_out
                    previous.audio_timeline_out_sample = new_boundary
                    current.audio_source_in_sample = new_current_in
                    current.audio_timeline_in_sample = new_boundary
                    current.applied_join_in = "l_cut"
                    applied_offsets += 1
                else:
                    skipped_offsets += 1

    stats = CutStats(
        segment_count=len(segments),
        applied_offsets_count=applied_offsets,
        skipped_offsets_count=skipped_offsets,
    )
    return segments, stats



def _silent_bin_mask(
    rms_db_10ms: np.ndarray,
    vad_probs_10ms: np.ndarray | None,
    noise_floor_db: float,
) -> np.ndarray | None:
    values = np.asarray(rms_db_10ms, dtype=np.float64).ravel()
    if values.size == 0 or not np.isfinite(noise_floor_db):
        return None
    threshold = float(noise_floor_db) + DEAD_SILENCE_ACOUSTIC_MARGIN_DB
    mask = np.isfinite(values) & (values <= threshold)
    if vad_probs_10ms is not None:
        vad = np.asarray(vad_probs_10ms, dtype=np.float64).ravel()
        if vad.size > 0:
            usable = min(int(mask.size), int(vad.size))
            vad_mask = np.zeros_like(mask)
            vad_mask[:usable] = (
                np.isfinite(vad[:usable])
                & (vad[:usable] < DEAD_SILENCE_VAD_MAX)
            )
            mask = mask & vad_mask
    return mask


def _has_long_silent_run(
    mask: np.ndarray,
    start_sample: int,
    end_sample: int,
    *,
    max_run_samples: int,
) -> bool:
    if end_sample <= start_sample or mask.size == 0:
        return False
    start_bin = max(0, int(start_sample) // BIN_SAMPLES_48K)
    end_bin = min(
        int(mask.size),
        max(
            start_bin + 1,
            (int(end_sample) + BIN_SAMPLES_48K - 1)
            // BIN_SAMPLES_48K,
        ),
    )
    if start_bin >= end_bin:
        return True
    run = 0
    for silent in mask[start_bin:end_bin]:
        if bool(silent):
            run += BIN_SAMPLES_48K
            if run > max_run_samples:
                return True
        else:
            run = 0
    return False


def _coalesce_short_internal_gaps(
    segments: Sequence[CutSegment],
    rms_db_10ms: np.ndarray,
    max_bridge_sec: float = 0.32,
    *,
    media: MediaInfo | None = None,
    discard_ranges: Sequence[DiscardRange] = (),
    dropped_ranges: Sequence[tuple[int, int]] = (),
    sentence_end_samples: Sequence[int] = (),
    non_speech_ranges: Sequence[tuple[int, int]] = (),
) -> list[CutSegment]:
    """Merge consecutive segments separated by a short internal pause."""
    fps_num = media.fps_num if media is not None else 30
    fps_den = media.fps_den if media is not None else 1
    media_samples = (
        max(1, int(media.duration_samples))
        if media is not None
        else None
    )

    def _finalize(items: Sequence[CutSegment]) -> list[CutSegment]:
        if not items:
            return []
        return _normalize_split_segments(
            list(items),
            fps_num=fps_num,
            fps_den=fps_den,
            media_samples=media_samples,
        )

    if len(segments) < 2:
        return _finalize(segments)
    ordered = sorted(
        segments,
        key=lambda item: (item.timeline_in_frame, item.source_in_frame),
    )
    bridge_sec = min(
        max(0.0, float(max_bridge_sec)),
        COALESCE_HARD_MAX_BRIDGE_SEC,
        COALESCE_MAX_BRIDGE_SEC,
    )
    bridge_samples = int(round(bridge_sec * SAMPLE_RATE))
    if bridge_samples <= 0:
        return _finalize(ordered)
    values = np.asarray(rms_db_10ms, dtype=np.float64).ravel()
    if values.size == 0:
        return _finalize(ordered)
    noise_floor_db = estimate_noise_floor_db(values)
    silent_mask = _silent_bin_mask(values, None, noise_floor_db)
    if silent_mask is None:
        return _finalize(ordered)
    max_silent_run_samples = int(
        round(COALESCE_SILENT_RUN_MAX_SEC * SAMPLE_RATE)
    )
    forbidden: list[tuple[int, int]] = []
    for discard_range in discard_ranges:
        start, end = discard_range.to_samples(SAMPLE_RATE)
        if end > start:
            forbidden.append((start, end))
    for raw_range in dropped_ranges:
        if len(raw_range) != 2:
            continue
        start, end = int(raw_range[0]), int(raw_range[1])
        if end > start:
            forbidden.append((start, end))
    sentence_breaks = [int(value) for value in sentence_end_samples]
    non_speech = [
        (int(start), int(end))
        for start, end in non_speech_ranges
        if int(end) > int(start)
    ]

    def _is_non_speech_segment(segment: CutSegment) -> bool:
        return any(
            segment.audio_source_in_sample < end
            and segment.audio_source_out_sample > start
            for start, end in non_speech
        )

    merged: list[CutSegment] = []
    merged_any = False
    for current in ordered:
        if not merged:
            merged.append(current)
            continue
        previous = merged[-1]
        gap_start = previous.audio_source_out_sample
        gap_end = current.audio_source_in_sample
        gap = gap_end - gap_start
        if gap <= 0 or gap > bridge_samples:
            merged.append(current)
            continue
        if _has_long_silent_run(
            silent_mask,
            gap_start,
            gap_end,
            max_run_samples=max_silent_run_samples,
        ):
            merged.append(current)
            continue
        if _is_non_speech_segment(previous) or _is_non_speech_segment(current):
            merged.append(current)
            continue
        if any(
            start < gap_end and end > gap_start
            for start, end in forbidden
        ):
            merged.append(current)
            continue
        if sentence_breaks and any(
            previous.last_word_end_sample - 2400
            <= sample
            <= max(gap_end, previous.audio_source_out_sample) + 2400
            for sample in sentence_breaks
        ):
            merged.append(current)
            continue
        merged[-1] = previous.model_copy(
            update={
                "source_out_frame": current.source_out_frame,
                "timeline_out_frame": previous.timeline_in_frame
                + (current.source_out_frame - previous.source_in_frame),
                "audio_source_out_sample": current.audio_source_out_sample,
                "audio_timeline_out_sample": previous.audio_timeline_in_sample
                + (
                    current.audio_source_out_sample
                    - previous.audio_source_in_sample
                ),
                "last_word_end_sample": max(
                    previous.last_word_end_sample,
                    current.last_word_end_sample,
                ),
                "fade_out_samples": current.fade_out_samples,
                "force_fade_out": current.force_fade_out,
            }
        )
        merged_any = True
    if not merged_any:
        return _finalize(ordered)
    return _finalize(merged)


def _internal_long_silent_runs(
    segment: CutSegment,
    silent_mask: np.ndarray,
    *,
    max_silence_samples: int,
) -> list[tuple[int, int]]:
    start = int(segment.audio_source_in_sample)
    end = int(segment.audio_source_out_sample)
    if end <= start or silent_mask.size == 0:
        return []
    start_bin = max(0, start // BIN_SAMPLES_48K)
    end_bin = min(
        int(silent_mask.size),
        max(
            start_bin + 1,
            (end + BIN_SAMPLES_48K - 1) // BIN_SAMPLES_48K,
        ),
    )
    if start_bin >= end_bin:
        return []
    runs: list[tuple[int, int]] = []
    run_start: int | None = None
    for bin_index in range(start_bin, end_bin):
        if bool(silent_mask[bin_index]):
            if run_start is None:
                run_start = bin_index
            continue
        if run_start is not None:
            runs.append((run_start, bin_index))
            run_start = None
    if run_start is not None:
        runs.append((run_start, end_bin))
    min_edge = max(1, _ms_to_samples(DEAD_SILENCE_FADE_MS * 2))
    internal: list[tuple[int, int]] = []
    for first_bin, last_bin in runs:
        run_start = max(start, first_bin * BIN_SAMPLES_48K)
        run_end = min(end, last_bin * BIN_SAMPLES_48K)
        if run_end - run_start <= max_silence_samples:
            continue
        if run_start <= segment.first_word_start_sample:
            continue
        if run_end >= segment.last_word_end_sample:
            continue
        if run_start - start < min_edge or end - run_end < min_edge:
            continue
        internal.append((run_start, run_end))
    return internal


def _segment_frame_for_sample(segment: CutSegment, sample: int) -> int:
    audio_span = (
        segment.audio_source_out_sample - segment.audio_source_in_sample
    )
    frame_span = segment.source_out_frame - segment.source_in_frame
    if audio_span <= 0 or frame_span <= 0:
        return segment.source_in_frame
    offset = int(
        round(
            (int(sample) - segment.audio_source_in_sample)
            * frame_span
            / audio_span
        )
    )
    return max(
        segment.source_in_frame,
        min(segment.source_out_frame, segment.source_in_frame + offset),
    )


def _split_segment_dead_silences(
    segment: CutSegment,
    runs: Sequence[tuple[int, int]],
) -> list[CutSegment]:
    min_fade = _ms_to_samples(DEAD_SILENCE_FADE_MS)
    pieces: list[tuple[int, int, int, int]] = [
        (
            segment.audio_source_in_sample,
            segment.audio_source_out_sample,
            segment.first_word_start_sample,
            segment.last_word_end_sample,
        )
    ]
    for run_start, run_end in runs:
        updated: list[tuple[int, int, int, int]] = []
        for start, end, first_word, last_word in pieces:
            if run_start <= start or run_end >= end:
                updated.append((start, end, first_word, last_word))
                continue
            left_last = max(first_word, min(last_word, run_start))
            right_first = max(first_word, min(last_word, run_end))
            if run_start - start > 0:
                updated.append((start, run_start, first_word, left_last))
            if end - run_end > 0:
                updated.append((run_end, end, right_first, last_word))
        pieces = updated
    if len(pieces) <= 1:
        return [segment]
    result: list[CutSegment] = []
    for index, (start, end, first_word, last_word) in enumerate(pieces):
        source_in = (
            segment.source_in_frame
            if index == 0
            else _segment_frame_for_sample(segment, start)
        )
        source_out = (
            segment.source_out_frame
            if index == len(pieces) - 1
            else _segment_frame_for_sample(segment, end)
        )
        source_in = max(
            segment.source_in_frame, min(source_in, source_out - 1)
        )
        source_out = min(
            segment.source_out_frame,
            max(source_out, source_in + 1),
        )
        if source_out <= source_in:
            return [segment]
        duration_audio = max(1, end - start)
        fade_in = (
            segment.fade_in_samples
            if index == 0
            else min(max(segment.fade_in_samples, min_fade), duration_audio - 1)
        )
        fade_out = (
            segment.fade_out_samples
            if index == len(pieces) - 1
            else min(max(segment.fade_out_samples, min_fade), duration_audio - 1)
        )
        result.append(
            segment.model_copy(
                update={
                    "source_in_frame": source_in,
                    "source_out_frame": source_out,
                    "timeline_in_frame": 0,
                    "timeline_out_frame": max(1, source_out - source_in),
                    "audio_source_in_sample": start,
                    "audio_source_out_sample": end,
                    "audio_timeline_in_sample": 0,
                    "audio_timeline_out_sample": duration_audio,
                    "fade_in_samples": max(0, min(fade_in, duration_audio - 1)),
                    "fade_out_samples": max(0, min(fade_out, duration_audio - 1)),
                    "first_word_start_sample": max(0, first_word),
                    "last_word_end_sample": max(first_word, last_word),
                    "applied_join_in": (
                        segment.applied_join_in if index == 0 else "hard"
                    ),
                    "force_fade_in": (
                        segment.force_fade_in if index == 0 else True
                    ),
                    "force_fade_out": (
                        segment.force_fade_out
                        if index == len(pieces) - 1
                        else True
                    ),
                }
            )
        )
    return result


def _editorial_fold(text: str) -> str:
    normalized = unicodedata.normalize("NFKD", str(text or "").casefold())
    return "".join(
        char for char in normalized if not unicodedata.combining(char)
    )


def _editorial_tokens(text: str) -> list[str]:
    return [
        _editorial_fold(token)
        for token in _EDITORIAL_TOKEN_RE.findall(str(text or ""))
    ]


def _editorial_is_filler_token(token: str) -> bool:
    folded = _editorial_fold(token)
    if not folded:
        return True
    if folded in _EDITORIAL_FILLER_TOKENS:
        return True
    return len(folded) >= 2 and bool(_EDITORIAL_FILLER_RE.fullmatch(folded))


def _postprocess_editorial_segments(
    segments: Sequence[CutSegment],
    *,
    media: MediaInfo,
    words: Sequence[WordNode],
) -> list[CutSegment]:
    """Drop filler-only/micro segments and bridge <=0.15 s source gaps."""
    if not segments:
        return []
    content_ranges: list[tuple[int, int]] = []
    filler_ranges: list[tuple[int, int]] = []
    dropped_ranges: list[tuple[int, int]] = []
    for word in words:
        span = (int(word.acoustic_start_sample), int(word.acoustic_end_sample))
        if word.dropped:
            dropped_ranges.append(span)
        tokens = [token for token in _editorial_tokens(word.text) if token]
        if not tokens:
            continue
        if all(_editorial_is_filler_token(token) for token in tokens):
            filler_ranges.append(span)
        elif not word.dropped:
            content_ranges.append(span)
    protected_ranges = [*filler_ranges, *dropped_ranges]
    fps_num = media.fps_num
    fps_den = media.fps_den
    fps = fps_num / max(1, fps_den)
    min_frames = max(1, int(math.ceil(_EDITORIAL_MIN_SEGMENT_SEC * fps - 1e-9)))
    gap_limit_samples = int(round(_EDITORIAL_MERGE_GAP_SEC * SAMPLE_RATE))

    def _overlaps(target: tuple[int, int], ranges: Sequence[tuple[int, int]]) -> bool:
        start, end = target
        return any(start < other_end and end > other_start for other_start, other_end in ranges)

    ordered = sorted(
        segments,
        key=lambda item: (item.timeline_in_frame, item.source_in_frame),
    )
    kept: list[CutSegment] = []
    for segment in ordered:
        source_span = (
            frame_to_sample(segment.source_in_frame, fps_num, fps_den),
            frame_to_sample(segment.source_out_frame, fps_num, fps_den),
        )
        has_content = _overlaps(source_span, content_ranges)
        has_filler = _overlaps(source_span, filler_ranges)
        if has_filler and not has_content:
            continue
        kept.append(segment.model_copy(deep=True))

    merged: list[CutSegment] = []
    for segment in kept:
        if not merged:
            merged.append(segment)
            continue
        previous = merged[-1]
        source_gap_frames = segment.source_in_frame - previous.source_out_frame
        gap_span = (
            frame_to_sample(previous.source_out_frame, fps_num, fps_den),
            frame_to_sample(segment.source_in_frame, fps_num, fps_den),
        )
        gap_blocked = gap_span[1] > gap_span[0] and _overlaps(
            gap_span, protected_ranges
        )
        if (
            frame_to_sample(
                max(0, source_gap_frames),
                fps_num,
                fps_den,
            )
            > gap_limit_samples
            or gap_blocked
        ):
            merged.append(segment)
            continue
        extends = segment.source_out_frame >= previous.source_out_frame
        merged[-1] = previous.model_copy(
            update={
                "source_out_frame": max(
                    previous.source_out_frame,
                    segment.source_out_frame,
                ),
                "audio_source_out_sample": max(
                    previous.audio_source_out_sample,
                    segment.audio_source_out_sample,
                ),
                "last_word_end_sample": max(
                    previous.last_word_end_sample,
                    segment.last_word_end_sample,
                ),
                "fade_out_samples": (
                    segment.fade_out_samples
                    if extends
                    else previous.fade_out_samples
                ),
                "force_fade_out": (
                    segment.force_fade_out
                    if extends
                    else previous.force_fade_out
                ),
            }
        )
    def _has_content(segment: CutSegment) -> bool:
        return _overlaps(
            (
                frame_to_sample(
                    segment.source_in_frame, fps_num, fps_den
                ),
                frame_to_sample(
                    segment.source_out_frame, fps_num, fps_den
                ),
            ),
            content_ranges,
        )

    def _keep_short_edge(
        segments: Sequence[CutSegment],
        index: int,
    ) -> bool:
        if not _has_content(segments[index]):
            return False
        return len(segments) <= 1 or index in {0, len(segments) - 1}

    filtered = [
        segment
        for index, segment in enumerate(merged)
        if segment.source_out_frame - segment.source_in_frame >= min_frames
        or _keep_short_edge(merged, index)
    ]
    if not filtered:
        return []
    normalized = _normalize_split_segments(
        filtered,
        fps_num=fps_num,
        fps_den=fps_den,
        media_samples=media.duration_samples,
    )
    final = [
        segment
        for index, segment in enumerate(normalized)
        if segment.source_out_frame - segment.source_in_frame >= min_frames
        or _keep_short_edge(normalized, index)
    ]
    if not final:
        return []
    return _normalize_split_segments(
        final,
        fps_num=fps_num,
        fps_den=fps_den,
        media_samples=media.duration_samples,
    )


def _normalize_split_segments(
    segments: Sequence[CutSegment],
    *,
    fps_num: int | None = None,
    fps_den: int | None = None,
    media_samples: int | None = None,
    preserve_audio_source: bool = False,
) -> list[CutSegment]:
    """Normalize timeline frames and keep audio within one frame of video.

    Hard-cut plans align audio boundaries to the exact frame timeline so
    cumulative lip-sync drift can never exceed the one-frame tolerance.
    ``preserve_audio_source`` keeps intentional J/L-cut source handles.
    """
    if fps_num is None or fps_den is None:
        inferred = _infer_frame_rate_from_segments(segments)
        if inferred is not None:
            fps_num, fps_den = inferred
    keep_sync = fps_num is not None and fps_den is not None
    align_frames = keep_sync and not preserve_audio_source
    normalized: list[CutSegment] = []
    cursor_frame = 0
    previous_audio_out: int | None = None
    for segment in segments:
        duration_frames = max(
            1, segment.source_out_frame - segment.source_in_frame
        )
        timeline_in = cursor_frame
        timeline_out = timeline_in + duration_frames
        cursor_frame = timeline_out
        updates: dict[str, int] = {
            "timeline_in_frame": timeline_in,
            "timeline_out_frame": timeline_out,
        }
        if align_frames:
            assert fps_num is not None and fps_den is not None
            one_frame_samples = max(
                1,
                int(
                    math.ceil(
                        SAMPLE_RATE * fps_den / fps_num - 1e-9
                    )
                ),
            )
            target_timeline_in = frame_to_sample(
                timeline_in, fps_num, fps_den
            )
            target_timeline_out = frame_to_sample(
                timeline_out, fps_num, fps_den
            )
            audio_timeline_in = (
                0 if previous_audio_out is None else previous_audio_out
            )
            video_shift = target_timeline_in - frame_to_sample(
                segment.source_in_frame, fps_num, fps_den
            )
            audio_source_in = audio_timeline_in - video_shift
            if audio_source_in < 0:
                audio_source_in = 0
                audio_timeline_in = audio_source_in + video_shift
            duration_audio = max(
                1,
                segment.audio_source_out_sample
                - segment.audio_source_in_sample,
            )
            audio_source_out = audio_source_in + duration_audio
            if media_samples is not None:
                cap = max(1, int(media_samples))
                audio_source_in = min(audio_source_in, max(0, cap - 1))
                if audio_source_out > cap:
                    audio_source_out = cap
                duration_audio = max(
                    1, audio_source_out - audio_source_in
                )
            audio_timeline_out = audio_timeline_in + duration_audio
            drift_out = audio_timeline_out - target_timeline_out
            if abs(drift_out) > one_frame_samples:
                # Correct excess cumulative drift while preserving
                # intentional <=1-frame audio guard handles.
                duration_audio = max(
                    1, target_timeline_out - audio_timeline_in
                )
                audio_source_out = audio_source_in + duration_audio
                if media_samples is not None:
                    cap = max(1, int(media_samples))
                    if audio_source_out > cap:
                        audio_source_out = cap
                        duration_audio = max(
                            1, audio_source_out - audio_source_in
                        )
                audio_timeline_out = audio_timeline_in + duration_audio
            updates.update(
                {
                    "audio_source_in_sample": audio_source_in,
                    "audio_source_out_sample": audio_source_out,
                    "audio_timeline_in_sample": audio_timeline_in,
                    "audio_timeline_out_sample": audio_timeline_out,
                }
            )
            previous_audio_out = audio_timeline_out
        else:
            audio_timeline_in = (
                0 if previous_audio_out is None else previous_audio_out
            )
            duration_audio = max(
                1,
                segment.audio_source_out_sample
                - segment.audio_source_in_sample,
            )
            updates["audio_timeline_in_sample"] = audio_timeline_in
            if keep_sync:
                assert fps_num is not None and fps_den is not None
                video_shift = frame_to_sample(
                    timeline_in, fps_num, fps_den
                ) - frame_to_sample(
                    segment.source_in_frame, fps_num, fps_den
                )
                audio_source_in = audio_timeline_in - video_shift
                if audio_source_in < 0:
                    audio_source_in = 0
                    audio_timeline_in = audio_source_in + video_shift
                    updates["audio_timeline_in_sample"] = audio_timeline_in
                audio_source_out = audio_source_in + duration_audio
                if (
                    media_samples is not None
                    and audio_source_out > int(media_samples)
                ):
                    audio_source_out = int(media_samples)
                    duration_audio = max(
                        1, audio_source_out - audio_source_in
                    )
                if audio_source_out <= audio_source_in:
                    audio_source_out = audio_source_in + 1
                    duration_audio = 1
                updates["audio_source_in_sample"] = audio_source_in
                updates["audio_source_out_sample"] = audio_source_out
            else:
                audio_source_in = segment.audio_source_in_sample
                audio_source_out = segment.audio_source_out_sample
            audio_timeline_out = audio_timeline_in + duration_audio
            updates["audio_timeline_out_sample"] = audio_timeline_out
            previous_audio_out = audio_timeline_out
        fade_in = min(segment.fade_in_samples, max(0, duration_audio - 1))
        fade_out = min(
            segment.fade_out_samples,
            max(0, duration_audio - fade_in),
        )
        updates["fade_in_samples"] = max(0, fade_in)
        updates["fade_out_samples"] = max(0, fade_out)
        first_word = max(
            audio_source_in,
            min(int(segment.first_word_start_sample), audio_source_out),
        )
        last_word = max(
            first_word,
            min(int(segment.last_word_end_sample), audio_source_out),
        )
        updates["first_word_start_sample"] = first_word
        updates["last_word_end_sample"] = last_word
        normalized.append(segment.model_copy(update=updates))
    return normalized


def _infer_frame_rate_from_segments(
    segments: Sequence[CutSegment],
) -> tuple[int, int] | None:
    """Infer a frame rate when every segment starts frame-aligned."""
    if not segments:
        return None
    for candidate in (
        (30, 1),
        (60, 1),
        (24, 1),
        (25, 1),
        (50, 1),
        (30000, 1001),
    ):
        fps_num, fps_den = candidate
        if all(
            segment.audio_source_in_sample
            == frame_to_sample(segment.source_in_frame, fps_num, fps_den)
            and segment.audio_timeline_in_sample
            == frame_to_sample(
                segment.timeline_in_frame, fps_num, fps_den
            )
            for segment in segments
        ):
            return candidate
    return None


def _segment_edge_silence_samples(
    segment: CutSegment,
    silent_mask: np.ndarray,
    *,
    leading: bool,
) -> int:
    start = int(segment.audio_source_in_sample)
    end = int(segment.audio_source_out_sample)
    if end <= start or silent_mask.size == 0:
        return 0
    bin_samples = BIN_SAMPLES_48K
    start_bin = max(0, start // bin_samples)
    end_bin = min(
        int(silent_mask.size),
        max(start_bin + 1, (end + bin_samples - 1) // bin_samples),
    )
    if start_bin >= end_bin:
        return 0
    if leading:
        first_active: int | None = None
        for bin_index in range(start_bin, end_bin):
            if not bool(silent_mask[bin_index]):
                first_active = bin_index
                break
        if first_active is None:
            silent_end = end
        else:
            silent_end = max(start, first_active * bin_samples)
        word_start = int(segment.first_word_start_sample)
        return max(0, min(silent_end, word_start) - start)
    last_active: int | None = None
    for bin_index in range(end_bin - 1, start_bin - 1, -1):
        if not bool(silent_mask[bin_index]):
            last_active = bin_index
            break
    if last_active is None:
        silent_start = start
    else:
        silent_start = min(end, (last_active + 1) * bin_samples)
    word_end = int(segment.last_word_end_sample)
    return max(0, end - max(silent_start, word_end))


def _trim_segment_boundary_audio(
    segment: CutSegment,
    *,
    lead_trim: int,
    trail_trim: int,
) -> CutSegment | None:
    start = int(segment.audio_source_in_sample) + max(0, lead_trim)
    end = int(segment.audio_source_out_sample) - max(0, trail_trim)
    if end <= start:
        return None
    source_in = int(segment.source_in_frame)
    source_out = int(segment.source_out_frame)
    if lead_trim > 0:
        mapped = _segment_frame_for_sample(segment, start)
        source_in = max(source_in, min(mapped, source_out - 1))
    if trail_trim > 0:
        mapped = _segment_frame_for_sample(segment, end)
        source_out = min(source_out, max(mapped, source_in + 1))
    if source_out <= source_in:
        return None
    duration = end - start
    fade_in = min(segment.fade_in_samples, max(0, duration - 1))
    fade_out = min(
        segment.fade_out_samples,
        max(0, duration - 1 - fade_in),
    )
    first_word = max(
        start,
        min(int(segment.first_word_start_sample), end),
    )
    last_word = max(
        first_word,
        min(int(segment.last_word_end_sample), end),
    )
    return segment.model_copy(
        update={
            "source_in_frame": source_in,
            "source_out_frame": source_out,
            "audio_source_in_sample": start,
            "audio_source_out_sample": end,
            "fade_in_samples": fade_in,
            "fade_out_samples": fade_out,
            "first_word_start_sample": first_word,
            "last_word_end_sample": last_word,
            "force_fade_in": bool(segment.force_fade_in or lead_trim > 0),
            "force_fade_out": bool(segment.force_fade_out or trail_trim > 0),
        }
    )


def _trim_boundary_concatenated_silences(
    segments: Sequence[CutSegment],
    rms_db_10ms: np.ndarray,
    max_combined_ms: int = BOUNDARY_SILENCE_MAX_COMBINED_MS,
) -> list[CutSegment]:
    """Trim excessive silence formed by adjacent segment edges."""
    if len(segments) < 2:
        return list(segments)
    values = np.asarray(rms_db_10ms, dtype=np.float64).ravel()
    if values.size == 0:
        return list(segments)
    noise_floor_db = estimate_noise_floor_db(values)
    if not np.isfinite(noise_floor_db):
        return list(segments)
    threshold = float(noise_floor_db) + DEAD_SILENCE_ACOUSTIC_MARGIN_DB
    silent_mask = np.isfinite(values) & (values <= threshold)
    if not bool(np.any(silent_mask)):
        return list(segments)
    ordered = sorted(
        segments,
        key=lambda item: (item.timeline_in_frame, item.source_in_frame),
    )
    working = list(ordered)
    max_combined = max(
        0,
        int(round(max_combined_ms * SAMPLE_RATE / 1000.0)),
    )
    min_keep = max(
        0,
        int(round(BOUNDARY_SILENCE_MIN_BREATH_MS * SAMPLE_RATE / 1000.0)),
    )
    changed = False
    for index in range(len(working) - 1):
        left = working[index]
        right = working[index + 1]
        trailing = _segment_edge_silence_samples(
            left,
            silent_mask,
            leading=False,
        )
        leading = _segment_edge_silence_samples(
            right,
            silent_mask,
            leading=True,
        )
        combined = trailing + leading
        if combined <= max_combined:
            continue
        excess = combined - max_combined
        max_left = max(0, trailing - min_keep)
        max_right = max(0, leading - min_keep)
        trim_left = min(max_left, excess // 2)
        trim_right = min(max_right, excess - trim_left)
        remaining = excess - trim_left - trim_right
        if remaining > 0:
            extra = min(remaining, max_left - trim_left)
            trim_left += extra
            remaining -= extra
        if remaining > 0:
            extra = min(remaining, max_right - trim_right)
            trim_right += extra
        if trim_left <= 0 and trim_right <= 0:
            continue
        updated_left = _trim_segment_boundary_audio(
            left,
            lead_trim=0,
            trail_trim=trim_left,
        )
        updated_right = _trim_segment_boundary_audio(
            right,
            lead_trim=trim_right,
            trail_trim=0,
        )
        if updated_left is None or updated_right is None:
            continue
        working[index] = updated_left
        working[index + 1] = updated_right
        changed = True
    if not changed:
        return list(ordered)
    return _normalize_split_segments(working)


def _split_internal_dead_silences(
    segments: Sequence[CutSegment],
    rms_db_10ms: np.ndarray,
    vad_probs_10ms: np.ndarray | None = None,
    max_silence_sec: float = DEAD_SILENCE_SPLIT_MAX_SEC,
) -> list[CutSegment]:
    """Split kept segments around internal continuous dead silence."""
    if not segments:
        return []
    values = np.asarray(rms_db_10ms, dtype=np.float64).ravel()
    if values.size == 0:
        return list(segments)
    noise_floor_db = estimate_noise_floor_db(values)
    silent_mask = _silent_bin_mask(values, vad_probs_10ms, noise_floor_db)
    if silent_mask is None or not bool(np.any(silent_mask)):
        return list(segments)
    max_silence_samples = int(
        round(max(0.0, float(max_silence_sec)) * SAMPLE_RATE)
    )
    ordered = sorted(
        segments,
        key=lambda item: (item.timeline_in_frame, item.source_in_frame),
    )
    pieces: list[CutSegment] = []
    changed = False
    for segment in ordered:
        runs = _internal_long_silent_runs(
            segment,
            silent_mask,
            max_silence_samples=max_silence_samples,
        )
        if not runs:
            pieces.append(segment)
            continue
        split = _split_segment_dead_silences(segment, runs)
        if len(split) <= 1:
            pieces.append(segment)
            continue
        changed = True
        pieces.extend(split)
    if not changed:
        return list(ordered)
    return _normalize_split_segments(pieces)


def _removed_segments_and_gaps(
    word_nodes: Sequence[Any],
    segments: Sequence[CutSegment],
    *,
    media: MediaInfo,
    media_samples: int,
    inspect_long_gaps: bool,
    dry_run: bool,
    probe_gap: Callable[[str, float, float], tuple[float | None, str]] | None = None,
) -> tuple[list[RemovedSegment], list[LongSilentGap]]:
    covered = sorted(
        (
            (segment.audio_source_in_sample, segment.audio_source_out_sample)
            for segment in sorted(
                segments,
                key=lambda item: item.timeline_in_frame,
            )
        ),
        key=lambda item: item[0],
    )
    removed: list[RemovedSegment] = []
    cursor = 0

    def reason_for(start: int, end: int) -> str:
        reasons: set[str] = set()
        for word in word_nodes:
            if not word.dropped:
                continue
            if word.acoustic_end_sample <= start or word.acoustic_start_sample >= end:
                continue
            text = (word.drop_reason or "").lower()
            if "hallucination" in text:
                reasons.add("discard")
            elif "retake" in text:
                reasons.add("retake")
            elif "trim" in text:
                reasons.add("trim")
            elif "range" in text:
                reasons.add("range")
            else:
                reasons.add("discard")
        if not reasons:
            return "silence"
        for candidate in ("range", "trim", "retake", "discard"):
            if candidate in reasons:
                return candidate
        return "silence"

    gaps: list[tuple[int, int]] = []
    for start, end in covered:
        start = _clamp_sample(start, media_samples)
        end = _clamp_sample(max(start + 1, end), media_samples)
        if start > cursor:
            reason = reason_for(cursor, start)
            removed.append(
                RemovedSegment(
                    source_in_sample=cursor,
                    source_out_sample=start,
                    reason=reason,  # type: ignore[arg-type]
                )
            )
            gaps.append((cursor, start))
        cursor = max(cursor, end)
    if cursor < media_samples:
        reason = reason_for(cursor, media_samples)
        removed.append(
            RemovedSegment(
                source_in_sample=cursor,
                source_out_sample=media_samples,
                reason=reason,  # type: ignore[arg-type]
            )
        )
        gaps.append((cursor, media_samples))

    long_gaps: list[LongSilentGap] = []
    min_long = 30 * SAMPLE_RATE
    for gap_start, gap_end in gaps:
        if gap_end - gap_start < min_long:
            continue
        edit_parts = [
            segment.audio_timeline_out_sample - segment.audio_timeline_in_sample
            for segment in segments
            if segment.audio_source_out_sample <= gap_start
        ]
        edit_sec = sum(edit_parts) / SAMPLE_RATE
        score: float | None = None
        kind = "unchecked"
        if inspect_long_gaps and not dry_run:
            prober = probe_gap or probe_gap_visual_activity
            try:
                score, kind = prober(
                    media.path,
                    gap_start / SAMPLE_RATE,
                    gap_end / SAMPLE_RATE,
                )
            except Exception:  # noqa: BLE001 - probe is best-effort
                score, kind = None, "unchecked"
        duration_sec = (gap_end - gap_start) / SAMPLE_RATE
        if kind == "static_pause" and duration_sec > 2.0:
            continue
        long_gaps.append(
            LongSilentGap(
                source_start_sec=gap_start / SAMPLE_RATE,
                source_end_sec=gap_end / SAMPLE_RATE,
                duration_sec=duration_sec,
                edit_sec=edit_sec,
                reason="silence",
                visual_motion_score=score,
                visual_kind=kind,  # type: ignore[arg-type]
            )
        )
    return removed, long_gaps


def _snippet(words: Sequence[WordNode]) -> str:
    return " ".join(word.text for word in words).strip()


def _word_ref(word: WordNode) -> dict[str, int]:
    return {"word_id": word.word_id, "clip_id": word.clip_id}


def _span_has_single_clip(words: Sequence[WordNode]) -> bool:
    if len(words) <= 1:
        return True
    clip_ids = [word.clip_id for word in words]
    if len(set(clip_ids)) == len(clip_ids):
        return True
    return len(set(clip_ids)) == 1


def _removed_tokens_covered_by_remaining(
    removed_words: Sequence[WordNode],
    all_words: Sequence[WordNode],
) -> bool:
    removed_tokens = [
        token
        for word in removed_words
        for token in [_word_token(word)]
        if token
    ]
    if not removed_tokens:
        return False
    removed_ids = {int(word.word_id) for word in removed_words}
    reference_tokens = {
        token
        for word in all_words
        if not word.dropped and int(word.word_id) not in removed_ids
        for token in [_word_token(word)]
        if token
    }
    return all(token in reference_tokens for token in removed_tokens)


def _detect_boundary_echo_residuals(
    kept_words: Sequence[WordNode],
) -> list[ResidualRepetition]:
    groups: dict[int, list[WordNode]] = {}
    for word in kept_words:
        groups.setdefault(int(word.clip_id), []).append(word)
    ordered_groups = sorted(
        groups.items(),
        key=lambda item: (
            min(word.acoustic_start_sample for word in item[1]),
            item[0],
        ),
    )
    residuals: list[ResidualRepetition] = []
    for index in range(len(ordered_groups) - 1):
        left_id, left_words = ordered_groups[index]
        right_id, right_words = ordered_groups[index + 1]
        if left_id == right_id or not left_words or not right_words:
            continue
        right_start = min(word.acoustic_start_sample for word in right_words)
        left_end = max(word.acoustic_end_sample for word in left_words)
        if right_start - left_end > 8 * SAMPLE_RATE:
            continue
        left_tokens = [_word_token(word) for word in left_words]
        right_tokens = [_word_token(word) for word in right_words]
        max_span = min(len(left_tokens), len(right_tokens), 8)
        matched = 0
        for span in range(max_span, 0, -1):
            if left_tokens[-span:] == right_tokens[:span]:
                matched = span
                break
        if matched <= 0 or matched >= len(right_tokens):
            continue
        if matched == len(left_tokens) and matched == len(right_tokens):
            continue
        left_span_tokens = left_tokens[-matched:]
        short_truncated_fragment = bool(
            len(left_tokens) <= 2
            and matched == len(left_tokens)
            and matched < len(right_tokens)
            and right_start - left_end <= 3 * SAMPLE_RATE
        )
        if not short_truncated_fragment:
            if not any(
                token and token not in STOPWORDS and len(token) >= 3
                for token in left_span_tokens
            ):
                continue
            if matched == 1 and (
                left_span_tokens[0] in STOPWORDS
                or len(left_span_tokens[0]) < 3
            ):
                continue
        left_span_words = left_words[-matched:]
        removed_ids = {int(word.word_id) for word in left_span_words}
        covered = _removed_tokens_covered_by_remaining(
            left_span_words,
            kept_words,
        )
        action: dict[str, object] = {
            "action": "drop_words",
            "word_ids": sorted(removed_ids),
            "reason": "short_boundary_echo",
            "force_fade_ms": BOUNDARY_ECHO_FADE_MIN_MS,
        }
        if covered:
            action["bypass_unique_word_recall"] = True
            action["bypass_clip_ids"] = [left_id]
        residuals.append(
            ResidualRepetition(
                kind="short_boundary_echo",
                sentence_ids=sorted({left_id, right_id}),
                word_refs=[_word_ref(word) for word in left_span_words],
                snippet=_snippet(left_span_words),
                similarity=1.0,
                suggested_action=action,
            )
        )
    return residuals


def _with_covered_bypass(
    action: dict[str, object],
    removed_words: Sequence[WordNode],
    kept_words: Sequence[WordNode],
) -> dict[str, object]:
    if not removed_words:
        return action
    if not _removed_tokens_covered_by_remaining(removed_words, kept_words):
        return action
    action = dict(action)
    action["bypass_unique_word_recall"] = True
    action["bypass_clip_ids"] = sorted(
        {int(word.clip_id) for word in removed_words}
    )
    return action


def _detect_residual_repetitions(
    kept_words: Sequence[WordNode],
    clips: Sequence[AtomicClip] | None = None,
) -> list[ResidualRepetition]:
    residuals: list[ResidualRepetition] = []
    boundary_echoes = _detect_boundary_echo_residuals(kept_words)
    echo_pairs = {
        tuple(sorted(residual.sentence_ids))
        for residual in boundary_echoes
    }
    boundary_echo_word_ids = {
        int(word_id)
        for residual in boundary_echoes
        for word_id in ((residual.suggested_action or {}).get("word_ids") or [])
        if isinstance(word_id, int) and not isinstance(word_id, bool)
    }
    if len(kept_words) >= 2:
        for left, right in zip(kept_words, kept_words[1:], strict=False):
            left_token = _word_token(left)
            right_token = _word_token(right)
            if not left_token or left_token != right_token:
                continue
            if left_token in STUTTER_STOPLIST:
                continue
            echo_pair = tuple(sorted({left.clip_id, right.clip_id}))
            if left.clip_id != right.clip_id and echo_pair in echo_pairs:
                continue
            if int(right.word_id) in boundary_echo_word_ids:
                continue
            residuals.append(
                ResidualRepetition(
                    kind="consecutive_word",
                    sentence_ids=sorted({left.clip_id, right.clip_id}),
                    word_refs=[_word_ref(left), _word_ref(right)],
                    snippet=_snippet([left, right]),
                    similarity=1.0,
                    suggested_action=_with_covered_bypass(
                        {
                            "action": "drop_words",
                            "word_ids": [right.word_id],
                            "reason": "consecutive_stutter",
                        },
                        [right],
                        kept_words,
                    ),
                )
            )

    tokens = [_word_token(word) for word in kept_words]
    for ngram_size in (2, 3, 4):
        for position in range(0, len(kept_words) - 2 * ngram_size + 1):
            left_tokens = tokens[position : position + ngram_size]
            right_tokens = tokens[
                position + ngram_size : position + 2 * ngram_size
            ]
            if any(not token for token in [*left_tokens, *right_tokens]):
                continue
            if left_tokens != right_tokens:
                continue
            span_words = kept_words[
                position : position + 2 * ngram_size
            ]
            if not _span_has_single_clip(span_words):
                continue
            if _is_enumeration_pair(left_tokens, right_tokens):
                continue
            if not any(
                token not in STOPWORDS
                and token not in _RHETORICAL_INTENSIFIERS
                for token in left_tokens
            ):
                continue
            right_words = kept_words[
                position + ngram_size : position + 2 * ngram_size
            ]
            residuals.append(
                ResidualRepetition(
                    kind="bigram_stutter" if ngram_size == 2 else "ngram_repeat",
                    sentence_ids=sorted({word.clip_id for word in right_words}),
                    word_refs=[_word_ref(word) for word in right_words],
                    snippet=_snippet(right_words),
                    similarity=1.0,
                    suggested_action=_with_covered_bypass(
                        {
                            "action": "drop_words",
                            "word_ids": [word.word_id for word in right_words],
                            "reason": "ngram_repeat",
                        },
                        right_words,
                        kept_words,
                    ),
                )
            )

    for right_start in range(1, len(kept_words)):
        for left_start in range(max(0, right_start - 20), right_start):
            max_prefix = min(
                len(kept_words) - right_start,
                right_start - left_start,
                6,
            )
            if max_prefix < 3:
                continue
            prefix_len = 0
            for offset in range(max_prefix):
                left_token = tokens[left_start + offset]
                right_token = tokens[right_start + offset]
                if not left_token or not _token_similar_local(left_token, right_token):
                    break
                prefix_len += 1
            if prefix_len < 3:
                continue
            left_compare = tokens[left_start : left_start + prefix_len]
            right_compare = tokens[right_start : right_start + prefix_len]
            if _is_enumeration_pair(left_compare, right_compare):
                continue
            if not any(
                token
                and token not in STOPWORDS
                and token not in _RHETORICAL_INTENSIFIERS
                for token in left_compare
            ):
                continue
            if not _numbers_match(left_compare, right_compare):
                continue
            if not _ordinals_match(left_compare, right_compare):
                continue
            if left_start + prefix_len == right_start:
                continue
            left_words = kept_words[left_start : left_start + prefix_len]
            right_words = kept_words[right_start : right_start + prefix_len]
            if not _span_has_single_clip([*left_words, *right_words]):
                continue
            residuals.append(
                ResidualRepetition(
                    kind="internal_restart",
                    sentence_ids=sorted(
                        {word.clip_id for word in [*left_words, *right_words]}
                    ),
                    word_refs=[
                        _word_ref(word) for word in [*left_words, *right_words]
                    ],
                    snippet=_snippet(right_words),
                    similarity=1.0,
                    suggested_action=_with_covered_bypass(
                        {
                            "action": "drop_words",
                            "word_ids": [word.word_id for word in left_words],
                            "reason": "internal_restart",
                        },
                        left_words,
                        kept_words,
                    ),
                )
            )
            break

    groups: dict[int, list[WordNode]] = {}
    for word in kept_words:
        groups.setdefault(word.clip_id, []).append(word)
    ordered_groups = sorted(
        groups.values(),
        key=lambda items: items[0].acoustic_start_sample,
    )
    max_time = 60 * SAMPLE_RATE
    for left_index, left_words in enumerate(ordered_groups):
        left_tokens = [
            token
            for word in left_words
            for token in _word_text_tokens(word)
        ]
        if len(left_tokens) < 2:
            continue
        for right_words in ordered_groups[left_index + 1 :]:
            if (
                right_words[0].acoustic_start_sample
                - left_words[0].acoustic_start_sample
                > max_time
            ):
                break
            if (
                tuple(sorted({left_words[0].clip_id, right_words[0].clip_id}))
                in echo_pairs
            ):
                continue
            right_tokens = [
                token
                for word in right_words
                for token in _word_text_tokens(word)
            ]
            if len(right_tokens) < 2:
                continue
            if not _numbers_match(left_tokens, right_tokens):
                continue
            if not _ordinals_match(left_tokens, right_tokens):
                continue
            if _is_enumeration_pair(left_tokens, right_tokens):
                continue
            ratio = SequenceMatcher(
                None,
                " ".join(left_tokens),
                " ".join(right_tokens),
                autojunk=False,
            ).ratio()
            if ratio < 0.72:
                continue
            residuals.append(
                ResidualRepetition(
                    kind="similar_sentence",
                    sentence_ids=sorted(
                        {left_words[0].clip_id, right_words[0].clip_id}
                    ),
                    word_refs=[
                        *[_word_ref(word) for word in left_words],
                        *[_word_ref(word) for word in right_words],
                    ],
                    snippet=_snippet(right_words),
                    similarity=round(float(ratio), 4),
                    suggested_action=_with_covered_bypass(
                        {
                            "action": "drop_words",
                            "word_ids": [word.word_id for word in left_words],
                            "reason": "similar_sentence",
                        },
                        left_words,
                        kept_words,
                    ),
                )
            )
            break
    if clips:
        kept_by_clip: dict[int, list[WordNode]] = {}
        for word in kept_words:
            kept_by_clip.setdefault(int(word.clip_id), []).append(word)
        clip_proxies: list[dict[str, object]] = []
        for clip in clips:
            if clip.kind != "speech":
                continue
            clip_kept_words = kept_by_clip.get(int(clip.clip_id))
            if not clip_kept_words:
                continue
            text = " ".join(word.text for word in clip_kept_words).strip()
            if not text:
                text = clip.text.strip()
            clip_proxies.append(
                {
                    "clip_id": int(clip.clip_id),
                    "kind": "speech",
                    "start_sample": min(
                        word.acoustic_start_sample for word in clip_kept_words
                    ),
                    "end_sample": max(
                        word.acoustic_end_sample for word in clip_kept_words
                    ),
                    "text": text,
                    "flags": list(clip.flags),
                    "vad_speech_prob": float(clip.vad_speech_prob),
                    "words": list(clip_kept_words),
                }
            )
        for finding in detect_phrase_repetitions(
            clip_proxies,
            max_clip_distance=4,
            max_window_sec=45.0,
            min_similarity=0.65,
        ):
            if finding.get("action_type") != "drop":
                continue
            if max(
                float(finding.get("similarity") or 0.0),
                float(finding.get("containment") or 0.0),
            ) < 0.65:
                continue
            keep_id = finding.get("keep_clip_id")
            if not isinstance(keep_id, int) or isinstance(keep_id, bool):
                continue
            drop_clip_ids = {
                value
                for value in (finding.get("drop_clip_ids") or [])
                if isinstance(value, int) and not isinstance(value, bool)
            }
            if not drop_clip_ids:
                continue
            if any(
                keep_id in residual.sentence_ids
                and bool(set(residual.sentence_ids) & drop_clip_ids)
                for residual in residuals
            ):
                continue
            drop_words = [
                word for word in kept_words if int(word.clip_id) in drop_clip_ids
            ]
            if not drop_words:
                continue
            residuals.append(
                ResidualRepetition(
                    kind="similar_sentence",
                    sentence_ids=sorted(drop_clip_ids | {keep_id}),
                    word_refs=[_word_ref(word) for word in drop_words],
                    snippet=str(finding.get("snippet") or ""),
                    similarity=float(finding.get("similarity") or 0.0),
                    suggested_action={
                        "action": "drop_words",
                        "word_ids": [word.word_id for word in drop_words],
                        "reason": "phrase_repetition",
                        "bypass_unique_word_recall": True,
                        "bypass_clip_ids": sorted(drop_clip_ids),
                        "remediation_source": "phrase_repetition",
                        "keep_last_take": True,
                        "keep_last_take_clip_id": keep_id,
                    },
                )
            )
    residuals.extend(boundary_echoes)
    return residuals


def _token_similar_local(left: str, right: str) -> bool:
    if left == right:
        return True
    if len(left) < 3 or len(right) < 3:
        return False
    return SequenceMatcher(None, left, right).ratio() >= 0.80


def _exclusively_hallucination_clip_ids(
    graph: WordGraph,
    word_nodes: Sequence[WordNode],
) -> set[int]:
    speech_clip_ids = {
        clip.clip_id for clip in graph.clips if clip.kind == "speech"
    }
    flags_by_clip: dict[int, set[str]] = {}
    for clip in graph.clips:
        if clip.kind != "speech":
            continue
        flags_by_clip.setdefault(clip.clip_id, set()).update(clip.flags)
    for word in word_nodes:
        if word.clip_id in speech_clip_ids:
            flags_by_clip.setdefault(word.clip_id, set()).update(word.flags)
    return {
        clip_id
        for clip_id in speech_clip_ids
        if flags_by_clip.get(clip_id) == {"HALLUCINATION"}
    }


def _balanced_protected_hallucination_clip_ids(
    graph: WordGraph,
    word_nodes: Sequence[WordNode],
    glossary_tokens: set[str],
) -> set[int]:
    speech_clips = sorted(
        (
            clip
            for clip in graph.clips
            if clip.kind == "speech"
            and any(word.clip_id == clip.clip_id for word in word_nodes)
        ),
        key=lambda clip: (clip.start_sample, clip.end_sample),
    )
    words_by_clip: dict[int, list[WordNode]] = {}
    for word in word_nodes:
        words_by_clip.setdefault(word.clip_id, []).append(word)
    protected: set[int] = set()
    window_samples = int(round(CONTENT_PROTECTION_WINDOW_SEC * SAMPLE_RATE))
    clip_spans: dict[int, tuple[int, int]] = {}
    for clip in speech_clips:
        clip_words = words_by_clip.get(clip.clip_id, [])
        if clip_words:
            clip_spans[clip.clip_id] = (
                min(word.acoustic_start_sample for word in clip_words),
                max(word.acoustic_end_sample for word in clip_words),
            )
        else:
            clip_spans[clip.clip_id] = (clip.start_sample, clip.end_sample)
    for clip in speech_clips:
        clip_words = words_by_clip.get(clip.clip_id, [])
        if not clip_words:
            continue
        clip_tokens = [
            token
            for word in clip_words
            for token in (_tokens(word.text) or [_word_token(word)])
        ]
        clip_start, clip_end = clip_spans[clip.clip_id]
        adjacent_tokens: list[str] = []
        for neighbour in speech_clips:
            if neighbour.clip_id == clip.clip_id:
                continue
            neighbour_start, neighbour_end = clip_spans[neighbour.clip_id]
            if (
                neighbour_end < clip_start - window_samples
                or neighbour_start > clip_end + window_samples
            ):
                continue
            neighbour_words = [
                word
                for word in words_by_clip.get(neighbour.clip_id, [])
                if not word.dropped
            ]
            for word in neighbour_words:
                adjacent_tokens.extend(
                    _tokens(word.text) or [_word_token(word)]
                )
        if should_protect_content_node(
            clip_tokens,
            adjacent_tokens,
            glossary_tokens=glossary_tokens,
        ):
            protected.add(clip.clip_id)
            continue
        content_count = len(
            {
                token
                for token in clip_tokens
                if token not in STOPWORDS and len(token) >= 2
            }
        )
        if content_count < 2:
            continue
        clip_duration = max(1, clip_end - clip_start)
        window = int(
            round(BALANCED_RETAKE_WINDOW_SEC * SAMPLE_RATE)
        )
        has_equivalent_neighbour = False
        for neighbour in speech_clips:
            if neighbour.clip_id == clip.clip_id:
                continue
            if "HALLUCINATION" in neighbour.flags:
                continue
            neighbour_start, neighbour_end = clip_spans[neighbour.clip_id]
            if (
                neighbour_end < clip_start - window
                or neighbour_start > clip_end + window
            ):
                continue
            neighbour_tokens = [
                token
                for word in words_by_clip.get(neighbour.clip_id, [])
                if not word.dropped
                for token in (_tokens(word.text) or [_word_token(word)])
            ]
            if not retake_content_preserved(
                clip_tokens,
                neighbour_tokens,
                clip_duration_samples=clip_duration,
                reference_duration_samples=max(
                    1,
                    neighbour_end - neighbour_start,
                ),
            ):
                continue
            has_equivalent_neighbour = True
            break
        if not has_equivalent_neighbour:
            protected.add(clip.clip_id)
    return protected


def _destructive_drop_warnings(
    graph: WordGraph,
    word_nodes: Sequence[WordNode],
    manual_drop_ids: set[int],
    confirm_drop_ids: set[int],
) -> list[DestructiveDropWarning]:
    warnings: list[DestructiveDropWarning] = []
    clip_by_id = {clip.clip_id: clip for clip in graph.clips}
    kept_words = [word for word in word_nodes if not word.dropped]
    window_samples = 90 * SAMPLE_RATE
    for clip_id in sorted(manual_drop_ids):
        if clip_id in confirm_drop_ids:
            continue
        clip = clip_by_id.get(clip_id)
        if clip is None:
            continue
        clip_words = [word for word in word_nodes if word.clip_id == clip_id]
        if clip_words:
            source_start = min(word.acoustic_start_sample for word in clip_words)
            source_end = max(word.acoustic_end_sample for word in clip_words)
            text = " ".join(word.text for word in clip_words).strip()
            unique_tokens = {
                token
                for word in clip_words
                for token in _word_text_tokens(word)
                if token not in HOTWORD_ECHO_STOPWORDS and len(token) >= 2
            }
        else:
            source_start = clip.start_sample
            source_end = clip.end_sample
            text = clip.text.strip()
            unique_tokens = {
                token
                for token in _row_tokens(text)
                if token not in HOTWORD_ECHO_STOPWORDS and len(token) >= 2
            }
        if len(unique_tokens) < 3:
            continue
        kept_tokens = {
            token
            for word in kept_words
            if word.acoustic_end_sample >= source_start - window_samples
            and word.acoustic_start_sample <= source_end + window_samples
            for token in _word_text_tokens(word)
        }
        missing = unique_tokens - kept_tokens
        if len(missing) < 3:
            continue
        matched = len(unique_tokens & kept_tokens)
        start_sec = max(0.0, source_start / SAMPLE_RATE)
        end_sec = max(start_sec + 1e-6, source_end / SAMPLE_RATE)
        warnings.append(
            DestructiveDropWarning(
                clip_id=clip_id,
                source_start_sec=round(start_sec, 6),
                source_end_sec=round(end_sec, 6),
                unique_content_words=len(missing),
                coverage_ratio=round(matched / len(unique_tokens), 4),
                text=text or "[sem texto]",
                note=(
                    f"{len(missing)} palavras de conteúdo únicas ausentes "
                    "na janela de 90 s; use confirm_drop_clip_ids para confirmar"
                ),
            )
        )
    return warnings


def _broken_continuity_warnings(
    graph: WordGraph,
    word_nodes: Sequence[WordNode],
    manual_drop_ids: set[int],
) -> list:
    from .models import BrokenContinuityWarning

    speech_clips = sorted(
        (clip for clip in graph.clips if clip.kind == "speech"),
        key=lambda item: item.start_sample,
    )
    warnings: list[BrokenContinuityWarning] = []
    kept_clips = [
        clip
        for clip in speech_clips
        if any(
            not word.dropped
            for word in word_nodes
            if word.clip_id == clip.clip_id
        )
    ]
    for index, clip in enumerate(kept_clips):
        if index == 0:
            continue
        previous = kept_clips[index - 1]
        dropped_between = [
            dropped.clip_id
            for dropped in speech_clips
            if dropped.start_sample > previous.start_sample
            and dropped.end_sample < clip.start_sample
            and (
                dropped.clip_id in manual_drop_ids
                or all(
                    word.dropped
                    for word in word_nodes
                    if word.clip_id == dropped.clip_id
                )
            )
        ]
        if not dropped_between:
            continue
        clip_words = sorted(
            (
                word
                for word in word_nodes
                if word.clip_id == clip.clip_id and not word.dropped
            ),
            key=lambda item: item.acoustic_start_sample,
        )
        if not clip_words:
            continue
        starts_with = _word_token(clip_words[0])
        if starts_with in ANAPHORIC_PRONOUNS:
            warnings.append(
                BrokenContinuityWarning(
                    clip_id=clip.clip_id,
                    previous_kept_clip_id=previous.clip_id,
                    dropped_between_ids=sorted(dropped_between),
                    starts_with=starts_with,
                    note="sujeito apagado antes de pronome anafórico",
                )
            )
    return warnings


def _guard_silence_threshold(noise_floor_db: float) -> float:
    noise = (
        float(noise_floor_db)
        if math.isfinite(float(noise_floor_db))
        else -65.0
    )
    adaptive = max(-55.0, min(-35.0, noise + 6.0))
    return max(-42.0, adaptive)


def _rms_range_is_silent_guard(
    rms: np.ndarray,
    start_sample: int,
    end_sample: int,
    *,
    threshold_db: float,
) -> bool:
    values = np.asarray(rms, dtype=np.float64).ravel()
    if values.size == 0 or end_sample <= start_sample:
        return False
    start_bin = max(0, int(start_sample) // BIN_SAMPLES_48K)
    end_bin = min(
        int(values.size),
        max(
            start_bin + 1,
            (int(end_sample) + BIN_SAMPLES_48K - 1) // BIN_SAMPLES_48K,
        ),
    )
    if start_bin >= end_bin:
        return False
    window = values[start_bin:end_bin]
    return bool(
        window.size > 0
        and np.all(np.isfinite(window))
        and np.all(window <= threshold_db)
    )


def _silent_non_speech_clip_ids_decup(
    graph: WordGraph,
    rms: np.ndarray,
    *,
    keep_clip_ids: set[int],
) -> set[int]:
    values = np.asarray(rms, dtype=np.float64).ravel()
    if values.size == 0:
        return set()
    noise_floor = (
        float(graph.noise_floor_db)
        if math.isfinite(float(graph.noise_floor_db))
        else estimate_noise_floor_db(values)
    )
    threshold = _guard_silence_threshold(noise_floor)
    max_silence_samples = int(
        round(DEFAULT_MAX_SILENCE_MS * SAMPLE_RATE / 1000.0)
    )
    silent_ids: set[int] = set()
    for clip in graph.clips:
        if clip.kind != "non_speech_audio":
            continue
        if clip.clip_id in keep_clip_ids:
            continue
        if clip.end_sample - clip.start_sample <= max_silence_samples:
            continue
        if _rms_range_is_silent_guard(
            values,
            clip.start_sample,
            clip.end_sample,
            threshold_db=threshold,
        ):
            silent_ids.add(clip.clip_id)
    return silent_ids


def _apply_shared_silence_guard_decup(
    segments: Sequence[CutSegment],
    rms_db_10ms: np.ndarray,
    media: MediaInfo,
    graph: WordGraph,
    word_nodes: Sequence[WordNode],
    *,
    non_speech_ranges: Sequence[tuple[int, int]],
) -> list[CutSegment]:
    if not segments or not np.asarray(rms_db_10ms).size:
        return list(segments)
    if any(segment.applied_join_in != "hard" for segment in segments):
        return list(segments)
    word_timings = [word for word in word_nodes if not word.dropped]
    proxies: list[dict[str, Any]] = []
    for index, segment in enumerate(segments):
        start = int(segment.audio_source_in_sample)
        end = int(segment.audio_source_out_sample)
        has_word = any(
            word.acoustic_start_sample < end
            and word.acoustic_end_sample > start
            for word in word_timings
        )
        is_non_speech = bool(
            not has_word
            and any(
                start < range_end and end > range_start
                for range_start, range_end in non_speech_ranges
            )
        )
        proxy: dict[str, Any] = {
            "clip_id": segment.clip_id,
            "kind": "non_speech_audio" if is_non_speech else "speech",
            "start_sample": start,
            "end_sample": end,
            "_segment": segment,
            "_orig_index": index,
        }
        if not is_non_speech:
            proxy["first_word_start_sample"] = segment.first_word_start_sample
            proxy["last_word_end_sample"] = segment.last_word_end_sample
        proxies.append(proxy)
    pieces = split_internal_silences(
        proxies,
        rms_db_10ms,
        word_timings,
        max_silence_ms=DEFAULT_MAX_SILENCE_MS,
        word_pad_ms=DEFAULT_WORD_PAD_MS,
    )
    if not pieces:
        return list(segments)
    min_fade = _ms_to_samples(DEAD_SILENCE_FADE_MS)
    mapped: list[CutSegment] = []
    for piece in pieces:
        original = piece.get("_segment")
        if not isinstance(original, CutSegment):
            continue
        orig_start = int(original.audio_source_in_sample)
        orig_end = int(original.audio_source_out_sample)
        start = max(
            orig_start,
            min(int(piece.get("start_sample", orig_start)), orig_end - 1),
        )
        end = max(start + 1, min(int(piece.get("end_sample", orig_end)), orig_end))
        if start == orig_start and end == orig_end:
            mapped.append(original)
            continue
        source_in = (
            original.source_in_frame
            if start == orig_start
            else _segment_frame_for_sample(original, start)
        )
        source_out = (
            original.source_out_frame
            if end == orig_end
            else _segment_frame_for_sample(original, end)
        )
        source_in = max(
            original.source_in_frame,
            min(source_in, original.source_out_frame - 1),
        )
        source_out = min(
            original.source_out_frame,
            max(source_out, source_in + 1),
        )
        if source_out <= source_in:
            continue
        duration_audio = max(1, end - start)
        fade_in = original.fade_in_samples
        fade_out = original.fade_out_samples
        if start > orig_start:
            fade_in = max(fade_in, min_fade)
        if end < orig_end:
            fade_out = max(fade_out, min_fade)
        fade_in = min(fade_in, max(0, duration_audio - 1))
        fade_out = min(
            fade_out,
            max(0, duration_audio - 1 - fade_in),
        )
        first_word = max(
            start,
            min(int(original.first_word_start_sample), end),
        )
        last_word = max(
            first_word,
            min(int(original.last_word_end_sample), end),
        )
        mapped.append(
            original.model_copy(
                update={
                    "source_in_frame": source_in,
                    "source_out_frame": source_out,
                    "timeline_in_frame": 0,
                    "timeline_out_frame": max(1, source_out - source_in),
                    "audio_source_in_sample": start,
                    "audio_source_out_sample": end,
                    "audio_timeline_in_sample": 0,
                    "audio_timeline_out_sample": duration_audio,
                    "fade_in_samples": max(0, fade_in),
                    "fade_out_samples": max(0, fade_out),
                    "first_word_start_sample": max(0, first_word),
                    "last_word_end_sample": max(first_word, last_word),
                    "applied_join_in": (
                        original.applied_join_in
                        if start == orig_start
                        else "hard"
                    ),
                    "force_fade_in": bool(
                        original.force_fade_in or start > orig_start
                    ),
                    "force_fade_out": bool(
                        original.force_fade_out or end < orig_end
                    ),
                }
            )
        )
    if not mapped:
        return list(segments)
    return _normalize_split_segments(mapped)


def _apply_unaligned_acoustic_burst_guard_decup(
    segments: Sequence[CutSegment],
    rms_db_10ms: np.ndarray,
    media: MediaInfo,
    graph: WordGraph,
    word_nodes: Sequence[WordNode],
) -> list[CutSegment]:
    if not segments or not np.asarray(rms_db_10ms).size:
        return list(segments)
    if any(segment.applied_join_in != "hard" for segment in segments):
        return list(segments)
    word_timings = [word for word in word_nodes if not word.dropped]
    proxies: list[dict[str, Any]] = []
    for index, segment in enumerate(segments):
        start = int(segment.audio_source_in_sample)
        end = int(segment.audio_source_out_sample)
        segment_words = [
            word
            for word in word_timings
            if word.acoustic_start_sample < end
            and word.acoustic_end_sample > start
        ]
        proxies.append(
            {
                "clip_id": segment.clip_id,
                "kind": "speech",
                "start_sample": start,
                "end_sample": end,
                "words": list(segment_words),
                "first_word_start_sample": segment.first_word_start_sample,
                "last_word_end_sample": segment.last_word_end_sample,
                "_segment": segment,
                "_orig_index": index,
            }
        )
    pieces = excise_unaligned_acoustic_bursts(
        proxies,
        rms_db_10ms,
        word_pad_ms=max(DEFAULT_WORD_PAD_MS, SOURCE_WORD_GUARD_MS),
        min_gap_ms=220,
        min_valley_ms=50,
    )
    if not pieces:
        return list(segments)
    min_fade = _ms_to_samples(COARTICULATION_FADE_MIN_MS)
    mapped: list[CutSegment] = []
    for piece in pieces:
        if not isinstance(piece, dict):
            continue
        original = piece.get("_segment")
        if not isinstance(original, CutSegment):
            continue
        orig_start = int(original.audio_source_in_sample)
        orig_end = int(original.audio_source_out_sample)
        start = max(
            orig_start,
            min(int(piece.get("start_sample", orig_start)), orig_end - 1),
        )
        end = max(start + 1, min(int(piece.get("end_sample", orig_end)), orig_end))
        if start == orig_start and end == orig_end:
            mapped.append(original)
            continue
        source_in = (
            original.source_in_frame
            if start == orig_start
            else _segment_frame_for_sample(original, start)
        )
        source_out = (
            original.source_out_frame
            if end == orig_end
            else _segment_frame_for_sample(original, end)
        )
        source_in = max(
            original.source_in_frame,
            min(source_in, original.source_out_frame - 1),
        )
        source_out = min(
            original.source_out_frame,
            max(source_out, source_in + 1),
        )
        if source_out <= source_in:
            continue
        duration_audio = max(1, end - start)
        fade_in = original.fade_in_samples
        fade_out = original.fade_out_samples
        if start > orig_start:
            fade_in = max(fade_in, min_fade)
        if end < orig_end:
            fade_out = max(fade_out, min_fade)
        fade_in = min(fade_in, max(0, duration_audio - 1))
        fade_out = min(fade_out, max(0, duration_audio - 1 - fade_in))
        piece_words = [
            word
            for word in word_timings
            if word.acoustic_start_sample < end
            and word.acoustic_end_sample > start
        ]
        if piece_words:
            first_word = max(
                start,
                min(min(word.acoustic_start_sample for word in piece_words), end),
            )
            last_word = max(
                first_word,
                min(max(word.acoustic_end_sample for word in piece_words), end),
            )
        else:
            first_word = max(
                start,
                min(int(original.first_word_start_sample), end),
            )
            last_word = max(
                first_word,
                min(int(original.last_word_end_sample), end),
            )
        mapped.append(
            original.model_copy(
                update={
                    "source_in_frame": source_in,
                    "source_out_frame": source_out,
                    "timeline_in_frame": 0,
                    "timeline_out_frame": max(1, source_out - source_in),
                    "audio_source_in_sample": start,
                    "audio_source_out_sample": end,
                    "audio_timeline_in_sample": 0,
                    "audio_timeline_out_sample": duration_audio,
                    "fade_in_samples": max(0, fade_in),
                    "fade_out_samples": max(0, fade_out),
                    "first_word_start_sample": max(0, first_word),
                    "last_word_end_sample": max(first_word, last_word),
                    "applied_join_in": (
                        original.applied_join_in
                        if start == orig_start
                        else "hard"
                    ),
                    "force_fade_in": bool(
                        original.force_fade_in or start > orig_start
                    ),
                    "force_fade_out": bool(
                        original.force_fade_out or end < orig_end
                    ),
                }
            )
        )
    if not mapped:
        return list(segments)
    return _normalize_split_segments(
        mapped,
        fps_num=media.fps_num,
        fps_den=media.fps_den,
        media_samples=media.duration_samples,
    )


def _review_flag_from_guard_note(note: Mapping[str, object]) -> ReviewFlag:
    raw_ids = note.get("clip_ids")
    clip_ids: list[int] = []
    for item in raw_ids if isinstance(raw_ids, (list, tuple)) else ():
        if isinstance(item, int) and not isinstance(item, bool):
            clip_ids.append(item)
        else:
            try:
                clip_ids.append(int(str(item)))
            except (TypeError, ValueError):
                continue
    start = float(note.get("source_start_sec") or 0.0)
    end = max(start + 1e-6, float(note.get("source_end_sec") or start + 1e-6))
    kind_raw = str(note.get("kind") or "unique_word_recall_guard")
    allowed = {
        "internal_stutter",
        "non_speech_audio",
        "paraphrase_warning",
        "empty_asr_check",
        "internal_restart",
        "unique_word_recall_guard",
    }
    kind: ReviewFlagKind = (
        kind_raw if kind_raw in allowed else "unique_word_recall_guard"  # type: ignore[assignment]
    )
    return ReviewFlag(
        kind=kind,
        clip_ids=clip_ids,
        source_start_sec=max(0.0, start),
        source_end_sec=end,
        snippet=str(note.get("snippet") or ""),
        note=str(note.get("note") or ""),
    )


def _dedupe_review_flags(flags: Sequence[ReviewFlag]) -> list[ReviewFlag]:
    result: list[ReviewFlag] = []
    seen: set[tuple[object, ...]] = set()
    for flag in flags:
        key = (
            flag.kind,
            tuple(flag.clip_ids),
            flag.source_start_sec,
            flag.source_end_sec,
            flag.note,
        )
        if key in seen:
            continue
        seen.add(key)
        result.append(flag)
    return result


def _review_flags(
    graph: WordGraph,
    word_nodes: Sequence[WordNode],
) -> list[ReviewFlag]:
    flags: list[ReviewFlag] = []
    for clip in graph.clips:
        clip_words = [
            word for word in word_nodes if word.clip_id == clip.clip_id
        ]
        if clip.kind == "speech" and clip_words and all(
            word.dropped for word in clip_words
        ):
            continue
        start = clip.start_sample / SAMPLE_RATE
        end = max(start + 1e-6, clip.end_sample / SAMPLE_RATE)
        for clip_flag, review_kind in REVIEW_FLAG_BY_CLIP_FLAG.items():
            if clip_flag not in clip.flags:
                continue
            if (
                clip_flag == "INTERNAL_STUTTER"
                and len(clip_words) >= 2
                and not clip_has_active_internal_stutter(clip, word_nodes)
            ):
                continue
            flags.append(
                ReviewFlag(
                    kind=review_kind,  # type: ignore[arg-type]
                    clip_ids=[clip.clip_id],
                    source_start_sec=round(start, 6),
                    source_end_sec=round(end, 6),
                    snippet=clip.text.strip(),
                    note=f"clip flag {clip_flag}",
                )
            )
    return flags


def _load_work_glossary_tokens(work: Path) -> set[str]:
    tokens_found: set[str] = set()
    for name, keys in (
        ("manifest.json", ("glossary", "hotwords_used")),
        ("transcript.json", ("glossary", "hotwords_used")),
        ("analysis.json", ("glossary", "hotwords_used")),
    ):
        path = work / name
        if not path.is_file():
            continue
        try:
            payload = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            continue
        if not isinstance(payload, dict):
            continue
        for key in keys:
            raw = payload.get(key)
            if isinstance(raw, str):
                terms = [raw]
            elif isinstance(raw, list):
                terms = [str(item) for item in raw if str(item).strip()]
            else:
                continue
            for term in terms:
                tokens_found.update(_tokens(term))
    return tokens_found


def _word_rms_peak(word: WordNode, rms: np.ndarray) -> float:
    values = np.asarray(rms, dtype=np.float64)
    if values.size == 0:
        return -20.0
    start_bin = max(0, word.acoustic_start_sample // BIN_SAMPLES_48K)
    end_bin = min(
        int(values.size),
        max(
            start_bin + 1,
            int(np.ceil(word.acoustic_end_sample / BIN_SAMPLES_48K)),
        ),
    )
    if start_bin >= end_bin:
        return -20.0
    window = values[start_bin:end_bin]
    finite = window[np.isfinite(window)]
    return float(np.max(finite)) if finite.size else -20.0


def _word_belongs_to_proven_take(
    word: WordNode,
    word_nodes: Sequence[WordNode],
    graph: WordGraph,
) -> bool:
    clip_by_id = {clip.clip_id: clip for clip in graph.clips}
    own_clip = clip_by_id.get(word.clip_id)
    if own_clip is None:
        return False
    own_tokens = _tokens(own_clip.text)
    if not own_tokens:
        own_tokens = [
            token
            for node in word_nodes
            if node.clip_id == word.clip_id
            for token in _word_text_tokens(node)
        ]
    if len(own_tokens) < 2:
        return False
    max_time = 60 * SAMPLE_RATE
    for other in graph.clips:
        if other.kind != "speech" or other.clip_id == own_clip.clip_id:
            continue
        if other.start_sample <= own_clip.start_sample:
            continue
        if other.start_sample - own_clip.start_sample > max_time:
            break
        other_tokens = _tokens(other.text)
        if len(other_tokens) < 2:
            continue
        ratio = SequenceMatcher(
            None,
            " ".join(own_tokens),
            " ".join(other_tokens),
            autojunk=False,
        ).ratio()
        if ratio >= 0.72:
            return True
        own_content = {
            token
            for token in own_tokens
            if token not in STOPWORDS and len(token) >= 2
        }
        other_content = {
            token
            for token in other_tokens
            if token not in STOPWORDS and len(token) >= 2
        }
        if own_content and own_content <= other_content:
            return True
    return False


def _word_protected_from_auto_drop(
    word: WordNode,
    *,
    word_nodes: Sequence[WordNode],
    graph: WordGraph,
    glossary_tokens: set[str],
    rms: np.ndarray,
    noise_floor_db: float,
) -> bool:
    token = _word_token(word)
    if not token:
        return False
    if token in _VOCAL_NOISE_TOKENS:
        return False
    if token not in glossary_tokens and len(token) < 3:
        return False
    clip = next(
        (item for item in graph.clips if item.clip_id == word.clip_id),
        None,
    )
    if clip is not None and float(clip.no_speech_prob) >= 0.75:
        return False
    if _word_rms_peak(word, rms) <= float(noise_floor_db) + 4.0:
        return False
    if _word_belongs_to_proven_take(word, word_nodes, graph):
        return False
    return True


def _applied_discard_ranges_payload(
    state: _PlannerState,
    auto_applied_actions: Sequence[Mapping[str, object]],
) -> list[dict[str, object]]:
    entries: list[dict[str, object]] = []
    seen: set[tuple[int, int, str]] = set()

    def add_entry(
        start_sample: int,
        end_sample: int,
        reason: str,
    ) -> None:
        if end_sample <= start_sample:
            return
        key = (int(start_sample), int(end_sample), reason)
        if key in seen:
            return
        seen.add(key)
        entries.append(
            {
                "start_sample": int(start_sample),
                "end_sample": int(end_sample),
                "start_sec": round(start_sample / SAMPLE_RATE, 6),
                "end_sec": round(end_sample / SAMPLE_RATE, 6),
                "source_start_sample": int(start_sample),
                "source_end_sample": int(end_sample),
                "reason": reason,
            }
        )

    for discard_range in state.discard_ranges:
        start, end = discard_range.to_samples(SAMPLE_RATE)
        add_entry(start, end, discard_range.reason or "manual_range")
    for action in auto_applied_actions:
        if action.get("action") != "trim_dead_silence":
            continue
        start = action.get("source_start_sample")
        end = action.get("source_end_sample")
        if (
            isinstance(start, int)
            and not isinstance(start, bool)
            and isinstance(end, int)
            and not isinstance(end, bool)
        ):
            add_entry(
                start,
                end,
                str(action.get("reason") or "auto_dead_silence_trim"),
            )
    return entries


def _build_once(
    *,
    media: MediaInfo,
    graph: WordGraph,
    rms: np.ndarray,
    aggressiveness: str,
    spacing: Any,
    cut_mode: CutMode,
    cut_offset_ms: int,
    handle_check: bool,
    auto_drop_hallucinations: bool,
    auto_drop_retakes: bool,
    state: _PlannerState,
    inspect_long_gaps: bool,
    dry_run: bool,
    auto_applied_actions: Sequence[dict[str, object]],
    glossary_tokens: set[str] | None = None,
    probe_gap: Callable[[str, float, float], tuple[float | None, str]] | None = None,
) -> tuple[CutPlan, WordGraph]:
    word_nodes = [word.model_copy(deep=True) for word in graph.words]
    for word in word_nodes:
        word.dropped = False
        word.drop_reason = None
    opening_protected_word_ids = _opening_protected_word_ids(graph, word_nodes)
    opening_protected_clip_ids = {
        word.clip_id
        for word in word_nodes
        if word.word_id in opening_protected_word_ids
    }
    media_samples = graph.duration_samples or media.duration_samples
    dead_tail_word_ids = {
        word.word_id
        for word in graph.words
        if trim_dead_tail_bounds(
            word.acoustic_start_sample,
            word.acoustic_end_sample,
            rms,
            media_samples=media_samples,
        )[2]
        > 0
    }
    word_nodes = clamp_stretched_word_bounds(
        word_nodes,
        rms,
        media_samples=media_samples,
    )
    exclusive_hallucination_clip_ids = (
        _exclusively_hallucination_clip_ids(graph, word_nodes)
        if auto_drop_hallucinations
        else set()
    )
    effective_manual_drop_ids = (
        set(state.manual_drop_ids) - exclusive_hallucination_clip_ids
    )
    exclusive_word_ids = {
        word.word_id
        for word in word_nodes
        if word.clip_id in exclusive_hallucination_clip_ids
    }
    effective_manual_drop_word_ids = (
        set(state.manual_drop_word_ids) - exclusive_word_ids
    )
    clip_by_id = {clip.clip_id: clip for clip in graph.clips}
    non_speech_units = [
        _NonSpeechUnit(
            clip_id=clip.clip_id,
            start_sample=clip.start_sample,
            end_sample=clip.end_sample,
            peak_db=clip.peak_db,
        )
        for clip in graph.clips
        if clip.kind == "non_speech_audio"
    ]

    for word in word_nodes:
        if word.clip_id in effective_manual_drop_ids:
            word.dropped = True
            word.drop_reason = "discard"
        elif word.word_id in effective_manual_drop_word_ids:
            word.dropped = True
            word.drop_reason = "discard"
    for unit in non_speech_units:
        if unit.clip_id in effective_manual_drop_ids:
            unit.dropped = True
            unit.drop_reason = "discard"
    for unit in non_speech_units:
        if unit.dropped or unit.clip_id in state.keep_clip_ids:
            continue
        clip = clip_by_id.get(unit.clip_id)
        if clip is not None and "FILLER" in clip.flags:
            unit.dropped = True
            unit.drop_reason = "filler"

    auto_hallucination_clips: set[int] = set()
    effective_glossary = glossary_tokens or set()
    noise_floor_db = float(
        graph.noise_floor_db
        if np.isfinite(graph.noise_floor_db)
        else estimate_noise_floor_db(rms)
    )
    silent_non_speech_ids = _silent_non_speech_clip_ids_decup(
        graph,
        rms,
        keep_clip_ids=set(state.keep_clip_ids),
    )
    if silent_non_speech_ids:
        for unit in non_speech_units:
            if unit.clip_id in silent_non_speech_ids and not unit.dropped:
                unit.dropped = True
                unit.drop_reason = "silence"
    protected_hallucination_clips = (
        _balanced_protected_hallucination_clip_ids(
            graph,
            word_nodes,
            effective_glossary,
        )
        if aggressiveness == "balanced"
        else set()
    )
    if auto_drop_hallucinations:
        for word in word_nodes:
            if word.dropped or word.clip_id in state.keep_clip_ids:
                continue
            if word.clip_id in protected_hallucination_clips:
                continue
            if (
                word.word_id in opening_protected_word_ids
                or word.clip_id in opening_protected_clip_ids
            ):
                continue
            clip = clip_by_id.get(word.clip_id)
            clip_flagged = clip is not None and "HALLUCINATION" in clip.flags
            if "HALLUCINATION" not in word.flags and not clip_flagged:
                continue
            if _word_protected_from_auto_drop(
                word,
                word_nodes=word_nodes,
                graph=graph,
                glossary_tokens=effective_glossary,
                rms=rms,
                noise_floor_db=noise_floor_db,
            ):
                continue
            word.dropped = True
            word.drop_reason = "hallucination"
            auto_hallucination_clips.add(word.clip_id)

    pure_stutter_additional: set[int] = set()
    for word in word_nodes:
        if word.dropped or word.clip_id in state.keep_clip_ids:
            continue
        clip = clip_by_id.get(word.clip_id)
        if clip is not None and (
            "FILLER" in clip.flags
            or is_cough_or_vocal_noise_clip(clip, rms)
            or is_pure_stutter_clip(clip)
        ):
            pure_stutter_additional.add(clip.clip_id)
            word.dropped = True
            word.drop_reason = "filler"
    if pure_stutter_additional and all(
        word.dropped for word in word_nodes
    ):
        for word in word_nodes:
            if word.clip_id in pure_stutter_additional:
                word.dropped = False
                word.drop_reason = None
    auto_retake_clips = 0
    retake_guard_notes: list[dict[str, object]] = []
    if auto_drop_retakes:
        auto_retake_clips = _auto_drop_retakes(
            word_nodes,
            graph.clips,
            state.keep_clip_ids,
            aggressiveness=aggressiveness,
            protected_clip_ids=(
                protected_hallucination_clips | opening_protected_clip_ids
            ),
            guard_notes=retake_guard_notes,
            bypass_clip_ids=state.bypass_clip_ids,
        )

    validated_trims = _validate_and_apply_trims(
        word_nodes,
        graph.clips,
        state.trims,
    )

    for discard_range in (*state.discard_ranges, *state.dead_silence_ranges):
        range_start, range_end = discard_range.to_samples(SAMPLE_RATE)
        automatic_range = discard_range.reason in {
            "dead_silence",
            "consecutive_word",
        }
        for word in word_nodes:
            if word.dropped:
                continue
            if automatic_range and word.word_id in opening_protected_word_ids:
                continue
            if (
                word.acoustic_start_sample < range_end
                and word.acoustic_end_sample > range_start
            ):
                word.dropped = True
                word.drop_reason = "range"
        for unit in non_speech_units:
            if unit.dropped:
                continue
            if unit.start_sample < range_end and unit.end_sample > range_start:
                unit.dropped = True
                unit.drop_reason = "range"

    for word in word_nodes:
        if (
            word.word_id in state.extra_dropped_word_ids
            and word.word_id not in opening_protected_word_ids
            and not word.dropped
        ):
            word.dropped = True
            word.drop_reason = "auto_action"

    dead_gap_units: list[_DroppedGapUnit] = []
    for discard_range in state.dead_silence_ranges:
        range_start, range_end = discard_range.to_samples(SAMPLE_RATE)
        if range_end > range_start:
            dead_gap_units.append(
                _DroppedGapUnit(start_sample=range_start, end_sample=range_end)
            )
    units: list[Any] = [*word_nodes, *non_speech_units, *dead_gap_units]
    units.sort(
        key=lambda unit: (
            int(unit.acoustic_start_sample),
            0 if isinstance(unit, WordNode) else 1,
        )
    )
    if not any(not unit.dropped for unit in units):
        raise PlannerError("no kept units after discards")

    spans = _build_spans(
        units,
        spacing=spacing,
        rms=rms,
        media_samples=media_samples,
        dead_tail_word_ids=dead_tail_word_ids,
    )
    segments, stats = _quantize_spans(
        spans,
        media,
        rms=rms,
        spacing=spacing,
        cut_mode=cut_mode,
        cut_offset_ms=cut_offset_ms,
        handle_check=handle_check,
    )
    if cut_mode == "hard" and segments:
        segments = _coalesce_short_internal_gaps(
            segments,
            rms,
            max_bridge_sec=COALESCE_BRIDGE_SEC_BY_PROFILE.get(
                str(aggressiveness),
                0.32,
            ),
            media=media,
            discard_ranges=[
                *state.discard_ranges,
                *state.dead_silence_ranges,
            ],
            dropped_ranges=[
                (
                    word.acoustic_start_sample,
                    word.acoustic_end_sample,
                )
                for word in word_nodes
                if word.dropped
            ],
            sentence_end_samples=[
                word.acoustic_end_sample
                for word in word_nodes
                if not word.dropped and word.is_sentence_end
            ],
            non_speech_ranges=[
                (
                    unit.acoustic_start_sample,
                    unit.acoustic_end_sample,
                )
                for unit in non_speech_units
            ],
        )
        stats = stats.model_copy(
            update={"segment_count": len(segments)}
        )
    segments = _split_internal_dead_silences(segments, rms)
    segments = _trim_boundary_concatenated_silences(segments, rms)
    if cut_mode == "hard" and segments:
        segments = _apply_unaligned_acoustic_burst_guard_decup(
            segments,
            rms,
            media,
            graph,
            word_nodes,
        )
        guarded_segments = _apply_shared_silence_guard_decup(
            segments,
            rms,
            media,
            graph,
            word_nodes,
            non_speech_ranges=[
                (unit.start_sample, unit.end_sample)
                for unit in non_speech_units
                if not unit.dropped
            ],
        )
        if guarded_segments:
            segments = guarded_segments
    segments = _postprocess_editorial_segments(
        segments,
        media=media,
        words=word_nodes,
    )
    if not segments:
        raise PlannerError("no_segments_remain_after_editorial_postprocess")
    if cut_mode == "hard" and segments:
        final_trimmed = _trim_boundary_concatenated_silences(segments, rms)
        final_burst_guarded = _apply_unaligned_acoustic_burst_guard_decup(
            final_trimmed,
            rms,
            media,
            graph,
            word_nodes,
        )
        final_guarded = _apply_shared_silence_guard_decup(
            final_burst_guarded,
            rms,
            media,
            graph,
            word_nodes,
            non_speech_ranges=[
                (unit.start_sample, unit.end_sample)
                for unit in non_speech_units
                if not unit.dropped
            ],
        )
        if final_guarded:
            segments = final_guarded
    stats = stats.model_copy(update={"segment_count": len(segments)})
    _apply_dead_silence_fades(segments, state.dead_silence_ranges)
    segments = _apply_boundary_echo_fades(
        segments,
        word_nodes,
        auto_applied_actions,
    )
    total_timeline_samples = frame_to_sample(
        segments[-1].timeline_out_frame,
        media.fps_num,
        media.fps_den,
    )
    removed, long_gaps = _removed_segments_and_gaps(
        units,
        segments,
        media=media,
        media_samples=media_samples,
        inspect_long_gaps=inspect_long_gaps,
        dry_run=dry_run,
        probe_gap=probe_gap,
    )

    drop_clip_ids: set[int] = set()
    speech_clip_ids = {
        clip.clip_id for clip in graph.clips if clip.kind == "speech"
    }
    for clip_id in speech_clip_ids:
        clip_words = [word for word in word_nodes if word.clip_id == clip_id]
        if clip_words and all(word.dropped for word in clip_words):
            drop_clip_ids.add(clip_id)
    for unit in non_speech_units:
        if unit.dropped:
            drop_clip_ids.add(unit.clip_id)
    dropped_clip_ids = sorted(drop_clip_ids)
    dropped_word_ids = sorted(
        word.word_id for word in word_nodes if word.dropped
    )

    aligned_clip_ids = sorted(
        {
            word.clip_id
            for word in word_nodes
            if not word.dropped and word.align_source == "mms"
        }
    )
    skipped_tokenless_clip_ids = sorted(
        {
            clip.clip_id
            for clip in graph.clips
            if clip.kind == "speech"
            and clip.clip_id not in aligned_clip_ids
            and any(
                word.clip_id == clip.clip_id and word.align_source == "whisper_fallback"
                for word in word_nodes
            )
        }
    )
    stats = stats.model_copy(
        update={
            "auto_dropped_hallucinations": len(auto_hallucination_clips),
            "auto_dropped_retakes": auto_retake_clips,
            "removed_count": len(removed),
        }
    )
    plan = CutPlan(
        source_path=media.path,
        media=media,
        aggressiveness=aggressiveness,  # type: ignore[arg-type]
        spacing=spacing,
        cut_mode=cut_mode,
        cut_offset_ms=cut_offset_ms,
        handle_check=handle_check,
        segments=segments,
        removed_segments=removed,
        total_timeline_samples=total_timeline_samples,
        edited_duration_sec=total_timeline_samples / SAMPLE_RATE,
        stats=stats,
        aligned_clip_ids=aligned_clip_ids,
        skipped_tokenless_clip_ids=skipped_tokenless_clip_ids,
        aligner_error=None,
        dropped_clip_ids=dropped_clip_ids,
        dropped_word_ids=dropped_word_ids,
        confirmed_keep_clip_ids=sorted(state.keep_clip_ids),
        confirm_verify_clip_ids=sorted(state.confirm_verify_clip_ids),
        confirm_drop_clip_ids=sorted(state.confirm_drop_clip_ids),
        applied_trims=validated_trims,
        auto_applied_actions=list(auto_applied_actions),
        applied_discard_ranges=_applied_discard_ranges_payload(
            state,
            auto_applied_actions,
        ),
        review_patch_path=str(state.review_patch_path or ""),
        revision_origin=str(state.revision_origin or ""),
        long_silent_gaps=long_gaps,
        offset_status=(
            "hard"
            if cut_mode == "hard"
            else f"applied={stats.applied_offsets_count};"
            f"skipped={stats.skipped_offsets_count}"
        ),
    )
    risky_cuts = reports.audit_risky_cuts(
        plan,
        rms,
        clips=graph.clips,
    )
    residual = _detect_residual_repetitions(
        [word for word in word_nodes if not word.dropped],
        graph.clips,
    )
    destructive = _destructive_drop_warnings(
        graph,
        word_nodes,
        effective_manual_drop_ids,
        state.confirm_drop_clip_ids,
    )
    broken = _broken_continuity_warnings(
        graph,
        word_nodes,
        effective_manual_drop_ids,
    )
    plan = plan.model_copy(
        update={
            "residual_repetitions": residual,
            "repetition_gate_passed": not residual,
            "destructive_drop_warnings": destructive,
            "broken_continuity_warnings": broken,
            "review_flags": _dedupe_review_flags(
                [
                    *_review_flags(graph, word_nodes),
                    *(
                        _review_flag_from_guard_note(note)
                        for note in [*retake_guard_notes, *state.guard_notes]
                    ),
                ]
            ),
            "risky_cuts": risky_cuts,
        }
    )
    updated_graph = graph.model_copy(
        update={
            "words": word_nodes,
        }
    )
    return plan, updated_graph


def _destructive_warning_signature(
    plan: CutPlan,
) -> set[tuple[int, str, str]]:
    return {
        (
            int(warning.clip_id),
            str(warning.text),
            str(warning.note),
        )
        for warning in plan.destructive_drop_warnings
    }


def _auto_action_word_ids(
    residual: ResidualRepetition,
    word_nodes: Sequence[WordNode],
) -> list[int]:
    action = residual.suggested_action or {}
    if action.get("safe") is False:
        return []
    candidate_ids: list[int] = []
    for key in ("word_ids", "drop_word_ids"):
        raw = action.get(key)
        if isinstance(raw, (list, tuple)):
            for item in raw:
                if isinstance(item, int) and not isinstance(item, bool):
                    candidate_ids.append(item)
    if not candidate_ids:
        clip_ids: set[int] = set()
        for key in ("drop_clip_ids", "clip_ids"):
            raw = action.get(key)
            if isinstance(raw, (list, tuple)):
                clip_ids.update(
                    item
                    for item in raw
                    if isinstance(item, int) and not isinstance(item, bool)
                )
        raw_clip = action.get("clip_id")
        if isinstance(raw_clip, int) and not isinstance(raw_clip, bool):
            if action.get("action") in {
                "drop_clip",
                "drop_clip_ids",
            } or residual.kind in {"aborted_clip", "containment_retake"}:
                clip_ids.add(raw_clip)
        if clip_ids:
            candidate_ids.extend(
                word.word_id
                for word in word_nodes
                if word.clip_id in clip_ids
            )
    if not candidate_ids:
        for raw_ref in residual.word_refs:
            if not isinstance(raw_ref, Mapping):
                continue
            word_id = raw_ref.get("word_id")
            if isinstance(word_id, int) and not isinstance(word_id, bool):
                candidate_ids.append(word_id)
    return list(dict.fromkeys(candidate_ids))


def _auto_action_ranges(
    residual: ResidualRepetition,
    media_samples: int,
) -> list[tuple[int, int, str]]:
    action = residual.suggested_action or {}
    if action.get("safe") is False:
        return []
    action_name = str(action.get("action") or "")
    if action_name not in {
        "discard_range",
        "discard_ranges",
        "trim_dead_silence",
        "trim_dead_silence_range",
    } and not any(
        key in action
        for key in (
            "source_start_sample",
            "source_end_sample",
            "start_sample",
            "end_sample",
            "start_sec",
            "end_sec",
            "discard_ranges",
        )
    ):
        return []
    raw_items: list[object]
    if isinstance(action.get("discard_ranges"), (list, tuple)):
        raw_items = list(action["discard_ranges"])  # type: ignore[arg-type]
    else:
        raw_items = [action]
    reason_default = str(action.get("reason") or residual.kind)
    ranges: list[tuple[int, int, str]] = []
    for raw in raw_items:
        if not isinstance(raw, Mapping):
            continue
        start: int | None = None
        end: int | None = None
        raw_start = raw.get("source_start_sample", raw.get("start_sample"))
        raw_end = raw.get("source_end_sample", raw.get("end_sample"))
        if (
            isinstance(raw_start, int)
            and not isinstance(raw_start, bool)
            and isinstance(raw_end, int)
            and not isinstance(raw_end, bool)
            and raw_end > raw_start >= 0
        ):
            start, end = raw_start, raw_end
        else:
            start_sec = raw.get("source_start_sec", raw.get("start_sec"))
            end_sec = raw.get("source_end_sec", raw.get("end_sec"))
            if (
                isinstance(start_sec, (int, float))
                and not isinstance(start_sec, bool)
                and isinstance(end_sec, (int, float))
                and not isinstance(end_sec, bool)
                and float(end_sec) > float(start_sec) >= 0.0
            ):
                start = int(round(float(start_sec) * SAMPLE_RATE))
                end = int(round(float(end_sec) * SAMPLE_RATE))
        if start is None or end is None:
            continue
        start = max(0, min(start, media_samples))
        end = max(0, min(end, media_samples))
        if end <= start:
            continue
        reason = str(raw.get("reason") or reason_default)
        ranges.append((start, end, reason))
    return ranges


def _auto_dropped_words_evaluation(
    candidate_word_ids: Sequence[int],
    current_words: Sequence[WordNode],
    *,
    glossary_tokens: set[str],
    media_samples: int,
    bypass_clip_ids: Sequence[int] = (),
) -> tuple[bool, dict[str, object] | None]:
    candidate_ids = set(candidate_word_ids)
    candidate_words = [
        word for word in current_words if word.word_id in candidate_ids
    ]
    if not candidate_words:
        return True, None
    del media_samples
    candidate_tokens = [
        token
        for word in candidate_words
        for token in _word_text_tokens(word)
        if token
    ]
    unique_tokens = {
        token
        for token in candidate_tokens
        if len(token) >= 2
        and token not in HOTWORD_ECHO_STOPWORDS
        and token not in _RHETORICAL_INTENSIFIERS
        and token not in _VOCAL_NOISE_TOKENS
    }
    glossary_in_candidate = {
        token for token in candidate_tokens if token in glossary_tokens
    }
    sensitive = unique_tokens | glossary_in_candidate
    if not sensitive:
        return True, None
    start_sample = min(word.acoustic_start_sample for word in candidate_words)
    end_sample = max(word.acoustic_end_sample for word in candidate_words)
    window_samples = int(
        round(CONTENT_PROTECTION_WINDOW_SEC * SAMPLE_RATE)
    )
    kept_tokens = {
        token
        for word in current_words
        if not word.dropped
        and word.word_id not in candidate_ids
        and word.acoustic_end_sample >= start_sample - window_samples
        and word.acoustic_start_sample <= end_sample + window_samples
        for token in _word_text_tokens(word)
    }
    missing_glossary = {
        token for token in glossary_in_candidate if token not in kept_tokens
    }
    candidate_proxy = {
        "clip_id": "__auto_words_candidate__",
        "kind": "speech",
        "text": " ".join(word.text for word in candidate_words),
        "start_sample": int(start_sample),
        "end_sample": int(max(start_sample + 1, end_sample)),
        "words": [
            {
                "text": word.text,
                "start_sample": word.acoustic_start_sample,
                "end_sample": word.acoustic_end_sample,
            }
            for word in candidate_words
        ],
    }
    kept_proxies = [
        {
            "clip_id": f"__kept_word_{word.word_id}__",
            "kind": "speech",
            "text": word.text,
            "start_sample": word.acoustic_start_sample,
            "end_sample": word.acoustic_end_sample,
            "words": [
                {
                    "text": word.text,
                    "start_sample": word.acoustic_start_sample,
                    "end_sample": word.acoustic_end_sample,
                }
            ],
        }
        for word in current_words
        if not word.dropped
        and word.word_id not in candidate_ids
        and word.acoustic_end_sample >= start_sample - window_samples
        and word.acoustic_start_sample <= end_sample + window_samples
    ]
    candidate_clip_ids = {word.clip_id for word in candidate_words}
    effective_bypass = list(bypass_clip_ids)
    if candidate_clip_ids & set(bypass_clip_ids):
        effective_bypass.append(str(candidate_proxy["clip_id"]))
    recall_result = guard_unique_word_recall(
        kept_proxies,
        [candidate_proxy],
        bypass_clip_ids=effective_bypass,
    )
    blocked = bool(recall_result.reverted_clips) or bool(missing_glossary)
    if not blocked:
        return True, None
    clip_id = candidate_words[0].clip_id
    start_sec = round(max(0, start_sample) / SAMPLE_RATE, 6)
    end_sec = round(max(start_sample + 1, end_sample) / SAMPLE_RATE, 6)
    reason = (
        "glossário sem cobertura na fala mantida"
        if missing_glossary and not recall_result.reverted_clips
        else "cobertura de tokens substantivos < 80%"
    )
    note: dict[str, object] = {
        "kind": "unique_word_recall_guard",
        "clip_ids": [clip_id],
        "source_start_sec": start_sec,
        "source_end_sec": max(start_sec + 1e-6, end_sec),
        "snippet": " ".join(word.text for word in candidate_words).strip()[:240],
        "note": (
            "descarte automático revertido para keep pelo guard de "
            f"palavras únicas ({reason})"
        ),
    }
    return False, note


def _auto_dropped_words_safe(
    candidate_word_ids: Sequence[int],
    current_words: Sequence[WordNode],
    *,
    glossary_tokens: set[str],
    media_samples: int,
    bypass_clip_ids: Sequence[int] = (),
) -> bool:
    safe, _note = _auto_dropped_words_evaluation(
        candidate_word_ids,
        current_words,
        glossary_tokens=glossary_tokens,
        media_samples=media_samples,
        bypass_clip_ids=bypass_clip_ids,
    )
    return safe


def _remediation_field(source: object, name: str, default: object = None) -> object:
    if isinstance(source, Mapping):
        return source.get(name, default)
    return getattr(source, name, default)


def _remediation_int_values(raw: object) -> list[int]:
    if isinstance(raw, int) and not isinstance(raw, bool):
        return [raw]
    if not isinstance(raw, (list, tuple)):
        return []
    values: list[int] = []
    for item in raw:
        if isinstance(item, int) and not isinstance(item, bool):
            values.append(item)
    return values


def _remediation_word_sources(
    source: object,
) -> tuple[list[WordNode], list[AtomicClip], int]:
    duration_samples = 0
    if isinstance(source, WordGraph):
        return (
            [word.model_copy(deep=True) for word in source.words],
            [clip.model_copy(deep=True) for clip in source.clips],
            int(source.duration_samples),
        )
    if isinstance(source, Mapping):
        nested = source.get("word_graph")
        if nested is not None and nested is not source:
            return _remediation_word_sources(nested)
        raw_words = source.get("words")
        raw_clips = source.get("clips")
        raw_duration = source.get("duration_samples")
        if isinstance(raw_duration, int) and not isinstance(raw_duration, bool):
            duration_samples = max(0, raw_duration)
    elif isinstance(source, (list, tuple, Sequence)) and not isinstance(
        source, (str, bytes)
    ):
        raw_words = [item for item in source if isinstance(item, WordNode)]
        raw_clips = [item for item in source if isinstance(item, AtomicClip)]
        if not raw_words and not raw_clips:
            raw_words = list(source)
    else:
        raw_words, raw_clips = None, None
    parsed_words: list[WordNode] = []
    if isinstance(raw_words, (list, tuple)):
        for item in raw_words:
            if isinstance(item, WordNode):
                parsed_words.append(item.model_copy(deep=True))
            elif isinstance(item, Mapping):
                try:
                    parsed_words.append(WordNode.model_validate(item))
                except (TypeError, ValueError):
                    continue
    parsed_clips: list[AtomicClip] = []
    if isinstance(raw_clips, (list, tuple)):
        for item in raw_clips:
            if isinstance(item, AtomicClip):
                parsed_clips.append(item.model_copy(deep=True))
            elif isinstance(item, Mapping):
                try:
                    parsed_clips.append(AtomicClip.model_validate(item))
                except (TypeError, ValueError):
                    continue
    if not parsed_words and parsed_clips:
        generated_id = 0
        for clip in parsed_clips:
            for index, word in enumerate(clip.words):
                parsed_words.append(
                    WordNode(
                        word_id=generated_id,
                        clip_id=clip.clip_id,
                        index_in_clip=index,
                        text=word.text,
                        norm_text="".join(_tokens(word.text)),
                        phonetic_start_sample=word.start_sample,
                        phonetic_end_sample=word.end_sample,
                        acoustic_start_sample=word.start_sample,
                        acoustic_end_sample=word.end_sample,
                    )
                )
                generated_id += 1
    return parsed_words, parsed_clips, duration_samples


def _remediation_media_samples(
    plan: object,
    words: Sequence[WordNode],
    clips: Sequence[AtomicClip],
    duration_samples: int,
) -> int:
    media = _remediation_field(plan, "media")
    raw_duration = _remediation_field(media, "duration_sec")
    if isinstance(raw_duration, (int, float)) and not isinstance(raw_duration, bool):
        if float(raw_duration) > 0.0:
            return int(round(float(raw_duration) * SAMPLE_RATE))
    media_samples = _remediation_field(media, "duration_samples")
    if isinstance(media_samples, int) and not isinstance(media_samples, bool):
        if media_samples > 0:
            return media_samples
    if duration_samples > 0:
        return duration_samples
    word_end = max((word.acoustic_end_sample for word in words), default=0)
    clip_end = max((clip.end_sample for clip in clips), default=0)
    return max(word_end, clip_end, 1)


def _remediation_edit_to_source_sec(plan: object, edit_sec: float) -> float:
    target = max(0.0, float(edit_sec))
    segments = _remediation_field(plan, "segments", ())
    if isinstance(segments, (list, tuple)):
        for segment in segments:
            timeline_in = float(
                int(_remediation_field(segment, "audio_timeline_in_sample", 0) or 0)
            ) / SAMPLE_RATE
            timeline_out = float(
                int(_remediation_field(segment, "audio_timeline_out_sample", 0) or 0)
            ) / SAMPLE_RATE
            if timeline_out <= timeline_in:
                continue
            if timeline_in - 1e-6 <= target <= timeline_out + 1e-6:
                local = max(0.0, min(target - timeline_in, timeline_out - timeline_in))
                source_in = float(
                    int(_remediation_field(segment, "audio_source_in_sample", 0) or 0)
                ) / SAMPLE_RATE
                return source_in + local
    return target


def _remediation_parse_range(
    raw: object,
    *,
    plan: object,
    media_samples: int,
) -> tuple[int, int, str]:
    if raw is None:
        return 0, 0, "no_range"
    if isinstance(raw, str) and raw.casefold() in {"none", "null"}:
        return 0, 0, "no_range"
    start_sample: int | None = None
    end_sample: int | None = None
    if isinstance(raw, Mapping):
        raw_start = raw.get("source_start_sample", raw.get("start_sample"))
        raw_end = raw.get("source_end_sample", raw.get("end_sample"))
        if (
            isinstance(raw_start, int)
            and not isinstance(raw_start, bool)
            and isinstance(raw_end, int)
            and not isinstance(raw_end, bool)
        ):
            start_sample, end_sample = raw_start, raw_end
        else:
            raw_start = raw.get(
                "source_start_sec",
                raw.get("start_sec", raw.get("start")),
            )
            raw_end = raw.get(
                "source_end_sec",
                raw.get("end_sec", raw.get("end")),
            )
            if (
                isinstance(raw_start, (int, float))
                and not isinstance(raw_start, bool)
                and isinstance(raw_end, (int, float))
                and not isinstance(raw_end, bool)
            ):
                start_sample = int(round(float(raw_start) * SAMPLE_RATE))
                end_sample = int(round(float(raw_end) * SAMPLE_RATE))
    elif isinstance(raw, (list, tuple)) and len(raw) == 2:
        raw_start, raw_end = raw
        if (
            isinstance(raw_start, (int, float))
            and not isinstance(raw_start, bool)
            and isinstance(raw_end, (int, float))
            and not isinstance(raw_end, bool)
        ):
            start_sample = int(round(float(raw_start) * SAMPLE_RATE))
            end_sample = int(round(float(raw_end) * SAMPLE_RATE))
    if start_sample is None or end_sample is None:
        return 0, 0, "invalid_range"
    if end_sample <= start_sample:
        return start_sample, end_sample, "discard_range_inverted"
    if start_sample < 0 or end_sample > media_samples + 1:
        return start_sample, end_sample, "discard_range_out_of_bounds"
    if start_sample < 0:
        return start_sample, end_sample, "discard_range_out_of_bounds"
    return start_sample, end_sample, ""


def _remediation_edit_range(
    item: Mapping[str, object],
    plan: object,
    media_samples: int,
) -> tuple[int, int, str]:
    raw = item.get("discard_range_suggestion")
    if raw is not None:
        return _remediation_parse_range(
            raw, plan=plan, media_samples=media_samples
        )
    for keys in (
        ("source_start_sample", "source_end_sample"),
        ("source_start_sec", "source_end_sec"),
    ):
        raw_start = item.get(keys[0])
        raw_end = item.get(keys[1])
        if raw_start is not None or raw_end is not None:
            parsed = _remediation_parse_range(
                {keys[0]: raw_start, keys[1]: raw_end},
                plan=plan,
                media_samples=media_samples,
            )
            if parsed[0] or parsed[1]:
                return parsed
    edit_start = item.get("edited_start_sec", item.get("start_sec"))
    edit_end = item.get("edited_end_sec", item.get("end_sec"))
    duration = item.get("duration_sec")
    if isinstance(edit_start, (int, float)) and not isinstance(edit_start, bool):
        low = float(edit_start)
        if isinstance(edit_end, (int, float)) and not isinstance(edit_end, bool):
            high = float(edit_end)
        elif isinstance(duration, (int, float)) and not isinstance(duration, bool):
            high = low + float(duration)
        else:
            high = low
        if high <= low:
            edit_sec = item.get("edit_sec")
            if isinstance(edit_sec, (int, float)) and not isinstance(edit_sec, bool):
                low = float(edit_sec)
            high = low + max(0.02, float(duration or 0.02))
        src_start = _remediation_edit_to_source_sec(plan, low)
        src_end = _remediation_edit_to_source_sec(plan, high)
        parsed = _remediation_parse_range(
            [src_start, max(src_end, src_start + 0.02)],
            plan=plan,
            media_samples=media_samples,
        )
        return parsed
    return 0, 0, "no_range"


def _remediation_clip_words(
    words: Sequence[WordNode],
) -> dict[int, list[WordNode]]:
    grouped: dict[int, list[WordNode]] = {}
    for word in words:
        grouped.setdefault(word.clip_id, []).append(word)
    for values in grouped.values():
        values.sort(key=lambda item: (item.index_in_clip, item.word_id))
    return grouped


def _remediation_trim_entries(
    action: Mapping[str, object],
    item: Mapping[str, object],
) -> list[Mapping[str, object]]:
    entries: list[Mapping[str, object]] = []
    for key in ("trim_clips", "add_trim_clips"):
        raw = action.get(key)
        if isinstance(raw, Mapping):
            entries.append(raw)
        elif isinstance(raw, (list, tuple)):
            entries.extend(part for part in raw if isinstance(part, Mapping))
    trim_clip = action.get("trim_clip")
    if isinstance(trim_clip, Mapping):
        entries.append(trim_clip)
    if any(
        key in action
        for key in (
            "trim_start_at_word_index",
            "trim_end_before_word_index",
            "excise_ranges",
        )
    ) and "clip_id" in action:
        entries.append(action)
    if not entries:
        for key in ("trim_clips", "add_trim_clips"):
            raw = item.get(key)
            if isinstance(raw, Mapping):
                entries.append(raw)
            elif isinstance(raw, (list, tuple)):
                entries.extend(part for part in raw if isinstance(part, Mapping))
        if any(
            key in item
            for key in (
                "trim_start_at_word_index",
                "trim_end_before_word_index",
                "excise_ranges",
            )
        ) and "clip_id" in item:
            entries.append(item)
    return entries


def _remediation_normalize_trim(
    raw: Mapping[str, object],
    clip_words: dict[int, list[WordNode]],
    segment_to_clips: Mapping[str, list[int]],
) -> tuple[dict[str, object] | None, str]:
    raw_clip_id = raw.get("clip_id")
    clip_id = (
        raw_clip_id
        if isinstance(raw_clip_id, int) and not isinstance(raw_clip_id, bool)
        else None
    )
    if clip_id is None and isinstance(raw_clip_id, str):
        mapped = segment_to_clips.get(raw_clip_id)
        if mapped and len(mapped) == 1:
            clip_id = mapped[0]
    if clip_id is None or clip_id not in clip_words:
        return None, "clip_not_found"
    words = clip_words[clip_id]
    count = len(words)
    if count == 0:
        return None, "clip_has_no_words"
    start_raw = raw.get("trim_start_at_word_index")
    end_raw = raw.get("trim_end_before_word_index")
    normalized: dict[str, object] = {"clip_id": clip_id}
    start_index: int | None = None
    end_index: int | None = None
    if start_raw is not None:
        if (
            isinstance(start_raw, bool)
            or not isinstance(start_raw, int)
            or start_raw < 0
            or start_raw >= count
        ):
            return None, "trim_index_out_of_range"
        expected_start = raw.get("expected_start_word")
        if (
            isinstance(expected_start, str)
            and expected_start
            and not _word_matches_expected(words[start_raw], expected_start)
        ):
            return None, "trim_word_mismatch"
        start_index = start_raw
        normalized["trim_start_at_word_index"] = start_raw
        normalized["expected_start_word"] = words[start_raw].text
    if end_raw is not None:
        if (
            isinstance(end_raw, bool)
            or not isinstance(end_raw, int)
            or end_raw < 0
            or end_raw > count
        ):
            return None, "trim_index_out_of_range"
        expected_end = raw.get("expected_end_before_word")
        if end_raw < count:
            if (
                isinstance(expected_end, str)
                and expected_end
                and not _word_matches_expected(words[end_raw], expected_end)
            ):
                return None, "trim_word_mismatch"
            end_index = end_raw
            normalized["trim_end_before_word_index"] = end_raw
            normalized["expected_end_before_word"] = words[end_raw].text
        else:
            if isinstance(expected_end, str) and expected_end:
                return None, "trim_word_mismatch"
            return None, "trim_index_out_of_range"
    if (
        start_index is not None
        and end_index is not None
        and start_index >= end_index
    ):
        return None, "trim_bounds_conflict"
    raw_excisions = raw.get("excise_ranges")
    if isinstance(raw_excisions, list) and raw_excisions:
        exclusions: list[dict[str, object]] = []
        for raw_excision in raw_excisions:
            if not isinstance(raw_excision, Mapping):
                return None, "trim_index_out_of_range"
            start = raw_excision.get("start_word_index")
            end = raw_excision.get("end_before_word_index")
            if (
                isinstance(start, bool)
                or isinstance(end, bool)
                or not isinstance(start, int)
                or not isinstance(end, int)
                or start < 0
                or end > count
                or start >= end
            ):
                return None, "trim_index_out_of_range"
            if start == 0 and end == count:
                return None, "excision_removes_clip"
            expected_start = raw_excision.get("expected_start_word")
            if (
                isinstance(expected_start, str)
                and expected_start
                and not _word_matches_expected(words[start], expected_start)
            ):
                return None, "trim_word_mismatch"
            expected_end = raw_excision.get("expected_end_before_word")
            if end < count:
                if (
                    isinstance(expected_end, str)
                    and expected_end
                    and not _word_matches_expected(words[end], expected_end)
                ):
                    return None, "trim_word_mismatch"
            elif isinstance(expected_end, str) and expected_end:
                return None, "trim_word_mismatch"
            item: dict[str, object] = {
                "start_word_index": start,
                "end_before_word_index": end,
                "expected_start_word": words[start].text,
                "force": bool(raw_excision.get("force", True)),
            }
            if end < count:
                item["expected_end_before_word"] = words[end].text
            exclusions.append(item)
        exclusions.sort(
            key=lambda item: (
                int(item["start_word_index"]),  # type: ignore[arg-type]
                int(item["end_before_word_index"]),  # type: ignore[arg-type]
            )
        )
        for left, right in zip(exclusions, exclusions[1:], strict=False):
            if int(right["start_word_index"]) < int(  # type: ignore[arg-type]
                left["end_before_word_index"]  # type: ignore[arg-type]
            ):
                return None, "overlapping_excisions"
        normalized["excise_ranges"] = exclusions
    if not any(
        key in normalized
        for key in (
            "trim_start_at_word_index",
            "trim_end_before_word_index",
            "excise_ranges",
        )
    ):
        return None, "no_action"
    if "force" in raw:
        normalized["force"] = bool(raw.get("force"))
    return normalized, ""


def _remediation_segment_clip_map(
    plan: object,
    clips: Sequence[AtomicClip],
    words: Sequence[WordNode],
) -> dict[str, list[int]]:
    known_clip_ids = {clip.clip_id for clip in clips}
    if not known_clip_ids:
        known_clip_ids = {word.clip_id for word in words}
    mapping: dict[str, list[int]] = {}
    segments = _remediation_field(plan, "segments", ())
    if isinstance(segments, (list, tuple)):
        for segment in segments:
            segment_id = str(_remediation_field(segment, "clip_id", "") or "")
            if not segment_id:
                continue
            src_in = _remediation_field(segment, "audio_source_in_sample")
            src_out = _remediation_field(segment, "audio_source_out_sample")
            if not isinstance(src_in, int) or isinstance(src_in, bool):
                continue
            if not isinstance(src_out, int) or isinstance(src_out, bool):
                continue
            mapping[segment_id] = sorted(
                clip.clip_id
                for clip in clips
                if clip.clip_id in known_clip_ids
                and clip.start_sample < src_out
                and clip.end_sample > src_in
            )
    return mapping


def _remediation_clip_ids_for_refs(
    raw_ids: Sequence[object],
    *,
    known_clip_ids: set[int],
    segment_to_clips: Mapping[str, list[int]],
) -> list[int]:
    result: list[int] = []
    for raw in raw_ids:
        if isinstance(raw, int) and not isinstance(raw, bool):
            if raw in known_clip_ids:
                result.append(raw)
            continue
        if isinstance(raw, str):
            text = raw.strip()
            if text in segment_to_clips:
                result.extend(segment_to_clips[text])
            elif text.isdigit() and int(text) in known_clip_ids:
                result.append(int(text))
    return list(dict.fromkeys(result))


def _remediation_ranges_from_action(
    action: Mapping[str, object],
    *,
    plan: object,
    media_samples: int,
) -> list[tuple[int, int, str, str]]:
    entries: list[object] = []
    for key in ("discard_ranges", "ranges"):
        raw = action.get(key)
        if isinstance(raw, Mapping):
            entries.append(raw)
        elif isinstance(raw, (list, tuple)):
            entries.extend(raw)
    for key in ("discard_range", "range", "discard_range_suggestion"):
        raw = action.get(key)
        if raw is not None:
            entries.append(raw)
    if any(
        key in action
        for key in (
            "source_start_sample",
            "source_end_sample",
            "source_start_sec",
            "source_end_sec",
        )
    ):
        entries.append(action)
    result: list[tuple[int, int, str, str]] = []
    for raw in entries:
        start, end, reason = _remediation_parse_range(
            raw, plan=plan, media_samples=media_samples
        )
        if reason:
            result.append((start, end, reason, "invalid_range"))
            continue
        range_reason = "verify_heard_repetition"
        if isinstance(raw, Mapping):
            candidate = raw.get("reason")
            if isinstance(candidate, str) and candidate:
                range_reason = candidate
        result.append((start, end, "", range_reason))
    return result


def _remediation_phrase_word_ids(
    phrase: str,
    words: Sequence[WordNode],
    *,
    preferred_text: str = "",
) -> list[int]:
    phrase_tokens = _tokens(phrase)
    if not phrase_tokens:
        return []
    del preferred_text
    kept = sorted(
        (word for word in words if not word.dropped),
        key=lambda item: (item.acoustic_start_sample, item.word_id),
    )
    word_tokens = [_word_token(word) for word in kept]
    span = len(phrase_tokens)
    matches: list[list[WordNode]] = []
    for index in range(0, len(kept) - span + 1):
        if word_tokens[index : index + span] == phrase_tokens:
            matches.append(kept[index : index + span])
    if not matches:
        return []
    selected = matches[0]
    return [word.word_id for word in selected]


def _remediation_dead_range(
    item: Mapping[str, object],
    *,
    plan: object,
    media_samples: int,
    words: Sequence[WordNode],
) -> tuple[int, int, str]:
    raw = item.get("discard_range_suggestion")
    if raw is not None:
        parsed = _remediation_parse_range(
            raw, plan=plan, media_samples=media_samples
        )
    else:
        parsed = _remediation_edit_range(item, plan, media_samples)
    start, end, error = parsed
    if error:
        return start, end, error
    spacing = _remediation_field(plan, "spacing")
    edge_guard_ms = _remediation_field(spacing, "edge_guard_ms", 15)
    if not isinstance(edge_guard_ms, int) or isinstance(edge_guard_ms, bool):
        edge_guard_ms = 15
    guard = int(
        round(
            max(
                edge_guard_ms,
                SOURCE_WORD_GUARD_MS,
                AUTO_DEAD_SILENCE_MARGIN_MS,
            )
            * SAMPLE_RATE
            / 1000.0
        )
    )
    protected: list[tuple[int, int]] = []
    for word in words:
        if word.dropped:
            continue
        protect_start = word.acoustic_start_sample - guard
        protect_end = word.acoustic_end_sample + guard
        if protect_end <= start or protect_start >= end:
            continue
        clipped_start = max(start, protect_start)
        clipped_end = min(end, protect_end)
        if clipped_end > clipped_start:
            protected.append((clipped_start, clipped_end))
    if not protected:
        return start, end, ""
    protected.sort()
    merged: list[tuple[int, int]] = []
    for item_start, item_end in protected:
        if not merged or item_start > merged[-1][1]:
            merged.append((item_start, item_end))
            continue
        merged[-1] = (merged[-1][0], max(merged[-1][1], item_end))
    gaps: list[tuple[int, int]] = [(start, end)]
    for cut_start, cut_end in merged:
        updated: list[tuple[int, int]] = []
        for gap_start, gap_end in gaps:
            if cut_end <= gap_start or cut_start >= gap_end:
                updated.append((gap_start, gap_end))
                continue
            if gap_start < cut_start:
                updated.append((gap_start, cut_start))
            if cut_end < gap_end:
                updated.append((cut_end, gap_end))
        gaps = updated
    gaps = [piece for piece in gaps if piece[1] > piece[0]]
    if not gaps:
        return start, end, "dead_silence_no_safe_room"
    center = (start + end) / 2.0
    best = max(
        gaps,
        key=lambda piece: (
            piece[1] - piece[0],
            -abs((piece[0] + piece[1]) / 2.0 - center),
        ),
    )
    if best[1] - best[0] < 2:
        return start, end, "dead_silence_no_safe_room"
    return best[0], best[1], ""


def _is_remediation_rhetorical(item: Mapping[str, object]) -> bool:
    if item.get("autocorrection") is True:
        return False
    for key in (
        "rhetorical",
        "rhetorical_emphasis",
        "is_rhetorical",
        "emphasis_confirmed",
    ):
        if item.get(key) is True:
            return True
    for key in ("reason", "note"):
        text = str(item.get(key) or "").casefold()
        if any(
            marker in text
            for marker in (
                "rhetorical",
                "retorical",
                "ênfase retórica",
                "enfase retorica",
            )
        ):
            return True
    return False


def build_verify_remediation_patch(
    plan: object,
    verify_report: object,
    graph_or_words: object,
) -> dict[str, object]:
    """Deterministic post-verify remediation patch for vf_decup.

    Accepts a ``CutPlan``/plan mapping, a ``VerifySummary``/report mapping and a
    ``WordGraph``/word list/clip list.  Produces a merge-safe patch with
    word-atomic drops, clip drops, trims, source-aware discard ranges, explicit
    bypass ids and granular skip warnings.  Never drops every kept unit silently
    (``empty_plan_prevented``).
    """
    words, clips, duration_samples = _remediation_word_sources(graph_or_words)
    media_samples = _remediation_media_samples(
        plan, words, clips, duration_samples
    )
    words_by_id = {word.word_id: word for word in words}
    clip_words = _remediation_clip_words(words)
    known_clip_ids = {clip.clip_id for clip in clips} or set(clip_words)
    segment_to_clips = _remediation_segment_clip_map(plan, clips, words)
    existing_dropped_words = set(
        _remediation_int_values(_remediation_field(plan, "dropped_word_ids", ()))
    )
    existing_dropped_clips = set(
        _remediation_int_values(_remediation_field(plan, "dropped_clip_ids", ()))
    )
    existing_dropped_clips.update(
        clip_id
        for clip_id, nodes in clip_words.items()
        if nodes and all(
            word.word_id in existing_dropped_words for word in nodes
        )
    )
    confirmed_keep = set(
        _remediation_int_values(
            _remediation_field(plan, "confirmed_keep_clip_ids", ())
        )
    )
    confirm_verify_values = list(
        _remediation_field(plan, "confirm_verify_clip_ids", ()) or ()
    )

    add_words: list[int] = []
    add_clips: list[int] = []
    add_trims: list[dict[str, object]] = []
    discard_ranges: list[dict[str, object]] = []
    bypass_clip_ids: set[int] = set()
    warnings: list[str] = []
    skipped_items: list[dict[str, object]] = []
    range_keys: set[tuple[int, int]] = set()
    trim_signatures: set[str] = set()
    state_bypass = set(
        _remediation_int_values(
            _remediation_field(plan, "bypass_clip_ids", ())
        )
    )
    bypass_clip_ids.update(state_bypass)

    def _add_unique(target: list, value: object) -> None:
        if value not in target:
            target.append(value)

    def _skip(clip_key: object, reason: str, item: Mapping[str, object] | None = None) -> None:
        key_text = str(clip_key if clip_key is not None else "unknown")
        warning = f"remediation_item_skipped:{key_text}:{reason}"
        _add_unique(warnings, warning)
        skipped_items.append(
            {
                "clip_id": clip_key,
                "reason": reason,
                "warning": warning,
                "item": dict(item) if item is not None else None,
            }
        )

    def _add_range(
        start: int,
        end: int,
        reason: str,
    ) -> bool:
        if end <= start:
            return False
        if (start, end) in range_keys:
            return False
        range_keys.add((start, end))
        discard_ranges.append(
            {
                "start_sample": int(start),
                "end_sample": int(end),
                "start_sec": round(start / SAMPLE_RATE, 6),
                "end_sec": round(end / SAMPLE_RATE, 6),
                "reason": reason,
            }
        )
        return True

    def _mark_word_drop(word_id: int) -> None:
        if word_id not in words_by_id:
            return
        if word_id in existing_dropped_words:
            return
        if words_by_id[word_id].clip_id in confirmed_keep:
            return
        _add_unique(add_words, word_id)
        bypass_clip_ids.add(words_by_id[word_id].clip_id)

    def _mark_clip_drop(clip_id: int) -> None:
        if clip_id not in known_clip_ids:
            return
        if clip_id in existing_dropped_clips or clip_id in confirmed_keep:
            return
        _add_unique(add_clips, clip_id)
        bypass_clip_ids.add(clip_id)

    def _add_trim(trim: Mapping[str, object]) -> None:
        clip_id = trim.get("clip_id")
        if isinstance(clip_id, int) and not isinstance(clip_id, bool):
            bypass_clip_ids.add(clip_id)
        signature = json.dumps(
            dict(trim), ensure_ascii=False, sort_keys=True, default=str
        )
        if signature in trim_signatures:
            return
        trim_signatures.add(signature)
        add_trims.append(dict(trim))

    def _apply_action(
        action: Mapping[str, object],
        item: Mapping[str, object],
        clip_key: object,
    ) -> bool:
        used = False
        for key in ("word_ids", "drop_word_ids", "discard_word_ids"):
            for word_id in _remediation_int_values(action.get(key)):
                if word_id in words_by_id:
                    _mark_word_drop(word_id)
                    used = True
        raw_clip_ids = action.get("drop_clip_ids")
        if raw_clip_ids is None:
            raw_clip_ids = action.get("discard_clip_ids")
        if raw_clip_ids is None and str(action.get("action") or "") in {
            "drop_clip_ids",
            "discard_clip_ids",
            "drop_clips",
            "discard_clips",
        }:
            raw_clip_ids = action.get("clip_ids")
        if isinstance(raw_clip_ids, (list, tuple)):
            for clip_id in _remediation_clip_ids_for_refs(
                list(raw_clip_ids),
                known_clip_ids=known_clip_ids,
                segment_to_clips=segment_to_clips,
            ):
                _mark_clip_drop(clip_id)
                used = True
        for raw_trim in _remediation_trim_entries(action, item):
            trim, reason = _remediation_normalize_trim(
                raw_trim, clip_words, segment_to_clips
            )
            trim_key = raw_trim.get("clip_id", clip_key)
            if trim is None:
                if reason not in {"no_action"}:
                    _skip(trim_key, reason, item)
                continue
            clip_id = trim.get("clip_id")
            if (
                isinstance(clip_id, int)
                and clip_id in confirmed_keep
            ):
                _skip(trim_key, "confirmed_keep_protected", item)
                continue
            _add_trim(trim)
            used = True
        action_ranges = _remediation_ranges_from_action(
            action, plan=plan, media_samples=media_samples
        )
        for start, end, error, reason in action_ranges:
            if error:
                if error not in {"no_range", "invalid_range"}:
                    _skip(clip_key, error, item)
                continue
            if _add_range(start, end, reason):
                used = True
                for word in words:
                    if (
                        not word.dropped
                        and word.acoustic_start_sample < end
                        and word.acoustic_end_sample > start
                    ):
                        bypass_clip_ids.add(word.clip_id)
        return used

    def _fallback_range(item: Mapping[str, object], clip_key: object) -> bool:
        start, end, reason = _remediation_edit_range(
            item, plan, media_samples
        )
        if reason in {"discard_range_inverted", "discard_range_out_of_bounds"}:
            _skip(clip_key, reason, item)
            return False
        if reason:
            return False
        reason_value = str(
            item.get("reason")
            or item.get("kind")
            or "verify_heard_repetition"
        )
        if _add_range(start, end, reason_value):
            for word in words:
                if (
                    not word.dropped
                    and word.acoustic_start_sample < end
                    and word.acoustic_end_sample > start
                ):
                    bypass_clip_ids.add(word.clip_id)
            return True
        return False

    report = verify_report
    if report is None:
        report = _remediation_field(plan, "verify_summary")
    if isinstance(report, (str, Path)):
        try:
            report = json.loads(Path(report).read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            report = {}
    if isinstance(report, Mapping):
        nested = report.get("verify_summary")
        heard_items = report.get("pending_heard_repetitions")
        if not isinstance(heard_items, list):
            heard_items = report.get("heard_repetitions")
        if not isinstance(heard_items, list) and isinstance(nested, Mapping):
            heard_items = nested.get("heard_repetitions")
        dead_items = report.get("dead_silences")
        if not isinstance(dead_items, list) and isinstance(nested, Mapping):
            dead_items = nested.get("dead_silences")
    else:
        heard_items = _remediation_field(report, "heard_repetitions", ())
        dead_items = _remediation_field(report, "dead_silences", ())
    if not isinstance(heard_items, (list, tuple)):
        heard_items = []
    if not isinstance(dead_items, (list, tuple)):
        dead_items = []

    if not words:
        warnings.append("word_graph_empty")
    for raw_item in heard_items:
        if not isinstance(raw_item, Mapping):
            continue
        if raw_item.get("status") == "confirmed":
            continue
        if _is_remediation_rhetorical(raw_item):
            continue
        raw_clip_ids = raw_item.get("clip_ids")
        raw_clip_list = (
            list(raw_clip_ids)
            if isinstance(raw_clip_ids, (list, tuple))
            else []
        )
        clip_key: object = raw_clip_list[0] if raw_clip_list else "heard"
        if (
            raw_item.get("autocorrection") is not True
            and raw_clip_list
            and verify.item_matches_confirmation(
                dict(raw_item), confirm_verify_values
            )
        ):
            continue
        raw_action = raw_item.get("suggested_action")
        action: dict[str, object] = (
            dict(raw_action) if isinstance(raw_action, Mapping) else {}
        )
        if action.get("safe") is False or raw_item.get("safe") is False:
            continue
        action_name = str(action.get("action") or "")
        inspect_only = bool(
            action_name == "inspect_edit_sec"
            or set(action) <= {"inspect_edit_sec", "safe"}
        )
        used = False
        if action and not inspect_only:
            used = _apply_action(action, raw_item, clip_key)
        if not used:
            for key in ("word_ids", "drop_word_ids", "discard_word_ids"):
                for word_id in _remediation_int_values(raw_item.get(key)):
                    if word_id in words_by_id:
                        _mark_word_drop(word_id)
                        used = True
        if not used:
            start, end, error = _remediation_parse_range(
                raw_item.get("discard_range_suggestion"),
                plan=plan,
                media_samples=media_samples,
            )
            if raw_item.get("discard_range_suggestion") is not None:
                if error in {"discard_range_inverted", "discard_range_out_of_bounds"}:
                    _skip(clip_key, error, raw_item)
                    continue
                reason_value = str(
                    raw_item.get("reason")
                    or raw_item.get("kind")
                    or "verify_heard_repetition"
                )
                if not error and _add_range(start, end, reason_value):
                    used = True
                    for word in words:
                        if (
                            not word.dropped
                            and word.acoustic_start_sample < end
                            and word.acoustic_end_sample > start
                        ):
                            bypass_clip_ids.add(word.clip_id)
        if not used:
            used = _fallback_range(raw_item, clip_key)
        if not used:
            phrase = str(raw_item.get("words") or raw_item.get("snippet") or "")
            phrase_ids = _remediation_phrase_word_ids(phrase, words)
            if phrase_ids:
                for word_id in phrase_ids:
                    _mark_word_drop(word_id)
                used = True
        if not used:
            continue

    for raw_item in dead_items:
        if not isinstance(raw_item, Mapping):
            continue
        nearby = _remediation_int_values(raw_item.get("nearby_clip_ids"))
        clip_key = nearby[0] if nearby else raw_item.get("segment_id") or "dead_silence"
        start, end, reason = _remediation_dead_range(
            raw_item,
            plan=plan,
            media_samples=media_samples,
            words=words,
        )
        if reason in {
            "discard_range_inverted",
            "discard_range_out_of_bounds",
            "dead_silence_no_safe_room",
        }:
            _skip(clip_key, reason, raw_item)
            continue
        if reason:
            continue
        _add_range(start, end, "dead_silence")
        for word in words:
            if (
                not word.dropped
                and word.acoustic_start_sample < end
                and word.acoustic_end_sample > start
            ):
                bypass_clip_ids.add(word.clip_id)

    raw_residuals = _remediation_field(plan, "residual_repetitions", ())
    prior_residual_tokens: set[str] = set()
    if isinstance(raw_residuals, (list, tuple)):
        for residual in raw_residuals:
            raw_action = _remediation_field(
                residual, "suggested_action"
            )
            action = (
                dict(raw_action) if isinstance(raw_action, Mapping) else {}
            )
            if action.get("safe") is False:
                continue
            candidate_ids: list[int] = []
            for key in ("word_ids", "drop_word_ids", "discard_word_ids"):
                candidate_ids.extend(
                    _remediation_int_values(action.get(key))
                )
            if candidate_ids and prior_residual_tokens:
                candidate_set = set(candidate_ids)
                candidate_tokens = {
                    _word_token(words_by_id[word_id])
                    for word_id in candidate_set
                    if word_id in words_by_id
                }
                remaining_tokens = {
                    _word_token(word)
                    for word in words
                    if not word.dropped
                    and word.word_id not in existing_dropped_words
                    and word.word_id not in add_words
                    and word.word_id not in candidate_set
                }
                conflicts = {
                    token
                    for token in candidate_tokens & prior_residual_tokens
                    if token and token not in remaining_tokens
                }
                if conflicts:
                    continue
            sentence_ids = _remediation_int_values(
                _remediation_field(residual, "sentence_ids", ())
            )
            clip_key = sentence_ids[0] if sentence_ids else "residual"
            residual_mapping = (
                residual if isinstance(residual, Mapping) else {}
            )
            before_added_words = set(add_words)
            used = (
                _apply_action(action, residual_mapping, clip_key)
                if action
                else False
            )
            for word_id in set(add_words) - before_added_words:
                if word_id in words_by_id:
                    token = _word_token(words_by_id[word_id])
                    if token:
                        prior_residual_tokens.add(token)
            if not used:
                raw_refs = _remediation_field(
                    residual, "word_refs", ()
                )
                if isinstance(raw_refs, (list, tuple)):
                    for raw_ref in raw_refs:
                        if not isinstance(raw_ref, Mapping):
                            continue
                        word_id = raw_ref.get("word_id")
                        if (
                            isinstance(word_id, int)
                            and word_id in words_by_id
                        ):
                            _mark_word_drop(word_id)
                            used = True
            if not used:
                continue

    empty_plan_prevented = False
    kept_word_ids = {
        word.word_id
        for word in words
        if not word.dropped
        and word.word_id not in existing_dropped_words
        and word.clip_id not in existing_dropped_clips
    }
    candidate_drop_words = set(add_words)
    for clip_id in add_clips:
        candidate_drop_words.update(
            word.word_id for word in clip_words.get(clip_id, ())
        )
    for raw_range in discard_ranges:
        start = int(raw_range["start_sample"])
        end = int(raw_range["end_sample"])
        for word in words:
            if (
                word.acoustic_start_sample < end
                and word.acoustic_end_sample > start
            ):
                candidate_drop_words.add(word.word_id)
    for trim in add_trims:
        clip_id = trim.get("clip_id")
        if not isinstance(clip_id, int):
            continue
        nodes = clip_words.get(clip_id, ())
        for word in nodes:
            if word.word_id in existing_dropped_words:
                continue
            pos = next(
                (
                    index
                    for index, candidate in enumerate(nodes)
                    if candidate.word_id == word.word_id
                ),
                None,
            )
            if pos is None:
                continue
            start_index = trim.get("trim_start_at_word_index")
            end_index = trim.get("trim_end_before_word_index")
            dropped = False
            if isinstance(start_index, int) and pos < start_index:
                dropped = True
            if isinstance(end_index, int) and pos >= end_index:
                dropped = True
            for excision in trim.get("excise_ranges", ()) or ():
                if not isinstance(excision, Mapping):
                    continue
                exc_start = excision.get("start_word_index")
                exc_end = excision.get("end_before_word_index")
                if (
                    isinstance(exc_start, int)
                    and isinstance(exc_end, int)
                    and exc_start <= pos < exc_end
                ):
                    dropped = True
            if dropped:
                candidate_drop_words.add(word.word_id)
    if kept_word_ids and not (kept_word_ids - candidate_drop_words):
        complete_clips: list[int] = []
        for clip_id, nodes in clip_words.items():
            kept_nodes = [word for word in nodes if word.word_id in kept_word_ids]
            if not kept_nodes:
                continue
            text = " ".join(word.text for word in kept_nodes).strip()
            if not text.endswith(("...", "…")):
                complete_clips.append(clip_id)
        pool = complete_clips or sorted(clip_words)
        keep_clip = max(
            pool,
            key=lambda clip_id: (
                min(
                    (
                        word.acoustic_start_sample
                        for word in clip_words.get(clip_id, ())
                        if word.word_id in kept_word_ids
                    ),
                    default=-1,
                ),
                clip_id,
            ),
        )
        keep_word_ids = {
            word.word_id
            for word in clip_words.get(keep_clip, ())
            if word.word_id in kept_word_ids
        }
        add_clips = [clip_id for clip_id in add_clips if clip_id != keep_clip]
        if add_words:
            add_words = [
                word_id
                for word_id in add_words
                if word_id not in keep_word_ids
            ]
        if keep_word_ids:
            keep_start = min(
                words_by_id[word_id].acoustic_start_sample
                for word_id in keep_word_ids
            )
            keep_end = max(
                words_by_id[word_id].acoustic_end_sample
                for word_id in keep_word_ids
            )
            discard_ranges = [
                item
                for item in discard_ranges
                if not (
                    int(item["start_sample"]) < keep_end
                    and int(item["end_sample"]) > keep_start
                )
            ]
            add_trims = [
                trim
                for trim in add_trims
                if trim.get("clip_id") != keep_clip
            ]
        empty_plan_prevented = True
        warnings.append("empty_plan_prevented")
        _skip(keep_clip, "empty_plan_prevented")

    has_actions = bool(add_words or add_clips or add_trims or discard_ranges)
    return {
        "update_mode": "merge",
        "add_discard_word_ids": sorted(dict.fromkeys(add_words)),
        "add_discard_clip_ids": sorted(dict.fromkeys(add_clips)),
        "add_confirm_drop_clip_ids": [],
        "confirm_drop_clip_ids": [],
        "add_trim_clips": add_trims,
        "discard_ranges": discard_ranges,
        "bypass_clip_ids": sorted(
            clip_id
            for clip_id in bypass_clip_ids
            if isinstance(clip_id, int) and not isinstance(clip_id, bool)
        ),
        "confirm_verify_clip_ids": [],
        "warnings": warnings,
        "skipped_items": skipped_items,
        "empty_plan_prevented": empty_plan_prevented,
        "has_actions": has_actions,
    }


def _apply_auto_actions(
    *,
    media: MediaInfo,
    graph: WordGraph,
    rms: np.ndarray,
    aggressiveness: str,
    spacing: Any,
    cut_mode: CutMode,
    cut_offset_ms: int,
    handle_check: bool,
    auto_drop_hallucinations: bool,
    auto_drop_retakes: bool,
    state: _PlannerState,
    inspect_long_gaps: bool,
    dry_run: bool,
    glossary_tokens: set[str] | None = None,
    probe_gap: Callable[[str, float, float], tuple[float | None, str]] | None = None,
) -> tuple[CutPlan, WordGraph]:
    applied_actions: list[dict[str, object]] = []
    media_samples = graph.duration_samples or media.duration_samples
    effective_glossary = set(glossary_tokens or set())
    plan, updated_graph = _build_once(
        media=media,
        graph=graph,
        rms=rms,
        aggressiveness=aggressiveness,
        spacing=spacing,
        cut_mode=cut_mode,
        cut_offset_ms=cut_offset_ms,
        handle_check=handle_check,
        auto_drop_hallucinations=auto_drop_hallucinations,
        auto_drop_retakes=auto_drop_retakes,
        state=state,
        inspect_long_gaps=inspect_long_gaps,
        dry_run=dry_run,
        auto_applied_actions=applied_actions,
        glossary_tokens=glossary_tokens,
        probe_gap=probe_gap,
    )
    opening_protected_word_ids = _opening_protected_word_ids(
        graph,
        graph.words,
    )
    for pass_index in range(1, AUTO_APPLY_MAX_PASSES + 1):
        if not plan.residual_repetitions:
            break
        pass_progress = False
        residuals_snapshot = list(plan.residual_repetitions)
        for residual in residuals_snapshot:
            action = residual.suggested_action or {}
            if action.get("safe") is False:
                continue
            action_bypass_ids = {
                value
                for value in (action.get("bypass_clip_ids") or [])
                if isinstance(value, int) and not isinstance(value, bool)
            }
            phrase_retake = bool(
                action.get("remediation_source") == "phrase_repetition"
                and action.get("keep_last_take") is True
            )
            forced_action_bypass_ids = (
                action_bypass_ids if phrase_retake else set()
            )
            blocked_opening_ids = (
                set() if phrase_retake else opening_protected_word_ids
            )
            word_ids = [
                word_id
                for word_id in _auto_action_word_ids(
                    residual, updated_graph.words
                )
                if word_id not in blocked_opening_ids
                and word_id not in state.extra_dropped_word_ids
                and any(
                    word.word_id == word_id and not word.dropped
                    for word in updated_graph.words
                )
            ]
            word_ids = list(dict.fromkeys(word_ids))
            ranges = _auto_action_ranges(residual, media_samples)
            if not word_ids and not ranges:
                continue
            covered_bypass_ids: set[int] = set()
            declared_bypass = bool(
                action.get("bypass_unique_word_recall")
                or action.get("bypass_clip_ids")
            ) or residual.kind in {
                "internal_restart",
                "short_boundary_echo",
                "cross_cut_echo",
                "boundary_overlap",
            }
            if word_ids:
                candidate_set = set(word_ids)
                candidate_words = [
                    word
                    for word in updated_graph.words
                    if word.word_id in candidate_set
                ]
                if declared_bypass and _removed_tokens_covered_by_remaining(
                    candidate_words,
                    updated_graph.words,
                ):
                    covered_bypass_ids.update(
                        int(word.clip_id) for word in candidate_words
                    )
                safe_words, word_note = _auto_dropped_words_evaluation(
                    word_ids,
                    updated_graph.words,
                    glossary_tokens=effective_glossary,
                    media_samples=media_samples,
                    bypass_clip_ids=[
                        *state.bypass_clip_ids,
                        *sorted(forced_action_bypass_ids),
                        *sorted(covered_bypass_ids),
                    ],
                )
                if not safe_words:
                    if word_note is not None:
                        state.guard_notes.append(word_note)
                    continue
            range_word_ids = [
                word.word_id
                for word in updated_graph.words
                if not word.dropped
                and word.word_id not in state.extra_dropped_word_ids
                and word.word_id not in set(word_ids)
                and any(
                    start_sample < word.acoustic_end_sample
                    and end_sample > word.acoustic_start_sample
                    for start_sample, end_sample, _reason in ranges
                )
            ]
            if range_word_ids:
                candidate_set = set(range_word_ids)
                range_candidate_words = [
                    word
                    for word in updated_graph.words
                    if word.word_id in candidate_set
                ]
                if declared_bypass and _removed_tokens_covered_by_remaining(
                    range_candidate_words,
                    updated_graph.words,
                ):
                    covered_bypass_ids.update(
                        int(word.clip_id) for word in range_candidate_words
                    )
                safe_range, range_note = _auto_dropped_words_evaluation(
                    range_word_ids,
                    updated_graph.words,
                    glossary_tokens=effective_glossary,
                    media_samples=media_samples,
                    bypass_clip_ids=[
                        *state.bypass_clip_ids,
                        *sorted(forced_action_bypass_ids),
                        *sorted(covered_bypass_ids),
                    ],
                )
                if not safe_range:
                    if range_note is not None:
                        state.guard_notes.append(range_note)
                    continue
            previous_extra = set(state.extra_dropped_word_ids)
            previous_dead = list(state.dead_silence_ranges)
            previous_discard = list(state.discard_ranges)
            actions_start = len(applied_actions)
            before_warnings = _destructive_warning_signature(plan)
            for word_id in word_ids:
                state.extra_dropped_word_ids.add(word_id)
                entry: dict[str, object] = {
                    "pass": pass_index,
                    "word_id": word_id,
                    "reason": str(
                        action.get("reason", residual.kind)
                    ),
                    "kind": residual.kind,
                }
                if covered_bypass_ids:
                    entry["bypass_clip_ids"] = sorted(covered_bypass_ids)
                applied_actions.append(entry)
            for start_sample, end_sample, reason in ranges:
                discard_range = DiscardRange(
                    start_sample=start_sample,
                    end_sample=end_sample,
                    reason=reason,
                )
                if reason == "dead_silence":
                    state.dead_silence_ranges.append(discard_range)
                    applied_actions.append(
                        {
                            "pass": pass_index,
                            "action": "trim_dead_silence",
                            "reason": reason,
                            "kind": residual.kind,
                            "source_start_sample": start_sample,
                            "source_end_sample": end_sample,
                            "source_start_sec": round(
                                start_sample / SAMPLE_RATE, 6
                            ),
                            "source_end_sec": round(
                                end_sample / SAMPLE_RATE, 6
                            ),
                        }
                    )
                else:
                    state.discard_ranges.append(discard_range)
                    applied_actions.append(
                        {
                            "pass": pass_index,
                            "action": "discard_range",
                            "reason": reason,
                            "kind": residual.kind,
                            "source_start_sample": start_sample,
                            "source_end_sample": end_sample,
                            "source_start_sec": round(
                                start_sample / SAMPLE_RATE, 6
                            ),
                            "source_end_sec": round(
                                end_sample / SAMPLE_RATE, 6
                            ),
                        }
                    )
            try:
                next_plan, next_graph = _build_once(
                    media=media,
                    graph=graph,
                    rms=rms,
                    aggressiveness=aggressiveness,
                    spacing=spacing,
                    cut_mode=cut_mode,
                    cut_offset_ms=cut_offset_ms,
                    handle_check=handle_check,
                    auto_drop_hallucinations=auto_drop_hallucinations,
                    auto_drop_retakes=auto_drop_retakes,
                    state=state,
                    inspect_long_gaps=inspect_long_gaps,
                    dry_run=dry_run,
                    auto_applied_actions=applied_actions,
                    glossary_tokens=glossary_tokens,
                    probe_gap=probe_gap,
                )
            except PlannerError:
                state.extra_dropped_word_ids = previous_extra
                state.dead_silence_ranges = previous_dead
                state.discard_ranges = previous_discard
                del applied_actions[actions_start:]
                continue
            after_warnings = _destructive_warning_signature(next_plan)
            if after_warnings - before_warnings:
                state.extra_dropped_word_ids = previous_extra
                state.dead_silence_ranges = previous_dead
                state.discard_ranges = previous_discard
                del applied_actions[actions_start:]
                continue
            plan, updated_graph = next_plan, next_graph
            pass_progress = True
        if not pass_progress:
            break
    clamped_word_ids = sorted(
        original.word_id
        for original, current in zip(
            graph.words, updated_graph.words, strict=False
        )
        if current.acoustic_end_sample < original.acoustic_end_sample
    )
    if clamped_word_ids:
        applied_actions.insert(
            0,
            {
                "pass": 0,
                "action": "clamp_stretched_word_bounds",
                "word_ids": clamped_word_ids,
            },
        )
    dead_tail_word_ids = sorted(
        word.word_id
        for word in graph.words
        if trim_dead_tail_bounds(
            word.acoustic_start_sample,
            word.acoustic_end_sample,
            rms,
            media_samples=media_samples,
        )[2]
        > 0
    )
    if dead_tail_word_ids:
        applied_actions.insert(
            0,
            {
                "pass": 0,
                "action": "trim_dead_tail_bounds",
                "word_ids": dead_tail_word_ids,
            },
        )
    plan = plan.model_copy(update={"auto_applied_actions": applied_actions})
    return plan, updated_graph


def _probe_unchecked_long_silent_gaps(
    plan: CutPlan,
    *,
    probe_gap: Callable[[str, float, float], tuple[float | None, str]] | None = None,
) -> CutPlan:
    """Probe pending long gaps and drop static_pause gaps > 2 s."""
    if not plan.long_silent_gaps:
        return plan
    source = Path(plan.source_path).expanduser()
    if not source.is_file():
        return plan
    prober = probe_gap or probe_gap_visual_activity
    gaps: list[LongSilentGap] = []
    changed = False
    for gap in plan.long_silent_gaps:
        score = gap.visual_motion_score
        kind = gap.visual_kind
        if kind == "unchecked":
            try:
                score, kind = prober(
                    plan.source_path,
                    float(gap.source_start_sec),
                    float(gap.source_end_sec),
                )
            except Exception:  # noqa: BLE001 - missing source keeps unchecked
                score, kind = gap.visual_motion_score, "unchecked"
            changed = True
        if kind == "static_pause" and float(gap.duration_sec) > 2.0:
            changed = True
            continue
        if score != gap.visual_motion_score or kind != gap.visual_kind:
            changed = True
            gaps.append(
                gap.model_copy(
                    update={
                        "visual_motion_score": score,
                        "visual_kind": kind,
                    }
                )
            )
        else:
            gaps.append(gap)
    if not changed:
        return plan
    return plan.model_copy(update={"long_silent_gaps": gaps})


def _plan_verify_passed(plan: CutPlan) -> bool:
    summary = plan.verify_summary
    if (
        summary is None
        or summary.plan_signature != verify.compute_plan_signature(plan)
    ):
        return False
    if summary.dead_silences_count or summary.dead_silences:
        return False
    pending, _confirmed = verify.split_verify_repetitions(plan)
    return not pending


def _plan_blocking_reasons(
    plan: CutPlan,
    verify_passed: bool,
) -> list[str]:
    reasons: list[str] = []
    if plan.aligner_error:
        reasons.append("aligner_error")
    if not plan.repetition_gate_passed or plan.residual_repetitions:
        if plan.residual_repetitions:
            reasons.append(
                f"residual_repetitions={len(plan.residual_repetitions)}"
            )
        else:
            reasons.append("repetition_gate_failed")
    if plan.destructive_drop_warnings:
        reasons.append("destructive_drop_unconfirmed")
    summary = plan.verify_summary
    if summary is not None:
        dead_count = int(summary.dead_silences_count or 0)
        if dead_count <= 0 and summary.dead_silences:
            dead_count = len(summary.dead_silences)
        if dead_count > 0:
            reasons.append(f"dead_silences={dead_count}")
        pending, _confirmed = verify.split_verify_repetitions(plan)
        if pending:
            reasons.append(f"heard_repetitions={len(pending)}")
        if (
            not verify_passed
            and not any(
                item.startswith(
                    ("dead_silences=", "heard_repetitions=")
                )
                for item in reasons
            )
        ):
            reasons.append("verify_not_passed")
    return reasons


def _plan_with_gate_fields(plan: CutPlan) -> CutPlan:
    verify_passed = _plan_verify_passed(plan)
    blocking_reasons = _plan_blocking_reasons(plan, verify_passed)
    return plan.model_copy(
        update={
            "profile_used": plan.aggressiveness,
            "verify_passed": verify_passed,
            "export_blocked": bool(blocking_reasons),
            "blocking_reasons": blocking_reasons,
        }
    )


def build_cut_plan(
    work_dir: Path,
    *,
    aggressiveness: str = "tight",
    cut_mode: CutMode = "hard",
    cut_offset_ms: int = 120,
    handle_check: bool = True,
    word_gap_ms: int | None = None,
    sentence_gap_ms: int | None = None,
    min_cut_silence_ms: int | None = None,
    edge_guard_ms: int | None = None,
    max_pause_ms: int | None = None,
    min_silence_ms: int | None = None,
    pad_before_ms: int | None = None,
    pad_after_ms: int | None = None,
    auto_drop_hallucinations: bool = True,
    auto_drop_retakes: bool = False,
    discard_ranges: Sequence[DiscardRange] | None = None,
    discard_clip_ids: Sequence[int] | None = None,
    discard_word_ids: Sequence[int] | None = None,
    add_discard_word_ids: Sequence[int] = (),
    remove_discard_word_ids: Sequence[int] = (),
    confirm_keep_clip_ids: Sequence[int] | None = None,
    update_mode: str = "replace",
    add_discard_clip_ids: Sequence[int] = (),
    remove_discard_clip_ids: Sequence[int] = (),
    add_confirm_keep_clip_ids: Sequence[int] = (),
    confirm_drop_clip_ids: Sequence[int] | None = None,
    add_confirm_drop_clip_ids: Sequence[int] = (),
    confirm_verify_clip_ids: Sequence[int] | None = None,
    add_confirm_verify_clip_ids: Sequence[int] = (),
    trim_clips: Sequence[ClipTrim] | None = None,
    add_trim_clips: Sequence[ClipTrim] = (),
    remove_trim_clip_ids: Sequence[int] = (),
    inspect_long_gaps: bool = True,
    dry_run: bool = False,
    verify_audio: bool = False,
    verify_model_factory: Callable[..., object] | None = None,
    auto_apply_safe_actions: bool = False,
    force_verify: bool = False,
    full_verify: bool = False,
    keep_model_loaded: bool = False,
    align_scope: str = "all_kept",
    review_patch_path: str = "",
    revision_origin: str = "",
) -> CutPlan:
    """Build and persist a Word-Atomic cut plan from the work directory."""
    if align_scope not in {"all_kept", "risky", "none", "trimmed"}:
        raise PlannerError(f"unknown align_scope: {align_scope!r}")
    work = Path(work_dir)
    media, graph, rms, _hf_rms = _load_work(work)
    source_path = Path(media.path).expanduser()
    gap_visual_cache = (
        {}
        if dry_run
        else _load_gap_visual_cache(work, source_path)
    )
    gap_visual_cache_dirty = False

    def _probe_gap_cached(
        video_path: str,
        start_sec: float,
        end_sec: float,
    ) -> tuple[float | None, str]:
        nonlocal gap_visual_cache_dirty
        key = _gap_visual_key(start_sec, end_sec)
        cached = gap_visual_cache.get(key)
        if cached is not None:
            return cached
        score, kind = probe_gap_visual_activity(
            video_path,
            start_sec,
            end_sec,
        )
        resolved_kind = str(kind or "unchecked")
        gap_visual_cache[key] = (score, resolved_kind)
        gap_visual_cache_dirty = True
        return gap_visual_cache[key]

    work_glossary_tokens = _load_work_glossary_tokens(work)
    spacing = resolve_spacing(
        aggressiveness,  # type: ignore[arg-type]
        word_gap_ms=word_gap_ms,
        sentence_gap_ms=sentence_gap_ms,
        min_cut_silence_ms=min_cut_silence_ms,
        edge_guard_ms=edge_guard_ms,
        max_pause_ms=max_pause_ms,
        min_silence_ms=min_silence_ms,
        pad_before_ms=pad_before_ms,
        pad_after_ms=pad_after_ms,
    )
    state = _prepare_state(
        work=work,
        update_mode=update_mode,
        discard_clip_ids=discard_clip_ids,
        discard_word_ids=discard_word_ids,
        confirm_keep_clip_ids=confirm_keep_clip_ids,
        add_discard_clip_ids=add_discard_clip_ids,
        remove_discard_clip_ids=remove_discard_clip_ids,
        add_discard_word_ids=add_discard_word_ids,
        remove_discard_word_ids=remove_discard_word_ids,
        add_confirm_keep_clip_ids=add_confirm_keep_clip_ids,
        confirm_drop_clip_ids=confirm_drop_clip_ids,
        add_confirm_drop_clip_ids=add_confirm_drop_clip_ids,
        confirm_verify_clip_ids=confirm_verify_clip_ids,
        add_confirm_verify_clip_ids=add_confirm_verify_clip_ids,
        trim_clips=trim_clips,
        add_trim_clips=add_trim_clips,
        remove_trim_clip_ids=remove_trim_clip_ids,
        discard_ranges=discard_ranges,
    )
    if review_patch_path:
        state.review_patch_path = str(review_patch_path)
    if revision_origin:
        state.revision_origin = str(revision_origin)
    if verify_audio and not dry_run:
        wav_path = work / "analysis_16k.wav"
        if not wav_path.is_file():
            raise PlannerError("analysis_16k.wav required for verify_audio=True")

    if auto_apply_safe_actions:
        plan, updated_graph = _apply_auto_actions(
            media=media,
            graph=graph,
            rms=rms,
            aggressiveness=aggressiveness,
            spacing=spacing,
            cut_mode=cut_mode,
            cut_offset_ms=cut_offset_ms,
            handle_check=handle_check,
            auto_drop_hallucinations=auto_drop_hallucinations,
            auto_drop_retakes=auto_drop_retakes,
            state=state,
            inspect_long_gaps=inspect_long_gaps,
            dry_run=dry_run,
            glossary_tokens=work_glossary_tokens,
            probe_gap=_probe_gap_cached,
        )
    else:
        plan, updated_graph = _build_once(
            media=media,
            graph=graph,
            rms=rms,
            aggressiveness=aggressiveness,
            spacing=spacing,
            cut_mode=cut_mode,
            cut_offset_ms=cut_offset_ms,
            handle_check=handle_check,
            auto_drop_hallucinations=auto_drop_hallucinations,
            auto_drop_retakes=auto_drop_retakes,
            state=state,
            inspect_long_gaps=inspect_long_gaps,
            dry_run=dry_run,
            auto_applied_actions=[],
            glossary_tokens=work_glossary_tokens,
            probe_gap=_probe_gap_cached,
        )
    if verify_audio and not dry_run:
        wav_path = work / "analysis_16k.wav"
        if not wav_path.is_file():
            raise PlannerError("analysis_16k.wav required for verify_audio=True")
        audio_16k = load_wav_16k_float32(wav_path)
        language, model_size, hotwords = _verify_settings(work)
        effective_keep_model_loaded = bool(
            keep_model_loaded
            or getattr(verify, "_MODEL_KEEP_LOADED", False)
        )
        noise_floor_db = (
            graph.noise_floor_db
            if np.isfinite(graph.noise_floor_db)
            else estimate_noise_floor_db(rms)
        )

        def _remediation_error_reason(exc: BaseException) -> str:
            message = str(exc)
            for code, reason in (
                ("trim_word_mismatch", "trim_word_mismatch"),
                ("trim_bounds_conflict", "trim_bounds_conflict"),
                ("trim_index_out_of_range", "trim_index_out_of_range"),
                ("overlapping_excisions", "overlapping_excisions"),
                ("excision_removes_clip", "excision_removes_clip"),
                ("no kept units after discards", "empty_plan_prevented"),
                ("no_segments_remain", "empty_plan_prevented"),
            ):
                if code in message:
                    return reason
            return "apply_conflict"

        def _active_state_words(candidate_graph: WordGraph) -> list[WordNode]:
            return [
                word
                for word in candidate_graph.words
                if not word.dropped
                and word.word_id not in state.extra_dropped_word_ids
                and word.word_id not in state.manual_drop_word_ids
            ]

        def _restore_state(snapshot: _PlannerState) -> None:
            state.manual_drop_ids = set(snapshot.manual_drop_ids)
            state.manual_drop_word_ids = set(snapshot.manual_drop_word_ids)
            state.keep_clip_ids = set(snapshot.keep_clip_ids)
            state.confirm_drop_clip_ids = set(
                snapshot.confirm_drop_clip_ids
            )
            state.confirm_verify_clip_ids = set(
                snapshot.confirm_verify_clip_ids
            )
            state.trims = list(snapshot.trims)
            state.discard_ranges = list(snapshot.discard_ranges)
            state.dead_silence_ranges = list(
                snapshot.dead_silence_ranges
            )
            state.extra_dropped_word_ids = set(
                snapshot.extra_dropped_word_ids
            )
            state.bypass_clip_ids = set(snapshot.bypass_clip_ids)
            state.review_patch_path = snapshot.review_patch_path
            state.revision_origin = snapshot.revision_origin
            state.guard_notes = list(snapshot.guard_notes)

        def _apply_verify_remediation_cycle(
            current_plan: CutPlan,
            current_graph: WordGraph,
            current_summary: verify.VerifySummary | None,
            cycle: int,
        ) -> tuple[CutPlan, WordGraph, verify.VerifySummary | None, bool]:
            patch = build_verify_remediation_patch(
                current_plan, current_summary, current_graph
            )
            actions = list(current_plan.auto_applied_actions)
            added_warning = False
            for warning in patch.get("warnings", ()) or ():
                if not isinstance(warning, str) or not warning:
                    continue
                if any(
                    isinstance(entry, Mapping)
                    and entry.get("warning") == warning
                    for entry in actions
                ):
                    continue
                reason = (
                    warning.rsplit(":", 1)[-1]
                    if ":" in warning
                    else warning
                )
                actions.append(
                    {
                        "pass": cycle,
                        "skipped": True,
                        "reason": reason,
                        "warning": warning,
                    }
                )
                added_warning = True
            operations: list[tuple[str, object]] = []
            for word_id in patch.get("add_discard_word_ids", ()) or ():
                if isinstance(word_id, int) and not isinstance(word_id, bool):
                    operations.append(("word", word_id))
            for clip_id in patch.get("add_discard_clip_ids", ()) or ():
                if isinstance(clip_id, int) and not isinstance(clip_id, bool):
                    operations.append(("clip", clip_id))
            for trim in patch.get("add_trim_clips", ()) or ():
                if isinstance(trim, Mapping):
                    operations.append(("trim", dict(trim)))
            for raw_range in patch.get("discard_ranges", ()) or ():
                if isinstance(raw_range, Mapping):
                    operations.append(("range", dict(raw_range)))
            for clip_id in patch.get("bypass_clip_ids", ()) or ():
                if isinstance(clip_id, int) and not isinstance(clip_id, bool):
                    state.bypass_clip_ids.add(clip_id)
            if not operations:
                if added_warning:
                    current_plan = current_plan.model_copy(
                        update={"auto_applied_actions": actions}
                    )
                return current_plan, current_graph, current_summary, False
            accepted = 0
            baseline_warnings = _destructive_warning_signature(
                current_plan
            )
            last_plan = current_plan
            last_graph = current_graph
            opening_protected = _opening_protected_word_ids(
                graph, graph.words
            )
            for operation, value in operations:
                snapshot = copy.deepcopy(state)
                action_entry: dict[str, object] | None = None
                failure = ""
                operation_key: object = "remediation"
                if operation == "word":
                    word_id = int(value)
                    word = next(
                        (
                            candidate
                            for candidate in graph.words
                            if candidate.word_id == word_id
                        ),
                        None,
                    )
                    operation_key = (
                        word.clip_id if word is not None else word_id
                    )
                    if word is None:
                        failure = "word_not_found"
                    elif word_id in opening_protected:
                        failure = "opening_content_protected"
                    else:
                        state.extra_dropped_word_ids.add(word_id)
                        state.bypass_clip_ids.add(word.clip_id)
                        action_entry = {
                            "pass": cycle,
                            "word_id": word_id,
                            "clip_id": word.clip_id,
                            "reason": "verify_remediation",
                            "kind": "remediation",
                        }
                elif operation == "clip":
                    clip_id = int(value)
                    operation_key = clip_id
                    state.manual_drop_ids.add(clip_id)
                    state.bypass_clip_ids.add(clip_id)
                    action_entry = {
                        "pass": cycle,
                        "action": "drop_clip",
                        "clip_id": clip_id,
                        "reason": "verify_remediation",
                    }
                elif operation == "trim":
                    raw_trim = dict(value)  # type: ignore[arg-type]
                    operation_key = raw_trim.get("clip_id", "trim")
                    try:
                        trim_model = ClipTrim.model_validate(raw_trim)
                        state.trims = _upsert_trims(
                            state.trims, [trim_model]
                        )
                        if isinstance(
                            trim_model.clip_id, int
                        ) and not isinstance(trim_model.clip_id, bool):
                            state.bypass_clip_ids.add(trim_model.clip_id)
                        action_entry = {
                            "pass": cycle,
                            "action": "trim_clip",
                            "clip_id": trim_model.clip_id,
                            "trim": trim_model.model_dump(mode="json"),
                            "reason": "verify_remediation",
                        }
                    except (PlannerError, ValueError) as exc:
                        failure = _remediation_error_reason(exc)
                else:
                    raw_range = dict(value)  # type: ignore[arg-type]
                    range_model: DiscardRange | None = None
                    try:
                        range_model = DiscardRange.model_validate(
                            {
                                key: raw_range[key]
                                for key in (
                                    "start_sec",
                                    "end_sec",
                                    "start_sample",
                                    "end_sample",
                                    "reason",
                                )
                                if key in raw_range
                            }
                        )
                    except (TypeError, ValueError) as exc:
                        failure = _remediation_error_reason(exc)
                    if range_model is not None:
                        start_sample, end_sample = range_model.to_samples(
                            SAMPLE_RATE
                        )
                        overlapping = [
                            word
                            for word in _active_state_words(last_graph)
                            if word.acoustic_start_sample < end_sample
                            and word.acoustic_end_sample > start_sample
                        ]
                        operation_key = (
                            overlapping[0].clip_id
                            if overlapping
                            else f"{start_sample}:{end_sample}"
                        )
                        if range_model.reason == "dead_silence":
                            if overlapping:
                                failure = "word_overlap"
                            elif not _rms_range_is_silent(
                                rms,
                                start_sample,
                                end_sample,
                                noise_floor_db,
                            ):
                                failure = "dead_silence_not_silent"
                            else:
                                state.dead_silence_ranges.append(
                                    range_model
                                )
                                for word in graph.words:
                                    if (
                                        word.acoustic_start_sample
                                        < end_sample
                                        and word.acoustic_end_sample
                                        > start_sample
                                    ):
                                        state.bypass_clip_ids.add(
                                            word.clip_id
                                        )
                                action_entry = {
                                    "pass": cycle,
                                    "action": "trim_dead_silence",
                                    "reason": "auto_dead_silence_trim",
                                    "source_start_sample": start_sample,
                                    "source_end_sample": end_sample,
                                    "source_start_sec": round(
                                        start_sample / SAMPLE_RATE, 6
                                    ),
                                    "source_end_sec": round(
                                        end_sample / SAMPLE_RATE, 6
                                    ),
                                }
                        else:
                            state.discard_ranges.append(range_model)
                            for word in graph.words:
                                if (
                                    word.acoustic_start_sample < end_sample
                                    and word.acoustic_end_sample > start_sample
                                ):
                                    state.bypass_clip_ids.add(word.clip_id)
                            action_entry = {
                                "pass": cycle,
                                "action": "discard_range",
                                "reason": range_model.reason,
                                "source_start_sample": start_sample,
                                "source_end_sample": end_sample,
                                "source_start_sec": round(
                                    start_sample / SAMPLE_RATE, 6
                                ),
                                "source_end_sec": round(
                                    end_sample / SAMPLE_RATE, 6
                                ),
                            }
                if not failure and action_entry is not None:
                    try:
                        candidate_plan, candidate_graph = _build_once(
                            media=media,
                            graph=graph,
                            rms=rms,
                            aggressiveness=aggressiveness,
                            spacing=spacing,
                            cut_mode=cut_mode,
                            cut_offset_ms=cut_offset_ms,
                            handle_check=handle_check,
                            auto_drop_hallucinations=auto_drop_hallucinations,
                            auto_drop_retakes=auto_drop_retakes,
                            state=state,
                            inspect_long_gaps=inspect_long_gaps,
                            dry_run=dry_run,
                            auto_applied_actions=[*actions, action_entry],
                            glossary_tokens=work_glossary_tokens,
                            probe_gap=_probe_gap_cached,
                        )
                    except PlannerError as exc:
                        failure = _remediation_error_reason(exc)
                    else:
                        if (
                            _destructive_warning_signature(candidate_plan)
                            - baseline_warnings
                        ):
                            failure = "destructive_drop_unconfirmed"
                        else:
                            accepted += 1
                            actions.append(action_entry)
                            baseline_warnings = (
                                _destructive_warning_signature(
                                    candidate_plan
                                )
                            )
                            last_plan = candidate_plan
                            last_graph = candidate_graph
                if failure:
                    _restore_state(snapshot)
                    warning = (
                        f"remediation_item_skipped:{operation_key}:"
                        f"{failure}"
                    )
                    if not any(
                        isinstance(entry, Mapping)
                        and entry.get("warning") == warning
                        for entry in actions
                    ):
                        actions.append(
                            {
                                "pass": cycle,
                                "skipped": True,
                                "reason": failure,
                                "warning": warning,
                            }
                        )
            if accepted == 0:
                if added_warning or len(actions) > len(
                    current_plan.auto_applied_actions
                ):
                    current_plan = current_plan.model_copy(
                        update={"auto_applied_actions": actions}
                    )
                return current_plan, current_graph, current_summary, False
            candidate_plan = last_plan.model_copy(
                update={"auto_applied_actions": actions}
            )
            candidate_graph = last_graph
            updated_summary = current_summary
            if verify_audio and not dry_run:
                updated_summary = verify.run_read_only_verify(
                    candidate_plan,
                    candidate_graph,
                    audio_16k,
                    work,
                    language=language,
                    model_size=model_size,
                    hotwords=hotwords,
                    force_verify=True,
                    full_verify=full_verify,
                    keep_model_loaded=effective_keep_model_loaded,
                    model_factory=verify_model_factory,
                )
                candidate_plan = candidate_plan.model_copy(
                    update={
                        "verify_summary": updated_summary,
                        "verify_cached": False,
                    }
                )
            return candidate_plan, candidate_graph, updated_summary, True

        signature = verify.compute_plan_signature(plan)
        cached_hit = _verify_cached_hit(
            work,
            signature,
            force_verify=force_verify,
        )
        summary = verify.run_read_only_verify(
            plan,
            updated_graph,
            audio_16k,
            work,
            language=language,
            model_size=model_size,
            hotwords=hotwords,
            force_verify=force_verify,
            full_verify=full_verify,
            keep_model_loaded=effective_keep_model_loaded,
            model_factory=verify_model_factory,
        )
        plan = plan.model_copy(
            update={
                "verify_summary": summary,
                "verify_cached": cached_hit,
            }
        )
        if auto_apply_safe_actions:
            for remediation_cycle in range(1, AUTO_APPLY_MAX_PASSES + 1):
                plan, updated_graph, summary, progressed = (
                    _apply_verify_remediation_cycle(
                        plan,
                        updated_graph,
                        summary,
                        remediation_cycle,
                    )
                )
                if not progressed:
                    break
                if (
                    _plan_verify_passed(plan)
                    and not plan.residual_repetitions
                ):
                    break
    if not state.revision_origin:
        if any(
            action.get("action") == "trim_dead_silence"
            for action in plan.auto_applied_actions
        ):
            state.revision_origin = "auto_dead_silence_trim"
        elif any(
            action.get("action") == "drop_consecutive_word"
            for action in plan.auto_applied_actions
        ):
            state.revision_origin = "auto_consecutive_word_trim"
        elif state.discard_ranges:
            state.revision_origin = "manual_discard_ranges"
    if state.revision_origin and plan.revision_origin != state.revision_origin:
        plan = plan.model_copy(
            update={"revision_origin": state.revision_origin}
        )
    if not dry_run:
        plan = _probe_unchecked_long_silent_gaps(
            plan,
            probe_gap=_probe_gap_cached,
        )
        if gap_visual_cache_dirty:
            _save_gap_visual_cache(work, source_path, gap_visual_cache)
    plan = _plan_with_gate_fields(plan)
    CutPlan.model_validate(plan.model_dump())
    if not dry_run:
        reports.write_plan_reports(work, plan, updated_graph, rms)
    return plan
