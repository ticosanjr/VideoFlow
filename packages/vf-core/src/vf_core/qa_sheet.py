"""Visual QA contact sheets rendered from real Kdenlive frames."""

from __future__ import annotations

import html
import json
import math
import os
import tempfile
import threading
import time
import xml.etree.ElementTree as ET
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor, as_completed
from functools import lru_cache
from pathlib import Path
from typing import Any
from uuid import uuid4

from PIL import Image, ImageDraw, UnidentifiedImageError

from .ffmpeg import (
    CoreMediaError,
    find_ffmpeg,
    probe_media,
    run_ffmpeg_safe,
)
from .kdenlive import validate_kdenlive_file
from .melt import _run_melt, find_melt
from .parallel import run_parallel_ordered
from .workspace import resolve_project_root, uses_dados_layout


def _parse_project_timing(
    project: Path,
    *,
    parsed_root: ET.Element | None = None,
    prevalidated_report: dict[str, Any] | None = None,
) -> tuple[Any, int, int, int]:
    """Single XML parse returning (root, fps_num, fps_den, total_frames)."""
    root = parsed_root
    if root is None:
        try:
            root = ET.parse(project).getroot()
        except (ET.ParseError, OSError) as exc:
            raise CoreMediaError(
                f"could not read Kdenlive profile: {exc}",
                code="invalid_kdenlive_file",
            ) from exc
    profile = root.find("profile")
    if profile is None:
        raise CoreMediaError(
            "Kdenlive profile missing",
            code="invalid_kdenlive_file",
        )
    try:
        fps_num = int(profile.get("frame_rate_num", "25"))
        fps_den = int(profile.get("frame_rate_den", "1"))
    except ValueError as exc:
        raise CoreMediaError(
            "invalid Kdenlive frame rate",
            code="invalid_kdenlive_file",
        ) from exc
    if fps_num <= 0 or fps_den <= 0:
        raise CoreMediaError(
            "invalid Kdenlive frame rate",
            code="invalid_kdenlive_file",
        )
    total_frames = 0
    used_prevalidated = False
    if isinstance(prevalidated_report, dict):
        try:
            total_frames = int(prevalidated_report.get("total_frames") or 0)
            used_prevalidated = total_frames > 0
        except (TypeError, ValueError):
            total_frames = 0
    if not used_prevalidated:
        try:
            report = validate_kdenlive_file(project, parsed_root=root)
            total_frames = int(report.get("total_frames") or 0)
        except (OSError, ValueError):
            total_frames = 0
    return root, fps_num, fps_den, total_frames


