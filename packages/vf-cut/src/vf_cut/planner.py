"""Deterministic cut planning: spans, RMS guard, quantization and J/L cuts."""

from __future__ import annotations

import json
import os
import shutil
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

import numpy as np
from vf_core.contracts import write_json_atomic
from vf_core.video_cache import (
    compute_video_fingerprint,
    is_shared_cache_disabled,
    resolve_video_cache_dir,
)

from . import (
    aligner,  # noqa: F401  (re-exported: tests patch planner.aligner)
    planner_build,
    planner_gates,
    planner_reports,
    planner_trims,
    verify,
)
from .media import (
    probe_gap_visual_motion,
)
from .models import (
    Aggressiveness,
    AtomicClip,
    ClipTrim,
    CutMode,
    CutPlan,
    DiscardRange,
    LongSilentGap,
    MediaInfo,
)

# v4.3.0 compatibility re-exports
TAIL_ACTIVE_RMS_MARGIN_DB = planner_trims.TAIL_ACTIVE_RMS_MARGIN_DB
TAIL_ACTIVE_HF_MARGIN_DB = planner_trims.TAIL_ACTIVE_HF_MARGIN_DB
TAIL_MAX_EXPAND_MS = planner_trims.TAIL_MAX_EXPAND_MS
TAIL_BREATH_MS = planner_trims.TAIL_BREATH_MS
TAIL_NEXT_WORD_GUARD_MS = planner_trims.TAIL_NEXT_WORD_GUARD_MS
START_ATTACK_CUSHION_MS = planner_trims.START_ATTACK_CUSHION_MS
FORCED_EDGE_FADE_MS = planner_trims.FORCED_EDGE_FADE_MS
PEAK_PRE_GUARD_MS = planner_trims.PEAK_PRE_GUARD_MS
PEAK_POST_GUARD_MS = planner_trims.PEAK_POST_GUARD_MS
PEAK_MAX_SHIFT_MS = planner_trims.PEAK_MAX_SHIFT_MS
VERIFY_DISCARD_SNAP_MS = planner_trims.VERIFY_DISCARD_SNAP_MS
_STOPWORDS = planner_trims._STOPWORDS
_CONTRAST_NEGATORS = planner_trims._CONTRAST_NEGATORS
PlannerError = planner_trims.PlannerError
_normalize_tokens = planner_trims._normalize_tokens
_upsert_clip_trims = planner_trims._upsert_clip_trims
_clip_text_tokens = planner_trims._clip_text_tokens
_hf_protected_cut = planner_trims._hf_protected_cut
_min_rms_cut = planner_trims._min_rms_cut
_tail_protected_cut = planner_trims._tail_protected_cut
_tail_protected_boundary = planner_trims._tail_protected_boundary
_start_protected_boundary = planner_trims._start_protected_boundary
_restore_trimmed_clip = planner_trims._restore_trimmed_clip
_trim_word_mismatch = planner_trims._trim_word_mismatch
_expected_word_matches = planner_trims._expected_word_matches
_RESTART_SPLIT_RE = planner_trims._RESTART_SPLIT_RE
_restart_token_matches = planner_trims._restart_token_matches
_fuzzy_restart_match = planner_trims._fuzzy_restart_match
_find_internal_restart_span = planner_trims._find_internal_restart_span
_has_internal_restart = planner_trims._has_internal_restart
_boundary_cut = planner_trims._boundary_cut
_apply_clip_trims_ex = planner_trims._apply_clip_trims_ex
_apply_clip_trims = planner_trims._apply_clip_trims
_snap_verify_discard_ranges = planner_trims._snap_verify_discard_ranges
_DANGLING_ARTICLES = planner_trims._DANGLING_ARTICLES
_TRAILING_PREPOSITIONS = planner_trims._TRAILING_PREPOSITIONS
_ensure_trim_force = planner_trims._ensure_trim_force

