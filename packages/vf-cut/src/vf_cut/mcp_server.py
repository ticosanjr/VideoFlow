# ruff: noqa: E402
"""FastMCP server exposing the four vf-cut tools."""

from __future__ import annotations

from vf_core.mcp_protocol import (
    configure_mcp_stdio_guard,
    configure_mcp_stdio_guard_if_server,
)

configure_mcp_stdio_guard_if_server(("vf-cut-mcp",), module_name=__name__)

import argparse
import asyncio
import hashlib
import inspect
import json
import os
import platform
import shutil
import sys
import tempfile
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import asdict
from datetime import UTC, datetime
from functools import wraps
from pathlib import Path
from typing import Any, Literal, get_type_hints
from uuid import uuid4

import numpy as np
from fastmcp import Context, FastMCP
from pydantic import ValidationError
from vf_core.contracts import (
    EditedTranscript,
    JobState,
    read_json_model,
    write_json_atomic,
)
from vf_core.envelope import canonical_final_kdenlive_path
from vf_core.ffmpeg import CoreMediaError, wrap_audio_to_black_mkv
from vf_core.mcp_protocol import install_mcp_error_middleware
from vf_core.melt import find_melt, render_kdenlive_mp4
from vf_core.profiles import load_channel_profile
from vf_core.progress import TaskProgress
from vf_core.transcript import locate_phrase as _core_locate_phrase
from vf_core.transcript import render_compact_script
from vf_core.video_cache import (
    clone_cached_base_job,
    compute_video_fingerprint,
    is_shared_cache_disabled,
    read_video_cache_index,
    record_base_export,
    resolve_video_cache_dir,
)
from vf_core.workspace import (
    ensure_project_layout,
    record_stage_metric,
    write_text_atomic,
)

from . import (  # noqa: F401
    __version__,
    aligner,
    nle,
    planner,
    planner_reports,
    verify,
)
from .asr import (
    build_hotwords,
    detect_cuda_available,
    extract_post_transcript_glossary_candidates,
    sample_clips_for_glossary,
    transcribe_clips,
)
from .clips import detect_atomic_clips
from .media import (
    NORM_VERSION,
    MediaError,
    ensure_analysis_assets,
    find_ffmpeg,
    find_ffprobe,
    load_wav_16k_float32,
    measure_loudness_details,
    probe_media,
    probe_nvenc,
    run_ffmpeg_safe,
)
from .models import (
    SAMPLE_RATE,
    AsrBackend,
    AtomicClip,
    ClipTrim,
    CutPlan,
    DiscardRange,
)

Aggressiveness = Literal["relaxed", "balanced", "tight"]
CutMode = Literal["hard", "j_cut", "l_cut"]
ExportTarget = Literal["kdenlive", "preview", "final"]

DEFAULT_EXPORT_TARGETS: tuple[ExportTarget, ...] = ("kdenlive",)

EXPORT_TARGETS: tuple[ExportTarget, ...] = ("kdenlive", "preview", "final")

mcp = FastMCP("vf-cut", version=__version__, strict_input_validation=True)
install_mcp_error_middleware(mcp)
_PROGRESS_LOCK = threading.Lock()
_EXPORT_LOCKS: dict[str, threading.Lock] = {}
_EXPORT_LOCKS_GUARD = threading.Lock()


def _work_dir_lock(work: Path) -> threading.Lock:
    """Return the lock serializing exports for one ``work_dir``."""
    key = str(Path(work).expanduser().resolve())
    with _EXPORT_LOCKS_GUARD:
        lock = _EXPORT_LOCKS.get(key)
        if lock is None:
            lock = threading.Lock()
            _EXPORT_LOCKS[key] = lock
        return lock


def _safe_stderr(message: str) -> None:
    try:
        print(message, file=sys.stderr)
    except (UnicodeEncodeError, OSError):
        try:
            sys.stderr.write(
                message.encode("ascii", "replace").decode("ascii") + "\n"
            )
        except (UnicodeEncodeError, OSError):
            pass


def _write_progress(work: Path, stage: str, current: int, total: int) -> None:
    percent = round(100.0 * current / total, 1) if total > 0 else 0.0
    payload = {
        "stage": stage,
        "current": current,
        "total": total,
        "percent": percent,
        "updated_at": datetime.now(UTC).isoformat(),
    }
    with _PROGRESS_LOCK:
        work.mkdir(parents=True, exist_ok=True)
        temporary = work / ".progress.tmp"
        temporary.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        os.replace(temporary, work / "progress.json")
    _safe_stderr(f"[vf-cut] {stage} {current}/{total}")


ProgressCallback = Callable[[str, int, int], None]


def _emit_progress(
    work: Path,
    stage: str,
    current: int,
    total: int,
    callback: ProgressCallback | None,
) -> None:
    _write_progress(work, stage, current, total)
    if callback is not None:
        callback(stage, current, total)


def _report_context_progress(
    loop: asyncio.AbstractEventLoop,
    ctx: Context | None,
    stage: str,
    current: int,
    total: int,
) -> None:
    if ctx is None:
        return
    try:
        future = asyncio.run_coroutine_threadsafe(
            ctx.report_progress(
                progress=float(current),
                total=float(total),
                message=stage,
            ),
            loop,
        )
        future.result(timeout=2.0)
    except Exception as exc:
        _safe_stderr(
            f"[vf-cut] progress warning: {type(exc).__name__}: {exc}"
        )


async def _run_with_progress(
    ctx: Context | None,
    fn: Callable[..., dict[str, object]],
    *args: object,
    **kwargs: object,
) -> dict[str, object]:
    loop = asyncio.get_running_loop()

    def progress(stage: str, current: int, total: int) -> None:
        _report_context_progress(loop, ctx, stage, current, total)

    kwargs["progress_cb"] = progress
    return await asyncio.to_thread(fn, *args, **kwargs)


_FIX_HINTS = {
    "merge_mode_requires_add_params": (
        "Use add_trim_clips/add_discard_clip_ids/add_confirm_* "
        "com update_mode='merge' ou troque para update_mode='replace'."
    ),
    "validation_error": "Revise os parametros da tool antes de repetir.",
    "invalid_plan_args": (
        "Revise update_mode, listas de IDs e trim_clips/confirm_* "
        "enviados ao cut_plan antes de repetir."
    ),
    "planner_error": (
        "Rode cut_analyze/cut_transcript, confira work_dir e "
        "cut_plan.json, e resolva o erro do planejador antes de repetir."
    ),
    "trim_bounds_conflict": (
        "Ajuste trim_start_at_word_index e trim_end_before_word_index "
        "para manter início < fim no mesmo clipe; use update_mode='merge' "
        "com add_trim_clips coerente."
    ),
    "trim_word_mismatch": (
        "Confira expected_start_word/expected_end_before_word com "
        "cut_transcript(include_words=True) e corrija o índice da palavra."
    ),
    "trim_index_out_of_range": (
        "Use índices de palavra dentro de 0..len(words) conforme "
        "cut_transcript(include_words=True) antes de repetir o cut_plan."
    ),
    "overlapping_excisions": (
        "Separe ou una excise_ranges sobrepostas no mesmo clip_id "
        "antes de reaplicar o cut_plan."
    ),
    "replace_dropped_previous_trims": (
        'Use update_mode="merge" com add_trim_clips para preservar os '
        "trims salvos em cut_plan.json em vez de substituí-los."
    ),
    "auto_apply_replaced_saved_plan": (
        "Rode auto_apply_safe_actions=True primeiro sem listas manuais "
        "e depois refine com update_mode='merge' + "
        "add_discard_clip_ids/add_trim_clips"
    ),
    "file_not_found": "Confira o caminho do video/work_dir e rode cut_analyze.",
    "executable_not_found": (
        "Instale o FFmpeg/ffprobe e garanta que estao no PATH."
    ),
    "ffmpeg_timeout": (
        "Reduza a duracao/qualidade, feche outros processos ou aumente "
        "VF_CUT_FFMPEG_TIMEOUT."
    ),
    "render_cancelled": "Outro bloco falhou; corrija o erro e reinicie o export.",
    "media_error": "Leia stderr_tail, corrija o comando/arquivo e repita.",
    "output_file_locked": "Feche o MP4 no player e exporte novamente.",
    "insufficient_disk_space": "Libere espaco em disco antes de exportar.",
    "repetition_gate_blocked": (
        "Rode cut_plan e resolva residual_repetitions antes do cut_export."
    ),
    "destructive_drop_unconfirmed": (
        "Confirme os clipes únicos em confirm_drop_clip_ids ou restaure "
        "com remove_discard_clip_ids antes do cut_export."
    ),
    "verify_not_run": (
        "Rode cut_plan(verify_audio=True, dry_run=False) antes do cut_export."
    ),
    "verify_issues_pending": (
        "Resolva os silêncios e repetições em verify_script.md usando "
        "numbered_words e trim_clips/excise_ranges/discard_clip_ids; "
        "autocorreção (palavra trocada) NÃO pode ser liberada com "
        "confirm_verify_clip_ids; use a confirmação só para ênfase "
        "idêntica. Depois rode verify_audio=True de novo."
    ),
    "aligner_probe_failed": (
        "O forward CTC falhou. Rode uv sync --extra align, confira CUDA "
        "e o campo aligner.probe.error antes de analisar."
    ),
    "aligner_unavailable": (
        "Extra align indisponivel (torch/transformers/modelo). Rode "
        "uv sync --extra align antes de analisar."
    ),
    "vad_failed": (
        "O VAD nao detectou fala no audio sintetico de verificacao; "
        "confira FFmpeg/flite e rode cut_health novamente."
    ),
    "incomplete_transcript_read": (
        "Leia 100% dos blocos com cut_transcript(limit=40, overlap=5) "
        "antes de chamar cut_plan."
    ),
    "render_gate_failed": (
        "Verifique frames/duracao do preview e o plano de corte."
    ),
    "unsupported_export_target": (
        "Use apenas targets suportados: 'kdenlive' (padrao), "
        "'preview' ou 'final' (MP4 opt-in via melt)."
    ),
    "melt_missing": (
        "preview/final exigem melt (Kdenlive): instale o Kdenlive "
        "ou defina VF_MELT_PATH; o target 'kdenlive' nao precisa de melt."
    ),
    "internal_error": "Leia a mensagem de erro e os logs do servidor MCP.",
}


_PLAN_ERROR_CODES = (
    "trim_bounds_conflict",
    "trim_word_mismatch",
    "trim_index_out_of_range",
    "overlapping_excisions",
)


def _plan_error_code(exc: Exception) -> str:
    message = str(exc)
    for token in _PLAN_ERROR_CODES:
        if token in message:
            return token
    if (
        "trim_start_at_word_index must be less than "
        "trim_end_before_word_index" in message
    ):
        return "trim_bounds_conflict"
    if "merge_mode_requires_add_params" in message:
        return "merge_mode_requires_add_params"
    if isinstance(exc, planner.PlannerError):
        return "planner_error"
    return "invalid_plan_args"


def _plan_error_payload(exc: Exception) -> dict[str, object]:
    code = _plan_error_code(exc)
    return {
        "ok": False,
        "tool": "cut_plan",
        "error_code": code,
        "error": f"{type(exc).__name__}: {exc}",
        "fix_hint": _FIX_HINTS.get(code, _FIX_HINTS["internal_error"]),
    }


def _tool_error(fn: Callable[..., dict[str, object]], exc: Exception) -> dict[str, object]:
    if isinstance(exc, MediaError):
        code = exc.code or "media_error"
        payload: dict[str, object] = {
            "ok": False,
            "tool": fn.__name__,
            "error": f"{type(exc).__name__}: {exc}",
            "error_code": code,
            "fix_hint": _FIX_HINTS.get(code, _FIX_HINTS["internal_error"]),
        }
        for key in ("stage", "command_preview", "stderr_tail", "exit_code"):
            value = getattr(exc, key, None)
            if value:
                payload[key] = value
        return payload

    if isinstance(exc, FileNotFoundError):
        code = "file_not_found"
    elif isinstance(exc, PermissionError):
        code = "output_file_locked"
    elif isinstance(exc, (planner.PlannerError, ValidationError)):
        code = _plan_error_code(exc)
    elif isinstance(exc, ValueError) and (
        "merge_mode_requires_add_params" in str(exc)
    ):
        code = "merge_mode_requires_add_params"
    elif isinstance(exc, ValueError):
        code = next(
            (
                token
                for token in _PLAN_ERROR_CODES
                if token in str(exc)
            ),
            "validation_error",
        )
    elif isinstance(exc, TypeError):
        code = "validation_error"
    else:
        code = "internal_error"
    return {
        "ok": False,
        "tool": fn.__name__,
        "error": f"{type(exc).__name__}: {exc}",
        "error_code": code,
        "fix_hint": _FIX_HINTS.get(code, _FIX_HINTS["internal_error"]),
    }


def _resolved_tool_signature(
    fn: Callable[..., Any],
) -> tuple[inspect.Signature, dict[str, Any]]:
    try:
        signature = inspect.signature(fn, eval_str=True)
    except Exception:
        signature = inspect.signature(fn)
    try:
        hints = get_type_hints(fn, include_extras=True)
    except Exception:
        hints = {}
    return signature, hints


def tool_guard(fn: Callable[..., Any]) -> Callable[..., Any]:
    signature, hints = _resolved_tool_signature(fn)
    if inspect.iscoroutinefunction(fn):
        @wraps(fn)
        async def async_guarded(*args: object, **kwargs: object) -> object:
            try:
                return await fn(*args, **kwargs)
            except Exception as exc:
                return _tool_error(fn, exc)

        async_guarded.__signature__ = signature  # type: ignore[attr-defined]
        if hints:
            async_guarded.__annotations__ = hints
        return async_guarded

    @wraps(fn)
    def guarded(*args: object, **kwargs: object) -> dict[str, object]:
        try:
            return fn(*args, **kwargs)
        except Exception as exc:
            return _tool_error(fn, exc)

    guarded.__signature__ = signature  # type: ignore[attr-defined]
    if hints:
        guarded.__annotations__ = hints
    return guarded


