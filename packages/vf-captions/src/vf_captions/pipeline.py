"""Kdenlive-first caption pipeline with opt-in MP4 rendering."""

from __future__ import annotations

import json
import math
import tempfile
import time
import wave
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

import numpy as np
from pydantic import ValidationError
from vf_core.audio import read_wav_mono_float32
from vf_core.contracts import (
    AssetEntry,
    CaptionPosition,
    CaptionSize,
    EditedTranscript,
    JobState,
    StageManifest,
    load_audio_envelope,
    read_json_model,
    write_json_atomic,
)
from vf_core.env import configure_clean_cli
from vf_core.envelope import (
    BaseTimeline,
    base_timeline_from_video,
    compile_envelope_kdenlive,
    upsert_stage_manifest,
)
from vf_core.ffmpeg import CoreMediaError
from vf_core.melt import MeltRenderResult, render_kdenlive_mp4
from vf_core.profiles import load_channel_profile
from vf_core.themes import load_brand_theme
from vf_core.timeline_occupancy import (
    OccupancyTrack,
    load_timeline_occupancy,
)
from vf_core.transcript import (
    resolve_transcript,
    sanitize_transcript_text,
)
from vf_core.workspace import (
    copy_kdenlive_with_sidecar,
    ensure_project_layout,
    record_stage_metric,
    resolve_or_copy_job_state,
    resolve_target_kdenlive_path,
)

from .aligner import (
    _extract_window,
    align_transcript_ranges,
    clamp_chunks_to_edited_audio,
)
from .ass_writer import (
    dialogue_count,
    write_captions_files,
)
from .chunker import build_caption_chunks
from .models import (
    CaptionChunk,
    CaptionGenerateResult,
    CaptionMode,
    CaptionPlan,
    CaptionRange,
    SmartCaptionMoment,
)
from .presets import resolve_installed_font_status
from .smart_selector import (
    _DEFAULT_EXCLUDE_TERMS,
    _candidate_windows,
    select_first_seconds_range,
    select_smart_caption_ranges,
)

HighlightMode = Literal["active_word", "karaoke_fill"]

_REPLAY_SPEC_ALLOWED_KEYS = frozenset(
    {
        "output_dir",
        "preset",
        "ranges",
        "caption_mode",
        "first_seconds",
        "smart_max_moments",
        "smart_max_coverage",
        "smart_hook_window_sec",
        "smart_hook_preset",
        "highlight_mode",
        "max_words_per_line",
        "max_lines",
        "uppercase",
        "tail_linger_sec",
        "min_last_word_sec",
        "timing_offset_ms",
        "align_words",
        "language",
        "glossary",
        "allow_fallback_asr",
        "project_name",
        "text_corrections",
        "min_gap_sec",
        "style_rotation",
        "exclude_terms",
        "theme",
        "theme_path",
        "channel_profile",
        "allow_over_broll",
        "caption_size",
        "caption_position",
        "size_rotation",
    }
)


def _validate_replay_spec(raw: Mapping[str, Any]) -> dict[str, Any]:
    if set(raw) - _REPLAY_SPEC_ALLOWED_KEYS:
        raise ValueError("invalid_replay_spec")
    spec = dict(raw)
    if "output_dir" in spec and not isinstance(spec["output_dir"], (str, Path)):
        raise ValueError("invalid_replay_spec")
    string_keys = (
        "preset",
        "smart_hook_preset",
        "language",
        "project_name",
        "theme",
        "theme_path",
        "channel_profile",
    )
    for key in string_keys:
        if key in spec and not isinstance(spec[key], str):
            raise ValueError("invalid_replay_spec")
    enum_keys = {
        "caption_mode": {"full", "first_30s", "smart", "ranges"},
        "highlight_mode": {"active_word", "karaoke_fill"},
        "align_words": {"off", "auto", "ctc"},
        "caption_size": {"pequena", "media", "grande"},
        "caption_position": {"bottom", "lower_third", "center"},
    }
    for key, allowed_values in enum_keys.items():
        if key in spec and spec[key] not in allowed_values:
            raise ValueError("invalid_replay_spec")
    for key in (
        "smart_max_moments",
        "max_words_per_line",
        "max_lines",
        "timing_offset_ms",
    ):
        value = spec.get(key)
        if key in spec and (
            isinstance(value, bool) or not isinstance(value, int)
        ):
            raise ValueError("invalid_replay_spec")
    for key in (
        "first_seconds",
        "smart_max_coverage",
        "smart_hook_window_sec",
        "tail_linger_sec",
        "min_last_word_sec",
        "min_gap_sec",
    ):
        if key in spec:
            value = spec[key]
            if (
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not math.isfinite(float(value))
            ):
                raise ValueError("invalid_replay_spec")
    if "allow_fallback_asr" in spec and not isinstance(
        spec["allow_fallback_asr"],
        bool,
    ):
        raise ValueError("invalid_replay_spec")
    for key in ("uppercase", "allow_over_broll"):
        if key in spec and spec[key] is not None and not isinstance(spec[key], bool):
            raise ValueError("invalid_replay_spec")
    for key in ("glossary", "style_rotation", "size_rotation"):
        if key in spec:
            value = spec[key]
            if not isinstance(value, (list, tuple)) or not all(
                isinstance(item, str) for item in value
            ):
                raise ValueError("invalid_replay_spec")
    if "size_rotation" in spec and any(
        item not in {"pequena", "media", "grande"}
        for item in spec["size_rotation"]
    ):
        raise ValueError("invalid_replay_spec")
    if "exclude_terms" in spec and spec["exclude_terms"] is not None:
        value = spec["exclude_terms"]
        if not isinstance(value, (list, tuple)) or not all(
            isinstance(item, str) for item in value
        ):
            raise ValueError("invalid_replay_spec")
    if "text_corrections" in spec and spec["text_corrections"] is not None:
        value = spec["text_corrections"]
        if not isinstance(value, Mapping) or not all(
            isinstance(key, str) and isinstance(item, str)
            for key, item in value.items()
        ):
            raise ValueError("invalid_replay_spec")
    if "ranges" in spec:
        value = spec["ranges"]
        if not isinstance(value, (list, tuple)) or not all(
            isinstance(item, (Mapping, CaptionRange)) for item in value
        ):
            raise ValueError("invalid_replay_spec")
    return spec


def _resolve_path(base: Path, raw: str) -> Path:
    path = Path(raw).expanduser()
    return path if path.is_absolute() else base / path


def _load_transcript(
    job: JobState,
    job_path: Path,
    transcript_path: Path | None,
) -> tuple[EditedTranscript, Path]:
    raw = str(transcript_path) if transcript_path is not None else job.edited_transcript_path
    if not raw:
        raise FileNotFoundError("transcript_not_found")
    path = _resolve_path(job_path.parent, raw)
    if not path.is_file():
        raise FileNotFoundError("transcript_not_found")
    try:
        transcript = read_json_model(path, EditedTranscript)
    except (ValidationError, ValueError) as exc:
        raise ValueError("invalid_transcript_schema") from exc
    return transcript, path.resolve()


