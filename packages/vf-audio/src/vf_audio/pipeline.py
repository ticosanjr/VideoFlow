"""Kdenlive-first audio pipeline: dialogue gain, ducking and SFX."""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import threading
import time
import wave
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

import numpy as np
from pydantic import ValidationError
from vf_core.contracts import (
    AspectPreset,
    AssetEntry,
    AssetTimingMeta,
    AudioEnvelope,
    EditedTranscript,
    JobState,
    ReviewItem,
    StageManifest,
    load_audio_envelope,
    read_json_model,
    validate_source_url,
    write_json_atomic,
)
from vf_core.env import configure_clean_cli
from vf_core.envelope import (
    BaseTimeline,
    base_timeline_from_video,
    compile_envelope_kdenlive,
    upsert_stage_manifest,
)
from vf_core.ffmpeg import CoreMediaError, find_ffmpeg, probe_media, run_ffmpeg_safe
from vf_core.kdenlive import KdenliveProfile
from vf_core.mcp_common import resolve_job_profile
from vf_core.melt import MeltRenderResult, render_kdenlive_mp4
from vf_core.parallel import run_parallel_ordered
from vf_core.review import build_review_html
from vf_core.transcript import resolve_transcript
from vf_core.video_cache import is_shared_cache_disabled
from vf_core.workspace import (
    catalog_search_dirs,
    copy_kdenlive_with_sidecar,
    ensure_project_layout,
    record_stage_metric,
    resolve_or_copy_job_state,
    resolve_shared_cache_dir,
    resolve_target_kdenlive_path,
    transactional_stage,
    uses_dados_layout,
)

from . import vault_adapter
from .cues import MAX_SFX_REUSES, suggest_audio_cues
from .dialogue import (
    _loudness_and_peak_fast,
    build_normalized_dialogue_wav,
    measure_dialogue_gain_db,
)
from .ducking import (
    analyze_sfx_envelope,
    build_audio_envelope_from_wav,
    build_ducking_keyframes,
    build_speech_intervals,
    slice_keyframes_for_clip,
)
from .models import (
    AudioApplyResult,
    DialogueNormMode,
    DuckingMode,
    MusicPlacement,
    SfxPlacement,
    VoicePolishPreset,
)
from .providers import prepare_audio_wav, read_prepared_audio_envelope

_DIALOGUE_LUFS_MIN = -18.0
_DIALOGUE_LUFS_MAX = -14.0
_DIALOGUE_TRUE_PEAK_MAX = -1.0
_DIALOGUE_SILENCE_LUFS = -60.0
_DIALOGUE_SAFE_GAIN_MAX_DB = 18.0
_DIALOGUE_SAFE_GAIN_MIN_DB = -24.0
_DIALOGUE_GUARD_LIMITER_DB = -1.5
_MUSIC_AUTO_ROTATION_MIN_SEC = 300.0
_MUSIC_ROTATION_BLOCK_SEC = 210.0
_MUSIC_ROTATION_MIN_TAIL_SEC = 60.0


def _clean_source_url(value: str) -> str:
    try:
        return validate_source_url(value)
    except ValueError:
        return ""


def _resolve_path(base: Path, raw: str) -> Path:
    path = Path(raw).expanduser()
    return path if path.is_absolute() else base / path


def _frames(seconds: float, profile: KdenliveProfile) -> int:
    return max(
        0,
        int(round(seconds * profile.fps_num / profile.fps_den)),
    )


def _asset_frames(duration_sec: float, profile: KdenliveProfile) -> int:
    return max(1, _frames(duration_sec, profile))


def _clean_music_fade_seconds(value: float) -> float:
    seconds = max(0.0, float(value))
    # Micro-fades on music loop seams caused audible 33 ms stutters;
    # zero them so no <= 50 ms fade filter reaches A3 Música.
    return 0.0 if seconds <= 0.05 + 1e-9 else seconds


def _unique_id(raw: str, used: set[str]) -> str:
    candidate = raw
    index = 2
    while candidate in used:
        candidate = f"{raw}_{index}"
        index += 1
    used.add(candidate)
    return candidate


def _segment_id(asset_id: str, index: int, total: int) -> str:
    if total == 1:
        return asset_id
    return f"{asset_id}_s{index + 1}"[:64]


def _prepare_job_copy(job_path: Path, output_dir: Path) -> Path:
    return resolve_or_copy_job_state(job_path, output_dir)


def _job_json_search_dirs(
    job: JobState,
    job_path: Path,
    *,
    original_job_dir: Path | None = None,
    output: Path | None = None,
) -> list[Path]:
    dirs: list[Path] = []

    def add(path: Path | None) -> None:
        if path is None:
            return
        candidate = Path(path).expanduser()
        try:
            resolved = candidate.resolve()
        except OSError:
            resolved = candidate
        if resolved.is_dir() and resolved not in dirs:
            dirs.append(resolved)

    state_parent = job_path.parent
    add(state_parent)
    add(state_parent.parent)
    if state_parent.name == "state" and state_parent.parent.name == "_dados":
        project = state_parent.parent.parent
        add(project)
        add(project / "_dados")
        add(project / "_dados" / "state")
    raw_project = str(getattr(job, "project_dir", "") or "").strip()
    if raw_project:
        project = Path(raw_project).expanduser()
        add(project)
        add(project / "_dados")
        add(project / "_dados" / "state")
    if output is not None:
        add(Path(output))
        add(Path(output) / "_dados")
        add(Path(output) / "_dados" / "state")
    if original_job_dir is not None:
        add(original_job_dir)
        add(original_job_dir / "_dados")
        add(original_job_dir / "_dados" / "state")
        add(original_job_dir.parent)
    return dirs


def _candidate_from_raw(
    raw: str | Path,
    *,
    bases: Sequence[Path],
) -> list[Path]:
    candidate = Path(raw).expanduser()
    if candidate.is_absolute():
        return [candidate]
    seen: set[Path] = set()
    result: list[Path] = []
    for base in [*bases, Path.cwd()]:
        resolved = base / candidate
        if resolved not in seen:
            seen.add(resolved)
            result.append(resolved)
    return result


def _read_transcript_candidate(path: Path) -> EditedTranscript:
    try:
        return read_json_model(path, EditedTranscript)
    except (ValidationError, ValueError) as exc:
        raise ValueError("invalid_transcript_schema") from exc


def _load_transcript(
    job: JobState,
    job_path: Path,
    transcript_path: Path | None,
    *,
    original_job_dir: Path | None = None,
    output: Path | None = None,
) -> EditedTranscript:
    search_dirs = _job_json_search_dirs(
        job,
        job_path,
        original_job_dir=original_job_dir,
        output=output,
    )
    bases = [job_path.parent, *search_dirs]
    candidates: list[Path] = []
    seen: set[Path] = set()

    def add_candidate(candidate: Path) -> None:
        if candidate not in seen:
            seen.add(candidate)
            candidates.append(candidate)

    if transcript_path is not None:
        for candidate in _candidate_from_raw(transcript_path, bases=bases):
            add_candidate(candidate)
    if str(job.edited_transcript_path or "").strip():
        for candidate in _candidate_from_raw(
            job.edited_transcript_path,
            bases=bases,
        ):
            add_candidate(candidate)
    for directory in search_dirs:
        add_candidate(directory / "edited_transcript.json")
    for candidate in candidates:
        if candidate.is_file():
            return _read_transcript_candidate(candidate)
    for directory in search_dirs:
        for candidate in sorted(directory.glob("*edited_transcript.json")):
            if candidate.is_file():
                return _read_transcript_candidate(candidate)
    raise FileNotFoundError("transcript_not_found")


def _load_audio_envelope_with_fallback(
    job: JobState,
    job_path: Path,
    *,
    original_job_dir: Path | None = None,
    output: Path | None = None,
) -> AudioEnvelope | None:
    try:
        envelope = load_audio_envelope(job)
    except (OSError, ValueError, ValidationError):
        envelope = None
    if envelope is not None:
        return envelope
    search_dirs = _job_json_search_dirs(
        job,
        job_path,
        original_job_dir=original_job_dir,
        output=output,
    )
    bases = [job_path.parent, *search_dirs]
    candidates: list[Path] = []
    seen: set[Path] = set()

    def add_candidate(candidate: Path) -> None:
        if candidate not in seen:
            seen.add(candidate)
            candidates.append(candidate)

    raw_field = str(getattr(job, "audio_envelope_path", "") or "").strip()
    if raw_field:
        for candidate in _candidate_from_raw(raw_field, bases=bases):
            add_candidate(candidate)
    for directory in search_dirs:
        add_candidate(directory / "edited_audio_envelope.json")
        add_candidate(directory / "audio_envelope.json")
    for candidate in candidates:
        if not candidate.is_file():
            continue
        try:
            return read_json_model(candidate, AudioEnvelope)
        except (OSError, ValueError, ValidationError):
            continue
    for directory in search_dirs:
        for pattern in (
            "*edited_audio_envelope.json",
            "*audio_envelope.json",
        ):
            for candidate in sorted(directory.glob(pattern)):
                if not candidate.is_file():
                    continue
                try:
                    return read_json_model(candidate, AudioEnvelope)
                except (OSError, ValueError, ValidationError):
                    continue
    return None

def _load_base_timeline(job: JobState, job_path: Path) -> BaseTimeline:
    if job.base_timeline_path:
        return read_json_model(
            _resolve_path(job_path.parent, job.base_timeline_path),
            BaseTimeline,
        )
    source = _resolve_path(
        job_path.parent,
        job.base_video or job.source_video,
    )
    return base_timeline_from_video(source)


def _standalone_job(
    output_dir: Path,
    video_path: Path,
    transcript_path: Path | None,
) -> tuple[JobState, Path, EditedTranscript]:
    base = base_timeline_from_video(video_path)
    base_path = output_dir / "base_timeline.json"
    write_json_atomic(base_path, base)
    transcript, resolved = resolve_transcript(
        video_path,
        transcript_path=transcript_path,
        work_dir=output_dir / "work",
    )
    job = JobState(
        job_id=output_dir.name or "audio",
        project_dir=str(output_dir),
        source_video=str(video_path.expanduser().resolve()),
        base_video="",
        base_timeline_path=str(base_path.resolve()),
        edited_transcript_path=str(resolved),
        completed_stages=[],
        manifests={},
    )
    job_path = output_dir / "job_state.json"
    write_json_atomic(job_path, job)
    return job, job_path, transcript


def _resolve_local(placement_path: str, output: Path) -> Path:
    local = Path(placement_path).expanduser()
    if not local.is_absolute():
        local = output / local
    if not local.is_file():
        raise FileNotFoundError("audio_asset_missing")
    return local.resolve()


def _prepare_music_file(
    local: Path,
    dest: Path,
    target_lufs: float,
    *,
    shared_cache_dir: str | Path | None = None,
) -> tuple[Path, Any]:
    # The bed is normalized to the dialogue target; placement gains
    # live exclusively in the volume keyframes (absolute dB), so the
    # XML envelope reads base_gain_db/duck_gain_db directly.
    try:
        return prepare_audio_wav(
            local,
            dest,
            target_lufs=float(target_lufs),
            shared_cache_dir=shared_cache_dir,
        )
    except ValueError:
        return prepare_audio_wav(
            local,
            dest,
            shared_cache_dir=shared_cache_dir,
        )


def _tile_short_music_wav(
    prepared_wav: Path,
    dest_wav: Path,
    min_tile_sec: float = 60.0,
    crossfade_sec: float = 0.15,
) -> Path:
    """Repeat a short normalized music WAV into a >= min_tile_sec bed.

    The source is expected to be PCM16 (normalized by prepare_audio_wav).
    Copies overlap by a short equal-power crossfade and the result is
    written atomically with a UUID temp file plus os.replace.
    """
    source = Path(prepared_wav)
    dest = Path(dest_wav)
    if not source.is_file():
        raise FileNotFoundError("audio_asset_missing")
    with wave.open(str(source), "rb") as reader:
        channels = int(reader.getnchannels())
        sample_width = int(reader.getsampwidth())
        frame_rate = int(reader.getframerate())
        frame_count = int(reader.getnframes())
        raw = reader.readframes(frame_count)
    if channels <= 0 or frame_rate <= 0 or frame_count <= 0:
        raise ValueError("invalid_audio_asset")
    if sample_width != 2:
        raise ValueError("tiled_music_requires_pcm16")
    pcm = np.frombuffer(raw, dtype="<i2")
    expected = frame_count * channels
    if pcm.size < expected:
        raise ValueError("invalid_audio_asset")
    pcm = pcm[:expected].reshape(frame_count, channels)
    duration_sec = frame_count / float(frame_rate)
    if duration_sec <= 0.0:
        raise ValueError("invalid_audio_asset")
    target_frames = max(
        1,
        int(math.ceil(max(0.0, float(min_tile_sec)) * frame_rate - 1e-9)),
    )
    fade_sec = max(0.0, float(crossfade_sec))
    if fade_sec > duration_sec / 2.0:
        fade_sec = min(0.15, max(0.0, duration_sec * 0.25))
    crossfade_frames = min(
        frame_count,
        int(round(fade_sec * frame_rate)),
    )
    if target_frames <= frame_count:
        repeats = 1
        crossfade_frames = 0
    elif crossfade_frames <= 0:
        repeats = int(
            math.ceil(target_frames / float(frame_count))
        )
    else:
        stride = frame_count - crossfade_frames
        if stride <= 0:
            crossfade_frames = 0
            repeats = int(
                math.ceil(target_frames / float(frame_count))
            )
        else:
            missing = target_frames - frame_count
            repeats = 1 + max(
                0,
                int(math.ceil(missing / float(stride))),
            )
    if repeats <= 1:
        tiled = pcm
    else:
        stride = frame_count - crossfade_frames
        total_frames = (
            repeats * frame_count
            if crossfade_frames <= 0
            else frame_count + (repeats - 1) * stride
        )
        base = pcm.astype(np.float32)
        if crossfade_frames <= 0:
            tiled = np.tile(base, (repeats, 1))
        else:
            positions = np.linspace(
                0.0,
                1.0,
                crossfade_frames,
                endpoint=False,
                dtype=np.float32,
            )
            fade_out = np.cos(positions * (np.pi / 2.0))[:, None]
            fade_in = np.sin(positions * (np.pi / 2.0))[:, None]
            out = np.empty((total_frames, channels), dtype=np.float32)
            out[:frame_count] = base
            for index in range(1, repeats):
                start = index * stride
                overlap = out[
                    start : start + crossfade_frames
                ]
                out[start : start + crossfade_frames] = (
                    overlap * fade_out
                    + base[:crossfade_frames] * fade_in
                )
                out[
                    start + crossfade_frames : start + frame_count
                ] = base[crossfade_frames:]
            tiled = np.rint(
                np.clip(out, -32768.0, 32767.0)
            ).astype("<i2")
    dest.parent.mkdir(parents=True, exist_ok=True)
    temporary = dest.with_name(
        f"{dest.stem}.tmp.{uuid4().hex}.wav"
    )
    try:
        with wave.open(str(temporary), "wb") as writer:
            writer.setnchannels(channels)
            writer.setsampwidth(2)
            writer.setframerate(frame_rate)
            writer.writeframes(np.asarray(tiled, dtype="<i2").tobytes())
        os.replace(temporary, dest)
    finally:
        temporary.unlink(missing_ok=True)
    return dest