# v4.3.0 gate re-exports
DROP_COVERAGE_WINDOW_SEC = planner_gates.DROP_COVERAGE_WINDOW_SEC
_ORDINALS = planner_gates._ORDINALS
_PT_NUMBER_WORDS = planner_gates._PT_NUMBER_WORDS
_PT_MONTHS = planner_gates._PT_MONTHS
_clip_numbers_match = planner_gates._clip_numbers_match
_clip_number_tokens = planner_gates._clip_number_tokens
_canonical_number_token = planner_gates._canonical_number_token
_clip_numbers_subset = planner_gates._clip_numbers_subset
_clip_ordinals_match = planner_gates._clip_ordinals_match
_is_content_token = planner_gates._is_content_token
_tokens_match = planner_gates._tokens_match
_clip_content_tokens = planner_gates._clip_content_tokens
_ordered_match_count = planner_gates._ordered_match_count
_containment_ratio = planner_gates._containment_ratio
_longest_common_run = planner_gates._longest_common_run
_word_index_for_token_index = planner_gates._word_index_for_token_index
_containment_residuals = planner_gates._containment_residuals
_fragmented_residuals = planner_gates._fragmented_residuals
_content_tail_head_match = planner_gates._content_tail_head_match
_boundary_residuals = planner_gates._boundary_residuals
_ISOLATED_TRAILING_TOKENS = planner_gates._ISOLATED_TRAILING_TOKENS
_CONTINUATION_STARTS = planner_gates._CONTINUATION_STARTS
_FINAL_PARTICLES = planner_gates._FINAL_PARTICLES
_LEADING_ARTICLES = planner_gates._LEADING_ARTICLES
_ANAPHORIC_STARTS = planner_gates._ANAPHORIC_STARTS
_DISCOURSE_ECHO_TAGS = planner_gates._DISCOURSE_ECHO_TAGS
_DANGLING_CONNECTORS = planner_gates._DANGLING_CONNECTORS
_DANGLING_BLOCKERS = planner_gates._DANGLING_BLOCKERS
_VALID_PT_TRAILING_SHORT = planner_gates._VALID_PT_TRAILING_SHORT
_SPONSOR_KEYWORDS = planner_gates._SPONSOR_KEYWORDS
_accent_token = planner_gates._accent_token
_phonetic_stumble = planner_gates._phonetic_stumble
_aborted_clip_residuals = planner_gates._aborted_clip_residuals
_ends_with_isolated_token = planner_gates._ends_with_isolated_token
_short_boundary_match = planner_gates._short_boundary_match
_content_prefix_match = planner_gates._content_prefix_match
_match_has_internal_punctuation = planner_gates._match_has_internal_punctuation
_boundary_contrast_db = planner_gates._boundary_contrast_db
_right_start_trim_action = planner_gates._right_start_trim_action
_max_single_clip_coverage = planner_gates._max_single_clip_coverage
_union_window_coverage = planner_gates._union_window_coverage
_local_window_coverage = planner_gates._local_window_coverage
_is_sponsor_text = planner_gates._is_sponsor_text
_trim_start_inversions = planner_gates._trim_start_inversions
_destructive_drop_warnings = planner_gates._destructive_drop_warnings
_broken_continuity_warnings = planner_gates._broken_continuity_warnings
_internal_restart_residuals = planner_gates._internal_restart_residuals
_clip_gate = planner_gates._clip_gate
_short_boundary_echo_residuals = planner_gates._short_boundary_echo_residuals
_clip_review_flags = planner_gates._clip_review_flags

# v4.3.0 report re-exports
RISKY_CUT_MARGIN_DB = planner_reports.RISKY_CUT_MARGIN_DB
RISKY_CUT_ABSOLUTE_FLOOR_DB = planner_reports.RISKY_CUT_ABSOLUTE_FLOOR_DB
RISKY_CUT_MARGIN_CAP_DB = planner_reports.RISKY_CUT_MARGIN_CAP_DB
JoinDecision = planner_reports.JoinDecision
PlanBuild = planner_reports.PlanBuild
_nearest_clip = planner_reports._nearest_clip
_clip_edge_word = planner_reports._clip_edge_word
audit_risky_cuts = planner_reports.audit_risky_cuts
_format_seconds = planner_reports._format_seconds
_render_audit = planner_reports._render_audit
_mmss_d = planner_reports._mmss_d
_write_outputs = planner_reports._write_outputs
_clip_text_in_range = planner_reports._clip_text_in_range
_write_clip_review_artifacts = planner_reports._write_clip_review_artifacts
_write_clip_csv = planner_reports._write_clip_csv

