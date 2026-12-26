"""Kdenlive writer for vf_decup plans (the only supported NLE target)."""

from __future__ import annotations

import json
import math
import xml.etree.ElementTree as ET
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from vf_core.contracts import write_json_atomic
from vf_core.envelope import BaseTimeline
from vf_core.kdenlive import (
    KdenliveAsset,
    KdenliveClipItem,
    KdenliveProfile,
    KdenliveProjectSpec,
    KdenliveTrackSpec,
    compile_kdenlive_project,
    validate_kdenlive_file,
)

from .models import SAMPLE_RATE, CutPlan, sample_to_frame

NleKind = Literal["kdenlive"]


class NleError(RuntimeError):
    """Raised when an NLE file cannot be written or validated."""


@dataclass(frozen=True)
class NleValidation:
    kind: NleKind
    path: str
    video_clips: int
    audio_clips: int
    quarantine_clips: int
    audio_offset_detected: bool
    ok: bool = True


def _samples_to_frames(sample: int, plan: CutPlan) -> int:
    return sample_to_frame(
        max(0, int(sample)),
        plan.media.fps_num,
        plan.media.fps_den,
        SAMPLE_RATE,
    )


def _clamp_fades(
    fade_in_frames: int,
    fade_out_frames: int,
    duration_frames: int,
) -> tuple[int, int]:
    fade_in = max(0, int(fade_in_frames))
    fade_out = max(0, int(fade_out_frames))
    limit = max(0, int(duration_frames) - 1)
    total = fade_in + fade_out
    if total <= limit:
        return fade_in, fade_out
    if limit <= 0 or total <= 0:
        return 0, 0
    scaled_in = min(fade_in, (fade_in * limit) // total)
    scaled_out = min(fade_out, limit - scaled_in)
    if scaled_in + scaled_out > limit:
        scaled_out = max(0, limit - scaled_in)
    return scaled_in, scaled_out


def _kdenlive_audio_clips(plan: CutPlan) -> list[KdenliveClipItem]:
    clips: list[KdenliveClipItem] = []
    previous_end = -1
    for segment in plan.segments:
        source_in = _samples_to_frames(
            segment.audio_source_in_sample,
            plan,
        )
        timeline_in = _samples_to_frames(
            segment.audio_timeline_in_sample,
            plan,
        )
        timeline_out = _samples_to_frames(
            segment.audio_timeline_out_sample,
            plan,
        )
        if previous_end >= 0:
            timeline_in = previous_end
        else:
            timeline_in = max(0, timeline_in)
        duration = max(1, timeline_out - timeline_in)
        total_frames = int(plan.media.total_frames)
        if total_frames > 0:
            limit = max(1, total_frames)
            if source_in + duration > limit:
                source_in = min(source_in, max(0, limit - duration))
        previous_end = timeline_in + duration
        fade_in_raw = (
            max(1, _samples_to_frames(segment.fade_in_samples, plan))
            if segment.force_fade_in
            else 0
        )
        fade_out_raw = (
            max(1, _samples_to_frames(segment.fade_out_samples, plan))
            if segment.force_fade_out
            else 0
        )
        fade_in_frames, fade_out_frames = _clamp_fades(
            fade_in_raw,
            fade_out_raw,
            duration,
        )
        clips.append(
            KdenliveClipItem(
                asset_id="source",
                timeline_in_frame=timeline_in,
                source_in_frame=source_in,
                duration_frames=duration,
                av_group_key=segment.clip_id,
                fade_in_frames=fade_in_frames,
                fade_out_frames=fade_out_frames,
            )
        )
    return clips


def _kdenlive_video_clips(plan: CutPlan) -> list[KdenliveClipItem]:
    return [
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=segment.timeline_in_frame,
            source_in_frame=segment.source_in_frame,
            duration_frames=(
                segment.source_out_frame - segment.source_in_frame
            ),
            av_group_key=segment.clip_id,
        )
        for segment in plan.segments
    ]