def _sample_frame_indices(
    total_frames: int,
    count: int,
) -> list[int]:
    if total_frames <= 0 or count <= 0:
        return []
    count = min(count, total_frames)
    if count == 1:
        return [total_frames // 2]
    indices = {int(round(index * (total_frames - 1) / (count - 1))) for index in range(count)}
    return sorted(indices)


def _melt_env(melt: Path) -> dict[str, str]:
    environment = os.environ.copy()
    environment["PATH"] = str(melt.parent) + os.pathsep + environment.get("PATH", "")
    return environment


def _extract_frame_png(
    melt: Path,
    project: Path,
    frame: int,
    dest_png: Path,
    *,
    timeout_sec: float,
    cancel_event: threading.Event | None = None,
) -> bool:
    if cancel_event is not None and cancel_event.is_set():
        return False
    command = [
        str(melt),
        str(project),
        f"in={frame}",
        f"out={frame}",
        "-consumer",
        f"avformat:{dest_png}",
        "f=image2",
        "terminate_on_pause=1",
    ]
    try:
        _run_melt(
            command,
            cwd=project.parent,
            timeout=float(timeout_sec),
            env=_melt_env(melt),
        )
    except CoreMediaError as exc:
        if exc.code == "melt_timeout":
            raise
        return False
    return dest_png.is_file() and dest_png.stat().st_size > 0


def _render_project_mkv(
    melt: Path,
    project: Path,
    mkv_path: Path,
    *,
    timeout_sec: float,
    cancel_event: threading.Event | None = None,
) -> bool:
    if cancel_event is not None and cancel_event.is_set():
        return False
    command = [
        str(melt),
        str(project),
        "-consumer",
        f"avformat:{mkv_path}",
        "f=matroska",
        "vcodec=libx264",
        "pix_fmt=yuv420p",
        "acodec=aac",
        "terminate_on_pause=1",
    ]
    _run_melt(
        command,
        cwd=project.parent,
        timeout=float(timeout_sec),
        env=_melt_env(melt),
    )
    return mkv_path.is_file() and mkv_path.stat().st_size > 0


class _FallbackMkvCache:
    """Render one fallback project MKV per QA sheet call."""

    def __init__(
        self,
        path: Path,
        *,
        melt: Path,
        project: Path,
        timeout_sec: float,
        cancel_event: threading.Event | None = None,
    ) -> None:
        self.path = path
        self._melt = melt
        self._project = project
        self._timeout_sec = timeout_sec
        self._cancel_event = cancel_event
        self._lock = threading.Lock()
        self._attempted = False
        self._ok = False
        self._error: CoreMediaError | None = None

    def ensure_rendered(self) -> bool:
        with self._lock:
            if self._attempted:
                if self._error is not None:
                    raise self._error
                return self._ok
            self._attempted = True
            if (
                self._cancel_event is not None
                and self._cancel_event.is_set()
            ):
                self._ok = False
                return False
            try:
                self._ok = _render_project_mkv(
                    self._melt,
                    self._project,
                    self.path,
                    timeout_sec=self._timeout_sec,
                    cancel_event=self._cancel_event,
                )
            except CoreMediaError as exc:
                self._error = exc
                raise
            return self._ok


def _fast_frame_ffmpeg_command(
    source: Path,
    timestamp_sec: float,
    dest_png: Path,
    *,
    max_timestamp_sec: float | None = None,
) -> list[str]:
    """Build a fast-seek single-frame FFmpeg command (``-ss`` before ``-i``)."""
    timestamp = max(0.0, float(timestamp_sec))
    if max_timestamp_sec is not None:
        timestamp = min(timestamp, max(0.0, float(max_timestamp_sec)))
    return [
        find_ffmpeg(),
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-ss",
        f"{timestamp:.3f}",
        "-i",
        str(source),
        "-frames:v",
        "1",
        str(dest_png),
    ]


def _extract_frame_from_mkv(
    mkv_path: Path,
    dest_png: Path,
    *,
    frame: int,
    fps: float,
    timeout_sec: float,
    cancel_event: threading.Event | None = None,
    max_timestamp_sec: float | None = None,
) -> bool:
    if cancel_event is not None and cancel_event.is_set():
        return False
    timestamp = frame / fps if fps > 0 else 0.0
    run_ffmpeg_safe(
        _fast_frame_ffmpeg_command(
            mkv_path,
            timestamp,
            dest_png,
            max_timestamp_sec=max_timestamp_sec,
        ),
        timeout=float(timeout_sec),
        stage="vf_core_qa_fallback_frame",
    )
    return dest_png.is_file() and dest_png.stat().st_size > 0


def _fallback_frame_via_mkv(
    melt: Path,
    project: Path,
    frame: int,
    dest_png: Path,
    *,
    timeout_sec: float,
    fps: float,
    cancel_event: threading.Event | None = None,
    fallback_cache: _FallbackMkvCache | None = None,
    max_timestamp_sec: float | None = None,
) -> bool:
    if cancel_event is not None and cancel_event.is_set():
        return False
    if fallback_cache is not None:
        if not fallback_cache.ensure_rendered():
            return False
        return _extract_frame_from_mkv(
            fallback_cache.path,
            dest_png,
            frame=frame,
            fps=fps,
            timeout_sec=timeout_sec,
            cancel_event=cancel_event,
            max_timestamp_sec=max_timestamp_sec,
        )
    with tempfile.TemporaryDirectory(prefix="vf_core_qa_mkv_") as raw:
        mkv_path = Path(raw) / "project.mkv"
        if not _render_project_mkv(
            melt,
            project,
            mkv_path,
            timeout_sec=timeout_sec,
            cancel_event=cancel_event,
        ):
            return False
        return _extract_frame_from_mkv(
            mkv_path,
            dest_png,
            frame=frame,
            fps=fps,
            timeout_sec=timeout_sec,
            cancel_event=cancel_event,
            max_timestamp_sec=max_timestamp_sec,
        )


def _qa_time_budget(
    frame_count: int,
    total_sec: float,
    timeout_sec: float,
) -> tuple[float, float]:
    """Adaptive budget: ``timeout_sec <= 0`` scales with work size."""
    count = max(1, int(frame_count))
    if timeout_sec is not None and float(timeout_sec) > 0:
        budget = float(timeout_sec)
        return budget, max(25.0, budget / count)
    budget = max(120.0, 20.0 * count + max(0.0, total_sec) * 0.05)
    return budget, max(25.0, budget / count)


def _load_job_payload(
    job_state_path: Path | str | None,
) -> dict[str, Any]:
    if not job_state_path:
        return {}
    try:
        payload = json.loads(Path(job_state_path).expanduser().read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _resolve_under(raw: str | Path, bases: Sequence[Path]) -> Path:
    path = Path(raw).expanduser()
    if path.is_absolute():
        return path
    candidates = [Path(base) / path for base in bases]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return candidates[0] if candidates else path


def _format_cell_timestamp(timestamp_sec: float) -> str:
    total = max(0.0, float(timestamp_sec))
    minutes = int(total // 60)
    seconds = total % 60
    return f"{minutes:02d}:{seconds:04.1f}"


def _ass_time_to_sec(value: str) -> float | None:
    parts = value.strip().split(":")
    if len(parts) != 3:
        return None
    try:
        hours = int(parts[0])
        minutes = int(parts[1])
        seconds = float(parts[2])
    except ValueError:
        return None
    return hours * 3600.0 + minutes * 60.0 + seconds


def _caption_style_windows(
    ass_path: Path,
) -> dict[str, tuple[float, float]]:
    """First ``Dialogue`` window per ASS style in ``ass_path``."""
    try:
        lines = ass_path.read_text(encoding="utf-8-sig").splitlines()
    except (OSError, ValueError):
        return {}
    windows: dict[str, tuple[float, float]] = {}
    for line in lines:
        if not line.startswith("Dialogue:"):
            continue
        parts = line[len("Dialogue:") :].split(",", 3)
        if len(parts) < 4:
            continue
        style = parts[3].split(",", 1)[0].strip() or "Default"
        start = _ass_time_to_sec(parts[1])
        end = _ass_time_to_sec(parts[2])
        if start is None or end is None or end <= start:
            continue
        windows.setdefault(style, (start, end))
    return windows


def _directed_samples(
    job_state_path: Path | str,
    *,
    total_frames: int,
    fps: float,
    max_frames: int,
    motion_multiview: bool = False,
) -> list[tuple[int, str]]:
    """Sample frames at real broll/motion/camera_fx asset windows.

    Motion assets are guaranteed: every approved motion item is
    sampled once at ``start + min(1.8, max(0.3, span * 0.45))``
    (middle of its static readable state) before any other
    samples are distributed, up to a 24-frame cap. Caption styles
    present in the active ``.ass`` each get one sample (up to 6)
    right after motion, without dropping mandatory motion frames.
    """
    try:
        job_path = Path(job_state_path).expanduser().resolve()
        if not job_state_path or not job_path.is_file():
            return []
        job = json.loads(job_path.read_text(encoding="utf-8-sig"))
        raw_manifests = job.get("manifests") if isinstance(job, dict) else None
        if not isinstance(raw_manifests, dict):
            return []
    except (OSError, ValueError, json.JSONDecodeError):
        return []
    project_root = resolve_project_root(job_path)
    total_sec = total_frames / fps if fps > 0 and total_frames > 0 else 0.0

    def _to_frame(ts: float) -> int:
        clamped = max(0.0, ts)
        if total_sec > 0:
            clamped = min(clamped, total_sec)
        frame = int(round(clamped * fps)) if fps > 0 else 0
        if total_frames > 0:
            frame = max(0, min(frame, total_frames - 1))
        return frame

    motion_by_frame: dict[int, str] = {}
    other_by_frame: dict[int, str] = {}
    ass_candidates: list[Path] = []

    def add_window(target: dict[int, str], start: float, end: float, label: str) -> None:
        if end <= start:
            return
        span = end - start
        inset = min(0.3, span * 0.1)
        for ts in (
            start + inset,
            (start + end) / 2.0,
            max(start, end - inset),
        ):
            target.setdefault(_to_frame(ts), label)

    for stage, raw_path in raw_manifests.items():
        if not isinstance(raw_path, str) or not raw_path:
            continue
        manifest_path = _resolve_under(raw_path, [project_root, job_path.parent])
        if not manifest_path.is_file():
            continue
        try:
            payload = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError, json.JSONDecodeError):
            continue
        if not isinstance(payload, dict):
            continue
        assets = payload.get("assets")
        if isinstance(assets, list):
            for asset in assets:
                if not isinstance(asset, dict):
                    continue
                if asset.get("approved") is False:
                    continue
                kind = str(asset.get("kind") or "")
                if kind == "subtitle":
                    raw_asset_path = str(asset.get("path") or "")
                    if raw_asset_path:
                        candidate = _resolve_under(
                            raw_asset_path,
                            [project_root, job_path.parent],
                        )
                        ass_candidates.append(candidate)
                if stage not in {"broll", "motion"} and kind not in {
                    "video",
                    "image",
                    "card",
                }:
                    continue
                try:
                    start = float(asset.get("start_sec", 0.0))
                    end = float(asset.get("end_sec", 0.0))
                except (TypeError, ValueError):
                    continue
                if end <= start:
                    continue
                asset_id = str(asset.get("asset_id") or "asset")
                if stage == "motion":
                    span = end - start
                    stable_ts = start + min(
                        max(0.8, span * 0.50),
                        max(0.3, span - 0.50),
                    )
                    sample_stamps = [stable_ts]
                    if motion_multiview:
                        sample_stamps = [
                            start + 0.6,
                            stable_ts,
                            max(start + 0.6, end - 0.6),
                        ]
                    for ts in sample_stamps:
                        ts = min(max(ts, start), end)
                        motion_by_frame.setdefault(_to_frame(ts), f"{asset_id} @{ts:.1f}s")
                else:
                    add_window(other_by_frame, start, end, f"{stage}:{asset_id}")
        meta = payload.get("meta")
        camera_fx = meta.get("v1_camera_fx") if isinstance(meta, dict) else None
        if isinstance(camera_fx, list):
            for item in camera_fx:
                if not isinstance(item, dict):
                    continue
                try:
                    start = float(item.get("start_sec", 0.0))
                    end = float(item.get("end_sec", 0.0))
                except (TypeError, ValueError):
                    continue
                effect = str(item.get("effect") or "camera_fx")
                add_window(other_by_frame, start, end, f"camera_fx:{effect}")
    caption_samples: list[tuple[int, str]] = []
    ass_path = next(
        (candidate for candidate in ass_candidates if candidate.is_file()),
        None,
    )
    if ass_path is None and isinstance(job, dict):
        raw_kdenlive = str(job.get("kdenlive_path") or "")
        if raw_kdenlive:
            kdenlive_candidate = _resolve_under(raw_kdenlive, [project_root, job_path.parent])
            ass_fallbacks = [
                Path(str(kdenlive_candidate) + ".ass"),
                kdenlive_candidate.with_suffix(".ass"),
                project_root / "_dados" / "legendas" / f"{kdenlive_candidate.stem}.ass",
                project_root / "_dados" / "legendas" / f"{kdenlive_candidate.name}.ass",
            ]
            ass_path = next(
                (candidate for candidate in ass_fallbacks if candidate.is_file()),
                None,
            )
    if ass_path is None:
        legendas_dir = project_root / "_dados" / "legendas"
        if legendas_dir.is_dir():
            ass_path = next(iter(sorted(legendas_dir.glob("*.ass"))), None)
    if ass_path is None:
        ass_path = next(iter(sorted(job_path.parent.glob("*.ass"))), None)
    if ass_path is not None and ass_path.is_file():
        for style, (start, end) in _caption_style_windows(ass_path).items():
            if len(caption_samples) >= 6:
                break
            ts = (start + end) / 2.0
            caption_samples.append((_to_frame(ts), f"caption {style} @{ts:.1f}s"))
    motion_ordered = sorted(motion_by_frame.items())
    other_ordered = sorted(other_by_frame.items())
    if not motion_ordered and not other_ordered and not caption_samples:
        return []
    cap = max(0, int(max_frames))
    effective_cap = max(cap, min(24, len(motion_ordered)))
    if motion_ordered and len(motion_ordered) + len(other_ordered) <= 24:
        effective_cap = max(effective_cap, min(24, len(motion_ordered) + len(other_ordered)))
    caption_chosen: list[tuple[int, str]] = []
    if caption_samples and len(motion_ordered) < 24:
        caption_chosen = sorted(caption_samples)[:6]
        effective_cap = max(
            effective_cap,
            min(24, len(motion_ordered) + len(caption_chosen)),
        )
    if effective_cap <= 0:
        return motion_ordered
    if len(motion_ordered) >= effective_cap:
        picked = motion_ordered
        if len(picked) > effective_cap:
            if effective_cap == 1:
                picked = [picked[len(picked) // 2]]
            else:
                idxs = {
                    int(round(i * (len(picked) - 1) / (effective_cap - 1)))
                    for i in range(effective_cap)
                }
                picked = [picked[i] for i in range(len(picked)) if i in idxs]
        return sorted(picked)
    remaining = effective_cap - len(motion_ordered) - len(caption_chosen)
    chosen_other: list[tuple[int, str]] = []
    if remaining > 0 and other_ordered:
        if len(other_ordered) <= remaining:
            chosen_other = other_ordered
        elif remaining == 1:
            chosen_other = [other_ordered[len(other_ordered) // 2]]
        else:
            idxs = {
                int(round(i * (len(other_ordered) - 1) / (remaining - 1))) for i in range(remaining)
            }
            chosen_other = [other_ordered[i] for i in range(len(other_ordered)) if i in idxs]
    return sorted(motion_ordered + caption_chosen + chosen_other)


def generate_qa_contact_sheet(
    kdenlive_path: Path,
    output_dir: Path,
    *,
    timestamps_sec: Sequence[float] | None = None,
    max_frames: int = 8,
    timeout_sec: float = 0.0,
    job_state_path: Path | str | None = None,
    min_frames: int = 6,
    motion_multiview: bool = False,
    max_workers: int | None = None,
    prevalidated_kdenlive_report: dict[str, Any] | None = None,
    parsed_project_root: ET.Element | None = None,
) -> dict[str, Any]:
    """Extract real frames via melt and build a contact-sheet grid.

    ``prevalidated_kdenlive_report``/``parsed_project_root`` let the
    finalize stage reuse an already-validated XML tree instead of
    re-parsing and re-validating the same ``.kdenlive``.
    """
    project = Path(kdenlive_path).expanduser().resolve()
    output = Path(output_dir).expanduser()
    melt = find_melt()
    if melt is None:
        return {"ok": False, "error_code": "melt_not_found"}
    if not project.is_file():
        return {
            "ok": False,
            "error_code": "invalid_kdenlive_file",
            "message": f"project not found: {project}",
        }
    try:
        if (
            parsed_project_root is not None
            or prevalidated_kdenlive_report is not None
        ):
            _root, fps_num, fps_den, total_frames = _parse_project_timing(
                project,
                parsed_root=parsed_project_root,
                prevalidated_report=prevalidated_kdenlive_report,
            )
        else:
            _root, fps_num, fps_den, total_frames = (
                _parse_project_timing(project)
            )
    except CoreMediaError as exc:
        return {
            "ok": False,
            "error_code": exc.code,
            "message": str(exc),
        }
    fps = fps_num / fps_den if fps_den else 30.0
    total_sec = total_frames / fps if fps > 0 and total_frames > 0 else 0.0
    max_safe_ts = max(0.0, total_sec - 0.1) if total_sec > 0.0 else None
    _profile_el = _root.find("profile")
    _canvas_w = int(_profile_el.get("width") or 0) if _profile_el is not None else 0
    _canvas_h = int(_profile_el.get("height") or 0) if _profile_el is not None else 0
    _is_portrait = _canvas_h > _canvas_w > 0
    labelled: list[tuple[int, str]]
    if timestamps_sec is not None:
        frame_indices = []
        for ts in timestamps_sec:
            requested_ts = max(0.0, float(ts))
            if max_safe_ts is not None:
                requested_ts = min(requested_ts, max_safe_ts)
            frame_indices.append(int(round(requested_ts * fps)))
        if total_frames > 0:
            frame_indices = [max(0, min(frame, total_frames - 1)) for frame in frame_indices]
        labelled = [(frame, f"frame {frame}") for frame in frame_indices]
    elif job_state_path:
        labelled = _directed_samples(
            job_state_path,
            total_frames=total_frames,
            fps=fps,
            max_frames=int(max_frames),
            motion_multiview=motion_multiview,
        )
        if not labelled:
            labelled = [
                (frame, "uniform")
                for frame in _sample_frame_indices(
                    total_frames,
                    max(1, int(max_frames)),
                )
            ]
    else:
        labelled = [
            (frame, "uniform")
            for frame in _sample_frame_indices(
                total_frames,
                max(1, int(max_frames)),
            )
        ]
    if timestamps_sec is None and total_frames > 0:
        target_frames = min(max(0, int(min_frames)), max(1, int(total_frames)))
        _total_sec_now = total_frames / fps if fps > 0 else 0.0
        _first_third_only = bool(
            _is_portrait
            and labelled
            and _total_sec_now > 0
            and max(frame for frame, _l in labelled) / fps < _total_sec_now / 3.0
        )
        if _first_third_only:
            _existing_frames = {frame for frame, _l in labelled}
            for _frac in (0.08, 0.24, 0.42, 0.58, 0.76, 0.92):
                _ts = _frac * _total_sec_now
                _frame = max(
                    0,
                    min(
                        int(round(_ts * fps)),
                        total_frames - 1,
                    ),
                )
                if _frame not in _existing_frames:
                    _existing_frames.add(_frame)
                    labelled.append((_frame, f"t={_ts:.1f}s"))
            labelled.sort(key=lambda item: item[0])
        if len(labelled) < target_frames:
            total_sec_now = total_frames / fps if fps > 0 else 0.0
            existing = {frame for frame, _label in labelled}
            needed = target_frames - len(labelled)
            span_count = max(needed * 3, needed)
            for slot in range(span_count):
                if len(labelled) >= target_frames:
                    break
                fraction = 0.08 + 0.84 * (slot / max(1, span_count - 1)) if span_count > 1 else 0.5
                ts = fraction * total_sec_now
                frame = int(round(ts * fps))
                frame = max(0, min(frame, total_frames - 1))
                if frame in existing:
                    continue
                existing.add(frame)
                labelled.append((frame, f"t={ts:.1f}s"))
            labelled.sort(key=lambda item: item[0])
    if total_frames > 0 and max_safe_ts is not None:
        max_safe_frame = max(
            0,
            min(total_frames - 1, int(round(max_safe_ts * fps))),
        )
        labelled = [
            (max(0, min(int(frame), max_safe_frame)), label)
            for frame, label in labelled
        ]
    frame_indices = [frame for frame, _label in labelled]
    if not frame_indices:
        return {
            "ok": False,
            "error_code": "qa_sheet_no_frames",
            "message": "no frames available for QA sheet",
        }
    budget_sec, per_frame_timeout = _qa_time_budget(
        len(frame_indices),
        total_sec,
        float(timeout_sec),
    )
    output.mkdir(parents=True, exist_ok=True)
    job_payload = _load_job_payload(job_state_path)
    reports_dir = (
        output / "_dados" / "relatorios" if uses_dados_layout(output, job_payload) else output
    )
    extracted: list[tuple[int, Path, str]] = []
    deadline = time.monotonic() + budget_sec
    cancel_event = threading.Event()

    def _extract_one(
        position: int,
        frame: int,
        label: str,
        frames_dir: Path,
        fallback_cache: _FallbackMkvCache,
    ) -> tuple[int, int, str, str, Path | None]:
        if cancel_event.is_set() or time.monotonic() > deadline:
            cancel_event.set()
            return position, frame, label, "timeout", None
        remaining = max(1.0, min(per_frame_timeout, deadline - time.monotonic()))
        dest_png = frames_dir / f"frame{position:03d}.png"
        try:
            ok = _extract_frame_png(
                melt,
                project,
                frame,
                dest_png,
                timeout_sec=remaining,
                cancel_event=cancel_event,
            )
            if not ok:
                ok = _fallback_frame_via_mkv(
                    melt,
                    project,
                    frame,
                    dest_png,
                    timeout_sec=remaining,
                    fps=fps,
                    cancel_event=cancel_event,
                    fallback_cache=fallback_cache,
                    max_timestamp_sec=max_safe_ts,
                )
        except CoreMediaError as exc:
            cancel_event.set()
            kind = "timeout" if exc.code == "melt_timeout" else "error"
            return position, frame, label, kind, exc
        if not ok:
            cancel_event.set()
            return position, frame, label, "failed", None
        try:
            with Image.open(dest_png) as image:
                image.load()
                retained = frames_dir / f"keep{position:03d}.png"
                image.convert("RGB").save(retained, format="PNG")
        except OSError:
            cancel_event.set()
            return position, frame, label, "invalid", None
        return position, frame, label, "ok", retained

    try:
        with tempfile.TemporaryDirectory(prefix="vf_core_qa_frames_") as raw:
            frames_dir = Path(raw)
            fallback_cache = _FallbackMkvCache(
                frames_dir / "fallback_project.mkv",
                melt=melt,
                project=project,
                timeout_sec=per_frame_timeout,
                cancel_event=cancel_event,
            )
            worker_cap = max(1, min(4, os.cpu_count() or 1))
            if max_workers is None:
                workers = max(1, min(worker_cap, len(labelled)))
            else:
                workers = max(
                    1,
                    min(int(max_workers), worker_cap, len(labelled)),
                )

            def _extract_item(
                item: tuple[int, tuple[int, str]],
            ) -> tuple[int, int, str, str, Path | None]:
                position, (frame, label) = item
                return _extract_one(
                    position,
                    frame,
                    label,
                    frames_dir,
                    fallback_cache,
                )

            outcomes = run_parallel_ordered(
                list(enumerate(labelled)),
                _extract_item,
                max_workers=workers,
                limit=worker_cap,
            )
            results: dict[int, tuple[int, int, str, str, Path | None]] = {
                outcome[0]: outcome for outcome in outcomes
            }
            for position in range(len(labelled)):
                outcome = results.get(position)
                if outcome is None:
                    if cancel_event.is_set() or (time.monotonic() > deadline):
                        return {
                            "ok": False,
                            "error_code": "qa_sheet_timeout",
                            "message": "qa sheet extraction timed out",
                        }
                    continue
                _pos, frame, label, kind, payload = outcome
                if kind == "timeout":
                    message = (
                        str(payload)
                        if isinstance(payload, BaseException)
                        else "qa sheet extraction timed out"
                    )
                    return {
                        "ok": False,
                        "error_code": "qa_sheet_timeout",
                        "message": message,
                    }
                if kind == "error" and isinstance(payload, CoreMediaError):
                    return {
                        "ok": False,
                        "error_code": payload.code,
                        "message": str(payload),
                    }
                if kind == "failed":
                    return {
                        "ok": False,
                        "error_code": "qa_sheet_frame_failed",
                        "message": f"frame {frame} extraction failed",
                        "frame": frame,
                    }
                if kind == "invalid":
                    return {
                        "ok": False,
                        "error_code": "qa_sheet_frame_failed",
                        "message": f"frame {frame} is not a valid PNG",
                        "frame": frame,
                    }
                if kind == "ok" and isinstance(payload, Path):
                    extracted.append((frame, payload, label))
                    continue
                return {
                    "ok": False,
                    "error_code": "qa_sheet_frame_failed",
                    "message": f"frame {frame} extraction failed",
                    "frame": frame,
                }
            visual_frames: list[dict[str, Any]] = []
            static_image_video = _is_static_image_project(
                _root,
                job_payload,
            )
            previous_luma: Any = None
            previous_timestamp: float | None = None
            for position, (frame, frame_path, label) in enumerate(extracted):
                with Image.open(frame_path) as image:
                    image.load()
                    luma = _luma_array(image)
                    metrics = _visual_frame_metrics(
                        image,
                        frame=frame,
                        fps=fps,
                        label=label,
                        total_sec=total_sec,
                        previous_luma=previous_luma,
                        previous_timestamp=previous_timestamp,
                        static_image_video=static_image_video,
                    )
                metrics["position"] = position
                visual_frames.append(metrics)
                if not metrics.get("ignored_fade", False):
                    previous_luma = luma
                    previous_timestamp = float(
                        metrics["timestamp_sec"]
                    )
            black_frames_count = sum(
                1 for item in visual_frames if item["is_black"]
            )
            letterbox_bars_count = sum(
                1
                for item in visual_frames
                if item["has_letterbox_bars"]
            )
            frozen_frames_count = sum(
                1 for item in visual_frames if item["is_frozen"]
            )
            frames_analyzed = sum(
                1
                for item in visual_frames
                if not item.get("ignored_fade", False)
            )
            qa_metrics_ok = bool(
                black_frames_count == 0
                and letterbox_bars_count == 0
                and frozen_frames_count == 0
            )
            visual_qa = {
                "black_frames_count": black_frames_count,
                "letterbox_bars_count": letterbox_bars_count,
                "frozen_frames_count": frozen_frames_count,
                "frames_analyzed": frames_analyzed,
                "ok": qa_metrics_ok,
                "low_contrast_frames_count": sum(
                    1
                    for item in visual_frames
                    if item["is_low_contrast"]
                ),
                "frames": visual_frames,
            }
            qa_metrics = {
                "black_frames_count": black_frames_count,
                "letterbox_bars_count": letterbox_bars_count,
                "frozen_frames_count": frozen_frames_count,
                "frames_analyzed": frames_analyzed,
                "ok": qa_metrics_ok,
            }
            qa_metrics_path = _write_qa_metrics(
                reports_dir,
                qa_metrics,
            )
            sheet_path = _build_contact_sheet(
                extracted,
                fps=fps,
                output_dir=reports_dir,
            )
    except CoreMediaError as exc:
        if exc.code == "melt_timeout":
            return {
                "ok": False,
                "error_code": "qa_sheet_timeout",
                "message": str(exc),
            }
        return {
            "ok": False,
            "error_code": exc.code,
            "message": str(exc),
        }
    report_path = _write_qa_report(
        reports_dir,
        sheet_path,
        extracted_frames=[frame for frame, _path, _label in extracted],
        fps=fps,
        labels=[label for _frame, _path, label in extracted],
        visual_qa=visual_qa,
    )
    return {
        "ok": True,
        "qa_sheet_path": str(sheet_path.resolve()),
        "qa_report_path": str(report_path.resolve()),
        "qa_metrics_path": str(qa_metrics_path.resolve()),
        "qa_metrics": dict(qa_metrics),
        "frame_count": len(extracted),
        "timestamps_sec": [
            round(frame / fps, 3) if fps > 0 else 0.0 for frame, _path, _label in extracted
        ],
        "frames": [frame for frame, _path, _label in extracted],
        "labels": [label for _frame, _path, label in extracted],
        "budget_sec": budget_sec,
        "per_frame_timeout_sec": per_frame_timeout,
        "max_workers": workers,
        "visual_qa": visual_qa,
    }


def _build_contact_sheet(
    extracted: list[tuple[int, Path, str]],
    *,
    fps: float,
    output_dir: Path,
) -> Path:
    cell_width = 480
    with Image.open(extracted[0][1]) as first:
        first_w, first_h = first.size
    scale = cell_width / max(1, first_w)
    cell_height = max(1, int(round(first_h * scale)))
    columns = max(1, int(math.ceil(math.sqrt(len(extracted)))))
    rows = int(math.ceil(len(extracted) / columns))
    sheet = Image.new(
        "RGB",
        (columns * cell_width, rows * (cell_height + 28)),
        color=(24, 24, 24),
    )
    draw = ImageDraw.Draw(sheet)
    for position, (frame, frame_path, label) in enumerate(extracted):
        column = position % columns
        row = position // columns
        x0 = column * cell_width
        y0 = row * (cell_height + 28)
        with Image.open(frame_path) as image:
            cell = image.convert("RGB").resize((cell_width, cell_height), Image.LANCZOS)
        sheet.paste(cell, (x0, y0 + 28))
        timestamp = frame / fps if fps > 0 else 0.0
        draw.rectangle([x0, y0, x0 + cell_width, y0 + 28], fill=(0, 0, 0))
        draw.text(
            (x0 + 8, y0 + 6),
            f"{_format_cell_timestamp(timestamp)} | {label}",
            fill=(255, 255, 255),
        )
    sheet_path = output_dir / "qa_contact_sheet.png"
    sheet_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = sheet_path.with_name(f".{sheet_path.name}.{uuid4().hex}.tmp")
    try:
        sheet.save(temporary, format="PNG")
        os.replace(temporary, sheet_path)
    finally:
        temporary.unlink(missing_ok=True)
    return sheet_path


def _luma_array(image: Image.Image) -> Any:
    import numpy as _np

    return _np.asarray(image.convert("L"), dtype=_np.float64)


def _is_static_image_project(
    root: ET.Element | None,
    job_payload: dict[str, Any] | None,
) -> bool:
    image_suffixes = {
        ".png",
        ".jpg",
        ".jpeg",
        ".webp",
        ".bmp",
        ".gif",
        ".tif",
        ".tiff",
    }
    audio_suffixes = {
        ".wav",
        ".mp3",
        ".ogg",
        ".flac",
        ".m4a",
        ".aac",
    }
    resources: list[str] = []
    if root is not None:
        for tag in ("chain", "producer"):
            for element in root.findall(f".//{tag}"):
                for prop in element.findall("property"):
                    if prop.get("name") != "resource":
                        continue
                    raw = str(prop.text or "").strip()
                    if raw and not raw.startswith("color:"):
                        resources.append(raw)
    visual_resources = [
        raw
        for raw in resources
        if Path(raw).suffix.casefold() not in audio_suffixes
        and raw.casefold() not in {"black", "white", "transparent"}
    ]
    if visual_resources:
        return all(
            Path(raw).suffix.casefold() in image_suffixes
            for raw in visual_resources
        )
    payload = job_payload if isinstance(job_payload, dict) else {}
    manifests = payload.get("manifests")
    if isinstance(manifests, dict):
        kinds: list[str] = []
        for raw_path in manifests.values():
            if not isinstance(raw_path, str):
                continue
            candidate = Path(raw_path)
            if not candidate.is_file():
                continue
            try:
                manifest = json.loads(
                    candidate.read_text(encoding="utf-8-sig")
                )
            except (OSError, ValueError):
                continue
            if not isinstance(manifest, dict):
                continue
            for asset in manifest.get("assets") or []:
                if isinstance(asset, dict):
                    kinds.append(str(asset.get("kind") or ""))
        media_kinds = [kind for kind in kinds if kind in {"video", "image"}]
        if media_kinds:
            return all(kind == "image" for kind in media_kinds)
    return False


def _has_letterbox_bars(luma: Any) -> tuple[bool, float]:
    import numpy as _np

    array = _np.asarray(luma, dtype=_np.float64)
    if array.ndim != 2 or array.shape[0] < 4 or array.shape[1] < 4:
        return False, 0.0
    height, width = array.shape
    band_h = max(1, min(height // 2, int(round(height * 0.06))))
    band_w = max(1, min(width // 2, int(round(width * 0.06))))
    top = array[:band_h, :]
    bottom = array[height - band_h :, :]
    left = array[:, :band_w]
    right = array[:, width - band_w :]
    center = array[band_h : height - band_h, band_w : width - band_w]
    if center.size == 0:
        return False, 0.0
    center_std = float(center.std())
    if center_std <= 12.0:
        return False, center_std

    def _dark_band(band: Any) -> bool:
        if band.size == 0:
            return False
        return bool(float(band.mean()) < 6.0 and float(band.std()) < 3.0)

    vertical = _dark_band(top) and _dark_band(bottom)
    horizontal = _dark_band(left) and _dark_band(right)
    return bool(vertical or horizontal), center_std


def _visual_frame_metrics(
    image: Image.Image,
    *,
    frame: int,
    fps: float,
    label: str,
    total_sec: float | None = None,
    previous_luma: Any = None,
    previous_timestamp: float | None = None,
    static_image_video: bool = False,
) -> dict[str, Any]:
    import numpy as _np

    luma = _luma_array(image)
    mean_luma = float(luma.mean()) if luma.size else 0.0
    std_luma = float(luma.std()) if luma.size else 0.0
    timestamp = round(frame / fps, 3) if fps > 0 else 0.0
    ignored_fade = bool(
        total_sec is not None
        and total_sec >= 3.0
        and (timestamp < 0.5 or timestamp > float(total_sec) - 0.5)
    )
    letterbox_bars, center_std = _has_letterbox_bars(luma)
    frame_diff: float | None = None
    is_frozen = False
    if (
        previous_luma is not None
        and previous_timestamp is not None
        and not static_image_video
        and timestamp - float(previous_timestamp) >= 3.0 - 1e-9
    ):
        prev_array = _np.asarray(previous_luma, dtype=_np.float64)
        if prev_array.shape == luma.shape and luma.size:
            frame_diff = float(_np.abs(luma - prev_array).mean())
            is_frozen = bool(frame_diff < 0.5)
    if ignored_fade:
        is_frozen = False
        letterbox_bars = False
    return {
        "frame": int(frame),
        "timestamp_sec": timestamp,
        "label": label,
        "mean_luma": round(mean_luma, 3),
        "std_luma": round(std_luma, 3),
        "center_std": round(center_std, 3),
        "is_black": bool(
            not ignored_fade and mean_luma < 8.0 and std_luma < 4.0
        ),
        "has_letterbox_bars": bool(letterbox_bars),
        "is_frozen": bool(is_frozen),
        "frame_diff_mean": (
            round(frame_diff, 4) if frame_diff is not None else None
        ),
        "ignored_fade": ignored_fade,
        "is_low_contrast": bool(std_luma < 10.0),
    }


def _write_qa_metrics(
    output_dir: Path,
    metrics: dict[str, Any],
) -> Path:
    path = output_dir / "qa_metrics.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    try:
        temporary.write_text(
            json.dumps(metrics, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
    return path


def _write_qa_report(
    output_dir: Path,
    sheet_path: Path,
    *,
    extracted_frames: list[int],
    fps: float,
    labels: list[str] | None = None,
    visual_qa: dict[str, Any] | None = None,
) -> Path:
    safe_labels = list(labels or [])
    visual_frames: list[dict[str, Any]] = []
    if isinstance(visual_qa, dict):
        raw_frames = visual_qa.get("frames")
        if isinstance(raw_frames, list):
            visual_frames = [
                item for item in raw_frames if isinstance(item, dict)
            ]
    rows_parts: list[str] = []
    for i, frame in enumerate(extracted_frames):
        metrics = visual_frames[i] if i < len(visual_frames) else {}
        row_attrs = ""
        status_cell = "<td>ok</td>"
        if bool(metrics.get("is_black", False)):
            row_attrs = (
                ' class="qa-visual-alert alert" '
                'style="background:#7f1d1d;color:#ffffff;"'
            )
            status_cell = (
                '<td class="alert" style="background:#b91c1c;color:#ffffff;">'
                "ALERTA: frame preto</td>"
            )
        elif bool(metrics.get("is_low_contrast", False)):
            row_attrs = ' class="qa-visual-warn"'
            status_cell = (
                '<td class="warn" style="background:#78350f;color:#ffffff;">'
                "baixo contraste</td>"
            )
        rows_parts.append(
            f"<tr{row_attrs}>"
            f"<td>{frame}</td>"
            f"<td>{frame / fps if fps > 0 else 0.0:.3f}</td>"
            f"<td>{html.escape(safe_labels[i]) if i < len(safe_labels) else ''}</td>"
            f"{status_cell}</tr>"
        )
    rows = "".join(rows_parts)
    visual_section = ""
    if isinstance(visual_qa, dict):
        black_count = int(visual_qa.get("black_frames_count", 0) or 0)
        low_count = int(
            visual_qa.get("low_contrast_frames_count", 0) or 0
        )
        alert_html = ""
        if black_count > 0:
            alert_html = (
                '<div id="qa-visual-alert" class="visual-alert alert-danger" '
                'role="alert" style="background:#7f1d1d;color:#ffffff;'
                'padding:8px 12px;border-radius:6px;margin:8px 0;">'
                f"Alerta visual: {black_count} frame(s) preto(s) detectado(s) "
                f"(black_frames_count={black_count}, "
                f"low_contrast_frames_count={low_count})"
                "</div>"
            )
        visual_section = (
            '<section id="visual-qa">'
            f"<p>black_frames_count={black_count}; "
            f"low_contrast_frames_count={low_count}</p>"
            f"{alert_html}</section>"
        )
    document = (
        '<!doctype html>\n<html lang="pt-BR"><head>'
        '<meta charset="utf-8">'
        "<title>VF Core — QA Visual</title></head><body>"
        "<h1>QA Visual</h1>"
        f"{visual_section}"
        f"<p>Folha: {html.escape(sheet_path.name)}</p>"
        "<table><thead><tr><th>Frame</th><th>Segundos</th><th>Rótulo</th>"
        "<th>Status visual</th></tr></thead>"
        f"<tbody>{rows}</tbody></table>"
        "</body></html>\n"
    )
    report_path = output_dir / "qa_report.html"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = report_path.with_name(
        f".{report_path.name}.{uuid4().hex}.tmp"
    )
    try:
        temporary.write_text(document, encoding="utf-8")
        os.replace(temporary, report_path)
    finally:
        temporary.unlink(missing_ok=True)
    return report_path


def _laplacian_variance(gray: Any) -> float:
    """Sharpness score without OpenCV (pure numpy Laplacian)."""
    import numpy as _np

    arr = _np.asarray(gray, dtype=_np.float64)
    if arr.size < 9:
        return 0.0
    lap = -4.0 * arr[1:-1, 1:-1] + arr[:-2, 1:-1] + arr[2:, 1:-1] + arr[1:-1, :-2] + arr[1:-1, 2:]
    return float(lap.var())


@lru_cache(maxsize=1)
def _load_face_cascade() -> Any | None:
    """Haar face cascade loaded once (None without OpenCV)."""
    try:
        import cv2 as _cv2  # noqa: PLC0415 - optional accel
    except ImportError:
        return None
    cascade = _cv2.CascadeClassifier(
        str(Path(_cv2.data.haarcascades) / "haarcascade_frontalface_default.xml")
    )
    if cascade.empty():
        return None
    return cascade


def _thumbnail_score(image: Image.Image) -> float:
    import numpy as _np

    gray = image.convert("L")
    sharpness = _laplacian_variance(_np.asarray(gray))
    mean = float(_np.asarray(gray, dtype=_np.float64).mean())
    # Balanced exposure: full credit inside [40, 215], linear decay.
    if 40.0 <= mean <= 215.0:
        exposure = 1.0
    elif mean < 40.0:
        exposure = max(0.0, mean / 40.0)
    else:
        exposure = max(0.0, (255.0 - mean) / 40.0)
    score = float(_np.log1p(sharpness)) * (0.35 + 0.65 * exposure)
    try:
        cascade = _load_face_cascade()
        if cascade is not None:
            faces = cascade.detectMultiScale(_np.asarray(gray), scaleFactor=1.1, minNeighbors=5)
            if len(faces):
                score += 2.0
    except Exception:  # noqa: BLE001 - face term is optional
        pass
    return float(score)


def _grab_frames_via_opencv(
    source: Path,
    stamps: Sequence[float],
    raw_dir: Path,
) -> dict[int, Path] | None:
    """Read candidate frames with one VideoCapture seek pass."""
    try:
        import cv2
    except ImportError:
        return None
    capture = None
    try:
        capture_factory = getattr(cv2, "VideoCapture", None)
        if not callable(capture_factory):
            return None
        capture = capture_factory(str(source))
        if capture is None or not capture.isOpened():
            return None
        fps = 0.0
        fps_prop = getattr(cv2, "CAP_PROP_FPS", None)
        if fps_prop is not None and hasattr(capture, "get"):
            try:
                fps = float(capture.get(fps_prop) or 0.0)
            except (TypeError, ValueError):
                fps = 0.0
        pos_frames = getattr(cv2, "CAP_PROP_POS_FRAMES", None)
        pos_msec = getattr(cv2, "CAP_PROP_POS_MSEC", None)
        cvt_color = getattr(cv2, "cvtColor", None)
        bgr2rgb = getattr(cv2, "COLOR_BGR2RGB", None)
        frames: dict[int, Path] = {}
        for index, at in enumerate(stamps):
            if fps > 0 and pos_frames is not None:
                capture.set(
                    pos_frames,
                    int(round(max(0.0, float(at)) * fps)),
                )
            elif pos_msec is not None:
                capture.set(pos_msec, max(0.0, float(at)) * 1000.0)
            ok, frame = capture.read()
            if not ok or frame is None:
                continue
            dest = raw_dir / f"cand{index:03d}.png"
            try:
                if callable(cvt_color) and bgr2rgb is not None:
                    rgb = cvt_color(frame, bgr2rgb)
                else:
                    rgb = frame
                Image.fromarray(rgb).save(dest, format="PNG")
            except (OSError, ValueError, TypeError):
                continue
            if dest.is_file() and dest.stat().st_size > 0:
                frames[index] = dest
        return frames
    except Exception:  # noqa: BLE001 - OpenCV is optional acceleration
        return None
    finally:
        release = getattr(capture, "release", None) if capture is not None else None
        if callable(release):
            try:
                release()
            except Exception:  # noqa: BLE001 - handle cleanup only
                pass


def _grab_frame_png(
    source: Path,
    at_sec: float,
    dest_png: Path,
    *,
    timeout_sec: float = 60.0,
    max_timestamp_sec: float | None = None,
) -> bool:
    try:
        run_ffmpeg_safe(
            _fast_frame_ffmpeg_command(
                source,
                max(0.0, float(at_sec)),
                dest_png,
                max_timestamp_sec=max_timestamp_sec,
            ),
            timeout=float(timeout_sec),
            stage="vf_core_thumbnail_frame",
        )
    except CoreMediaError:
        return False
    return dest_png.is_file() and dest_png.stat().st_size > 0


def _cover_1920x1080(image: Image.Image) -> Image.Image:
    target_ratio = 16.0 / 9.0
    width, height = image.size
    ratio = width / max(1, height)
    if ratio > target_ratio:
        new_width = int(height * target_ratio)
        left = (width - new_width) // 2
        cropped = image.crop((left, 0, left + new_width, height))
    else:
        new_height = int(width / target_ratio)
        top = (height - new_height) // 2
        cropped = image.crop((0, top, width, top + new_height))
    return cropped.resize((1920, 1080), Image.LANCZOS)


def extract_thumbnail_candidates(
    video_or_kdenlive_path: Path,
    output_dir: Path,
    *,
    job_state_path: Path | None = None,
    count: int = 5,
) -> dict[str, Any]:
    """Extract scored 1920x1080 thumbnail candidates from a video.

    Samples candidate frames (skipping B-roll/motion/screen windows
    from the job bus when available), scores sharpness + balanced
    exposure (+ frontal face when OpenCV exists), and writes the
    top ``count`` PNGs plus a contact sheet. Never writes MP4.
    """
    source = Path(video_or_kdenlive_path).expanduser().resolve()
    output = Path(output_dir).expanduser()
    if not source.is_file():
        return {
            "ok": False,
            "error_code": "thumbnail_source_not_found",
            "thumbnails": [],
            "sheet_path": "",
        }
    if source.suffix.casefold() == ".kdenlive":
        return _extract_thumbnails_from_project(
            source,
            output,
            count=int(count),
            job_state_path=job_state_path,
        )
    count = max(1, int(count))
    try:
        probe = probe_media(source)
    except CoreMediaError as exc:
        return {
            "ok": False,
            "error_code": exc.code,
            "thumbnails": [],
            "sheet_path": "",
        }
    duration = float(probe.duration_sec)
    if duration <= 0:
        return {
            "ok": False,
            "error_code": "thumbnail_no_frames",
            "thumbnails": [],
            "sheet_path": "",
        }
    blocked: list[tuple[float, float]] = []
    if job_state_path is not None:
        try:
            from .timeline_occupancy import load_timeline_occupancy

            occupancy = load_timeline_occupancy(Path(job_state_path).expanduser())
            blocked = occupancy.intervals(
                tracks=("V2", "V3", "screen_recording")  # type: ignore[arg-type]
            )
        except Exception:  # noqa: BLE001 - blocking is best-effort
            blocked = []
    sample_total = min(count * 4, max(count, int(duration)))
    if duration < 2.0:
        sample_total = count
    stamps: list[float] = []
    for index in range(sample_total):
        at = duration * (index + 0.5) / sample_total
        if any(start <= at < end for start, end in blocked):
            continue
        stamps.append(round(float(at), 3))
    if not stamps:
        stamps = [round(duration * (i + 0.5) / sample_total, 3) for i in range(sample_total)]
    max_safe_ts = max(0.0, duration - 0.1)
    stamps = [min(stamp, round(max_safe_ts, 3)) for stamp in stamps]
    thumbs_dir = (
        output / "_dados" / "relatorios" / "thumbnails"
        if uses_dados_layout(output, _load_job_payload(job_state_path))
        else output / "thumbnails"
    )
    thumbs_dir.mkdir(parents=True, exist_ok=True)
    scored: list[tuple[float, float, Path]] = []
    with tempfile.TemporaryDirectory(prefix="vf_core_thumbs_") as raw:
        raw_dir = Path(raw)
        opencv_frames = _grab_frames_via_opencv(source, stamps, raw_dir)
        pending_indices = [
            index
            for index in range(len(stamps))
            if opencv_frames is None or index not in opencv_frames
        ]
        extraction_results: dict[int, bool] = {
            index: False for index in pending_indices
        }
        if len(pending_indices) <= 1:
            for index in pending_indices:
                extraction_results[index] = _grab_frame_png(
                    source,
                    stamps[index],
                    raw_dir / f"cand{index:03d}.png",
                    max_timestamp_sec=max_safe_ts,
                )
        elif pending_indices:
            with ThreadPoolExecutor(
                max_workers=min(4, max(1, len(pending_indices)))
            ) as executor:
                futures = {
                    executor.submit(
                        _grab_frame_png,
                        source,
                        stamps[index],
                        raw_dir / f"cand{index:03d}.png",
                        max_timestamp_sec=max_safe_ts,
                    ): index
                    for index in pending_indices
                }
                for future in as_completed(futures):
                    index = futures[future]
                    try:
                        extraction_results[index] = bool(future.result())
                    except Exception:  # noqa: BLE001 - best-effort extraction
                        extraction_results[index] = False
        for index, at in enumerate(stamps):
            probe_png = raw_dir / f"cand{index:03d}.png"
            if opencv_frames is not None and index in opencv_frames:
                probe_png = opencv_frames[index]
            elif not extraction_results.get(index, False):
                continue
            try:
                with Image.open(probe_png) as image:
                    score = _thumbnail_score(image)
            except (OSError, UnidentifiedImageError):
                continue
            scored.append((score, at, probe_png))
        if not scored:
            return {
                "ok": False,
                "error_code": "thumbnail_no_frames",
                "thumbnails": [],
                "sheet_path": "",
            }
        scored.sort(key=lambda item: (-item[0], item[1]))
        winners: list[tuple[float, Path]] = []
        for _score, at, probe_png in scored:
            if any(abs(at - chosen_at) < 1.0 for chosen_at, _ in winners):
                continue
            winners.append((at, probe_png))
            if len(winners) >= count:
                break
        winners.sort(key=lambda item: item[0])
        written: list[Path] = []
        for position, (_at, probe_png) in enumerate(winners, start=1):
            dest = thumbs_dir / f"thumb_{position:02d}.png"
            try:
                with Image.open(probe_png) as image:
                    converted = _cover_1920x1080(image.convert("RGB"))
                    converted.save(dest, format="PNG")
            except (OSError, UnidentifiedImageError):
                continue
            written.append(dest)
    if not written:
        return {
            "ok": False,
            "error_code": "thumbnail_no_frames",
            "thumbnails": [],
            "sheet_path": "",
        }
    sheet = _write_thumbnail_sheet(written, thumbs_dir)
    return {
        "ok": True,
        "thumbnails": [str(path.resolve()) for path in written],
        "sheet_path": str(sheet.resolve()),
    }


def _write_thumbnail_sheet(
    thumbs: list[Path],
    thumbs_dir: Path,
) -> Path:
    cols = 2
    cell_w, cell_h = 480, 270
    rows = math.ceil(len(thumbs) / cols)
    sheet = Image.new("RGB", (cols * cell_w, rows * cell_h), (15, 23, 42))
    for index, thumb in enumerate(thumbs):
        try:
            with Image.open(thumb) as image:
                resized = image.convert("RGB").resize((cell_w, cell_h), Image.LANCZOS)
        except (OSError, UnidentifiedImageError):
            continue
        x = (index % cols) * cell_w
        y = (index // cols) * cell_h
        sheet.paste(resized, (x, y))
    dest = thumbs_dir / "thumbnails_sheet.png"
    sheet.save(dest, format="PNG")
    return dest


def _extract_thumbnails_from_project(
    project: Path,
    output: Path,
    *,
    count: int,
    job_state_path: Path | None = None,
) -> dict[str, Any]:
    """Kdenlive variant: grab melt frames, then score like video."""
    melt = find_melt()
    if melt is None:
        return {
            "ok": False,
            "error_code": "melt_not_found",
            "thumbnails": [],
            "sheet_path": "",
        }
    try:
        _root, fps_num, fps_den, total_frames = _parse_project_timing(project)
    except CoreMediaError as exc:
        return {
            "ok": False,
            "error_code": exc.code,
            "thumbnails": [],
            "sheet_path": "",
        }
    fps = fps_num / fps_den if fps_den else 30.0
    duration_sec = total_frames / fps if fps > 0 and total_frames > 0 else 0.0
    max_safe_ts = (
        max(0.0, duration_sec - 0.1) if duration_sec > 0.0 else None
    )
    frames = _sample_frame_indices(total_frames, max(1, count * 4))
    if total_frames > 0 and max_safe_ts is not None:
        max_safe_frame = max(
            0,
            min(total_frames - 1, int(round(max_safe_ts * fps))),
        )
        frames = [max(0, min(frame, max_safe_frame)) for frame in frames]
    if job_state_path is not None and frames:
        try:
            from .timeline_occupancy import load_timeline_occupancy

            occupancy = load_timeline_occupancy(Path(job_state_path).expanduser())
            blocked = occupancy.intervals(
                tracks=("V2", "V3", "screen_recording")  # type: ignore[arg-type]
            )
        except Exception:  # noqa: BLE001 - blocking is best-effort
            blocked = []
        if blocked:
            free_frames = [
                frame
                for frame in frames
                if not any(start <= frame / fps < end for start, end in blocked)
            ]
            if free_frames:
                frames = free_frames
    if not frames:
        return {
            "ok": False,
            "error_code": "thumbnail_no_frames",
            "thumbnails": [],
            "sheet_path": "",
        }
    thumbs_dir = (
        output / "_dados" / "relatorios" / "thumbnails"
        if uses_dados_layout(output, _load_job_payload(job_state_path))
        else output / "thumbnails"
    )
    thumbs_dir.mkdir(parents=True, exist_ok=True)
    scored: list[tuple[float, int, Path]] = []
    with tempfile.TemporaryDirectory(prefix="vf_core_thumbs_proj_") as raw:
        raw_dir = Path(raw)
        for index, frame in enumerate(frames):
            probe_png = raw_dir / f"cand{index:03d}.png"
            ok = _extract_frame_png(melt, project, int(frame), probe_png, timeout_sec=60.0)
            if not ok:
                ok = _fallback_frame_via_mkv(
                    melt,
                    project,
                    int(frame),
                    probe_png,
                    timeout_sec=60.0,
                    fps=fps,
                    max_timestamp_sec=max_safe_ts,
                )
            if not ok:
                continue
            try:
                with Image.open(probe_png) as image:
                    score = _thumbnail_score(image)
            except (OSError, UnidentifiedImageError):
                continue
            scored.append((score, int(frame), probe_png))
        if not scored:
            return {
                "ok": False,
                "error_code": "thumbnail_no_frames",
                "thumbnails": [],
                "sheet_path": "",
            }
        scored.sort(key=lambda item: (-item[0], item[1]))
        picked = scored[: max(1, int(count))]
        picked.sort(key=lambda item: item[1])
        written: list[Path] = []
        for position, (_score, _frame, probe_png) in enumerate(picked, start=1):
            dest = thumbs_dir / f"thumb_{position:02d}.png"
            try:
                with Image.open(probe_png) as image:
                    converted = _cover_1920x1080(image.convert("RGB"))
                    converted.save(dest, format="PNG")
            except (OSError, UnidentifiedImageError):
                continue
            written.append(dest)
    if not written:
        return {
            "ok": False,
            "error_code": "thumbnail_no_frames",
            "thumbnails": [],
            "sheet_path": "",
        }
    sheet = _write_thumbnail_sheet(written, thumbs_dir)
    return {
        "ok": True,
        "thumbnails": [str(path.resolve()) for path in written],
        "sheet_path": str(sheet.resolve()),
    }