# v4.3.0 build re-exports
WORD_MARGIN_SAMPLES = planner_build.WORD_MARGIN_SAMPLES
MIN_SEGMENT_FRAMES = planner_build.MIN_SEGMENT_FRAMES
_HardCut = planner_build._HardCut
_FrameSpan = planner_build._FrameSpan
_Draft = planner_build._Draft
_clip = planner_build._clip
_subtract_interval = planner_build._subtract_interval
_floor_frame = planner_build._floor_frame
_min_segment_frames = planner_build._min_segment_frames
_ceil_frame = planner_build._ceil_frame
_initial_drafts = planner_build._initial_drafts
_apply_join = planner_build._apply_join
_apply_offsets = planner_build._apply_offsets
_removed_segments = planner_build._removed_segments
_long_silent_gaps = planner_build._long_silent_gaps
_load_atomic_clips = planner_build._load_atomic_clips
_safe_retake_drop = planner_build._safe_retake_drop
_clip_ids = planner_build._clip_ids
_clip_groups = planner_build._clip_groups
_clip_padded_intervals = planner_build._clip_padded_intervals
_subtract_clip_ranges = planner_build._subtract_clip_ranges
_build_clip_plan = planner_build._build_clip_plan


_CUT_WORK_CACHE_FILES = (
    "transcript.json",
    "clips.json",
    "analysis.json",
    "analysis_cache.json",
    "manifest.json",
    "media.json",
    "analysis_16k.wav",
    "rms_10ms.npy",
    "aligned_words.json",
)