def _write_continuous_music_wav(
    prepared_wav: Path,
    dest_wav: Path,
    *,
    duration_sec: float,
    crossfade_sec: float = 1.5,
) -> Path:
    """Render a continuous PCM16 music block without shared-cache lookup."""
    source = Path(prepared_wav)
    dest = Path(dest_wav)
    if not source.is_file():
        raise FileNotFoundError("audio_asset_missing")
    with wave.open(str(source), "rb") as reader:
        channels = int(reader.getnchannels())
        sample_width = int(reader.getsampwidth())
        frame_rate = int(reader.getframerate())
        frame_count = int(reader.getnframes())
        raw = reader.readframes(frame_count)
    if channels <= 0 or frame_rate <= 0 or frame_count <= 0:
        raise ValueError("invalid_audio_asset")
    if sample_width != 2:
        raise ValueError("tiled_music_requires_pcm16")
    expected = frame_count * channels
    pcm = np.frombuffer(raw, dtype="<i2")
    if pcm.size < expected:
        raise ValueError("invalid_audio_asset")
    pcm = pcm[:expected].reshape(frame_count, channels)
    target_frames = max(
        1,
        int(math.ceil((max(0.05, float(duration_sec)) + 0.02) * frame_rate)),
    )
    fade_sec = max(0.0, float(crossfade_sec))
    crossfade_frames = int(round(fade_sec * frame_rate))
    if frame_count > 1 and crossfade_frames > frame_count - 1:
        crossfade_frames = max(0, frame_count - 1)
    if frame_count <= 1:
        crossfade_frames = 0
    base = pcm.astype(np.float32)
    if target_frames <= frame_count or crossfade_frames <= 0:
        repeats = max(1, int(math.ceil(target_frames / float(frame_count))))
        tiled_full = np.tile(base, (repeats, 1))
    else:
        stride = frame_count - crossfade_frames
        missing = target_frames - frame_count
        repeats = 1 + int(math.ceil(missing / float(stride)))
        total_frames = frame_count + (repeats - 1) * stride
        positions = np.linspace(
            0.0,
            1.0,
            crossfade_frames,
            endpoint=False,
            dtype=np.float32,
        )
        fade_in = positions[:, None]
        fade_out = (1.0 - positions)[:, None]
        tiled_full = np.empty((total_frames, channels), dtype=np.float32)
        tiled_full[:frame_count] = base
        for index in range(1, repeats):
            start = index * stride
            overlap = tiled_full[start : start + crossfade_frames]
            tiled_full[start : start + crossfade_frames] = (
                overlap * fade_out
                + base[:crossfade_frames] * fade_in
            )
            tiled_full[
                start + crossfade_frames : start + frame_count
            ] = base[crossfade_frames:]
    tiled = np.rint(
        np.clip(tiled_full[:target_frames], -32768.0, 32767.0)
    ).astype("<i2")
    dest.parent.mkdir(parents=True, exist_ok=True)
    temporary = dest.with_name(
        f"{dest.stem}.tmp.{uuid4().hex}.wav"
    )
    try:
        with wave.open(str(temporary), "wb") as writer:
            writer.setnchannels(channels)
            writer.setsampwidth(2)
            writer.setframerate(frame_rate)
            writer.writeframes(np.asarray(tiled, dtype="<i2").tobytes())
        os.replace(temporary, dest)
    finally:
        temporary.unlink(missing_ok=True)
    return dest


