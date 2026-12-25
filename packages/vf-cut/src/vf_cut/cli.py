"""Thin command-line entrypoint for vf-cut."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import time
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

from pydantic import ValidationError
from vf_core.contracts import (
    DecupEngine,
    EditedTranscript,
    JobState,
    MediaInputSpec,
    read_json_model,
    write_json_atomic,
)
from vf_core.decup_protocol import (
    DECUP_PROFILE_PRESETS,
    DecupHealth,
    DecupRequest,
    DecupResult,
)
from vf_core.env import configure_clean_cli, load_json_arg
from vf_core.envelope import canonical_final_kdenlive_path
from vf_core.kdenlive import validate_kdenlive_file
from vf_core.video_cache import compute_video_fingerprint
from vf_core.workspace import ensure_project_layout

# Suppress third-party import-time warnings (FastMCP/authlib below)
# before they can reach stderr; main() re-applies the same setup.
configure_clean_cli()

from . import __version__, asr, nle, planner, planner_build  # noqa: E402
from .mcp_server import (  # noqa: E402
    ExportTarget,
    _analyze_impl,
    _bridge_export_artifacts,
    _export_impl,
    _health_impl,
    _load_plan,
    _locate_phrase_impl,
    _plan_impl,
    _reuse_or_status_impl,
    _transcript_impl,
)
from .models import AtomicClip, CutPlan  # noqa: E402

_ENGINE: DecupEngine = "vf_cut"


def _json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2)


def _parse_json(value: str, label: str) -> Any:
    try:
        return load_json_arg(value)
    except FileNotFoundError:
        raise
    except (ValueError, OSError) as exc:
        raise ValueError(f"{label} must be valid JSON: {exc}") from exc


def _parse_json_items(value: str, label: str) -> list[Any]:
    parsed = _parse_json(value, label)
    if isinstance(parsed, list):
        return parsed
    return [parsed]


def _patch_int_list(value: object, label: str) -> list[int]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise ValueError(f"invalid_review_patch:{label}")
    result: list[int] = []
    for item in value:
        if isinstance(item, bool) or not isinstance(item, int) or item < 0:
            raise ValueError(f"invalid_review_patch:{label}")
        if item not in result:
            result.append(item)
    return result


def _patch_dict_list(value: object, label: str) -> list[dict[str, object]]:
    if value is None:
        return []
    if isinstance(value, dict):
        return [dict(value)]
    if not isinstance(value, list) or any(not isinstance(item, dict) for item in value):
        raise ValueError(f"invalid_review_patch:{label}")
    return [dict(item) for item in value]


def _known_clip_ids(work: Path) -> set[int]:
    for name in ("clips.json", "transcript.json"):
        path = work / name
        if not path.is_file():
            continue
        try:
            payload = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            continue
        raw = payload.get("clips") if isinstance(payload, dict) else payload
        if not isinstance(raw, list):
            continue
        ids: set[int] = set()
        for item in raw:
            if not isinstance(item, dict):
                continue
            clip_id = item.get("clip_id")
            if isinstance(clip_id, int) and not isinstance(clip_id, bool) and clip_id >= 0:
                ids.add(clip_id)
        if ids:
            return ids
    plan_path = work / "cut_plan.json"
    if plan_path.is_file():
        try:
            payload = json.loads(plan_path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            return set()
        if isinstance(payload, dict):
            ids = set()
            dropped = payload.get("dropped_clip_ids")
            if isinstance(dropped, list):
                ids.update(
                    item for item in dropped if isinstance(item, int) and not isinstance(item, bool)
                )
            segments = payload.get("segments")
            if isinstance(segments, list):
                for item in segments:
                    if not isinstance(item, dict):
                        continue
                    try:
                        ids.add(int(str(item.get("clip_id"))))
                    except (TypeError, ValueError):
                        continue
            return ids
    return set()


def _parse_review_patch(
    raw: str,
    work_dir: str | Path,
) -> dict[str, object]:
    payload = _parse_json(raw, "--review-patch")
    if not isinstance(payload, dict):
        raise ValueError("invalid_review_patch:not_object")
    drop_ids = _patch_int_list(payload.get("drop_clip_ids"), "drop_clip_ids")
    for alias in ("add_discard_clip_ids",):
        for item in _patch_int_list(payload.get(alias), alias):
            if item not in drop_ids:
                drop_ids.append(item)
    trim_clips = _patch_dict_list(payload.get("trim_clips"), "trim_clips")
    for alias in ("add_trim_clips",):
        trim_clips.extend(_patch_dict_list(payload.get(alias), alias))
    discard_ranges = _patch_dict_list(payload.get("discard_ranges"), "discard_ranges")
    confirm_drop = _patch_int_list(payload.get("confirm_drop_clip_ids"), "confirm_drop_clip_ids")
    for alias in ("add_confirm_drop_clip_ids",):
        for item in _patch_int_list(payload.get(alias), alias):
            if item not in confirm_drop:
                confirm_drop.append(item)
    confirm_verify = _patch_int_list(
        payload.get("confirm_verify_clip_ids"),
        "confirm_verify_clip_ids",
    )
    for alias in ("add_confirm_verify_clip_ids",):
        for item in _patch_int_list(payload.get(alias), alias):
            if item not in confirm_verify:
                confirm_verify.append(item)
    confirm_keep = _patch_int_list(payload.get("confirm_keep_clip_ids"), "confirm_keep_clip_ids")
    for alias in ("add_confirm_keep_clip_ids",):
        for item in _patch_int_list(payload.get(alias), alias):
            if item not in confirm_keep:
                confirm_keep.append(item)
    known_ids = _known_clip_ids(Path(work_dir))
    for label, values in (
        ("drop_clip_ids", drop_ids),
        ("confirm_drop_clip_ids", confirm_drop),
        ("confirm_verify_clip_ids", confirm_verify),
        ("confirm_keep_clip_ids", confirm_keep),
    ):
        del label
        for clip_id in values:
            if known_ids and clip_id not in known_ids:
                raise ValueError(f"invalid_clip_id:{clip_id}")
    drop_set = set(drop_ids)
    trim_ids: list[int] = []
    for item in trim_clips:
        clip_id = item.get("clip_id")
        if isinstance(clip_id, bool) or not isinstance(clip_id, int) or clip_id < 0:
            raise ValueError("invalid_review_patch:trim_clip_id")
        if known_ids and clip_id not in known_ids:
            raise ValueError(f"invalid_clip_id:{clip_id}")
        if clip_id in drop_set:
            raise ValueError(f"conflicting_clip_action:{clip_id}")
        trim_ids.append(clip_id)
    update_mode = payload.get("update_mode")
    return {
        "drop_clip_ids": drop_ids,
        "trim_clips": trim_clips,
        "discard_ranges": discard_ranges,
        "confirm_drop_clip_ids": confirm_drop,
        "confirm_verify_clip_ids": confirm_verify,
        "confirm_keep_clip_ids": confirm_keep,
        "update_mode": (update_mode if update_mode in {"merge", "replace"} else None),
        "trim_clip_ids": trim_ids,
    }


def _restore_plan_snapshot(
    plan_path: Path,
    snapshot: bytes | None,
) -> None:
    if snapshot is None:
        plan_path.unlink(missing_ok=True)
        return
    plan_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = plan_path.with_name(f".{plan_path.name}.{uuid4().hex}.tmp")
    try:
        temporary.write_bytes(snapshot)
        os.replace(temporary, plan_path)
    finally:
        temporary.unlink(missing_ok=True)


def _review_patch_diff(
    work: Path,
    patch: Mapping[str, object],
    before: Mapping[str, object],
    after: Mapping[str, object],
) -> dict[str, object]:
    keys = (
        "dropped_clip_ids",
        "applied_trims",
        "confirmed_keep_clip_ids",
        "confirm_drop_clip_ids",
        "confirm_verify_clip_ids",
        "removed_segments",
    )
    before_subset = {key: before.get(key) for key in keys}
    after_subset = {key: after.get(key) for key in keys}
    changed = {
        key: {"before": before_subset[key], "after": after_subset[key]}
        for key in keys
        if before_subset[key] != after_subset[key]
    }
    return {
        "work_dir": str(work.resolve()),
        "dry_run": True,
        "patch": dict(patch),
        "before": before_subset,
        "after": after_subset,
        "changed": changed,
    }


def _parse_output_names(values: list[str]) -> dict[str, str]:
    names: dict[str, str] = {}
    for value in values:
        target, separator, name = value.partition("=")
        if not separator or not target or not name:
            raise ValueError("--output-name must use TARGET=NAME")
        names[target] = name
    return names


def _resolve_review_patch_path(raw: str | None) -> str:
    if not raw:
        return ""
    text = str(raw).strip()
    if text.startswith("@"):
        text = text[1:]
    if not text:
        return ""
    candidate = Path(text).expanduser()
    return str(candidate.resolve()) if candidate.is_file() else ""


def _archive_applied_review_patch(
    work_dir: str | Path,
    raw_arg: str,
    parsed_patch: Mapping[str, object],
) -> tuple[str, str]:
    """Persist an immutable applied copy without touching the original patch."""
    text = str(raw_arg or "").strip()
    if text.startswith("@"):
        text = text[1:].strip()
    candidate = Path(text).expanduser() if text else None
    if candidate is not None and candidate.is_file():
        data = candidate.read_bytes()
    else:
        data = json.dumps(
            dict(parsed_patch),
            ensure_ascii=False,
            sort_keys=True,
            indent=2,
        ).encode("utf-8")
    digest = hashlib.sha256(data).hexdigest()
    archive_dir = Path(work_dir) / "review_patches"
    archive_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    target = archive_dir / f"review_patch_{stamp}_{digest[:8]}.applied.json"
    suffix = 2
    while target.exists():
        target = archive_dir / f"review_patch_{stamp}_{digest[:8]}_{suffix}.applied.json"
        suffix += 1
    temporary = archive_dir / f".{target.name}.{uuid4().hex}.tmp"
    try:
        temporary.write_bytes(data)
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)
    return str(target.resolve()), digest


def _analyze_cut_with_cache(
    video_path: str,
    work_dir: str = "",
    *args: Any,
    **kwargs: Any,
) -> dict[str, Any]:
    video = Path(video_path).expanduser().resolve()
    work_text = str(work_dir or "")
    language = str(kwargs.get("language") or (args[0] if len(args) > 0 else "pt"))
    model_size = str(kwargs.get("model_size") or (args[1] if len(args) > 1 else "large-v3"))
    asr_backend = str(kwargs.get("asr_backend") or (args[4] if len(args) > 4 else "faster_whisper"))
    hydrated = False
    if work_text.strip():
        hydrated = planner.hydrate_cut_analysis_cache(
            Path(work_text).expanduser().resolve(),
            video,
            language=language,
            model_size=model_size,
            asr_backend=asr_backend,
        )
    else:
        hydrated = planner.shared_cut_cache_ready(
            video,
            language=language,
            model_size=model_size,
            asr_backend=asr_backend,
        )
    result = _analyze_impl(video_path, work_dir, *args, **kwargs)
    if not isinstance(result, Mapping):
        return {}
    payload = dict(result)
    if payload.get("ok") is True:
        actual_raw = str(payload.get("work_dir") or work_text or "")
        if actual_raw:
            planner.mirror_cut_analysis_cache(
                Path(actual_raw).expanduser().resolve(),
                video,
                language=str(payload.get("language") or language),
                model_size=str(payload.get("model_size") or model_size),
                asr_backend=str(payload.get("asr_backend") or asr_backend),
            )
        analysis_hit = bool(
            hydrated
            or payload.get("analysis_cache_hit")
            or payload.get("cached")
            or payload.get("reused_from_shared_cache")
        )
        asr_hit = bool(
            hydrated
            or payload.get("asr_cache_hit")
            or payload.get("reused_from_shared_cache")
            or payload.get("cached")
        )
        payload["analysis_cache_hit"] = analysis_hit
        payload["asr_cache_hit"] = asr_hit
        payload["decup_cache_hit"] = bool(payload.get("decup_cache_hit") or analysis_hit)
    return payload


def _merge_plan_metadata(
    work: Path,
    plan_payload: Mapping[str, Any],
    updates: Mapping[str, object],
) -> dict[str, Any]:
    payload = dict(plan_payload)
    payload.update(updates)
    plan_path = work / "cut_plan.json"
    if not plan_path.is_file():
        return payload
    try:
        raw = json.loads(plan_path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return payload
    if not isinstance(raw, dict):
        return payload
    changed = False
    for key, value in updates.items():
        if raw.get(key) != value:
            raw[key] = value
            changed = True
    if changed:
        write_json_atomic(plan_path, raw)
    return payload


def _failed_protocol_result(error_code: str) -> DecupResult:
    return DecupResult(
        ok=False,
        engine=_ENGINE,
        status="failed",
        job_state_path="",
        base_timeline_path="",
        edited_transcript_path="",
        aligned_words_path="",
        audio_envelope_path="",
        kdenlive_path="",
        metrics={},
        error_code=error_code,
    )


def _as_int(value: object) -> int:
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, (int, float)):
        return int(value)
    return 0


def _as_float(value: object) -> float:
    if isinstance(value, bool):
        return float(value)
    if isinstance(value, (int, float)):
        return float(value)
    return 0.0


def _aligned_words_path(work: Path) -> str:
    candidate = work / "aligned_words.json"
    return str(candidate.resolve()) if candidate.is_file() else ""


def _kdenlive_path_from_source(source: Mapping[str, object]) -> str:
    direct = str(source.get("kdenlive_final_path") or "")
    if direct:
        return direct
    outputs = source.get("outputs")
    if isinstance(outputs, list):
        for item in outputs:
            if not isinstance(item, dict) or item.get("target") != "kdenlive":
                continue
            path = str(item.get("final_path") or item.get("path") or "")
            if path:
                return path
    return ""


def _paths_from_source(source: Mapping[str, object], work: Path) -> dict[str, str]:
    edited = str(source.get("edited_transcript_path") or "")
    if not edited:
        candidate = work / "edited_transcript.json"
        if candidate.is_file():
            edited = str(candidate.resolve())
    return {
        "job_state_path": str(source.get("job_state_path") or ""),
        "base_timeline_path": str(source.get("base_timeline_path") or ""),
        "edited_transcript_path": edited,
        "aligned_words_path": _aligned_words_path(work),
        "audio_envelope_path": str(source.get("audio_envelope_path") or ""),
        "kdenlive_path": _kdenlive_path_from_source(source),
    }


def _plan_cli_payload(payload: dict[str, object]) -> dict[str, object]:
    actions = payload.get("auto_applied_actions")
    if isinstance(actions, list):
        payload["auto_applied_actions"] = list(actions)
    elif payload.get("ok") is True:
        payload["auto_applied_actions"] = []
    return payload


def _review_bridge(work: Path, output_arg: str) -> dict[str, object]:
    output = Path(output_arg).expanduser().resolve() if output_arg.strip() else work / "exports"
    try:
        plan = _load_plan(work)
        return _bridge_export_artifacts(work, output, plan, [])
    except (OSError, ValueError):
        return {}


def _fallback_review_job_state(work: Path, request: DecupRequest) -> str:
    output = (
        Path(request.output_dir).expanduser().resolve()
        if request.output_dir.strip()
        else work / "exports"
    )
    output.mkdir(parents=True, exist_ok=True)
    video_abs = str(Path(request.video_path).expanduser().resolve())
    edited = work / "edited_transcript.json"
    aligned = work / "aligned_words.json"
    job = JobState(
        job_id=work.name or "job",
        project_dir=str(output),
        source_video=video_abs,
        edited_transcript_path=str(edited.resolve()) if edited.is_file() else "",
        cut_aligned_words_path=str(aligned.resolve()) if aligned.is_file() else "",
        decup_engine=_ENGINE,
        aspect_preset=request.aspect_preset,
        inputs=[MediaInputSpec(path=video_abs, role="a_roll")],
    )
    job_path = work / "job_state.json"
    write_json_atomic(job_path, job)
    return str(job_path.resolve())


def _annotate_job_state(
    job_state_path: str,
    work: Path,
    request: DecupRequest,
) -> None:
    if not job_state_path:
        return
    target = Path(job_state_path)
    if not target.is_file():
        return
    job = read_json_model(target, JobState)
    video_abs = str(Path(request.video_path).expanduser().resolve())
    inputs = job.inputs or [MediaInputSpec(path=video_abs, role="a_roll")]
    updated = job.model_copy(
        update={
            "decup_engine": _ENGINE,
            "aspect_preset": request.aspect_preset,
            "inputs": inputs,
        }
    )
    write_json_atomic(target, updated)
    work_job = work / "job_state.json"
    if work_job.is_file() and work_job.resolve() != target.resolve():
        write_json_atomic(work_job, updated)


def _kdenlive_valid(path: str) -> int:
    if not path:
        return 0
    target = Path(path)
    if not target.is_file():
        return 0
    try:
        payload = validate_kdenlive_file(target)
    except (OSError, ValueError):
        return 0
    return 1 if payload.get("ok") is True else 0


def _source_duration_sec(
    plan_payload: Mapping[str, object],
    work: Path | None,
) -> float:
    for key in ("source_duration_sec", "source_duration"):
        value = plan_payload.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool) and float(value) > 0.0:
            return float(value)
    if work is None:
        return 0.0
    media_path = work / "media.json"
    if not media_path.is_file():
        return 0.0
    try:
        media = json.loads(media_path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return 0.0
    if not isinstance(media, Mapping):
        return 0.0
    for key in ("duration_sec", "source_duration_sec"):
        value = media.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool) and float(value) > 0.0:
            return float(value)
    return 0.0


def _cut_count(plan_payload: Mapping[str, object]) -> int:
    direct = plan_payload.get("cut_count")
    if isinstance(direct, (int, float)) and not isinstance(direct, bool) and int(direct) >= 0:
        return int(direct)
    removed = plan_payload.get("removed_segments")
    if isinstance(removed, list):
        return len(removed)
    segments = plan_payload.get("segments")
    if isinstance(segments, list):
        return max(0, len(segments) - 1)
    return 0


def _build_protocol_metrics(
    plan_payload: Mapping[str, object],
    edited_transcript_path: str,
    kdenlive_path: str,
    elapsed_sec: float,
    *,
    work: Path | None = None,
) -> dict[str, float | int]:
    kept_words = 0
    transcript_edited_sec = 0.0
    transcript_source_end_sec = 0.0
    if edited_transcript_path:
        try:
            text = Path(edited_transcript_path).read_text(encoding="utf-8-sig")
            transcript = EditedTranscript.model_validate_json(text)
            kept_words = sum(len(sentence.words) for sentence in transcript.sentences)
            transcript_edited_sec = max(0.0, float(transcript.edited_duration_sec))
            transcript_source_end_sec = max(
                (float(sentence.source_end_sec) for sentence in transcript.sentences),
                default=0.0,
            )
        except (OSError, ValidationError, ValueError):
            kept_words = 0
    edited_sec = _as_float(plan_payload.get("edited_duration_sec"))
    if edited_sec <= 0.0:
        edited_sec = transcript_edited_sec
    source_sec = _source_duration_sec(plan_payload, work)
    if source_sec <= 0.0:
        source_sec = max(transcript_source_end_sec, edited_sec)
    if source_sec <= 0.0:
        source_sec = edited_sec
    removed_sec = max(0.0, source_sec - edited_sec)
    raw_ratio = plan_payload.get("speech_ratio")
    if isinstance(raw_ratio, (int, float)) and not isinstance(raw_ratio, bool):
        speech_ratio = max(0.0, min(1.0, float(raw_ratio)))
    elif source_sec > 0.0:
        speech_ratio = max(0.0, min(1.0, edited_sec / source_sec))
    else:
        speech_ratio = 0.0
    return {
        "source_duration_sec": round(source_sec, 6),
        "edited_duration_sec": round(edited_sec, 6),
        "removed_sec": round(removed_sec, 6),
        "cut_count": _cut_count(plan_payload),
        "speech_ratio": round(speech_ratio, 6),
        "segment_count": _as_int(plan_payload.get("segment_count")),
        "kept_word_count": kept_words,
        "kdenlive_valid": _kdenlive_valid(kdenlive_path),
        "elapsed_sec": round(elapsed_sec, 3),
    }


def _health_payload(payload: Mapping[str, object]) -> dict[str, Any]:
    health = DecupHealth(
        ok=payload.get("ok") is True,
        engine=_ENGINE,
        version=str(payload.get("package_version") or __version__),
        protocol_version=str(payload.get("protocol_version") or "1.0"),
        details=dict(payload),
    )
    return health.model_dump(mode="json")


def _export_error_code(export: Mapping[str, object]) -> str:
    direct = export.get("error_code")
    if isinstance(direct, str) and direct:
        return direct
    outputs = export.get("outputs")
    if isinstance(outputs, list):
        for item in outputs:
            if not isinstance(item, dict) or item.get("ok") is True:
                continue
            code = item.get("error_code")
            if isinstance(code, str) and code:
                return code
    return "export_failed"


def _stored_video_fingerprints(
    work: Path,
    output_dir: str,
) -> list[str]:
    candidates: list[Path] = [
        work / "job_state.json",
        work / "manifest.json",
    ]
    if output_dir.strip():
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


def _plan_matches_video_fingerprint(
    work: Path,
    video: Path,
    output_dir: str,
) -> bool:
    plan_path = work / "cut_plan.json"
    if not plan_path.is_file():
        return False
    try:
        plan_payload = json.loads(plan_path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return False
    if not isinstance(plan_payload, dict):
        return False
    media: dict[str, object] = {}
    media_path = work / "media.json"
    if media_path.is_file():
        try:
            loaded_media = json.loads(media_path.read_text(encoding="utf-8-sig"))
            if isinstance(loaded_media, dict):
                media = loaded_media
        except (OSError, ValueError):
            media = {}
    expected_source = Path(str(media.get("path") or video)).expanduser()
    raw_source = str(plan_payload.get("source_path") or "")
    if not raw_source:
        return False
    plan_source = Path(raw_source).expanduser()
    try:
        if plan_source.resolve() != expected_source.resolve():
            return False
    except OSError:
        return False
    plan_media = plan_payload.get("media")
    if media and isinstance(plan_media, dict):
        for key in ("width", "height", "fps_num", "fps_den", "total_frames"):
            if plan_media.get(key) != media.get(key):
                return False
    source_file = plan_source if plan_source.is_file() else video
    if not source_file.is_file():
        return False
    try:
        current_fingerprint = compute_video_fingerprint(source_file)
    except OSError:
        return False
    stored = _stored_video_fingerprints(work, output_dir)
    if stored and any(item != current_fingerprint for item in stored):
        return False
    return True


_PROFILE_CHOICES = ("relaxed", "balanced", "tight")


def _existing_plan_profile(work_dir: str | Path) -> str | None:
    plan_path = Path(work_dir) / "cut_plan.json"
    if not plan_path.is_file():
        return None
    try:
        payload = json.loads(plan_path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, json.JSONDecodeError):
        return None
    if not isinstance(payload, dict):
        return None
    raw = payload.get("profile_used") or payload.get("aggressiveness")
    return str(raw) if raw in _PROFILE_CHOICES else None


def _resolve_plan_aggressiveness(
    work_dir: str | Path,
    requested: str | None,
    update_mode: str,
) -> str:
    if requested in _PROFILE_CHOICES:
        return str(requested)
    if update_mode == "merge":
        existing = _existing_plan_profile(work_dir)
        if existing is not None:
            return existing
    return "balanced"


def _fallback_blocking_reasons(
    plan_payload: Mapping[str, object],
) -> list[str]:
    reasons: list[str] = []
    if plan_payload.get("aligner_error"):
        reasons.append("aligner_error")
    if plan_payload.get("repetition_gate_passed") is False:
        reasons.append("repetition_gate_failed")
    residual = plan_payload.get("residual_repetitions")
    if isinstance(residual, list) and residual:
        reasons.append(f"residual_repetitions={len(residual)}")
    destructive = plan_payload.get("destructive_drop_warnings")
    if isinstance(destructive, list) and destructive:
        reasons.append("destructive_drop_unconfirmed")
    pending_heard = plan_payload.get("pending_heard_repetitions")
    if isinstance(pending_heard, list) and pending_heard:
        reasons.append(f"heard_repetitions={len(pending_heard)}")
    summary = plan_payload.get("verify_summary")
    if isinstance(summary, Mapping):
        dead_count = summary.get("dead_silences_count")
        dead_list = summary.get("dead_silences")
        if (
            isinstance(dead_count, (int, float))
            and not isinstance(dead_count, bool)
            and dead_count > 0
        ) or (isinstance(dead_list, list) and dead_list):
            count = (
                int(dead_count)
                if isinstance(dead_count, (int, float))
                and not isinstance(dead_count, bool)
                and dead_count > 0
                else len(dead_list)
                if isinstance(dead_list, list)
                else 0
            )
            reasons.append(f"dead_silences={count}")
        heard_count = summary.get("heard_repetitions_count")
        heard_list = summary.get("heard_repetitions")
        if (
            isinstance(heard_count, (int, float))
            and not isinstance(heard_count, bool)
            and heard_count > 0
        ) or (isinstance(heard_list, list) and heard_list):
            count = (
                int(heard_count)
                if isinstance(heard_count, (int, float))
                and not isinstance(heard_count, bool)
                and heard_count > 0
                else len(heard_list)
                if isinstance(heard_list, list)
                else 0
            )
            if not any(item.startswith("heard_repetitions=") for item in reasons):
                reasons.append(f"heard_repetitions={count}")
    if not reasons:
        if plan_payload.get("verify_passed") is False:
            reasons.append("verify_not_passed")
        elif plan_payload.get("export_blocked") is True or str(
            plan_payload.get("status") or ""
        ) in {"needs_review", "needs_confirmation", "needs_cleanup"}:
            reasons.append("needs_review")
    return reasons


def _protocol_plan_details(
    plan_payload: Mapping[str, object],
    work: Path,
) -> tuple[list[str], str, str, str]:
    raw_blocking = plan_payload.get("blocking_reasons")
    blocking_reasons = (
        [str(item) for item in raw_blocking if str(item)] if isinstance(raw_blocking, list) else []
    )
    if not blocking_reasons and (
        plan_payload.get("export_blocked") is True
        or plan_payload.get("verify_passed") is False
        or str(plan_payload.get("status") or "")
        in {"needs_review", "needs_confirmation", "needs_cleanup"}
    ):
        blocking_reasons = _fallback_blocking_reasons(plan_payload)
    raw_plan_path = plan_payload.get("plan_path")
    plan_path = (
        raw_plan_path
        if isinstance(raw_plan_path, str) and raw_plan_path
        else str((work / "cut_plan.json").resolve())
    )
    verify_report_path = ""
    verify_script_path = ""
    summary = plan_payload.get("verify_summary")
    if isinstance(summary, Mapping):
        raw_report = summary.get("verify_report_path")
        if isinstance(raw_report, str) and raw_report:
            verify_report_path = raw_report
        raw_script = summary.get("verify_script_path")
        if isinstance(raw_script, str) and raw_script:
            verify_script_path = raw_script
    if not verify_report_path:
        verify_report_path = str((work / "verify_report.json").resolve())
    if not verify_script_path:
        verify_script_path = str((work / "verify_script.md").resolve())
    return (
        blocking_reasons,
        plan_path,
        verify_report_path,
        verify_script_path,
    )


def _top_pending_clips(
    plan_payload: Mapping[str, object],
    limit: int = 5,
) -> list[dict[str, object]]:
    entries: list[dict[str, object]] = []
    seen: set[str] = set()

    def _add(clip_id: object, reason: str) -> None:
        if len(entries) >= limit or clip_id is None:
            return
        key = str(clip_id)
        if key in seen:
            return
        seen.add(key)
        entries.append({"clip_id": clip_id, "reason": reason})

    residuals = plan_payload.get("residual_repetitions")
    if isinstance(residuals, list):
        for item in residuals:
            if not isinstance(item, Mapping):
                continue
            sentence_ids = item.get("sentence_ids")
            clip_id: object = None
            if isinstance(sentence_ids, list) and sentence_ids:
                clip_id = sentence_ids[0]
            _add(
                clip_id,
                str(item.get("kind") or "residual_repetition"),
            )
            if len(entries) >= limit:
                break
    warnings = plan_payload.get("destructive_drop_warnings")
    if isinstance(warnings, list):
        for item in warnings:
            if not isinstance(item, Mapping):
                continue
            reason = str(item.get("reason") or "destructive_drop_unconfirmed")
            _add(item.get("clip_id"), reason)
            if len(entries) >= limit:
                break
    pending_heard = plan_payload.get("pending_heard_repetitions")
    if isinstance(pending_heard, list):
        for item in pending_heard:
            if not isinstance(item, Mapping):
                continue
            clip_ids = item.get("clip_ids")
            clip_id = clip_ids[0] if isinstance(clip_ids, list) and clip_ids else None
            _add(
                clip_id,
                str(item.get("kind") or "verify_heard_repetition"),
            )
            if len(entries) >= limit:
                break
    return entries[:limit]


def _review_summary(
    plan_payload: Mapping[str, object],
    work: Path,
) -> dict[str, object]:
    saved_plan_path = work / "cut_plan.json"
    saved_plan: Mapping[str, object] = {}
    if saved_plan_path.is_file():
        try:
            loaded_plan = json.loads(saved_plan_path.read_text(encoding="utf-8-sig"))
            if isinstance(loaded_plan, Mapping):
                saved_plan = loaded_plan
        except (OSError, ValueError):
            saved_plan = {}
    applied_ranges = plan_payload.get("applied_discard_ranges")
    if not isinstance(applied_ranges, list):
        applied_ranges = saved_plan.get("applied_discard_ranges")
    plan_metadata = {
        "review_patch_path": str(
            plan_payload.get("review_patch_path") or saved_plan.get("review_patch_path") or ""
        ),
        "review_patch_sha256": str(
            plan_payload.get("review_patch_sha256") or saved_plan.get("review_patch_sha256") or ""
        ),
        "revision_origin": str(
            plan_payload.get("revision_origin") or saved_plan.get("revision_origin") or ""
        ),
        "applied_discard_ranges": (applied_ranges if isinstance(applied_ranges, list) else []),
        "analysis_cache_hit": bool(
            plan_payload.get("analysis_cache_hit", False)
            or saved_plan.get("analysis_cache_hit", False)
        ),
        "asr_cache_hit": bool(
            plan_payload.get("asr_cache_hit", False) or saved_plan.get("asr_cache_hit", False)
        ),
        "decup_cache_hit": bool(
            plan_payload.get("decup_cache_hit", False) or saved_plan.get("decup_cache_hit", False)
        ),
    }
    (
        blocking_reasons,
        plan_path,
        verify_report_path,
        verify_script_path,
    ) = _protocol_plan_details(plan_payload, work)
    residual = plan_payload.get("residual_repetitions")
    pending_heard = plan_payload.get("pending_heard_repetitions")
    destructive = plan_payload.get("destructive_drop_warnings")
    if isinstance(pending_heard, list):
        heard_count = len(pending_heard)
    else:
        summary_payload = plan_payload.get("verify_summary")
        raw_count = (
            summary_payload.get("heard_repetitions_count")
            if isinstance(summary_payload, Mapping)
            else 0
        )
        heard_count = (
            int(raw_count)
            if isinstance(raw_count, (int, float))
            and not isinstance(raw_count, bool)
            and raw_count >= 0
            else 0
        )
    artifacts: dict[str, str] = {
        "cut_plan_path": plan_path,
        "verify_report_path": verify_report_path,
        "verify_script_path": verify_script_path,
    }
    checklist = work / "review_checklist.md"
    raw_checklist = plan_payload.get("review_checklist_path")
    report_paths = plan_payload.get("report_paths")
    if not isinstance(raw_checklist, str) and isinstance(report_paths, Mapping):
        nested = report_paths.get("review_checklist_path")
        if isinstance(nested, str):
            raw_checklist = nested
    if isinstance(raw_checklist, str) and raw_checklist:
        artifacts["review_checklist_path"] = raw_checklist
    else:
        artifacts["review_checklist_path"] = str(checklist.resolve())
    return {
        "blocking_reasons": blocking_reasons,
        "residual_repetitions_count": (len(residual) if isinstance(residual, list) else 0),
        "heard_repetitions_count": heard_count,
        "destructive_warnings_count": (len(destructive) if isinstance(destructive, list) else 0),
        "top_pending_clips": _top_pending_clips(plan_payload),
        "artifacts": artifacts,
        **plan_metadata,
    }


def _protocol_plan_signature(plan_payload: Mapping[str, Any]) -> str:
    summary = plan_payload.get("verify_summary")
    candidates: list[object] = [plan_payload.get("plan_signature")]
    if isinstance(summary, Mapping):
        candidates.append(summary.get("plan_signature"))
    for candidate in candidates:
        if isinstance(candidate, str) and candidate.strip():
            return candidate
    stable_payload: dict[str, object] = {
        key: plan_payload.get(key)
        for key in (
            "residual_repetitions",
            "pending_heard_repetitions",
            "destructive_drop_warnings",
            "applied_trims",
            "dropped_clip_ids",
            "applied_discard_ranges",
            "blocking_reasons",
        )
    }
    if isinstance(summary, Mapping):
        stable_payload["verify_summary"] = {
            key: summary.get(key)
            for key in (
                "dead_silences_count",
                "dead_silences",
                "heard_repetitions_count",
                "heard_repetitions",
            )
        }
    return hashlib.sha256(
        json.dumps(
            stable_payload,
            ensure_ascii=False,
            sort_keys=True,
            default=str,
        ).encode("utf-8")
    ).hexdigest()


def _protocol_pending_count(plan_payload: Mapping[str, Any]) -> int:
    count = 0
    for key in (
        "residual_repetitions",
        "pending_heard_repetitions",
        "destructive_drop_warnings",
    ):
        value = plan_payload.get(key)
        if isinstance(value, list):
            count += len(value)
    summary = plan_payload.get("verify_summary")
    if isinstance(summary, Mapping):
        dead_count = summary.get("dead_silences_count")
        dead_list = summary.get("dead_silences")
        if isinstance(dead_count, (int, float)) and not isinstance(dead_count, bool):
            count += max(0, int(dead_count))
        elif isinstance(dead_list, list):
            count += len(dead_list)
        if not isinstance(plan_payload.get("pending_heard_repetitions"), list):
            heard_count = summary.get("heard_repetitions_count")
            heard_list = summary.get("heard_repetitions")
            if isinstance(heard_count, (int, float)) and not isinstance(heard_count, bool):
                count += max(0, int(heard_count))
            elif isinstance(heard_list, list):
                count += len(heard_list)
    if plan_payload.get("verify_passed") is not True:
        count += 1
    if plan_payload.get("repetition_gate_passed") is False:
        count += 1
    return count


def _protocol_plan_converged(plan_payload: Mapping[str, Any]) -> bool:
    if plan_payload.get("ok") is not True:
        return False
    if plan_payload.get("verify_passed") is not True:
        return False
    if plan_payload.get("repetition_gate_passed") is False:
        return False
    for key in (
        "residual_repetitions",
        "pending_heard_repetitions",
        "destructive_drop_warnings",
    ):
        value = plan_payload.get(key)
        if isinstance(value, list) and value:
            return False
    summary = plan_payload.get("verify_summary")
    if isinstance(summary, Mapping):
        dead_count = summary.get("dead_silences_count")
        dead_list = summary.get("dead_silences")
        if (
            isinstance(dead_count, (int, float))
            and not isinstance(dead_count, bool)
            and dead_count > 0
        ) or (isinstance(dead_list, list) and dead_list):
            return False
        heard = summary.get("heard_repetitions")
        if isinstance(heard, list) and any(
            isinstance(item, Mapping) and item.get("status", "pending") != "confirmed"
            for item in heard
        ):
            return False
    return True


def _load_work_clips(work: Path) -> list[AtomicClip]:
    for name in ("transcript.json", "clips.json"):
        path = work / name
        if not path.is_file():
            continue
        try:
            payload = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            continue
        raw = payload.get("clips") if isinstance(payload, Mapping) else payload
        if not isinstance(raw, list):
            continue
        clips: list[AtomicClip] = []
        for item in raw:
            if not isinstance(item, Mapping):
                continue
            try:
                clips.append(AtomicClip.model_validate(dict(item)))
            except (TypeError, ValueError):
                continue
        if clips:
            return clips
    return []


def _remediation_plan(
    work: Path,
    plan_payload: object,
) -> object:
    if isinstance(plan_payload, CutPlan):
        return plan_payload
    plan_path = work / "cut_plan.json"
    base: dict[str, object] = {}
    if plan_path.is_file():
        try:
            loaded = json.loads(plan_path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            loaded = {}
        if isinstance(loaded, Mapping):
            base = dict(loaded)
    if isinstance(plan_payload, Mapping):
        for key in (
            "review_flags",
            "residual_repetitions",
            "dropped_clip_ids",
            "applied_trims",
            "applied_discard_ranges",
            "confirm_drop_clip_ids",
            "confirm_verify_clip_ids",
            "confirmed_keep_clip_ids",
            "media",
            "segments",
        ):
            if key in plan_payload and plan_payload.get(key) is not None:
                base[key] = plan_payload[key]
    return base


def _protocol_verify_report(
    work: Path,
    plan_payload: object,
    plan_object: object,
) -> object:
    if isinstance(plan_payload, Mapping):
        summary = plan_payload.get("verify_summary")
        if isinstance(summary, Mapping):
            report: dict[str, object] = dict(summary)
            pending = plan_payload.get("pending_heard_repetitions")
            if isinstance(pending, list):
                report["heard_repetitions"] = pending
            return report
    report_path = work / "verify_report.json"
    if report_path.is_file():
        try:
            loaded = json.loads(report_path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            loaded = None
        if isinstance(loaded, Mapping):
            return loaded
    if isinstance(plan_object, Mapping):
        summary = plan_object.get("verify_summary")
        if isinstance(summary, Mapping):
            return summary
    if isinstance(plan_object, CutPlan):
        return plan_object.verify_summary
    return None


def apply_verify_remediations(
    work_dir: str | Path,
    plan_payload: object | None = None,
    verify_report: object | None = None,
) -> dict[str, object]:
    """Build a deterministic patch for pending verify/remediation items."""
    work = Path(work_dir).expanduser().resolve()
    clips = _load_work_clips(work)
    plan_object = _remediation_plan(work, plan_payload)
    report = (
        verify_report
        if verify_report is not None
        else _protocol_verify_report(work, plan_payload, plan_object)
    )
    return planner_build.build_verify_remediation_patch(plan_object, report, clips)


def _patch_action_signature(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)


def _fresh_remediation_patch(
    patch: Mapping[str, object],
    seen_actions: set[str],
) -> dict[str, object]:
    fresh_drops: list[int] = []
    for raw_id in patch.get("add_discard_clip_ids") or []:
        if not isinstance(raw_id, int) or isinstance(raw_id, bool):
            continue
        signature = f"drop:{raw_id}"
        if signature in seen_actions:
            continue
        seen_actions.add(signature)
        fresh_drops.append(raw_id)
    fresh_drop_set = set(fresh_drops)
    fresh_confirm = [
        int(item)
        for item in (patch.get("confirm_drop_clip_ids") or [])
        if isinstance(item, int) and not isinstance(item, bool) and int(item) in fresh_drop_set
    ]
    fresh_trims: list[dict[str, object]] = []
    for item in patch.get("add_trim_clips") or []:
        if not isinstance(item, Mapping):
            continue
        signature = "trim:" + _patch_action_signature(dict(item))
        if signature in seen_actions:
            continue
        seen_actions.add(signature)
        fresh_trims.append(dict(item))
    fresh_ranges: list[dict[str, object]] = []
    for item in patch.get("discard_ranges") or []:
        if not isinstance(item, Mapping):
            continue
        signature = "range:" + _patch_action_signature(dict(item))
        if signature in seen_actions:
            continue
        seen_actions.add(signature)
        fresh_ranges.append(dict(item))
    has_actions = bool(fresh_drops or fresh_trims or fresh_ranges)
    return {
        "update_mode": "merge",
        "add_discard_clip_ids": fresh_drops,
        "add_confirm_drop_clip_ids": fresh_confirm,
        "confirm_drop_clip_ids": fresh_confirm,
        "add_trim_clips": fresh_trims,
        "discard_ranges": fresh_ranges,
        "bypass_clip_ids": list(patch.get("bypass_clip_ids") or []),
        "warnings": list(patch.get("warnings") or []),
        "empty_plan_prevented": bool(patch.get("empty_plan_prevented") is True),
        "has_actions": has_actions,
    }


def _collect_remediation_warnings(
    plan_payload: Mapping[str, object],
    target: list[str],
) -> None:
    raw_actions = plan_payload.get("auto_applied_actions")
    if isinstance(raw_actions, list):
        for entry in raw_actions:
            if not isinstance(entry, Mapping) or entry.get("skipped") is not True:
                continue
            warning = entry.get("warning")
            if isinstance(warning, str) and warning and warning not in target:
                target.append(warning)


def _best_effort_export(
    work: Path,
    request: DecupRequest,
) -> dict[str, object]:
    plan = _load_plan(work)
    if not plan.segments:
        return {
            "ok": False,
            "error_code": "empty_plan",
            "best_effort_export": True,
        }
    output = (
        Path(request.output_dir).expanduser().resolve()
        if request.output_dir.strip()
        else work / "exports"
    )
    output.mkdir(parents=True, exist_ok=True)
    layout = ensure_project_layout(output)
    stem = Path(plan.source_path).stem
    final_path = canonical_final_kdenlive_path(output, stem)
    final_path.parent.mkdir(parents=True, exist_ok=True)
    stage_path = layout.intermediarios_dir / "stages" / f"{stem}_cut.kdenlive"
    stage_path.parent.mkdir(parents=True, exist_ok=True)
    nle.write_kdenlive(plan, final_path)
    if stage_path.resolve() != final_path.resolve():
        shutil.copyfile(final_path, stage_path)
    try:
        validation = validate_kdenlive_file(final_path)
    except (OSError, ValueError) as exc:
        validation = {"ok": False, "error": str(exc)}
    valid = validation.get("ok") is True
    outputs = [
        {
            "target": "kdenlive",
            "path": str(final_path),
            "ok": valid,
            "valid": valid,
            "final_path": str(final_path),
            "stage_path": str(stage_path),
            **validation,
        }
    ]
    bridge = _bridge_export_artifacts(
        work,
        output,
        plan,
        outputs,
        channel_profile="",
        text_corrections=None,
        filename_prefix="",
    )
    marker_reasons = list(plan.blocking_reasons)
    for reason in ("decup_exported_best_effort",):
        if reason not in marker_reasons:
            marker_reasons.append(reason)
    marked_plan = plan.model_copy(update={"blocking_reasons": marker_reasons})
    cut_plan_path = work / "cut_plan.json"
    if cut_plan_path.is_file():
        write_json_atomic(cut_plan_path, marked_plan.model_dump(mode="json"))
    return {
        "ok": valid,
        "outputs": outputs,
        "best_effort_export": True,
        "kdenlive_final_path": str(final_path),
        "kdenlive_stage_path": str(stage_path),
        "shared_cache": {
            "published": False,
            "reason": "best_effort_export",
        },
        **bridge,
    }


def _run_protocol(request: DecupRequest) -> DecupResult:
    try:
        return _run_protocol_impl(request)
    finally:
        asr.unload_asr_models()


def _run_protocol_impl(request: DecupRequest) -> DecupResult:
    video = Path(request.video_path).expanduser()
    if not video.is_file():
        return _failed_protocol_result("file_not_found")
    started = time.perf_counter()
    preset = DECUP_PROFILE_PRESETS[request.profile]
    analyze = _analyze_cut_with_cache(
        str(video),
        request.work_dir,
        glossary=list(request.glossary),
    )
    if analyze.get("ok") is not True:
        return _failed_protocol_result(str(analyze.get("error_code") or "analysis_failed"))
    work = Path(str(analyze.get("work_dir") or request.work_dir)).resolve()
    analysis_cache_hit = bool(analyze.get("analysis_cache_hit", False))
    asr_cache_hit = bool(analyze.get("asr_cache_hit", False))
    effective_update_mode = request.update_mode
    if (
        effective_update_mode == "merge"
        and (work / "cut_plan.json").is_file()
        and not _plan_matches_video_fingerprint(
            work,
            video,
            request.output_dir,
        )
    ):
        effective_update_mode = "replace"
    decup_cache_hit = bool(
        analyze.get("decup_cache_hit")
        or analysis_cache_hit
        or (
            effective_update_mode == "merge"
            and (work / "cut_plan.json").is_file()
            and _plan_matches_video_fingerprint(
                work,
                video,
                request.output_dir,
            )
        )
    )
    requested_profile = str(preset["aggressiveness"])
    if effective_update_mode == "merge" and request.profile == "balanced":
        existing_profile = _existing_plan_profile(work)
        if existing_profile is not None:
            requested_profile = existing_profile
    max_passes = 4 if request.auto_approve_clean else 1
    convergence_passes = 0
    stagnated = False
    previous_signature: str | None = None
    previous_pending = 0
    pending_patch: dict[str, object] | None = None
    seen_patch_actions: set[str] = set()
    remediation_warnings: list[str] = []
    plan: dict[str, Any] = {}
    for pass_index in range(max_passes):
        convergence_passes = pass_index + 1
        pass_update_mode: Literal["replace", "merge"] = (
            effective_update_mode if pass_index == 0 else "merge"
        )
        call_kwargs: dict[str, Any] = {
            "work_dir": str(work),
            "aggressiveness": requested_profile,
            "cut_mode": preset["cut_mode"],
            "cut_offset_ms": 120,
            "handle_check": True,
            "max_pause_ms": None,
            "min_silence_ms": None,
            "pad_before_ms": None,
            "pad_after_ms": None,
            "auto_drop_hallucinations": True,
            "auto_drop_retakes": False,
            "dry_run": False,
            "require_full_read": False,
            "update_mode": pass_update_mode,
            "discard_clip_ids": ([] if pass_update_mode == "replace" else None),
            "auto_apply_safe_actions": request.auto_approve_clean,
            "verify_audio": True,
        }
        if (
            pass_update_mode == "merge"
            and pending_patch is not None
            and pending_patch.get("has_actions") is True
        ):
            call_kwargs["add_discard_clip_ids"] = list(
                pending_patch.get("add_discard_clip_ids") or []
            )
            call_kwargs["add_confirm_drop_clip_ids"] = list(
                pending_patch.get("add_confirm_drop_clip_ids") or []
            )
            call_kwargs["add_trim_clips"] = list(pending_patch.get("add_trim_clips") or [])
            call_kwargs["discard_ranges"] = list(pending_patch.get("discard_ranges") or [])
        plan = _plan_impl(**call_kwargs)
        if plan.get("ok") is not True:
            return _failed_protocol_result(str(plan.get("error_code") or "planner_error"))
        _collect_remediation_warnings(plan, remediation_warnings)
        if not request.auto_approve_clean:
            break
        if _protocol_plan_converged(plan):
            break
        remediation_patch = apply_verify_remediations(work, plan)
        raw_warnings = remediation_patch.get("warnings")
        if isinstance(raw_warnings, list):
            for warning in raw_warnings:
                if isinstance(warning, str) and warning and warning not in remediation_warnings:
                    remediation_warnings.append(warning)
        fresh_patch = _fresh_remediation_patch(remediation_patch, seen_patch_actions)
        pending_patch = fresh_patch if fresh_patch.get("has_actions") is True else None
        signature = _protocol_plan_signature(plan)
        pending = _protocol_pending_count(plan)
        if (
            previous_signature is not None
            and signature == previous_signature
            and pending >= previous_pending
        ):
            stagnated = True
            break
        previous_signature = signature
        previous_pending = pending
    plan = _merge_plan_metadata(
        work,
        plan,
        {
            "analysis_cache_hit": analysis_cache_hit,
            "asr_cache_hit": asr_cache_hit,
            "decup_cache_hit": decup_cache_hit,
        },
    )
    converged = _protocol_plan_converged(plan)
    if converged:
        convergence_status = "converged"
    elif stagnated:
        convergence_status = "stagnated"
    else:
        convergence_status = "needs_review"
    convergence_metadata: dict[str, object] = {
        "convergence_passes": convergence_passes,
        "stagnated": stagnated,
        "convergence_status": convergence_status,
        "remediation_warnings": remediation_warnings,
    }
    blocking_reasons, plan_path, verify_report_path, _verify_script = _protocol_plan_details(
        plan, work
    )
    can_export = plan.get("export_blocked") is False and plan.get("verify_passed") is True
    if not can_export:
        allow_best_effort = bool(
            request.allow_best_effort_export and plan.get("aligner_error") in (None, "")
        )
        if allow_best_effort:
            try:
                export = _best_effort_export(work, request)
            except (OSError, ValueError) as exc:
                export = {
                    "ok": False,
                    "error_code": "best_effort_export_failed",
                    "error": f"{type(exc).__name__}: {exc}",
                }
            paths = _paths_from_source(export, work)
            if paths["job_state_path"]:
                _annotate_job_state(paths["job_state_path"], work, request)
            metrics = _build_protocol_metrics(
                plan,
                paths["edited_transcript_path"],
                paths["kdenlive_path"],
                time.perf_counter() - started,
                work=work,
            )
            best_effort_warnings = list(
                dict.fromkeys(
                    [
                        *blocking_reasons,
                        *remediation_warnings,
                        "decup_exported_best_effort",
                    ]
                )
            )
            review_summary = _review_summary(plan, work)
            review_summary.update(convergence_metadata)
            review_summary.update(
                {
                    "best_effort_export": True,
                    "warnings": best_effort_warnings,
                }
            )
            if export.get("ok") is not True:
                return DecupResult(
                    ok=False,
                    engine=_ENGINE,
                    status="failed",
                    **paths,
                    metrics=metrics,
                    error_code=_export_error_code(export),
                    blocking_reasons=blocking_reasons,
                    plan_path=plan_path,
                    verify_report_path=verify_report_path,
                    review_summary=review_summary,
                    best_effort_export=True,
                    convergence_status="best_effort_export_failed",
                )
            return DecupResult(
                ok=True,
                engine=_ENGINE,
                status="completed",
                **paths,
                metrics=metrics,
                error_code="",
                blocking_reasons=blocking_reasons,
                plan_path=plan_path,
                verify_report_path=verify_report_path,
                review_summary=review_summary,
                best_effort_export=True,
                convergence_status="best_effort_export",
            )
        paths = _paths_from_source(_review_bridge(work, request.output_dir), work)
        if not paths["job_state_path"]:
            paths["job_state_path"] = _fallback_review_job_state(work, request)
        _annotate_job_state(paths["job_state_path"], work, request)
        metrics = _build_protocol_metrics(
            plan,
            paths["edited_transcript_path"],
            "",
            time.perf_counter() - started,
            work=work,
        )
        review_summary = _review_summary(plan, work)
        review_summary.update(convergence_metadata)
        return DecupResult(
            ok=True,
            engine=_ENGINE,
            status="needs_review",
            **paths,
            metrics=metrics,
            error_code="",
            blocking_reasons=blocking_reasons,
            plan_path=plan_path,
            verify_report_path=verify_report_path,
            review_summary=review_summary,
            best_effort_export=False,
            convergence_status=convergence_status,
        )
    export = _export_impl(
        str(work),
        request.output_dir,
        list(request.targets),
        False,
        require_verify=True,
    )
    paths = _paths_from_source(export, work)
    if paths["job_state_path"]:
        _annotate_job_state(paths["job_state_path"], work, request)
    metrics = _build_protocol_metrics(
        plan,
        paths["edited_transcript_path"],
        paths["kdenlive_path"],
        time.perf_counter() - started,
        work=work,
    )
    if export.get("ok") is not True:
        return DecupResult(
            ok=False,
            engine=_ENGINE,
            status="failed",
            **paths,
            metrics=metrics,
            error_code=_export_error_code(export),
            blocking_reasons=blocking_reasons,
            plan_path=plan_path,
            verify_report_path=verify_report_path,
            best_effort_export=False,
            convergence_status="failed",
        )
    return DecupResult(
        ok=True,
        engine=_ENGINE,
        status="completed",
        **paths,
        metrics=metrics,
        error_code="",
        blocking_reasons=blocking_reasons,
        plan_path=plan_path,
        verify_report_path=verify_report_path,
        review_summary={
            **_review_summary(plan, work),
            **convergence_metadata,
        },
        best_effort_export=False,
        convergence_status=convergence_status,
    )


def _protocol_run_cli(
    request_path: str,
    *,
    allow_best_effort_export: bool = False,
) -> tuple[dict[str, Any], int]:
    try:
        text = Path(request_path).read_text(encoding="utf-8-sig")
    except OSError as exc:
        print(f"{type(exc).__name__}: {exc}", file=sys.stderr)
        return _failed_protocol_result("request_not_found").model_dump(mode="json"), 1
    try:
        request = DecupRequest.model_validate_json(text)
    except ValidationError as exc:
        print(f"ValidationError: {exc}", file=sys.stderr)
        return _failed_protocol_result("invalid_request").model_dump(mode="json"), 1
    if request.engine != _ENGINE:
        return _failed_protocol_result("engine_mismatch").model_dump(mode="json"), 1
    if allow_best_effort_export and not request.allow_best_effort_export:
        request = request.model_copy(update={"allow_best_effort_export": True})
    try:
        result = _run_protocol(request)
    except FileNotFoundError as exc:
        print(f"FileNotFoundError: {exc}", file=sys.stderr)
        return _failed_protocol_result("file_not_found").model_dump(mode="json"), 1
    except Exception as exc:  # noqa: BLE001 - structured CLI failure
        print(f"{type(exc).__name__}: {exc}", file=sys.stderr)
        return _failed_protocol_result("cli_error").model_dump(mode="json"), 1
    return result.model_dump(mode="json"), 0 if result.ok else 1


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="vf-cut")
    parser.add_argument("--version", action="version", version=__version__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    health = subparsers.add_parser("health")
    health.add_argument("--work-dir", default="")
    health.add_argument(
        "--probe-aligner",
        action=argparse.BooleanOptionalAction,
        default=True,
    )

    transcript = subparsers.add_parser("transcript")
    transcript.add_argument("work_dir")
    transcript.add_argument("--offset", type=int, default=0)
    transcript.add_argument("--limit", type=int, default=40)
    transcript.add_argument("--include-words", action="store_true")
    transcript.add_argument("--overlap", type=int, default=None)

    analyze = subparsers.add_parser("analyze")
    analyze.add_argument("video_path")
    analyze.add_argument("work_dir")
    analyze.add_argument("--language", default="pt")
    analyze.add_argument("--model-size", default="large-v3")
    analyze.add_argument("--force", action="store_true")
    analyze.add_argument("--initial-prompt", default="")
    analyze.add_argument("--glossary", action="append", default=[])
    analyze.add_argument("--channel-profile", default="")
    analyze.add_argument("--topic", default="")
    analyze.add_argument(
        "--asr-backend",
        choices=["faster_whisper", "crisper_whisper"],
        default="faster_whisper",
    )
    analyze.add_argument("--min-silence-ms", type=int, default=220)
    analyze.add_argument("--silence-threshold-db", type=float, default=None)
    analyze.add_argument("--sample-only", action="store_true")

    plan = subparsers.add_parser("plan")
    plan.add_argument("work_dir")
    plan.add_argument(
        "--discard-range",
        action="append",
        default=[],
        help="JSON object with start_sec/end_sec or samples.",
    )
    plan.add_argument(
        "--aggressiveness",
        choices=["relaxed", "balanced", "tight"],
        default=None,
    )
    plan.add_argument(
        "--align-scope",
        choices=["all_kept", "risky", "none"],
        default="all_kept",
    )
    plan.add_argument(
        "--cut-mode",
        choices=["hard", "j_cut", "l_cut"],
        default="hard",
    )
    plan.add_argument("--cut-offset-ms", type=int, default=120)
    plan.add_argument("--no-handle-check", action="store_true")
    plan.add_argument("--max-pause-ms", type=int)
    plan.add_argument("--min-silence-ms", type=int)
    plan.add_argument("--pad-before-ms", type=int)
    plan.add_argument("--pad-after-ms", type=int)
    plan.add_argument("--no-auto-drop-hallucinations", action="store_true")
    plan.add_argument("--auto-drop-retakes", action="store_true")
    plan.add_argument("--discard-clip-id", action="append", type=int, default=[])
    plan.add_argument("--confirm-keep-clip-id", action="append", type=int, default=[])
    plan.add_argument(
        "--update-mode",
        choices=["replace", "merge"],
        default="replace",
    )
    plan.add_argument("--add-discard-clip-id", action="append", type=int, default=[])
    plan.add_argument("--remove-discard-clip-id", action="append", type=int, default=[])
    plan.add_argument("--add-confirm-keep-clip-id", action="append", type=int, default=[])
    plan.add_argument("--confirm-drop-clip-id", action="append", type=int, default=[])
    plan.add_argument("--add-confirm-drop-clip-id", action="append", type=int, default=[])
    plan.add_argument("--confirm-verify-clip-id", action="append", type=int, default=[])
    plan.add_argument("--add-confirm-verify-clip-id", action="append", type=int, default=[])
    plan.add_argument("--no-inspect-long-gaps", action="store_true")
    plan.add_argument("--verify-audio", action="store_true")
    plan.add_argument("--auto-apply-safe-actions", action="store_true")
    plan.add_argument("--force-verify", action="store_true")
    plan.add_argument("--dry-run", action="store_true")
    plan.add_argument(
        "--trim-clips",
        action="append",
        default=[],
        help="ClipTrim JSON object/list or @caminho.json (PT-BR safe).",
    )
    plan.add_argument(
        "--add-trim-clips",
        action="append",
        default=[],
        help="ClipTrim JSON object/list or @caminho.json (PT-BR safe).",
    )
    plan.add_argument(
        "--remove-trim-clip-id",
        action="append",
        type=int,
        default=[],
    )
    plan.add_argument(
        "--discard-ranges",
        action="append",
        default=[],
        help="DiscardRange JSON object/list or @caminho.json.",
    )
    plan.add_argument(
        "--require-full-read",
        action=argparse.BooleanOptionalAction,
        default=False,
    )
    plan.add_argument(
        "--review-patch",
        default="",
        help="Review patch JSON object or @arquivo.json (UTF-8/UTF-16).",
    )

    export = subparsers.add_parser("export")
    export.add_argument("work_dir")
    export.add_argument("--output-dir", default="")
    export.add_argument(
        "--target",
        action="append",
        choices=[
            "kdenlive",
            "preview",
            "final",
        ],
        default=None,
    )
    export.add_argument("--dry-run", action="store_true")
    export.add_argument("--preview-height", type=int, default=480)
    export.add_argument("--preview-fps", type=int, default=30)
    export.add_argument("--preview-preset", default="p1")
    export.add_argument("--preview-cq", type=int, default=28)
    export.add_argument("--normalize-preview-audio", action="store_true")
    export.add_argument("--no-cleanup-temp", action="store_true")
    export.add_argument("--output-name", action="append", default=[])
    export.add_argument("--filename-prefix", default="")
    export.add_argument("--no-auto-suffix", action="store_true")
    export.add_argument("--cleanup-analysis-wav", action="store_true")
    export.add_argument("--channel-profile", default="")
    export.add_argument("--text-corrections", default="")
    export.add_argument("--intermediate", action="store_true")

    reuse = subparsers.add_parser("reuse-or-status")
    reuse.add_argument("video_path")
    reuse.add_argument("--output-dir", default="")
    reuse.add_argument("--channel-profile", default="")
    reuse.add_argument(
        "--aggressiveness",
        choices=["relaxed", "balanced", "tight", ""],
        default="",
    )
    reuse.add_argument(
        "--cut-mode",
        choices=["hard", "j_cut", "l_cut", ""],
        default="",
    )

    locate = subparsers.add_parser("locate-phrase")
    locate.add_argument("work_dir")
    locate.add_argument("query")
    locate.add_argument("--near-sec", type=float, default=None)
    locate.add_argument("--max-matches", type=int, default=5)

    protocol = subparsers.add_parser("protocol-run")
    protocol.add_argument("--request-json", required=True)
    protocol.add_argument("--allow-best-effort-export", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    configure_clean_cli()
    args = _build_parser().parse_args(argv)
    if args.command == "protocol-run":
        payload, exit_code = _protocol_run_cli(
            args.request_json,
            allow_best_effort_export=bool(args.allow_best_effort_export),
        )
        print(_json(payload))
        return exit_code
    try:
        if args.command == "health":
            payload = _health_payload(
                _health_impl(
                    args.work_dir,
                    probe_aligner=args.probe_aligner,
                )
            )
        elif args.command == "transcript":
            payload = _transcript_impl(
                args.work_dir,
                args.offset,
                args.limit,
                include_words=args.include_words,
                overlap=args.overlap,
            )
        elif args.command == "analyze":
            payload = _analyze_cut_with_cache(
                args.video_path,
                args.work_dir,
                args.language,
                args.model_size,
                args.force,
                initial_prompt=args.initial_prompt,
                glossary=args.glossary,
                topic=args.topic,
                asr_backend=args.asr_backend,
                min_silence_ms=args.min_silence_ms,
                silence_threshold_db=args.silence_threshold_db,
                sample_only=args.sample_only,
                channel_profile=args.channel_profile,
            )
        elif args.command == "reuse-or-status":
            payload = _reuse_or_status_impl(
                args.video_path,
                args.output_dir,
                channel_profile=args.channel_profile,
                aggressiveness=args.aggressiveness,
                cut_mode=args.cut_mode,
            )
        elif args.command == "locate-phrase":
            payload = _locate_phrase_impl(
                args.work_dir,
                args.query,
                near_sec=args.near_sec,
                max_matches=args.max_matches,
            )
        elif args.command == "plan":
            review_patch: dict[str, object] | None = None
            if args.review_patch:
                try:
                    review_patch = _parse_review_patch(
                        args.review_patch,
                        args.work_dir,
                    )
                except (ValueError, OSError) as exc:
                    message = str(exc)
                    error_code = (
                        message
                        if message.startswith(("invalid_clip_id:", "conflicting_clip_action:"))
                        else "invalid_review_patch"
                    )
                    payload = {
                        "ok": False,
                        "error_code": error_code,
                        "error": message,
                    }
                    print(_json(payload))
                    return 1
            effective_update_mode = args.update_mode
            if review_patch is not None:
                patch_mode = review_patch.get("update_mode")
                if patch_mode in {"merge", "replace"} and args.update_mode == "replace":
                    effective_update_mode = str(patch_mode)
                elif args.update_mode == "replace":
                    effective_update_mode = "merge"
            resolved_aggressiveness = _resolve_plan_aggressiveness(
                args.work_dir,
                args.aggressiveness,
                effective_update_mode,
            )
            cli_discard_ranges = [
                item
                for value in [
                    *args.discard_range,
                    *args.discard_ranges,
                ]
                for item in _parse_json_items(value, "--discard-ranges")
            ]
            cli_trim_clips = (
                [
                    item
                    for value in args.trim_clips
                    for item in _parse_json_items(value, "--trim-clips")
                ]
                if args.trim_clips
                else None
            )
            cli_add_trim_clips = [
                item
                for value in args.add_trim_clips
                for item in _parse_json_items(value, "--add-trim-clips")
            ]
            patch_drop = list(review_patch["drop_clip_ids"]) if review_patch is not None else []
            patch_trim = list(review_patch["trim_clips"]) if review_patch is not None else []
            patch_ranges = list(review_patch["discard_ranges"]) if review_patch is not None else []
            patch_confirm_drop = (
                list(review_patch["confirm_drop_clip_ids"]) if review_patch is not None else []
            )
            patch_confirm_verify = (
                list(review_patch["confirm_verify_clip_ids"]) if review_patch is not None else []
            )
            patch_confirm_keep = (
                list(review_patch["confirm_keep_clip_ids"]) if review_patch is not None else []
            )
            if effective_update_mode == "merge":
                discard_clip_ids_arg: list[int] | None = (
                    args.discard_clip_id if args.discard_clip_id else None
                )
                add_discard_arg = [*args.add_discard_clip_id, *patch_drop]
                trim_clips_arg = cli_trim_clips
                add_trim_arg = [*cli_add_trim_clips, *patch_trim]
                confirm_drop_arg: list[int] | None = (
                    args.confirm_drop_clip_id if args.confirm_drop_clip_id else None
                )
                add_confirm_drop_arg = [
                    *args.add_confirm_drop_clip_id,
                    *patch_confirm_drop,
                ]
                confirm_verify_arg: list[int] | None = (
                    args.confirm_verify_clip_id if args.confirm_verify_clip_id else None
                )
                add_confirm_verify_arg = [
                    *args.add_confirm_verify_clip_id,
                    *patch_confirm_verify,
                ]
                confirm_keep_arg: list[int] | None = (
                    args.confirm_keep_clip_id if args.confirm_keep_clip_id else None
                )
                add_confirm_keep_arg = [
                    *args.add_confirm_keep_clip_id,
                    *patch_confirm_keep,
                ]
            else:
                discard_clip_ids_arg = [
                    *args.discard_clip_id,
                    *patch_drop,
                ]
                add_discard_arg = args.add_discard_clip_id
                trim_clips_arg = (
                    [*(cli_trim_clips or []), *patch_trim]
                    if (cli_trim_clips or patch_trim)
                    else None
                )
                add_trim_arg = cli_add_trim_clips
                confirm_drop_arg = [
                    *args.confirm_drop_clip_id,
                    *patch_confirm_drop,
                ]
                add_confirm_drop_arg = args.add_confirm_drop_clip_id
                confirm_verify_arg = [
                    *args.confirm_verify_clip_id,
                    *patch_confirm_verify,
                ]
                add_confirm_verify_arg = args.add_confirm_verify_clip_id
                confirm_keep_arg = [
                    *args.confirm_keep_clip_id,
                    *patch_confirm_keep,
                ]
                add_confirm_keep_arg = args.add_confirm_keep_clip_id

            plan_path = Path(args.work_dir) / "cut_plan.json"
            snapshot: bytes | None = None
            before_plan: dict[str, object] = {}
            if review_patch is not None and plan_path.is_file():
                snapshot = plan_path.read_bytes()
                try:
                    loaded_before = json.loads(snapshot.decode("utf-8-sig"))
                except (UnicodeDecodeError, ValueError):
                    loaded_before = {}
                if isinstance(loaded_before, dict):
                    before_plan = loaded_before
            try:
                payload = _plan_impl(
                    args.work_dir,
                    resolved_aggressiveness,
                    args.cut_mode,
                    args.cut_offset_ms,
                    not args.no_handle_check,
                    args.max_pause_ms,
                    args.min_silence_ms,
                    args.pad_before_ms,
                    args.pad_after_ms,
                    not args.no_auto_drop_hallucinations,
                    args.auto_drop_retakes,
                    args.dry_run,
                    discard_ranges=[
                        *cli_discard_ranges,
                        *patch_ranges,
                    ],
                    discard_clip_ids=discard_clip_ids_arg,
                    confirm_keep_clip_ids=confirm_keep_arg,
                    update_mode=effective_update_mode,
                    add_discard_clip_ids=add_discard_arg,
                    remove_discard_clip_ids=args.remove_discard_clip_id,
                    add_confirm_keep_clip_ids=add_confirm_keep_arg,
                    confirm_drop_clip_ids=confirm_drop_arg,
                    add_confirm_drop_clip_ids=add_confirm_drop_arg,
                    confirm_verify_clip_ids=confirm_verify_arg,
                    add_confirm_verify_clip_ids=add_confirm_verify_arg,
                    inspect_long_gaps=not args.no_inspect_long_gaps,
                    require_full_read=args.require_full_read,
                    align_scope=args.align_scope,
                    trim_clips=trim_clips_arg,
                    add_trim_clips=add_trim_arg,
                    remove_trim_clip_ids=args.remove_trim_clip_id,
                    verify_audio=args.verify_audio,
                    auto_apply_safe_actions=args.auto_apply_safe_actions,
                    force_verify=args.force_verify,
                )
            except Exception as exc:
                if review_patch is None:
                    raise
                _restore_plan_snapshot(plan_path, snapshot)
                message = str(exc)
                error_code = (
                    message
                    if message.startswith(("invalid_clip_id:", "conflicting_clip_action:"))
                    else "review_patch_failed"
                )
                payload = {
                    "ok": False,
                    "error_code": error_code,
                    "error": f"{type(exc).__name__}: {message}",
                }
            if review_patch is not None and payload.get("ok") is not True:
                _restore_plan_snapshot(plan_path, snapshot)
            payload = _plan_cli_payload(payload)
            raw_review_patch_arg = args.review_patch if getattr(args, "review_patch", None) else ""
            review_patch_path = ""
            review_patch_sha256 = ""
            if review_patch is not None and not args.dry_run and payload.get("ok") is True:
                review_patch_path, review_patch_sha256 = _archive_applied_review_patch(
                    args.work_dir,
                    raw_review_patch_arg,
                    review_patch,
                )
            else:
                review_patch_path = _resolve_review_patch_path(raw_review_patch_arg)
            if review_patch_path:
                payload["review_patch_path"] = review_patch_path
                payload["revision_origin"] = "review_patch"
            if review_patch_sha256:
                payload["review_patch_sha256"] = review_patch_sha256
            if review_patch is not None and args.dry_run and payload.get("ok") is True:
                payload["review_patch_diff"] = _review_patch_diff(
                    Path(args.work_dir),
                    review_patch,
                    before_plan,
                    payload,
                )
            if payload.get("ok") is True and not args.dry_run:
                if plan_path.is_file():
                    metadata_updates: dict[str, object] = {}
                    if review_patch_path:
                        metadata_updates["review_patch_path"] = review_patch_path
                        metadata_updates["revision_origin"] = "review_patch"
                        if review_patch_sha256:
                            metadata_updates["review_patch_sha256"] = review_patch_sha256
                    if metadata_updates:
                        payload = _merge_plan_metadata(
                            Path(args.work_dir),
                            payload,
                            metadata_updates,
                        )
                    try:
                        saved_plan = json.loads(plan_path.read_text(encoding="utf-8-sig"))
                    except (OSError, ValueError):
                        saved_plan = None
                    if isinstance(saved_plan, dict):
                        for key in (
                            "profile_used",
                            "verify_passed",
                            "export_blocked",
                            "blocking_reasons",
                            "applied_discard_ranges",
                            "review_patch_path",
                            "review_patch_sha256",
                            "revision_origin",
                        ):
                            if key in saved_plan:
                                payload[key] = saved_plan[key]
        else:
            targets: list[ExportTarget] | None = list(args.target) if args.target else None
            payload = _export_impl(
                args.work_dir,
                args.output_dir,
                targets,
                args.dry_run,
                preview_height=args.preview_height,
                preview_fps=args.preview_fps,
                preview_preset=args.preview_preset,
                preview_cq=args.preview_cq,
                normalize_preview_audio=args.normalize_preview_audio,
                cleanup_temp=not args.no_cleanup_temp,
                output_names=_parse_output_names(args.output_name),
                filename_prefix=args.filename_prefix,
                auto_suffix_if_locked=not args.no_auto_suffix,
                cleanup_analysis_wav=args.cleanup_analysis_wav,
                channel_profile=args.channel_profile,
                text_corrections=(
                    load_json_arg(args.text_corrections) if args.text_corrections else None
                ),
                intermediate=args.intermediate,
            )
    except Exception as exc:
        if isinstance(exc, FileNotFoundError):
            error_code = "source_missing" if args.command == "reuse-or-status" else "file_not_found"
        else:
            error_code = "cli_error"
        print(
            _json(
                {
                    "ok": False,
                    "error_code": error_code,
                    "error": f"{type(exc).__name__}: {exc}",
                }
            )
        )
        return 1
    print(_json(payload))
    return 0 if payload.get("ok") is True else 1


if __name__ == "__main__":
    sys.exit(main())