def _project_geometry(
    job: JobState,
    job_path: Path,
    transcript: EditedTranscript,
) -> tuple[int, int, int, int]:
    if not job.base_timeline_path:
        return (
            transcript.width,
            transcript.height,
            transcript.fps_num,
            transcript.fps_den,
        )
    base_path = _resolve_path(
        job_path.parent,
        job.base_timeline_path,
    )
    base = read_json_model(base_path, BaseTimeline)
    return (
        base.profile.width,
        base.profile.height,
        base.profile.fps_num,
        base.profile.fps_den,
    )


def _project_stem(
    job: JobState,
    project_name: str,
) -> str:
    if project_name:
        name = project_name
        if name.endswith(".kdenlive"):
            name = name[: -len(".kdenlive")]
        return name
    return f"{Path(job.source_video).stem}_captions"


def _prepare_job_copy(
    job_path: Path,
    output_dir: Path,
) -> Path:
    return resolve_or_copy_job_state(job_path, output_dir)


def _standalone_job(
    output_dir: Path,
    video_path: Path,
    transcript_path: Path,
) -> tuple[JobState, Path]:
    base = base_timeline_from_video(video_path)
    base_path = output_dir / "base_timeline.json"
    write_json_atomic(base_path, base)
    job = JobState(
        job_id=output_dir.name or "captions",
        project_dir=str(output_dir),
        source_video=str(video_path.expanduser().resolve()),
        base_video="",
        base_timeline_path=str(base_path.resolve()),
        edited_transcript_path=str(transcript_path.resolve()),
        completed_stages=[],
        manifests={},
    )
    job_path = output_dir / "job_state.json"
    write_json_atomic(job_path, job)
    return job, job_path


_CUT_ALIGNED_FILENAMES = ("aligned_words.json", "mms_aligned_words.json")


def _cut_alignment_search_dirs(
    job_path: Path,
    extra_dirs: Sequence[Path],
    job: JobState | None,
) -> list[Path]:
    bases: list[Path] = [job_path.parent, *extra_dirs]
    if job is not None and str(job.project_dir or "").strip():
        bases.append(Path(job.project_dir))
    expanded: list[Path] = []
    for base in bases:
        candidate = Path(base).expanduser()
        for ancestor in [candidate, *candidate.parents[:3]]:
            if ancestor == ancestor.parent:
                continue
            expanded.extend(
                [
                    ancestor,
                    ancestor / "decup_work",
                    ancestor / "state",
                    ancestor / "_dados" / "state",
                    ancestor / "_dados" / "intermediarios" / "decup_work",
                    ancestor / "work",
                    ancestor / "cut_work",
                ]
            )
    seen: set[Path] = set()
    ordered: list[Path] = []
    for directory in expanded:
        try:
            resolved = directory.resolve()
        except OSError:
            resolved = directory
        if resolved in seen:
            continue
        seen.add(resolved)
        ordered.append(directory)
    return ordered


def _find_cut_aligned_words(
    job_path: Path,
    extra_dirs: Sequence[Path] = (),
    *,
    job: JobState | None = None,
) -> Path | None:
    """Locate vf-cut/vf-decoup aligned words near the job state.

    Resolution order: explicit ``JobState.cut_aligned_words_path`` first,
    then ``aligned_words.json``/``mms_aligned_words.json`` under the
    job's ``decup_work``/``state`` directories.
    """
    if job is not None and job.cut_aligned_words_path:
        explicit = _resolve_path(job_path.parent, job.cut_aligned_words_path)
        if explicit.is_file():
            return explicit
    for directory in _cut_alignment_search_dirs(job_path, extra_dirs, job):
        for filename in _CUT_ALIGNED_FILENAMES:
            candidate = directory / filename
            if candidate.is_file():
                return candidate.resolve()
    return None


def _read_text_corrections_payload(payload: Any) -> dict[str, str]:
    if not isinstance(payload, Mapping):
        return {}
    raw = payload.get("text_corrections")
    if not isinstance(raw, Mapping):
        meta = payload.get("meta")
        raw = meta.get("text_corrections") if isinstance(meta, Mapping) else None
    if not isinstance(raw, Mapping):
        return {}
    result: dict[str, str] = {}
    for key, value in raw.items():
        cleaned_key = str(key).strip()
        cleaned_value = str(value).strip()
        if cleaned_key and cleaned_value:
            result[cleaned_key] = cleaned_value
    return result


def _read_text_corrections_file(path: Path) -> dict[str, str]:
    if not path.is_file():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}
    return _read_text_corrections_payload(payload)


def _cut_manifest_text_corrections(
    job: JobState,
    job_path: Path,
) -> dict[str, str]:
    corrections: dict[str, str] = {}
    manifests = getattr(job, "manifests", None) or {}
    for stage in ("decup", "cut"):
        raw = manifests.get(stage) if isinstance(manifests, Mapping) else ""
        if not isinstance(raw, str) or not raw.strip():
            continue
        manifest_path = _resolve_path(job_path.parent, raw)
        corrections.update(_read_text_corrections_file(manifest_path))
        if manifest_path.parent.name:
            corrections.update(
                _read_text_corrections_file(manifest_path.parent / "base_meta.json")
            )
    search_dirs = _cut_alignment_search_dirs(job_path, (), job)
    for directory in search_dirs:
        corrections.update(_read_text_corrections_file(directory / "manifest.json"))
        corrections.update(_read_text_corrections_file(directory / "base_meta.json"))
    if job.cut_aligned_words_path:
        aligned = _resolve_path(job_path.parent, job.cut_aligned_words_path)
        parent = aligned.parent
        corrections.update(_read_text_corrections_file(parent / "base_meta.json"))
        corrections.update(_read_text_corrections_file(parent / "manifest.json"))
    return corrections


def _range_presets(
    computed_ranges: Sequence[CaptionRange],
    selected_moments: Sequence[SmartCaptionMoment],
) -> list[dict[str, Any]]:
    if selected_moments:
        return [
            {
                "start_sec": moment.start_sec,
                "end_sec": moment.end_sec,
                "preset": moment.preset,
            }
            for moment in selected_moments
        ]
    return [
        {
            "start_sec": item.start_sec,
            "end_sec": item.end_sec,
            "preset": item.preset,
        }
        for item in computed_ranges
    ]


def _windows_overlap(
    start_sec: float,
    end_sec: float,
    windows: Sequence[tuple[float, float]],
) -> bool:
    return any(
        start_sec < window_end and end_sec > window_start for window_start, window_end in windows
    )