def _write_json(path: Path, payload: object) -> None:
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def _write_json_atomic(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temp_name = tempfile.mkstemp(
        prefix=f".{path.name}.",
        suffix=".tmp",
        dir=path.parent,
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(
                json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
            )
        os.replace(temp_name, path)
    except Exception:
        try:
            os.unlink(temp_name)
        except OSError:
            pass
        raise


def _transcript_sha256(work: Path) -> str:
    return hashlib.sha256(
        (work / "transcript.json").read_bytes()
    ).hexdigest()


def _clip_ids_from_transcript(transcript: dict[str, object]) -> set[int]:
    clips = transcript.get("clips")
    if not isinstance(clips, list):
        return set()
    ids: set[int] = set()
    for clip in clips:
        if not isinstance(clip, dict):
            continue
        clip_id = clip.get("clip_id")
        if isinstance(clip_id, int) and not isinstance(clip_id, bool):
            ids.add(clip_id)
    return ids


def _read_state(work: Path) -> dict[str, object] | None:
    path = work / "read_state.json"
    if not path.is_file():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError):
        return None
    return payload if isinstance(payload, dict) else None


def _state_read_ids(state: dict[str, object] | None) -> set[int]:
    if state is None:
        return set()
    raw = state.get("read_clip_ids", [])
    if not isinstance(raw, list):
        return set()
    return {
        item
        for item in raw
        if isinstance(item, int) and not isinstance(item, bool)
    }


def _reset_read_state(
    work: Path,
    transcript: dict[str, object],
) -> dict[str, object]:
    ids = _clip_ids_from_transcript(transcript)
    state: dict[str, object] = {
        "analysis_sha256": _transcript_sha256(work),
        "total_clips": len(ids),
        "read_clip_ids": [],
    }
    _write_json_atomic(work / "read_state.json", state)
    return state


def _record_read_state(
    work: Path,
    transcript: dict[str, object],
    clip_ids: Sequence[int],
    next_offset: int | None = None,
) -> dict[str, object]:
    all_ids = _clip_ids_from_transcript(transcript)
    sha = _transcript_sha256(work)
    state = _read_state(work)
    if (
        state is None
        or state.get("analysis_sha256") != sha
        or state.get("total_clips") != len(all_ids)
    ):
        read_ids: set[int] = set()
    else:
        read_ids = _state_read_ids(state) & all_ids
    read_ids.update(clip_id for clip_id in clip_ids if clip_id in all_ids)
    updated: dict[str, object] = {
        "analysis_sha256": sha,
        "total_clips": len(all_ids),
        "read_clip_ids": sorted(read_ids),
    }
    _write_json_atomic(work / "read_state.json", updated)
    return {
        "read": len(read_ids),
        "total": len(all_ids),
        "complete": read_ids == all_ids and next_offset is None,
    }


def _incomplete_read_payload(
    work: Path,
) -> dict[str, object] | None:
    transcript = _load_transcript(work)
    all_ids = _clip_ids_from_transcript(transcript)
    if not all_ids:
        return None
    state = _read_state(work)
    sha = _transcript_sha256(work)
    if (
        state is None
        or state.get("analysis_sha256") != sha
        or state.get("total_clips") != len(all_ids)
    ):
        read_ids: set[int] = set()
    else:
        read_ids = _state_read_ids(state) & all_ids
    missing = sorted(all_ids - read_ids)
    if not missing:
        return None
    ordered = sorted(all_ids)
    next_offset = ordered.index(missing[0])
    return {
        "ok": False,
        "error_code": "incomplete_transcript_read",
        "unread_count": len(missing),
        "next_unread_offset": next_offset,
        "fix_hint": (
            "Leia 100% dos blocos com "
            f"cut_transcript(offset={next_offset}, limit=40, overlap=5) "
            "antes de chamar cut_plan."
        ),
    }


def _manifest_matches(
    work: Path,
    video: Path,
    language: str,
    model_size: str,
    min_silence_ms: int,
    silence_threshold_db: float | None,
    non_speech_min_sec: float,
    non_speech_min_db: float,
    vad_threshold: float,
    initial_prompt: str,
    prompt_sha256: str | None = None,
    norm_version: str = NORM_VERSION,
    asr_backend: AsrBackend = "faster_whisper",
    hotwords: str | None = None,
) -> bool:
    expected_prompt_hash = prompt_sha256 or hashlib.sha256(
        initial_prompt.encode()
    ).hexdigest()
    manifest_path = work / "manifest.json"
    required = (
        work / "media.json",
        work / "analysis.json",
        work / "analysis_16k.wav",
        work / "rms_10ms.npy",
        work / "transcript.json",
        work / "clips.json",
    )
    if not manifest_path.is_file() or not all(path.is_file() for path in required):
        return False
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError):
        return False
    stat = video.stat()
    return (
        manifest.get("version") == __version__
        and manifest.get("source_path") == str(video)
        and manifest.get("source_mtime_ns") == stat.st_mtime_ns
        and manifest.get("source_size") == stat.st_size
        and manifest.get("language") == language
        and manifest.get("model_size") == model_size
        and manifest.get("model_used", model_size) == model_size
        and bool(manifest.get("device_used"))
        and bool(manifest.get("compute_type"))
        and manifest.get("min_silence_ms") == min_silence_ms
        and manifest.get("silence_threshold_db") == silence_threshold_db
        and manifest.get("non_speech_min_sec") == non_speech_min_sec
        and manifest.get("non_speech_min_db") == non_speech_min_db
        and manifest.get("vad_threshold") == vad_threshold
        and manifest.get("asr_backend", "faster_whisper") == asr_backend
        and manifest.get("initial_prompt") == initial_prompt
        and manifest.get("prompt_sha256") == expected_prompt_hash
        and manifest.get("hotwords_used") == hotwords
        and manifest.get("norm_version") == norm_version
    )


def _load_transcript(work: Path) -> dict[str, object]:
    path = work / "transcript.json"
    if not path.is_file():
        raise FileNotFoundError(
            f"transcript.json not found in {work}; run cut_analyze first"
        )
    payload = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(payload, dict):
        raise ValueError("transcript.json must contain an object")
    return payload


def _av_start_offset_sec(info: object) -> float:
    return float(
        getattr(info, "audio_start_time_sec", 0.0)
        or 0.0
    ) - float(
        getattr(info, "video_start_time_sec", 0.0)
        or 0.0
    )


def _raw_clips_cache_key(
    video: Path,
    *,
    min_silence_ms: int,
    silence_threshold_db: float | None,
    av_start_offset_sec: float,
) -> dict[str, object]:
    stat = video.stat()
    return {
        "version": __version__,
        "source_size": stat.st_size,
        "source_mtime_ns": stat.st_mtime_ns,
        "norm_version": NORM_VERSION,
        "min_silence_ms": min_silence_ms,
        "silence_threshold_db": silence_threshold_db,
        "av_start_offset_sec": round(float(av_start_offset_sec), 6),
    }


def _load_or_detect_raw_clips(
    video: Path,
    work: Path,
    audio: np.ndarray,
    rms: np.ndarray,
    *,
    min_silence_ms: int,
    silence_threshold_db: float | None,
    non_speech_min_sec: float,
    non_speech_min_db: float,
    vad_threshold: float,
    av_start_offset_sec: float,
) -> list[AtomicClip]:
    cache_path = work / "raw_clips.json"
    key = _raw_clips_cache_key(
        video,
        min_silence_ms=min_silence_ms,
        silence_threshold_db=silence_threshold_db,
        av_start_offset_sec=av_start_offset_sec,
    )
    if cache_path.is_file():
        try:
            payload = json.loads(
                cache_path.read_text(encoding="utf-8-sig")
            )
            raw = payload.get("clips") if isinstance(payload, dict) else None
            if (
                isinstance(payload, dict)
                and isinstance(raw, list)
                and all(payload.get(name) == value for name, value in key.items())
            ):
                return [
                    AtomicClip.model_validate(item)
                    for item in raw
                ]
        except (OSError, json.JSONDecodeError, ValueError):
            pass

    clips = detect_atomic_clips(
        audio,
        rms,
        min_silence_ms=min_silence_ms,
        silence_threshold_db=silence_threshold_db,
        non_speech_min_sec=non_speech_min_sec,
        non_speech_min_db=non_speech_min_db,
        vad_threshold=vad_threshold,
        av_start_offset_sec=av_start_offset_sec,
    )
    _write_json(
        cache_path,
        {
            **key,
            "clips": [clip.model_dump(mode="json") for clip in clips],
        },
    )
    return clips


_AUDIO_ONLY_EXTENSIONS = {".wav", ".mp3", ".m4a", ".flac", ".ogg", ".opus"}


def _is_pure_audio_input(path: Path) -> bool:
    """True for audio-only containers (no video stream)."""
    if path.suffix.casefold() in _AUDIO_ONLY_EXTENSIONS:
        return True
    try:
        from vf_core.ffmpeg import probe_media as _core_probe

        info = _core_probe(path)
        return bool(info.has_audio and not info.has_video)
    except Exception:  # noqa: BLE001 - probe is best-effort here
        return False


def _canvas_for_audio(source: Path, work: Path) -> Path:
    """Black-video canvas for pure audio (cached by mtime)."""
    canvas = work / f".{source.stem}_canvas.mkv"
    if canvas.is_file() and canvas.stat().st_mtime >= source.stat().st_mtime:
        return canvas
    return wrap_audio_to_black_mkv(source, canvas)


def _shared_cache_enabled() -> bool:
    return not is_shared_cache_disabled()


def _shared_cut_work(video: Path) -> Path:
    return resolve_video_cache_dir(video) / "cut_work"


_SHARED_CUT_FILES = (
    "transcript.json",
    "clips.json",
    "analysis.json",
    "manifest.json",
    "media.json",
    "analysis_16k.wav",
    "rms_10ms.npy",
)


def _hydrate_shared_cut_cache(
    work: Path,
    video: Path,
    *,
    language: str,
    model_size: str,
    asr_backend: str,
) -> bool:
    """Copy a matching shared-cache analysis into ``work`` (no Whisper)."""
    if not _shared_cache_enabled():
        return False
    shared = _shared_cut_work(video)
    if shared.resolve() == work.resolve():
        return False
    meta_path = shared / "cut_cache_meta.json"
    if not meta_path.is_file():
        return False
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, json.JSONDecodeError):
        return False
    if not isinstance(meta, dict):
        return False
    if (
        meta.get("video_fingerprint")
        != compute_video_fingerprint(video)
        or meta.get("language") != language
        or meta.get("model_size") != model_size
        or meta.get("asr_backend") != asr_backend
    ):
        return False
    if not all((shared / name).is_file() for name in _SHARED_CUT_FILES):
        return False
    work.mkdir(parents=True, exist_ok=True)
    for name in _SHARED_CUT_FILES:
        shutil.copy2(shared / name, work / name)
    return True


