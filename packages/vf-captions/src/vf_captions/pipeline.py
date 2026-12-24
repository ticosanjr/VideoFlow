"""Kdenlive-first caption pipeline with opt-in MP4 rendering."""

from __future__ import annotations

import json
import tempfile
import time
import wave
from collections.abc import Mapping, Sequence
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
from vf_core.melt import MeltRenderResult, render_kdenlive_mp4
from vf_core.profiles import load_channel_profile
from vf_core.themes import load_brand_theme
from vf_core.timeline_occupancy import load_timeline_occupancy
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
    select_first_seconds_range,
    select_smart_caption_ranges,
)

HighlightMode = Literal["active_word", "karaoke_fill"]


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


def _find_cut_aligned_words(
    job_path: Path,
    extra_dirs: Sequence[Path] = (),
    *,
    job: JobState | None = None,
) -> Path | None:
    """Locate vf-cut's ``aligned_words.json`` near the job state."""
    candidates: list[Path] = []
    if job is not None and job.cut_aligned_words_path:
        candidates.append(_resolve_path(job_path.parent, job.cut_aligned_words_path))
    for base in [job_path.parent, *extra_dirs]:
        candidates.extend(
            [
                base / "aligned_words.json",
                base / "work" / "aligned_words.json",
                base.parent / "work" / "aligned_words.json",
            ]
        )
    seen: set[Path] = set()
    for candidate in candidates:
        resolved = candidate.resolve()
        if resolved in seen:
            continue
        seen.add(resolved)
        if resolved.is_file():
            return resolved
    return None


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
) -> tuple[Any, int] | None:
    """Edited-timeline mono 16 kHz audio, best-effort (or ``None``).

    Prefers ``dialogue_a1_norm.wav``; otherwise rebuilds the edited
    track by concatenating the BaseTimeline audio clip slices from
    the source video. Any failure leaves caption timing untouched.
    """
    try:
        for candidate in _dialogue_wav_candidates(job, job_path, output):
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
        total_frames = max(clip.timeline_in_frame + clip.duration_frames for clip in clips)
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
    except Exception:  # noqa: BLE001 - acoustic clamp is best-effort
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
    tracks: tuple[str, ...],
    stage: str,
) -> list[tuple[float, float]]:
    """Occupied windows from the shared bus, manifest fallback."""
    try:
        occupancy = load_timeline_occupancy(job_path)
    except Exception:  # noqa: BLE001 - best-effort bus read
        occupancy = None
    if occupancy is not None and occupancy.windows:
        return occupancy.intervals(tracks=tracks)  # type: ignore[arg-type]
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

    if job_state_path is not None:
        job_path = _prepare_job_copy(
            Path(job_state_path),
            output,
        )
        job = read_json_model(job_path, JobState)
        transcript, resolved_transcript = _load_transcript(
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

    _job_glossary = tuple(
        str(term) for term in (getattr(job, "glossary", []) or []) if str(term).strip()
    )
    _job_corrections = dict(getattr(job, "text_corrections", {}) or {})
    effective_text_corrections: dict[str, str] = {
        **_job_corrections,
        **dict(text_corrections or {}),
    }
    _effective_glossary = tuple(
        dict.fromkeys(
            [
                *_job_glossary,
                *(str(term) for term in glossary if str(term).strip()),
            ]
        )
    )
    if _job_glossary or _job_corrections:
        transcript = sanitize_transcript_text(
            transcript,
            glossary=_effective_glossary,
            replacements=effective_text_corrections or None,
        )
    effective_channel_profile = channel_profile or str(getattr(job, "channel_profile", "") or "")
    _job_profile = None
    if effective_channel_profile:
        _job_profile = load_channel_profile(
            effective_channel_profile,
            search_from=job_path.parent,
        )
        if not theme:
            theme = _job_profile.theme
        if preset == "auto":
            preset = _job_profile.caption_preset
    explicit_ranges = [
        raw_range if isinstance(raw_range, CaptionRange) else CaptionRange.model_validate(raw_range)
        for raw_range in ranges
    ]
    effective_mode: CaptionMode = (
        caption_mode if caption_mode is not None else ("ranges" if explicit_ranges else "full")
    )
    selected_moments: list[SmartCaptionMoment] = []
    selection_diff: list[dict[str, Any]] = []
    computed_ranges = explicit_ranges
    effective_allow_over_broll = (
        allow_over_broll
        if allow_over_broll is not None
        else bool(getattr(_job_profile, "captions_allow_over_broll", False))
    )
    _portrait = transcript.height > transcript.width
    if caption_size is not None:
        effective_caption_size: CaptionSize = caption_size
    elif _portrait:
        effective_caption_size = "grande"
    elif _job_profile is not None:
        effective_caption_size = _job_profile.caption_size
    else:
        effective_caption_size = "media"
    if caption_position is not None:
        effective_caption_position: CaptionPosition = caption_position
    elif _portrait:
        effective_caption_position = "lower_third"
    elif _job_profile is not None:
        effective_caption_position = _job_profile.caption_position
    else:
        effective_caption_position = "bottom"
    rotation_sizes = [item for item in size_rotation if item]
    for _size in rotation_sizes:
        if _size not in ("pequena", "media", "grande"):
            raise ValueError("invalid_caption_size")
    if effective_mode == "ranges":
        if not explicit_ranges:
            raise ValueError("missing_caption_ranges")
    elif effective_mode == "full":
        computed_ranges = []
    elif effective_mode == "first_30s":
        computed_ranges = select_first_seconds_range(
            transcript,
            first_seconds=first_seconds,
            preset=preset,
        )
        if not computed_ranges:
            raise ValueError("empty_ass_events")
    else:
        blocked_windows = _occupancy_windows(job, job_path, ("V3", "V4"), "motion")
        soft_windows = (
            []
            if effective_allow_over_broll
            else _occupancy_windows(job, job_path, ("V2",), "broll")
        )
        smart_kwargs: dict[str, Any] = {
            "hook_window_sec": smart_hook_window_sec,
            "max_moments": smart_max_moments,
            "max_coverage_ratio": smart_max_coverage,
            "min_gap_sec": float(min_gap_sec),
            "hook_preset": smart_hook_preset,
            "body_preset": preset,
            "style_rotation": style_rotation,
            "exclude_terms": exclude_terms,
            "captions_per_minute": (
                _job_profile.smart_captions_per_min if _job_profile is not None else None
            ),
            "captions_window_sec": (
                _job_profile.smart_captions_window_sec if _job_profile is not None else 60.0
            ),
        }
        selected_moments = select_smart_caption_ranges(
            transcript,
            blocked_windows=blocked_windows,
            soft_windows=soft_windows,
            **smart_kwargs,
        )
        suggested_moments = select_smart_caption_ranges(
            transcript,
            blocked_windows=[],
            soft_windows=[],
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
            # Contiguous chronological bands: moment i of N takes
            # rotation band i * len(rotation) // N (1st third
            # pequena, 2nd media, 3rd grande for the 3-size list).
            selected_moments = [
                item.model_copy(
                    update={
                        "caption_size": rotation_sizes[
                            min(
                                len(rotation_sizes) - 1,
                                index * len(rotation_sizes) // len(selected_moments),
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

    source_video = _resolve_path(job_path.parent, job.source_video)
    range_windows = [(item.start_sec, item.end_sec) for item in computed_ranges]
    if not range_windows:
        range_windows = [(0.0, transcript.edited_duration_sec)]
    find_dirs: list[Path] = []
    if job_state_path:
        find_dirs.append(Path(job_state_path).parent)
    if job.project_dir:
        find_dirs.append(Path(job.project_dir))
    cut_aligned_words_path = _find_cut_aligned_words(
        job_path,
        find_dirs,
        job=job,
    )
    transcript, alignment = align_transcript_ranges(
        transcript,
        source_video,
        range_windows,
        mode=align_words,
        cut_aligned_words_path=cut_aligned_words_path,
        work_dir=output,
    )
    reused_cut_alignments = int(alignment.get("reused_cut_alignments", 0))
    reused_cut_words_count = _reused_cut_words_count(transcript, range_windows, alignment)
    width, height, fps_num, fps_den = _project_geometry(
        job,
        job_path,
        transcript,
    )
    alignment_applied = bool(alignment.get("applied"))
    effective_tail_linger_sec = min(float(tail_linger_sec), 0.25)
    chunk_warnings: list[str] = []
    tail_linger_notes: list[str] = []
    max_sentence_tail_expand_sec = 0.12 if alignment_applied else 0.45
    brand_theme = (
        load_brand_theme(
            theme or "default",
            theme_path=theme_path or None,
            search_from=job_path.parent,
        )
        if theme or theme_path
        else None
    )
    chunks = build_caption_chunks(
        transcript,
        computed_ranges,
        preset=preset,
        width=width,
        height=height,
        max_words_per_line=max_words_per_line,
        max_lines=max_lines,
        uppercase=uppercase,
        tail_linger_sec=float(tail_linger_sec),
        min_last_word_sec=min_last_word_sec,
        timing_offset_ms=timing_offset_ms,
        max_sentence_tail_expand_sec=max_sentence_tail_expand_sec,
        text_corrections=effective_text_corrections or None,
        alignment_applied=alignment_applied,
        warnings_out=chunk_warnings,
        tail_linger_note_out=tail_linger_notes,
        theme=brand_theme,
        smart_hygiene=effective_mode == "smart",
        caption_size=effective_caption_size,
        caption_position=effective_caption_position,
    )
    fonts_resolved: list[str] = []
    font_status_cache: dict[tuple[str, tuple[str, ...]], tuple[str, str]] = {}
    for _chunk in chunks:
        _requested_font = str(_chunk.preset.font_name or "")
        _font_cache_key = (
            _requested_font,
            tuple(_chunk.preset.font_fallbacks),
        )
        _font_result = font_status_cache.get(_font_cache_key)
        if _font_result is None:
            _font_result = resolve_installed_font_status(_chunk.preset)
            font_status_cache[_font_cache_key] = _font_result
        _resolved_font, _font_status = _font_result
        if _resolved_font and _resolved_font not in fonts_resolved:
            fonts_resolved.append(_resolved_font)
        if not _requested_font:
            continue
        _declared_fallbacks = {
            str(_fallback).casefold()
            for _fallback in _chunk.preset.font_fallbacks
        }
        _fallback_outside_declared = (
            _resolved_font.casefold() != _requested_font.casefold()
            and _resolved_font.casefold() not in _declared_fallbacks
        )
        if _font_status == "missing" or _fallback_outside_declared:
            _font_warning = (
                f"caption_font_fallback_used:"
                f"{_requested_font}->{_resolved_font}"
            )
            if _font_warning not in chunk_warnings:
                chunk_warnings.append(_font_warning)
    font_resolved_text = ",".join(fonts_resolved)
    sizes_used: list[str] = []
    for chunk in chunks:
        chunk_size = chunk.caption_size or effective_caption_size
        if chunk_size not in sizes_used:
            sizes_used.append(chunk_size)
    clamped_chunks_count = 0
    has_dialogue_wav = any(
        candidate.is_file() for candidate in _dialogue_wav_candidates(job, job_path, output)
    )
    edited_audio = None
    if has_dialogue_wav:
        edited_audio = _load_edited_audio_16k(
            job,
            job_path,
            output,
            needed_until_sec=(max(chunk.end_sec for chunk in chunks) + 0.5 if chunks else None),
        )
    if edited_audio is not None:
        audio_16k, audio_sample_rate = edited_audio
        chunks, clamped_chunks_count = clamp_chunks_to_edited_audio(
            chunks,
            audio_16k,
            audio_sample_rate,
            tail_linger_sec=float(tail_linger_sec),
        )
    else:
        envelope = load_audio_envelope(job)
        if envelope is not None and envelope.rms_db_10ms:
            chunks, clamped_chunks_count = clamp_chunks_to_edited_audio(
                chunks,
                np.zeros(0),
                16000,
                tail_linger_sec=float(tail_linger_sec),
                envelope_db=envelope.rms_db_10ms,
            )
        else:
            edited_audio = _load_edited_audio_16k(
                job,
                job_path,
                output,
                needed_until_sec=(max(chunk.end_sec for chunk in chunks) + 0.5 if chunks else None),
            )
            if edited_audio is not None:
                audio_16k, audio_sample_rate = edited_audio
                chunks, clamped_chunks_count = clamp_chunks_to_edited_audio(
                    chunks,
                    audio_16k,
                    audio_sample_rate,
                    tail_linger_sec=float(tail_linger_sec),
                )
    collision_shifts = 0
    for _start, _end in _motion_bottom_windows(job, job_path):
        for chunk in chunks:
            if (chunk.caption_position or effective_caption_position) == "center":
                # Centered captions already sit outside the bottom
                # band; forcing \an8 would move them to the top.
                continue
            if not chunk.avoid_bottom_overlap and chunk.start_sec < _end and chunk.end_sec > _start:
                chunk.avoid_bottom_overlap = True
                collision_shifts += 1
    chunk_warnings = [w for w in chunk_warnings if w != "tail_linger_clamped"]
    range_presets = _range_presets(computed_ranges, selected_moments)
    source_stem = Path(job.source_video).stem
    stage_path: Path | None = None
    job_stem = (
        job_path.name[: -len("_job_state.json")]
        if job_path.name.endswith("_job_state.json")
        else ""
    )
    short_stem = (
        job_stem
        if job_stem.startswith("short_")
        else (job_path.parent.name if job_path.parent.name.startswith("short_") else "")
    )
    if project_name:
        stem = _project_stem(job, project_name)
    elif short_stem:
        stem = f"{short_stem}_captions"
    else:
        stem = f"{source_stem}_captions"
    kdenlive_path, stage_path = resolve_target_kdenlive_path(
        output,
        job,
        project_name=project_name,
        stage="captions",
    )
    if project_name or short_stem:
        stage_path = None
    _use_dados = (
        int(getattr(job, "layout_version", 1) or 1) >= 2 or (job_path.parent / "_dados").is_dir()
    )
    _layout = ensure_project_layout(output) if _use_dados else None
    ass_path = (
        _layout.legendas_dir / f"{kdenlive_path.stem}.ass"
        if _layout is not None
        else Path(str(kdenlive_path) + ".ass")
    )
    srt_path = (
        _layout.legendas_dir / f"{stem}.srt" if _layout is not None else output / f"{stem}.srt"
    )
    write_captions_files(
        chunks,
        ass_path,
        srt_path,
        highlight_mode=highlight_mode,
    )
    total_dialogues = dialogue_count(chunks, highlight_mode)
    first_start = chunks[0].start_sec
    last_end = chunks[-1].end_sec
    caption_plan = CaptionPlan(
        source_video=job.source_video,
        width=width,
        height=height,
        fps_num=fps_num,
        fps_den=fps_den,
        preset=preset,
        font_resolved=font_resolved_text,
        caption_size=effective_caption_size,
        caption_position=effective_caption_position,
        sizes_used=sizes_used,
        caption_mode=effective_mode,
        highlight_mode=highlight_mode,
        tail_linger_sec=effective_tail_linger_sec,
        timing_offset_ms=timing_offset_ms,
        selected_moments=selected_moments,
        range_presets=range_presets,
        reused_cut_alignments=reused_cut_alignments,
        reused_cut_alignments_unit="sentences",
        reused_cut_words_count=int(reused_cut_words_count),
        selection_diff=selection_diff,
        collision_shifts=int(collision_shifts),
        clamped_chunks_count=int(clamped_chunks_count),
        chunks=chunks,
        dialogue_count=total_dialogues,
    )
    plan_path = (
        _layout.legendas_dir / "captions_plan.json"
        if _layout is not None
        else output / "assets" / "captions" / "captions_plan.json"
    )
    write_json_atomic(plan_path, caption_plan)
    replay_spec: dict[str, Any] = {
        "output_dir": str(output.resolve()),
        "preset": preset,
        "ranges": [item.model_dump(mode="json") for item in explicit_ranges],
        "caption_mode": effective_mode,
        "first_seconds": first_seconds,
        "smart_max_moments": smart_max_moments,
        "smart_max_coverage": smart_max_coverage,
        "smart_hook_window_sec": smart_hook_window_sec,
        "smart_hook_preset": smart_hook_preset,
        "highlight_mode": highlight_mode,
        "max_words_per_line": max_words_per_line,
        "max_lines": max_lines,
        "uppercase": uppercase,
        "tail_linger_sec": float(tail_linger_sec),
        "min_last_word_sec": min_last_word_sec,
        "timing_offset_ms": timing_offset_ms,
        "align_words": align_words,
        "language": language,
        "glossary": list(glossary),
        "allow_fallback_asr": allow_fallback_asr,
        "project_name": project_name,
        "text_corrections": (effective_text_corrections if effective_text_corrections else None),
        "min_gap_sec": float(min_gap_sec),
        "style_rotation": list(style_rotation),
        "exclude_terms": (list(exclude_terms) if exclude_terms is not None else None),
        "theme": theme,
        "theme_path": theme_path,
        "channel_profile": effective_channel_profile,
        "allow_over_broll": effective_allow_over_broll,
        "caption_size": effective_caption_size,
        "caption_position": effective_caption_position,
        "size_rotation": list(rotation_sizes),
    }
    manifest = StageManifest(
        stage="captions",
        base_video=job.base_video or job.source_video,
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
                    "highlight_mode": highlight_mode,
                    "preset": _unique_presets(chunks),
                    "font_resolved": font_resolved_text,
                    "dialogue_count": total_dialogues,
                },
            )
        ],
        kdenlive_path=str(kdenlive_path.resolve()),
        created_at_utc=datetime.now(UTC).isoformat(),
        meta={
            "replay_spec": replay_spec,
            "font_resolved": font_resolved_text,
        },
    )
    manifest_path = (
        _layout.manifests_dir / "captions.json"
        if _layout is not None
        else output / "manifests" / "captions.json"
    )
    upsert_stage_manifest(
        job_path,
        manifest,
        manifest_path,
        kdenlive_path=kdenlive_path,
    )
    compile_envelope_kdenlive(
        job_path,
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
            output,
            "captions",
            time.perf_counter() - _gen_started,
            {"caption_mode": effective_mode, "chunks": len(chunks)},
        )
    except Exception as exc:  # noqa: BLE001 - reported in warnings
        chunk_warnings.append(f"run_metrics_failed: {type(exc).__name__}")
    return CaptionGenerateResult(
        kdenlive_path=str(kdenlive_path.resolve()),
        ass_path=str(ass_path.resolve()),
        srt_path=str(srt_path.resolve()),
        manifest_path=str(manifest_path.resolve()),
        job_state_path=str(job_path.resolve()),
        caption_plan_path=str(plan_path.resolve()),
        preset_used=_unique_presets(chunks),
        font_resolved=font_resolved_text,
        chunk_count=len(chunks),
        dialogue_count=total_dialogues,
        transcript_origin=transcript.origin,
        alignment_applied=alignment_applied,
        aligned_sentences=int(alignment.get("aligned_sentences", 0)),
        reused_cut_alignments=reused_cut_alignments,
        reused_cut_alignments_unit="sentences",
        reused_cut_words_count=int(reused_cut_words_count),
        selection_diff=selection_diff,
        collision_shifts=int(collision_shifts),
        clamped_chunks_count=int(clamped_chunks_count),
        reuse_reason=str(alignment.get("reuse_reason", "")),
        effective_tail_linger_sec=float(effective_tail_linger_sec),
        tail_linger_note=tail_linger_notes[0] if tail_linger_notes else "",
        warnings=chunk_warnings,
        range_presets=range_presets,
        alignment_reason=str(alignment.get("reason", "")),
        caption_mode=effective_mode,
        caption_size=effective_caption_size,
        caption_position=effective_caption_position,
        sizes_used=sizes_used,
        selected_moments=selected_moments,
    )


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
    spec = dict(spec)
    output_dir = Path(str(spec.pop("output_dir", job_path.parent)))
    return generate_captions_project(
        output_dir=output_dir,
        job_state_path=job_path,
        **spec,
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