def _selection_diff(
    suggested: Sequence[SmartCaptionMoment],
    selected: Sequence[SmartCaptionMoment],
    blocked_windows: Sequence[tuple[float, float]],
    soft_windows: Sequence[tuple[float, float]],
) -> list[dict[str, Any]]:
    """Explain suggested moments dropped or substituted by collisions.

    ``suggested`` is the unconstrained smart selection; anything not
    present in the final ``selected`` list is reported with a
    ``collision_v3`` (motion V3/V4), ``collision_v2`` (B-roll V2) or
    ``substituted`` reason, plus the overlapping replacement when one
    exists.
    """
    selected_keys = {(round(item.start_sec, 3), round(item.end_sec, 3)) for item in selected}
    diff: list[dict[str, Any]] = []
    for moment in suggested:
        key = (round(moment.start_sec, 3), round(moment.end_sec, 3))
        if key in selected_keys:
            continue
        if _windows_overlap(moment.start_sec, moment.end_sec, blocked_windows):
            reason = "collision_v3"
        elif _windows_overlap(moment.start_sec, moment.end_sec, soft_windows):
            reason = "collision_v2"
        else:
            reason = "substituted"
        entry: dict[str, Any] = {
            "start_sec": moment.start_sec,
            "end_sec": moment.end_sec,
            "text": moment.text,
            "preset": moment.preset,
            "is_hook": moment.is_hook,
            "reason": reason,
        }
        replacement = next(
            (
                item
                for item in selected
                if item.start_sec < moment.end_sec and item.end_sec > moment.start_sec
            ),
            None,
        )
        if replacement is not None:
            entry["replaced_by"] = {
                "start_sec": replacement.start_sec,
                "end_sec": replacement.end_sec,
            }
        diff.append(entry)
    return diff


def _reused_cut_words_count(
    transcript: EditedTranscript,
    windows: Sequence[tuple[float, float]],
    alignment: Mapping[str, object],
) -> int:
    """Words whose timing was reused from the vf-cut alignments.

    ``reused_cut_alignments`` counts sentences; when every
    intersecting sentence was reused, all of its words count. In
    mixed alignments only embedded-CTC words are attributable.
    """
    reused = int(alignment.get("reused_cut_alignments", 0) or 0)
    if reused <= 0:
        return 0
    intersecting = [
        sentence
        for sentence in transcript.sentences
        if sentence.words
        and _windows_overlap(
            sentence.edited_start_sec,
            sentence.edited_end_sec,
            windows,
        )
    ]
    if not intersecting:
        return 0
    if reused >= len(intersecting):
        return sum(len(sentence.words) for sentence in intersecting)
    return sum(
        1
        for sentence in intersecting
        for word in sentence.words
        if getattr(word, "timing_source", "whisper") == "ctc"
    )


def _unique_presets(
    chunks: Sequence[CaptionChunk],
) -> str:
    names: list[str] = []
    for chunk in chunks:
        name = chunk.preset.name
        if name not in names:
            names.append(name)
    return ",".join(names)


def _dialogue_wav_candidates(
    job: JobState,
    job_path: Path,
    output: Path,
) -> list[Path]:
    candidates = [
        output / "_dados" / "assets" / "audio" / "dialogue_a1_norm.wav",
        output / "assets" / "audio" / "dialogue_a1_norm.wav",
        job_path.parent / "assets" / "audio" / "dialogue_a1_norm.wav",
    ]
    audio_manifest = (job.manifests or {}).get("audio")
    if audio_manifest:
        try:
            payload = json.loads(
                _resolve_path(job_path.parent, str(audio_manifest)).read_text(encoding="utf-8-sig")
            )
        except (OSError, ValueError):
            payload = {}
        assets = payload.get("assets") if isinstance(payload, dict) else None
        if isinstance(assets, list):
            for asset in assets:
                if not isinstance(asset, dict):
                    continue
                raw = str(asset.get("path") or "")
                if raw.endswith("dialogue_a1_norm.wav"):
                    candidates.append(_resolve_path(job_path.parent, raw))
    return candidates


def _load_edited_audio_16k(
    job: JobState,
    job_path: Path,
    output: Path,
    *,
    needed_until_sec: float | None = None,
    dialogue_candidates: Sequence[Path] | None = None,
) -> tuple[Any, int] | None:
    """Edited-timeline mono 16 kHz audio, best-effort (or ``None``).

    Prefers ``dialogue_a1_norm.wav``; otherwise rebuilds the edited
    track by concatenating the BaseTimeline audio clip slices from
    the source video. Any failure leaves caption timing untouched.
    """
    try:
        candidates = (
            [Path(candidate) for candidate in dialogue_candidates]
            if dialogue_candidates is not None
            else _dialogue_wav_candidates(job, job_path, output)
        )
        for candidate in candidates:
            if candidate.is_file():
                return read_wav_mono_float32(candidate)
        if not job.base_timeline_path:
            return None
        base_path = _resolve_path(job_path.parent, job.base_timeline_path)
        base = read_json_model(base_path, BaseTimeline)
        source = _resolve_path(job_path.parent, job.base_video or job.source_video)
        if not source.is_file():
            return None
        fps = base.profile.fps_num / max(1, base.profile.fps_den)
        clips = [clip for track in base.tracks if track.kind == "audio" for clip in track.clips]
        if not clips:
            return None
        clips.sort(key=lambda clip: clip.timeline_in_frame)
        total_frames = max(
            0,
            max(clip.timeline_in_frame + clip.duration_frames for clip in clips),
        )
        if needed_until_sec is not None:
            cap_frames = int(needed_until_sec * fps) + 1
            total_frames = min(total_frames, cap_frames)
            clips = [clip for clip in clips if clip.timeline_in_frame / fps < needed_until_sec]
        buffer = np.zeros(
            int(total_frames / fps * 16000) + 16000,
            dtype=np.float32,
        )
        if not clips:
            return buffer, 16000
        span_start = min(clip.source_in_frame / fps for clip in clips)
        span_end = max(
            (clip.source_in_frame + clip.duration_frames) / fps
            for clip in clips
        )
        wav_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as handle:
                wav_path = Path(handle.name)
            _extract_window(source, span_start, span_end, wav_path)
            with wave.open(str(wav_path), "rb") as reader:
                sample_rate = int(reader.getframerate())
                channels = int(reader.getnchannels())
                sample_width = int(reader.getsampwidth())
                extracted_frames = int(reader.getnframes())
                if (
                    sample_rate != 16000
                    or channels <= 0
                    or sample_width != 2
                ):
                    return None
                for clip in clips:
                    src_start = clip.source_in_frame / fps - span_start
                    start_sample = max(0, int(round(src_start * sample_rate)))
                    start_sample = min(start_sample, extracted_frames)
                    wanted = max(
                        0,
                        int(
                            round(
                                clip.duration_frames
                                / fps
                                * sample_rate
                            )
                        ),
                    )
                    reader.setpos(start_sample)
                    raw = reader.readframes(
                        min(wanted, extracted_frames - start_sample)
                    )
                    segment = (
                        np.frombuffer(raw, dtype="<i2").astype(np.float32)
                        / 32768.0
                    )
                    if channels > 1 and segment.size:
                        segment = segment.reshape(-1, channels)[:, 0]
                    offset = int(clip.timeline_in_frame / fps * sample_rate)
                    segment_values = np.asarray(segment, dtype=np.float32).reshape(-1)
                    end = min(buffer.size, offset + segment_values.size)
                    if offset < buffer.size and end > offset:
                        buffer[offset:end] = segment_values[: end - offset]
            return buffer, 16000
        finally:
            if wav_path is not None:
                wav_path.unlink(missing_ok=True)
    except (
        OSError,
        ValueError,
        ValidationError,
        wave.Error,
        CoreMediaError,
    ):
        return None