def _sha256_audio_file(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _is_valid_pcm_music_wav(path: Path) -> bool:
    try:
        if not path.is_file() or path.stat().st_size <= 44:
            return False
        with wave.open(str(path), "rb") as reader:
            return (
                int(reader.getnchannels()) > 0
                and int(reader.getsampwidth()) == 2
                and int(reader.getframerate()) > 0
                and int(reader.getnframes()) > 0
            )
    except (OSError, EOFError, wave.Error):
        return False


def _render_continuous_music_wav(
    prepared_wav: Path,
    dest_wav: Path,
    *,
    duration_sec: float,
    crossfade_sec: float = 1.5,
    cache_dir: str | Path | None = None,
) -> Path:
    """Render a continuous PCM16 music block with overlap-add crossfades.

    Internal loop seams are mixed in the WAV itself (no per-loop MLT
    clip/fade filters), so long sections play as one uninterrupted
    asset. The output covers at least ``duration_sec`` (plus a small
    frame margin) and is written atomically. When ``cache_dir`` is set,
    the result is content-addressed by normalized source bytes plus
    duration/crossfade and reused via hardlink/reference.
    """
    source = Path(prepared_wav)
    dest = Path(dest_wav)
    if not source.is_file():
        raise FileNotFoundError("audio_asset_missing")
    if cache_dir is None or is_shared_cache_disabled():
        return _write_continuous_music_wav(
            source,
            dest,
            duration_sec=duration_sec,
            crossfade_sec=crossfade_sec,
        )
    from vf_core.artifact_cache import (
        compute_artifact_key,
        get_or_build_artifact,
    )

    key = compute_artifact_key(
        _sha256_audio_file(source),
        {
            "kind": "continuous_music_wav",
            "duration_sec": round(float(duration_sec), 6),
            "crossfade_sec": round(float(crossfade_sec), 6),
        },
        version="continuous_music_wav_v1",
    )
    return get_or_build_artifact(
        cache_dir,
        key,
        lambda staging: _write_continuous_music_wav(
            source,
            Path(staging),
            duration_sec=duration_sec,
            crossfade_sec=crossfade_sec,
        ),
        suffix=".wav",
        validator=_is_valid_pcm_music_wav,
        materialize_to=dest,
        copy_fallback=True,
    )


def _load_audio_catalogs(
    bases: list[Path],
) -> dict[str, dict[str, Any]]:
    merged: dict[str, dict[str, Any]] = {}
    for base in catalog_search_dirs(bases):
        catalog_path = Path(base) / "audio_catalog.json"
        if not catalog_path.is_file():
            continue
        try:
            payload = json.loads(catalog_path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            continue
        if not isinstance(payload, dict):
            continue
        for key, value in payload.items():
            if isinstance(value, dict):
                merged[str(key)] = value
    return merged


def _catalog_entry_for(
    *,
    candidate_id: str,
    local_path: str,
    catalog: dict[str, dict[str, Any]],
    output: Path | None,
) -> dict[str, Any] | None:
    if candidate_id:
        entry = catalog.get(candidate_id)
        if entry is not None:
            return entry
        if local_path:
            return None
        raise ValueError("audio_candidate_not_found")
    if local_path and output is not None:
        try:
            target = str(_resolve_local(local_path, output).resolve())
        except (FileNotFoundError, OSError):
            return None
        for entry in catalog.values():
            raw = str(entry.get("local_path") or "")
            if not raw:
                continue
            candidate = Path(raw)
            if not candidate.is_absolute():
                candidate = output / candidate
            if str(candidate.resolve()) == target:
                return entry
    return None


def _catalog_credit_update(
    placement: Any,
    entry: dict[str, Any],
) -> dict[str, Any]:
    update: dict[str, Any] = {}
    if not placement.local_path and entry.get("local_path"):
        update["local_path"] = str(entry["local_path"])
    if not placement.candidate_id and entry.get("candidate_id"):
        update["candidate_id"] = str(entry["candidate_id"])
    for field in ("creator", "license_version", "source_url"):
        value = entry.get(field)
        if value:
            update[field] = str(value)
        elif getattr(placement, field, ""):
            update[field] = getattr(placement, field)
    entry_license = str(entry.get("license") or "")
    if entry_license and not (
        entry_license == "local_curated"
        and placement.license not in ("", "local_curated", "unknown")
    ):
        update["license"] = entry_license
    elif placement.license:
        update["license"] = placement.license
    if entry.get("provider"):
        update["provider"] = str(entry["provider"])
    elif placement.provider:
        update["provider"] = placement.provider
    update["title"] = placement.title or str(entry.get("title") or "")
    if entry.get("asset_id") not in (None, "", 0):
        try:
            update["vault_asset_id"] = int(entry["asset_id"])
        except (TypeError, ValueError):
            pass
    if entry.get("peak_frame_ms") not in (None, "") and hasattr(placement, "peak_frame_ms"):
        try:
            update["peak_frame_ms"] = int(entry["peak_frame_ms"])
        except (TypeError, ValueError):
            pass
    if entry.get("gain_jitter_db") not in (None, "") and hasattr(placement, "gain_jitter_db"):
        try:
            update["gain_jitter_db"] = max(-1.5, min(1.5, float(entry["gain_jitter_db"])))
        except (TypeError, ValueError):
            pass
    return update


def _resolve_music_candidate(
    placement: MusicPlacement,
    catalog: dict[str, dict[str, Any]],
    output: Path | None = None,
) -> MusicPlacement:
    entry = _catalog_entry_for(
        candidate_id=placement.candidate_id,
        local_path=placement.local_path,
        catalog=catalog,
        output=output,
    )
    if entry is None:
        return placement
    return placement.model_copy(update=_catalog_credit_update(placement, entry))


def _resolve_sfx_candidate(
    placement: SfxPlacement,
    catalog: dict[str, dict[str, Any]],
    output: Path | None = None,
) -> SfxPlacement:
    entry = _catalog_entry_for(
        candidate_id=placement.candidate_id,
        local_path=placement.local_path,
        catalog=catalog,
        output=output,
    )
    if entry is None:
        return placement
    return placement.model_copy(update=_catalog_credit_update(placement, entry))


def _dialogue_loudness_conforms(
    effective_lufs: float | None,
    true_peak_dbtp: float | None,
) -> bool:
    if effective_lufs is None or not math.isfinite(float(effective_lufs)):
        return False
    if true_peak_dbtp is None or not math.isfinite(float(true_peak_dbtp)):
        return False
    if not (_DIALOGUE_LUFS_MIN <= float(effective_lufs) <= _DIALOGUE_LUFS_MAX):
        return False
    return float(true_peak_dbtp) <= _DIALOGUE_TRUE_PEAK_MAX


def _dialogue_is_silent(lufs: float | None) -> bool:
    return (
        lufs is None
        or not math.isfinite(float(lufs))
        or float(lufs) <= _DIALOGUE_SILENCE_LUFS
    )


def _measure_dialogue_wav_fast(
    path: Path,
) -> tuple[float | None, float | None]:
    try:
        lufs, true_peak = _loudness_and_peak_fast(path)
    except (OSError, ValueError, wave.Error):
        return None, None
    return (
        round(float(lufs), 2) if math.isfinite(float(lufs)) else None,
        round(float(true_peak), 2) if math.isfinite(float(true_peak)) else None,
    )


def _adjust_dialogue_wav_loudness(
    path: Path,
    *,
    measured_lufs: float | None,
    target_lufs: float,
) -> tuple[float | None, float | None]:
    """One deterministic gain+limiter correction pass for dialogue WAV."""
    if not path.is_file():
        return None, None
    gain_db = 0.0
    if measured_lufs is not None and math.isfinite(float(measured_lufs)):
        gain_db = float(target_lufs) - float(measured_lufs)
        gain_db = max(
            _DIALOGUE_SAFE_GAIN_MIN_DB,
            min(_DIALOGUE_SAFE_GAIN_MAX_DB, gain_db),
        )
    gain_db = round(gain_db, 3)
    temporary = path.with_name(f"{path.stem}.guard.{uuid4().hex}.wav")
    try:
        run_ffmpeg_safe(
            [
                find_ffmpeg(),
                "-y",
                "-i",
                str(path),
                "-af",
                (
                    f"volume={gain_db:.3f}dB,"
                    f"alimiter=limit={_DIALOGUE_GUARD_LIMITER_DB:.3f}dB:"
                    "level=false:latency=true,aresample=48000"
                ),
                "-c:a",
                "pcm_s16le",
                "-ar",
                "48000",
                str(temporary),
            ],
            timeout=600.0,
            stage="vf_audio_dialogue_loudness_guard",
        )
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
    return _measure_dialogue_wav_fast(path)


def _resolve_music_asset_path(
    raw: str,
    *,
    output: Path,
    bases: Sequence[Path],
) -> Path | None:
    if not str(raw or "").strip():
        return None
    candidate = Path(str(raw)).expanduser()
    options = (
        [candidate]
        if candidate.is_absolute()
        else [output / candidate, *(base / candidate for base in bases), Path.cwd() / candidate]
    )
    for option in options:
        try:
            if option.is_file() and option.stat().st_size > 0:
                return option.resolve()
        except OSError:
            continue
    return None


def _valid_music_candidate_file(path: Path) -> bool:
    try:
        if not path.is_file() or path.stat().st_size <= 44:
            return False
        probe = probe_media(path)
    except (OSError, CoreMediaError):
        return False
    return bool(probe.has_audio and float(probe.duration_sec) > 0.0)


def _music_placement_from_entry(
    entry: Mapping[str, Any],
    *,
    fallback_id: str,
    local_path: Path,
    provider_default: str,
) -> MusicPlacement:
    raw_asset_id = entry.get("asset_id")
    try:
        vault_asset_id = max(0, int(raw_asset_id or 0))
    except (TypeError, ValueError):
        vault_asset_id = 0
    raw_jitter = entry.get("gain_jitter_db")
    try:
        jitter = max(-2.0, min(2.0, float(raw_jitter))) if raw_jitter is not None else 0.0
    except (TypeError, ValueError):
        jitter = 0.0
    return MusicPlacement(
        candidate_id=str(entry.get("candidate_id") or fallback_id),
        local_path=str(local_path),
        start_sec=0.0,
        end_sec=0.0,
        loop=True,
        approved=True,
        title=str(entry.get("title") or local_path.stem),
        provider=str(entry.get("provider") or provider_default),
        creator=str(entry.get("creator") or ""),
        license=str(entry.get("license") or "local_curated"),
        license_version=str(entry.get("license_version") or ""),
        source_url=_clean_source_url(str(entry.get("source_url") or "")),
        vault_asset_id=vault_asset_id,
        gain_jitter_db=jitter,
    )


def _catalog_music_candidates(
    catalog: Mapping[str, Mapping[str, Any]],
    *,
    output: Path,
    bases: Sequence[Path],
) -> list[MusicPlacement]:
    candidates: list[MusicPlacement] = []
    seen_paths: set[str] = set()
    for key in sorted(catalog):
        entry = catalog[key]
        if not isinstance(entry, Mapping):
            continue
        kind = str(entry.get("kind") or "music").lower()
        if kind != "music":
            continue
        if entry.get("approved") is False or entry.get("license_safe") is False:
            continue
        resolved = _resolve_music_asset_path(
            str(
                entry.get("local_path")
                or entry.get("file_path")
                or entry.get("download_url")
                or ""
            ),
            output=output,
            bases=bases,
        )
        if resolved is None or not _valid_music_candidate_file(resolved):
            continue
        path_key = os.path.normcase(str(resolved))
        if path_key in seen_paths:
            continue
        seen_paths.add(path_key)
        candidates.append(
            _music_placement_from_entry(
                {**dict(entry), "candidate_id": entry.get("candidate_id") or key},
                fallback_id=key,
                local_path=resolved,
                provider_default="local",
            )
        )
    return candidates


def _vault_music_candidates(
    *,
    vault_data_dir: str | Path | None,
    vault_runner: object | None,
    output: Path,
    bases: Sequence[Path],
) -> list[MusicPlacement]:
    try:
        catalog_payload = vault_adapter.catalog_enum_payload(
            data_dir=vault_data_dir,
            runner=vault_runner,  # type: ignore[arg-type]
        )
    except (vault_adapter.VaultAdapterError, OSError, ValueError):
        catalog_payload = {}
    raw_ids: list[int | str] = []
    audio_ids = catalog_payload.get("audio_ids") if isinstance(catalog_payload, Mapping) else None
    music_entries = audio_ids.get("music") if isinstance(audio_ids, Mapping) else None
    if isinstance(music_entries, list):
        for entry in music_entries:
            if isinstance(entry, int) and not isinstance(entry, bool):
                raw_ids.append(entry)
            elif isinstance(entry, str) and entry.strip():
                head = entry.split(":", 1)[0].strip()
                raw_ids.append(int(head) if head.isdigit() else entry.strip())
    try:
        if raw_ids:
            payload = vault_adapter.query_vault(
                "music",
                "music",
                asset_ids=raw_ids,
                limit=max(10, len(raw_ids)),
                strict_enum=True,
                no_embed=True,
                data_dir=vault_data_dir,
                runner=vault_runner,  # type: ignore[arg-type]
            )
        else:
            payload = vault_adapter.query_vault(
                "music",
                "music",
                limit=20,
                strict_enum=True,
                no_embed=True,
                data_dir=vault_data_dir,
                runner=vault_runner,  # type: ignore[arg-type]
            )
    except (vault_adapter.VaultAdapterError, OSError, ValueError):
        return []
    raw_items = (
        payload.get("results") or payload.get("items") or payload.get("assets") or []
        if isinstance(payload, Mapping)
        else []
    )
    if not isinstance(raw_items, list):
        return []
    candidates: list[MusicPlacement] = []
    seen_paths: set[str] = set()
    for item in raw_items:
        if not isinstance(item, Mapping):
            continue
        media_type = str(item.get("media_type") or "music").lower()
        if media_type != "music":
            continue
        if item.get("approved") is False:
            continue
        status = str(item.get("status") or "approved").lower()
        if status != "approved":
            continue
        resolved = _resolve_music_asset_path(
            str(
                item.get("file_path")
                or item.get("local_path")
                or item.get("download_url")
                or ""
            ),
            output=output,
            bases=bases,
        )
        if resolved is None or not _valid_music_candidate_file(resolved):
            continue
        path_key = os.path.normcase(str(resolved))
        if path_key in seen_paths:
            continue
        seen_paths.add(path_key)
        raw_asset_id = item.get("asset_id")
        try:
            asset_id = max(0, int(raw_asset_id or 0))
        except (TypeError, ValueError):
            asset_id = 0
        fallback_id = f"vault-{asset_id}" if asset_id > 0 else f"vault-{resolved.stem}"
        entry = {
            **dict(item),
            "asset_id": asset_id,
            "provider": item.get("provider") or "vf_vault",
            "candidate_id": item.get("candidate_id") or fallback_id,
        }
        candidates.append(
            _music_placement_from_entry(
                entry,
                fallback_id=fallback_id,
                local_path=resolved,
                provider_default="vf_vault",
            )
        )
    return candidates


def _music_rotation_boundaries(edited_duration: float) -> list[float]:
    boundaries = [0.0]
    position = _MUSIC_ROTATION_BLOCK_SEC
    while position < edited_duration - 1e-9:
        first_boundary = len(boundaries) == 1
        if first_boundary or edited_duration - position >= _MUSIC_ROTATION_MIN_TAIL_SEC:
            boundaries.append(position)
        position += _MUSIC_ROTATION_BLOCK_SEC
    boundaries.append(float(edited_duration))
    return boundaries


def _auto_rotated_music_placements(
    candidates: Sequence[MusicPlacement],
    *,
    edited_duration: float,
    crossfade_sec: float,
) -> list[MusicPlacement]:
    if not candidates:
        return []
    crossfade = max(0.0, float(crossfade_sec))
    if not math.isfinite(crossfade):
        raise ValueError("invalid_crossfade_sec")
    if len(candidates) == 1:
        single = candidates[0]
        base_id = (
            single.asset_id
            or single.candidate_id
            or Path(single.local_path).stem
            or "music_01"
        )
        base_id = re.sub(r"[^A-Za-z0-9_-]", "-", base_id).strip("-_")[:64] or "music_01"
        return [
            single.model_copy(
                update={
                    "asset_id": base_id,
                    "start_sec": 0.0,
                    "end_sec": float(edited_duration),
                    "loop": True,
                }
            )
        ]
    boundaries = _music_rotation_boundaries(float(edited_duration))
    blocks = len(boundaries) - 1
    rotated: list[MusicPlacement] = []
    for block_index in range(blocks):
        candidate = candidates[block_index % len(candidates)]
        block_start = boundaries[block_index]
        block_end = boundaries[block_index + 1]
        span_start = (
            0.0
            if block_index == 0
            else max(0.0, block_start - crossfade / 2.0)
        )
        span_end = (
            float(edited_duration)
            if block_index == blocks - 1
            else min(float(edited_duration), block_end + crossfade / 2.0)
        )
        base_id = (
            candidate.asset_id
            or candidate.candidate_id
            or Path(candidate.local_path).stem
            or f"music_{block_index + 1:02d}"
        )
        base_id = re.sub(r"[^A-Za-z0-9_-]", "-", base_id).strip("-_")[:58] or (
            f"music_{block_index + 1:02d}"
        )
        asset_id = f"{base_id}_b{block_index + 1:02d}"[:64]
        fade_in = (
            candidate.fade_in_sec
            if block_index == 0
            else min(5.0, crossfade)
        )
        fade_out = (
            candidate.fade_out_sec
            if block_index == blocks - 1
            else min(8.0, crossfade)
        )
        rotated.append(
            candidate.model_copy(
                update={
                    "asset_id": asset_id,
                    "start_sec": round(span_start, 6),
                    "end_sec": round(span_end, 6),
                    "loop": True,
                    "fade_in_sec": round(max(0.0, fade_in), 6),
                    "fade_out_sec": round(max(0.0, fade_out), 6),
                }
            )
        )
    return rotated


def _derive_music_asset_id(
    placement: MusicPlacement,
    index: int,
) -> MusicPlacement:
    """Auto-fill empty music asset_id (candidate, stem, or music_XX)."""
    if placement.asset_id:
        return placement
    raw = placement.candidate_id or (
        Path(placement.local_path).stem if placement.local_path else ""
    )
    sanitized = re.sub(r"[^A-Za-z0-9_-]", "-", raw).strip("-_")[:64]
    derived = sanitized or f"music_{index + 1:02d}"
    return placement.model_copy(update={"asset_id": derived})


def _explicit_music_block_spans(
    resolved_music: Sequence[tuple[MusicPlacement, Path]],
    edited_duration: float,
) -> dict[int, tuple[float, float]] | None:
    """Return explicit per-tile spans when contiguous/non-overlapping."""
    if len(resolved_music) < 2 or edited_duration <= 0.0:
        return None
    spans: list[tuple[float, float]] = []
    for placement, _local in resolved_music:
        start = max(0.0, float(placement.start_sec))
        raw_end = float(placement.end_sec)
        end = (
            min(float(edited_duration), raw_end)
            if raw_end > start
            else float(edited_duration)
        )
        if end <= start:
            return None
        spans.append((start, end))
    if spans[0][0] > 0.05:
        return None
    if spans[-1][1] < float(edited_duration) - 0.15:
        return None
    for previous, current in zip(spans, spans[1:], strict=False):
        gap = current[0] - previous[1]
        if gap > 0.15 or gap < -5.0:
            return None
    return {index: span for index, span in enumerate(spans)}


def _music_spans_contiguous(
    resolved_music: Sequence[tuple[MusicPlacement, Path]],
    edited_duration: float,
) -> bool:
    if len(resolved_music) < 2 or edited_duration <= 0.0:
        return False
    spans: list[tuple[float, float]] = []
    for placement, _local in resolved_music:
        start = float(placement.start_sec)
        end = (
            float(placement.end_sec)
            if float(placement.end_sec) != 0.0
            else float(edited_duration)
        )
        end = min(end, float(edited_duration))
        if end <= start:
            return False
        spans.append((start, end))
    spans.sort()
    if spans[0][0] > 0.05:
        return False
    if spans[-1][1] < float(edited_duration) - 0.15:
        return False
    for previous, current in zip(spans, spans[1:], strict=False):
        if current[0] > previous[1] + 0.15:
            return False
    return True


def _aspect_preset_for_profile(profile: KdenliveProfile) -> AspectPreset:
    if profile.height > profile.width:
        return "portrait_9_16"
    if profile.width == profile.height:
        return "square_1_1"
    return "landscape_16_9"


def _deterministic_gain_jitter_db(asset_key: str, occurrence: int) -> float:
    material = f"sfx|{asset_key}|{int(occurrence)}".encode()
    digest = hashlib.sha256(material).digest()
    unit = int.from_bytes(digest[:8], "big") / float((1 << 64) - 1)
    return round(-1.5 + unit * 3.0, 4)


_SHORT_SFX_CATEGORY_GAIN_DB: dict[str, float] = {
    "whoosh": -18.0,
    "riser": -18.0,
    "hit": -14.0,
    "click": -20.0,
    "pop": -18.0,
    "typewriter": -20.0,
    "shutter": -18.0,
    "sub_drop": -16.0,
    "ding": -18.0,
    "glitch": -18.0,
    "ambience": -24.0,
}


def _vault_asset_id_for(placement: Any) -> int:
    raw = getattr(placement, "vault_asset_id", 0)
    try:
        value = int(raw or 0)
    except (TypeError, ValueError):
        value = 0
    if value > 0:
        return value
    candidate_id = str(getattr(placement, "candidate_id", "") or "")
    if candidate_id.startswith("vault-"):
        suffix = candidate_id[len("vault-") :]
        if suffix.isdigit():
            return int(suffix)
    return 0


_SFX_COMPATIBLE_CATEGORIES: dict[str, tuple[str, ...]] = {
    "whoosh": ("whoosh", "riser", "pop", "click", "hit"),
    "riser": ("riser", "whoosh", "hit"),
    "hit": ("hit", "sub_drop", "pop", "click", "whoosh"),
    "pop": ("pop", "click", "whoosh", "hit"),
    "click": ("click", "pop", "whoosh", "hit"),
    "ding": ("ding", "pop", "click"),
    "sub_drop": ("sub_drop", "hit", "whoosh"),
    "shutter": ("shutter", "click", "whoosh"),
    "typewriter": ("typewriter", "click", "pop"),
    "glitch": ("glitch", "click", "whoosh"),
    "ambience": ("ambience", "riser"),
}
_SFX_PITCH_OFFSETS_PCT: tuple[float, ...] = (
    3.0,
    -3.0,
    4.5,
    -4.5,
    6.0,
    -6.0,
    3.5,
    -3.5,
    5.0,
    -5.0,
    4.0,
    -4.0,
    5.5,
    -5.5,
    3.25,
    -3.25,
    4.25,
    -4.25,
    5.25,
    -5.25,
    3.75,
    -3.75,
    4.75,
    -4.75,
    5.75,
    -5.75,
)
_SFX_VARIANT_EQ_FREQUENCIES_HZ: tuple[int, ...] = (1400, 2100, 3200, 4600)
_SFX_VARIANT_CACHE_LOCK = threading.Lock()
_SFX_VARIANT_DIGEST_CACHE: dict[tuple[str, int, int], str] = {}
_SFX_CATEGORY_ALIASES: dict[str, str] = {
    "swoosh": "whoosh",
    "swish": "whoosh",
    "transition": "whoosh",
    "impact": "hit",
    "boom": "hit",
    "mouse_click": "click",
    "button": "click",
    "bubble": "pop",
    "blip": "pop",
    "bell": "ding",
    "chime": "ding",
    "static": "glitch",
    "sweep": "riser",
    "swell": "riser",
}
_VALID_SFX_CATEGORIES: frozenset[str] = frozenset(
    {
        "whoosh",
        "riser",
        "hit",
        "click",
        "pop",
        "typewriter",
        "shutter",
        "sub_drop",
        "ding",
        "glitch",
        "ambience",
    }
)


def _normalize_sfx_category(raw: object) -> str:
    text = str(raw or "").strip().lower().replace("-", "_").replace(":", " ")
    if not text:
        return ""
    if text.startswith("sfx:"):
        text = text.split(":", 1)[1]
    text = re.sub(r"[^a-z0-9_]+", "_", text).strip("_")
    if text in _SFX_CATEGORY_ALIASES:
        return _SFX_CATEGORY_ALIASES[text]
    if text in _VALID_SFX_CATEGORIES:
        return text
    for token in re.split(r"[_\s]+", text):
        if token in _SFX_CATEGORY_ALIASES:
            return _SFX_CATEGORY_ALIASES[token]
        if token in _VALID_SFX_CATEGORIES:
            return token
    return ""


def _infer_sfx_category(
    *,
    placement_category: object = "",
    entry: Mapping[str, Any] | None = None,
    display_text: str = "",
) -> str:
    category = _normalize_sfx_category(placement_category)
    if category:
        return category
    if isinstance(entry, Mapping):
        for key in ("category", "query", "title"):
            raw = entry.get(key)
            if isinstance(raw, str):
                category = _normalize_sfx_category(raw)
                if category:
                    return category
        tags = entry.get("tags")
        if isinstance(tags, (list, tuple)):
            for tag in tags:
                raw = str(tag or "").strip().lower()
                if not raw.startswith("sfx:"):
                    continue
                category = _normalize_sfx_category(raw)
                if category:
                    return category
        raw_local = str(entry.get("local_path") or "")
        if raw_local:
            category = _normalize_sfx_category(Path(raw_local).stem)
            if category:
                return category
    raw_text = str(display_text or "").strip().lower()
    if raw_text:
        for candidate in (
            "whoosh",
            "swoosh",
            "swish",
            "transition",
            "riser",
            "hit",
            "impact",
            "click",
            "pop",
            "typewriter",
            "shutter",
            "sub_drop",
            "ding",
            "glitch",
            "ambience",
        ):
            if candidate in raw_text:
                return _normalize_sfx_category(candidate)
    return ""


def _resolve_pool_path(
    raw: str | Path,
    *,
    output: Path,
    bases: Sequence[Path],
) -> Path | None:
    candidate = Path(str(raw)).expanduser()
    if candidate.is_absolute():
        return candidate.resolve() if candidate.is_file() else None
    for base in [output, *bases]:
        resolved = (Path(base) / candidate).expanduser()
        if resolved.is_file():
            return resolved.resolve()
    return None


def _sfx_alternatives_by_category(
    *,
    catalog: Mapping[str, Mapping[str, Any]],
    output: Path,
    bases: Sequence[Path],
) -> dict[str, list[dict[str, Any]]]:
    by_category: dict[str, list[dict[str, Any]]] = {}
    seen: dict[str, set[str]] = {}

    def _add(
        category: str,
        path: Path,
        *,
        candidate_id: str,
        entry: Mapping[str, Any],
    ) -> None:
        if not category or category not in _VALID_SFX_CATEGORIES:
            return
        resolved_key = os.path.normcase(str(path.resolve()))
        first = seen.setdefault(category, set())
        if resolved_key in first:
            return
        first.add(resolved_key)
        record = dict(entry)
        record.setdefault("candidate_id", candidate_id)
        record["local_path"] = str(path.resolve())
        record["_resolved_local"] = str(path.resolve())
        by_category.setdefault(category, []).append(record)

    for key, raw_entry in catalog.items():
        if not isinstance(raw_entry, Mapping):
            continue
        entry = dict(raw_entry)
        kind = str(entry.get("kind") or "sfx").strip().lower()
        if kind and kind != "sfx":
            continue
        local_raw = str(entry.get("local_path") or "").strip()
        if not local_raw:
            continue
        local = _resolve_pool_path(local_raw, output=output, bases=bases)
        if local is None:
            continue
        category = _infer_sfx_category(
            placement_category=entry.get("category"),
            entry=entry,
            display_text=" ".join(
                [
                    str(entry.get("title") or ""),
                    str(entry.get("query") or ""),
                    local.stem,
                ]
            ),
        )
        _add(
            category,
            local,
            candidate_id=str(entry.get("candidate_id") or key),
            entry=entry,
        )

    for base in [output, *bases]:
        pool_dir = Path(base) / "audio_pool"
        if not pool_dir.is_dir():
            continue
        for candidate in sorted(pool_dir.iterdir()):
            if not candidate.is_file():
                continue
            if candidate.suffix.casefold() not in {
                ".wav",
                ".mp3",
                ".ogg",
                ".flac",
                ".m4a",
                ".opus",
            }:
                continue
            category = _normalize_sfx_category(candidate.stem)
            if not category:
                category = _infer_sfx_category(
                    display_text=candidate.stem,
                )
            if not category:
                continue
            entry = {
                "candidate_id": candidate.stem,
                "kind": "sfx",
                "title": candidate.stem,
                "provider": "local",
                "license": "local_curated",
                "local_path": str(candidate.resolve()),
                "category": category,
            }
            _add(category, candidate.resolve(), candidate_id=candidate.stem, entry=entry)
    return by_category


def _audio_shared_cache_root(
    output: Path,
    shared_cache_dir: str | Path | None,
) -> Path:
    if shared_cache_dir is not None and str(shared_cache_dir).strip():
        return Path(shared_cache_dir).expanduser()
    shared_env = os.environ.get("VF_SHARED_CACHE_DIR", "").strip()
    if shared_env:
        return Path(shared_env).expanduser()
    return resolve_shared_cache_dir(output, shared_cache_dir)


def _sfx_variant_cache_dir(
    output: Path,
    shared_cache_dir: str | Path | None,
) -> Path:
    if is_shared_cache_disabled():
        return Path(output) / "cache" / "sfx_variants"
    root = _audio_shared_cache_root(output, shared_cache_dir)
    return root / "prepared_audio" / "sfx_variants"


def _sfx_source_digest(source: Path) -> str:
    try:
        stat = source.stat()
    except OSError:
        return ""
    key = (
        os.path.normcase(str(source.resolve())),
        int(stat.st_mtime_ns),
        int(stat.st_size),
    )
    with _SFX_VARIANT_CACHE_LOCK:
        cached = _SFX_VARIANT_DIGEST_CACHE.get(key)
    if cached is not None:
        return cached
    digest = hashlib.sha256()
    try:
        with source.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
    except OSError:
        return ""
    value = digest.hexdigest()
    with _SFX_VARIANT_CACHE_LOCK:
        _SFX_VARIANT_DIGEST_CACHE[key] = value
        if len(_SFX_VARIANT_DIGEST_CACHE) > 1024:
            _SFX_VARIANT_DIGEST_CACHE.pop(
                next(iter(_SFX_VARIANT_DIGEST_CACHE))
            )
    return value


def _sfx_pitch_offset_pct(variant_index: int) -> float:
    index = max(1, int(variant_index))
    if index <= len(_SFX_PITCH_OFFSETS_PCT):
        return float(_SFX_PITCH_OFFSETS_PCT[index - 1])
    magnitude = round(3.0 + ((index * 7) % 61) * 0.05, 2)
    sign = 1.0 if index % 2 else -1.0
    return sign * magnitude


def _sfx_variant_is_valid(path: Path) -> bool:
    """Return True only for a complete 48 kHz stereo 16-bit WAV."""
    try:
        if not path.is_file() or path.stat().st_size <= 44:
            return False
        with wave.open(str(path), "rb") as reader:
            return (
                reader.getnchannels() == 2
                and reader.getsampwidth() == 2
                and reader.getframerate() == 48000
                and reader.getnframes() > 0
            )
    except (OSError, wave.Error, EOFError):
        return False


def _ensure_sfx_pitch_variant(
    source: Path,
    variant_index: int,
    *,
    output: Path,
    shared_cache_dir: str | Path | None,
) -> Path | None:
    """Create/reuse a deterministic pitch/tempo + subtle EQ SFX WAV."""
    base = Path(source).expanduser()
    if not base.is_file():
        return None
    digest = _sfx_source_digest(base)
    if not digest:
        return None
    pitch_pct = _sfx_pitch_offset_pct(variant_index)
    sign = "p" if pitch_pct >= 0 else "m"
    pitch_tag = f"{sign}{abs(pitch_pct):04.2f}".replace(".", "_")
    stem = re.sub(
        r"[^a-zA-Z0-9_-]+", "-", base.stem or "sfx"
    ).strip("-_")[:48] or "sfx"
    cache_dir = _sfx_variant_cache_dir(output, shared_cache_dir)
    cache_dir.mkdir(parents=True, exist_ok=True)
    destination = cache_dir / (
        f"{stem}__vf_{pitch_tag}_v{variant_index:02d}_{digest[:8]}.wav"
    )
    if _sfx_variant_is_valid(destination):
        return destination.resolve()
    factor = 1.0 + pitch_pct / 100.0
    eq_frequencies = _SFX_VARIANT_EQ_FREQUENCIES_HZ
    eq_frequency = eq_frequencies[
        (max(1, int(variant_index)) - 1) % len(eq_frequencies)
    ]
    eq_sign = 1.0 if int(variant_index) % 2 else -1.0
    eq_gain = round(
        eq_sign * (0.55 + 0.10 * ((max(1, int(variant_index)) - 1) % 4)),
        2,
    )
    audio_filter = (
        "aresample=48000,"
        f"asetrate={48000.0 * factor:.6f},"
        "aresample=48000,"
        f"equalizer=f={eq_frequency}:t=q:w=0.9:g={eq_gain:.2f}"
    )
    temporary = destination.with_name(
        f".{destination.name}.{uuid4().hex}.tmp.wav"
    )
    try:
        run_ffmpeg_safe(
            [
                find_ffmpeg(),
                "-y",
                "-i",
                str(base),
                "-af",
                audio_filter,
                "-vn",
                "-ac",
                "2",
                "-ar",
                "48000",
                "-c:a",
                "pcm_s16le",
                str(temporary),
            ],
            timeout=120.0,
            stage="vf_audio_sfx_pitch_variant",
        )
        if not _sfx_variant_is_valid(temporary):
            return None
        os.replace(temporary, destination)
        return destination.resolve()
    except (CoreMediaError, OSError, ValueError):
        return None
    finally:
        temporary.unlink(missing_ok=True)


def _make_sfx_variant_candidate(
    base_entry: Mapping[str, Any],
    base_path: Path,
    variant_index: int,
    *,
    output: Path,
    shared_cache_dir: str | Path | None,
) -> tuple[str, Path, dict[str, Any]] | None:
    variant_path = _ensure_sfx_pitch_variant(
        base_path,
        variant_index,
        output=output,
        shared_cache_dir=shared_cache_dir,
    )
    if variant_path is None:
        return None
    variant_key = os.path.normcase(str(variant_path.resolve()))
    entry = dict(base_entry)
    entry["local_path"] = str(variant_path.resolve())
    entry["_resolved_local"] = str(variant_path.resolve())
    entry["_is_variant"] = True
    entry["_variant_index"] = int(variant_index)
    entry["peak_frame_ms"] = None
    return variant_key, variant_path.resolve(), entry


def _rotate_sfx_placements(
    resolved_sfx: Sequence[tuple[SfxPlacement, Path]],
    *,
    catalog: Mapping[str, Mapping[str, Any]],
    output: Path,
    bases: Sequence[Path] = (),
    shared_cache_dir: str | Path | None = None,
) -> list[tuple[SfxPlacement, Path]]:
    """Rotate SFX with a strict global reuse cap ``<= MAX_SFX_REUSES``.

    A single physical file is never selected more than three times across
    the entire project, including when placements carry an explicit
    ``local_path`` or when different categories share compatible files.
    Rotation first uses same-category catalog/pool alternatives, then
    compatible categories, and finally deterministic pitch/tempo + subtle
    EQ WAV variants in the shared cache.
    """
    if not resolved_sfx:
        return []
    alternatives = _sfx_alternatives_by_category(
        catalog=catalog,
        output=output,
        bases=bases,
    )
    categories = [
        _infer_sfx_category(
            placement_category=placement.category,
            display_text=" ".join(
                [Path(local).stem, placement.title, placement.reason]
            ),
        )
        for placement, local in resolved_sfx
    ]
    category_indexes: dict[str, list[int]] = {}
    for index, category in enumerate(categories):
        category_indexes.setdefault(category or "whoosh", []).append(index)
    result = list(resolved_sfx)
    catalog_by_resolved: dict[str, dict[str, Any]] = {}
    for entries in alternatives.values():
        for entry in entries:
            key = os.path.normcase(
                str(
                    Path(
                        str(
                            entry.get("_resolved_local")
                            or entry["local_path"]
                        )
                    ).resolve()
                )
            )
            catalog_by_resolved.setdefault(key, entry)

    global_counts: dict[str, int] = {}
    global_last_used: dict[str, int] = {}
    reserved_variant_keys: set[str] = set()
    sequence_counter = 0

    def _remaining_capacity(key: str) -> int:
        return max(0, MAX_SFX_REUSES - global_counts.get(key, 0))

    def _group_capacity(
        candidates: Sequence[tuple[str, Path, dict[str, Any]]],
    ) -> int:
        return sum(
            _remaining_capacity(key) for key, _path, _entry in candidates
        )

    def _append_variant_candidate(
        base_files: list[tuple[str, Path, dict[str, Any]]],
        variant_counts: dict[str, int],
        attempts_state: dict[str, int],
        files: list[tuple[str, Path, dict[str, Any]]],
        seen_files: set[str],
    ) -> bool:
        if not base_files:
            return False
        for _ in range(max(8, len(base_files) * 4)):
            attempt_index = attempts_state.get("attempts", 0)
            base_key, base_path, base_entry = base_files[
                attempt_index % len(base_files)
            ]
            attempts_state["attempts"] = attempt_index + 1
            next_index = variant_counts.get(base_key, 0) + 1
            for _ in range(32):
                variant_counts[base_key] = next_index
                candidate = _make_sfx_variant_candidate(
                    base_entry,
                    base_path,
                    next_index,
                    output=output,
                    shared_cache_dir=shared_cache_dir,
                )
                next_index += 1
                if candidate is None:
                    break
                variant_key, variant_path, variant_entry = candidate
                if (
                    variant_key in seen_files
                    or variant_key in reserved_variant_keys
                ):
                    continue
                reserved_variant_keys.add(variant_key)
                seen_files.add(variant_key)
                files.append((variant_key, variant_path, variant_entry))
                return True
        return False

    for category, indexes in category_indexes.items():
        files: list[tuple[str, Path, dict[str, Any]]] = []
        seen_files: set[str] = set()

        def _add_candidate(
            key: str,
            path: Path,
            entry: dict[str, Any],
            *,
            seen: set[str] = seen_files,
            target: list[tuple[str, Path, dict[str, Any]]] = files,
        ) -> None:
            if key in seen:
                return
            seen.add(key)
            target.append((key, path, entry))

        for index in indexes:
            placement, local = resolved_sfx[index]
            resolved = local.resolve()
            key = os.path.normcase(str(resolved))
            if key in seen_files:
                continue
            entry = catalog_by_resolved.get(key)
            if entry is None:
                raw_local_path = str(placement.local_path or resolved)
                entry = {
                    "candidate_id": placement.candidate_id or "",
                    "local_path": raw_local_path,
                    "title": placement.title,
                    "provider": placement.provider,
                    "creator": placement.creator,
                    "license": placement.license,
                    "license_version": placement.license_version,
                    "source_url": placement.source_url,
                    "asset_id": placement.vault_asset_id,
                    "peak_frame_ms": placement.peak_frame_ms or 0,
                    "gain_jitter_db": placement.gain_jitter_db,
                    "_resolved_local": str(resolved),
                }
            _add_candidate(key, resolved, entry)
        for entry in alternatives.get(category, []):
            resolved = Path(
                str(entry.get("_resolved_local") or entry["local_path"])
            ).resolve()
            _add_candidate(
                os.path.normcase(str(resolved)),
                resolved,
                entry,
            )
        if _group_capacity(files) < len(indexes):
            for compat_category in _SFX_COMPATIBLE_CATEGORIES.get(
                category, ()
            ):
                if compat_category == category:
                    continue
                for entry in alternatives.get(compat_category, []):
                    resolved = Path(
                        str(
                            entry.get("_resolved_local")
                            or entry["local_path"]
                        )
                    ).resolve()
                    compat_entry = dict(entry)
                    compat_entry["_sfx_category"] = compat_category
                    _add_candidate(
                        os.path.normcase(str(resolved)),
                        resolved,
                        compat_entry,
                    )
                if _group_capacity(files) >= len(indexes):
                    break
        base_files = list(files)
        variant_counts: dict[str, int] = {}
        attempts_state: dict[str, int] = {"attempts": 0}
        growth_steps = 0
        growth_budget = max(8, len(indexes) * 2)
        while (
            _group_capacity(files) < len(indexes)
            and growth_steps < growth_budget
        ):
            growth_steps += 1
            if not _append_variant_candidate(
                base_files,
                variant_counts,
                attempts_state,
                files,
                seen_files,
            ):
                break
        if not files:
            continue
        order_index = {
            key: idx for idx, (key, _path, _entry) in enumerate(files)
        }
        for resolved_index in indexes:
            placement, original_local = resolved_sfx[resolved_index]
            original_key = os.path.normcase(str(original_local.resolve()))
            available = [
                item
                for item in files
                if _remaining_capacity(item[0]) > 0
            ]
            retries = 0
            while not available and retries < 4:
                if not _append_variant_candidate(
                    base_files,
                    variant_counts,
                    attempts_state,
                    files,
                    seen_files,
                ):
                    break
                retries += 1
                available = [
                    item
                    for item in files
                    if _remaining_capacity(item[0]) > 0
                ]
            if not available:
                available = list(files)
            chosen = available[0]
            best_score: tuple[int, int, int, int] | None = None
            for item in available:
                item_key = item[0]
                count = global_counts.get(item_key, 0)
                last = global_last_used.get(item_key, -9999)
                distance = sequence_counter - last
                recent_penalty = 0 if distance >= 3 else 1
                original_penalty = 0 if item_key == original_key else 1
                score = (
                    count,
                    recent_penalty,
                    original_penalty,
                    order_index.get(item_key, 0),
                )
                if best_score is None or score < best_score:
                    best_score = score
                    chosen = item
            chosen_key, chosen_path, chosen_entry = chosen
            global_counts[chosen_key] = (
                global_counts.get(chosen_key, 0) + 1
            )
            global_last_used[chosen_key] = sequence_counter
            sequence_counter += 1
            chosen_category = _normalize_sfx_category(
                chosen_entry.get("_sfx_category")
                or chosen_entry.get("category")
            )
            if (
                chosen_key == original_key
                and not chosen_entry.get("_is_variant")
                and not chosen_entry.get("_sfx_category")
            ):
                result[resolved_index] = (placement, chosen_path)
                continue
            raw_asset = chosen_entry.get("asset_id")
            try:
                chosen_asset_id = int(raw_asset or 0)
            except (TypeError, ValueError):
                chosen_asset_id = 0
            if chosen_entry.get("_is_variant"):
                chosen_peak = None
            else:
                raw_peak = chosen_entry.get("peak_frame_ms")
                try:
                    chosen_peak = (
                        int(raw_peak)
                        if raw_peak is not None
                        else placement.peak_frame_ms
                    )
                except (TypeError, ValueError):
                    chosen_peak = placement.peak_frame_ms
            raw_jitter = chosen_entry.get("gain_jitter_db")
            try:
                chosen_jitter = (
                    max(-2.0, min(2.0, float(raw_jitter)))
                    if raw_jitter is not None
                    else placement.gain_jitter_db
                )
            except (TypeError, ValueError):
                chosen_jitter = placement.gain_jitter_db
            source_url = _clean_source_url(chosen_entry.get("source_url"))
            update: dict[str, Any] = {
                "candidate_id": str(
                    chosen_entry.get("candidate_id") or ""
                ),
                "local_path": str(chosen_path.resolve()),
                "vault_asset_id": chosen_asset_id,
                "title": str(
                    chosen_entry.get("title") or placement.title
                ),
                "provider": str(
                    chosen_entry.get("provider") or placement.provider
                ),
                "creator": str(
                    chosen_entry.get("creator") or placement.creator
                ),
                "license": str(
                    chosen_entry.get("license") or placement.license
                ),
                "license_version": str(
                    chosen_entry.get("license_version")
                    or placement.license_version
                ),
                "source_url": source_url or placement.source_url,
                "peak_frame_ms": chosen_peak,
                "gain_jitter_db": chosen_jitter,
            }
            if chosen_category:
                update["category"] = chosen_category
            updated = placement.model_copy(update=update)
            result[resolved_index] = (updated, chosen_path)
    return result

def _sfx_repeated_file_warnings(
    resolved_sfx: Sequence[tuple[SfxPlacement, Path]],
    *,
    catalog: Mapping[str, Mapping[str, Any]],
    output: Path,
    bases: Sequence[Path],
    edited_duration: float,
) -> list[str]:
    """Warn when any physical SFX file exceeds ``MAX_SFX_REUSES`` uses."""
    _ = catalog, output, bases, edited_duration
    counts: dict[str, int] = {}
    labels: dict[str, str] = {}
    for _placement, local in resolved_sfx:
        key = os.path.normcase(str(local.resolve()))
        counts[key] = counts.get(key, 0) + 1
        labels.setdefault(key, Path(local).name)
    warnings: list[str] = []
    for key, count in counts.items():
        if count <= MAX_SFX_REUSES:
            continue
        warnings.append(
            f"audio_sfx_repeated_same_file:"
            f"{labels.get(key, Path(key).name)}:{count}x"
        )
    return warnings


def compute_sfx_aligned_start(
    visual_start_sec: float,
    visual_peak_frame_ms: int,
    sfx_peak_frame_ms: int,
) -> tuple[float, float]:
    """Return ``(aligned_start_sec, source_in_adjust_sec)``.

    Formula: ``visual_start + (visual_peak_ms - sfx_peak_ms) / 1000``;
    negative starts clamp deterministically to ``0.0`` and the
    overshoot becomes a ``source_in_sec`` trim into the SFX file.
    """
    raw = (
        float(visual_start_sec) + (float(visual_peak_frame_ms) - float(sfx_peak_frame_ms)) / 1000.0
    )
    if raw < 0.0:
        return 0.0, round(-raw, 6)
    return raw, 0.0


def apply_audio_project(
    *,
    output_dir: Path,
    job_state_path: Path | None = None,
    video_path: Path | None = None,
    transcript_path: Path | None = None,
    music: Sequence[MusicPlacement | dict[str, Any]] = (),
    music_tracks: Sequence[MusicPlacement | dict[str, Any]] | None = None,
    crossfade_sec: float = 2.0,
    sfx: Sequence[SfxPlacement | dict[str, Any]] = (),
    voice_polish: VoicePolishPreset | None = None,
    ducking_mode: DuckingMode | None = None,
    normalize_dialogue: bool = True,
    dialogue_target_lufs: float = -16.0,
    dialogue_mode: DialogueNormMode = "auto",
    dialogue_gain_db_override: float | None = None,
    generate_review_html: bool = True,
    project_name: str = "",
    vault_data_dir: str | Path | None = None,
    vault_runner: object | None = None,
    record_vault_use: bool = True,
    shared_cache_dir: str | Path | None = None,
) -> AudioApplyResult:
    """Apply dialogue gain, ducked music and SFX to a Kdenlive envelope."""
    _apply_started = time.perf_counter()
    configure_clean_cli()
    if job_state_path is None and video_path is None:
        raise ValueError("missing_audio_input")
    parsed_music = [
        item if isinstance(item, MusicPlacement) else MusicPlacement.model_validate(item)
        for item in music
    ]
    if music_tracks is not None:
        parsed_music = [
            item if isinstance(item, MusicPlacement) else MusicPlacement.model_validate(item)
            for item in music_tracks
        ]
    parsed_sfx = [
        item if isinstance(item, SfxPlacement) else SfxPlacement.model_validate(item)
        for item in sfx
    ]
    explicit_music_tracks = music_tracks is not None
    output = Path(output_dir)
    for placement in [*parsed_music, *parsed_sfx]:
        if not placement.local_path:
            continue
        _resolve_local(placement.local_path, output)
    output.mkdir(parents=True, exist_ok=True)

    transcript: EditedTranscript
    original_job_dir: Path | None = None
    if job_state_path is not None:
        original_job_dir = Path(job_state_path).expanduser().parent
        job_path = _prepare_job_copy(Path(job_state_path), output)
        job = read_json_model(job_path, JobState)
        transcript = _load_transcript(
            job,
            job_path,
            Path(transcript_path) if transcript_path else None,
            original_job_dir=original_job_dir,
            output=output,
        )
    else:
        video = Path(str(video_path)).expanduser().resolve()
        job, job_path, transcript = _standalone_job(
            output,
            video,
            Path(transcript_path) if transcript_path else None,
        )
    channel_profile = resolve_job_profile(job)
    if voice_polish is None:
        voice_polish = channel_profile.voice_polish
    if ducking_mode is None:
        ducking_mode = channel_profile.ducking_mode
    _voice_only_profile = not channel_profile.music_enabled and not channel_profile.sfx_enabled
    audio_envelope = _load_audio_envelope_with_fallback(
        job,
        job_path,
        original_job_dir=original_job_dir,
        output=output,
    )
    catalog_bases = [output, job_path.parent]
    if original_job_dir is not None:
        catalog_bases.append(original_job_dir)
    catalog = _load_audio_catalogs(catalog_bases)
    parsed_music = [
        _derive_music_asset_id(_resolve_music_candidate(placement, catalog, output), index)
        for index, placement in enumerate(parsed_music)
    ]
    parsed_sfx = [_resolve_sfx_candidate(placement, catalog, output) for placement in parsed_sfx]
    base = _load_base_timeline(job, job_path)
    profile = base.profile
    edited_duration = float(transcript.edited_duration_sec)
    if edited_duration <= 0:
        edited_duration = float(base.edited_duration_sec)
    auto_music_rotation = False
    auto_eligible = (
        not explicit_music_tracks
        and channel_profile.music_enabled
        and edited_duration >= _MUSIC_AUTO_ROTATION_MIN_SEC
        and (
            not parsed_music
            or (len(parsed_music) == 1 and parsed_music[0].approved)
        )
    )
    if auto_eligible:
        pool: list[MusicPlacement] = []
        seen_music_paths: set[str] = set()

        def _append_music_candidate(candidate: MusicPlacement) -> None:
            if not candidate.approved:
                return
            local = _resolve_music_asset_path(
                candidate.local_path,
                output=output,
                bases=catalog_bases,
            )
            if local is None or not _valid_music_candidate_file(local):
                return
            path_key = os.path.normcase(str(local))
            if path_key in seen_music_paths:
                return
            seen_music_paths.add(path_key)
            pool.append(candidate.model_copy(update={"local_path": str(local)}))

        for placement in parsed_music:
            _append_music_candidate(placement)
        for candidate in _catalog_music_candidates(
            catalog,
            output=output,
            bases=catalog_bases,
        ):
            _append_music_candidate(candidate)
        if len(pool) < 2:
            for candidate in _vault_music_candidates(
                vault_data_dir=vault_data_dir,
                vault_runner=vault_runner,
                output=output,
                bases=catalog_bases,
            ):
                _append_music_candidate(candidate)
        if len(pool) >= 2:
            parsed_music = _auto_rotated_music_placements(
                pool,
                edited_duration=edited_duration,
                crossfade_sec=float(crossfade_sec),
            )
            auto_music_rotation = True
        elif len(pool) == 1 and not parsed_music:
            parsed_music = _auto_rotated_music_placements(
                pool,
                edited_duration=edited_duration,
                crossfade_sec=float(crossfade_sec),
            )
    if (
        not parsed_music
        and not parsed_sfx
        and not normalize_dialogue
        and dialogue_gain_db_override is None
        and dialogue_mode != "normalized_wav"
        and not _voice_only_profile
    ):
        raise ValueError("empty_audio_plan")
    resolved_music = [
        (placement, _resolve_local(placement.local_path, output)) for placement in parsed_music
    ]
    resolved_sfx = [
        (placement, _resolve_local(placement.local_path, output)) for placement in parsed_sfx
    ]
    resolved_sfx = _rotate_sfx_placements(
        resolved_sfx,
        catalog=catalog,
        output=output,
        bases=catalog_bases,
        shared_cache_dir=shared_cache_dir,
    )
    parsed_sfx = [placement for placement, _local in resolved_sfx]

    visual_events = _load_visual_events(job, job_path)
    measured_lufs: float | None = None
    true_peak_dbtp: float | None = None
    use_normalized_wav = False
    _dialogue_started = time.perf_counter()
    if dialogue_gain_db_override is not None:
        dialogue_gain_db = float(dialogue_gain_db_override)
        if dialogue_mode == "normalized_wav":
            use_normalized_wav = True
    elif (
        dialogue_mode == "normalized_wav"
        or (
            dialogue_mode == "auto"
            and normalize_dialogue
            and voice_polish != "off"
        )
    ):
        # build_normalized_dialogue_wav measures/sets both loudness fields
        # in its own two-pass flow, so the extra loudnorm probe is redundant.
        dialogue_gain_db = 0.0
        use_normalized_wav = True
    elif normalize_dialogue:
        info = measure_dialogue_gain_db(
            base,
            target_lufs=dialogue_target_lufs,
        )
        dialogue_gain_db = float(info.get("dialogue_gain_db") or 0.0)
        raw_measured = info.get("measured_lufs")
        measured_lufs = float(raw_measured) if raw_measured is not None else None
        raw_peak = info.get("true_peak_dbtp")
        true_peak_dbtp = float(raw_peak) if raw_peak is not None else None
        if dialogue_mode == "auto" and measured_lufs is not None:
            projected = measured_lufs + dialogue_gain_db
            if dialogue_target_lufs - projected > 1.5:
                use_normalized_wav = True
    else:
        dialogue_gain_db = 0.0

    if use_normalized_wav:
        dialogue_mode_used = "normalized_wav"
    elif normalize_dialogue or dialogue_gain_db_override is not None:
        dialogue_mode_used = "track_gain"
    else:
        dialogue_mode_used = "off"

    for placement in parsed_sfx:
        if placement.at_sec >= edited_duration:
            raise ValueError("sfx_out_of_bounds")
    for placement in parsed_music:
        if placement.start_sec >= edited_duration:
            raise ValueError("music_out_of_bounds")

    breath_points_sec: list[float] = []
    _layout2_audio = int(getattr(job, "layout_version", 1) or 1) >= 2
    _layout_audio = ensure_project_layout(output) if _layout2_audio else None
    assets_dir = (
        _layout_audio.audio_dir if _layout_audio is not None else output / "assets" / "audio"
    )
    assets_dir.mkdir(parents=True, exist_ok=True)
    _music_tiled_cache_dir: Path | None = None
    if not is_shared_cache_disabled():
        try:
            _music_tiled_cache_dir = (
                _audio_shared_cache_root(output, shared_cache_dir)
                / "music_tiled"
            )
        except OSError:
            _music_tiled_cache_dir = None

    dialogue_wav_path_str = ""
    if use_normalized_wav:
        dialogue_dest = assets_dir / "dialogue_a1_norm.wav"
        built = build_normalized_dialogue_wav(
            base,
            dialogue_dest,
            target_lufs=dialogue_target_lufs,
            true_peak_dbtp=-1.5,
            voice_polish=voice_polish,
            shared_cache_dir=shared_cache_dir,
        )
        dialogue_wav_path_str = str(dialogue_dest.resolve())
        raw_measured = built.get("measured_lufs")
        if raw_measured is not None:
            measured_lufs = float(raw_measured)
        raw_peak = built.get("true_peak_dbtp")
        if raw_peak is not None:
            true_peak_dbtp = float(raw_peak)
        dialogue_gain_db = 0.0
        if (
            measured_lufs is None
            or not math.isfinite(float(measured_lufs))
            or true_peak_dbtp is None
            or not math.isfinite(float(true_peak_dbtp))
        ):
            fast_lufs, fast_peak = _measure_dialogue_wav_fast(dialogue_dest)
            if fast_lufs is not None:
                measured_lufs = fast_lufs
            if fast_peak is not None:
                true_peak_dbtp = fast_peak
        if normalize_dialogue and not _dialogue_is_silent(measured_lufs):
            if not _dialogue_loudness_conforms(measured_lufs, true_peak_dbtp):
                adjusted_lufs, adjusted_peak = _adjust_dialogue_wav_loudness(
                    dialogue_dest,
                    measured_lufs=measured_lufs,
                    target_lufs=dialogue_target_lufs,
                )
                if adjusted_lufs is not None:
                    measured_lufs = adjusted_lufs
                if adjusted_peak is not None:
                    true_peak_dbtp = adjusted_peak
        try:
            normalized_envelope = build_audio_envelope_from_wav(dialogue_dest)
        except (OSError, ValueError, wave.Error):
            normalized_envelope = None
        if normalized_envelope is not None:
            audio_envelope = normalized_envelope
            state_dir = (
                _layout_audio.state_dir
                if _layout_audio is not None
                else job_path.parent
            )
            state_dir.mkdir(parents=True, exist_ok=True)
            envelope_path = state_dir / "edited_audio_envelope.json"
            write_json_atomic(envelope_path, audio_envelope)
            job = job.model_copy(
                update={
                    "audio_envelope_path": str(envelope_path.resolve()),
                }
            )
            write_json_atomic(job_path, job)
    dialogue_sec = round(time.perf_counter() - _dialogue_started, 3)
    speech_intervals = build_speech_intervals(
        transcript,
        merge_pause_sec=(0.22 if ducking_mode == "tight_adaptive" else 0.40),
        audio_envelope=audio_envelope,
    )

    if use_normalized_wav:
        effective_lufs = measured_lufs
    elif measured_lufs is not None and normalize_dialogue and dialogue_gain_db_override is None:
        effective_lufs = round(measured_lufs + dialogue_gain_db, 2)
    else:
        effective_lufs = None
    target_reached = True
    if normalize_dialogue and dialogue_gain_db_override is None:
        if use_normalized_wav or measured_lufs is not None:
            if _dialogue_is_silent(measured_lufs):
                if not use_normalized_wav and measured_lufs is not None:
                    dialogue_gain_db = 0.0
                    effective_lufs = round(float(measured_lufs), 2)
                target_reached = False
            elif not use_normalized_wav:
                projected_peak = (
                    round(true_peak_dbtp + dialogue_gain_db, 2)
                    if true_peak_dbtp is not None
                    and math.isfinite(float(true_peak_dbtp))
                    else None
                )
                if not _dialogue_loudness_conforms(effective_lufs, projected_peak):
                    target_gain = dialogue_target_lufs - measured_lufs
                    peak_cap = (
                        -1.5 - true_peak_dbtp
                        if true_peak_dbtp is not None
                        and math.isfinite(float(true_peak_dbtp))
                        else _DIALOGUE_SAFE_GAIN_MAX_DB
                    )
                    adjusted_gain = round(
                        max(
                            _DIALOGUE_SAFE_GAIN_MIN_DB,
                            min(
                                _DIALOGUE_SAFE_GAIN_MAX_DB,
                                target_gain,
                                peak_cap,
                            ),
                        ),
                        2,
                    )
                    dialogue_gain_db = adjusted_gain
                    effective_lufs = round(measured_lufs + dialogue_gain_db, 2)
                    projected_peak = (
                        round(true_peak_dbtp + dialogue_gain_db, 2)
                        if true_peak_dbtp is not None
                        and math.isfinite(float(true_peak_dbtp))
                        else None
                    )
                if projected_peak is not None:
                    true_peak_dbtp = projected_peak
                target_reached = _dialogue_loudness_conforms(
                    effective_lufs,
                    true_peak_dbtp,
                )
            else:
                target_reached = _dialogue_loudness_conforms(
                    effective_lufs,
                    true_peak_dbtp,
                )
        elif dialogue_mode_used != "off":
            target_reached = False
    warnings: list[str] = []
    if not target_reached:
        warnings.append("dialogue_lufs_target_not_reached")
    warnings.extend(
        _sfx_repeated_file_warnings(
            resolved_sfx,
            catalog=catalog,
            output=output,
            bases=catalog_bases,
            edited_duration=edited_duration,
        )
    )

    entries: list[AssetEntry] = []
    review_items: list[ReviewItem] = []
    used_ids: set[str] = set()

    music_block_spans: dict[int, tuple[float, float]] = {}
    _multi_track_playlist = bool(
        len(resolved_music) >= 2
        and (
            music_tracks is not None
            or auto_music_rotation
            or _music_spans_contiguous(resolved_music, edited_duration)
        )
    )
    if _multi_track_playlist:
        if auto_music_rotation:
            for _idx, (placement, _loc) in enumerate(resolved_music):
                _span_start = max(0.0, float(placement.start_sec))
                _span_end = (
                    float(placement.end_sec)
                    if placement.end_sec != 0.0
                    else edited_duration
                )
                music_block_spans[_idx] = (
                    _span_start,
                    min(edited_duration, _span_end),
                )
        else:
            explicit_spans = _explicit_music_block_spans(
                resolved_music,
                edited_duration,
            )
            if explicit_spans is not None:
                music_block_spans = explicit_spans
            else:
                _total_start = min(float(pl.start_sec) for pl, _loc in resolved_music)
                _total_end = max(
                    float(pl.end_sec) if pl.end_sec != 0.0 else edited_duration
                    for pl, _loc in resolved_music
                )
                _total_end = min(_total_end, edited_duration)
                _track_span = max(0.0, _total_end - _total_start) / len(resolved_music)
                for _idx in range(len(resolved_music)):
                    _span_start = _total_start + _idx * _track_span
                    _span_end = (
                        _total_end
                        if _idx == len(resolved_music) - 1
                        else _span_start + _track_span
                    )
                    music_block_spans[_idx] = (_span_start, _span_end)
    overlapping_music_spans = any(
        float(resolved_music[index - 1][0].end_sec) > 0.0
        and float(resolved_music[index][0].start_sec)
        < float(resolved_music[index - 1][0].end_sec) - 0.05
        for index in range(1, len(resolved_music))
    )
    _music_started = time.perf_counter()
    music_uids = [
        _unique_id(placement.asset_id, used_ids)
        for placement, _local in resolved_music
    ]
    music_cancel = threading.Event()

    def _prepare_music_job(
        item: tuple[int, MusicPlacement, Path, str],
    ) -> tuple[int, Path, Any]:
        if music_cancel.is_set():
            raise RuntimeError("music_prepare_cancelled")
        music_index, placement, local, uid = item
        prepared, probe = _prepare_music_file(
            local,
            assets_dir / f"{uid}.wav",
            dialogue_target_lufs,
            shared_cache_dir=shared_cache_dir,
        )
        music_index = int(music_index)
        return music_index, prepared, probe

    music_jobs = [
        (music_index, placement, local, music_uids[music_index])
        for music_index, (placement, local) in enumerate(resolved_music)
    ]
    music_prepared: dict[int, tuple[Path, Any]] = {}
    if len(music_jobs) <= 1:
        for item in music_jobs:
            music_index, music_path, music_probe = _prepare_music_job(item)
            music_prepared[music_index] = (music_path, music_probe)
    elif music_jobs:
        music_results = run_parallel_ordered(
            music_jobs,
            _prepare_music_job,
            limit=3,
        )
        for music_index, music_path, music_probe in music_results:
            music_prepared[int(music_index)] = (music_path, music_probe)

    global_duck_cache: dict[tuple[float, float], list[dict[str, object]]] = {}

    def _global_duck_keyframes(
        base_gain_db: float,
        duck_gain_db: float,
    ) -> list[dict[str, object]]:
        cache_key = (round(float(base_gain_db), 4), round(float(duck_gain_db), 4))
        cached = global_duck_cache.get(cache_key)
        if cached is not None:
            return cached
        generated = build_ducking_keyframes(
            0.0,
            max(0.001, float(edited_duration)),
            speech_intervals,
            fps_num=profile.fps_num,
            fps_den=profile.fps_den,
            base_gain_db=base_gain_db,
            duck_gain_db=duck_gain_db,
            ducking_mode=ducking_mode,
            breath_points_sec=breath_points_sec,
            audio_envelope=audio_envelope,
        )
        global_duck_cache[cache_key] = generated
        return generated

    for music_index, (placement, _local) in enumerate(resolved_music):
        uid = music_uids[music_index]
        music_path, music_probe = music_prepared[music_index]
        if music_index in music_block_spans:
            start_sec, end_sec = music_block_spans[music_index]
        else:
            start_sec = float(placement.start_sec)
            end_sec = (
                float(placement.end_sec)
                if placement.end_sec != 0.0
                else edited_duration
            )
            end_sec = min(end_sec, edited_duration)
        block_duration = max(0.0, end_sec - start_sec)
        if placement.loop and block_duration > 0.0:
            if float(music_probe.duration_sec) < block_duration - 1e-6:
                continuous_path = _render_continuous_music_wav(
                    music_path,
                    assets_dir / f"{uid}_tiled.wav",
                    duration_sec=block_duration,
                    crossfade_sec=1.5,
                    cache_dir=_music_tiled_cache_dir,
                )
                with wave.open(str(continuous_path), "rb") as reader:
                    rendered_duration = reader.getnframes() / float(
                        reader.getframerate()
                    )
                music_path = continuous_path
                music_probe = music_probe.model_copy(
                    update={
                        "path": str(continuous_path),
                        "duration_sec": rendered_duration,
                    }
                )
        elif not placement.loop and block_duration > 0.0:
            end_sec = min(
                end_sec,
                start_sec + float(music_probe.duration_sec),
            )
            block_duration = max(0.0, end_sec - start_sec)
        if block_duration <= 0.0:
            continue
        if auto_music_rotation or overlapping_music_spans:
            fade_in_sec = placement.fade_in_sec
            fade_out_sec = placement.fade_out_sec
        elif _multi_track_playlist:
            switch_fade = min(
                0.35,
                max(0.0, float(crossfade_sec)) / 2.0,
            )
            if switch_fade <= 0.0 and float(crossfade_sec) > 0.0:
                switch_fade = 0.35
            fade_in_sec = (
                placement.fade_in_sec
                if music_index == 0
                else switch_fade
            )
            fade_out_sec = (
                placement.fade_out_sec
                if music_index == len(resolved_music) - 1
                else switch_fade
            )
        else:
            fade_in_sec = placement.fade_in_sec
            fade_out_sec = placement.fade_out_sec
        fade_in_sec = _clean_music_fade_seconds(fade_in_sec)
        fade_out_sec = _clean_music_fade_seconds(fade_out_sec)
        effective_base_gain = max(
            -48.0,
            min(
                0.0,
                float(placement.base_gain_db)
                + float(getattr(placement, "gain_jitter_db", 0.0)),
            ),
        )
        global_keyframes = _global_duck_keyframes(
            effective_base_gain,
            float(placement.duck_gain_db),
        )
        keyframes = slice_keyframes_for_clip(
            global_keyframes,
            start_sec,
            end_sec,
            fps_num=profile.fps_num,
            fps_den=profile.fps_den,
            base_gain_db=effective_base_gain,
        )
        music_timing = AssetTimingMeta(
            duration_ms=int(round(block_duration * 1000.0)),
            peak_frame_ms=0,
            aspect=_aspect_preset_for_profile(profile),
            has_alpha=False,
            content_hash="",
        )
        entries.append(
            AssetEntry(
                asset_id=_segment_id(uid, 0, 1),
                stage="audio",
                kind="music",
                path=str(music_path),
                start_sec=start_sec,
                end_sec=end_sec,
                duration_sec=block_duration,
                provider=placement.provider,
                creator=placement.creator,
                license=placement.license,
                license_version=placement.license_version,
                source_url=_clean_source_url(placement.source_url),
                approved=placement.approved,
                meta={
                    "source_in_frame": 0,
                    "asset_duration_frames": _asset_frames(
                        float(music_probe.duration_sec),
                        profile,
                    ),
                    "sample_rate": music_probe.sample_rate,
                    "channels": music_probe.channels,
                    "fade_in_frames": _frames(fade_in_sec, profile),
                    "fade_out_frames": _frames(
                        fade_out_sec,
                        profile,
                    ),
                    "volume_keyframes": keyframes,
                    "timing": music_timing.model_dump(mode="json"),
                    "peak_frame_ms": 0,
                },
            )
        )
        if not any(
            start < end_sec and end > start_sec
            for start, end in speech_intervals
        ):
            warnings.append("music_ducking_no_speech_intervals")
        review_items.append(
            ReviewItem(
                asset_id=uid,
                kind="audio",
                local_path=str(music_path),
                start_sec=start_sec,
                end_sec=end_sec,
                spoken_context="",
                title=placement.title or uid,
                note=(
                    f"music base={effective_base_gain} "
                    f"duck={placement.duck_gain_db} loop={placement.loop}"
                ),
                creator=placement.creator,
                license=placement.license,
                license_version=placement.license_version,
                provider=placement.provider,
                source_url=_clean_source_url(placement.source_url),
            )
        )

    music_sec = round(time.perf_counter() - _music_started, 3)
    _sfx_started = time.perf_counter()
    sfx_uids = [_unique_id(placement.asset_id, used_ids) for placement, _local in resolved_sfx]
    sfx_prepare_keys: list[tuple[str, bool]] = []
    sfx_jobs: dict[tuple[str, bool], tuple[Path, Path, float]] = {}
    for (placement, local), uid in zip(resolved_sfx, sfx_uids, strict=True):
        # SFX preparation is independent of gain/time placement; reuse
        # one prepared WAV per resolved source in the Project Bin.
        gain_normalize = False
        key = (
            os.path.normcase(str(local.resolve())),
            gain_normalize,
        )
        sfx_prepare_keys.append(key)
        max_duration = round(float(placement.max_duration_sec), 3)
        existing = sfx_jobs.get(key)
        if existing is None:
            sfx_jobs[key] = (local, assets_dir / f"{uid}.wav", max_duration)
        elif max_duration > existing[2]:
            sfx_jobs[key] = (existing[0], existing[1], max_duration)
    sfx_cancel = threading.Event()

    def _prepare_sfx_job(
        item: tuple[tuple[str, bool], tuple[Path, Path, float]],
    ) -> tuple[Path, Any, float, float]:
        if sfx_cancel.is_set():
            raise RuntimeError("sfx_prepare_cancelled")
        _key, (src_path, dest_path, max_duration) = item
        prepared_path, _probe = prepare_audio_wav(
            src_path,
            dest_path,
            kind="sfx",
            shared_cache_dir=shared_cache_dir,
        )
        cached_envelope = read_prepared_audio_envelope(
            src_path,
            kind="sfx",
            shared_cache_dir=shared_cache_dir,
        )
        if cached_envelope is not None:
            leading_silence, peak_offset = cached_envelope
        else:
            leading_silence, peak_offset = analyze_sfx_envelope(
                prepared_path
            )
        trim_start = 0.0
        if leading_silence > 0.02:
            trim_start = max(0.0, leading_silence - 0.015)
        source_duration = float(_probe.duration_sec)
        if source_duration > max_duration:
            # Long SFX fallback: extract the peak-centered window
            # (peak - 0.35s .. +max_duration) with short fades.
            peak_sec = trim_start + float(peak_offset)
            win_start = max(0.0, peak_sec - 0.35)
            win_end = min(source_duration, win_start + max_duration)
            fade_out_start = max(win_start, win_end - 0.06)
            trimmed = dest_path.with_name(dest_path.stem + ".trimmed.wav")
            run_ffmpeg_safe(
                [
                    find_ffmpeg(),
                    "-y",
                    "-i",
                    str(prepared_path),
                    "-af",
                    f"atrim=start={win_start:.6f}:end={win_end:.6f},"
                    "asetpts=PTS-STARTPTS,"
                    "afade=t=in:st=0:d=0.02,"
                    f"afade=t=out:st={fade_out_start - win_start:.6f}:d=0.06",
                    "-c:a",
                    "pcm_s16le",
                    str(trimmed),
                ],
                timeout=180.0,
                stage="vf_audio_sfx_trim",
            )
            trimmed.replace(dest_path)
            _lead2, peak2 = analyze_sfx_envelope(dest_path)
            return (
                prepared_path,
                probe_media(dest_path),
                round(float(win_start), 6),
                round(float(peak2), 6),
            )
        if trim_start > 0.0:
            trimmed = dest_path.with_name(dest_path.stem + ".trimmed.wav")
            run_ffmpeg_safe(
                [
                    find_ffmpeg(),
                    "-y",
                    "-i",
                    str(prepared_path),
                    "-af",
                    f"atrim=start={trim_start:.6f},asetpts=PTS-STARTPTS",
                    "-c:a",
                    "pcm_s16le",
                    str(trimmed),
                ],
                timeout=180.0,
                stage="vf_audio_sfx_trim",
            )
            trimmed.replace(dest_path)
        return (
            prepared_path,
            probe_media(dest_path),
            round(float(trim_start), 6),
            round(float(peak_offset), 6),
        )

    sfx_prepared: dict[tuple[str, bool], tuple[Path, Any, float, float]] = {}
    sfx_job_items = list(sfx_jobs.items())
    if len(sfx_job_items) <= 1:
        for item in sfx_job_items:
            sfx_prepared[item[0]] = _prepare_sfx_job(item)
    elif sfx_job_items:
        sfx_results = run_parallel_ordered(
            sfx_job_items,
            _prepare_sfx_job,
            limit=3,
        )
        for item, prepared_result in zip(
            sfx_job_items,
            sfx_results,
            strict=True,
        ):
            sfx_prepared[item[0]] = prepared_result
    sfx_occurrence_by_key: dict[str, int] = {}
    _is_short_output = (
        str(getattr(job, "aspect_preset", "") or "") == "portrait_9_16"
        or profile.height > profile.width
    )
    _min_sfx_gap_sec = 1.5 if _is_short_output else 2.5
    chosen_sfx_spans: list[tuple[float, float, bool]] = []
    emitted_sfx_placements: list[SfxPlacement] = []
    placed_sfx_count = 0
    placed_approved_sfx_count = 0

    def _sfx_bounds(
        candidate_timeline: float,
        candidate_source_in: float,
        probe_obj: Any,
    ) -> tuple[float, float, float]:
        max_source_in = max(0.0, float(probe_obj.duration_sec) - 0.05)
        clamped_source_in = max(
            0.0, min(candidate_source_in, max_source_in)
        )
        available = max(
            0.05, float(probe_obj.duration_sec) - clamped_source_in
        )
        room = max(0.05, edited_duration - candidate_timeline)
        duration_value = max(
            0.05,
            min(
                float(placement.max_duration_sec),
                available,
                room,
            ),
        )
        return (
            clamped_source_in,
            duration_value,
            candidate_timeline + duration_value,
        )

    def _spans_collide(
        candidate_start: float,
        candidate_end: float,
        *,
        strict_gap: bool,
    ) -> list[tuple[float, float, bool]]:
        conflicts: list[tuple[float, float, bool]] = []
        for existing_start, existing_end, existing_event in chosen_sfx_spans:
            overlaps = (
                candidate_start < existing_end - 1e-9
                and candidate_end > existing_start + 1e-9
            )
            if overlaps:
                conflicts.append(
                    (existing_start, existing_end, existing_event)
                )
                continue
            if strict_gap and (
                abs(candidate_start - existing_start)
                < _min_sfx_gap_sec - 1e-9
            ):
                conflicts.append(
                    (existing_start, existing_end, existing_event)
                )
                continue
            if (
                not strict_gap
                and abs(candidate_start - existing_start) < 0.5
            ):
                conflicts.append(
                    (existing_start, existing_end, existing_event)
                )
        return conflicts

    for (placement, _local), uid, sfx_key in zip(
        resolved_sfx,
        sfx_uids,
        sfx_prepare_keys,
        strict=True,
    ):
        prepared, probe, leading_trimmed, peak_offset = sfx_prepared[sfx_key]
        vault_asset_id = _vault_asset_id_for(placement)
        effective_gain = float(placement.gain_db)
        odd_key = (
            f"vault-{vault_asset_id}"
            if vault_asset_id > 0
            else str(placement.candidate_id or _local)
        )
        occurrence = sfx_occurrence_by_key.get(odd_key, 0)
        sfx_occurrence_by_key[odd_key] = occurrence + 1
        explicit_gain = "gain_db" in getattr(placement, "model_fields_set", set())
        if _is_short_output:
            category = _infer_sfx_category(
                placement_category=placement.category,
                display_text=" ".join(
                    [
                        str(placement.title or ""),
                        str(placement.reason or ""),
                        Path(str(placement.local_path or _local)).stem,
                    ]
                ),
            )
            category_gain = _SHORT_SFX_CATEGORY_GAIN_DB.get(category)
            if category_gain is not None:
                effective_gain = category_gain
            jitter = float(placement.gain_jitter_db)
            if abs(jitter) < 1e-9:
                jitter = _deterministic_gain_jitter_db(
                    f"short:{category}:{odd_key}",
                    occurrence,
                )
            jitter = max(-1.5, min(1.5, jitter))
            effective_gain = max(
                -21.0,
                min(-14.0, effective_gain + jitter),
            )
        elif vault_asset_id > 0 or not explicit_gain:
            jitter = float(placement.gain_jitter_db)
            if abs(jitter) < 1e-9:
                jitter = _deterministic_gain_jitter_db(
                    f"asset:{vault_asset_id}" if vault_asset_id > 0 else odd_key,
                    occurrence,
                )
            jitter = max(-1.5, min(1.5, jitter))
            effective_gain = max(-48.0, min(6.0, effective_gain + jitter))
        base_source_in = float(placement.source_in_sec)
        timeline_at = float(placement.at_sec)
        source_in_total = base_source_in
        alignment_meta: dict[str, Any] = {}
        event = _match_visual_event(placement, visual_events)
        sfx_peak_sec = (
            max(0.0, float(placement.peak_frame_ms) / 1000.0)
            if placement.peak_frame_ms is not None
            else max(0.0, float(peak_offset))
        )
        sfx_peak_ms = int(round(sfx_peak_sec * 1000.0))
        if event is not None:
            timeline_at, source_adjust = compute_sfx_aligned_start(
                float(event["start_sec"]),
                int(event["peak_frame_ms"]),
                sfx_peak_ms,
            )
            source_in_total += source_adjust
            alignment_meta = {
                "visual_event_asset_id": str(event["asset_id"]),
                "visual_event_stage": str(event["stage"]),
                "visual_event_start_sec": round(float(event["start_sec"]), 6),
                "visual_event_peak_frame_ms": int(event["peak_frame_ms"]),
                "sfx_peak_frame_ms": sfx_peak_ms,
                "aligned_start_sec": round(float(timeline_at), 6),
                "alignment_source_in_adjust_sec": round(float(source_adjust), 6),
            }
        elif placement.align_peak and placement.category in {
            "whoosh",
            "riser",
            "hit",
            "shutter",
            "sub_drop",
        }:
            timeline_at = max(
                0.0,
                placement.at_sec - min(float(peak_offset), 0.60),
            )
        timeline_at = max(0.0, timeline_at)
        source_in_total, duration_sec, end_sec = _sfx_bounds(
            timeline_at, source_in_total, probe
        )
        strict_gap = (
            _is_short_output
            or event is not None
            or any(span_event for _s, _e, span_event in chosen_sfx_spans)
        )
        conflicts = _spans_collide(
            timeline_at, end_sec, strict_gap=strict_gap
        )
        if conflicts:
            original_timeline_at = timeline_at
            original_event_id = str(
                alignment_meta.get("visual_event_asset_id") or ""
            )
            blocking_start = max(
                conflict_start
                for conflict_start, _conflict_end, _conflict_event in conflicts
            )
            min_candidate = blocking_start + _min_sfx_gap_sec - 1e-9
            relocated: tuple[
                dict[str, Any],
                float,
                float,
                float,
                float,
                float,
            ] | None = None
            for candidate_event in visual_events:
                candidate_start, candidate_adjust = (
                    compute_sfx_aligned_start(
                        float(candidate_event["start_sec"]),
                        int(candidate_event["peak_frame_ms"]),
                        sfx_peak_ms,
                    )
                )
                if candidate_start < min_candidate:
                    continue
                if candidate_start >= edited_duration:
                    continue
                candidate_source_in = base_source_in + candidate_adjust
                (
                    candidate_source_in,
                    candidate_duration,
                    candidate_end,
                ) = _sfx_bounds(
                    candidate_start,
                    candidate_source_in,
                    probe,
                )
                if _spans_collide(
                    candidate_start,
                    candidate_end,
                    strict_gap=True,
                ):
                    continue
                relocated = (
                    candidate_event,
                    candidate_start,
                    candidate_source_in,
                    candidate_adjust,
                    candidate_duration,
                    candidate_end,
                )
                break
            if relocated is None:
                warnings.append("audio_sfx_collision_deduped")
                continue
            (
                event,
                timeline_at,
                source_in_total,
                relocated_adjust,
                duration_sec,
                end_sec,
            ) = relocated
            alignment_meta = {
                "visual_event_asset_id": str(event["asset_id"]),
                "visual_event_stage": str(event["stage"]),
                "visual_event_start_sec": round(
                    float(event["start_sec"]), 6
                ),
                "visual_event_peak_frame_ms": int(
                    event["peak_frame_ms"]
                ),
                "sfx_peak_frame_ms": sfx_peak_ms,
                "aligned_start_sec": round(float(timeline_at), 6),
                "alignment_source_in_adjust_sec": round(
                    float(relocated_adjust), 6
                ),
                "collision_resolved": True,
                "collision_shift_sec": round(
                    float(timeline_at - original_timeline_at), 6
                ),
            }
            if original_event_id:
                alignment_meta[
                    "collision_from_visual_event_asset_id"
                ] = original_event_id
        chosen_sfx_spans.append(
            (
                float(timeline_at),
                float(end_sec),
                bool(alignment_meta.get("visual_event_asset_id")),
            )
        )
        emitted_sfx_placements.append(placement)
        placed_sfx_count += 1
        if placement.approved:
            placed_approved_sfx_count += 1
        source_in_frames = _frames(source_in_total, profile)
        sfx_timing = AssetTimingMeta(
            duration_ms=int(round(duration_sec * 1000.0)),
            peak_frame_ms=int(round(peak_offset * 1000.0)),
            aspect=_aspect_preset_for_profile(profile),
            has_alpha=False,
            content_hash="",
        )
        sfx_meta = {
            "source_in_frame": source_in_frames,
            "source_in_sec": round(source_in_total, 6),
            "asset_duration_frames": _asset_frames(
                float(probe.duration_sec),
                profile,
            ),
            "sample_rate": probe.sample_rate,
            "channels": probe.channels,
            "gain_db": round(effective_gain, 4),
            "leading_silence_trimmed_sec": leading_trimmed,
            "peak_offset_sec": peak_offset,
            "peak_frame_ms": sfx_timing.peak_frame_ms,
            "timing": sfx_timing.model_dump(mode="json"),
            "fade_in_frames": _frames(
                placement.fade_in_sec,
                profile,
            ),
            "fade_out_frames": _frames(
                placement.fade_out_sec,
                profile,
            ),
            "min_sfx_gap_sec": _min_sfx_gap_sec,
            **alignment_meta,
        }
        entries.append(
            AssetEntry(
                asset_id=uid,
                stage="audio",
                kind="sfx",
                path=str(prepared),
                start_sec=float(timeline_at),
                end_sec=end_sec,
                duration_sec=duration_sec,
                provider=placement.provider,
                creator=placement.creator,
                license=placement.license,
                license_version=placement.license_version,
                source_url=_clean_source_url(placement.source_url),
                approved=placement.approved,
                meta=sfx_meta,
            )
        )
        review_items.append(
            ReviewItem(
                asset_id=uid,
                kind="audio",
                local_path=str(prepared),
                start_sec=float(timeline_at),
                end_sec=end_sec,
                spoken_context=placement.reason,
                title=placement.title or uid,
                note=f"sfx gain={round(effective_gain, 4)}",
                creator=placement.creator,
                license=placement.license,
                license_version=placement.license_version,
                provider=placement.provider,
                source_url=_clean_source_url(placement.source_url),
            )
        )

    sfx_sec = round(time.perf_counter() - _sfx_started, 3)
    kdenlive_path, stage_path = resolve_target_kdenlive_path(
        output,
        job,
        project_name=project_name,
        stage="audio",
    )
    if project_name:
        stage_path = None
    manifest = StageManifest(
        stage="audio",
        base_video=job.base_video or job.source_video,
        assets=entries,
        kdenlive_path=str(kdenlive_path.resolve()),
        created_at_utc=datetime.now(UTC).isoformat(),
        meta={
            "dialogue_gain_db": dialogue_gain_db,
            "measured_lufs": measured_lufs,
            "true_peak_dbtp": true_peak_dbtp,
            "effective_lufs": effective_lufs,
            "target_reached": target_reached,
            "target_lufs": dialogue_target_lufs,
            "dialogue_mode": dialogue_mode_used,
            "dialogue_wav_path": dialogue_wav_path_str,
            "dialogue_sec": dialogue_sec,
            "music_sec": music_sec,
            "sfx_sec": sfx_sec,
            "timings_sec": {
                "dialogue_sec": dialogue_sec,
                "music_sec": music_sec,
                "sfx_sec": sfx_sec,
                "total_sec": round(time.perf_counter() - _apply_started, 3),
            },
            "asset_timings": {
                asset.asset_id: asset.meta["timing"]
                for asset in entries
                if isinstance(asset.meta.get("timing"), dict)
            },
            "replay_spec": {
                "output_dir": str(output.resolve()),
                "music": [item.model_dump(mode="json") for item in parsed_music],
                "music_tracks": (
                    [item.model_dump(mode="json") for item in parsed_music]
                    if music_tracks is not None or auto_music_rotation
                    else None
                ),
                "sfx": [item.model_dump(mode="json") for item in parsed_sfx],
                "max_sfx": len(parsed_sfx),
                "crossfade_sec": crossfade_sec,
                "voice_polish": voice_polish,
                "ducking_mode": ducking_mode,
                "normalize_dialogue": normalize_dialogue,
                "dialogue_target_lufs": dialogue_target_lufs,
                "dialogue_mode": dialogue_mode,
                "dialogue_gain_db_override": dialogue_gain_db_override,
                "generate_review_html": generate_review_html,
                "project_name": project_name,
                "shared_cache_dir": (
                    str(shared_cache_dir)
                    if shared_cache_dir is not None
                    else ""
                ),
            },
        },
    )
    manifest_path = (
        _layout_audio.manifests_dir / "audio.json"
        if _layout_audio is not None
        else output / "manifests" / "audio.json"
    )
    with transactional_stage(job_path, manifest_path):
        upsert_stage_manifest(
            job_path,
            manifest,
            manifest_path,
            kdenlive_path=kdenlive_path,
        )
        compile_envelope_kdenlive(job_path, kdenlive_path)
        if stage_path is not None:
            stage_path.parent.mkdir(parents=True, exist_ok=True)
            copy_kdenlive_with_sidecar(kdenlive_path, stage_path)
    vault_asset_ids: list[int] = []
    vault_media_types: dict[int, str] = {}
    for placement in [*parsed_music, *emitted_sfx_placements]:
        vault_id = _vault_asset_id_for(placement)
        if vault_id > 0:
            vault_media_types.setdefault(
                vault_id,
                "music" if placement in parsed_music else "sfx",
            )
            if vault_id not in vault_asset_ids:
                vault_asset_ids.append(vault_id)
    if record_vault_use and vault_asset_ids:
        try:
            vault_adapter.record_use(
                vault_asset_ids,
                media_types=vault_media_types,
                data_dir=vault_data_dir,
                runner=vault_runner,  # type: ignore[arg-type]
            )
        except vault_adapter.VaultAdapterError as exc:
            warnings.append(f"vault_record_use_failed: {exc.code}")

    review_path: Path | None = None
    if generate_review_html and review_items:
        review_path = build_review_html(
            output,
            review_items,
            output_name=(
                "_dados/revisao/review_audio.html"
                if uses_dados_layout(output, job)
                else "review_audio.html"
            ),
            title="vf-audio — Revisão de Áudio",
        )
    approved_count = sum(1 for placement in parsed_music if placement.approved) + (
        placed_approved_sfx_count
    )
    try:
        record_stage_metric(
            output,
            "audio",
            time.perf_counter() - _apply_started,
            {
                "music_count": len(parsed_music),
                "sfx_count": placed_sfx_count,
                "dialogue_sec": dialogue_sec,
                "music_sec": music_sec,
                "sfx_sec": sfx_sec,
            },
        )
    except Exception as exc:  # noqa: BLE001 - reported in warnings
        warnings.append(f"run_metrics_failed: {type(exc).__name__}")
    return AudioApplyResult(
        output_dir=str(output.resolve()),
        kdenlive_path=str(kdenlive_path.resolve()),
        manifest_path=str(manifest_path.resolve()),
        review_html_path=(str(review_path.resolve()) if review_path is not None else ""),
        job_state_path=str(job_path.resolve()),
        music_count=len(parsed_music),
        sfx_count=placed_sfx_count,
        approved_count=approved_count,
        dialogue_gain_db=dialogue_gain_db,
        measured_lufs=measured_lufs,
        true_peak_dbtp=true_peak_dbtp,
        effective_lufs=effective_lufs,
        target_reached=target_reached,
        dialogue_mode_used=dialogue_mode_used,
        dialogue_wav_path=dialogue_wav_path_str,
        warnings=warnings,
        voice_polish=voice_polish,
        ducking_mode=ducking_mode,
    )


def _load_stage_manifest(job: JobState, job_path: Path, stage: str) -> StageManifest | None:
    raw = (job.manifests or {}).get(stage)
    if not raw:
        return None
    manifest_path = _resolve_path(job_path.parent, raw)
    if not manifest_path.is_file():
        return None
    try:
        return read_json_model(manifest_path, StageManifest)
    except ValueError:
        return None


def _numeric_ms(value: Any) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        return max(0, int(round(float(value))))
    except (TypeError, ValueError):
        return None


def _peak_from_mapping(mapping: Any) -> int | None:
    if hasattr(mapping, "model_dump"):
        mapping = mapping.model_dump(mode="json")
    if not isinstance(mapping, dict):
        return None
    for key in ("peak_frame_ms", "event_peak_frame_ms"):
        value = _numeric_ms(mapping.get(key))
        if value is not None:
            return value
    for key in ("timing", "asset_timing", "timing_meta"):
        inner = mapping.get(key)
        if isinstance(inner, dict) or hasattr(inner, "model_dump"):
            value = _peak_from_mapping(inner)
            if value is not None:
                return value
    return None


def _asset_peak_ms(asset: AssetEntry, stage: str) -> int | None:
    meta = asset.meta if isinstance(asset.meta, dict) else {}
    explicit = _peak_from_mapping(meta)
    if explicit is not None:
        return explicit
    raw_path = str(asset.path or "").strip()
    if raw_path:
        sidecar = Path(raw_path).expanduser()
        sidecar = sidecar.with_name(sidecar.name + ".manifest.json")
        if sidecar.is_file():
            try:
                payload = json.loads(sidecar.read_text(encoding="utf-8-sig"))
            except (OSError, ValueError):
                payload = None
            sidecar_peak = _peak_from_mapping(payload)
            if sidecar_peak is not None:
                return sidecar_peak
    if stage == "motion":
        ratio = meta.get("peak_frame_ratio")
        try:
            ratio_value = float(ratio) if ratio is not None else 0.16
        except (TypeError, ValueError):
            ratio_value = 0.16
        ratio_value = max(0.0, min(1.0, ratio_value))
        return int(round(float(asset.duration_sec) * ratio_value * 1000.0))
    return None


def _load_visual_events(
    job: JobState,
    job_path: Path,
) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    for stage in ("motion", "broll"):
        manifest = _load_stage_manifest(job, job_path, stage)
        if manifest is None:
            continue
        manifest_meta = manifest.meta if isinstance(manifest.meta, dict) else {}
        for asset in manifest.assets:
            if not asset.approved:
                continue
            if asset.kind not in {"video", "image", "card"}:
                continue
            peak_ms = _asset_peak_ms(asset, manifest.stage or stage)
            if peak_ms is None:
                for key in ("asset_timings", "timings", "asset_timing"):
                    mapping = manifest_meta.get(key)
                    if isinstance(mapping, dict):
                        candidate = mapping.get(asset.asset_id)
                        peak_ms = _peak_from_mapping(candidate)
                        if peak_ms is not None:
                            break
            if peak_ms is None:
                peak_ms = _peak_from_mapping(manifest_meta)
            if peak_ms is None:
                continue
            events.append(
                {
                    "asset_id": asset.asset_id,
                    "stage": manifest.stage or stage,
                    "start_sec": float(asset.start_sec),
                    "end_sec": float(asset.end_sec),
                    "duration_sec": float(asset.duration_sec),
                    "peak_frame_ms": int(peak_ms),
                }
            )
    events.sort(
        key=lambda item: (
            float(item["start_sec"]),
            0 if item["stage"] == "motion" else 1,
            str(item["asset_id"]),
        )
    )
    return events


def _match_visual_event(
    placement: SfxPlacement,
    events: Sequence[dict[str, Any]],
) -> dict[str, Any] | None:
    if not events or not bool(getattr(placement, "sync_to_visual", True)):
        return None
    requested = str(getattr(placement, "event_asset_id", "") or "").strip()
    if requested:
        for event in events:
            if str(event["asset_id"]) == requested:
                return event
        return None
    at_sec = float(placement.at_sec)
    best: dict[str, Any] | None = None
    best_distance = float("inf")
    for event in events:
        start_sec = float(event["start_sec"])
        peak_sec = float(event["peak_frame_ms"]) / 1000.0
        distance = min(
            abs(at_sec - start_sec),
            abs(at_sec - (start_sec + peak_sec)),
        )
        tolerance = max(1.25, peak_sec + 0.35)
        if distance > tolerance:
            continue
        rank = (
            distance,
            0 if event["stage"] == "motion" else 1,
            str(event["asset_id"]),
        )
        best_rank = (
            best_distance,
            0 if best is not None and best["stage"] == "motion" else 1,
            str(best["asset_id"]) if best is not None else "",
        )
        if best is None or rank < best_rank:
            best = event
            best_distance = distance
    return best


def _sfx_file_key(placement: SfxPlacement) -> str:
    if placement.local_path:
        return os.path.normcase(str(Path(placement.local_path).expanduser().resolve()))
    return f"candidate:{placement.candidate_id}"


def _remap_replay_sfx(
    spec_sfx: Sequence[SfxPlacement],
    fresh_cues: Sequence[Any],
) -> list[SfxPlacement]:
    """Remap replay SFX onto fresh cues, rotating files per category.

    The same-category candidate whose file differs from the last
    file used in that category is preferred, so the same sound is
    never repeated consecutively when an alternative exists.
    """
    unused = list(spec_sfx)
    remapped: list[SfxPlacement] = []
    last_file_by_category: dict[str, str] = {}
    for cue in fresh_cues:
        same_category = [item for item in unused if item.category == cue.category]
        candidates = same_category or unused
        if not candidates:
            break
        last_file = last_file_by_category.get(cue.category)
        pick = next(
            (item for item in candidates if _sfx_file_key(item) != last_file),
            candidates[0],
        )
        unused.remove(pick)
        last_file_by_category[cue.category] = _sfx_file_key(pick)
        remapped.append(
            pick.model_copy(
                update={
                    "at_sec": cue.start_sec,
                    "gain_db": cue.gain_db,
                    "category": cue.category,
                    "reason": cue.reason or pick.reason,
                }
            )
        )
    return remapped


def replay_audio_project(
    job_state_path: Path | str,
) -> AudioApplyResult:
    """Re-run audio apply from the stored ``replay_spec``.

    SFX placements are remapped onto fresh ``suggest_audio_cues``
    anchors computed from the *current* broll/motion manifests
    (same downloaded files, same category preferred, ``max_sfx``
    respected); music and voice parameters are replayed as-is.
    Raises ``ValueError("audio_replay_spec_missing")`` fail-closed
    when the audio manifest carries no spec.
    """
    job_path = Path(job_state_path).expanduser().resolve()
    job = read_json_model(job_path, JobState)
    manifest = _load_stage_manifest(job, job_path, "audio")
    spec = (manifest.meta or {}).get("replay_spec") if manifest else None
    if not isinstance(spec, dict) or not spec:
        raise ValueError("audio_replay_spec_missing")
    spec = dict(spec)
    output_dir = Path(str(spec.pop("output_dir", job_path.parent)))
    music_spec = spec.pop("music", [])
    sfx_spec = spec.pop("sfx", [])
    max_sfx = int(spec.pop("max_sfx", len(sfx_spec)) or 0)
    spec_sfx = [SfxPlacement.model_validate(item) for item in sfx_spec]
    replay_sfx: list[SfxPlacement] = spec_sfx
    if spec_sfx:
        transcript = _load_transcript(job, job_path, None)
        cues = suggest_audio_cues(
            transcript,
            base_timeline=_load_base_timeline(job, job_path),
            broll_manifest=_load_stage_manifest(job, job_path, "broll"),
            motion_manifest=_load_stage_manifest(job, job_path, "motion"),
            max_sfx=max_sfx if max_sfx > 0 else len(spec_sfx),
        )
        fresh = [cue for cue in cues if cue.kind == "sfx"]
        if fresh:
            replay_sfx = _remap_replay_sfx(spec_sfx, fresh)
    return apply_audio_project(
        output_dir=output_dir,
        job_state_path=job_path,
        music=music_spec,
        sfx=replay_sfx,
        **spec,
    )


def render_audio_kdenlive(
    kdenlive_path: Path,
    output_mp4_path: Path | None = None,
    *,
    mode: Literal["preview", "final"] = "final",
    use_nvenc: bool = True,
    auto_suffix_if_locked: bool = True,
) -> MeltRenderResult:
    """Render an audio .kdenlive to MP4 explicitly through melt."""
    project = Path(kdenlive_path)
    output = Path(output_mp4_path) if output_mp4_path is not None else project.with_suffix(".mp4")
    return render_kdenlive_mp4(
        project,
        output,
        mode=mode,
        use_nvenc=use_nvenc,
        auto_suffix_if_locked=auto_suffix_if_locked,
    )