def build_kdenlive_spec(plan: CutPlan) -> KdenliveProjectSpec:
    """Build the canonical A1/V1 Kdenlive project spec for a plan."""
    return KdenliveProjectSpec(
        profile=KdenliveProfile(
            width=plan.media.width,
            height=plan.media.height,
            fps_num=plan.media.fps_num,
            fps_den=plan.media.fps_den,
        ),
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(Path(plan.source_path).expanduser().resolve()),
                kind="video",
                duration_frames=max(1, plan.media.total_frames),
                width=plan.media.width,
                height=plan.media.height,
                fps_num=plan.media.fps_num,
                fps_den=plan.media.fps_den,
                sample_rate=plan.media.sample_rate,
                channels=plan.media.channels or 2,
                video_index=plan.media.video_stream_index,
                audio_index=plan.media.audio_stream_index,
                bit_rate=plan.media.bit_rate,
            )
        ],
        tracks=[
            KdenliveTrackSpec(
                name="A1",
                kind="audio",
                clips=_kdenlive_audio_clips(plan),
            ),
            KdenliveTrackSpec(
                name="V1",
                kind="video",
                clips=_kdenlive_video_clips(plan),
            ),
        ],
    )


def build_base_timeline(plan: CutPlan) -> BaseTimeline:
    """Derive a reusable base timeline from the Kdenlive project spec."""
    spec = build_kdenlive_spec(plan)
    return BaseTimeline(
        source_video=str(
            Path(plan.source_path).expanduser().resolve()
        ),
        edited_duration_sec=plan.edited_duration_sec,
        profile=spec.profile,
        assets=[
            asset.model_copy(deep=True) for asset in spec.assets
        ],
        tracks=[
            track.model_copy(deep=True) for track in spec.tracks
        ],
    )


def _atomic_write_json(path: Path, payload: Mapping[str, Any]) -> Path:
    return write_json_atomic(Path(path), dict(payload))


def _aligned_word_item(word: Any) -> dict[str, object] | None:
    if isinstance(word, Mapping):
        text = str(word.get("text") or "").strip()
        start = (
            word.get("start_sample")
            if word.get("start_sample") is not None
            else word.get("acoustic_start_sample")
        )
        end = (
            word.get("end_sample")
            if word.get("end_sample") is not None
            else word.get("acoustic_end_sample")
        )
    else:
        text = str(getattr(word, "text", "") or "").strip()
        start = getattr(word, "start_sample", None)
        if start is None:
            start = getattr(word, "acoustic_start_sample", None)
        end = getattr(word, "end_sample", None)
        if end is None:
            end = getattr(word, "acoustic_end_sample", None)
    if not text or isinstance(start, bool) or isinstance(end, bool):
        return None
    if not isinstance(start, (int, float)) or not isinstance(end, (int, float)):
        return None
    start_sample = int(start)
    end_sample = int(end)
    if start_sample < 0 or end_sample <= start_sample:
        return None
    return {
        "text": text,
        "start_sample": start_sample,
        "end_sample": end_sample,
    }


def aligned_word_entries(words: Sequence[Any]) -> list[dict[str, object]]:
    entries: list[dict[str, object]] = []
    for word in words:
        item = _aligned_word_item(word)
        if item is not None:
            entries.append(item)
    return entries


def write_aligned_words(
    path: str | Path,
    words: Sequence[Any],
) -> Path:
    """Write vf-captions-compatible ``aligned_words.json`` atomically."""
    return _atomic_write_json(
        Path(path),
        {
            "version": "1.0",
            "sample_rate": SAMPLE_RATE,
            "entries": aligned_word_entries(words),
        },
    )


