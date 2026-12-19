"""Kdenlive-first audio pipeline: dialogue gain, ducking and SFX."""

from __future__ import annotations

import json
import os
import re
import threading
import time
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import ValidationError
from vf_core.contracts import (
    AssetEntry,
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
from vf_core.ffmpeg import find_ffmpeg, probe_media, run_ffmpeg_safe
from vf_core.kdenlive import KdenliveProfile
from vf_core.mcp_common import resolve_job_profile
from vf_core.melt import MeltRenderResult, render_kdenlive_mp4
from vf_core.review import build_review_html
from vf_core.transcript import resolve_transcript
from vf_core.workspace import (
    catalog_search_dirs,
    copy_kdenlive_with_sidecar,
    ensure_project_layout,
    record_stage_metric,
    resolve_or_copy_job_state,
    resolve_target_kdenlive_path,
    uses_dados_layout,
)

from .cues import suggest_audio_cues
from .dialogue import build_normalized_dialogue_wav, measure_dialogue_gain_db
from .ducking import (
    analyze_sfx_envelope,
    build_ducking_keyframes,
    build_looped_music_segments,
    build_playlist_music_segments,
    build_speech_intervals,
)
from .models import (
    AudioApplyResult,
    DialogueNormMode,
    DuckingMode,
    MusicPlacement,
    SfxPlacement,
    VoicePolishPreset,
)
from .providers import prepare_audio_wav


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


def _load_transcript(
    job: JobState,
    job_path: Path,
    transcript_path: Path | None,
) -> EditedTranscript:
    raw = (
        str(transcript_path)
        if transcript_path is not None
        else job.edited_transcript_path
    )
    if not raw:
        raise FileNotFoundError("transcript_not_found")
    path = _resolve_path(job_path.parent, raw)
    if not path.is_file():
        raise FileNotFoundError("transcript_not_found")
    try:
        return read_json_model(path, EditedTranscript)
    except (ValidationError, ValueError) as exc:
        raise ValueError("invalid_transcript_schema") from exc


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
) -> tuple[Path, Any]:
    # The bed is normalized to the dialogue target; placement gains
    # live exclusively in the volume keyframes (absolute dB), so the
    # XML envelope reads base_gain_db/duck_gain_db directly.
    try:
        return prepare_audio_wav(
            local,
            dest,
            target_lufs=float(target_lufs),
        )
    except ValueError:
        return prepare_audio_wav(local, dest)