def _mirror_cut_cache_to_shared(
    work: Path,
    video: Path,
    *,
    language: str,
    model_size: str,
    asr_backend: str,
) -> None:
    """Mirror a finished work-dir analysis into the shared cache."""
    if not _shared_cache_enabled():
        return
    shared = _shared_cut_work(video)
    if shared.resolve() == work.resolve():
        shared.mkdir(parents=True, exist_ok=True)
    else:
        shared.mkdir(parents=True, exist_ok=True)
        for name in _SHARED_CUT_FILES:
            source = work / name
            if source.is_file():
                shutil.copy2(source, shared / name)
    write_text_atomic(
        shared / "cut_cache_meta.json",
        json.dumps(
            {
                "video_fingerprint": compute_video_fingerprint(video),
                "language": language,
                "model_size": model_size,
                "asr_backend": asr_backend,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
    )


def _analyze_impl(
    video_path: str,
    work_dir: str = "",
    language: str = "pt",
    model_size: str = "large-v3",
    force: bool = False,
    initial_prompt: str = "",
    glossary: list[str] | None = None,
    topic: str = "",
    asr_backend: AsrBackend = "faster_whisper",
    min_silence_ms: int = 220,
    silence_threshold_db: float | None = None,
    non_speech_min_sec: float = 1.2,
    non_speech_min_db: float = -24.0,
    vad_threshold: float = 0.30,
    progress_cb: ProgressCallback | None = None,
    sample_only: bool = False,
    channel_profile: str = "",
) -> dict[str, object]:
    video = Path(video_path).resolve()
    if not video.is_file():
        raise FileNotFoundError(f"video not found: {video}")
    if str(work_dir).strip():
        work = Path(work_dir).resolve()
    elif _shared_cache_enabled():
        work = _shared_cut_work(video)
    else:
        work = (Path.cwd() / "cut_work").resolve()
    _is_shared_work = _shared_cache_enabled() and work == _shared_cut_work(
        video
    )
    work.mkdir(parents=True, exist_ok=True)
    glossary_terms = [term for term in (glossary or []) if term.strip()]
    if channel_profile:
        try:
            profile = load_channel_profile(channel_profile)
        except ValueError:
            profile = None
        if profile is not None:
            for term in profile.default_glossary:
                if term and term not in glossary_terms:
                    glossary_terms.append(term)
    audio_only_input = _is_pure_audio_input(video)
    if audio_only_input:
        video = _canvas_for_audio(video, work)
    resolved_prompt = initial_prompt.strip()
    hotwords_used = build_hotwords(glossary_terms, topic)
    prompt_sha256 = hashlib.sha256(
        f"{resolved_prompt}\0{hotwords_used or ''}".encode()
    ).hexdigest()
    task_progress = TaskProgress(work, "analyze", 3)
    _emit_progress(work, "analyze", 0, 3, progress_cb)
    task_progress.update(0, "analyze")
    analysis_path = work / "analysis.json"

    if sample_only:
        assets = ensure_analysis_assets(video, work, force=force)
        info = assets.media
        audio = load_wav_16k_float32(assets.wav_path)
        rms = np.load(assets.rms_path, allow_pickle=False)
        av_offset = _av_start_offset_sec(info)
        clips = _load_or_detect_raw_clips(
            video,
            work,
            audio,
            rms,
            min_silence_ms=min_silence_ms,
            silence_threshold_db=silence_threshold_db,
            non_speech_min_sec=non_speech_min_sec,
            non_speech_min_db=non_speech_min_db,
            vad_threshold=vad_threshold,
            av_start_offset_sec=av_offset,
        )
        sample = sample_clips_for_glossary(
            clips,
            audio,
            language=language,
            model_size=model_size,
            asr_backend=asr_backend,
        )
        sample_text = str(sample.get("sample_text") or "")
        pseudo_clips = (
            [{"kind": "speech", "text": sample_text}]
            if sample_text.strip()
            else []
        )
        post_candidates = extract_post_transcript_glossary_candidates(
            pseudo_clips,  # type: ignore[arg-type]
            glossary_terms,
        )
        _emit_progress(work, "analyze", 3, 3, progress_cb)
        task_progress.update(3, "analyze")
        return {
            "ok": True,
            "sample_only": True,
            "post_glossary_candidates": post_candidates,
            "cached": assets.cached,
            "work_dir": str(work),
            "analysis_json": str(assets.analysis_json),
            "transcript_path": None,
            "clips_path": None,
            "duration_sec": info.duration_sec,
            "detected_clip_count": len(clips),
            "speech_clip_count": sum(
                clip.kind == "speech" for clip in clips
            ),
            "av_start_offset_sec": av_offset,
            "model_size": model_size,
            "language": language,
            "asr_backend": asr_backend,
            **sample,
        }

    reused_shared = False
    if not force:
        reused_shared = _hydrate_shared_cut_cache(
            work,
            video,
            language=language,
            model_size=model_size,
            asr_backend=asr_backend,
        )
    if not force and _manifest_matches(
        work,
        video,
        language,
        model_size,
        min_silence_ms,
        silence_threshold_db,
        non_speech_min_sec,
        non_speech_min_db,
        vad_threshold,
        resolved_prompt,
        prompt_sha256,
        NORM_VERSION,
        asr_backend=asr_backend,
        hotwords=hotwords_used,
    ):
        transcript = _load_transcript(work)
        clips_payload = transcript.get("clips", [])
        if not isinstance(clips_payload, list):
            clips_payload = []
        analysis_payload: dict[str, object] = {}
        if analysis_path.is_file():
            try:
                loaded = json.loads(
                    analysis_path.read_text(encoding="utf-8-sig")
                )
                if isinstance(loaded, dict):
                    analysis_payload = loaded
            except (OSError, json.JSONDecodeError):
                analysis_payload = {}
        device_used = str(
            analysis_payload.get("device_used")
            or transcript.get("device_used")
            or transcript.get("device")
            or ""
        )
        speech_count = sum(
            item.get("kind", "speech") == "speech"
            for item in clips_payload
            if isinstance(item, dict)
        )
        post_candidates = extract_post_transcript_glossary_candidates(
            clips_payload,  # type: ignore[arg-type]
            glossary_terms,
        )
        _emit_progress(work, "analyze", 3, 3, progress_cb)
        task_progress.update(3, "analyze")
        _mirror_cut_cache_to_shared(
            work,
            video,
            language=language,
            model_size=model_size,
            asr_backend=asr_backend,
        )
        return {
            "ok": True,
            "reused_from_shared_cache": bool(
                reused_shared or _is_shared_work
            ),
            "cached": True,
            "post_glossary_candidates": post_candidates,
            "work_dir": str(work),
            "analysis_json": str(analysis_path),
            "clips_path": str(work / "clips.json"),
            "clip_count": len(clips_payload),
            "speech_clip_count": speech_count,
            "non_speech_clip_count": len(clips_payload) - speech_count,
            "model_size": model_size,
            "model_used": str(
                analysis_payload.get("model_used") or model_size
            ),
            "language": str(transcript.get("language") or language),
            "device": device_used,
            "device_used": device_used,
            "device_requested": analysis_payload.get("device_requested"),
            "cuda_fallback_reason": analysis_payload.get(
                "cuda_fallback_reason"
            ),
            "asr_backend": transcript.get("asr_backend", asr_backend),
            "min_silence_ms": min_silence_ms,
            "silence_threshold_db": silence_threshold_db,
            "non_speech_min_sec": non_speech_min_sec,
            "non_speech_min_db": non_speech_min_db,
            "vad_threshold": vad_threshold,
            "editorial_counts": transcript.get("editorial_counts", {}),
            "hotwords_used": transcript.get("hotwords_used"),
            "initial_prompt": resolved_prompt,
            "initial_prompt_used": resolved_prompt,
            "prompt_sha256": prompt_sha256,
            "norm_version": NORM_VERSION,
            "input_lufs": float(
                analysis_payload.get("input_lufs", 0.0) or 0.0
            ),
            "applied_gain_db": float(
                analysis_payload.get("applied_gain_db", 0.0) or 0.0
            ),
            "output_lufs": float(
                analysis_payload.get("output_lufs", 0.0) or 0.0
            ),
        }

    assets = ensure_analysis_assets(video, work, force=force)
    _emit_progress(work, "analyze", 1, 3, progress_cb)
    task_progress.update(1, "analyze")
    info = assets.media
    audio = load_wav_16k_float32(assets.wav_path)
    rms = np.load(assets.rms_path, allow_pickle=False)
    clips = _load_or_detect_raw_clips(
        video,
        work,
        audio,
        rms,
        min_silence_ms=min_silence_ms,
        silence_threshold_db=silence_threshold_db,
        non_speech_min_sec=non_speech_min_sec,
        non_speech_min_db=non_speech_min_db,
        vad_threshold=vad_threshold,
        av_start_offset_sec=_av_start_offset_sec(info),
    )
    transcription = transcribe_clips(
        clips,
        audio,
        language=language,
        model_size=model_size,
        asr_backend=asr_backend,
        glossary=glossary_terms,
        topic=topic,
        initial_prompt=resolved_prompt,
        video_path=str(video),
    )
    clips_out = transcription.clips
    clips_payload = [
        clip.model_dump(mode="json") for clip in clips_out
    ]
    speech_count = sum(clip.kind == "speech" for clip in clips_out)
    editorial_counts = transcription.editorial_counts
    transcript = {
        "version": "3.3",
        "clips": clips_payload,
        "clip_count": len(clips_out),
        "speech_clip_count": speech_count,
        "non_speech_clip_count": len(clips_out) - speech_count,
        "language": transcription.language,
        "language_probability": transcription.language_probability,
        "duration_sec": transcription.duration_sec,
        "model_size": transcription.model_size,
        "model_used": transcription.model_size,
        "device": transcription.device_used,
        "device_used": transcription.device_used,
        "device_requested": transcription.device_requested,
        "cuda_fallback_reason": transcription.cuda_fallback_reason,
        "compute_type": transcription.compute_type,
        "asr_backend": asr_backend,
        "min_silence_ms": min_silence_ms,
        "silence_threshold_db": silence_threshold_db,
        "non_speech_min_sec": non_speech_min_sec,
        "non_speech_min_db": non_speech_min_db,
        "vad_threshold": vad_threshold,
        "editorial_counts": editorial_counts,
        "hotwords_used": hotwords_used,
        "initial_prompt": resolved_prompt,
        "prompt_sha256": prompt_sha256,
        "norm_version": NORM_VERSION,
        "input_lufs": assets.input_lufs,
        "applied_gain_db": assets.applied_gain_db,
        "output_lufs": assets.output_lufs,
    }
    _write_json(work / "transcript.json", transcript)
    _write_json(
        work / "clips.json",
        {"version": "3.3", "clips": clips_payload},
    )
    _reset_read_state(work, transcript)
    _emit_progress(work, "analyze", 3, 3, progress_cb)
    task_progress.update(3, "analyze")

    analysis_payload = json.loads(
        assets.analysis_json.read_text(encoding="utf-8-sig")
    )
    analysis_payload.update(
        {
            "version": __version__,
            "model_size": transcription.model_size,
            "model_used": transcription.model_size,
            "device_used": transcription.device_used,
            "device_requested": transcription.device_requested,
            "cuda_fallback_reason": transcription.cuda_fallback_reason,
            "compute_type": transcription.compute_type,
            "clip_count": len(clips_out),
            "speech_clip_count": speech_count,
            "non_speech_clip_count": len(clips_out) - speech_count,
            "language": transcription.language,
            "editorial_counts": editorial_counts,
            "min_silence_ms": min_silence_ms,
            "silence_threshold_db": silence_threshold_db,
            "non_speech_min_sec": non_speech_min_sec,
            "non_speech_min_db": non_speech_min_db,
            "vad_threshold": vad_threshold,
            "asr_backend": asr_backend,
            "hotwords_used": hotwords_used,
            "initial_prompt": resolved_prompt,
            "initial_prompt_used": resolved_prompt,
            "prompt_sha256": prompt_sha256,
            "norm_version": NORM_VERSION,
            "input_lufs": assets.input_lufs,
            "applied_gain_db": assets.applied_gain_db,
            "output_lufs": assets.output_lufs,
            "cache_hit": False,
            "transcript_path": str(work / "transcript.json"),
            "clips_path": str(work / "clips.json"),
            "manifest_path": str(work / "manifest.json"),
        }
    )
    _write_json(assets.analysis_json, analysis_payload)
    _write_json(work / "analysis_cache.json", analysis_payload)

    stat = video.stat()
    _write_json(
        work / "manifest.json",
        {
            "version": __version__,
            "source_path": str(video),
            "source_mtime_ns": stat.st_mtime_ns,
            "source_size": stat.st_size,
            "language": language,
            "model_size": model_size,
            "model_used": transcription.model_size,
            "device": transcription.device_used,
            "device_used": transcription.device_used,
            "device_requested": transcription.device_requested,
            "cuda_fallback_reason": transcription.cuda_fallback_reason,
            "compute_type": transcription.compute_type,
            "analysis_json": str(assets.analysis_json),
            "min_silence_ms": min_silence_ms,
            "silence_threshold_db": silence_threshold_db,
            "non_speech_min_sec": non_speech_min_sec,
            "non_speech_min_db": non_speech_min_db,
            "vad_threshold": vad_threshold,
            "asr_backend": asr_backend,
            "hotwords_used": hotwords_used,
            "initial_prompt": resolved_prompt,
            "prompt_sha256": prompt_sha256,
            "norm_version": NORM_VERSION,
            "input_lufs": assets.input_lufs,
            "applied_gain_db": assets.applied_gain_db,
            "output_lufs": assets.output_lufs,
            "clip_count": len(clips_out),
            "speech_clip_count": speech_count,
            "non_speech_clip_count": len(clips_out) - speech_count,
            "editorial_counts": editorial_counts,
            "glossary": glossary_terms,
            "channel_profile": channel_profile,
            "audio_only": audio_only_input,
        },
    )

    _mirror_cut_cache_to_shared(
        work,
        video,
        language=language,
        model_size=model_size,
        asr_backend=asr_backend,
    )
    return {
        "ok": True,
        "reused_from_shared_cache": False,
        "cached": False,
        "post_glossary_candidates": (
            extract_post_transcript_glossary_candidates(
                clips_out,
                glossary_terms,
            )
        ),
        "work_dir": str(work),
        "analysis_json": str(assets.analysis_json),
        "clips_path": str(work / "clips.json"),
        "duration_sec": info.duration_sec,
        "clip_count": len(clips_out),
        "speech_clip_count": speech_count,
        "non_speech_clip_count": len(clips_out) - speech_count,
        "model_size": transcription.model_size,
        "model_used": transcription.model_size,
        "device": transcription.device_used,
        "device_used": transcription.device_used,
        "device_requested": transcription.device_requested,
        "cuda_fallback_reason": transcription.cuda_fallback_reason,
        "compute_type": transcription.compute_type,
        "language": transcription.language,
        "asr_backend": asr_backend,
        "min_silence_ms": min_silence_ms,
        "silence_threshold_db": silence_threshold_db,
        "non_speech_min_sec": non_speech_min_sec,
        "non_speech_min_db": non_speech_min_db,
        "vad_threshold": vad_threshold,
        "editorial_counts": editorial_counts,
        "hotwords_used": hotwords_used,
        "initial_prompt": resolved_prompt,
        "initial_prompt_used": resolved_prompt,
        "prompt_sha256": prompt_sha256,
        "norm_version": NORM_VERSION,
        "input_lufs": assets.input_lufs,
        "applied_gain_db": assets.applied_gain_db,
        "output_lufs": assets.output_lufs,
    }


def _reuse_or_status_impl(
    video_path: str,
    output_dir: str = "",
    channel_profile: str = "",
    aggressiveness: str = "",
    cut_mode: str = "",
) -> dict[str, object]:
    """Report shared-cache status; optionally clone a verified base."""
    video = Path(video_path).expanduser().resolve()
    if not video.is_file():
        raise FileNotFoundError(f"video not found: {video}")
    fingerprint = compute_video_fingerprint(video)
    cache_dir = resolve_video_cache_dir(video)
    if is_shared_cache_disabled():
        return {
            "ok": False,
            "hit": False,
            "reason": "shared_cache_disabled",
            "cache_dir": str(cache_dir),
            "video_fingerprint": fingerprint,
            "bases": [],
        }
    index = read_video_cache_index(cache_dir)
    bases = index.get("bases") if isinstance(index, dict) else []
    if not isinstance(bases, list):
        bases = []
    def _entry_matches(entry: object) -> bool:
        if not isinstance(entry, dict):
            return False
        if entry.get("video_fingerprint") != fingerprint:
            return False
        if aggressiveness and entry.get("aggressiveness") != aggressiveness:
            return False
        if cut_mode and entry.get("cut_mode") != cut_mode:
            return False
        return entry.get("verify_passed") is True

    hit = any(_entry_matches(entry) for entry in bases)
    available_bases = [
        {
            "aggressiveness": str(entry.get("aggressiveness") or ""),
            "cut_mode": str(entry.get("cut_mode") or ""),
            "verify_passed": entry.get("verify_passed") is True,
        }
        for entry in bases
        if isinstance(entry, dict)
        and entry.get("video_fingerprint") == fingerprint
    ]
    payload: dict[str, object] = {
        "ok": True,
        "video_fingerprint": fingerprint,
        "cache_dir": str(cache_dir),
        "bases": bases,
        "available_bases": available_bases,
        "hit": hit,
    }
    if output_dir:
        cloned = clone_cached_base_job(
            video,
            Path(output_dir),
            channel_profile=channel_profile or "default",
            aggressiveness=aggressiveness or None,
            cut_mode=cut_mode or None,
        )
        payload["clone"] = cloned
        payload["hit"] = bool(cloned.get("hit"))
        payload["job_state_path"] = str(
            cloned.get("job_state_path") or ""
        )
    return payload


def _compact_clip_words(clip: dict[str, object]) -> list[dict[str, object]]:
    words = clip.get("words", [])
    if not isinstance(words, list):
        return []
    compact: list[dict[str, object]] = []
    for index, word in enumerate(words):
        if not isinstance(word, dict):
            continue
        compact.append(
            {
                "index": word.get("index", index),
                "word": word.get("text", ""),
                "start_sec": int(word.get("start_sample", 0)) / SAMPLE_RATE,
                "end_sec": int(word.get("end_sample", 0)) / SAMPLE_RATE,
            }
        )
    return compact


_NUMBERED_WORD_FLAGS = frozenset(
    {"INTERNAL_RESTART", "INTERNAL_STUTTER", "RETAKE_CANDIDATE"}
)
_NUMBERED_WORDS_MAX = 80


def _numbered_words(clip: dict[str, object]) -> str:
    words = clip.get("words", [])
    if not isinstance(words, list):
        return ""
    parts: list[str] = []
    for position, word in enumerate(words):
        if not isinstance(word, dict):
            continue
        text = str(word.get("text", "")).strip()
        if not text:
            continue
        index = word.get("index", position)
        if isinstance(index, bool) or not isinstance(index, int):
            index = position
        parts.append(f"{index}:{text}")
        if len(parts) >= _NUMBERED_WORDS_MAX:
            break
    return " ".join(parts)


def _transcript_impl(
    work_dir: str,
    offset: int,
    limit: int,
    include_words: bool = False,
    overlap: int | None = None,
    only_flagged: bool = False,
) -> dict[str, object]:
    if offset < 0:
        raise ValueError("offset must be >= 0")
    if not 1 <= limit <= 1000:
        raise ValueError("limit must be in 1..1000")
    if overlap is None:
        overlap = min(5, max(0, limit - 1))
    if overlap < 0 or overlap >= limit:
        raise ValueError("overlap must be >= 0 and < limit")
    work = Path(work_dir).resolve()
    transcript = _load_transcript(work)
    clips_payload = transcript.get("clips")
    if isinstance(clips_payload, list):
        total = len(clips_payload)
        if only_flagged:
            source_clips = [
                clip
                for clip in clips_payload
                if isinstance(clip, dict)
                and isinstance(clip.get("flags"), list)
                and bool(clip.get("flags"))
            ]
        else:
            source_clips = list(clips_payload)
        page = source_clips[offset : offset + limit]
        next_offset = (
            max(offset + 1, offset + limit - overlap)
            if offset + limit < len(source_clips)
            else None
        )
        compact_clips: list[dict[str, object]] = []
        filler_count = 0
        for clip in page:
            if not isinstance(clip, dict):
                continue
            flags = clip.get("flags", [])
            if not isinstance(flags, list):
                flags = []
            if "FILLER" in flags:
                filler_count += 1
            start_sample = int(clip.get("start_sample", 0))
            end_sample = int(clip.get("end_sample", start_sample))
            words = clip.get("words", [])
            if not isinstance(words, list):
                words = []
            compact_clip: dict[str, object] = {
                "clip_id": clip.get("clip_id"),
                "kind": clip.get("kind", "speech"),
                "start_sec": round(start_sample / SAMPLE_RATE, 3),
                "end_sec": round(end_sample / SAMPLE_RATE, 3),
                "duration_sec": round(
                    (end_sample - start_sample) / SAMPLE_RATE, 3
                ),
                "text": clip.get("text", ""),
                "flags": flags,
                "retake_group": clip.get("retake_group"),
                "word_count": len(words),
            }
            if include_words:
                compact_clip["words"] = _compact_clip_words(clip)
            elif words and (
                only_flagged
                or any(
                    flag in _NUMBERED_WORD_FLAGS for flag in flags
                )
            ):
                numbered = _numbered_words(clip)
                if numbered:
                    compact_clip["numbered_words"] = numbered
            compact_clips.append(compact_clip)
        next_step = None
        if filler_count:
            next_step = (
                f"Encontrados {filler_count} clipes [FILLER]. Por padrao "
                "MANTENHA-OS; pergunte antes de descartar."
            )
        page_ids = [
            int(item["clip_id"])
            for item in compact_clips
            if isinstance(item.get("clip_id"), int)
            and not isinstance(item.get("clip_id"), bool)
        ]
        if only_flagged:
            # Filtered review reads must never advance the
            # require_full_read gate: report current progress
            # without recording anything.
            _all_ids = _clip_ids_from_transcript(transcript)
            _state = _read_state(work)
            _sha = _transcript_sha256(work)
            if (
                _state is None
                or _state.get("analysis_sha256") != _sha
                or _state.get("total_clips") != len(_all_ids)
            ):
                _read_ids: set[int] = set()
            else:
                _read_ids = _state_read_ids(_state) & _all_ids
            read_progress = {
                "read": len(_read_ids),
                "total": len(_all_ids),
                "complete": _read_ids == _all_ids
                and next_offset is None
                and not only_flagged,
            }
            if _read_ids == _all_ids and _all_ids:
                read_progress["complete"] = True
        else:
            read_progress = _record_read_state(
                work, transcript, page_ids, next_offset
            )
        payload: dict[str, object] = {
            "ok": True,
            "time_unit": "seconds",
            "sample_rate": SAMPLE_RATE,
            "clips": compact_clips,
            "total": total,
            "offset": offset,
            "limit": limit,
            "next_offset": next_offset,
            "filler_count": filler_count,
            "read_progress": read_progress,
            "next_step": next_step,
        }
        if only_flagged:
            payload["filtered_only_flagged"] = True
            payload["total_flagged"] = len(source_clips)
        if offset == 0:
            payload["editorial_counts"] = transcript.get(
                "editorial_counts", {}
            )
            payload["hotwords_used"] = transcript.get("hotwords_used")
        return payload

    raise planner.PlannerError(
        "transcript.json v3.3 requires clips; "
        "rerun cut_analyze with force=True"
    )


def _validate_trim_word_proofs(trims: Sequence[ClipTrim]) -> None:
    for trim in trims:
        if (
            trim.trim_start_at_word_index is not None
            and not trim.expected_start_word
        ):
            raise ValueError(
                "trim_clips require expected_start_word when "
                "trim_start_at_word_index is set; read "
                "cut_transcript(include_words=True) before trimming"
            )
        if (
            trim.trim_end_before_word_index is not None
            and not trim.expected_end_before_word
        ):
            raise ValueError(
                "trim_clips require expected_end_before_word when "
                "trim_end_before_word_index is set; read "
                "cut_transcript(include_words=True) before trimming"
            )
        for excision in trim.excise_ranges:
            if not excision.expected_start_word:
                raise ValueError(
                    "trim_clips excise_ranges require "
                    "expected_start_word; read "
                    "cut_transcript(include_words=True) before trimming"
                )
            if not excision.expected_end_before_word:
                raise ValueError(
                    "trim_clips excise_ranges require "
                    "expected_end_before_word; read "
                    "cut_transcript(include_words=True) before trimming"
                )


def _split_verify_repetitions(
    plan: CutPlan,
) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    summary = plan.verify_summary
    if summary is None:
        return [], []
    confirmed_ids = set(plan.confirm_verify_clip_ids)
    pending: list[dict[str, object]] = []
    confirmed: list[dict[str, object]] = []
    for item in summary.heard_repetitions:
        if (
            item.get("autocorrection") is True
            and item.get("discard_range_suggestion")
        ):
            pending.append(item)
            continue
        clip_ids = item.get("clip_ids")
        if not isinstance(clip_ids, list):
            clip_ids = []
        if any(clip_id in confirmed_ids for clip_id in clip_ids):
            confirmed.append(item)
        else:
            pending.append(item)
    return pending, confirmed


def _unconfirmed_verify_repetitions(
    plan: CutPlan,
) -> list[dict[str, object]]:
    pending, _confirmed = _split_verify_repetitions(plan)
    return pending


def _verify_passed(plan: CutPlan) -> bool:
    summary = plan.verify_summary
    if (
        summary is None
        or summary.plan_signature != verify.compute_plan_signature(plan)
    ):
        return False
    if summary.dead_silences_count or summary.dead_silences:
        return False
    return not _unconfirmed_verify_repetitions(plan)


def _verify_gate_payload(plan: CutPlan) -> dict[str, object] | None:
    summary = plan.verify_summary
    if (
        summary is None
        or summary.plan_signature != verify.compute_plan_signature(plan)
    ):
        return {
            "ok": False,
            "error_code": "verify_not_run",
            "fix_hint": _FIX_HINTS["verify_not_run"],
        }
    pending_repetitions = _unconfirmed_verify_repetitions(plan)
    if summary.dead_silences_count or summary.dead_silences:
        pending_dead = list(summary.dead_silences)
    else:
        pending_dead = []
    if pending_dead or pending_repetitions:
        return {
            "ok": False,
            "error_code": "verify_issues_pending",
            "pending_dead_silences": pending_dead,
            "pending_heard_repetitions": pending_repetitions,
            "fix_hint": _FIX_HINTS["verify_issues_pending"],
        }
    return None


def _sanitize_trim_dict(item: dict[str, object]) -> dict[str, object]:
    """Drop informative-only keys ClipTrim forbids (extra="forbid")."""
    cleaned = dict(item)
    cleaned.pop("prefer_trim_tail", None)
    return cleaned


def _plan_impl_core(
    work_dir: str,
    aggressiveness: Aggressiveness,
    cut_mode: CutMode,
    cut_offset_ms: int,
    handle_check: bool,
    max_pause_ms: int | None,
    min_silence_ms: int | None,
    pad_before_ms: int | None,
    pad_after_ms: int | None,
    auto_drop_hallucinations: bool,
    auto_drop_retakes: bool,
    dry_run: bool,
    discard_ranges: list[dict[str, object]] | None = None,
    discard_clip_ids: list[int] | None = None,
    confirm_keep_clip_ids: list[int] | None = None,
    update_mode: Literal["replace", "merge"] = "replace",
    add_discard_clip_ids: list[int] | None = None,
    remove_discard_clip_ids: list[int] | None = None,
    add_confirm_keep_clip_ids: list[int] | None = None,
    require_full_read: bool = False,
    trim_clips: list[dict[str, object]] | None = None,
    add_trim_clips: list[dict[str, object]] | None = None,
    remove_trim_clip_ids: list[int] | None = None,
    confirm_drop_clip_ids: list[int] | None = None,
    add_confirm_drop_clip_ids: list[int] | None = None,
    confirm_verify_clip_ids: list[int] | None = None,
    add_confirm_verify_clip_ids: list[int] | None = None,
    inspect_long_gaps: bool = True,
    require_trim_words: bool = False,
    verify_audio: bool = False,
    verify_model_factory: Callable[..., object] | None = None,
    align_scope: Literal["trimmed", "all_kept"] = "trimmed",
    auto_apply_safe_actions: bool = False,
    force_verify: bool = False,
) -> dict[str, object]:
    if update_mode == "merge" and confirm_verify_clip_ids:
        # Merge mode unions confirmations: treat the non-add fields
        # as additions instead of rejecting them (discard/trim/drop
        # still require the add_* params in merge mode).
        add_confirm_verify_clip_ids = [
            *(add_confirm_verify_clip_ids or []),
            *confirm_verify_clip_ids,
        ]
        confirm_verify_clip_ids = None
    if update_mode == "merge" and confirm_keep_clip_ids:
        add_confirm_keep_clip_ids = [
            *(add_confirm_keep_clip_ids or []),
            *confirm_keep_clip_ids,
        ]
        confirm_keep_clip_ids = None
    if update_mode == "merge" and any(
        [
            discard_clip_ids,
            trim_clips,
            confirm_drop_clip_ids,
        ]
    ):
        raise ValueError(
            "merge_mode_requires_add_params: use add_trim_clips/"
            "add_discard_clip_ids/add_confirm_* with "
            "update_mode='merge' or switch to update_mode='replace'."
        )
    work = Path(work_dir).resolve()
    _previous_trim_ids: set[int] = set()
    _previous_plan_for_guard: CutPlan | None = None
    if update_mode == "replace":
        _previous_plan_path = work / "cut_plan.json"
        if _previous_plan_path.is_file():
            try:
                _previous_plan = CutPlan.model_validate_json(
                    _previous_plan_path.read_text(
                        encoding="utf-8-sig"
                    )
                )
                _previous_plan_for_guard = _previous_plan
                _previous_trim_ids = {
                    trim.clip_id
                    for trim in _previous_plan.applied_trims
                }
            except (OSError, ValueError):
                _previous_trim_ids = set()
                _previous_plan_for_guard = None
    verify_progress: TaskProgress | None = (
        TaskProgress(work, "verify", 2) if verify_audio else None
    )
    if verify_progress is not None:
        verify_progress.update(0, "verify")
    if require_full_read and not dry_run:
        blocked = _incomplete_read_payload(work)
        if blocked is not None:
            return blocked
    ranges = (
        None
        if discard_ranges is None
        else [DiscardRange.model_validate(item) for item in discard_ranges]
    )
    trim_models = (
        None
        if trim_clips is None
        else [
            ClipTrim.model_validate(_sanitize_trim_dict(item))
            for item in trim_clips
        ]
    )
    add_trim_models = [
        ClipTrim.model_validate(_sanitize_trim_dict(item))
        for item in (add_trim_clips or [])
    ]
    if require_trim_words:
        _validate_trim_word_proofs(
            [*(trim_models or []), *add_trim_models]
        )
    plan = planner.build_cut_plan(
        work,
        discard_ranges=ranges,
        aggressiveness=aggressiveness,
        cut_mode=cut_mode,
        cut_offset_ms=cut_offset_ms,
        handle_check=handle_check,
        max_pause_ms=max_pause_ms,
        min_silence_ms=min_silence_ms,
        pad_before_ms=pad_before_ms,
        pad_after_ms=pad_after_ms,
        auto_drop_hallucinations=auto_drop_hallucinations,
        auto_drop_retakes=auto_drop_retakes,
        discard_clip_ids=discard_clip_ids,
        confirm_keep_clip_ids=confirm_keep_clip_ids,
        update_mode=update_mode,
        add_discard_clip_ids=add_discard_clip_ids or [],
        remove_discard_clip_ids=remove_discard_clip_ids or [],
        add_confirm_keep_clip_ids=add_confirm_keep_clip_ids or [],
        confirm_drop_clip_ids=confirm_drop_clip_ids,
        add_confirm_drop_clip_ids=add_confirm_drop_clip_ids or [],
        confirm_verify_clip_ids=confirm_verify_clip_ids,
        add_confirm_verify_clip_ids=add_confirm_verify_clip_ids or [],
        inspect_long_gaps=inspect_long_gaps,
        dry_run=dry_run,
        trim_clips=trim_models,
        add_trim_clips=add_trim_models,
        remove_trim_clip_ids=remove_trim_clip_ids or [],
        verify_audio=verify_audio,
        verify_model_factory=verify_model_factory,
        align_scope=align_scope,
        auto_apply_safe_actions=auto_apply_safe_actions,
        force_verify=force_verify,
    )
    if verify_progress is not None and not dry_run:
        verify_progress.done("ok")
    auto_apply_replaced_saved_plan = False
    auto_apply_replaced_fix_hint = ""
    if (
        auto_apply_safe_actions
        and update_mode == "replace"
        and (bool(discard_clip_ids) or bool(trim_clips))
        and _previous_plan_for_guard is not None
        and (
            _previous_plan_for_guard.applied_trims
            or _previous_plan_for_guard.dropped_clip_ids
        )
    ):
        previous_trims = [
            trim.model_dump(mode="json")
            for trim in _previous_plan_for_guard.applied_trims
        ]
        current_trims = [
            trim.model_dump(mode="json") for trim in plan.applied_trims
        ]
        previous_drops = sorted(
            _previous_plan_for_guard.dropped_clip_ids
        )
        current_drops = sorted(plan.dropped_clip_ids)
        if previous_trims != current_trims or previous_drops != current_drops:
            auto_apply_replaced_saved_plan = True
            auto_apply_replaced_fix_hint = _FIX_HINTS[
                "auto_apply_replaced_saved_plan"
            ]
    next_steps: list[str] = []
    if not plan.repetition_gate_passed:
        next_steps.append(
            "Revise residual_repetitions e rode cut_plan novamente "
            "descartando os IDs repetidos, ajustando confirm_keep_clip_ids "
            "ou trim_clips antes do cut_export."
        )
    if plan.review_flags:
        next_steps.append(
            "Leia dropped_clips_diff.md e review_flags antes do export."
        )
    if plan.destructive_drop_warnings:
        next_steps.append(
            "Confirme os clipes únicos em confirm_drop_clip_ids ou "
            "restaure-os com remove_discard_clip_ids antes do cut_export."
        )
    if plan.broken_continuity_warnings:
        next_steps.append(
            "Leia ## Continuidade Suspeita no review_script.md."
        )
    if plan.destructive_drop_warnings:
        status = "needs_confirmation"
    elif plan.repetition_gate_passed and next_steps:
        status = "needs_review"
    elif plan.repetition_gate_passed:
        status = "ok"
    else:
        status = "needs_cleanup"
    pending_heard, confirmed_heard = _split_verify_repetitions(plan)
    verify_passed = _verify_passed(plan)
    blocking_reasons: list[str] = []
    if plan.aligner_error:
        blocking_reasons.append("aligner_error")
    if not plan.repetition_gate_passed:
        blocking_reasons.append("repetition_gate_failed")
    if plan.destructive_drop_warnings:
        blocking_reasons.append("destructive_drop_unconfirmed")
    if plan.verify_summary is not None and not verify_passed:
        blocking_reasons.append("verify_not_passed")
    status = planner.planner_gates.resolve_plan_status(
        status,
        export_blocked=bool(blocking_reasons),
        verify_passed=verify_passed,
        residual_repetitions=len(plan.residual_repetitions),
        destructive_drop_warnings=len(plan.destructive_drop_warnings),
    )
    advisory_warnings: list[str] = []
    if auto_apply_replaced_saved_plan:
        advisory_warnings.append("auto_apply_replaced_saved_plan")
        next_steps.append(auto_apply_replaced_fix_hint)
    if plan.broken_continuity_warnings:
        advisory_warnings.append("broken_continuity_warnings")
    if plan.review_flags:
        advisory_warnings.append("review_flags")
    if plan.risky_cuts:
        advisory_warnings.append("risky_cuts")
    unchecked_gaps_count = sum(
        1
        for gap in plan.long_silent_gaps
        if gap.visual_kind == "unchecked"
    )
    if unchecked_gaps_count:
        advisory_warnings.append("unchecked_long_silent_gaps")
    replace_dropped_previous_trims: list[int] = []
    replace_dropped_previous_trims_fix_hint = ""
    if update_mode == "replace" and _previous_trim_ids:
        replace_dropped_previous_trims = sorted(
            _previous_trim_ids
            - {trim.clip_id for trim in plan.applied_trims}
        )
        if replace_dropped_previous_trims:
            advisory_warnings.append(
                "replace_dropped_previous_trims"
            )
            replace_dropped_previous_trims_fix_hint = _FIX_HINTS[
                "replace_dropped_previous_trims"
            ]
            next_steps.append(
                replace_dropped_previous_trims_fix_hint
            )
    report_paths: dict[str, object] = {
        "plan_path": None if dry_run else str(work / "cut_plan.json"),
        "audit_path": None if dry_run else str(work / "cut_audit.md"),
        "review_script_path": (
            None if dry_run else str(work / "review_script.md")
        ),
        "csv_path": None if dry_run else str(work / "cut_plan.csv"),
        "dropped_clips_diff_path": (
            None if dry_run else str(work / "dropped_clips_diff.md")
        ),
        "edited_transcript_path": (
            str((work / "edited_transcript.json").resolve())
            if (work / "edited_transcript.json").is_file()
            else None
        ),
    }
    payload: dict[str, object] = {
        "ok": True,
        "dry_run": dry_run,
        "profile_used": plan.aggressiveness,
        "verify_summary": (
            plan.verify_summary.model_dump(mode="json")
            if plan.verify_summary is not None
            else None
        ),
        "verify_passed": verify_passed,
        "plan_path": None if dry_run else str(work / "cut_plan.json"),
        "audit_path": None if dry_run else str(work / "cut_audit.md"),
        "review_script_path": (
            None if dry_run else str(work / "review_script.md")
        ),
        "csv_path": None if dry_run else str(work / "cut_plan.csv"),
        "edited_transcript_path": (
            str((work / "edited_transcript.json").resolve())
            if (work / "edited_transcript.json").is_file()
            else None
        ),
        "segment_count": len(plan.segments),
        "edited_duration_sec": plan.edited_duration_sec,
        "expected_frames": plan.segments[-1].timeline_out_frame,
        "cut_mode": plan.cut_mode,
        "aggressiveness": plan.aggressiveness,
        "stats": plan.stats.model_dump(),
        "repetition_gate_passed": plan.repetition_gate_passed,
        "gate_evaluated": plan.aligner_error is None,
        "residual_repetitions": [
            item.model_dump(mode="json") for item in plan.residual_repetitions
        ],
        "dropped_clip_ids": plan.dropped_clip_ids,
        "aligned_clip_ids": plan.aligned_clip_ids,
        "aligner_error": plan.aligner_error,
        "confirmed_keep_clip_ids": plan.confirmed_keep_clip_ids,
        "confirm_drop_clip_ids": plan.confirm_drop_clip_ids,
        "confirm_verify_clip_ids": plan.confirm_verify_clip_ids,
        "destructive_drop_warnings": [
            item.model_dump(mode="json")
            for item in plan.destructive_drop_warnings
        ],
        "broken_continuity_warnings": [
            item.model_dump(mode="json")
            for item in plan.broken_continuity_warnings
        ],
        "review_flags": [
            item.model_dump(mode="json") for item in plan.review_flags
        ],
        "dropped_clips_diff_path": (
            None
            if dry_run
            else str(work / "dropped_clips_diff.md")
        ),
        "risky_cuts_count": len(plan.risky_cuts),
        "risky_cuts": [
            item.model_dump(mode="json") for item in plan.risky_cuts
        ],
        "applied_trims": [
            item.model_dump(mode="json") for item in plan.applied_trims
        ],
        "auto_applied_actions": list(plan.auto_applied_actions),
        "replace_dropped_previous_trims": (
            replace_dropped_previous_trims
        ),
        "auto_apply_replaced_saved_plan": (
            auto_apply_replaced_saved_plan
        ),
        "reverted_trims": plan.reverted_trims,
        "long_silent_gaps": [
            item.model_dump(mode="json")
            for item in plan.long_silent_gaps
        ],
        "retake_issues_count": len(plan.residual_repetitions),
        "offset_status": plan.offset_status,
        "status": status,
        "next_step": " ".join(next_steps) if next_steps else None,
        "export_blocked": bool(blocking_reasons),
        "blocking_reasons": blocking_reasons,
        "advisory_warnings": advisory_warnings,
        "pending_heard_repetitions": pending_heard,
        "confirmed_heard_repetitions": confirmed_heard,
        "unchecked_gaps_count": unchecked_gaps_count,
        "report_paths": report_paths,
    }
    if auto_apply_replaced_fix_hint:
        payload["fix_hint"] = auto_apply_replaced_fix_hint
        payload[
            "auto_apply_replaced_saved_plan_fix_hint"
        ] = auto_apply_replaced_fix_hint
    if replace_dropped_previous_trims_fix_hint:
        payload[
            "replace_dropped_previous_trims_fix_hint"
        ] = replace_dropped_previous_trims_fix_hint
        if not auto_apply_replaced_fix_hint:
            payload["fix_hint"] = replace_dropped_previous_trims_fix_hint
    return payload


_PLAN_RAISE_FRAGMENTS = (
    "trim_clips require expected_start_word",
    "trim_clips require expected_end_before_word",
    "trim_clips excise_ranges require expected_start_word",
    "trim_clips excise_ranges require expected_end_before_word",
    "analysis_16k.wav required for verify_audio=True",
)


@wraps(_plan_impl_core)
def _plan_impl(
    *args: Any,
    **kwargs: Any,
) -> dict[str, object]:
    try:
        return _plan_impl_core(*args, **kwargs)
    except (planner.PlannerError, ValidationError, ValueError) as exc:
        message = str(exc)
        if any(
            fragment in message for fragment in _PLAN_RAISE_FRAGMENTS
        ):
            raise
        return _plan_error_payload(exc)


def _load_plan(work: Path) -> CutPlan:
    plan_path = work / "cut_plan.json"
    if not plan_path.is_file():
        raise FileNotFoundError(
            f"cut_plan.json not found in {work}; run cut_plan first"
        )
    return CutPlan.model_validate_json(
        plan_path.read_text(encoding="utf-8-sig")
    )


def _target_fps(
    plan: CutPlan,
    target: ExportTarget,
    preview_fps: int,
) -> float:
    if target == "preview":
        return float(preview_fps)
    return plan.media.fps_num / plan.media.fps_den


def _expected_target_frames(
    plan: CutPlan,
    target: ExportTarget,
    preview_fps: int,
) -> int:
    return sum(
        segment.timeline_out_frame - segment.timeline_in_frame
        for segment in plan.segments
    )


def _export_error_payload(target: str, exc: Exception) -> dict[str, object]:
    if isinstance(exc, MediaError):
        code = exc.code or "media_error"
    elif isinstance(exc, (ValueError, TypeError)):
        code = "validation_error"
    else:
        code = "internal_error"
    payload: dict[str, object] = {
        "target": target,
        "ok": False,
        "valid": False,
        "error_code": code,
        "error": f"{type(exc).__name__}: {exc}",
        "fix_hint": _FIX_HINTS.get(code, _FIX_HINTS["internal_error"]),
    }
    if isinstance(exc, MediaError):
        for key in ("stage", "command_preview", "stderr_tail", "exit_code"):
            value = getattr(exc, key, None)
            if value:
                payload[key] = value
    return payload


_PREFIX_OUTPUT_NAMES: dict[ExportTarget, str] = {
    "preview": "preview.mp4",
    "final": "final.mp4",
    "kdenlive": "kdenlive.kdenlive",
}
_DEFAULT_OUTPUT_SUFFIXES: dict[ExportTarget, str] = {
    "preview": "_preview.mp4",
    "final": "_final.mp4",
    "kdenlive": "_kdenlive.kdenlive",
}
_TARGET_EXTENSIONS: dict[ExportTarget, str] = {
    "preview": ".mp4",
    "final": ".mp4",
    "kdenlive": ".kdenlive",
}


def _resolve_output_name(
    target: ExportTarget,
    output_names: dict[str, str] | None,
    filename_prefix: str,
    stem: str,
) -> str:
    if filename_prefix:
        if (
            Path(filename_prefix).name != filename_prefix
            or "/" in filename_prefix
            or "\\" in filename_prefix
        ):
            raise ValueError("filename_prefix must be a simple file prefix")
    if output_names and target in output_names:
        name = output_names[target]
    elif filename_prefix:
        # A prefix replaces the video stem, preserving the v1.3+ override.
        name = f"{filename_prefix}{_PREFIX_OUTPUT_NAMES[target]}"
    else:
        name = f"{stem}{_DEFAULT_OUTPUT_SUFFIXES[target]}"
    candidate = Path(name)
    if (
        not name
        or candidate.is_absolute()
        or candidate.name != name
        or ".." in candidate.parts
        or "\\" in name
    ):
        raise ValueError(f"invalid output name for {target}: {name!r}")
    if output_names and target in output_names and filename_prefix:
        name = f"{filename_prefix}{name}"
    if not Path(name).suffix:
        name = f"{name}{_TARGET_EXTENSIONS[target]}"
    return name


def _resolve_output_path(
    output: Path,
    target: ExportTarget,
    output_names: dict[str, str] | None,
    filename_prefix: str,
    stem: str,
) -> Path:
    return output / _resolve_output_name(
        target, output_names, filename_prefix, stem
    )


def _bus_hide_v1(bus: dict[str, object], profile_name: str) -> bool:
    """hide_v1 from audio-only input or the resolved profile."""
    if bus.get("audio_only") is True:
        return True
    if profile_name:
        try:
            return bool(load_channel_profile(profile_name).hide_v1)
        except Exception:  # noqa: BLE001 - unknown profile: no hide
            return False
    return False


def _work_transcript_options(work: Path) -> tuple[str, list[str]]:
    manifest_path = work / "manifest.json"
    if not manifest_path.is_file():
        return "pt", []
    try:
        payload = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return "pt", []
    if not isinstance(payload, dict):
        return "pt", []
    language = str(payload.get("language") or "pt")
    raw_glossary = payload.get("glossary")
    glossary = (
        [str(item) for item in raw_glossary if str(item).strip()]
        if isinstance(raw_glossary, list)
        else []
    )
    return language, glossary


def _recompile_edited_transcript(
    work: Path,
    plan: CutPlan,
) -> EditedTranscript | None:
    work_transcript = work / "edited_transcript.json"
    clips = _load_work_clips(work)
    if clips:
        language, glossary = _work_transcript_options(work)
        transcript = planner_reports.build_edited_transcript(
            plan,
            clips,
            language=language,
            glossary=glossary,
        )
        write_json_atomic(work_transcript, transcript)
        return transcript
    if work_transcript.is_file():
        return read_json_model(work_transcript, EditedTranscript)
    return None


def _transcript_duration_drift_payload(
    plan: CutPlan,
    transcript: EditedTranscript | None,
) -> dict[str, object] | None:
    if transcript is None:
        return None
    plan_duration = float(plan.edited_duration_sec)
    transcript_duration = float(transcript.edited_duration_sec)
    if abs(plan_duration - transcript_duration) <= 0.5:
        return None
    return {
        "ok": False,
        "error_code": "transcript_duration_drift",
        "plan_edited_duration_sec": plan_duration,
        "transcript_edited_duration_sec": transcript_duration,
        "fix_hint": (
            "Recompile edited_transcript.json a partir do cut_plan.json "
            "efetivo antes de exportar."
        ),
    }


def _archive_review_patch_snapshot(
    work: Path,
    plan: CutPlan,
) -> tuple[CutPlan, str, str]:
    raw = str(getattr(plan, "review_patch_path", "") or "").strip()
    if not raw:
        return plan, "", ""
    archive_dir = (work / "review_patches").resolve()
    source = Path(raw).expanduser()
    if not source.is_absolute():
        source = work / source
    resolved_source = source.resolve() if source.is_file() else None
    if (
        resolved_source is not None
        and archive_dir in resolved_source.parents
        and resolved_source.name.endswith(".applied.json")
    ):
        digest = hashlib.sha256(resolved_source.read_bytes()).hexdigest()
        if getattr(plan, "review_patch_sha256", "") != digest:
            plan = plan.model_copy(
                update={
                    "review_patch_path": str(resolved_source),
                    "review_patch_sha256": digest,
                }
            )
            write_json_atomic(
                work / "cut_plan.json", plan.model_dump(mode="json")
            )
        return plan, str(resolved_source), digest
    if resolved_source is not None:
        data = resolved_source.read_bytes()
    else:
        data = json.dumps(
            {
                "source_patch_path": raw,
                "applied_discard_ranges": list(
                    getattr(plan, "applied_discard_ranges", []) or []
                ),
                "note": "source_patch_missing_snapshot",
            },
            ensure_ascii=False,
            indent=2,
        ).encode("utf-8")
    digest = hashlib.sha256(data).hexdigest()
    archive_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    target = (
        archive_dir / f"review_patch_{stamp}_{digest[:8]}.applied.json"
    )
    suffix = 2
    while target.exists():
        target = (
            archive_dir
            / f"review_patch_{stamp}_{digest[:8]}_{suffix}.applied.json"
        )
        suffix += 1
    temporary = archive_dir / f".{target.name}.{uuid4().hex}.tmp"
    try:
        temporary.write_bytes(data)
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)
    plan = plan.model_copy(
        update={
            "review_patch_path": str(target.resolve()),
            "review_patch_sha256": digest,
            "revision_origin": str(
                getattr(plan, "revision_origin", "") or "review_patch"
            ),
        }
    )
    write_json_atomic(work / "cut_plan.json", plan.model_dump(mode="json"))
    return plan, str(target.resolve()), digest


def _bridge_export_artifacts(
    work: Path,
    output: Path,
    plan: CutPlan,
    outputs: Sequence[dict[str, object]],
    *,
    channel_profile: str = "",
    text_corrections: dict[str, str] | None = None,
    filename_prefix: str = "",
) -> dict[str, str]:
    work_transcript = work / "edited_transcript.json"
    plan, _patch_path, _patch_sha = _archive_review_patch_snapshot(work, plan)
    result = {
        "edited_transcript_path": "",
        "base_timeline_path": "",
        "job_state_path": "",
        "source_transcript_path": "",
        "audio_envelope_path": "",
        "edited_script_path": "",
    }
    transcript = _recompile_edited_transcript(work, plan)
    if transcript is None:
        if not work_transcript.is_file():
            return result
    kdenlive = next(
        (
            item
            for item in outputs
            if item.get("target") == "kdenlive"
            and item.get("valid") is True
            and item.get("path")
        ),
        None,
    )
    if kdenlive is not None:
        _final_raw = str(kdenlive.get("final_path") or "")
        kdenlive_path = str(
            Path(_final_raw or str(kdenlive["path"])).resolve()
        )
    else:
        kdenlive_path = ""
    primary = next(
        (
            item
            for item in outputs
            if item.get("target") == "final"
            and item.get("valid") is True
            and item.get("path")
        ),
        None,
    )
    if primary is None:
        primary = next(
            (
                item
                for item in outputs
                if item.get("target") == "preview"
                and item.get("valid") is True
                and item.get("path")
            ),
            None,
        )
    primary_path = (
        Path(str(primary["path"])).resolve()
        if primary is not None
        else None
    )
    if filename_prefix:
        if primary_path is not None:
            artifact_stem = primary_path.stem
        elif kdenlive_path:
            artifact_stem = Path(kdenlive_path).stem
        else:
            artifact_stem = Path(plan.source_path).stem
    else:
        artifact_stem = Path(plan.source_path).stem

    layout = ensure_project_layout(output)
    base_timeline = nle.build_base_timeline(plan)
    work_base = work / "base_timeline.json"
    out_base = layout.state_dir / f"{artifact_stem}_base_timeline.json"
    write_json_atomic(work_base, base_timeline)
    write_json_atomic(out_base, base_timeline)

    if transcript is None:
        transcript = read_json_model(work_transcript, EditedTranscript)
    if text_corrections:
        from vf_core.transcript import sanitize_transcript_text

        transcript = sanitize_transcript_text(
            transcript, replacements=dict(text_corrections)
        )
    transcript = transcript.model_copy(
        update={
            "edited_video": (
                str(primary_path) if primary_path is not None else ""
            )
        }
    )
    write_json_atomic(work_transcript, transcript)
    out_transcript = (
        layout.state_dir / f"{artifact_stem}_edited_transcript.json"
    )
    write_json_atomic(out_transcript, transcript)
    out_script = layout.relatorios_dir / f"{artifact_stem}_edited_script.txt"
    write_text_atomic(
        out_script, render_compact_script(transcript) + "\n"
    )
    write_text_atomic(
        work / "edited_script.txt",
        render_compact_script(transcript) + "\n",
    )

    bus = _bridge_bus_artifacts(
        work, output, plan, artifact_stem, layout=layout
    )
    effective_profile = channel_profile or bus["channel_profile"]
    aligned_words_path = work / "aligned_words.json"
    job = JobState(
        job_id=work.name or "job",
        project_dir=str(output.resolve()),
        source_video=str(Path(plan.source_path).resolve()),
        base_video=str(primary_path) if primary_path is not None else "",
        base_timeline_path=str(out_base.resolve()),
        edited_transcript_path=str(out_transcript.resolve()),
        source_transcript_path=bus["source_transcript_path"],
        audio_envelope_path=bus["audio_envelope_path"],
        channel_profile=effective_profile,
        hide_v1=_bus_hide_v1(bus, effective_profile),
        text_corrections=dict(text_corrections or {}),
        glossary=bus["glossary"],
        cut_aligned_words_path=(
            str(aligned_words_path.resolve())
            if aligned_words_path.is_file()
            else ""
        ),
        kdenlive_path=kdenlive_path,
        layout_version=2,
        video_fingerprint=(
            compute_video_fingerprint(
                Path(plan.source_path).expanduser()
            )
            if Path(plan.source_path).is_file()
            else ""
        ),
        completed_stages=["cut"],
    )
    job_path = layout.state_dir / f"{artifact_stem}_job_state.json"
    write_json_atomic(job_path, job)
    write_json_atomic(work / "job_state.json", job)
    result["edited_transcript_path"] = str(out_transcript.resolve())
    result["base_timeline_path"] = str(out_base.resolve())
    result["job_state_path"] = str(job_path.resolve())
    result["source_transcript_path"] = bus["source_transcript_path"]
    result["audio_envelope_path"] = bus["audio_envelope_path"]
    result["edited_script_path"] = str(out_script.resolve())
    return result


def _load_work_clips(work: Path) -> list[AtomicClip]:
    transcript_path = work / "transcript.json"
    if not transcript_path.is_file():
        return []
    try:
        payload = json.loads(
            transcript_path.read_text(encoding="utf-8-sig")
        )
    except (OSError, ValueError):
        return []
    raw_clips = payload.get("clips") if isinstance(payload, dict) else None
    if not isinstance(raw_clips, list):
        return []
    clips: list[AtomicClip] = []
    for item in raw_clips:
        if isinstance(item, dict):
            try:
                clips.append(AtomicClip.model_validate(item))
            except Exception:  # noqa: BLE001 - skip malformed clip
                continue
    return clips


def _bridge_bus_artifacts(
    work: Path,
    output: Path,
    plan: CutPlan,
    artifact_stem: str,
    *,
    layout: Any = None,
) -> dict[str, object]:
    """Write source transcript + edited audio envelope artifacts."""
    bus: dict[str, object] = {
        "source_transcript_path": "",
        "audio_envelope_path": "",
        "channel_profile": "",
        "glossary": [],
    }
    manifest_path = work / "manifest.json"
    if manifest_path.is_file():
        try:
            manifest = json.loads(
                manifest_path.read_text(encoding="utf-8-sig")
            )
        except (OSError, ValueError):
            manifest = {}
        if isinstance(manifest, dict):
            if isinstance(manifest.get("channel_profile"), str):
                bus["channel_profile"] = manifest["channel_profile"]
            if manifest.get("audio_only") is True:
                bus["audio_only"] = True
            raw_glossary = manifest.get("glossary")
            if isinstance(raw_glossary, list):
                bus["glossary"] = [
                    str(item)
                    for item in raw_glossary
                    if isinstance(item, str) and item
                ]
    _state_dir = layout.state_dir if layout is not None else output
    clips = _load_work_clips(work)
    if clips:
        source_transcript = planner_reports.build_source_transcript(
            plan, clips
        )
        out_source = (
            _state_dir / f"{artifact_stem}_source_transcript.json"
        )
        write_json_atomic(out_source, source_transcript)
        write_json_atomic(
            work / "source_transcript.json", source_transcript
        )
        bus["source_transcript_path"] = str(out_source.resolve())
    rms_path = work / "rms_10ms.npy"
    if rms_path.is_file():
        try:
            rms = np.load(rms_path, allow_pickle=False)
        except Exception:  # noqa: BLE001 - missing/corrupt rms is optional
            rms = None
        if rms is not None and len(rms) > 0:
            envelope = planner_reports.build_edited_audio_envelope(
                plan, rms
            )
            out_envelope = (
                _state_dir / f"{artifact_stem}_audio_envelope.json"
            )
            write_json_atomic(out_envelope, envelope)
            write_json_atomic(
                work / "edited_audio_envelope.json", envelope
            )
            bus["audio_envelope_path"] = str(out_envelope.resolve())
    return bus


def _locate_phrase_impl(
    work_dir: str,
    query: str,
    *,
    near_sec: float | None = None,
    max_matches: int = 5,
) -> dict[str, object]:
    """Locate a phrase in the pre-cut transcript with clip mapping."""
    work = Path(work_dir).resolve()
    clips = _load_work_clips(work)
    if not clips:
        return {"ok": True, "matches": [], "count": 0}
    from vf_core.contracts import (
        EditedSentence as _Sentence,
    )
    from vf_core.contracts import (
        EditedTranscript as _Transcript,
    )
    from vf_core.contracts import (
        EditedWord as _Word,
    )

    sentences: list[_Sentence] = []
    offsets: list[tuple[AtomicClip, int]] = []
    global_index = 0
    for clip in sorted(
        (c for c in clips if c.kind == "speech"),
        key=lambda item: item.start_sample,
    ):
        offsets.append((clip, global_index))
        words = [
            _Word(
                word=word.text,
                edited_start_sec=word.start_sample / SAMPLE_RATE,
                edited_end_sec=word.end_sample / SAMPLE_RATE,
                source_start_sec=word.start_sample / SAMPLE_RATE,
                source_end_sec=word.end_sample / SAMPLE_RATE,
                clip_id=str(clip.clip_id),
            )
            for word in clip.words
        ]
        global_index += len(words)
        sentences.append(
            _Sentence(
                id=len(sentences),
                clip_id=str(clip.clip_id),
                edited_start_sec=clip.start_sample / SAMPLE_RATE,
                edited_end_sec=clip.end_sample / SAMPLE_RATE,
                source_start_sec=clip.start_sample / SAMPLE_RATE,
                source_end_sec=clip.end_sample / SAMPLE_RATE,
                text=clip.text,
                words=words,
            )
        )
    media_payload: dict[str, object] = {}
    media_path = work / "media.json"
    if media_path.is_file():
        try:
            loaded = json.loads(
                media_path.read_text(encoding="utf-8-sig")
            )
            if isinstance(loaded, dict):
                media_payload = loaded
        except (OSError, ValueError):
            media_payload = {}
    transcript = _Transcript(
        source_video=str(media_payload.get("path") or "source"),
        fps_num=int(media_payload.get("fps_num") or 30),
        fps_den=int(media_payload.get("fps_den") or 1),
        width=int(media_payload.get("width") or 640),
        height=int(media_payload.get("height") or 360),
        edited_duration_sec=(
            sentences[-1].edited_end_sec if sentences else 0.0
        ),
        sentences=sentences,
    )
    matches = _core_locate_phrase(
        transcript,
        query,
        near_sec=near_sec,
        max_matches=max_matches,
    )
    payload_matches: list[dict[str, object]] = []
    for match in matches:
        clip = None
        base = 0
        for candidate, candidate_base in offsets:
            end_index = candidate_base + len(candidate.words)
            if candidate_base <= match.word_start_index < end_index:
                clip = candidate
                base = candidate_base
                break
        if clip is None:
            continue
        payload_matches.append(
            {
                "clip_id": clip.clip_id,
                "word_start_index": match.word_start_index - base,
                "word_end_index": match.word_end_index - base,
                "matched_text": match.matched_text,
                "source_start_sec": match.source_start_sec,
                "source_end_sec": match.source_end_sec,
                "sentence_id": match.sentence_id,
                "numbered_words": [
                    f"{index}: {word.text}"
                    for index, word in enumerate(clip.words)
                ],
            }
        )
    return {
        "ok": True,
        "matches": payload_matches,
        "count": len(payload_matches),
    }




def _publish_shared_base(
    work: Path,
    plan: CutPlan,
    bridge: dict[str, str],
    *,
    output: Path | None = None,
    text_corrections: dict[str, str] | None = None,
) -> dict[str, object]:
    """Publish a verified export as the shared ``base_export/``."""
    if not _shared_cache_enabled():
        return {"published": False, "reason": "shared_cache_disabled"}
    source = Path(plan.source_path).expanduser()
    if not source.is_file():
        return {"published": False, "reason": "source_missing"}
    verify_ok = _verify_passed(plan)
    block_reason = nle.shared_cache_publication_block_reason(
        plan,
        verify_ok=verify_ok,
    )
    if block_reason:
        return {
            "published": False,
            "shared_cache_published": False,
            "reason": block_reason,
            "warning": block_reason,
            "warnings": [block_reason],
        }
    try:
        cache_dir = resolve_video_cache_dir(source)
        base_export = cache_dir / "base_export"
        base_export.mkdir(parents=True, exist_ok=True)
        copies = {
            "base_timeline.json": bridge.get("base_timeline_path", ""),
            "edited_transcript.json": bridge.get(
                "edited_transcript_path", ""
            ),
        }
        for name in (
            "source_transcript.json",
            "edited_audio_envelope.json",
            "edited_script.txt",
            "aligned_words.json",
        ):
            copies[name] = str(work / name)
        scene_map_candidates = [work / "scene_map.json"]
        if output is not None:
            scene_map_candidates += [
                output / "_dados" / "state" / "scene_map.json",
                output / "scene_map.json",
            ]
        copies["scene_map.json"] = next(
            (
                str(candidate)
                for candidate in scene_map_candidates
                if candidate.is_file()
            ),
            str(work / "scene_map.json"),
        )
        for name, raw in copies.items():
            candidate = Path(str(raw)) if raw else None
            if candidate is not None and candidate.is_file():
                shutil.copy2(candidate, base_export / name)
        glossary: list[str] = []
        manifest_path = work / "manifest.json"
        if manifest_path.is_file():
            try:
                manifest_payload = json.loads(
                    manifest_path.read_text(encoding="utf-8-sig")
                )
                if isinstance(manifest_payload, dict):
                    raw_glossary = manifest_payload.get("glossary")
                    if isinstance(raw_glossary, list):
                        glossary = [str(term) for term in raw_glossary]
            except (OSError, ValueError, json.JSONDecodeError):
                glossary = []
        write_text_atomic(
            base_export / "base_meta.json",
            json.dumps(
                {
                    "text_corrections": dict(text_corrections or {}),
                    "glossary": glossary,
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
        )
        record_base_export(
            cache_dir,
            video_fingerprint=compute_video_fingerprint(source),
            aggressiveness=str(plan.aggressiveness),
            cut_mode=str(plan.cut_mode),
            verify_passed=bool(verify_ok),
            base_export_dir=base_export,
        )
        return {
            "published": True,
            "shared_cache_published": True,
            "cache_dir": str(cache_dir),
            "base_export": str(base_export),
            "verify_passed": bool(verify_ok),
        }
    except Exception as exc:  # noqa: BLE001 - reported in payload
        return {
            "published": False,
            "reason": f"{type(exc).__name__}: {exc}",
        }


def _export_impl(
    work_dir: str,
    output_dir: str,
    targets: list[ExportTarget] | None,
    dry_run: bool = False,
    *,
    preview_height: int = 480,
    preview_fps: int = 30,
    preview_preset: str = "p1",
    preview_cq: int = 28,
    normalize_preview_audio: bool = False,
    cleanup_temp: bool = True,
    output_names: dict[str, str] | None = None,
    filename_prefix: str = "",
    auto_suffix_if_locked: bool = True,
    require_verify: bool = False,
    cleanup_analysis_wav: bool = False,
    progress_cb: ProgressCallback | None = None,
    channel_profile: str = "",
    text_corrections: dict[str, str] | None = None,
    intermediate: bool = False,
) -> dict[str, object]:
    """Export serializing concurrent exports per ``work_dir``."""
    with _work_dir_lock(Path(work_dir)):
        return _export_impl_locked(
            work_dir,
            output_dir,
            targets,
            dry_run,
            preview_height=preview_height,
            preview_fps=preview_fps,
            preview_preset=preview_preset,
            preview_cq=preview_cq,
            normalize_preview_audio=normalize_preview_audio,
            cleanup_temp=cleanup_temp,
            output_names=output_names,
            filename_prefix=filename_prefix,
            auto_suffix_if_locked=auto_suffix_if_locked,
            require_verify=require_verify,
            cleanup_analysis_wav=cleanup_analysis_wav,
            progress_cb=progress_cb,
            channel_profile=channel_profile,
            text_corrections=text_corrections,
            intermediate=intermediate,
        )


def _export_impl_locked(
    work_dir: str,
    output_dir: str,
    targets: list[ExportTarget] | None,
    dry_run: bool = False,
    *,
    preview_height: int = 480,
    preview_fps: int = 30,
    preview_preset: str = "p1",
    preview_cq: int = 28,
    normalize_preview_audio: bool = False,
    cleanup_temp: bool = True,
    output_names: dict[str, str] | None = None,
    filename_prefix: str = "",
    auto_suffix_if_locked: bool = True,
    require_verify: bool = False,
    cleanup_analysis_wav: bool = False,
    progress_cb: ProgressCallback | None = None,
    channel_profile: str = "",
    text_corrections: dict[str, str] | None = None,
    intermediate: bool = False,
) -> dict[str, object]:
    _export_started = time.perf_counter()
    work = Path(work_dir).resolve()
    selected = list(dict.fromkeys(targets or DEFAULT_EXPORT_TARGETS))
    unsupported = [
        str(target) for target in selected if target not in EXPORT_TARGETS
    ]
    if unsupported:
        return {
            "ok": False,
            "error_code": "unsupported_export_target",
            "unsupported_targets": unsupported,
            "supported_targets": list(EXPORT_TARGETS),
            "fix_hint": _FIX_HINTS["unsupported_export_target"],
        }
    plan = _load_plan(work)
    stem = Path(plan.source_path).stem
    if not plan.repetition_gate_passed:
        return {
            "ok": False,
            "error_code": "repetition_gate_blocked",
            "residual_repetitions": [
                item.model_dump(mode="json")
                for item in plan.residual_repetitions
            ],
            "fix_hint": "Resolva as repeticoes residuais com cut_plan "
            "(discard_clip_ids ou trim_clips) antes de exportar.",
        }
    if plan.destructive_drop_warnings:
        return {
            "ok": False,
            "error_code": "destructive_drop_unconfirmed",
            "destructive_drop_warnings": [
                item.model_dump(mode="json")
                for item in plan.destructive_drop_warnings
            ],
            "fix_hint": _FIX_HINTS["destructive_drop_unconfirmed"],
        }
    if require_verify and not dry_run:
        verify_gate = _verify_gate_payload(plan)
        if verify_gate is not None:
            return verify_gate
    if not 1 <= preview_fps <= 120:
        raise ValueError("preview_fps must be in 1..120")
    if dry_run:
        outputs: list[dict[str, object]] = []
        for target in selected:
            if target in ("preview", "final"):
                outputs.append(
                    {
                        "target": target,
                        "expected_duration_sec": plan.edited_duration_sec,
                        "expected_frames": _expected_target_frames(
                            plan, target, preview_fps
                        ),
                    }
                )
            else:
                outputs.append(
                    {
                        "target": target,
                        "expected_clips": len(plan.segments),
                    }
                )
        return {
            "ok": True,
            "dry_run": True,
            "outputs": outputs,
            "confirm_verify_clip_ids": plan.confirm_verify_clip_ids,
            "confirmed_keep_clip_ids": plan.confirmed_keep_clip_ids,
            "kdenlive_stage_path": "",
            "kdenlive_final_path": "",
        }

    recompiled = _recompile_edited_transcript(work, plan)
    drift_error = _transcript_duration_drift_payload(plan, recompiled)
    if drift_error is not None:
        return drift_error
    plan, _patch_path, _patch_sha = _archive_review_patch_snapshot(work, plan)

    output = Path(output_dir).resolve() if output_dir else work / "exports"
    output.mkdir(parents=True, exist_ok=True)
    outputs: list[dict[str, object]] = []

    def emit(stage: str, current: int, total: int) -> None:
        _write_progress(work, stage, current, total)
        if progress_cb is not None:
            progress_cb(stage, current, total)

    kdenlive_project_path: Path | None = None

    def _kdenlive_default_naming() -> bool:
        return not filename_prefix and not (
            output_names and "kdenlive" in output_names
        )

    def ensure_kdenlive_project() -> Path:
        nonlocal kdenlive_project_path
        if kdenlive_project_path is not None:
            return kdenlive_project_path
        if "kdenlive" in selected:
            if _kdenlive_default_naming():
                project_path = canonical_final_kdenlive_path(
                    output, stem
                )
            else:
                project_path = _resolve_output_path(
                    output,
                    "kdenlive",
                    output_names,
                    filename_prefix,
                    stem,
                )
        else:
            project_path = work / "_render" / stem / f"{stem}.kdenlive"
            project_path.parent.mkdir(parents=True, exist_ok=True)
        nle.write_kdenlive(plan, project_path)
        kdenlive_project_path = project_path
        return project_path

    def render_via_melt(path: Path, mode: str) -> Any:
        if find_melt() is None:
            raise MediaError(
                "melt not found; install Kdenlive or set VF_MELT_PATH",
                code="melt_missing",
            )
        project_path = ensure_kdenlive_project()
        try:
            return render_kdenlive_mp4(
                project_path,
                path,
                mode=mode,  # type: ignore[arg-type]
                use_nvenc=True,
                auto_suffix_if_locked=auto_suffix_if_locked,
            )
        except CoreMediaError as exc:
            code = (
                "melt_missing" if exc.code == "melt_not_found" else exc.code
            )
            raise MediaError(
                str(exc),
                code=code,
                command_preview=getattr(exc, "command", ""),
                stderr_tail=getattr(exc, "stderr_tail", ""),
            ) from exc

    emit("export", 0, len(selected))

    for index, target in enumerate(selected, start=1):
        try:
            if target in ("preview", "final"):
                path = _resolve_output_path(
                    output,
                    target,
                    output_names,
                    filename_prefix,
                    stem,
                )
                emit(f"{target}:render", index, len(selected))
                melt_result = render_via_melt(path, target)
                actual_path = Path(str(melt_result.output_path))
                info = probe_media(actual_path)
                plan_fps = plan.media.fps_num / plan.media.fps_den
                expected_frames = _expected_target_frames(
                    plan, target, preview_fps
                )
                try:
                    integrated_lufs, true_peak = (
                        measure_loudness_details(actual_path)
                    )
                except Exception:  # noqa: BLE001 - loudness is advisory
                    integrated_lufs, true_peak = None, None
                checks = {
                    "duration": abs(
                        info.duration_sec - plan.edited_duration_sec
                    )
                    <= max(2.0 / plan_fps, 0.20),
                    "frames": abs(
                        int(melt_result.total_frames) - expected_frames
                    )
                    <= 2,
                    "av_sync": (
                        info.has_audio if plan.media.has_audio else True
                    ),
                    "resolution": info.width > 0 and info.height > 0,
                }
                outputs.append(
                    {
                        "target": target,
                        "path": str(actual_path),
                        "ok": all(checks.values()),
                        "valid": all(checks.values()),
                        "validation": checks,
                        "expected_frames": expected_frames,
                        "duration_sec": info.duration_sec,
                        "video_duration_sec": info.duration_sec,
                        "audio_duration_sec": info.duration_sec,
                        "nb_frames": int(melt_result.total_frames),
                        "width": info.width,
                        "height": info.height,
                        "dimensions": f"{info.width}x{info.height}",
                        "integrated_lufs": integrated_lufs,
                        "true_peak": true_peak,
                        "warning": melt_result.warning,
                        "codec": melt_result.codec,
                        "project_path": melt_result.project_path,
                    }
                )
                emit("export", index, len(selected))
                continue

            path = ensure_kdenlive_project()
            kind = "kdenlive"
            if _kdenlive_default_naming():
                stage_path = (
                    ensure_project_layout(output).intermediarios_dir
                    / "stages"
                    / f"{stem}_cut.kdenlive"
                )
            else:
                stage_path = output / "stages" / f"{stem}_cut.kdenlive"
            final_path = canonical_final_kdenlive_path(output, stem)
            stage_path.parent.mkdir(parents=True, exist_ok=True)
            if stage_path.resolve() != path.resolve():
                shutil.copyfile(path, stage_path)
            if final_path.resolve() != path.resolve():
                shutil.copyfile(path, final_path)

            validation = nle.validate_nle_file(
                path,
                kind,  # type: ignore[arg-type]
                expected_clips=len(plan.segments),
                expect_audio_offset=(
                    True if plan.stats.applied_offsets_count > 0 else None
                ),
            )
            validation_payload = asdict(validation)
            extra_output_fields: dict[str, object] = {}
            if stage_path is not None and final_path is not None:
                extra_output_fields = {
                    "stage_path": str(stage_path),
                    "final_path": str(final_path),
                }
            outputs.append(
                {
                    "target": target,
                    "path": str(path),
                    "ok": bool(validation_payload.get("ok")),
                    "valid": bool(validation_payload.get("ok")),
                    **extra_output_fields,
                    **validation_payload,
                }
            )
        except Exception as exc:
            outputs.append(_export_error_payload(target, exc))
        emit("export", index, len(selected))

    emit("export", len(selected), len(selected))
    bridge = _bridge_export_artifacts(
        work,
        output,
        plan,
        outputs,
        channel_profile=channel_profile,
        text_corrections=text_corrections or {},
        filename_prefix=filename_prefix,
    )
    kdenlive_output = next(
        (
            item
            for item in outputs
            if item.get("target") == "kdenlive"
        ),
        None,
    )
    if intermediate and kdenlive_output is not None:
        _stage_raw = str(kdenlive_output.get("stage_path") or "")
        _stage_path = Path(_stage_raw) if _stage_raw else None
        if _stage_path is not None and _stage_path.is_file():
            _layout = ensure_project_layout(output)
            _dest = _layout.intermediarios_dir / _stage_path.name
            shutil.move(str(_stage_path), str(_dest))
            kdenlive_output["stage_path"] = str(_dest)
    shared_cache = _publish_shared_base(
        work,
        plan,
        bridge,
        output=output,
        text_corrections=text_corrections or {},
    )
    try:
        record_stage_metric(
            output,
            "cut",
            time.perf_counter() - _export_started,
            {"targets": list(selected)},
        )
    except Exception as exc:  # noqa: BLE001 - reported in payload
        shared_cache = {
            **shared_cache,
            "metrics_error": f"{type(exc).__name__}: {exc}",
        }
    if cleanup_analysis_wav:
        (work / "analysis_16k.wav").unlink(missing_ok=True)
    return {
        "ok": all(bool(item.get("valid")) for item in outputs),
        "outputs": outputs,
        "confirm_verify_clip_ids": plan.confirm_verify_clip_ids,
        "confirmed_keep_clip_ids": plan.confirmed_keep_clip_ids,
        "kdenlive_stage_path": str(
            (kdenlive_output or {}).get("stage_path", "")
        ),
        "kdenlive_final_path": str(
            (kdenlive_output or {}).get("final_path", "")
        ),
        "shared_cache": shared_cache,
        **bridge,
    }


def _executable_version(executable: str) -> str:
    completed = run_ffmpeg_safe(
        [executable, "-version"],
        timeout=15,
        stage="version",
    )
    first_line = (completed.stdout or "").splitlines()
    return first_line[0] if first_line else ""


def _code_mtime() -> str:
    source_dir = Path(__file__).resolve().parent
    mtimes = [
        path.stat().st_mtime
        for path in source_dir.glob("*.py")
        if path.is_file()
    ]
    if not mtimes:
        return ""
    return datetime.fromtimestamp(max(mtimes), UTC).isoformat()


def _rms_db_from_audio(audio_16k: np.ndarray) -> np.ndarray:
    audio = np.asarray(audio_16k, dtype=np.float64)
    frame = 160
    usable = (audio.size // frame) * frame
    if usable == 0:
        return np.empty(0, dtype=np.float64)
    frames = audio[:usable].reshape(-1, frame)
    rms = np.sqrt(np.mean(frames * frames, axis=1))
    db = 20.0 * np.log10(np.maximum(rms, 1e-9))
    return np.maximum(db, -80.0)


def _health_vad_audio(
    ffmpeg: str,
    temp_dir: Path,
) -> tuple[np.ndarray, str]:
    audio_path = temp_dir / "health_vad.wav"
    try:
        run_ffmpeg_safe(
            [
                ffmpeg,
                "-f",
                "lavfi",
                "-i",
                "flite=text='teste de audio para validacao':voice=slt",
                "-ar",
                "16000",
                "-ac",
                "1",
                "-y",
                str(audio_path),
            ],
            timeout=15,
            stage="health_vad",
        )
        if audio_path.is_file() and audio_path.stat().st_size > 44:
            audio = load_wav_16k_float32(audio_path)
            if audio.size and float(np.max(np.abs(audio))) > 1e-6:
                return audio, "flite"
    except Exception:
        pass

    sample_rate = 16000
    duration = 1.5
    times = np.arange(int(sample_rate * duration)) / sample_rate
    carrier = (
        0.12 * np.sin(2.0 * np.pi * 440.0 * times)
        + 0.06 * np.sin(2.0 * np.pi * 880.0 * times)
    )
    envelope = 0.5 * (1.0 - np.cos(2.0 * np.pi * 4.0 * times))
    audio = (carrier * (0.2 + 0.8 * envelope)).astype(np.float32)
    return audio, "modulated_tone"


def _health_impl(
    work_dir: str = "",
    *,
    probe_aligner: bool = True,
) -> dict[str, object]:
    aligner_payload = aligner.aligner_status()
    aligner_probe: dict[str, object] | None = None
    if probe_aligner:
        aligner_probe = aligner.probe_aligner()
        aligner_payload["probe"] = aligner_probe
        aligner_payload["forward_ok"] = bool(aligner_probe.get("ok"))
    else:
        aligner_payload["probe"] = {
            "attempted": False,
            "ok": None,
            "reason": "disabled",
        }
    blocking_failures: list[str] = []
    if not aligner_payload.get("ok"):
        blocking_failures.append("aligner_unavailable")
    if probe_aligner and not (aligner_probe or {}).get("ok"):
        blocking_failures.append("aligner_probe_failed")
    result: dict[str, object] = {
        "ok": True,
        "python": platform.python_version(),
        "package_version": __version__,
        "code_mtime": _code_mtime(),
        "cuda": detect_cuda_available(),
        "aligner": aligner_payload,
        "blocking_failures": blocking_failures,
    }
    if blocking_failures:
        result["ok"] = False
        error_code = (
            "aligner_probe_failed"
            if "aligner_probe_failed" in blocking_failures
            else "aligner_unavailable"
        )
        result["error_code"] = error_code
        result["error"] = str(
            (aligner_probe or {}).get("error")
            or aligner_payload.get("reason")
            or error_code
        )
        result["fix_hint"] = _FIX_HINTS[error_code]
    temp_root: Path | None = None
    temporary_dir: Path | None = None
    try:
        if work_dir:
            work = Path(work_dir).resolve()
            work.mkdir(parents=True, exist_ok=True)
            probe_file = work / ".vf_cut_health.tmp"
            probe_file.write_text("ok", encoding="utf-8")
            probe_file.unlink(missing_ok=True)
            result["work_dir"] = str(work)
            result["work_dir_writable"] = True
            temp_root = work
            result["free_disk_mb"] = round(
                shutil.disk_usage(work).free / (1024 * 1024), 1
            )
        else:
            temp_root = Path(tempfile.mkdtemp(prefix="vf-cut-health-"))
            result["free_disk_mb"] = round(
                shutil.disk_usage(temp_root).free / (1024 * 1024), 1
            )

        ffmpeg = find_ffmpeg()
        result["ffmpeg"] = {
            "path": ffmpeg,
            "version": _executable_version(ffmpeg),
        }
        ffprobe = find_ffprobe()
        result["ffprobe"] = {
            "path": ffprobe,
            "version": _executable_version(ffprobe),
        }
        probe = probe_nvenc()
        result["nvenc"] = {
            "available": probe.available,
            "encoder": probe.encoder,
            "aq": probe.aq,
            "reason": probe.reason,
        }
        temporary_dir = Path(
            tempfile.mkdtemp(prefix="vf-cut-health-", dir=temp_root)
        )
        vad_status: dict[str, object] = {"ok": False}
        try:
            vad_audio, vad_source = _health_vad_audio(
                ffmpeg,
                temporary_dir,
            )
            rms = _rms_db_from_audio(vad_audio)
            started = time.perf_counter()
            vad_clips = detect_atomic_clips(
                vad_audio,
                rms,
                min_silence_ms=300,
            )
            inference_ms = (time.perf_counter() - started) * 1000.0
            active_frames = sum(
                max(0, clip.end_sample - clip.start_sample)
                // (SAMPLE_RATE // 100)
                for clip in vad_clips
            )
            vad_status = {
                "ok": True,
                "clip_count": len(vad_clips),
                "checked_non_empty": True,
                "inference_ms": round(inference_ms, 3),
                "active_frames": active_frames,
                "source": vad_source,
            }
        except Exception as exc:
            vad_status = {
                "ok": False,
                "checked_non_empty": False,
                "error": f"{type(exc).__name__}: {exc}",
            }
        result["vad"] = vad_status
        result["vad_ok"] = bool(vad_status["ok"])
        if not vad_status["ok"]:
            blocking_failures.append("vad_failed")
            result["ok"] = False
            if "error_code" not in result:
                result["error_code"] = "vad_failed"
                result["error"] = str(
                    vad_status.get("error") or "vad check failed"
                )
                result["fix_hint"] = _FIX_HINTS["vad_failed"]

        sample = temporary_dir / "health.mp4"
        started = time.perf_counter()
        run_ffmpeg_safe(
            [
                ffmpeg,
                "-f",
                "lavfi",
                "-i",
                "color=c=black:s=160x90:d=0.5",
                "-f",
                "lavfi",
                "-i",
                "anullsrc=r=48000:cl=stereo:d=0.5",
                "-shortest",
                "-c:v",
                "libx264",
                "-preset",
                "ultrafast",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-y",
                str(sample),
            ],
            timeout=15,
            stage="health_encode",
        )
        elapsed = time.perf_counter() - started
        if not sample.is_file() or sample.stat().st_size <= 0:
            raise MediaError(
                "synthetic encode produced no output",
                code="media_error",
                stage="health_encode",
            )
        result["ffmpeg_probe_ok"] = True
        result["synthetic_encode_sec"] = round(elapsed, 3)
        result["synthetic_encode_bytes"] = sample.stat().st_size
    except Exception as exc:
        result["ok"] = False
        result["ffmpeg_probe_ok"] = False
        blocking_failures.append("media_probe_failed")
        if isinstance(exc, MediaError):
            result["error_code"] = exc.code
            result["error"] = str(exc)
            result["stage"] = exc.stage
            if exc.stderr_tail:
                result["stderr_tail"] = exc.stderr_tail
            if exc.command_preview:
                result["command_preview"] = exc.command_preview
        else:
            result["error_code"] = "internal_error"
            result["error"] = f"{type(exc).__name__}: {exc}"
        result["fix_hint"] = _FIX_HINTS.get(
            str(result.get("error_code")),
            _FIX_HINTS["internal_error"],
        )
    finally:
        if temporary_dir is not None:
            shutil.rmtree(temporary_dir, ignore_errors=True)
        if temp_root is not None and not work_dir:
            shutil.rmtree(temp_root, ignore_errors=True)
    return result


def run_self_check() -> dict[str, object]:
    result: dict[str, object] = {
        "ok": True,
        "python": platform.python_version(),
        "package_version": __version__,
        "code_mtime": _code_mtime(),
        "cuda": detect_cuda_available(),
        "aligner": aligner.aligner_status(),
    }
    try:
        ffmpeg = find_ffmpeg()
        result["ffmpeg"] = {
            "path": ffmpeg,
            "version": _executable_version(ffmpeg),
        }
    except Exception as exc:
        result["ok"] = False
        result["ffmpeg"] = {"error": str(exc)}

    try:
        ffprobe = find_ffprobe()
        result["ffprobe"] = {
            "path": ffprobe,
            "version": _executable_version(ffprobe),
        }
    except Exception as exc:
        result["ok"] = False
        result["ffprobe"] = {"error": str(exc)}

    try:
        probe = probe_nvenc()
        result["nvenc"] = {
            "available": probe.available,
            "encoder": probe.encoder,
            "aq": probe.aq,
            "reason": probe.reason,
        }
    except Exception as exc:
        result["ok"] = False
        result["nvenc"] = {"error": str(exc)}

    return result


@mcp.tool
@tool_guard
async def cut_analyze(
    video_path: str,
    work_dir: str = "",
    language: str = "pt",
    model_size: str = "large-v3",
    force: bool = False,
    initial_prompt: str = "",
    glossary: list[str] | None = None,
    topic: str = "",
    asr_backend: AsrBackend = "faster_whisper",
    min_silence_ms: int = 220,
    silence_threshold_db: float | None = None,
    non_speech_min_sec: float = 1.2,
    non_speech_min_db: float = -24.0,
    vad_threshold: float = 0.30,
    sample_only: bool = False,
    channel_profile: str = "",
    ctx: Context | None = None,
) -> dict[str, object]:
    """Extract media, detect atomic clips and transcribe only speech."""
    return await _run_with_progress(
        ctx,
        _analyze_impl,
        video_path,
        work_dir,
        language,
        model_size,
        force,
        initial_prompt,
        glossary=glossary,
        topic=topic,
        asr_backend=asr_backend,
        min_silence_ms=min_silence_ms,
        silence_threshold_db=silence_threshold_db,
        non_speech_min_sec=non_speech_min_sec,
        non_speech_min_db=non_speech_min_db,
        vad_threshold=vad_threshold,
        sample_only=sample_only,
        channel_profile=channel_profile,
    )


@mcp.tool
@tool_guard
def cut_reuse_or_status(
    video_path: str,
    output_dir: str = "",
    channel_profile: str = "",
    aggressiveness: str = "",
    cut_mode: str = "",
) -> dict[str, object]:
    """Report the shared video cache; clone a verified base if asked.

    With ``output_dir`` set and a verified base cached, clones it
    into the clean ``_dados/`` layout without running Whisper,
    planning or verification again.
    """
    return _reuse_or_status_impl(
        video_path,
        output_dir=output_dir,
        channel_profile=channel_profile,
        aggressiveness=aggressiveness,
        cut_mode=cut_mode,
    )


@mcp.tool
@tool_guard
def cut_locate_phrase(
    work_dir: str,
    query: str,
    near_sec: float | None = None,
    max_matches: int = 5,
) -> dict[str, object]:
    """Locate a word/phrase in the pre-cut transcript.

    Returns exact ``clip_id``/word indices plus ``numbered_words``
    so trims can be built without paging the full transcript.
    """
    return _locate_phrase_impl(
        work_dir,
        query,
        near_sec=near_sec,
        max_matches=max_matches,
    )


@mcp.tool
@tool_guard
def cut_transcript(
    work_dir: str,
    offset: int = 0,
    limit: int = 40,
    include_words: bool = False,
    overlap: int = 5,
    only_flagged: bool = False,
) -> dict[str, object]:
    """Return a compact transcript with 40-clip pages by default.

    With ``only_flagged=True`` only clips with flags are returned
    (with ``numbered_words``) and the read state is never touched,
    so ``require_full_read`` in ``cut_plan`` is unaffected.
    """
    effective_overlap = min(overlap, max(0, limit - 1))
    return _transcript_impl(
        work_dir,
        offset,
        limit,
        include_words,
        effective_overlap,
        only_flagged=only_flagged,
    )


@mcp.tool
@tool_guard
def cut_plan(
    work_dir: str,
    discard_ranges: list[dict[str, object]] | None = None,
    aggressiveness: Aggressiveness = "tight",
    cut_mode: CutMode = "hard",
    cut_offset_ms: int = 120,
    handle_check: bool = True,
    max_pause_ms: int | None = None,
    min_silence_ms: int | None = None,
    pad_before_ms: int | None = None,
    pad_after_ms: int | None = None,
    auto_drop_hallucinations: bool = True,
    auto_drop_retakes: bool = False,
    dry_run: bool = False,
    discard_clip_ids: list[int] | None = None,
    confirm_keep_clip_ids: list[int] | None = None,
    update_mode: Literal["replace", "merge"] = "replace",
    add_discard_clip_ids: list[int] | None = None,
    remove_discard_clip_ids: list[int] | None = None,
    add_confirm_keep_clip_ids: list[int] | None = None,
    require_full_read: bool = True,
    trim_clips: list[dict[str, object]] | None = None,
    add_trim_clips: list[dict[str, object]] | None = None,
    remove_trim_clip_ids: list[int] | None = None,
    confirm_drop_clip_ids: list[int] | None = None,
    add_confirm_drop_clip_ids: list[int] | None = None,
    confirm_verify_clip_ids: list[int] | None = None,
    add_confirm_verify_clip_ids: list[int] | None = None,
    inspect_long_gaps: bool = True,
    verify_audio: bool = False,
    align_scope: Literal["trimmed", "all_kept"] = "trimmed",
    auto_apply_safe_actions: bool = False,
    force_verify: bool = False,
) -> dict[str, object]:
    """Build cut_plan.json and cut_audit.md from the analyzed transcript."""
    try:
        return _plan_impl(
            work_dir,
            aggressiveness,
            cut_mode,
            cut_offset_ms,
            handle_check,
            max_pause_ms,
            min_silence_ms,
            pad_before_ms,
            pad_after_ms,
            auto_drop_hallucinations,
            auto_drop_retakes,
            dry_run,
            discard_ranges=discard_ranges,
            discard_clip_ids=discard_clip_ids,
            confirm_keep_clip_ids=confirm_keep_clip_ids,
            update_mode=update_mode,
            add_discard_clip_ids=add_discard_clip_ids,
            remove_discard_clip_ids=remove_discard_clip_ids,
            add_confirm_keep_clip_ids=add_confirm_keep_clip_ids,
            require_full_read=require_full_read,
            trim_clips=trim_clips,
            add_trim_clips=add_trim_clips,
            remove_trim_clip_ids=remove_trim_clip_ids,
            confirm_drop_clip_ids=confirm_drop_clip_ids,
            add_confirm_drop_clip_ids=add_confirm_drop_clip_ids,
            confirm_verify_clip_ids=confirm_verify_clip_ids,
            add_confirm_verify_clip_ids=add_confirm_verify_clip_ids,
            inspect_long_gaps=inspect_long_gaps,
            require_trim_words=True,
            verify_audio=verify_audio,
            align_scope=align_scope,
            auto_apply_safe_actions=auto_apply_safe_actions,
            force_verify=force_verify,
        )
    except (planner.PlannerError, ValidationError, ValueError) as exc:
        return _plan_error_payload(exc)


@mcp.tool
@tool_guard
async def cut_export(
    work_dir: str,
    output_dir: str = "",
    targets: list[ExportTarget] | None = None,
    dry_run: bool = False,
    preview_height: int = 480,
    preview_fps: int = 30,
    preview_preset: str = "p1",
    preview_cq: int = 28,
    normalize_preview_audio: bool = False,
    cleanup_temp: bool = True,
    output_names: dict[str, str] | None = None,
    filename_prefix: str = "",
    auto_suffix_if_locked: bool = True,
    require_verify: bool = True,
    cleanup_analysis_wav: bool = False,
    channel_profile: str = "",
    text_corrections: dict[str, str] | None = None,
    intermediate: bool = False,
    ctx: Context | None = None,
) -> dict[str, object]:
    """Write Kdenlive (default); preview/final render MP4 opt-in via melt."""
    return await _run_with_progress(
        ctx,
        _export_impl,
        work_dir,
        output_dir,
        targets,
        dry_run,
        preview_height=preview_height,
        preview_fps=preview_fps,
        preview_preset=preview_preset,
        preview_cq=preview_cq,
        normalize_preview_audio=normalize_preview_audio,
        cleanup_temp=cleanup_temp,
        output_names=output_names,
        filename_prefix=filename_prefix,
        auto_suffix_if_locked=auto_suffix_if_locked,
        require_verify=require_verify,
        cleanup_analysis_wav=cleanup_analysis_wav,
        channel_profile=channel_profile,
        text_corrections=text_corrections,
        intermediate=intermediate,
    )


@mcp.tool
@tool_guard
def cut_health(
    work_dir: str = "",
    probe_aligner: bool = True,
) -> dict[str, object]:
    """Prove that FFmpeg, ffprobe, NVENC and the MCP subprocess path work."""
    return _health_impl(work_dir, probe_aligner=probe_aligner)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="vf-cut-mcp")
    parser.add_argument(
        "--check",
        action="store_true",
        help="Print a JSON self-check and exit.",
    )
    args = parser.parse_args(argv)
    if args.check:
        print(json.dumps(run_self_check(), ensure_ascii=False, indent=2))
        return 0
    if "pytest" not in sys.modules:
        configure_mcp_stdio_guard()
    mcp.run(show_banner=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
