"""Kdenlive writer for vf-cut plans (the only supported NLE target)."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import Literal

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

from .models import SAMPLE_RATE, CutPlan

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
    return int(
        round(
            Fraction(
                sample * plan.media.fps_num,
                SAMPLE_RATE * plan.media.fps_den,
            )
        )
    )


def _audio_fade_frames(
    samples: int,
    duration_frames: int,
    plan: CutPlan,
) -> int:
    if samples <= 0 or duration_frames < 2:
        return 0
    requested = _samples_to_frames(samples, plan)
    upper = (
        max(2, duration_frames // 2)
        if duration_frames >= 4
        else duration_frames
    )
    return min(max(2, requested), upper)


def _kdenlive_audio_clips(plan: CutPlan) -> list[KdenliveClipItem]:
    clips: list[KdenliveClipItem] = []
    previous_end = -1
    for segment in plan.segments:
        source_in = _samples_to_frames(
            segment.audio_source_in_sample,
            plan,
        )
        source_out = _samples_to_frames(
            segment.audio_source_out_sample,
            plan,
        )
        duration = max(1, source_out - source_in)
        timeline_in = _samples_to_frames(
            segment.audio_timeline_in_sample,
            plan,
        )
        if previous_end >= 0:
            timeline_in = max(timeline_in, previous_end)
        previous_end = timeline_in + duration
        clips.append(
            KdenliveClipItem(
                asset_id="source",
                timeline_in_frame=timeline_in,
                source_in_frame=source_in,
                duration_frames=duration,
                av_group_key=segment.clip_id,
                fade_in_frames=_audio_fade_frames(
                    segment.fade_in_samples,
                    duration,
                    plan,
                ),
                fade_out_frames=_audio_fade_frames(
                    segment.fade_out_samples,
                    duration,
                    plan,
                ),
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


def write_kdenlive(plan: CutPlan, output_path: str | Path) -> Path:
    return compile_kdenlive_project(
        build_kdenlive_spec(plan),
        Path(output_path),
        use_relative_inside_root=False,
    )


def _mlt_timecode_ms(value: str) -> float:
    parts = value.split(":")
    if len(parts) != 3:
        raise ValueError(f"invalid MLT timecode: {value!r}")
    hours = int(parts[0])
    minutes = int(parts[1])
    seconds = float(parts[2])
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
    try:
        report = validate_kdenlive_file(file_path)
    except ValueError as exc:
        raise NleError(str(exc)) from exc
    profile = root.find("profile")
    try:
        fps_num = int(profile.get("frame_rate_num", "25"))
        fps_den = int(profile.get("frame_rate_den", "1"))
    except (AttributeError, ValueError) as exc:
        raise NleError("Kdenlive profile has invalid frame rate") from exc
    tolerance_ms = (
        0.0
        if expect_audio_offset is True
        else 1000.0 * fps_den / fps_num
    )
    audio_entries = _kdenlive_track_entries(root, audio=True)
    video_entries = _kdenlive_track_entries(root, audio=False)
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
