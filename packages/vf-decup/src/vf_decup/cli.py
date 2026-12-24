"""Thin command-line entrypoint for vf_decup."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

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
from vf_core.kdenlive import validate_kdenlive_file

# Suppress third-party import-time warnings (FastMCP/authlib below)
# before they can reach stderr; main() re-applies the same setup.
configure_clean_cli()

from . import __version__, asr, verify  # noqa: E402
from .aligner import unload_aligner_models  # noqa: E402
from .mcp_server import (  # noqa: E402
    ExportTarget,
    _analyze_impl,
    _apply_impl,
    _bridge_export_artifacts,
    _export_impl,
    _health_impl,
    _load_plan,
    _locate_phrase_impl,
    _plan_impl,
    _reuse_or_status_impl,
    _review_impl,
    _run_impl,
    _transcript_impl,
)

_ENGINE: DecupEngine = "vf_decup"


def _json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2)


def _parse_json(value: str, label: str) -> Any:
    try:
        return load_json_arg(value)
    except FileNotFoundError:
        raise
    except (ValueError, OSError) as exc:
        raise ValueError(
            f"{label} must be valid JSON: {exc}"
        ) from exc


def _parse_json_items(value: str, label: str) -> list[Any]:
    parsed = _parse_json(value, label)
    if isinstance(parsed, list):
        return parsed
    return [parsed]


def _review_patch_path_from_values(values: Sequence[str]) -> str:
    for raw in values:
        text = str(raw).strip()
        if not text:
            continue
        if text.startswith("@"):
            candidate = Path(text[1:]).expanduser()
            return str(candidate.resolve())
    return ""


def _normalize_discard_range_payloads(items: Sequence[Any]) -> list[Any]:
    normalized: list[Any] = []
    for item in items:
        if isinstance(item, Mapping):
            nested = item.get("discard_ranges")
            if isinstance(nested, list):
                normalized.extend(nested)
                continue
        normalized.append(item)
    return normalized


def _merge_saved_plan_metadata(
    work_dir: str | Path,
    payload: Mapping[str, object],
    updates: Mapping[str, object],
) -> dict[str, object]:
    merged = dict(payload)
    merged.update(updates)
    plan_path = Path(work_dir) / "cut_plan.json"
    if not plan_path.is_file():
        return merged
    try:
        saved = json.loads(plan_path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return merged
    if not isinstance(saved, dict):
        return merged
    changed = False
    for key, value in updates.items():
        if saved.get(key) != value:
            saved[key] = value
            changed = True
    saved.setdefault("applied_discard_ranges", [])
    if changed or "applied_discard_ranges" not in saved:
        write_json_atomic(plan_path, saved)
    for key in (
        "applied_discard_ranges",
        "review_patch_path",
        "revision_origin",
    ):
        if key in saved:
            merged[key] = saved[key]
    return merged


_PROFILE_CHOICES = ("relaxed", "balanced", "tight")


def _existing_plan_profile(work_dir: str | Path) -> str | None:
    plan_path = Path(work_dir) / "cut_plan.json"
    if not plan_path.is_file():
        return None
    try:
        payload = json.loads(plan_path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
    if not isinstance(payload, dict):
        return None
    raw = payload.get("profile_used") or payload.get("aggressiveness")
    return str(raw) if raw in _PROFILE_CHOICES else None


def _resolve_aggressiveness(
    work_dir: str | None,
    requested: str | None,
    update_mode: str,
) -> str:
    if requested in _PROFILE_CHOICES:
        return str(requested)
    if update_mode == "merge" and work_dir:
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
    residual = plan_payload.get("residual_repetitions")
    if isinstance(residual, list) and residual:
        reasons.append(f"residual_repetitions={len(residual)}")
    elif plan_payload.get("repetition_gate_passed") is False:
        reasons.append("repetition_gate_failed")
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
                else len(dead_list) if isinstance(dead_list, list) else 0
            )
            reasons.append(f"dead_silences={count}")
        if not any(
            item.startswith("heard_repetitions=") for item in reasons
        ):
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
                reasons.append(f"heard_repetitions={count}")
    if not reasons:
        if plan_payload.get("verify_passed") is False:
            reasons.append("verify_not_passed")
        elif plan_payload.get("export_blocked") is True or str(
            plan_payload.get("status") or ""
        ) in {"needs_review", "needs_confirmation", "needs_cleanup"}:
            reasons.append("needs_review")
    return list(dict.fromkeys(reasons))


def _parse_output_names(values: list[str]) -> dict[str, str]:
    names: dict[str, str] = {}
    for value in values:
        target, separator, name = value.partition("=")
        if not separator or not target or not name:
            raise ValueError("--output-name must use TARGET=NAME")
        names[target] = name
    return names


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


def _plan_report_details(
    plan_payload: Mapping[str, object],
    work: Path,
) -> tuple[list[str], str, str]:
    raw_blocking = plan_payload.get("blocking_reasons")
    blocking_reasons = (
        [str(item) for item in raw_blocking if str(item)]
        if isinstance(raw_blocking, list)
        else []
    )
    if not blocking_reasons and (
        plan_payload.get("export_blocked") is True
        or plan_payload.get("verify_passed") is False
        or str(plan_payload.get("status") or "")
        in {"needs_review", "needs_confirmation", "needs_cleanup"}
    ):
        blocking_reasons = _fallback_blocking_reasons(plan_payload)
    raw_plan_path = plan_payload.get("plan_path")
    if isinstance(raw_plan_path, str) and raw_plan_path:
        plan_path = raw_plan_path
    else:
        plan_candidate = work / "cut_plan.json"
        plan_path = (
            str(plan_candidate.resolve()) if plan_candidate.is_file() else ""
        )
    verify_report_path = ""
    summary = plan_payload.get("verify_summary")
    if isinstance(summary, Mapping):
        raw_verify_path = summary.get("verify_report_path")
        if isinstance(raw_verify_path, str) and raw_verify_path:
            verify_report_path = raw_verify_path
    if not verify_report_path:
        raw_verify_path = plan_payload.get("verify_report_path")
        if isinstance(raw_verify_path, str) and raw_verify_path:
            verify_report_path = raw_verify_path
    if not verify_report_path:
        verify_candidate = work / "verify_report.json"
        if verify_candidate.is_file():
            verify_report_path = str(verify_candidate.resolve())
    return blocking_reasons, plan_path, verify_report_path


def _saved_plan_fields(work: Path) -> Mapping[str, object]:
    plan_path = Path(work) / "cut_plan.json"
    if not plan_path.is_file():
        return {}
    try:
        payload = json.loads(plan_path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}
    return payload if isinstance(payload, Mapping) else {}


def _review_summary(
    plan_payload: Mapping[str, object],
    work: Path,
) -> dict[str, object]:
    saved_plan = _saved_plan_fields(work)
    (
        blocking_reasons,
        plan_path,
        verify_report_path,
    ) = _plan_report_details(plan_payload, work)
    artifacts: dict[str, str] = {
        "cut_plan_path": plan_path,
        "verify_report_path": verify_report_path,
        "verify_script_path": str(
            (work / "verify_script.md").resolve()
        ),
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
    applied_ranges = plan_payload.get("applied_discard_ranges")
    if not isinstance(applied_ranges, list):
        applied_ranges = saved_plan.get("applied_discard_ranges")
    return {
        "blocking_reasons": blocking_reasons,
        "review_patch_path": str(
            plan_payload.get("review_patch_path")
            or saved_plan.get("review_patch_path")
            or ""
        ),
        "applied_discard_ranges": (
            applied_ranges if isinstance(applied_ranges, list) else []
        ),
        "revision_origin": str(
            plan_payload.get("revision_origin")
            or saved_plan.get("revision_origin")
            or ""
        ),
        "artifacts": artifacts,
    }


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
        if (
            isinstance(value, (int, float))
            and not isinstance(value, bool)
            and float(value) > 0.0
        ):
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
        if (
            isinstance(value, (int, float))
            and not isinstance(value, bool)
            and float(value) > 0.0
        ):
            return float(value)
    return 0.0


def _cut_count(plan_payload: Mapping[str, object]) -> int:
    direct = plan_payload.get("cut_count")
    if (
        isinstance(direct, (int, float))
        and not isinstance(direct, bool)
        and int(direct) >= 0
    ):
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
    if (
        isinstance(raw_ratio, (int, float))
        and not isinstance(raw_ratio, bool)
    ):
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


def _protocol_plan_signature(payload: Mapping[str, object]) -> str:
    plan_payload = payload.get("plan")
    if isinstance(plan_payload, Mapping):
        summary = plan_payload.get("verify_summary")
        candidates: list[object] = [
            plan_payload.get("plan_signature"),
            summary.get("plan_signature")
            if isinstance(summary, Mapping)
            else None,
        ]
    else:
        summary = None
        candidates = []
    for candidate in candidates:
        if isinstance(candidate, str) and candidate.strip():
            return candidate
    stable: dict[str, object] = {}
    if isinstance(plan_payload, Mapping):
        stable = {
            key: plan_payload.get(key)
            for key in (
                "residual_repetitions",
                "pending_heard_repetitions",
                "destructive_drop_warnings",
                "applied_trims",
                "dropped_clip_ids",
                "dropped_word_ids",
                "applied_discard_ranges",
                "blocking_reasons",
            )
        }
        if isinstance(summary, Mapping):
            stable["verify_summary"] = {
                key: summary.get(key)
                for key in (
                    "dead_silences_count",
                    "dead_silences",
                    "heard_repetitions_count",
                    "heard_repetitions",
                )
            }
    else:
        stable = {
            "status": payload.get("status"),
            "error_code": payload.get("error_code"),
        }
    return hashlib.sha256(
        json.dumps(
            stable,
            ensure_ascii=False,
            sort_keys=True,
            default=str,
        ).encode("utf-8")
    ).hexdigest()


def _protocol_pending_count(payload: Mapping[str, object]) -> int:
    plan_payload = payload.get("plan")
    if not isinstance(plan_payload, Mapping):
        return 0 if payload.get("ok") is True else 1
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
        if isinstance(dead_count, (int, float)) and not isinstance(
            dead_count, bool
        ):
            count += max(0, int(dead_count))
        elif isinstance(dead_list, list):
            count += len(dead_list)
        heard_count = summary.get("heard_repetitions_count")
        heard_list = summary.get("heard_repetitions")
        if isinstance(heard_count, (int, float)) and not isinstance(
            heard_count, bool
        ):
            count += max(0, int(heard_count))
        elif isinstance(heard_list, list):
            count += len(heard_list)
    if plan_payload.get("verify_passed") is not True:
        count += 1
    if plan_payload.get("repetition_gate_passed") is False:
        count += 1
    return count


def _protocol_plan_converged(payload: Mapping[str, object]) -> bool:
    if payload.get("ok") is not True:
        return False
    if str(payload.get("status") or "") in {"ok", "ok_with_advisories"}:
        return True
    plan_payload = payload.get("plan")
    if not isinstance(plan_payload, Mapping):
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
            isinstance(item, Mapping)
            and item.get("status", "pending") != "confirmed"
            for item in heard
        ):
            return False
    return True


def _run_protocol(request: DecupRequest) -> DecupResult:
    verify.set_model_keep_loaded(True)
    try:
        return _run_protocol_impl(request)
    finally:
        verify.set_model_keep_loaded(False)
        asr.unload_asr_models()
        unload_aligner_models()


def _run_protocol_impl(request: DecupRequest) -> DecupResult:
    video = Path(request.video_path).expanduser()
    if not video.is_file():
        return _failed_protocol_result("file_not_found")
    started = time.perf_counter()
    preset = DECUP_PROFILE_PRESETS[request.profile]
    max_passes = 3 if request.auto_approve_clean else 1
    convergence_passes = 0
    stagnated = False
    previous_signature: str | None = None
    previous_pending = 0
    payload: dict[str, object] = {}
    for pass_index in range(max_passes):
        convergence_passes = pass_index + 1
        payload = _run_impl(
            str(video),
            request.work_dir,
            request.output_dir,
            glossary=list(request.glossary),
            aggressiveness=preset["aggressiveness"],
            cut_mode=preset["cut_mode"],
            targets=list(request.targets),
            auto_clean=request.auto_approve_clean,
            verify=True,
            full_verify=False,
            force=False,
            update_mode="auto",
        )
        if payload.get("ok") is not True:
            break
        if _protocol_plan_converged(payload):
            break
        if not request.auto_approve_clean:
            break
        signature = _protocol_plan_signature(payload)
        pending = _protocol_pending_count(payload)
        if (
            previous_signature is not None
            and signature == previous_signature
            and pending >= previous_pending
        ):
            stagnated = True
            break
        previous_signature = signature
        previous_pending = pending
    convergence_metadata: dict[str, object] = {
        "convergence_passes": convergence_passes,
        "stagnated": stagnated,
    }
    work = Path(
        str(payload.get("work_dir") or request.work_dir or ".")
    ).resolve()
    raw_plan = payload.get("plan")
    plan_payload: Mapping[str, object] = raw_plan if isinstance(raw_plan, dict) else {}
    raw_export = payload.get("export")
    export_payload: Mapping[str, object] = (
        raw_export if isinstance(raw_export, dict) else {}
    )
    raw_status = str(payload.get("status") or "")
    blocking_reasons, plan_path, verify_report_path = _plan_report_details(
        plan_payload,
        work,
    )
    if raw_status == "needs_review":
        paths = _paths_from_source(_review_bridge(work, request.output_dir), work)
        if not paths["job_state_path"]:
            paths["job_state_path"] = _fallback_review_job_state(work, request)
        _annotate_job_state(paths["job_state_path"], work, request)
        metrics = _build_protocol_metrics(
            plan_payload,
            paths["edited_transcript_path"],
            "",
            time.perf_counter() - started,
            work=work,
        )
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
            review_summary={
                **_review_summary(plan_payload, work),
                **convergence_metadata,
            },
        )
    if payload.get("ok") is True and raw_status in {
        "ok",
        "ok_with_advisories",
    }:
        paths = _paths_from_source(export_payload, work)
        if paths["job_state_path"]:
            _annotate_job_state(paths["job_state_path"], work, request)
        metrics = _build_protocol_metrics(
            plan_payload,
            paths["edited_transcript_path"],
            paths["kdenlive_path"],
            time.perf_counter() - started,
            work=work,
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
                **_review_summary(plan_payload, work),
                **convergence_metadata,
            },
        )
    paths = _paths_from_source(export_payload, work)
    if paths["job_state_path"]:
        _annotate_job_state(paths["job_state_path"], work, request)
    metrics = _build_protocol_metrics(
        plan_payload,
        paths["edited_transcript_path"],
        paths["kdenlive_path"],
        time.perf_counter() - started,
        work=work,
    )
    error_code = str(payload.get("error_code") or "")
    if raw_status == "export_failed":
        error_code = error_code or _export_error_code(export_payload)
    if not error_code:
        if raw_status == "analyze_failed":
            error_code = "analysis_failed"
        elif raw_status == "plan_failed":
            error_code = "planner_error"
        else:
            error_code = "failed"
    return DecupResult(
        ok=False,
        engine=_ENGINE,
        status="failed",
        **paths,
        metrics=metrics,
        error_code=error_code,
        blocking_reasons=blocking_reasons,
        plan_path=plan_path,
        verify_report_path=verify_report_path,
        review_summary={
            **_review_summary(plan_payload, work),
            **convergence_metadata,
        },
    )


def _protocol_run_cli(request_path: str) -> tuple[dict[str, Any], int]:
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
    parser = argparse.ArgumentParser(prog="vf_decup")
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
    transcript.add_argument("--compact", action="store_true")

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
        choices=["all_kept", "risky", "none", "trimmed"],
        default="all_kept",
    )
    plan.add_argument(
        "--cut-mode",
        choices=["hard", "j_cut", "l_cut"],
        default="hard",
    )
    plan.add_argument("--cut-offset-ms", type=int, default=120)
    plan.add_argument("--no-handle-check", action="store_true")
    plan.add_argument("--crossfade-ms", type=int)
    plan.add_argument("--word-gap-ms", type=int)
    plan.add_argument("--sentence-gap-ms", type=int)
    plan.add_argument("--min-cut-silence-ms", type=int)
    plan.add_argument("--edge-guard-ms", type=int)
    plan.add_argument("--max-pause-ms", type=int)
    plan.add_argument("--min-silence-ms", type=int)
    plan.add_argument("--pad-before-ms", type=int)
    plan.add_argument("--pad-after-ms", type=int)
    plan.add_argument("--no-auto-drop-hallucinations", action="store_true")
    plan.add_argument("--auto-drop-retakes", action="store_true")
    plan.add_argument("--discard-clip-id", action="append", type=int, default=[])
    plan.add_argument("--discard-word-id", action="append", type=int, default=[])
    plan.add_argument("--add-discard-word-id", action="append", type=int, default=[])
    plan.add_argument("--remove-discard-word-id", action="append", type=int, default=[])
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
    plan.add_argument("--full-verify", action="store_true")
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
        "--review-patch",
        action="append",
        default=[],
        help="Arquivo JSON (@caminho.json) de discard_ranges de revisão.",
    )
    plan.add_argument(
        "--require-full-read",
        action=argparse.BooleanOptionalAction,
        default=False,
    )

    review = subparsers.add_parser("review")
    review.add_argument("work_dir")
    review.add_argument("--include-clean-words", action="store_true")

    apply = subparsers.add_parser("apply")
    apply.add_argument("work_dir")
    apply.add_argument(
        "--aggressiveness",
        choices=["relaxed", "balanced", "tight"],
        default=None,
    )
    apply.add_argument("--word-gap-ms", type=int)
    apply.add_argument("--sentence-gap-ms", type=int)
    apply.add_argument("--min-cut-silence-ms", type=int)
    apply.add_argument("--edge-guard-ms", type=int)
    apply.add_argument("--crossfade-ms", type=int)
    apply.add_argument(
        "--cut-mode",
        choices=["hard", "j_cut", "l_cut"],
        default="hard",
    )
    apply.add_argument("--cut-offset-ms", type=int, default=120)
    apply.add_argument("--drop-word-id", action="append", type=int, default=[])
    apply.add_argument("--keep-word-id", action="append", type=int, default=[])
    apply.add_argument("--drop-clip-id", action="append", type=int, default=[])
    apply.add_argument("--keep-clip-id", action="append", type=int, default=[])
    apply.add_argument(
        "--confirm-drop-clip-id",
        action="append",
        type=int,
        default=[],
    )
    apply.add_argument(
        "--confirm-verify-clip-id",
        action="append",
        type=int,
        default=[],
    )
    apply.add_argument(
        "--trim-clips",
        action="append",
        default=[],
        help="ClipTrim JSON object/list or @caminho.json (PT-BR safe).",
    )
    apply.add_argument(
        "--discard-ranges",
        action="append",
        default=[],
        help="DiscardRange JSON object/list or @caminho.json.",
    )
    apply.add_argument(
        "--review-patch",
        action="append",
        default=[],
        help="Arquivo JSON (@caminho.json) de discard_ranges de revisão.",
    )
    apply.add_argument(
        "--mode",
        choices=["merge", "replace"],
        default="merge",
    )
    apply.add_argument(
        "--auto-clean",
        action=argparse.BooleanOptionalAction,
        default=True,
    )
    apply.add_argument(
        "--verify",
        action=argparse.BooleanOptionalAction,
        default=True,
    )
    apply.add_argument(
        "--full-verify",
        action=argparse.BooleanOptionalAction,
        default=False,
    )
    apply.add_argument("--dry-run", action="store_true")

    run = subparsers.add_parser("run")
    run.add_argument("video_path")
    run.add_argument("work_dir", nargs="?", default="")
    run.add_argument("--output-dir", default="")
    run.add_argument("--language", default="pt")
    run.add_argument("--model-size", default="large-v3")
    run.add_argument("--glossary", action="append", default=[])
    run.add_argument("--topic", default="")
    run.add_argument("--channel-profile", default="")
    run.add_argument(
        "--aggressiveness",
        choices=["relaxed", "balanced", "tight"],
        default=None,
    )
    run.add_argument("--word-gap-ms", type=int)
    run.add_argument("--sentence-gap-ms", type=int)
    run.add_argument("--min-cut-silence-ms", type=int)
    run.add_argument("--edge-guard-ms", type=int)
    run.add_argument(
        "--cut-mode",
        choices=["hard", "j_cut", "l_cut"],
        default="hard",
    )
    run.add_argument(
        "--target",
        action="append",
        choices=["kdenlive", "preview", "final"],
        default=None,
    )
    run.add_argument(
        "--auto-clean",
        action=argparse.BooleanOptionalAction,
        default=True,
    )
    run.add_argument(
        "--verify",
        action=argparse.BooleanOptionalAction,
        default=True,
    )
    run.add_argument(
        "--full-verify",
        action=argparse.BooleanOptionalAction,
        default=False,
    )
    run.add_argument("--force", action="store_true")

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
    return parser


def main(argv: list[str] | None = None) -> int:
    configure_clean_cli()
    args = _build_parser().parse_args(argv)
    if args.command == "protocol-run":
        payload, exit_code = _protocol_run_cli(args.request_json)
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
                compact=args.compact,
            )
        elif args.command == "analyze":
            payload = _analyze_impl(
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
        elif args.command == "review":
            payload = _review_impl(
                args.work_dir,
                include_clean_words=args.include_clean_words,
            )
        elif args.command == "apply":
            apply_aggressiveness = _resolve_aggressiveness(
                args.work_dir,
                args.aggressiveness,
                args.mode,
            )
            apply_patch_values = [
                *args.discard_ranges,
                *args.review_patch,
            ]
            apply_review_patch_path = _review_patch_path_from_values(
                apply_patch_values
            )
            apply_discard_ranges = _normalize_discard_range_payloads(
                [
                    item
                    for value in apply_patch_values
                    for item in _parse_json_items(
                        value,
                        "--discard-ranges",
                    )
                ]
            )
            payload = _apply_impl(
                args.work_dir,
                aggressiveness=apply_aggressiveness,
                word_gap_ms=args.word_gap_ms,
                sentence_gap_ms=args.sentence_gap_ms,
                min_cut_silence_ms=args.min_cut_silence_ms,
                edge_guard_ms=args.edge_guard_ms,
                crossfade_ms=args.crossfade_ms,
                cut_mode=args.cut_mode,
                cut_offset_ms=args.cut_offset_ms,
                drop_word_ids=args.drop_word_id,
                keep_word_ids=args.keep_word_id,
                drop_clip_ids=args.drop_clip_id,
                keep_clip_ids=args.keep_clip_id,
                confirm_drop_clip_ids=args.confirm_drop_clip_id,
                confirm_verify_clip_ids=args.confirm_verify_clip_id,
                trim_clips=(
                    [
                        item
                        for value in args.trim_clips
                        for item in _parse_json_items(value, "--trim-clips")
                    ]
                    if args.trim_clips
                    else None
                ),
                discard_ranges=(
                    apply_discard_ranges if apply_patch_values else None
                ),
                mode=args.mode,
                auto_clean=args.auto_clean,
                verify=args.verify,
                full_verify=args.full_verify,
                dry_run=args.dry_run,
            )
            if (
                payload.get("ok") is True
                and not args.dry_run
                and apply_review_patch_path
            ):
                payload = _merge_saved_plan_metadata(
                    args.work_dir,
                    payload,
                    {
                        "review_patch_path": apply_review_patch_path,
                        "revision_origin": "review_patch",
                    },
                )
        elif args.command == "run":
            run_aggressiveness = _resolve_aggressiveness(
                args.work_dir or None,
                args.aggressiveness,
                "merge" if args.work_dir else "replace",
            )
            payload = _run_impl(
                args.video_path,
                args.work_dir,
                args.output_dir,
                language=args.language,
                model_size=args.model_size,
                glossary=args.glossary,
                topic=args.topic,
                channel_profile=args.channel_profile,
                aggressiveness=run_aggressiveness,
                word_gap_ms=args.word_gap_ms,
                sentence_gap_ms=args.sentence_gap_ms,
                min_cut_silence_ms=args.min_cut_silence_ms,
                edge_guard_ms=args.edge_guard_ms,
                cut_mode=args.cut_mode,
                targets=list(args.target) if args.target else None,
                auto_clean=args.auto_clean,
                verify=args.verify,
                full_verify=args.full_verify,
                force=args.force,
            )
        elif args.command == "plan":
            plan_aggressiveness = _resolve_aggressiveness(
                args.work_dir,
                args.aggressiveness,
                args.update_mode,
            )
            review_patch_values = [
                *args.discard_range,
                *args.discard_ranges,
                *args.review_patch,
            ]
            review_patch_path = _review_patch_path_from_values(
                review_patch_values
            )
            revision_origin = (
                "review_patch"
                if (args.review_patch or review_patch_path)
                else ""
            )
            discard_range_items = _normalize_discard_range_payloads(
                [
                    item
                    for value in review_patch_values
                    for item in _parse_json_items(value, "--discard-ranges")
                ]
            )
            payload = _plan_impl(
                args.work_dir,
                plan_aggressiveness,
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
                discard_ranges=discard_range_items,
                discard_clip_ids=args.discard_clip_id,
                discard_word_ids=args.discard_word_id,
                add_discard_word_ids=args.add_discard_word_id,
                remove_discard_word_ids=args.remove_discard_word_id,
                confirm_keep_clip_ids=args.confirm_keep_clip_id,
                update_mode=args.update_mode,
                add_discard_clip_ids=args.add_discard_clip_id,
                remove_discard_clip_ids=args.remove_discard_clip_id,
                add_confirm_keep_clip_ids=args.add_confirm_keep_clip_id,
                confirm_drop_clip_ids=args.confirm_drop_clip_id,
                add_confirm_drop_clip_ids=args.add_confirm_drop_clip_id,
                confirm_verify_clip_ids=args.confirm_verify_clip_id,
                add_confirm_verify_clip_ids=args.add_confirm_verify_clip_id,
                inspect_long_gaps=not args.no_inspect_long_gaps,
                require_full_read=args.require_full_read,
                align_scope=args.align_scope,
                trim_clips=(
                    [
                        item
                        for value in args.trim_clips
                        for item in _parse_json_items(value, "--trim-clips")
                    ]
                    if args.trim_clips
                    else None
                ),
                add_trim_clips=[
                    item
                    for value in args.add_trim_clips
                    for item in _parse_json_items(
                        value, "--add-trim-clips"
                    )
                ],
                remove_trim_clip_ids=args.remove_trim_clip_id,
                verify_audio=args.verify_audio,
                auto_apply_safe_actions=args.auto_apply_safe_actions,
                force_verify=args.force_verify,
                word_gap_ms=args.word_gap_ms,
                sentence_gap_ms=args.sentence_gap_ms,
                min_cut_silence_ms=args.min_cut_silence_ms,
                edge_guard_ms=args.edge_guard_ms,
                full_verify=args.full_verify,
                crossfade_ms=args.crossfade_ms,
            )
            if payload.get("ok") is True and not args.dry_run:
                saved_plan_path = Path(args.work_dir) / "cut_plan.json"
                if saved_plan_path.is_file():
                    try:
                        saved_plan = json.loads(
                            saved_plan_path.read_text(
                                encoding="utf-8-sig"
                            )
                        )
                    except (OSError, ValueError):
                        saved_plan = None
                    if isinstance(saved_plan, dict):
                        if review_patch_path:
                            saved_plan["review_patch_path"] = review_patch_path
                        if revision_origin:
                            saved_plan["revision_origin"] = revision_origin
                        saved_plan.setdefault("review_patch_path", "")
                        saved_plan.setdefault("revision_origin", "")
                        saved_plan.setdefault("applied_discard_ranges", [])
                        write_json_atomic(saved_plan_path, saved_plan)
                        for key in (
                            "profile_used",
                            "verify_passed",
                            "export_blocked",
                            "blocking_reasons",
                            "applied_discard_ranges",
                            "review_patch_path",
                            "revision_origin",
                        ):
                            if key in saved_plan:
                                payload[key] = saved_plan[key]
        else:
            targets: list[ExportTarget] | None = (
                list(args.target) if args.target else None
            )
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
                    load_json_arg(args.text_corrections)
                    if args.text_corrections
                    else None
                ),
                intermediate=args.intermediate,
                require_verify=True,
            )
    except Exception as exc:
        if isinstance(exc, FileNotFoundError):
            error_code = (
                "source_missing"
                if args.command == "reuse-or-status"
                else "file_not_found"
            )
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