def _motion_bottom_windows(
    job: JobState,
    job_path: Path,
) -> list[tuple[float, float]]:
    """Windows of motion assets sitting in the bottom screen zone."""
    raw = (job.manifests or {}).get("motion")
    if not raw:
        return []
    manifest_path = _resolve_path(job_path.parent, raw)
    if not manifest_path.is_file():
        return []
    try:
        manifest = read_json_model(manifest_path, StageManifest)
    except ValueError:
        return []
    return [
        (float(asset.start_sec), float(asset.end_sec))
        for asset in manifest.assets
        if asset.screen_zone == "bottom" and asset.end_sec > asset.start_sec
    ]


def _occupancy_windows(
    job: JobState,
    job_path: Path,
    tracks: list[OccupancyTrack] | tuple[OccupancyTrack, ...],
    stage: str,
) -> list[tuple[float, float]]:
    """Occupied windows from the shared bus, manifest fallback."""
    try:
        occupancy = load_timeline_occupancy(job_path)
    except (OSError, ValueError, ValidationError):
        occupancy = None
    if occupancy is not None and occupancy.windows:
        return occupancy.intervals(tracks=tracks)
    return _manifest_stage_windows(job, job_path, stage)


def _manifest_stage_windows(
    job: JobState,
    job_path: Path,
    stage: str,
) -> list[tuple[float, float]]:
    """Approved asset windows of one stage manifest (best-effort)."""
    raw = (job.manifests or {}).get(stage)
    if not raw:
        return []
    manifest_path = _resolve_path(job_path.parent, raw)
    if not manifest_path.is_file():
        return []
    try:
        manifest = read_json_model(manifest_path, StageManifest)
    except ValueError:
        return []
    return [
        (float(asset.start_sec), float(asset.end_sec))
        for asset in manifest.assets
        if asset.approved and asset.end_sec > asset.start_sec
    ]


@dataclass
class _CaptionGenerationState:
    output: Path
    job_state_path: Path | None
    video_path: Path | None
    transcript_path: Path | None
    preset: str
    ranges: Sequence[CaptionRange | dict[str, Any]]
    caption_mode: CaptionMode | None
    first_seconds: float
    smart_max_moments: int
    smart_max_coverage: float
    min_gap_sec: float
    smart_hook_window_sec: float
    smart_hook_preset: str
    highlight_mode: HighlightMode
    max_words_per_line: int
    max_lines: int
    uppercase: bool | None
    tail_linger_sec: float
    min_last_word_sec: float
    timing_offset_ms: int
    align_words: Literal["off", "auto", "ctc"]
    language: str
    glossary: Sequence[str]
    allow_fallback_asr: bool
    project_name: str
    text_corrections: Mapping[str, str] | None
    style_rotation: Sequence[str]
    exclude_terms: Sequence[str] | None
    theme: str
    theme_path: str
    channel_profile: str
    allow_over_broll: bool | None
    caption_size: CaptionSize | None
    caption_position: CaptionPosition | None
    size_rotation: Sequence[CaptionSize]
    job: JobState
    job_path: Path
    transcript: EditedTranscript
    effective_text_corrections: dict[str, str]
    effective_channel_profile: str
    effective_allow_over_broll: bool
    effective_caption_size: CaptionSize
    effective_caption_position: CaptionPosition
    job_profile: Any = None
    explicit_ranges: list[CaptionRange] = field(default_factory=list)
    effective_mode: CaptionMode = "full"
    selected_moments: list[SmartCaptionMoment] = field(default_factory=list)
    selection_diff: list[dict[str, Any]] = field(default_factory=list)
    computed_ranges: list[CaptionRange] = field(default_factory=list)
    range_windows: list[tuple[float, float]] = field(default_factory=list)
    rotation_sizes: list[CaptionSize] = field(default_factory=list)
    alignment: dict[str, Any] = field(default_factory=dict)
    alignment_applied: bool = False
    reused_cut_alignments: int = 0
    reused_cut_words_count: int = 0
    width: int = 0
    height: int = 0
    fps_num: int = 0
    fps_den: int = 1
    effective_tail_linger_sec: float = 0.0
    chunk_warnings: list[str] = field(default_factory=list)
    tail_linger_notes: list[str] = field(default_factory=list)
    chunks: list[CaptionChunk] = field(default_factory=list)
    font_resolved_text: str = ""
    sizes_used: list[str] = field(default_factory=list)
    clamped_chunks_count: int = 0
    collision_shifts: int = 0
    range_presets: list[dict[str, Any]] = field(default_factory=list)
    total_dialogues: int = 0


def _resolve_job_and_transcript(
    *,
    output: Path,
    job_state_path: Path | None,
    video_path: Path | None,
    transcript_path: Path | None,
    preset: str,
    ranges: Sequence[CaptionRange | dict[str, Any]],
    caption_mode: CaptionMode | None,
    first_seconds: float,
    smart_max_moments: int,
    smart_max_coverage: float,
    min_gap_sec: float,
    smart_hook_window_sec: float,
    smart_hook_preset: str,
    highlight_mode: HighlightMode,
    max_words_per_line: int,
    max_lines: int,
    uppercase: bool | None,
    tail_linger_sec: float,
    min_last_word_sec: float,
    timing_offset_ms: int,
    align_words: Literal["off", "auto", "ctc"],
    language: str,
    glossary: Sequence[str],
    allow_fallback_asr: bool,
    project_name: str,
    text_corrections: Mapping[str, str] | None,
    style_rotation: Sequence[str],
    exclude_terms: Sequence[str] | None,
    theme: str,
    theme_path: str,
    channel_profile: str,
    allow_over_broll: bool | None,
    caption_size: CaptionSize | None,
    caption_position: CaptionPosition | None,
    size_rotation: Sequence[CaptionSize],
) -> _CaptionGenerationState:
    if job_state_path is not None:
        job_path = _prepare_job_copy(Path(job_state_path), output)
        job = read_json_model(job_path, JobState)
        transcript, _ = _load_transcript(
            job,
            job_path,
            Path(transcript_path) if transcript_path else None,
        )
    else:
        video = Path(str(video_path)).expanduser().resolve()
        transcript, resolved_transcript = resolve_transcript(
            video,
            transcript_path=transcript_path,
            work_dir=output / "work",
            language=language,
            glossary=glossary,
            allow_fallback_asr=allow_fallback_asr,
        )
        job, job_path = _standalone_job(
            output,
            video,
            resolved_transcript,
        )
    job_glossary = tuple(
        str(term)
        for term in (getattr(job, "glossary", []) or [])
        if str(term).strip()
    )
    job_corrections = dict(getattr(job, "text_corrections", {}) or {})
    inherited_corrections = _cut_manifest_text_corrections(job, job_path)
    effective_text_corrections: dict[str, str] = {
        **inherited_corrections,
        **job_corrections,
        **dict(text_corrections or {}),
    }
    effective_glossary = tuple(
        dict.fromkeys(
            [
                *job_glossary,
                *(str(term) for term in glossary if str(term).strip()),
            ]
        )
    )
    if effective_glossary or effective_text_corrections:
        transcript = sanitize_transcript_text(
            transcript,
            glossary=effective_glossary,
            replacements=effective_text_corrections or None,
        )
    effective_channel_profile = channel_profile or str(
        getattr(job, "channel_profile", "") or ""
    )
    job_profile = None
    if effective_channel_profile:
        job_profile = load_channel_profile(
            effective_channel_profile,
            search_from=job_path.parent,
        )
        if not theme:
            theme = job_profile.theme
        if preset == "auto":
            preset = job_profile.caption_preset
    effective_allow_over_broll = (
        allow_over_broll
        if allow_over_broll is not None
        else bool(getattr(job_profile, "captions_allow_over_broll", False))
    )
    portrait = transcript.height > transcript.width
    if caption_size is not None:
        effective_caption_size: CaptionSize = caption_size
    elif portrait:
        effective_caption_size = "grande"
    elif job_profile is not None:
        effective_caption_size = job_profile.caption_size
    else:
        effective_caption_size = "media"
    if caption_position is not None:
        effective_caption_position: CaptionPosition = caption_position
    elif portrait:
        effective_caption_position = "lower_third"
    elif job_profile is not None:
        effective_caption_position = job_profile.caption_position
    else:
        effective_caption_position = "bottom"
    return _CaptionGenerationState(
        output=output,
        job_state_path=job_state_path,
        video_path=video_path,
        transcript_path=transcript_path,
        preset=preset,
        ranges=ranges,
        caption_mode=caption_mode,
        first_seconds=first_seconds,
        smart_max_moments=smart_max_moments,
        smart_max_coverage=smart_max_coverage,
        min_gap_sec=min_gap_sec,
        smart_hook_window_sec=smart_hook_window_sec,
        smart_hook_preset=smart_hook_preset,
        highlight_mode=highlight_mode,
        max_words_per_line=max_words_per_line,
        max_lines=max_lines,
        uppercase=uppercase,
        tail_linger_sec=tail_linger_sec,
        min_last_word_sec=min_last_word_sec,
        timing_offset_ms=timing_offset_ms,
        align_words=align_words,
        language=language,
        glossary=glossary,
        allow_fallback_asr=allow_fallback_asr,
        project_name=project_name,
        text_corrections=text_corrections,
        style_rotation=style_rotation,
        exclude_terms=exclude_terms,
        theme=theme,
        theme_path=theme_path,
        channel_profile=channel_profile,
        allow_over_broll=allow_over_broll,
        caption_size=caption_size,
        caption_position=caption_position,
        size_rotation=size_rotation,
        job=job,
        job_path=job_path,
        transcript=transcript,
        effective_text_corrections=effective_text_corrections,
        effective_channel_profile=effective_channel_profile,
        effective_allow_over_broll=effective_allow_over_broll,
        effective_caption_size=effective_caption_size,
        effective_caption_position=effective_caption_position,
        job_profile=job_profile,
    )


