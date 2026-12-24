"""Shared cache and plan-state helpers for vf-cut planning."""

from __future__ import annotations

import json
import os
import shutil
from collections.abc import Callable
from pathlib import Path
from uuid import uuid4

from vf_core.contracts import write_json_atomic
from vf_core.video_cache import (
    compute_video_fingerprint,
    is_shared_cache_disabled,
    resolve_video_cache_dir,
)

from .media import probe_gap_visual_motion
from .models import CutPlan, LongSilentGap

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
    try:
        if destination.is_file():
            source_stat = source.stat()
            destination_stat = destination.stat()
            if (
                source_stat.st_size == destination_stat.st_size
                and source_stat.st_mtime_ns
                == destination_stat.st_mtime_ns
            ):
                return
    except OSError:
        pass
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


def _probe_long_silent_gaps(
    plan: CutPlan,
    work_dir: Path,
    *,
    dry_run: bool = False,
    probe_fn: Callable[..., tuple[float | None, str]] | None = None,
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
            probe = probe_fn or probe_gap_visual_motion
            score, kind = probe(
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
        write_json_atomic(cache_path, payload)
    return result


def _plan_verify_passed(plan: CutPlan) -> bool:
    from . import verify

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