def _load_audio_catalogs(
    bases: list[Path],
) -> dict[str, dict[str, Any]]:
    merged: dict[str, dict[str, Any]] = {}
    for base in catalog_search_dirs(bases):
        catalog_path = Path(base) / "audio_catalog.json"
        if not catalog_path.is_file():
            continue
        try:
            payload = json.loads(
                catalog_path.read_text(encoding="utf-8-sig")
            )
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
    return placement.model_copy(
        update=_catalog_credit_update(placement, entry)
    )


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
    return placement.model_copy(
        update=_catalog_credit_update(placement, entry)
    )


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
) -> AudioApplyResult:
    """Apply dialogue gain, ducked music and SFX to a Kdenlive envelope."""
    _apply_started = time.perf_counter()
    configure_clean_cli()
    if job_state_path is None and video_path is None:
        raise ValueError("missing_audio_input")
    parsed_music = [
        item
        if isinstance(item, MusicPlacement)
        else MusicPlacement.model_validate(item)
        for item in music
    ]
    if music_tracks is not None:
        parsed_music = [
            item
            if isinstance(item, MusicPlacement)
            else MusicPlacement.model_validate(item)
            for item in music_tracks
        ]
    parsed_sfx = [
        item
        if isinstance(item, SfxPlacement)
        else SfxPlacement.model_validate(item)
        for item in sfx
    ]
    _pre_profile = (
        resolve_job_profile(job_state_path)
        if job_state_path is not None
        else None
    )
    _voice_only = (
        _pre_profile is not None
        and not _pre_profile.music_enabled
        and not _pre_profile.sfx_enabled
    )
    if (
        not parsed_music
        and not parsed_sfx
        and not normalize_dialogue
        and dialogue_gain_db_override is None
        and dialogue_mode != "normalized_wav"
        and not _voice_only
    ):
        raise ValueError("empty_audio_plan")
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
    _voice_only_profile = (
        not channel_profile.music_enabled
        and not channel_profile.sfx_enabled
    )
    audio_envelope = load_audio_envelope(job)
    catalog_bases = [output, job_path.parent]
    if original_job_dir is not None:
        catalog_bases.append(original_job_dir)
    catalog = _load_audio_catalogs(catalog_bases)
    parsed_music = [
        _derive_music_asset_id(
            _resolve_music_candidate(placement, catalog, output), index
        )
        for index, placement in enumerate(parsed_music)
    ]
    parsed_sfx = [
        _resolve_sfx_candidate(placement, catalog, output)
        for placement in parsed_sfx
    ]
    resolved_music = [
        (placement, _resolve_local(placement.local_path, output))
        for placement in parsed_music
    ]
    resolved_sfx = [
        (placement, _resolve_local(placement.local_path, output))
        for placement in parsed_sfx
    ]
    base = _load_base_timeline(job, job_path)
    profile = base.profile
    edited_duration = float(transcript.edited_duration_sec)
    if edited_duration <= 0:
        edited_duration = float(base.edited_duration_sec)

    measured_lufs: float | None = None
    true_peak_dbtp: float | None = None
    if dialogue_gain_db_override is not None:
        dialogue_gain_db = float(dialogue_gain_db_override)
    elif normalize_dialogue:
        info = measure_dialogue_gain_db(
            base,
            target_lufs=dialogue_target_lufs,
        )
        dialogue_gain_db = float(info.get("dialogue_gain_db") or 0.0)
        raw_measured = info.get("measured_lufs")
        measured_lufs = (
            float(raw_measured) if raw_measured is not None else None
        )
        raw_peak = info.get("true_peak_dbtp")
        true_peak_dbtp = (
            float(raw_peak) if raw_peak is not None else None
        )
    else:
        dialogue_gain_db = 0.0

    use_normalized_wav = False
    if dialogue_mode == "normalized_wav":
        use_normalized_wav = True
    elif (
        dialogue_mode == "auto"
        and dialogue_gain_db_override is None
        and measured_lufs is not None
    ):
        projected = measured_lufs + dialogue_gain_db
        if dialogue_target_lufs - projected > 1.5:
            use_normalized_wav = True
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

    speech_intervals = build_speech_intervals(
        transcript,
        merge_pause_sec=(
            0.22 if ducking_mode == "tight_adaptive" else 0.40
        ),
        audio_envelope=audio_envelope,
    )
    breath_points_sec: list[float] = []
    if ducking_mode == "tight_adaptive":
        breath_points_sec = [0.0, max(0.0, edited_duration - 0.8)]
        grid = 90.0
        while grid < edited_duration:
            breath_points_sec.append(grid)
            grid += 90.0
    _layout2_audio = int(getattr(job, "layout_version", 1) or 1) >= 2
    _layout_audio = (
        ensure_project_layout(output) if _layout2_audio else None
    )
    assets_dir = (
        _layout_audio.audio_dir
        if _layout_audio is not None
        else output / "assets" / "audio"
    )
    assets_dir.mkdir(parents=True, exist_ok=True)

    dialogue_wav_path_str = ""
    if use_normalized_wav:
        dialogue_dest = assets_dir / "dialogue_a1_norm.wav"
        built = build_normalized_dialogue_wav(
            base,
            dialogue_dest,
            target_lufs=dialogue_target_lufs,
            true_peak_dbtp=-1.5,
            voice_polish=voice_polish,
        )
        dialogue_wav_path_str = str(dialogue_dest.resolve())
        raw_measured = built.get("measured_lufs")
        if raw_measured is not None:
            measured_lufs = float(raw_measured)
        raw_peak = built.get("true_peak_dbtp")
        if raw_peak is not None:
            true_peak_dbtp = float(raw_peak)
        dialogue_gain_db = 0.0

    if use_normalized_wav:
        effective_lufs = measured_lufs
    elif (
        measured_lufs is not None
        and normalize_dialogue
        and dialogue_gain_db_override is None
    ):
        effective_lufs = round(measured_lufs + dialogue_gain_db, 2)
    else:
        effective_lufs = None
    if not normalize_dialogue or effective_lufs is None:
        target_reached = True
    else:
        target_reached = (
            abs(effective_lufs - dialogue_target_lufs) <= 1.5
        )
    warnings: list[str] = []
    if not target_reached:
        warnings.append("dialogue_lufs_target_not_reached")
    _sfx_file_counts: dict[str, int] = {}
    _sfx_file_labels: dict[str, str] = {}
    for _placement, _local in resolved_sfx:
        _key = os.path.normcase(str(_local.resolve()))
        _sfx_file_counts[_key] = _sfx_file_counts.get(_key, 0) + 1
        _sfx_file_labels.setdefault(_key, Path(_local).name)
    for _key, _count in _sfx_file_counts.items():
        if _count >= 3:
            warnings.append(
                "audio_sfx_repeated_same_file:"
                f"{_sfx_file_labels[_key]}:{_count}x"
            )

    entries: list[AssetEntry] = []
    review_items: list[ReviewItem] = []
    used_ids: set[str] = set()

    playlist_spans: dict[int, list[tuple[int, float, float, float, float]]] = {}
    if music_tracks is not None and len(resolved_music) >= 2:
        _durations = [
            float(probe_media(local).duration_sec)
            for _placement, local in resolved_music
        ]
        _total_start = min(
            float(pl.start_sec) for pl, _loc in resolved_music
        )
        _total_end = max(
            float(pl.end_sec) if pl.end_sec != 0.0 else edited_duration
            for pl, _loc in resolved_music
        )
        _total_end = min(_total_end, edited_duration)
        for _seg in build_playlist_music_segments(
            _durations,
            _total_start,
            _total_end,
            crossfade_sec=float(crossfade_sec),
            fps_num=profile.fps_num,
            fps_den=profile.fps_den,
        ):
            playlist_spans.setdefault(_seg[0], []).append(_seg)

    for music_index, (placement, local) in enumerate(resolved_music):
        uid = _unique_id(placement.asset_id, used_ids)
        prepared, probe = _prepare_music_file(
            local,
            assets_dir / f"{uid}.wav",
            dialogue_target_lufs,
        )
        start_sec = float(placement.start_sec)
        end_sec = (
            float(placement.end_sec)
            if placement.end_sec != 0.0
            else edited_duration
        )
        end_sec = min(end_sec, edited_duration)
        if music_index in playlist_spans:
            raw_segments = playlist_spans[music_index]
            segments = [
                (seg[1], seg[2], seg[3], seg[4]) for seg in raw_segments
            ]
        else:
            segments = build_looped_music_segments(
                start_sec,
                end_sec,
                float(probe.duration_sec),
                loop=placement.loop,
                loop_fade_sec=0.40,
                fps_num=profile.fps_num,
                fps_den=profile.fps_den,
            )
        for index, segment in enumerate(segments):
            seg_start, seg_end, seg_fade_in, seg_fade_out = segment
            is_first = index == 0
            is_last = index == len(segments) - 1
            fade_in_sec = placement.fade_in_sec if is_first else seg_fade_in
            fade_out_sec = (
                placement.fade_out_sec if is_last else seg_fade_out
            )
            keyframes = build_ducking_keyframes(
                seg_start,
                seg_end - seg_start,
                speech_intervals,
                fps_num=profile.fps_num,
                fps_den=profile.fps_den,
                base_gain_db=float(placement.base_gain_db),
                duck_gain_db=float(placement.duck_gain_db),
                ducking_mode=ducking_mode,
                breath_points_sec=breath_points_sec,
                audio_envelope=audio_envelope,
            )
            entries.append(
                AssetEntry(
                    asset_id=_segment_id(uid, index, len(segments)),
                    stage="audio",
                    kind="music",
                    path=str(prepared),
                    start_sec=seg_start,
                    end_sec=seg_end,
                    duration_sec=seg_end - seg_start,
                    provider=placement.provider,
                    creator=placement.creator,
                    license=placement.license,
                    license_version=placement.license_version,
                    source_url=_clean_source_url(placement.source_url),
                    approved=placement.approved,
                    meta={
                        "source_in_frame": 0,
                        "asset_duration_frames": _asset_frames(
                            float(probe.duration_sec),
                            profile,
                        ),
                        "sample_rate": probe.sample_rate,
                        "channels": probe.channels,
                        "fade_in_frames": _frames(fade_in_sec, profile),
                        "fade_out_frames": _frames(
                            fade_out_sec,
                            profile,
                        ),
                        "volume_keyframes": keyframes,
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
                local_path=str(prepared),
                start_sec=start_sec,
                end_sec=end_sec,
                spoken_context="",
                title=placement.title or uid,
                note=(
                    f"music base={placement.base_gain_db} "
                    f"duck={placement.duck_gain_db} loop={placement.loop}"
                ),
                creator=placement.creator,
                license=placement.license,
                license_version=placement.license_version,
                provider=placement.provider,
                source_url=_clean_source_url(placement.source_url),
            )
        )

    sfx_uids = [
        _unique_id(placement.asset_id, used_ids)
        for placement, _local in resolved_sfx
    ]
    sfx_jobs: dict[tuple[str, float], tuple[Path, Path]] = {}
    sfx_keys: list[tuple[str, float]] = []
    for (placement, local), uid in zip(
        resolved_sfx, sfx_uids, strict=True
    ):
        key = (
            os.path.normcase(str(local.resolve())),
            round(float(placement.max_duration_sec), 3),
        )
        sfx_keys.append(key)
        if key not in sfx_jobs:
            sfx_jobs[key] = (local, assets_dir / f"{uid}.wav")
    sfx_cancel = threading.Event()

    def _prepare_sfx_job(
        item: tuple[tuple[str, float], tuple[Path, Path]],
    ) -> tuple[Path, Any, float, float]:
        if sfx_cancel.is_set():
            raise RuntimeError("sfx_prepare_cancelled")
        _key, (src_path, dest_path) = item
        max_duration = float(_key[1])
        prepared_path, _probe = prepare_audio_wav(
            src_path, dest_path, kind="sfx"
        )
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
            win_end = min(
                source_duration, win_start + max_duration
            )
            fade_out_start = max(win_start, win_end - 0.06)
            trimmed = dest_path.with_name(
                dest_path.stem + ".trimmed.wav"
            )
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
            trimmed = dest_path.with_name(
                dest_path.stem + ".trimmed.wav"
            )
            run_ffmpeg_safe(
                [
                    find_ffmpeg(),
                    "-y",
                    "-i",
                    str(prepared_path),
                    "-af",
                    f"atrim=start={trim_start:.6f},"
                    "asetpts=PTS-STARTPTS",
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

    sfx_prepared: dict[tuple[str, float], tuple[Path, Any, float, float]] = {}
    if len(sfx_jobs) <= 1:
        for item in sfx_jobs.items():
            sfx_prepared[item[0]] = _prepare_sfx_job(item)
    else:
        sfx_errors: dict[tuple[str, float], BaseException] = {}
        with ThreadPoolExecutor(max_workers=3) as executor:
            futures = {
                executor.submit(_prepare_sfx_job, item): item[0]
                for item in sfx_jobs.items()
            }
            for fut in as_completed(futures):
                job_key = futures[fut]
                if fut.cancelled():
                    continue
                try:
                    sfx_prepared[job_key] = fut.result()
                except RuntimeError as exc:
                    if str(exc) == "sfx_prepare_cancelled":
                        continue
                    sfx_errors[job_key] = exc
                    sfx_cancel.set()
                    for pending in futures:
                        pending.cancel()
                except BaseException as exc:  # noqa: BLE001
                    sfx_errors[job_key] = exc
                    sfx_cancel.set()
                    for pending in futures:
                        pending.cancel()
        if sfx_errors:
            first_key = next(
                key for key in sfx_jobs if key in sfx_errors
            )
            raise sfx_errors[first_key]
    for (placement, _local), uid, sfx_key in zip(
        resolved_sfx, sfx_uids, sfx_keys, strict=True
    ):
        prepared, probe, leading_trimmed, peak_offset = sfx_prepared[
            sfx_key
        ]
        timeline_at = float(placement.at_sec)
        if placement.align_peak and placement.category in {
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
        room = edited_duration - timeline_at
        duration_sec = max(
            0.05,
            min(
                placement.max_duration_sec,
                float(probe.duration_sec),
                room,
            ),
        )
        end_sec = timeline_at + duration_sec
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
                meta={
                    "source_in_frame": 0,
                    "asset_duration_frames": _asset_frames(
                        float(probe.duration_sec),
                        profile,
                    ),
                    "sample_rate": probe.sample_rate,
                    "channels": probe.channels,
                    "gain_db": placement.gain_db,
                    "leading_silence_trimmed_sec": leading_trimmed,
                    "peak_offset_sec": peak_offset,
                    "fade_in_frames": _frames(
                        placement.fade_in_sec,
                        profile,
                    ),
                    "fade_out_frames": _frames(
                        placement.fade_out_sec,
                        profile,
                    ),
                },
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
                note=f"sfx gain={placement.gain_db}",
                creator=placement.creator,
                license=placement.license,
                license_version=placement.license_version,
                provider=placement.provider,
                source_url=_clean_source_url(placement.source_url),
            )
        )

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
            "replay_spec": {
                "output_dir": str(output.resolve()),
                "music": [
                    item.model_dump(mode="json") for item in parsed_music
                ],
                "sfx": [
                    item.model_dump(mode="json") for item in parsed_sfx
                ],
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
            },
        },
    )
    manifest_path = (
        _layout_audio.manifests_dir / "audio.json"
        if _layout_audio is not None
        else output / "manifests" / "audio.json"
    )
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
    approved_count = sum(
        1 for placement in parsed_music if placement.approved
    ) + sum(1 for placement in parsed_sfx if placement.approved)
    try:
        record_stage_metric(
            output,
            "audio",
            time.perf_counter() - _apply_started,
            {
                "music_count": len(parsed_music),
                "sfx_count": len(parsed_sfx),
            },
        )
    except Exception as exc:  # noqa: BLE001 - reported in warnings
        warnings.append(f"run_metrics_failed: {type(exc).__name__}")
    return AudioApplyResult(
        output_dir=str(output.resolve()),
        kdenlive_path=str(kdenlive_path.resolve()),
        manifest_path=str(manifest_path.resolve()),
        review_html_path=(
            str(review_path.resolve()) if review_path is not None else ""
        ),
        job_state_path=str(job_path.resolve()),
        music_count=len(parsed_music),
        sfx_count=len(parsed_sfx),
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


def _load_stage_manifest(
    job: JobState, job_path: Path, stage: str
) -> StageManifest | None:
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


def _sfx_file_key(placement: SfxPlacement) -> str:
    if placement.local_path:
        return os.path.normcase(
            str(Path(placement.local_path).expanduser().resolve())
        )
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
        same_category = [
            item for item in unused if item.category == cue.category
        ]
        candidates = same_category or unused
        if not candidates:
            break
        last_file = last_file_by_category.get(cue.category)
        pick = next(
            (
                item
                for item in candidates
                if _sfx_file_key(item) != last_file
            ),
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
    spec_sfx = [
        SfxPlacement.model_validate(item) for item in sfx_spec
    ]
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
    output = (
        Path(output_mp4_path)
        if output_mp4_path is not None
        else project.with_suffix(".mp4")
    )
    return render_kdenlive_mp4(
        project,
        output,
        mode=mode,
        use_nvenc=use_nvenc,
        auto_suffix_if_locked=auto_suffix_if_locked,
    )