def _resolve_caption_ranges(state: _CaptionGenerationState) -> None:
    explicit_ranges = [
        raw_range
        if isinstance(raw_range, CaptionRange)
        else CaptionRange.model_validate(raw_range)
        for raw_range in state.ranges
    ]
    effective_mode: CaptionMode = (
        state.caption_mode
        if state.caption_mode is not None
        else ("ranges" if explicit_ranges else "full")
    )
    selected_moments: list[SmartCaptionMoment] = []
    selection_diff: list[dict[str, Any]] = []
    computed_ranges = explicit_ranges
    rotation_sizes = [item for item in state.size_rotation if item]
    for size in rotation_sizes:
        if size not in ("pequena", "media", "grande"):
            raise ValueError("invalid_caption_size")
    if effective_mode == "ranges":
        if not explicit_ranges:
            raise ValueError("missing_caption_ranges")
    elif effective_mode == "full":
        computed_ranges = []
    elif effective_mode == "first_30s":
        computed_ranges = select_first_seconds_range(
            state.transcript,
            first_seconds=state.first_seconds,
            preset=state.preset,
        )
        if not computed_ranges:
            raise ValueError("empty_ass_events")
    else:
        blocked_windows = _occupancy_windows(
            state.job,
            state.job_path,
            ("V3", "V4"),
            "motion",
        )
        soft_windows = (
            []
            if state.effective_allow_over_broll
            else _occupancy_windows(
                state.job,
                state.job_path,
                ("V2",),
                "broll",
            )
        )
        smart_kwargs: dict[str, Any] = {
            "hook_window_sec": state.smart_hook_window_sec,
            "max_moments": state.smart_max_moments,
            "max_coverage_ratio": state.smart_max_coverage,
            "min_gap_sec": float(state.min_gap_sec),
            "hook_preset": state.smart_hook_preset,
            "body_preset": state.preset,
            "style_rotation": state.style_rotation,
            "exclude_terms": state.exclude_terms,
            "captions_per_minute": (
                state.job_profile.smart_captions_per_min
                if state.job_profile is not None
                else None
            ),
            "captions_window_sec": (
                state.job_profile.smart_captions_window_sec
                if state.job_profile is not None
                else 60.0
            ),
        }
        if not blocked_windows and not soft_windows:
            selected_moments = select_smart_caption_ranges(
                state.transcript,
                blocked_windows=[],
                soft_windows=[],
                **smart_kwargs,
            )
            selection_diff = []
        else:
            resolved_exclude_terms = (
                _DEFAULT_EXCLUDE_TERMS
                if state.exclude_terms is None
                else tuple(
                    str(term)
                    for term in state.exclude_terms
                    if str(term).strip()
                )
            )
            precomputed_candidates = _candidate_windows(
                state.transcript,
                hook_window_sec=state.smart_hook_window_sec,
                min_moment_sec=2.2,
                max_moment_sec=8.5,
                exclude_terms=resolved_exclude_terms,
            )
            selected_moments = select_smart_caption_ranges(
                state.transcript,
                blocked_windows=blocked_windows,
                soft_windows=soft_windows,
                precomputed_candidates=precomputed_candidates,
                **smart_kwargs,
            )
            suggested_moments = select_smart_caption_ranges(
                state.transcript,
                blocked_windows=[],
                soft_windows=[],
                precomputed_candidates=precomputed_candidates,
                **smart_kwargs,
            )
            selection_diff = _selection_diff(
                suggested_moments,
                selected_moments,
                blocked_windows,
                soft_windows,
            )
        if not selected_moments:
            raise ValueError("empty_ass_events")
        if rotation_sizes:
            selected_moments = [
                item.model_copy(
                    update={
                        "caption_size": rotation_sizes[
                            min(
                                len(rotation_sizes) - 1,
                                index
                                * len(rotation_sizes)
                                // len(selected_moments),
                            )
                        ]
                    }
                )
                for index, item in enumerate(selected_moments)
            ]
        computed_ranges = [
            CaptionRange(
                start_sec=item.start_sec,
                end_sec=item.end_sec,
                preset=item.preset,
                caption_size=item.caption_size,
                caption_position=item.caption_position,
            )
            for item in selected_moments
        ]
    source_video = _resolve_path(
        state.job_path.parent,
        state.job.source_video,
    )
    range_windows = [
        (item.start_sec, item.end_sec) for item in computed_ranges
    ]
    if not range_windows:
        range_windows = [(0.0, state.transcript.edited_duration_sec)]
    find_dirs: list[Path] = []
    if state.job_state_path:
        find_dirs.append(Path(state.job_state_path).parent)
    if state.job.project_dir:
        find_dirs.append(Path(state.job.project_dir))
    cut_aligned_words_path = _find_cut_aligned_words(
        state.job_path,
        find_dirs,
        job=state.job,
    )
    transcript, alignment = align_transcript_ranges(
        state.transcript,
        source_video,
        range_windows,
        mode=state.align_words,
        cut_aligned_words_path=cut_aligned_words_path,
        work_dir=state.output,
    )
    state.explicit_ranges = explicit_ranges
    state.effective_mode = effective_mode
    state.selected_moments = selected_moments
    state.selection_diff = selection_diff
    state.computed_ranges = computed_ranges
    state.range_windows = range_windows
    state.rotation_sizes = rotation_sizes
    state.transcript = transcript
    state.alignment = alignment
    state.alignment_applied = bool(alignment.get("applied"))
    state.reused_cut_alignments = int(
        alignment.get("reused_cut_alignments", 0)
    )
    state.reused_cut_words_count = _reused_cut_words_count(
        transcript,
        range_windows,
        alignment,
    )
    (
        state.width,
        state.height,
        state.fps_num,
        state.fps_den,
    ) = _project_geometry(state.job, state.job_path, transcript)


