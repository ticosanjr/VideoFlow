"""Single source of truth for occupied timeline windows."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .contracts import JobState, StageManifest, read_json_model

OccupancyTrack = Literal[
    "V2", "V3", "V4", "captions", "screen_recording", "v1_camera_fx"
]


class OccupancyInterval(BaseModel):
    model_config = ConfigDict(extra="forbid")

    track: OccupancyTrack
    start_sec: float = Field(ge=0.0)
    end_sec: float = Field(ge=0.0)

    @model_validator(mode="after")
    def _check_bounds(self) -> OccupancyInterval:
        if self.end_sec < self.start_sec:
            raise ValueError("end_sec must be >= start_sec")
        return self


def _band_for_z(z_hint: int) -> OccupancyTrack:
    if z_hint <= 0:
        return "V2"
    if z_hint <= 14:
        return "V2"
    if z_hint <= 25:
        return "V3"
    return "V4"


def merge_windows(
    windows: list[tuple[float, float]],
) -> list[tuple[float, float]]:
    """Merge overlapping/touching ``(start, end)`` windows, sorted."""
    ordered = sorted(
        (float(start), float(end))
        for start, end in windows
        if end > start
    )
    merged: list[tuple[float, float]] = []
    for start, end in ordered:
        if merged and start <= merged[-1][1]:
            last_start, last_end = merged[-1]
            merged[-1] = (last_start, max(last_end, end))
        else:
            merged.append((start, end))
    return merged


def subtract_windows(
    windows: list[tuple[float, float]],
    blockers: list[tuple[float, float]],
) -> list[tuple[float, float]]:
    """Return the parts of ``windows`` not covered by ``blockers``."""
    blocking = merge_windows(blockers)
    remaining: list[tuple[float, float]] = []
    for start, end in windows:
        segments = [(float(start), float(end))]
        for block_start, block_end in blocking:
            pieces: list[tuple[float, float]] = []
            for seg_start, seg_end in segments:
                if block_end <= seg_start or block_start >= seg_end:
                    pieces.append((seg_start, seg_end))
                    continue
                if block_start > seg_start:
                    pieces.append((seg_start, min(block_start, seg_end)))
                if block_end < seg_end:
                    pieces.append((max(block_end, seg_start), seg_end))
            segments = pieces
            if not segments:
                break
        remaining.extend(
            seg for seg in segments if seg[1] > seg[0]
        )
    return remaining


class TimelineOccupancy(BaseModel):
    """Occupied windows per logical track, built from a job state."""

    model_config = ConfigDict(extra="forbid")

    windows: list[OccupancyInterval] = Field(default_factory=list)

    def intervals(
        self,
        tracks: list[OccupancyTrack] | tuple[OccupancyTrack, ...] | None = None,
    ) -> list[tuple[float, float]]:
        wanted = set(tracks) if tracks else None
        return merge_windows(
            [
                (window.start_sec, window.end_sec)
                for window in self.windows
                if wanted is None or window.track in wanted
            ]
        )

    def is_blocked(
        self,
        start_sec: float,
        end_sec: float,
        tracks: list[OccupancyTrack]
        | tuple[OccupancyTrack, ...]
        | None = None,
    ) -> bool:
        return any(
            start_sec < end and end_sec > start
            for start, end in self.intervals(tracks)
        )

    def free_segments(
        self,
        start_sec: float,
        end_sec: float,
        tracks: list[OccupancyTrack]
        | tuple[OccupancyTrack, ...]
        | None = None,
        *,
        min_duration_sec: float = 0.0,
    ) -> list[tuple[float, float]]:
        free = subtract_windows(
            [(float(start_sec), float(end_sec))],
            self.intervals(tracks),
        )
        return [
            seg
            for seg in free
            if seg[1] - seg[0] >= min_duration_sec
        ]


def _job_path_for_job(job: JobState) -> Path:
    root = Path(job.project_dir).expanduser()
    if int(getattr(job, "layout_version", 1) or 1) >= 2:
        state_dir = root / "_dados" / "state"
        if state_dir.is_dir():
            candidates = sorted(state_dir.glob("*_job_state.json"))
            candidates.append(state_dir / "job_state.json")
            for candidate in candidates:
                if candidate.is_file():
                    return candidate
        return state_dir / "job_state.json"
    return root / "job_state.json"


def _resolve_from_job(
    job_path: Path, raw: str, project_dir: Path | None = None
) -> Path:
    path = Path(raw).expanduser()
    if path.is_absolute():
        return path
    bases = [project_dir, job_path.parent] if project_dir else [
        job_path.parent
    ]
    candidates = [base / path for base in bases if base is not None]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return candidates[0] if candidates else path


def load_timeline_occupancy(
    source: JobState | Path | str,
) -> TimelineOccupancy:
    """Build occupancy from a job's manifests and scene map.

    Accepts a ``JobState`` instance or a path to its JSON file.
    Missing manifests/scene map simply contribute no windows.
    """
    if isinstance(source, JobState):
        job = source
        job_path = _job_path_for_job(job)
    else:
        job_path = Path(source).expanduser()
        job = read_json_model(job_path, JobState)
    project_dir = Path(job.project_dir).expanduser()
    windows: list[OccupancyInterval] = []
    for raw_manifest in job.manifests.values():
        manifest_path = _resolve_from_job(
            job_path, raw_manifest, project_dir
        )
        if not manifest_path.is_file():
            continue
        manifest = read_json_model(manifest_path, StageManifest)
        for entry in manifest.assets:
            if not entry.approved:
                continue
            if manifest.stage == "captions":
                if entry.kind == "subtitle":
                    windows.append(
                        OccupancyInterval(
                            track="captions",
                            start_sec=float(entry.start_sec),
                            end_sec=float(entry.end_sec),
                        )
                    )
            elif manifest.stage in {"broll", "motion"}:
                if entry.kind in {"video", "image"}:
                    windows.append(
                        OccupancyInterval(
                            track=_band_for_z(int(entry.z_hint)),
                            start_sec=float(entry.start_sec),
                            end_sec=float(entry.end_sec),
                        )
                    )
        if manifest.stage == "motion":
            camera_fx = (manifest.meta or {}).get("v1_camera_fx")
            if isinstance(camera_fx, list):
                for item in camera_fx:
                    if not isinstance(item, dict):
                        continue
                    try:
                        fx_start = float(item.get("start_sec") or 0.0)
                        fx_end = float(item.get("end_sec") or 0.0)
                    except (TypeError, ValueError):
                        continue
                    if fx_end > fx_start:
                        windows.append(
                            OccupancyInterval(
                                track="v1_camera_fx",
                                start_sec=fx_start,
                                end_sec=fx_end,
                            )
                        )
    if job.scene_map_path:
        scene_path = _resolve_from_job(
            job_path, job.scene_map_path, project_dir
        )
        if scene_path.is_file():
            try:
                payload = json.loads(
                    scene_path.read_text(encoding="utf-8-sig")
                )
            except (OSError, ValueError):
                payload = None
            if isinstance(payload, dict):
                for segment in payload.get("segments") or []:
                    if not isinstance(segment, dict):
                        continue
                    if not segment.get("is_screen_recording"):
                        continue
                    windows.append(
                        OccupancyInterval(
                            track="screen_recording",
                            start_sec=float(segment.get("start_sec") or 0.0),
                            end_sec=float(segment.get("end_sec") or 0.0),
                        )
                    )
    return TimelineOccupancy(windows=windows)
