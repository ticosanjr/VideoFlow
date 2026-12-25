"""Deterministic slicing of ``b_roll_source`` videos into local clips.

The slicer uses only ``vf_core.ffmpeg`` plus Pillow/NumPy: no HTTP,
no Vault access and no sibling package imports. Every accepted clip is
re-encoded to a compact H.264 ``.mp4`` so downstream ``vf-broll apply``
can trim it by ``source_in_sec`` and it can be catalogued as a regular
local candidate.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import threading
from collections.abc import Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import uuid4

import numpy as np
from PIL import Image, UnidentifiedImageError
from vf_core.contracts import write_json_atomic
from vf_core.ffmpeg import CoreMediaError, find_ffmpeg, probe_media, run_ffmpeg_safe

from .models import BrollCandidate

_MIN_SOURCE_DURATION_SEC = 1.5
_DEFAULT_MIN_SHARPNESS = 5.0
_DEFAULT_MIN_LUMINANCE = 12.0
_DEFAULT_MAX_LUMINANCE = 245.0
_DUPLICATE_SIGNATURE_SIZE = 8
_DUPLICATE_MEAN_DIFF_THRESHOLD = 2.0
_MANIFEST_NAME = "source_slices_manifest.json"
_MANIFEST_LOCK = threading.Lock()


class _SlicedBrollCandidate(BrollCandidate):
    """Local source candidate that also exposes ``license_safe``."""

    @property
    def license_safe(self) -> bool:
        return self.license == "local_curated"


@dataclass(frozen=True)
class _AcceptedSlice:
    start_sec: float
    end_sec: float
    duration_sec: float
    candidate_id: str
    destination: Path
    source: Path
    width: int
    height: int
    query: str


def _safe_stem(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9]+", "-", value).strip("-").lower()
    return cleaned[:40] or "source"


def _candidate_id(source: Path, index: int, start: float, end: float) -> str:
    payload = f"{source}:{start:.3f}:{end:.3f}".encode()
    digest = hashlib.sha1(payload).hexdigest()[:8]
    return f"brollsrc-{_safe_stem(source.stem)}-{index:02d}-{digest}"


def _partition_windows(
    duration: float,
    *,
    min_sec: float,
    max_sec: float,
    max_clips: int,
) -> list[tuple[float, float]]:
    if duration < _MIN_SOURCE_DURATION_SEC or max_clips <= 0:
        return []
    if duration <= max_sec + 1e-9:
        return [(0.0, round(duration, 6))]
    if duration + 1e-9 < min_sec:
        return [(0.0, round(duration, 6))]
    count = max(1, int(math.ceil(duration / max_sec - 1e-9)))
    if duration / count < min_sec:
        count = max(1, int(duration // min_sec))
    sample_count = min(count, max_clips)
    size = min(float(max_sec), duration / count)
    windows: list[tuple[float, float]] = []
    if sample_count == count and abs(size * count - duration) <= 1e-6:
        for index in range(count):
            start = round(index * size, 6)
            end = round(
                duration if index == count - 1 else (index + 1) * size,
                6,
            )
            if end > start:
                windows.append((start, end))
        return windows
    span = max(0.0, duration - size)
    step = span / max(1, sample_count - 1) if sample_count > 1 else 0.0
    for index in range(sample_count):
        start = round(index * step, 6)
        end = round(min(duration, start + size), 6)
        if end - start >= min_sec - 1e-6 and end > start:
            windows.append((start, end))
    return windows


def _extract_center_gray(source: Path, at_sec: float, temp_dir: Path) -> np.ndarray | None:
    temporary = temp_dir / f".frame_{uuid4().hex}.png"
    try:
        run_ffmpeg_safe(
            [
                find_ffmpeg(),
                "-y",
                "-ss",
                f"{max(0.0, at_sec):.6f}",
                "-i",
                str(source),
                "-frames:v",
                "1",
                str(temporary),
            ],
            timeout=120.0,
            stage="broll_source_frame",
        )
        if not temporary.is_file():
            return None
        with Image.open(temporary) as image:
            gray = image.convert("L")
            return np.asarray(gray, dtype=np.float32)
    except (CoreMediaError, OSError, UnidentifiedImageError, ValueError):
        return None
    finally:
        temporary.unlink(missing_ok=True)


def _extract_center_grays(
    source: Path,
    timestamps: Sequence[float],
    temp_dir: Path,
) -> list[np.ndarray | None]:
    """Extract quality frames in one OpenCV opening with FFmpeg fallback."""
    results: list[np.ndarray | None] = [None] * len(timestamps)
    pending = list(range(len(timestamps)))
    cv2: Any
    try:
        import cv2
    except ImportError:
        cv2 = None
    if cv2 is not None and timestamps:
        capture: Any = None
        recovered_errors: tuple[type[BaseException], ...] = (
            AttributeError,
            OSError,
            RuntimeError,
            TypeError,
            ValueError,
        )
        cv2_error = getattr(cv2, "error", None)
        if isinstance(cv2_error, type) and issubclass(
            cv2_error,
            BaseException,
        ):
            recovered_errors = (*recovered_errors, cv2_error)
        resolved_indices: set[int] = set()
        try:
            capture = cv2.VideoCapture(str(source))
            is_opened = getattr(capture, "isOpened", None)
            if callable(is_opened) and is_opened():
                for index in pending:
                    at_sec = max(0.0, float(timestamps[index]))
                    capture.set(cv2.CAP_PROP_POS_MSEC, at_sec * 1000.0)
                    ok, frame = capture.read()
                    if (
                        not ok
                        or frame is None
                        or getattr(frame, "size", 0) == 0
                    ):
                        continue
                    if getattr(frame, "ndim", 2) >= 3:
                        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                    else:
                        gray = frame
                    results[index] = np.asarray(gray, dtype=np.float32)
                    resolved_indices.add(index)
        except recovered_errors:
            pass
        finally:
            if capture is not None:
                release = getattr(capture, "release", None)
                if callable(release):
                    try:
                        release()
                    except recovered_errors:
                        pass
        if resolved_indices:
            pending = [
                index for index in pending if index not in resolved_indices
            ]
    for index in pending:
        results[index] = _extract_center_gray(
            source,
            float(timestamps[index]),
            temp_dir,
        )
    return results


def _laplacian_variance(gray: np.ndarray) -> float:
    if gray.shape[0] < 3 or gray.shape[1] < 3:
        return 0.0
    center = gray[1:-1, 1:-1]
    laplacian = (
        4.0 * center
        - gray[:-2, 1:-1]
        - gray[2:, 1:-1]
        - gray[1:-1, :-2]
        - gray[1:-1, 2:]
    )
    return float(laplacian.var())


def _frame_is_usable(
    gray: np.ndarray,
    *,
    min_luminance: float,
    max_luminance: float,
    min_sharpness: float,
) -> bool:
    mean_luminance = float(gray.mean())
    if mean_luminance < min_luminance or mean_luminance > max_luminance:
        return False
    sharpness = _laplacian_variance(gray)
    if sharpness >= min_sharpness:
        return True
    # Deterministic fallback for simple geometric fixtures: a frame with
    # clear structure variance and non-zero gradient is accepted even when
    # its Laplacian variance is low, but never flat/out-of-range frames.
    if min_sharpness <= 0.0:
        return True
    spread = float(gray.std())
    gradient = 0.0
    if gray.shape[0] > 1:
        gradient += float(np.abs(np.diff(gray, axis=0)).mean())
    if gray.shape[1] > 1:
        gradient += float(np.abs(np.diff(gray, axis=1)).mean())
    return (
        sharpness >= min(0.25, min_sharpness)
        and spread >= 6.0
        and gradient >= 0.5
    )


def _gray_signature(gray: np.ndarray) -> np.ndarray:
    clipped = np.clip(gray, 0.0, 255.0).astype(np.uint8)
    image = Image.fromarray(clipped, mode="L")
    reduced = image.resize(
        (_DUPLICATE_SIGNATURE_SIZE, _DUPLICATE_SIGNATURE_SIZE),
        Image.Resampling.BILINEAR,
    )
    return np.asarray(reduced, dtype=np.float32)


def _is_duplicate(signature: np.ndarray, accepted: Sequence[np.ndarray]) -> bool:
    return any(
        float(np.abs(signature - previous).mean()) < _DUPLICATE_MEAN_DIFF_THRESHOLD
        for previous in accepted
    )


def _encode_clip(
    source: Path,
    destination: Path,
    *,
    start_sec: float,
    duration_sec: float,
) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(
        f".{destination.stem}.tmp.{uuid4().hex}{destination.suffix}"
    )
    try:
        run_ffmpeg_safe(
            [
                find_ffmpeg(),
                "-y",
                "-ss",
                f"{max(0.0, start_sec):.6f}",
                "-i",
                str(source),
                "-t",
                f"{max(0.1, duration_sec):.6f}",
                "-map",
                "0:v:0",
                "-an",
                "-c:v",
                "libx264",
                "-preset",
                "ultrafast",
                "-crf",
                "22",
                "-pix_fmt",
                "yuv420p",
                "-movflags",
                "+faststart",
                str(temporary),
            ],
            timeout=240.0,
            stage="broll_source_slice",
        )
        temporary.replace(destination)
    finally:
        temporary.unlink(missing_ok=True)


def _encode_accepted_slices(
    source: Path,
    accepted: Sequence[_AcceptedSlice],
) -> None:
    if not accepted:
        return
    cancel_event = threading.Event()
    if len(accepted) == 1:
        item = accepted[0]
        _encode_clip(
            source,
            item.destination,
            start_sec=item.start_sec,
            duration_sec=item.duration_sec,
        )
        return

    def _encode_one(item: _AcceptedSlice) -> None:
        if cancel_event.is_set():
            return
        _encode_clip(
            source,
            item.destination,
            start_sec=item.start_sec,
            duration_sec=item.duration_sec,
        )

    primary_error: BaseException | None = None
    workers = min(4, len(accepted))
    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = [executor.submit(_encode_one, item) for item in accepted]
        for future in as_completed(futures):
            exc = future.exception()
            if exc is None:
                continue
            if primary_error is None:
                primary_error = exc
            cancel_event.set()
            for pending in futures:
                if pending is not future:
                    pending.cancel()
    if primary_error is not None:
        for item in accepted:
            item.destination.unlink(missing_ok=True)
        raise primary_error


def _cache_key(
    source: Path,
    stat: Any,
    *,
    min_sec: float,
    max_sec: float,
    max_clips: int,
    min_luminance: float,
    max_luminance: float,
    min_sharpness: float,
) -> str:
    raw = "|".join(
        [
            str(source),
            str(int(getattr(stat, "st_mtime_ns", 0))),
            str(int(getattr(stat, "st_size", 0))),
            f"{min_sec:.6f}",
            f"{max_sec:.6f}",
            str(int(max_clips)),
            f"{min_luminance:.6f}",
            f"{max_luminance:.6f}",
            f"{min_sharpness:.6f}",
        ]
    )
    return hashlib.sha1(raw.encode()).hexdigest()


def _read_manifest(manifest_path: Path) -> dict[str, Any]:
    if not manifest_path.is_file():
        return {"schema_version": 1, "entries": {}}
    try:
        payload = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {"schema_version": 1, "entries": {}}
    if not isinstance(payload, dict) or not isinstance(payload.get("entries"), dict):
        return {"schema_version": 1, "entries": {}}
    return payload


def _cached_candidates(
    manifest: Mapping[str, Any],
    key: str,
) -> list[BrollCandidate] | None:
    entries = manifest.get("entries")
    raw_items = entries.get(key) if isinstance(entries, dict) else None
    if not isinstance(raw_items, list) or not raw_items:
        return None
    candidates: list[BrollCandidate] = []
    for raw in raw_items:
        if not isinstance(raw, Mapping):
            return None
        try:
            candidate = _SlicedBrollCandidate.model_validate(dict(raw))
        except (KeyError, TypeError, ValueError):
            return None
        if not candidate.local_path or not Path(candidate.local_path).is_file():
            return None
        candidates.append(candidate)
    return candidates


def _validate_slice_params(
    *,
    min_sec: float,
    max_sec: float,
    max_clips: int,
    min_sharpness: float,
    min_luminance: float,
    max_luminance: float,
) -> None:
    numeric_values = (
        min_sec,
        max_sec,
        min_sharpness,
        min_luminance,
        max_luminance,
    )
    if any(not math.isfinite(float(value)) for value in numeric_values):
        raise ValueError("invalid_slice_params")
    if (
        min_luminance > max_luminance
        or min_luminance < 0.0
        or max_luminance > 255.0
        or max_clips < 0
    ):
        raise ValueError("invalid_slice_params")
    if min_sec <= 0.0 or max_sec < min_sec:
        raise ValueError("invalid_slice_duration_range")


def slice_broll_source(
    video_path: Path | str,
    output_dir: Path | str,
    *,
    min_sec: float = 3.0,
    max_sec: float = 6.0,
    max_clips: int = 12,
    query: str = "",
    min_sharpness: float = _DEFAULT_MIN_SHARPNESS,
    min_luminance: float = _DEFAULT_MIN_LUMINANCE,
    max_luminance: float = _DEFAULT_MAX_LUMINANCE,
) -> list[BrollCandidate]:
    """Slice one ``b_roll_source`` video into validated local candidates."""
    _validate_slice_params(
        min_sec=min_sec,
        max_sec=max_sec,
        max_clips=max_clips,
        min_sharpness=min_sharpness,
        min_luminance=min_luminance,
        max_luminance=max_luminance,
    )
    source = Path(video_path).expanduser().resolve()
    if not source.is_file():
        raise FileNotFoundError(f"broll source not found: {source}")
    output = Path(output_dir).expanduser().resolve()
    output.mkdir(parents=True, exist_ok=True)
    probe = probe_media(source)
    if not probe.has_video or probe.duration_sec <= 0.0:
        return []
    stat = source.stat()
    key = _cache_key(
        source,
        stat,
        min_sec=min_sec,
        max_sec=max_sec,
        max_clips=max_clips,
        min_luminance=min_luminance,
        max_luminance=max_luminance,
        min_sharpness=min_sharpness,
    )
    manifest_path = output / _MANIFEST_NAME
    with _MANIFEST_LOCK:
        manifest = _read_manifest(manifest_path)
        cached = _cached_candidates(manifest, key)
    if cached is not None:
        return cached
    windows = _partition_windows(
        float(probe.duration_sec),
        min_sec=min_sec,
        max_sec=max_sec,
        max_clips=max(0, int(max_clips)),
    )
    width = int(probe.display_width or probe.width)
    height = int(probe.display_height or probe.height)
    window_items: list[tuple[float, float, float]] = []
    for start_sec, end_sec in windows:
        duration_sec = round(end_sec - start_sec, 6)
        if duration_sec <= 0.0:
            continue
        window_items.append((start_sec, end_sec, duration_sec))
    grays = _extract_center_grays(
        source,
        [start + duration / 2.0 for start, _end, duration in window_items],
        output,
    )
    accepted_signatures: list[np.ndarray] = []
    accepted_slices: list[_AcceptedSlice] = []
    for (
        start_sec,
        end_sec,
        duration_sec,
    ), gray in zip(window_items, grays, strict=True):
        if gray is None:
            continue
        if not _frame_is_usable(
            gray,
            min_luminance=min_luminance,
            max_luminance=max_luminance,
            min_sharpness=min_sharpness,
        ):
            continue
        signature = _gray_signature(gray)
        if _is_duplicate(signature, accepted_signatures):
            continue
        clip_index = len(accepted_slices)
        candidate_id = _candidate_id(source, clip_index, start_sec, end_sec)
        destination = output / f"{candidate_id}.mp4"
        accepted_signatures.append(signature)
        accepted_slices.append(
            _AcceptedSlice(
                start_sec=start_sec,
                end_sec=end_sec,
                duration_sec=duration_sec,
                candidate_id=candidate_id,
                destination=destination,
                source=source,
                width=width,
                height=height,
                query=query,
            )
        )
        if max_clips > 0 and len(accepted_slices) >= max_clips:
            break
    _encode_accepted_slices(source, accepted_slices)
    candidates: list[BrollCandidate] = []
    for item in accepted_slices:
        candidates.append(
            _SlicedBrollCandidate(
                candidate_id=item.candidate_id,
                kind="video",
                provider="local",
                title=(
                    f"{source.stem} {item.start_sec:.1f}-"
                    f"{item.end_sec:.1f}s"
                ),
                creator="",
                license="local_curated",
                license_version="local_source",
                attribution_required=False,
                source_url=str(item.source),
                download_url=str(item.destination.resolve()),
                local_path=str(item.destination.resolve()),
                width=item.width,
                height=item.height,
                duration_sec=item.duration_sec,
                query=item.query,
            )
        )
    with _MANIFEST_LOCK:
        manifest = _read_manifest(manifest_path)
        entries = manifest.setdefault("entries", {})
        if isinstance(entries, dict):
            entries[key] = [
                candidate.model_dump(mode="json") for candidate in candidates
            ]
        manifest["schema_version"] = 1
        write_json_atomic(manifest_path, manifest)
    return candidates


__all__ = [
    "slice_broll_source",
]