def _resolve_fonts_and_warnings(state: _CaptionGenerationState) -> None:
    alignment_applied = bool(state.alignment.get("applied"))
    state.alignment_applied = alignment_applied
    state.effective_tail_linger_sec = min(
        float(state.tail_linger_sec),
        0.25,
    )
    state.chunk_warnings = []
    state.tail_linger_notes = []
    max_sentence_tail_expand_sec = (
        0.12 if alignment_applied else 0.45
    )
    brand_theme = (
        load_brand_theme(
            state.theme or "default",
            theme_path=state.theme_path or None,
            search_from=state.job_path.parent,
        )
        if state.theme or state.theme_path
        else None
    )
    chunks = build_caption_chunks(
        state.transcript,
        state.computed_ranges,
        preset=state.preset,
        width=state.width,
        height=state.height,
        max_words_per_line=state.max_words_per_line,
        max_lines=state.max_lines,
        uppercase=state.uppercase,
        tail_linger_sec=float(state.tail_linger_sec),
        min_last_word_sec=state.min_last_word_sec,
        timing_offset_ms=state.timing_offset_ms,
        max_sentence_tail_expand_sec=max_sentence_tail_expand_sec,
        text_corrections=state.effective_text_corrections or None,
        alignment_applied=alignment_applied,
        warnings_out=state.chunk_warnings,
        tail_linger_note_out=state.tail_linger_notes,
        theme=brand_theme,
        smart_hygiene=state.effective_mode == "smart",
        caption_size=state.effective_caption_size,
        caption_position=state.effective_caption_position,
    )
    fonts_resolved: list[str] = []
    font_status_cache: dict[
        tuple[str, tuple[str, ...]],
        tuple[str, str],
    ] = {}
    for chunk in chunks:
        requested_font = str(chunk.preset.font_name or "")
        font_cache_key = (
            requested_font,
            tuple(chunk.preset.font_fallbacks),
        )
        font_result = font_status_cache.get(font_cache_key)
        if font_result is None:
            font_result = resolve_installed_font_status(chunk.preset)
            font_status_cache[font_cache_key] = font_result
        resolved_font, font_status = font_result
        if resolved_font and resolved_font not in fonts_resolved:
            fonts_resolved.append(resolved_font)
        if not requested_font:
            continue
        declared_fallbacks = {
            str(fallback).casefold()
            for fallback in chunk.preset.font_fallbacks
        }
        fallback_outside_declared = (
            resolved_font.casefold() != requested_font.casefold()
            and resolved_font.casefold() not in declared_fallbacks
        )
        if font_status == "missing" or fallback_outside_declared:
            font_warning = (
                "caption_font_fallback_used:"
                f"{requested_font}->{resolved_font}"
            )
            if font_warning not in state.chunk_warnings:
                state.chunk_warnings.append(font_warning)
    state.font_resolved_text = ",".join(fonts_resolved)
    sizes_used: list[str] = []
    for chunk in chunks:
        chunk_size = chunk.caption_size or state.effective_caption_size
        if chunk_size not in sizes_used:
            sizes_used.append(chunk_size)
    state.sizes_used = sizes_used
    state.chunks = chunks


def _apply_audio_clamp_and_collisions(
    state: _CaptionGenerationState,
) -> None:
    chunks = state.chunks
    tail_linger_sec = float(state.tail_linger_sec)
    dialogue_candidates = _dialogue_wav_candidates(
        state.job,
        state.job_path,
        state.output,
    )
    has_dialogue_wav = any(
        candidate.is_file() for candidate in dialogue_candidates
    )
    needed_until_sec = (
        max(chunk.end_sec for chunk in chunks) + 0.5
        if chunks
        else None
    )
    clamped_chunks_count = 0
    edited_audio = None
    if has_dialogue_wav:
        edited_audio = _load_edited_audio_16k(
            state.job,
            state.job_path,
            state.output,
            needed_until_sec=needed_until_sec,
            dialogue_candidates=dialogue_candidates,
        )
    if edited_audio is not None:
        audio_16k, audio_sample_rate = edited_audio
        chunks, clamped_chunks_count = clamp_chunks_to_edited_audio(
            chunks,
            audio_16k,
            audio_sample_rate,
            tail_linger_sec=tail_linger_sec,
        )
    else:
        envelope = load_audio_envelope(state.job)
        if envelope is not None and envelope.rms_db_10ms:
            chunks, clamped_chunks_count = clamp_chunks_to_edited_audio(
                chunks,
                np.zeros(0),
                16000,
                tail_linger_sec=tail_linger_sec,
                envelope_db=envelope.rms_db_10ms,
            )
        else:
            edited_audio = _load_edited_audio_16k(
                state.job,
                state.job_path,
                state.output,
                needed_until_sec=needed_until_sec,
                dialogue_candidates=dialogue_candidates,
            )
            if edited_audio is not None:
                audio_16k, audio_sample_rate = edited_audio
                chunks, clamped_chunks_count = clamp_chunks_to_edited_audio(
                    chunks,
                    audio_16k,
                    audio_sample_rate,
                    tail_linger_sec=tail_linger_sec,
                )
    collision_shifts = 0
    for start_sec, end_sec in _motion_bottom_windows(
        state.job,
        state.job_path,
    ):
        for chunk in chunks:
            if (
                chunk.caption_position
                or state.effective_caption_position
            ) == "center":
                # Centered captions already sit outside the bottom
                # band; forcing \an8 would move them to the top.
                continue
            if (
                not chunk.avoid_bottom_overlap
                and chunk.start_sec < end_sec
                and chunk.end_sec > start_sec
            ):
                chunk.avoid_bottom_overlap = True
                collision_shifts += 1
    state.chunk_warnings = [
        warning
        for warning in state.chunk_warnings
        if warning != "tail_linger_clamped"
    ]
    state.chunks = chunks
    state.clamped_chunks_count = clamped_chunks_count
    state.collision_shifts = collision_shifts