def _atomic_copy_file(source: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(
        f".{destination.name}.{uuid4().hex}.tmp"
    )
    try:
        shutil.copy2(source, temporary)
        os.replace(temporary, destination)
    finally:
        temporary.unlink(missing_ok=True)


def _copy_tree_atomic(source: Path, destination: Path) -> None:
    if not source.is_dir():
        return
    destination.mkdir(parents=True, exist_ok=True)
    for item in sorted(source.rglob("*")):
        if not item.is_file():
            continue
        relative = item.relative_to(source)
        _atomic_copy_file(item, destination / relative)


def shared_cut_cache_dir(video: Path | str) -> Path:
    return resolve_video_cache_dir(Path(video).expanduser().resolve()) / "cut_work"


def shared_cut_cache_ready(
    video: Path | str,
    *,
    language: str = "pt",
    model_size: str = "large-v3",
    asr_backend: str = "faster_whisper",
) -> bool:
    if is_shared_cache_disabled():
        return False
    video_path = Path(video).expanduser().resolve()
    shared = shared_cut_cache_dir(video_path)
    meta_path = shared / "cut_cache_meta.json"
    if not meta_path.is_file():
        return False
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return False
    if not isinstance(meta, dict):
        return False
    try:
        if meta.get("video_fingerprint") != compute_video_fingerprint(video_path):
            return False
    except OSError:
        return False
    if meta.get("language") not in (None, language):
        return False
    if meta.get("model_size") not in (None, model_size):
        return False
    if meta.get("asr_backend") not in (None, asr_backend):
        return False
    required = ("transcript.json", "media.json", "analysis_16k.wav", "rms_10ms.npy")
    return all((shared / name).is_file() for name in required)


def hydrate_cut_analysis_cache(
    work: Path,
    video: Path | str,
    *,
    language: str = "pt",
    model_size: str = "large-v3",
    asr_backend: str = "faster_whisper",
) -> bool:
    """Copy matching shared ``cut_work`` artifacts into ``work``."""
    if is_shared_cache_disabled():
        return False
    video_path = Path(video).expanduser().resolve()
    shared = shared_cut_cache_dir(video_path)
    target = Path(work).expanduser().resolve()
    if shared.resolve() == target.resolve():
        return False
    if not shared_cut_cache_ready(
        video_path,
        language=language,
        model_size=model_size,
        asr_backend=asr_backend,
    ):
        return False
    target.mkdir(parents=True, exist_ok=True)
    for name in _CUT_WORK_CACHE_FILES:
        source = shared / name
        if source.is_file():
            _atomic_copy_file(source, target / name)
    for asr_source in (
        shared / "asr_shared",
        resolve_video_cache_dir(video_path) / "asr_shared",
    ):
        if asr_source.is_dir():
            _copy_tree_atomic(asr_source, target / "asr_shared")
            break
    return True


def mirror_cut_analysis_cache(
    work: Path,
    video: Path | str,
    *,
    language: str = "pt",
    model_size: str = "large-v3",
    asr_backend: str = "faster_whisper",
) -> None:
    """Persist work-dir analysis artifacts in shared ``cut_work``."""
    if is_shared_cache_disabled():
        return
    video_path = Path(video).expanduser().resolve()
    shared_root = resolve_video_cache_dir(video_path)
    shared = shared_root / "cut_work"
    source = Path(work).expanduser().resolve()
    shared.mkdir(parents=True, exist_ok=True)
    if source.resolve() != shared.resolve():
        for name in _CUT_WORK_CACHE_FILES:
            candidate = source / name
            if candidate.is_file():
                _atomic_copy_file(candidate, shared / name)
        asr_source = source / "asr_shared"
        if asr_source.is_dir():
            _copy_tree_atomic(asr_source, shared / "asr_shared")
            _copy_tree_atomic(asr_source, shared_root / "asr_shared")
    try:
        fingerprint = compute_video_fingerprint(video_path)
    except OSError:
        return
    write_json_atomic(
        shared / "cut_cache_meta.json",
        {
            "video_fingerprint": fingerprint,
            "language": language,
            "model_size": model_size,
            "asr_backend": asr_backend,
            "analysis_cache_hit": True,
        },
    )


def build_plan(
    *,
    media: MediaInfo,
    clips: Sequence[AtomicClip],
    rms_db_10ms: np.ndarray | None = None,
    discard_ranges: Sequence[DiscardRange] = (),
    aggressiveness: Aggressiveness = "balanced",
    cut_mode: CutMode = "hard",
    cut_offset_ms: int = 120,
    handle_check: bool = True,
    max_pause_ms: int | None = None,
    min_silence_ms: int | None = None,
    pad_before_ms: int | None = None,
    pad_after_ms: int | None = None,
    crossfade_ms: int | None = None,
    auto_drop_hallucinations: bool = True,
    auto_drop_retakes: bool = False,
    discard_clip_ids: Sequence[int] = (),
    confirm_keep_clip_ids: Sequence[int] = (),
    add_discard_clip_ids: Sequence[int] = (),
    remove_discard_clip_ids: Sequence[int] = (),
    add_confirm_keep_clip_ids: Sequence[int] = (),
    confirm_drop_clip_ids: Sequence[int] = (),
    add_confirm_drop_clip_ids: Sequence[int] = (),
    confirm_verify_clip_ids: Sequence[int] = (),
    add_confirm_verify_clip_ids: Sequence[int] = (),
    update_mode: Literal["replace", "merge"] = "replace",
    trim_clips: Sequence[ClipTrim] = (),
    add_trim_clips: Sequence[ClipTrim] = (),
    remove_trim_clip_ids: Sequence[int] = (),
    hf_rms_db_10ms: np.ndarray | None = None,
) -> CutPlan:
    """Build a cut plan exclusively from atomic clips."""
    if update_mode not in {"replace", "merge"}:
        raise PlannerError(f"unknown update_mode: {update_mode!r}")
    trims = [
        trim
        for trim in trim_clips
        if trim.clip_id not in set(remove_trim_clip_ids)
    ]
    trims = _upsert_clip_trims(trims, add_trim_clips)
    return _build_clip_plan(
        media=media,
        clips=clips,
        rms_db_10ms=rms_db_10ms,
        discard_clip_ids=discard_clip_ids,
        confirm_keep_clip_ids=confirm_keep_clip_ids,
        add_discard_clip_ids=add_discard_clip_ids,
        remove_discard_clip_ids=remove_discard_clip_ids,
        add_confirm_keep_clip_ids=add_confirm_keep_clip_ids,
        confirm_drop_clip_ids=[
            *confirm_drop_clip_ids,
            *add_confirm_drop_clip_ids,
        ],
        confirm_verify_clip_ids=[
            *confirm_verify_clip_ids,
            *add_confirm_verify_clip_ids,
        ],
        discard_ranges=discard_ranges,
        aggressiveness=aggressiveness,
        cut_mode=cut_mode,
        cut_offset_ms=cut_offset_ms,
        handle_check=handle_check,
        max_pause_ms=max_pause_ms,
        min_silence_ms=min_silence_ms,
        pad_before_ms=pad_before_ms,
        pad_after_ms=pad_after_ms,
        crossfade_ms=crossfade_ms,
        auto_drop_hallucinations=auto_drop_hallucinations,
        auto_drop_retakes=auto_drop_retakes,
        trim_clips=trims,
        hf_rms_db_10ms=hf_rms_db_10ms,
    ).plan


def _probe_long_silent_gaps(
    plan: CutPlan,
    work_dir: Path,
    *,
    dry_run: bool = False,
) -> CutPlan:
    if not plan.long_silent_gaps:
        return plan
    cache_path = Path(work_dir) / "gap_visual_cache.json"
    source = Path(plan.source_path)
    try:
        stat = source.stat()
        source_size = stat.st_size
        source_mtime_ns = stat.st_mtime_ns
    except OSError:
        source_size = 0
        source_mtime_ns = 0
    cached_gaps: dict[str, list[object]] = {}
    if cache_path.is_file():
        try:
            payload = json.loads(
                cache_path.read_text(encoding="utf-8-sig")
            )
            if (
                isinstance(payload, dict)
                and payload.get("source_size") == source_size
                and payload.get("source_mtime_ns") == source_mtime_ns
                and isinstance(payload.get("gaps"), dict)
            ):
                cached_gaps = payload["gaps"]
        except (OSError, json.JSONDecodeError):
            cached_gaps = {}

    gaps: list[LongSilentGap] = []
    updated_cache = dict(cached_gaps)
    for gap in plan.long_silent_gaps:
        key = (
            f"{gap.source_start_sec:.3f}_"
            f"{gap.source_end_sec:.3f}"
        )
        cached = cached_gaps.get(key)
        reprobe_unchecked = (
            isinstance(cached, list)
            and len(cached) == 2
            and cached[1] == "unchecked"
            and not dry_run
            and source.is_file()
        )
        if (
            isinstance(cached, list)
            and len(cached) == 2
            and cached[1]
            in {"static_pause", "active_visual_broll", "unchecked"}
            and not reprobe_unchecked
        ):
            score, kind = cached
        elif dry_run:
            score, kind = None, "unchecked"
        else:
            score, kind = probe_gap_visual_motion(
                plan.source_path,
                gap.source_start_sec,
                gap.source_end_sec,
            )
        updated_cache[key] = [score, kind]
        gaps.append(
            gap.model_copy(
                update={
                    "visual_motion_score": score,
                    "visual_kind": kind,
                }
            )
        )
    result = plan.model_copy(update={"long_silent_gaps": gaps})
    if not dry_run:
        payload = {
            "version": "3.5",
            "source_size": source_size,
            "source_mtime_ns": source_mtime_ns,
            "gaps": updated_cache,
        }
        cache_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    return result


def _plan_verify_passed(plan: CutPlan) -> bool:
    summary = plan.verify_summary
    if (
        summary is None
        or summary.plan_signature != verify.compute_plan_signature(plan)
    ):
        return False
    if summary.dead_silences_count or summary.dead_silences:
        return False
    confirmed_ids = set(plan.confirm_verify_clip_ids)
    for item in summary.heard_repetitions:
        if (
            item.get("autocorrection") is True
            and item.get("discard_range_suggestion")
        ):
            return False
        raw_clip_ids = item.get("clip_ids")
        clip_ids = raw_clip_ids if isinstance(raw_clip_ids, list) else []
        if not any(clip_id in confirmed_ids for clip_id in clip_ids):
            return False
    return True


def _plan_blocking_reasons(
    plan: CutPlan,
    verify_passed: bool,
) -> list[str]:
    reasons: list[str] = []
    if plan.aligner_error:
        reasons.append("aligner_error")
    if not plan.repetition_gate_passed:
        reasons.append("repetition_gate_failed")
    if plan.destructive_drop_warnings:
        reasons.append("destructive_drop_unconfirmed")
    if plan.verify_summary is not None and not verify_passed:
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
    work_dir: str | Path,
    *,
    clips: Sequence[AtomicClip] | None = None,
    discard_ranges: Sequence[DiscardRange] | None = None,
    aggressiveness: Aggressiveness = "balanced",
    cut_mode: CutMode = "hard",
    cut_offset_ms: int = 120,
    handle_check: bool = True,
    max_pause_ms: int | None = None,
    min_silence_ms: int | None = None,
    pad_before_ms: int | None = None,
    pad_after_ms: int | None = None,
    crossfade_ms: int | None = None,
    auto_drop_hallucinations: bool = True,
    auto_drop_retakes: bool = False,
    discard_clip_ids: Sequence[int] | None = None,
    confirm_keep_clip_ids: Sequence[int] | None = None,
    update_mode: Literal["replace", "merge"] = "replace",
    add_discard_clip_ids: Sequence[int] = (),
    remove_discard_clip_ids: Sequence[int] = (),
    add_confirm_keep_clip_ids: Sequence[int] = (),
    confirm_drop_clip_ids: Sequence[int] | None = None,
    add_confirm_drop_clip_ids: Sequence[int] = (),
    confirm_verify_clip_ids: Sequence[int] | None = None,
    add_confirm_verify_clip_ids: Sequence[int] = (),
    inspect_long_gaps: bool = True,
    dry_run: bool = False,
    trim_clips: Sequence[ClipTrim] | None = None,
    add_trim_clips: Sequence[ClipTrim] = (),
    remove_trim_clip_ids: Sequence[int] = (),
    verify_audio: bool = False,
    verify_model_factory: Callable[..., object] | None = None,
    align_scope: Literal[
        "trimmed", "all_kept", "risky", "none"
    ] = "trimmed",
    auto_apply_safe_actions: bool = False,
    force_verify: bool = False,
    review_patch_path: str = "",
    review_patch_sha256: str = "",
    revision_origin: str = "",
) -> CutPlan:
    """Load a work directory, build the plan and write JSON + audit files."""
    work = Path(work_dir)
    if not work.is_dir():
        raise PlannerError(f"work_dir does not exist: {work}")

    media_path = work / "media.json"
    transcript_path = work / "transcript.json"
    rms_path = work / "rms_10ms.npy"
    if not media_path.is_file():
        raise PlannerError(
            f"media.json not found in {work}; run cut_analyze first"
        )
    if not transcript_path.is_file():
        raise PlannerError(
            f"transcript.json not found in {work}; run cut_analyze first"
        )
    if not rms_path.is_file():
        raise PlannerError(
            f"rms_10ms.npy not found in {work}; run cut_analyze first"
        )

    media = MediaInfo.model_validate_json(
        media_path.read_text(encoding="utf-8-sig")
    )
    raw_transcript = json.loads(
        transcript_path.read_text(encoding="utf-8-sig")
    )
    verify_language = raw_transcript.get("language") or "pt"
    verify_model_size = raw_transcript.get("model_size") or "large-v3"
    verify_asr_backend = (
        raw_transcript.get("asr_backend") or "faster_whisper"
    )
    verify_hotwords = raw_transcript.get("hotwords_used")
    rms = np.load(rms_path, allow_pickle=False)
    loaded_clips = (
        list(clips)
        if clips is not None
        else _load_atomic_clips(work, raw_transcript)
    )
    if update_mode not in {"replace", "merge"}:
        raise PlannerError(f"unknown update_mode: {update_mode!r}")
    explicit_replace_args = any(
        value is not None
        for value in (
            discard_clip_ids,
            trim_clips,
            confirm_keep_clip_ids,
            confirm_drop_clip_ids,
            confirm_verify_clip_ids,
        )
    )
    plan_path = work / "cut_plan.json"
    effective_update_mode: Literal["replace", "merge"] = update_mode
    if (
        verify_audio
        and plan_path.is_file()
        and update_mode == "replace"
        and not explicit_replace_args
    ):
        effective_update_mode = "merge"

    previous: CutPlan | None = None
    previous_drop: list[int] = []
    previous_keep: list[int] = []
    previous_trims: list[ClipTrim] = []
    previous_confirm_drop: list[int] = []
    previous_confirm_verify: list[int] = []
    if effective_update_mode == "merge" and plan_path.is_file():
        try:
            previous = CutPlan.model_validate_json(
                plan_path.read_text(encoding="utf-8-sig")
            )
        except Exception as exc:
            raise PlannerError(
                f"cannot merge invalid cut_plan.json: {exc}"
            ) from exc
        previous_drop = list(previous.dropped_clip_ids)
        previous_keep = list(previous.confirmed_keep_clip_ids)
        previous_trims = list(previous.applied_trims)
        previous_confirm_drop = list(previous.confirm_drop_clip_ids)
        previous_confirm_verify = list(previous.confirm_verify_clip_ids)
    base_drop = list(
        dict.fromkeys(
            [
                *(
                    list(discard_clip_ids or ())
                    if effective_update_mode == "replace"
                    else ()
                ),
                *previous_drop,
            ]
        )
    )
    base_keep = list(
        dict.fromkeys(
            [
                *(
                    list(confirm_keep_clip_ids or ())
                    if effective_update_mode == "replace"
                    else ()
                ),
                *previous_keep,
            ]
        )
    )
    base_confirm_drop = list(
        dict.fromkeys(
            [
                *(
                    list(confirm_drop_clip_ids or ())
                    if effective_update_mode == "replace"
                    else ()
                ),
                *previous_confirm_drop,
                *add_confirm_drop_clip_ids,
            ]
        )
    )
    base_confirm_verify = list(
        dict.fromkeys(
            [
                *(
                    list(confirm_verify_clip_ids or ())
                    if effective_update_mode == "replace"
                    else ()
                ),
                *previous_confirm_verify,
                *add_confirm_verify_clip_ids,
            ]
        )
    )
    base_trims = (
        list(trim_clips or ())
        if effective_update_mode == "replace"
        else list(previous_trims)
    )
    if remove_trim_clip_ids:
        removed_trims = set(remove_trim_clip_ids)
        base_trims = [
            trim
            for trim in base_trims
            if trim.clip_id not in removed_trims
        ]
    base_trims = _upsert_clip_trims(base_trims, add_trim_clips)
    incoming_ranges = list(discard_ranges or ())
    previous_ranges: list[DiscardRange] = []
    if effective_update_mode == "merge" and previous is not None:
        for item in previous.applied_discard_ranges:
            if not isinstance(item, dict):
                continue
            candidate_payload = {
                key: item[key]
                for key in (
                    "start_sec",
                    "end_sec",
                    "start_sample",
                    "end_sample",
                    "reason",
                )
                if key in item and item[key] is not None
            }
            try:
                previous_ranges.append(
                    DiscardRange.model_validate(candidate_payload)
                )
            except ValueError:
                continue
        previous_ranges.extend(
            DiscardRange(
                start_sample=item.source_in_sample,
                end_sample=item.source_out_sample,
                reason="range",
            )
            for item in previous.removed_segments
            if item.reason == "range"
        )
    seen_ranges: set[tuple[int, int]] = set()
    resolved_discard_ranges: list[DiscardRange] = []
    for item in [*previous_ranges, *incoming_ranges]:
        key = item.to_samples()
        if key in seen_ranges:
            continue
        seen_ranges.add(key)
        resolved_discard_ranges.append(item)
    hf_rms: np.ndarray | None = None
    planning_clips = loaded_clips
    aligned_clip_ids: list[int] = []
    aligner_error: str | None = None
    skipped_tokenless: list[int] = []
    if align_scope not in {"trimmed", "all_kept", "risky", "none"}:
        raise PlannerError(f"unknown align_scope: {align_scope!r}")
    _exclude_align = set(base_drop) | set(add_discard_clip_ids)
    if auto_drop_hallucinations:
        _exclude_align |= {
            clip.clip_id
            for clip in loaded_clips
            if "HALLUCINATION" in (clip.flags or [])
        }
    _exclude_align -= set(remove_discard_clip_ids)
    _exclude_align -= set(base_keep)
    _exclude_align -= set(add_confirm_keep_clip_ids)
    if align_scope != "none":
        (
            planning_clips,
            aligned_clip_ids,
            aligner_error,
            hf_rms,
            skipped_tokenless,
        ) = planner_build._align_planning_clips(
            loaded_clips,
            base_trims,
            work=work,
            align_scope=(
                "all_kept"
                if align_scope == "all_kept"
                else "trimmed"
            ),
            dry_run=dry_run,
            verify_language=verify_language,
            exclude_clip_ids=frozenset(_exclude_align),
        )
    _build_kwargs: dict[str, Any] = {
        "media": media,
        "clips": planning_clips,
        "rms_db_10ms": rms,
        "discard_clip_ids": base_drop,
        "confirm_keep_clip_ids": base_keep,
        "add_discard_clip_ids": add_discard_clip_ids,
        "remove_discard_clip_ids": remove_discard_clip_ids,
        "add_confirm_keep_clip_ids": add_confirm_keep_clip_ids,
        "confirm_drop_clip_ids": base_confirm_drop,
        "confirm_verify_clip_ids": base_confirm_verify,
        "discard_ranges": resolved_discard_ranges,
        "aggressiveness": aggressiveness,
        "cut_mode": cut_mode,
        "cut_offset_ms": cut_offset_ms,
        "handle_check": handle_check,
        "max_pause_ms": max_pause_ms,
        "min_silence_ms": min_silence_ms,
        "pad_before_ms": pad_before_ms,
        "pad_after_ms": pad_after_ms,
        "crossfade_ms": crossfade_ms,
        "auto_drop_hallucinations": auto_drop_hallucinations,
        "auto_drop_retakes": auto_drop_retakes,
        "trim_clips": base_trims,
        "hf_rms_db_10ms": hf_rms,
        "aligned_clip_ids": aligned_clip_ids,
    }
    build = _build_clip_plan(**_build_kwargs)
    build.plan = build.plan.model_copy(
        update={
            "aligner_error": aligner_error,
            "skipped_tokenless_clip_ids": list(skipped_tokenless),
        }
    )
    if auto_apply_safe_actions:
        build = planner_build._auto_apply_and_realign(
            build,
            build_kwargs=_build_kwargs,
            base_drop=list(base_drop),
            base_trims=list(base_trims),
            planning_clips=planning_clips,
            work=work,
            verify_language=verify_language,
            dry_run=dry_run,
            aligner_error=aligner_error,
            skipped_tokenless=list(skipped_tokenless),
        )
        planning_clips = build.clips or planning_clips
    if inspect_long_gaps:
        build.plan = _probe_long_silent_gaps(
            build.plan,
            work,
            dry_run=dry_run,
        )
    if verify_audio and not dry_run:
        wav_path = work / "analysis_16k.wav"
        if not wav_path.is_file():
            raise PlannerError(
                "analysis_16k.wav required for verify_audio=True"
            )
        build = planner_build._verify_and_converge(
            build, _build_kwargs, work, rms, loaded_clips,
            force_verify=force_verify, verify_language=verify_language,
            verify_model_size=verify_model_size,
            verify_asr_backend=verify_asr_backend,
            verify_hotwords=verify_hotwords,
            verify_model_factory=verify_model_factory,
            converge=auto_apply_safe_actions or auto_drop_retakes,
            base_drop=base_drop, base_trims=base_trims,
            aligner_error=aligner_error,
            skipped_tokenless=skipped_tokenless,
        )
    applied_range_entries: list[dict[str, object]] = []
    seen_applied_ranges: set[tuple[int, int]] = set()
    for discard_range in resolved_discard_ranges:
        start_sample, end_sample = discard_range.to_samples()
        reason_value = str(discard_range.reason or "manual_range")
        range_key = (int(start_sample), int(end_sample))
        if range_key in seen_applied_ranges:
            continue
        seen_applied_ranges.add(range_key)
        applied_range_entries.append(
            {
                "start_sample": int(start_sample),
                "end_sample": int(end_sample),
                "start_sec": round(start_sample / 48000.0, 6),
                "end_sec": round(end_sample / 48000.0, 6),
                # vf-cut samples are 48 kHz (SAMPLE_RATE in models).
                "reason": reason_value,
            }
        )
    effective_review_patch = review_patch_path or (
        previous.review_patch_path if previous is not None else ""
    )
    effective_review_patch_sha256 = review_patch_sha256 or (
        previous.review_patch_sha256 if previous is not None else ""
    )
    effective_revision_origin = revision_origin or (
        previous.revision_origin if previous is not None else ""
    )
    if not effective_revision_origin and applied_range_entries:
        effective_revision_origin = "discard_ranges"
    build.plan = build.plan.model_copy(
        update={
            "applied_discard_ranges": applied_range_entries,
            "review_patch_path": str(effective_review_patch or ""),
            "review_patch_sha256": str(effective_review_patch_sha256 or ""),
            "revision_origin": str(effective_revision_origin or ""),
        }
    )
    build.plan = _plan_with_gate_fields(build.plan)
    if not dry_run:
        _write_outputs(
            work,
            build,
            language=verify_language,
        )
        _write_clip_csv(work, build.plan)
        _write_clip_review_artifacts(
            work,
            build.plan,
            build.clips or loaded_clips,
            auto_retake_ids=build.auto_retake_ids,
        )
    return build.plan