def _read_work_words(work_dir: Path) -> list[Any] | None:
    word_graph = work_dir / "word_graph.json"
    if word_graph.is_file():
        try:
            payload = json.loads(
                word_graph.read_text(encoding="utf-8-sig")
            )
        except (OSError, ValueError, json.JSONDecodeError):
            return None
        if isinstance(payload, Mapping):
            words = payload.get("words")
            if isinstance(words, list):
                return words
        elif isinstance(payload, list):
            return payload
    transcript = work_dir / "transcript.json"
    if transcript.is_file():
        try:
            payload = json.loads(
                transcript.read_text(encoding="utf-8-sig")
            )
        except (OSError, ValueError, json.JSONDecodeError):
            return None
        if isinstance(payload, Mapping):
            clips = payload.get("clips")
            if isinstance(clips, list):
                words: list[Any] = []
                for clip in clips:
                    if not isinstance(clip, Mapping):
                        continue
                    clip_kind = str(clip.get("kind") or "speech")
                    if clip_kind == "non_speech_audio":
                        continue
                    clip_words = clip.get("words")
                    if isinstance(clip_words, list):
                        words.extend(clip_words)
                    elif clip.get("text") and clip.get("start_sample") is not None:
                        words.append(
                            {
                                "text": clip.get("text"),
                                "start_sample": clip.get("start_sample"),
                                "end_sample": clip.get("end_sample"),
                            }
                        )
                return words
    return None


def _update_job_state_aligned_words(
    work_dir: Path,
    aligned_path: Path,
) -> None:
    job_path = work_dir / "job_state.json"
    if not job_path.is_file():
        return
    try:
        payload = json.loads(job_path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, json.JSONDecodeError):
        return
    if not isinstance(payload, Mapping):
        return
    updated = dict(payload)
    updated["cut_aligned_words_path"] = str(aligned_path.resolve())
    _atomic_write_json(job_path, updated)


def write_aligned_words_from_work(
    work_dir: str | Path,
) -> Path | None:
    """Persist ``aligned_words.json`` from work graph/transcript when present."""
    work = Path(work_dir).expanduser().resolve()
    words = _read_work_words(work)
    if words is None:
        return None
    target = write_aligned_words(work / "aligned_words.json", words)
    _update_job_state_aligned_words(work, target)
    return target


def _discover_work_dir_near(output_path: Path) -> Path | None:
    parent = Path(output_path).expanduser().resolve().parent
    candidates: list[Path] = []
    for ancestor in (parent, *list(parent.parents)[:4]):
        candidates.extend(
            [
                ancestor,
                ancestor / "_dados" / "intermediarios" / "decup_work",
                ancestor / "decup_work",
                ancestor / "work",
            ]
        )
    seen: set[Path] = set()
    for candidate in candidates:
        resolved = candidate.resolve()
        if resolved in seen:
            continue
        seen.add(resolved)
        if not resolved.is_dir():
            continue
        if (resolved / "word_graph.json").is_file() or (
            resolved / "transcript.json"
        ).is_file():
            return resolved
    return None


def shared_cache_publication_block_reason(
    plan: CutPlan,
    *,
    verify_ok: bool | None = None,
) -> str:
    """Return ``shared_cache_skipped_unverified`` for unverified exports."""
    reasons = [
        str(item)
        for item in (getattr(plan, "blocking_reasons", ()) or ())
    ]
    best_effort = bool(
        getattr(plan, "best_effort_export", False) is True
        or any("decup_exported_best_effort" in item for item in reasons)
    )
    verified = getattr(plan, "verify_passed", False) is True
    if verify_ok is not None:
        verified = verified and bool(verify_ok)
    gate_ok = getattr(plan, "repetition_gate_passed", False) is True
    if best_effort or not verified or not gate_ok:
        return "shared_cache_skipped_unverified"
    return ""


def write_kdenlive(
    plan: CutPlan,
    output_path: str | Path,
    *,
    work_dir: str | Path | None = None,
) -> Path:
    written = compile_kdenlive_project(
        build_kdenlive_spec(plan),
        Path(output_path),
        use_relative_inside_root=False,
    )
    resolved_work = (
        Path(work_dir).expanduser()
        if work_dir is not None
        else _discover_work_dir_near(written)
    )
    if resolved_work is not None:
        write_aligned_words_from_work(resolved_work)
    return written


def _mlt_timecode_ms(value: str) -> float:
    parts = value.split(":")
    if len(parts) != 3:
        raise ValueError(f"invalid MLT timecode: {value!r}")
    hours = int(parts[0])
    minutes = int(parts[1])
    seconds = float(parts[2])
    if (
        hours < 0
        or minutes < 0
        or seconds < 0.0
        or not math.isfinite(seconds)
    ):
        raise ValueError(f"invalid MLT timecode: {value!r}")
    return ((hours * 60 + minutes) * 60 + seconds) * 1000.0