_STAGE_MANIFEST_KEYS = frozenset({"captions", "broll", "motion", "audio", "shorts"})


def _compile_envelope_for_state(
    job_state_path: Path,
    kdenlive_path: Path,
) -> None:
    job = read_json_model(job_state_path, JobState)
    filtered = {
        key: value
        for key, value in (job.manifests or {}).items()
        if key in _STAGE_MANIFEST_KEYS
    }
    if len(filtered) == len(job.manifests or {}):
        compile_envelope_kdenlive(job_state_path, kdenlive_path)
        return
    temporary = job_state_path.with_name(
        f".{job_state_path.stem}.compile.{time.time_ns()}.json"
    )
    try:
        write_json_atomic(
            temporary,
            job.model_copy(update={"manifests": filtered}),
        )
        compile_envelope_kdenlive(temporary, kdenlive_path)
    finally:
        temporary.unlink(missing_ok=True)


def _write_outputs_and_manifest(
    state: _CaptionGenerationState,
    *,
    _gen_started: float,
) -> CaptionGenerateResult:
    chunks = state.chunks
    alignment = state.alignment
    range_presets = _range_presets(
        state.computed_ranges,
        state.selected_moments,
    )
    state.range_presets = range_presets
    source_stem = Path(state.job.source_video).stem
    stage_path: Path | None = None
    job_stem = (
        state.job_path.name[: -len("_job_state.json")]
        if state.job_path.name.endswith("_job_state.json")
        else ""
    )
    short_stem = (
        job_stem
        if job_stem.startswith("short_")
        else (
            state.job_path.parent.name
            if state.job_path.parent.name.startswith("short_")
            else ""
        )
    )
    if state.project_name:
        stem = _project_stem(state.job, state.project_name)
    elif short_stem:
        stem = f"{short_stem}_captions"
    else:
        stem = f"{source_stem}_captions"
    kdenlive_path, stage_path = resolve_target_kdenlive_path(
        state.output,
        state.job,
        project_name=state.project_name,
        stage="captions",
    )
    if state.project_name or short_stem:
        stage_path = None
    use_dados = (
        int(getattr(state.job, "layout_version", 1) or 1) >= 2
        or (state.job_path.parent / "_dados").is_dir()
    )
    layout = ensure_project_layout(state.output) if use_dados else None
    ass_path = (
        layout.legendas_dir / f"{kdenlive_path.stem}.ass"
        if layout is not None
        else Path(str(kdenlive_path) + ".ass")
    )
    srt_path = (
        layout.legendas_dir / f"{stem}.srt"
        if layout is not None
        else state.output / f"{stem}.srt"
    )
    write_captions_files(
        chunks,
        ass_path,
        srt_path,
        highlight_mode=state.highlight_mode,
    )
    total_dialogues = dialogue_count(chunks, state.highlight_mode)
    state.total_dialogues = total_dialogues
    first_start = chunks[0].start_sec
    last_end = chunks[-1].end_sec
    caption_plan = CaptionPlan(
        source_video=state.job.source_video,
        width=state.width,
        height=state.height,
        fps_num=state.fps_num,
        fps_den=state.fps_den,
        preset=state.preset,
        font_resolved=state.font_resolved_text,
        caption_size=state.effective_caption_size,
        caption_position=state.effective_caption_position,
        sizes_used=state.sizes_used,
        caption_mode=state.effective_mode,
        highlight_mode=state.highlight_mode,
        tail_linger_sec=state.effective_tail_linger_sec,
        timing_offset_ms=state.timing_offset_ms,
        selected_moments=state.selected_moments,
        range_presets=range_presets,
        reused_cut_alignments=state.reused_cut_alignments,
        reused_cut_alignments_unit="sentences",
        reused_cut_words_count=int(state.reused_cut_words_count),
        selection_diff=state.selection_diff,
        collision_shifts=int(state.collision_shifts),
        clamped_chunks_count=int(state.clamped_chunks_count),
        chunks=chunks,
        dialogue_count=total_dialogues,
    )
    plan_path = (
        layout.legendas_dir / "captions_plan.json"
        if layout is not None
        else state.output / "assets" / "captions" / "captions_plan.json"
    )
    write_json_atomic(plan_path, caption_plan)
    replay_spec: dict[str, Any] = {
        "output_dir": str(state.output.resolve()),
        "preset": state.preset,
        "ranges": [
            item.model_dump(mode="json")
            for item in state.explicit_ranges
        ],
        "caption_mode": state.effective_mode,
        "first_seconds": state.first_seconds,
        "smart_max_moments": state.smart_max_moments,
        "smart_max_coverage": state.smart_max_coverage,
        "smart_hook_window_sec": state.smart_hook_window_sec,
        "smart_hook_preset": state.smart_hook_preset,
        "highlight_mode": state.highlight_mode,
        "max_words_per_line": state.max_words_per_line,
        "max_lines": state.max_lines,
        "uppercase": state.uppercase,
        "tail_linger_sec": float(state.tail_linger_sec),
        "min_last_word_sec": state.min_last_word_sec,
        "timing_offset_ms": state.timing_offset_ms,
        "align_words": state.align_words,
        "language": state.language,
        "glossary": list(state.glossary),
        "allow_fallback_asr": state.allow_fallback_asr,
        "project_name": state.project_name,
        "text_corrections": (
            state.effective_text_corrections
            if state.effective_text_corrections
            else None
        ),
        "min_gap_sec": float(state.min_gap_sec),
        "style_rotation": list(state.style_rotation),
        "exclude_terms": (
            list(state.exclude_terms)
            if state.exclude_terms is not None
            else None
        ),
        "theme": state.theme,
        "theme_path": state.theme_path,
        "channel_profile": state.effective_channel_profile,
        "allow_over_broll": state.effective_allow_over_broll,
        "caption_size": state.effective_caption_size,
        "caption_position": state.effective_caption_position,
        "size_rotation": list(state.rotation_sizes),
    }
    manifest = StageManifest(
        stage="captions",
        base_video=state.job.base_video or state.job.source_video,
        assets=[
            AssetEntry(
                asset_id="captions_ass",
                stage="captions",
                kind="subtitle",
                path=str(ass_path.resolve()),
                start_sec=first_start,
                end_sec=last_end,
                duration_sec=last_end - first_start,
                z_hint=40,
                provider="generated",
                license="generated",
                meta={
                    "highlight_mode": state.highlight_mode,
                    "preset": _unique_presets(chunks),
                    "font_resolved": state.font_resolved_text,
                    "dialogue_count": total_dialogues,
                },
            )
        ],
        kdenlive_path=str(kdenlive_path.resolve()),
        created_at_utc=datetime.now(UTC).isoformat(),
        meta={
            "replay_spec": replay_spec,
            "font_resolved": state.font_resolved_text,
        },
    )
    manifest_path = (
        layout.manifests_dir / "captions.json"
        if layout is not None
        else state.output / "manifests" / "captions.json"
    )
    upsert_stage_manifest(
        state.job_path,
        manifest,
        manifest_path,
        kdenlive_path=kdenlive_path,
    )
    _compile_envelope_for_state(
        state.job_path,
        kdenlive_path,
    )
    sidecar_ass = kdenlive_path.with_name(f"{kdenlive_path.name}.ass")
    if not sidecar_ass.is_file():
        raise ValueError("ass_sidecar_missing")
    if stage_path is not None:
        stage_path.parent.mkdir(parents=True, exist_ok=True)
        copy_kdenlive_with_sidecar(kdenlive_path, stage_path)
    try:
        record_stage_metric(
            state.output,
            "captions",
            time.perf_counter() - _gen_started,
            {
                "caption_mode": state.effective_mode,
                "chunks": len(chunks),
            },
        )
    except Exception as exc:  # noqa: BLE001 - reported in warnings
        state.chunk_warnings.append(
            f"run_metrics_failed: {type(exc).__name__}"
        )
    return CaptionGenerateResult(
        kdenlive_path=str(kdenlive_path.resolve()),
        ass_path=str(ass_path.resolve()),
        srt_path=str(srt_path.resolve()),
        manifest_path=str(manifest_path.resolve()),
        job_state_path=str(state.job_path.resolve()),
        caption_plan_path=str(plan_path.resolve()),
        preset_used=_unique_presets(chunks),
        font_resolved=state.font_resolved_text,
        chunk_count=len(chunks),
        dialogue_count=total_dialogues,
        transcript_origin=state.transcript.origin,
        alignment_applied=state.alignment_applied,
        aligned_sentences=int(alignment.get("aligned_sentences", 0)),
        reused_cut_alignments=state.reused_cut_alignments,
        reused_cut_alignments_unit="sentences",
        reused_cut_words_count=int(state.reused_cut_words_count),
        selection_diff=state.selection_diff,
        collision_shifts=int(state.collision_shifts),
        clamped_chunks_count=int(state.clamped_chunks_count),
        reuse_reason=str(alignment.get("reuse_reason", "")),
        effective_tail_linger_sec=float(
            state.effective_tail_linger_sec
        ),
        tail_linger_note=(
            state.tail_linger_notes[0]
            if state.tail_linger_notes
            else ""
        ),
        warnings=state.chunk_warnings,
        range_presets=range_presets,
        alignment_reason=str(alignment.get("reason", "")),
        caption_mode=state.effective_mode,
        caption_size=state.effective_caption_size,
        caption_position=state.effective_caption_position,
        sizes_used=state.sizes_used,
        selected_moments=state.selected_moments,
    )


def generate_captions_project(
    *,
    output_dir: Path,
    job_state_path: Path | None = None,
    video_path: Path | None = None,
    transcript_path: Path | None = None,
    preset: str = "auto",
    ranges: Sequence[CaptionRange | dict[str, Any]] = (),
    caption_mode: CaptionMode | None = None,
    first_seconds: float = 30.0,
    smart_max_moments: int = 0,
    smart_max_coverage: float = 0.28,
    min_gap_sec: float = 18.0,
    smart_hook_window_sec: float = 30.0,
    smart_hook_preset: str = "",
    highlight_mode: HighlightMode = "active_word",
    max_words_per_line: int = 0,
    max_lines: int = 0,
    uppercase: bool | None = None,
    tail_linger_sec: float = 0.22,
    min_last_word_sec: float = 0.22,
    timing_offset_ms: int = 0,
    align_words: Literal["off", "auto", "ctc"] = "off",
    language: str = "pt",
    glossary: Sequence[str] = (),
    allow_fallback_asr: bool = True,
    project_name: str = "",
    text_corrections: Mapping[str, str] | None = None,
    style_rotation: Sequence[str] = (),
    exclude_terms: Sequence[str] | None = None,
    theme: str = "",
    theme_path: str = "",
    channel_profile: str = "",
    allow_over_broll: bool | None = None,
    caption_size: CaptionSize | None = None,
    caption_position: CaptionPosition | None = None,
    size_rotation: Sequence[CaptionSize] = (),
) -> CaptionGenerateResult:
    _gen_started = time.perf_counter()
    configure_clean_cli()
    if job_state_path is None and video_path is None:
        raise ValueError("missing_caption_input")
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    state = _resolve_job_and_transcript(
        output=output, job_state_path=job_state_path, video_path=video_path,
        transcript_path=transcript_path, preset=preset, ranges=ranges,
        caption_mode=caption_mode, first_seconds=first_seconds,
        smart_max_moments=smart_max_moments,
        smart_max_coverage=smart_max_coverage, min_gap_sec=min_gap_sec,
        smart_hook_window_sec=smart_hook_window_sec,
        smart_hook_preset=smart_hook_preset, highlight_mode=highlight_mode,
        max_words_per_line=max_words_per_line, max_lines=max_lines,
        uppercase=uppercase, tail_linger_sec=tail_linger_sec,
        min_last_word_sec=min_last_word_sec,
        timing_offset_ms=timing_offset_ms, align_words=align_words,
        language=language, glossary=glossary,
        allow_fallback_asr=allow_fallback_asr, project_name=project_name,
        text_corrections=text_corrections, style_rotation=style_rotation,
        exclude_terms=exclude_terms, theme=theme, theme_path=theme_path,
        channel_profile=channel_profile,
        allow_over_broll=allow_over_broll, caption_size=caption_size,
        caption_position=caption_position, size_rotation=size_rotation,
    )
    _resolve_caption_ranges(state)
    _resolve_fonts_and_warnings(state)
    _apply_audio_clamp_and_collisions(state)
    return _write_outputs_and_manifest(state, _gen_started=_gen_started)

def replay_captions_project(
    job_state_path: Path | str,
) -> CaptionGenerateResult:
    """Re-run caption generation from the stored ``replay_spec``.

    The spec lives in ``manifests/captions.json -> meta`` and keeps
    only serializable generation parameters, so downstream refresh
    (e.g. after a B-roll review) recomputes occupancy/anticollision
    against the current manifests without sibling imports.
    """
    job_path = Path(job_state_path).expanduser().resolve()
    job = read_json_model(job_path, JobState)
    raw = (job.manifests or {}).get("captions")
    spec: Any = None
    if raw:
        manifest_path = _resolve_path(job_path.parent, raw)
        if manifest_path.is_file():
            try:
                manifest = read_json_model(manifest_path, StageManifest)
            except ValueError:
                manifest = None
            if manifest is not None:
                spec = (manifest.meta or {}).get("replay_spec")
    if not isinstance(spec, dict) or not spec:
        raise ValueError("captions_replay_spec_missing")
    validated = _validate_replay_spec(spec)
    output_dir = Path(str(validated.pop("output_dir", job_path.parent)))
    return generate_captions_project(
        output_dir=output_dir,
        job_state_path=job_path,
        **validated,
    )


def render_captions_kdenlive(
    kdenlive_path: Path,
    output_mp4_path: Path | None = None,
    *,
    mode: Literal["preview", "final"] = "final",
    use_nvenc: bool = True,
    auto_suffix_if_locked: bool = True,
) -> MeltRenderResult:
    project = Path(kdenlive_path)
    output = Path(output_mp4_path) if output_mp4_path is not None else project.with_suffix(".mp4")
    return render_kdenlive_mp4(
        project,
        output,
        mode=mode,
        use_nvenc=use_nvenc,
        auto_suffix_if_locked=auto_suffix_if_locked,
    )