def _kdenlive_track_entries(
    root: ET.Element,
    *,
    audio: bool,
) -> list[ET.Element]:
    playlists = {
        playlist.get("id"): playlist
        for playlist in root.findall("playlist")
    }
    entries: list[ET.Element] = []
    for tractor in root.findall("tractor"):
        if not any(track.get("hide") for track in tractor.findall("track")):
            continue
        is_audio = (
            tractor.find(
                "property[@name='kdenlive:audio_track']"
            )
            is not None
        )
        if is_audio != audio:
            continue
        for track in tractor.findall("track"):
            playlist = playlists.get(track.get("producer", ""))
            if playlist is not None:
                entries.extend(playlist.findall("entry"))
    return entries


def _validate_kdenlive(
    file_path: Path,
    root: ET.Element,
    expect_audio_offset: bool | None,
) -> tuple[int, int, int, bool]:
    profile = root.find("profile")
    try:
        fps_num = int(profile.get("frame_rate_num", "25"))
        fps_den = int(profile.get("frame_rate_den", "1"))
    except (AttributeError, ValueError) as exc:
        raise NleError("Kdenlive profile has invalid frame rate") from exc
    if fps_num <= 0 or fps_den <= 0:
        raise NleError("Kdenlive profile has invalid frame rate")
    try:
        report = validate_kdenlive_file(file_path)
    except ValueError as exc:
        raise NleError(str(exc)) from exc
    tolerance_ms = (
        0.0
        if expect_audio_offset is True
        else 1000.0 * fps_den / fps_num
    )
    audio_entries = _kdenlive_track_entries(root, audio=True)
    video_entries = _kdenlive_track_entries(root, audio=False)
    try:
        detected = any(
            abs(_mlt_timecode_ms(audio.get("in", ""))
                - _mlt_timecode_ms(video.get("in", ""))) > tolerance_ms + 1e-6
            or abs(_mlt_timecode_ms(audio.get("out", ""))
                   - _mlt_timecode_ms(video.get("out", ""))) > tolerance_ms + 1e-6
            for audio, video in zip(
                audio_entries,
                video_entries,
                strict=False,
            )
        )
    except (TypeError, ValueError, AttributeError, OverflowError) as exc:
        raise NleError(str(exc)) from exc
    return (
        int(report["video_clips"]),
        int(report["audio_clips"]),
        0,
        detected,
    )


def validate_nle_file(
    path: str | Path,
    kind: NleKind = "kdenlive",
    expected_clips: int | None = None,
    expect_audio_offset: bool | None = None,
) -> NleValidation:
    """Validate a Kdenlive file written by :func:`write_kdenlive`."""
    if kind != "kdenlive":
        raise NleError(f"unsupported NLE kind: {kind!r}")
    file_path = Path(path)
    try:
        root = ET.parse(file_path).getroot()
    except (ET.ParseError, OSError) as exc:
        raise NleError(f"cannot parse NLE file {file_path}: {exc}") from exc
    video_clips, audio_clips, quarantine_clips, detected = _validate_kdenlive(
        file_path,
        root,
        expect_audio_offset,
    )
    if expected_clips is not None and (
        video_clips != expected_clips or audio_clips != expected_clips
    ):
        raise NleError(
            f"{kind} clip count mismatch: video {video_clips}, "
            f"audio {audio_clips}, expected {expected_clips}"
        )
    if expect_audio_offset is True and not detected:
        raise NleError(f"{kind} file has no audio offset for a J/L cut")
    if expect_audio_offset is False and detected:
        raise NleError(f"{kind} file unexpectedly has audio offsets")
    return NleValidation(
        kind=kind,
        path=str(file_path.resolve()),
        video_clips=video_clips,
        audio_clips=audio_clips,
        quarantine_clips=quarantine_clips,
        audio_offset_detected=detected,
    )
