"""Kdenlive-first B-roll pipeline with opt-in melt rendering."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sqlite3
import tempfile
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

import numpy as np
from PIL import Image, ImageEnhance, ImageFilter, ImageOps, UnidentifiedImageError
from vf_core import cli_bridge as _cli_bridge
from vf_core.artifact_cache import (
    artifact_cache_path,
    compute_artifact_key,
    get_or_build_artifact,
)
from vf_core.contracts import (
    AspectPreset,
    AssetEntry,
    AssetTimingMeta,
    EditedTranscript,
    JobState,
    ReviewItem,
    StageManifest,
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
from vf_core.face_framing import detect_face_anchor
from vf_core.ffmpeg import (
    CoreMediaError,
    find_ffmpeg,
    probe_media,
    run_ffmpeg_safe,
)
from vf_core.kdenlive import KdenliveProfile
from vf_core.mcp_common import resolve_job_profile
from vf_core.melt import MeltRenderResult, render_kdenlive_mp4
from vf_core.multi_source import choose_safe_pip_corner
from vf_core.nvenc import nvenc_args, probe_nvenc
from vf_core.parallel import run_parallel_ordered
from vf_core.progress import TaskProgress
from vf_core.review import build_review_html
from vf_core.scene_map import SceneMap, load_scene_map
from vf_core.transcript import locate_phrase, resolve_transcript
from vf_core.validator import validate_final_project
from vf_core.video_cache import (
    is_shared_cache_disabled,
    resolve_shared_media_pool,
)
from vf_core.workspace import (
    build_project_dashboard_html,
    catalog_search_dirs,
    collect_referenced_media_paths,
    copy_kdenlive_with_sidecar,
    ensure_project_layout,
    record_stage_metric,
    refresh_downstream_stages,
    resolve_or_copy_job_state,
    resolve_target_kdenlive_path,
    transactional_stage,
)

from . import vault_adapter
from .models import BrollApplyResult, BrollCandidate, BrollPlacement
from .motion import (
    build_ken_burns_keyframes,
    next_broll_transition,
    next_ken_burns_motion,
)
from .slot_selector import (
    DEFAULT_ANCHOR_LEAD_SEC,
    MAX_ANCHOR_LEAD_SEC,
    _pick_anchor_word,
    adaptive_broll_cooldown_window,
    enforce_broll_spacing,
    select_broll_pool_sequence,
)


def default_broll_pool_dir() -> Path:
    """Re-export the persistent shared B-roll pool path helper."""
    from .providers import default_broll_pool_dir as _default_broll_pool_dir

    return _default_broll_pool_dir()


DARK_BROLL_INSUFFICIENT_ERROR_CODE = "dark_broll_insufficient_real_media"
DARK_BROLL_INSUFFICIENT_FIX_HINT = (
    "Aprove B-rolls no vf-vault ou configure as chaves de API "
    "com videoflow.bat apis."
)
_FULL_COVER_SLICE_MIN_SEC = 4.0
_FULL_COVER_SLICE_MAX_SEC = 8.0
_FULL_COVER_MAX_SLICES_PER_VIDEO = 4
_FULL_COVER_SLICE_SOURCE_MIN_SEC = 10.0


class DarkBrollInsufficientRealMediaError(ValueError):
    """Fail-closed error when Dark B-roll cannot be covered by real media."""

    code = DARK_BROLL_INSUFFICIENT_ERROR_CODE
    error_code = DARK_BROLL_INSUFFICIENT_ERROR_CODE
    fix_hint = DARK_BROLL_INSUFFICIENT_FIX_HINT

    def __init__(self, detail: str = "") -> None:
        self.detail = str(detail or "").strip()
        message = f"{self.code}: {self.detail}" if self.detail else self.code
        super().__init__(message)


def _timeline_coverage_ratio(
    placements: Sequence[BrollPlacement],
    duration_sec: float,
) -> float:
    duration = max(0.0, float(duration_sec or 0.0))
    if duration <= 0.0:
        return 1.0
    intervals = sorted(
        (
            max(0.0, min(duration, float(item.start_sec))),
            max(0.0, min(duration, float(item.end_sec))),
        )
        for item in placements
        if float(item.end_sec) > float(item.start_sec)
    )
    covered = 0.0
    cursor = 0.0
    for start, end in intervals:
        if end <= cursor:
            continue
        if start > cursor:
            cursor = start
        if end > cursor:
            covered += end - cursor
            cursor = end
    return max(0.0, min(1.0, covered / duration))


def _hidden_v1_source_paths(
    job: JobState,
    job_path: Path,
    base: BaseTimeline | None = None,
) -> set[str]:
    candidates: list[Path] = []
    for raw in (
        job.source_video,
        job.base_video,
        getattr(base, "source_video", "") if base is not None else "",
    ):
        text = str(raw or "").strip()
        if text:
            candidates.append(_resolve_path(job_path.parent, text))
    for item in job.inputs or ():
        if str(getattr(item, "role", "") or "") == "a_roll":
            text = str(getattr(item, "path", "") or "").strip()
            if text:
                candidates.append(_resolve_path(job_path.parent, text))
    resolved: set[str] = set()
    for path in candidates:
        try:
            resolved.add(str(path.expanduser().resolve()))
        except OSError:
            resolved.add(str(path))
    return resolved


def _clean_source_url(value: str) -> str:
    try:
        return validate_source_url(value)
    except ValueError:
        return ""


def _resolve_path(base: Path, raw: str) -> Path:
    path = Path(raw).expanduser()
    return path if path.is_absolute() else base / path


def _frame_at(
    seconds: float,
    fps_num: int,
    fps_den: int,
) -> int:
    return max(
        0,
        int(round(seconds * fps_num / fps_den)),
    )


def _load_base_timeline(
    job: JobState,
    job_path: Path,
) -> BaseTimeline:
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


def _prepare_job_copy(
    job_path: Path,
    output_dir: Path,
) -> Path:
    return resolve_or_copy_job_state(job_path, output_dir)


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
        job_id=output_dir.name or "broll",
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


def _unique_id(raw: str, used: set[str]) -> str:
    candidate = raw
    index = 2
    while candidate in used:
        candidate = f"{raw}_{index}"
        index += 1
    used.add(candidate)
    return candidate


def _aspect_preset_for_profile(profile: KdenliveProfile) -> AspectPreset:
    if profile.height > profile.width:
        return "portrait_9_16"
    if profile.width == profile.height:
        return "square_1_1"
    return "landscape_16_9"


def _sha256_file(path: Path) -> str:
    try:
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()
    except OSError:
        return ""


def _preview_video_cpu_encoder_args() -> tuple[str, ...]:
    """Fast CPU fallback for prepared B-roll pre-cuts."""
    return (
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-crf",
        "20",
        "-threads",
        "2",
        "-pix_fmt",
        "yuv420p",
    )


@lru_cache(maxsize=4)
def _preview_video_encoder_args_cached(
    probe_fn: Any,
) -> tuple[str, ...]:
    try:
        nvenc_probe = probe_fn()
    except Exception:  # noqa: BLE001 - fallback to CPU encoder
        nvenc_probe = None
    if nvenc_probe is not None and nvenc_probe.available:
        return tuple(
            nvenc_args(
                nvenc_probe,
                quality="preview",
                preset="p3",
                cq=20,
            )
        )
    return _preview_video_cpu_encoder_args()


def _preview_video_encoder_args() -> list[str]:
    return list(_preview_video_encoder_args_cached(probe_nvenc))


def _broll_ffmpeg_worker_cap(*, nvenc_active: bool) -> int:
    """Concurrency cap for prepared B-roll encodes.

    Honors ``VF_MAX_FFMPEG_WORKERS`` when configured; otherwise caps NVENC at
    2 concurrent sessions and CPU at ``min(3, cpu_count)``.
    """
    raw_cap = str(os.environ.get("VF_MAX_FFMPEG_WORKERS", "")).strip()
    if raw_cap:
        try:
            parsed = int(raw_cap)
        except ValueError:
            parsed = 0
        if parsed > 0:
            return parsed
    if nvenc_active:
        return 2
    return max(1, min(3, os.cpu_count() or 1))


def _run_preview_video_encode(
    build_args: Callable[[list[str]], list[str]],
    *,
    stage: str,
) -> None:
    """Run a preview encode, falling back to CPU if NVENC fails at runtime."""
    encoder_args = _preview_video_encoder_args()
    try:
        run_ffmpeg_safe(
            build_args(encoder_args),
            timeout=360.0,
            stage=stage,
        )
        return
    except CoreMediaError:
        if "h264_nvenc" not in encoder_args:
            raise
    run_ffmpeg_safe(
        build_args(list(_preview_video_cpu_encoder_args())),
        timeout=360.0,
        stage=stage,
    )


def _materialize_link_or_copy(source: Path, destination: Path) -> Path:
    """Hardlink cache entry into project, atomically copying on cross-volume."""
    src = Path(source)
    dest = Path(destination)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        try:
            if os.path.samefile(src, dest):
                return dest
        except OSError:
            pass
        dest.unlink()
    try:
        os.link(src, dest)
        return dest
    except OSError:
        temporary = dest.with_name(f".{dest.name}.{uuid4().hex}.tmp")
        try:
            shutil.copy2(src, temporary)
            os.replace(temporary, dest)
        finally:
            temporary.unlink(missing_ok=True)
        return dest


_PREPARED_BROLL_CACHE_LOCK = threading.Lock()


def _prepared_broll_cache_dir(
    shared_cache_dir: str | Path | None = None,
) -> Path:
    if shared_cache_dir is not None and str(shared_cache_dir).strip():
        return Path(shared_cache_dir).expanduser() / "prepared_broll"
    env_cache = (
        os.environ.get("VF_SHARED_CACHE_DIR", "").strip()
        or os.environ.get("VF_STUDIO_CACHE_DIR", "").strip()
    )
    if env_cache:
        return Path(env_cache).expanduser() / "prepared_broll"
    return resolve_shared_media_pool("broll") / "prepared_broll"


def _prepared_broll_cache_path(
    source: Path,
    *,
    operation: str,
    profile: KdenliveProfile,
    fit_mode: str,
    suffix: str,
    source_in_sec: float = 0.0,
    duration_sec: float = 0.0,
    shared_cache_dir: str | Path | None = None,
) -> Path | None:
    if is_shared_cache_disabled():
        return None
    content_hash = _sha256_file(source)
    if not content_hash:
        return None
    try:
        cache_dir = _prepared_broll_cache_dir(shared_cache_dir)
    except OSError:
        return None
    key = compute_artifact_key(
        content_hash,
        {
            "operation": operation,
            "width": int(profile.width),
            "height": int(profile.height),
            "fps_num": int(profile.fps_num),
            "fps_den": int(profile.fps_den),
            "source_in_sec": round(float(source_in_sec), 6),
            "duration_sec": round(float(duration_sec), 6),
            "fit_mode": str(fit_mode),
        },
        version="prepared_broll_v1",
    )
    return artifact_cache_path(cache_dir, key, suffix=suffix)


def _restore_prepared_broll_cache(
    cache_path: Path | None,
    destination: Path,
) -> bool:
    if cache_path is None:
        return False
    try:
        if not cache_path.is_file() or cache_path.stat().st_size <= 0:
            return False
        _materialize_link_or_copy(cache_path, destination)
    except OSError:
        return False
    return destination.is_file() and destination.stat().st_size > 0


def _store_prepared_broll_cache(
    cache_path: Path | None,
    prepared: Path,
) -> None:
    if cache_path is None:
        return
    try:
        if not prepared.is_file() or prepared.stat().st_size <= 0:
            return
        with _PREPARED_BROLL_CACHE_LOCK:
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            temporary = cache_path.with_name(
                f".{cache_path.name}.{uuid4().hex}.tmp"
            )
            try:
                _materialize_link_or_copy(prepared, temporary)
                os.replace(temporary, cache_path)
            finally:
                temporary.unlink(missing_ok=True)
    except OSError:
        return


def _prepared_broll_file_valid(path: Path) -> bool:
    try:
        return path.is_file() and path.stat().st_size > 0
    except OSError:
        return False


def _prepare_cached_broll_artifact(
    cache_path: Path | None,
    destination: Path,
    *,
    suffix: str,
    build_fn: Callable[[Path], Path],
) -> Path:
    """Build a prepared B-roll artifact through the shared artifact cache."""
    dest = Path(destination)
    if cache_path is None or is_shared_cache_disabled():
        return Path(build_fn(dest)).resolve()
    cache_dir = cache_path.parent
    key = cache_path.stem
    return get_or_build_artifact(
        cache_dir,
        key,
        lambda staging: build_fn(Path(staging)),
        suffix=suffix,
        validator=_prepared_broll_file_valid,
        materialize_to=dest,
        copy_fallback=True,
    )


PreparedAssetKey = tuple[object, ...]


def _prepared_asset_cache_key(
    source: Path,
    *,
    source_in_sec: float,
    duration_sec: float,
    fit_mode: str,
    profile: KdenliveProfile,
    background_path: Path | None = None,
) -> PreparedAssetKey:
    return (
        str(Path(source).expanduser().resolve()),
        round(float(source_in_sec), 3),
        round(float(duration_sec), 3),
        str(fit_mode),
        int(profile.width),
        int(profile.height),
        int(profile.fps_num),
        int(profile.fps_den),
        (
            str(Path(background_path).expanduser().resolve())
            if background_path is not None
            else ""
        ),
    )


def _prepare_deduplicated_asset(
    key: PreparedAssetKey,
    *,
    registry: dict[PreparedAssetKey, Path] | None,
    pending: dict[PreparedAssetKey, threading.Event] | None,
    lock: threading.Lock | None,
    prepare_fn: Callable[[], Path],
) -> Path:
    if registry is None or pending is None or lock is None:
        return Path(prepare_fn()).resolve()
    event: threading.Event
    while True:
        with lock:
            existing = registry.get(key)
            if existing is not None and existing.is_file():
                return existing.resolve()
            current = pending.get(key)
            if current is None:
                event = threading.Event()
                pending[key] = event
                break
            event = current
        event.wait(timeout=420.0)
    try:
        prepared = Path(prepare_fn()).resolve()
        with lock:
            registry[key] = prepared
        return prepared
    finally:
        with lock:
            pending.pop(key, None)
        event.set()


def _vault_id_from_placement(placement: BrollPlacement) -> int:
    try:
        vault_asset_id = int(placement.vault_asset_id)
    except (TypeError, ValueError):
        return 0
    return vault_asset_id if vault_asset_id > 0 else 0


_EXTERNAL_INGEST_PROVIDERS = frozenset(
    {"pexels", "pixabay", "unsplash", "coverr"}
)


def _job_vault_data_dir_candidates(job_path: Path) -> list[str]:
    if not job_path.is_file():
        return []
    try:
        payload = json.loads(
            job_path.read_text(encoding="utf-8-sig")
        )
    except (OSError, ValueError):
        return []
    if not isinstance(payload, dict):
        return []
    candidates: list[str] = []
    for source in (payload, payload.get("meta")):
        if not isinstance(source, dict):
            continue
        for key in ("vault_data_dir", "vault_dir", "data_dir"):
            raw = source.get(key)
            if isinstance(raw, str) and raw.strip():
                candidates.append(raw.strip())
    return candidates


def _catalog_vault_data_dir_candidates(
    catalog: Mapping[str, Mapping[str, Any]],
) -> list[str]:
    candidates: list[str] = []
    for entry in catalog.values():
        if not isinstance(entry, Mapping):
            continue
        for key in ("vault_data_dir", "vault_dir", "data_dir"):
            raw = entry.get(key)
            if isinstance(raw, str) and raw.strip():
                candidates.append(raw.strip())
    return candidates


def _resolve_broll_vault_data_dir(
    vault_data_dir: str | Path | None,
    *,
    job_path: Path,
    catalog: Mapping[str, Mapping[str, Any]],
) -> Path:
    if vault_data_dir is not None and str(vault_data_dir).strip():
        return vault_adapter.resolve_vault_data_dir(vault_data_dir)
    for raw in (
        *_job_vault_data_dir_candidates(job_path),
        *_catalog_vault_data_dir_candidates(catalog),
    ):
        candidate = Path(raw).expanduser()
        if not candidate.is_absolute():
            candidate = job_path.parent / candidate
        return candidate.resolve()
    return vault_adapter.resolve_vault_data_dir(None)


def _filter_active_vault_ids(
    asset_ids: Sequence[int],
    data_dir: Path,
) -> tuple[list[int], list[int]]:
    requested = list(dict.fromkeys(int(item) for item in asset_ids))
    if not requested:
        return [], []
    data_path = Path(data_dir).expanduser()
    db_path = data_path / "broll.db"
    if not db_path.is_file():
        # Preserve legacy unconfigured calls while failing closed for an
        # explicit Vault directory that has no database yet.
        if data_path.exists():
            return [], requested
        return requested, []
    from .providers import is_synthetic_media_metadata

    try:
        with sqlite3.connect(
            f"file:{db_path.as_posix()}?mode=ro",
            uri=True,
        ) as connection:
            placeholders = ",".join("?" for _ in requested)
            rows = connection.execute(
                "SELECT id, status, source_type, file_path, title "
                f"FROM assets WHERE id IN ({placeholders})",
                requested,
            ).fetchall()
    except sqlite3.Error:
        return [], requested
    found: set[int] = set()
    for row in rows:
        asset_id = int(row[0])
        status = str(row[1] or "").strip().casefold()
        source_type = str(row[2] or "")
        file_path = str(row[3] or "")
        title = str(row[4] or "")
        if status != "approved":
            continue
        if is_synthetic_media_metadata(
            paths=[file_path],
            source_type=source_type,
            title=title,
        ):
            continue
        found.add(asset_id)
    return (
        [item for item in requested if item in found],
        [item for item in requested if item not in found],
    )


def _vault_ingest_command(
    project_dir: Path,
    args: Sequence[str],
    *,
    use_runner: bool,
) -> list[str]:
    if use_runner:
        return [
            "uv",
            "run",
            "--project",
            str(project_dir),
            "vf-vault",
            *args,
        ]
    return _cli_bridge.build_worker_command(
        project_dir,
        "vf-vault",
        "vf_vault.cli",
        list(args),
    )


def _invoke_vault_ingest(
    runner: object,
    command: list[str],
    *,
    cwd: Path,
) -> dict[str, Any]:
    if not callable(runner):
        raise ValueError("invalid_vault_runner")
    try:
        payload = runner(command, cwd=cwd, timeout_sec=60.0)
    except TypeError:
        payload = runner(command)
    if not isinstance(payload, Mapping):
        raise ValueError("invalid_vault_ingest_payload")
    return dict(payload)


def _ingest_external_placements_to_vault(
    resolved: Sequence[tuple[BrollPlacement, Path]],
    *,
    vault_data_dir: str | Path | None,
    vault_runner: object | None,
    warnings_out: list[str],
) -> None:
    """Best-effort send validated external API files to the Vault inbox."""
    project_dir = vault_adapter.vault_project_dir()
    workspace_root = project_dir.parent.parent
    data_dir = vault_adapter.resolve_vault_data_dir(vault_data_dir)
    seen_paths: set[str] = set()
    for placement, local_path in resolved:
        provider = str(placement.provider or "").strip().casefold()
        if provider not in _EXTERNAL_INGEST_PROVIDERS:
            continue
        resolved_local = str(local_path.expanduser().resolve())
        if resolved_local in seen_paths:
            continue
        seen_paths.add(resolved_local)
        request_payload: dict[str, Any] = {
            "file_path": resolved_local,
            "media_type": (
                placement.kind
                if placement.kind in {"video", "image"}
                else "video"
            ),
            "source_type": provider,
            "status": "inbox",
            "title": str(placement.title or local_path.stem),
            "description": str(placement.query or ""),
            "creator": str(placement.creator or ""),
            "license": str(placement.license or ""),
            "license_version": str(placement.license_version or ""),
            "source_url": str(placement.source_url or ""),
            "tags": [str(tag) for tag in placement.tags],
        }
        request_path = (
            Path(tempfile.gettempdir())
            / f"vf_broll_vault_ingest_{uuid4().hex}.json"
        )
        label = str(placement.candidate_id or local_path.name)
        try:
            write_json_atomic(request_path, request_payload)
            args = [
                "ingest-json",
                "--data-dir",
                str(data_dir),
                "--request-json",
                str(request_path),
            ]
            command = _vault_ingest_command(
                project_dir,
                args,
                use_runner=vault_runner is not None,
            )
            if vault_runner is not None:
                payload = _invoke_vault_ingest(
                    vault_runner,
                    command,
                    cwd=workspace_root,
                )
            else:
                payload = _cli_bridge.run_worker_json(
                    command,
                    cwd=workspace_root,
                    timeout_sec=60.0,
                )
            if payload.get("ok") is False:
                code = str(payload.get("error_code") or "vault_ingest_failed")
                warnings_out.append(
                    f"vault_ingest_external_failed:{label}:{code}"
                )
        except Exception as exc:  # noqa: BLE001 - best-effort ingest warning
            code = str(getattr(exc, "code", "") or type(exc).__name__)
            warnings_out.append(
                f"vault_ingest_external_failed:{label}:{code}"
            )
        finally:
            request_path.unlink(missing_ok=True)


_IMAGE_KEN_BURNS_MOTIONS: tuple[str, ...] = (
    "zoom_in",
    "zoom_out",
    "pan_left",
    "pan_right",
    "tilt_up",
    "tilt_down",
    "diagonal_kb",
    "slide_in_right",
    "slide_in_bottom",
)
_PREPARED_PNG_MIN_RGB_STD = 6.0
_PREPARED_PNG_1080P_MIN_BYTES = 300_000


def _prepared_png_stats(
    path: Path,
) -> tuple[int, int, float, int]:
    target = Path(path)
    size_bytes = int(target.stat().st_size)
    with Image.open(target) as image:
        image.load()
        rgb = image.convert("RGB")
        width, height = rgb.size
        array = np.asarray(rgb, dtype=np.float64)
    spatial_std = (
        float(array.std(axis=(0, 1)).mean())
        if array.size
        else 0.0
    )
    return int(width), int(height), spatial_std, size_bytes


def _validate_prepared_png(
    path: Path,
    *,
    expected_width: int,
    expected_height: int,
) -> tuple[bool, str]:
    target = Path(path)
    if not target.is_file():
        return False, "missing_file"
    try:
        width, height, rgb_std, size_bytes = _prepared_png_stats(target)
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        return False, f"decode_failed:{type(exc).__name__}"
    if width != int(expected_width) or height != int(expected_height):
        return False, (
            f"dimension_mismatch:{width}x{height}"
            f"!={int(expected_width)}x{int(expected_height)}"
        )
    if rgb_std < _PREPARED_PNG_MIN_RGB_STD - 1e-9:
        return False, f"flat_image:std={rgb_std:.3f}"
    if (
        int(expected_width) * int(expected_height) >= 1920 * 1080
        and size_bytes < _PREPARED_PNG_1080P_MIN_BYTES
        and rgb_std < 12.0
    ):
        return False, (
            f"degraded_png:size={size_bytes}"
            f"<{_PREPARED_PNG_1080P_MIN_BYTES}"
        )
    return True, "ok"


def _require_valid_prepared_png(
    path: Path,
    *,
    expected_width: int,
    expected_height: int,
) -> None:
    ok, reason = _validate_prepared_png(
        path,
        expected_width=expected_width,
        expected_height=expected_height,
    )
    if not ok:
        raise ValueError(f"broll_image_placeholder_rejected:{reason}")


_IMAGE_QUALITY_CACHE: dict[tuple[str, int, int], bool] = {}
_IMAGE_QUALITY_CACHE_LOCK = threading.Lock()


def _image_source_is_valid(path: Path) -> bool:
    source = Path(path)
    try:
        stat = source.stat()
        key = (
            str(source.expanduser().resolve()),
            int(stat.st_mtime_ns),
            int(stat.st_size),
        )
    except OSError:
        key = None
    if key is not None:
        with _IMAGE_QUALITY_CACHE_LOCK:
            cached = _IMAGE_QUALITY_CACHE.get(key)
        if cached is not None:
            return cached
    try:
        width, height, rgb_std, _size_bytes = _prepared_png_stats(source)
        valid = (
            width > 0
            and height > 0
            and rgb_std >= _PREPARED_PNG_MIN_RGB_STD - 1e-9
        )
    except (UnidentifiedImageError, OSError, ValueError):
        valid = False
    if key is not None:
        with _IMAGE_QUALITY_CACHE_LOCK:
            _IMAGE_QUALITY_CACHE[key] = valid
    return valid


def _normalize_image_placement_motion(
    placement: BrollPlacement,
) -> BrollPlacement:
    if placement.kind != "image" or placement.motion != "static":
        return placement
    seed = hashlib.sha256(
        (
            f"{placement.asset_id}|{placement.candidate_id}|"
            f"{placement.local_path}|{float(placement.start_sec):.3f}"
        ).encode()
    ).hexdigest()
    index = int(seed[:8], 16) % len(_IMAGE_KEN_BURNS_MOTIONS)
    return placement.model_copy(
        update={"motion": _IMAGE_KEN_BURNS_MOTIONS[index]}
    )  # type: ignore[arg-type]


def _apply_sequence_diversity(
    placements: Sequence[BrollPlacement],
) -> list[BrollPlacement]:
    """Vary auto motion/transition so adjacent items never repeat."""
    if not placements:
        return []
    updated = list(placements)
    order = sorted(
        range(len(updated)),
        key=lambda index: (float(updated[index].start_sec), index),
    )
    previous_motion: str | None = None
    previous_transition: str | None = None
    previous_transition_in: str | None = None
    previous_transition_out: str | None = None
    for position, index in enumerate(order):
        placement = updated[index]
        fields = placement.model_fields_set
        explicit_motion = str(placement.motion or "").strip()
        motion_fixed = (
            "motion" in fields
            and explicit_motion not in {"", "auto"}
        )
        if motion_fixed:
            motion = placement.motion
        else:
            motion = next_ken_burns_motion(
                previous_motion,
                fallback_index=position,
            )
        explicit_transition = str(placement.transition or "").strip().lower()
        transition_fixed = (
            "transition" in fields
            and explicit_transition not in {"", "auto"}
        )
        if transition_fixed:
            transition = placement.transition
        else:
            transition = next_broll_transition(previous_transition)
        transition_in_fixed = (
            "transition_in" in fields
            and str(placement.transition_in or "").strip() != ""
        )
        transition_in = (
            placement.transition_in
            if transition_in_fixed
            else next_broll_transition(previous_transition_in)
        )
        transition_out_fixed = (
            "transition_out" in fields
            and str(placement.transition_out or "").strip() != ""
        )
        transition_out = (
            placement.transition_out
            if transition_out_fixed
            else next_broll_transition(previous_transition_out)
        )
        updates: dict[str, object] = {}
        if motion != placement.motion:
            updates["motion"] = motion
        if transition != placement.transition:
            updates["transition"] = transition
        if transition_in != placement.transition_in:
            updates["transition_in"] = transition_in
        if transition_out != placement.transition_out:
            updates["transition_out"] = transition_out
        if updates:
            placement = placement.model_copy(update=updates)
            updated[index] = placement
        previous_motion = str(motion)
        previous_transition = str(transition)
        previous_transition_in = str(transition_in)
        previous_transition_out = str(transition_out)
    return updated


def _build_image_motion_keyframes(
    motion: str,
    *,
    canvas_width: int,
    canvas_height: int,
    duration_frames: int,
    zoom_factor: float,
    fps: int,
) -> list[dict[str, Any]]:
    effective_motion = "zoom_in" if motion == "static" else motion
    return build_ken_burns_keyframes(
        effective_motion,  # type: ignore[arg-type]
        canvas_width=canvas_width,
        canvas_height=canvas_height,
        duration_frames=duration_frames,
        zoom_factor=zoom_factor,
        fps=fps,
    )


def _prepare_cover_image(
    source: Path,
    dest: Path,
    profile: KdenliveProfile,
    *,
    shared_cache_dir: str | Path | None = None,
) -> Path:
    cache_path = _prepared_broll_cache_path(
        source,
        operation="cover_image",
        profile=profile,
        fit_mode="cover",
        suffix=".png",
        shared_cache_dir=shared_cache_dir,
    )
    target_size = (
        int(profile.width),
        int(profile.height),
    )

    def _build(target: Path) -> Path:
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_name(
            f"{target.stem}.tmp.{uuid4().hex}.png"
        )
        try:
            with Image.open(source) as image:
                image.load()
                fitted = ImageOps.fit(
                    ImageOps.exif_transpose(image).convert("RGB"),
                    target_size,
                    method=Image.LANCZOS,
                )
                fitted.save(temporary, format="PNG")
            _require_valid_prepared_png(
                temporary,
                expected_width=target_size[0],
                expected_height=target_size[1],
            )
            temporary.replace(target)
        except (UnidentifiedImageError, OSError) as exc:
            raise ValueError("invalid_image_asset") from exc
        finally:
            temporary.unlink(missing_ok=True)
        return target.resolve()

    return _prepare_cached_broll_artifact(
        cache_path,
        dest,
        suffix=".png",
        build_fn=_build,
    )


_IMAGE_SIZE_CACHE: dict[tuple[str, int, int], tuple[int, int]] = {}
_IMAGE_SIZE_CACHE_LOCK = threading.Lock()


def _prepared_image_dimensions(
    profile: KdenliveProfile,
) -> tuple[int, int]:
    return (
        int(profile.width),
        int(profile.height),
    )


def _image_size(path: Path) -> tuple[int, int]:
    source = Path(path)
    try:
        stat = source.stat()
        cache_key = (
            str(source.expanduser().resolve()),
            int(stat.st_mtime_ns),
            int(stat.st_size),
        )
    except OSError:
        cache_key = None
    if cache_key is not None:
        with _IMAGE_SIZE_CACHE_LOCK:
            cached = _IMAGE_SIZE_CACHE.get(cache_key)
        if cached is not None:
            return cached
    try:
        with Image.open(source) as image:
            image.load()
            dimensions = (int(image.size[0]), int(image.size[1]))
    except (UnidentifiedImageError, OSError) as exc:
        raise ValueError("invalid_image_asset") from exc
    if cache_key is not None:
        with _IMAGE_SIZE_CACHE_LOCK:
            _IMAGE_SIZE_CACHE[cache_key] = dimensions
    return dimensions


def _save_png_atomic(image: Image.Image, dest: Path) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    temporary = dest.with_name(f"{dest.stem}.tmp.{uuid4().hex}.png")
    try:
        image.save(temporary, format="PNG")
        temporary.replace(dest)
    finally:
        temporary.unlink(missing_ok=True)
    return dest.resolve()


def _prepare_blur_bg_image(
    source: Path,
    dest: Path,
    profile: KdenliveProfile,
    *,
    shared_cache_dir: str | Path | None = None,
) -> Path:
    cache_path = _prepared_broll_cache_path(
        source,
        operation="blur_bg_image",
        profile=profile,
        fit_mode="blur_bg",
        suffix=".png",
        shared_cache_dir=shared_cache_dir,
    )

    def _build(target: Path) -> Path:
        target.parent.mkdir(parents=True, exist_ok=True)
        target_size = _prepared_image_dimensions(profile)
        with Image.open(source) as image:
            rgb = ImageOps.exif_transpose(image).convert("RGB")
            background = ImageOps.fit(
                rgb,
                target_size,
                method=Image.LANCZOS,
            )
            background = background.filter(
                ImageFilter.GaussianBlur(24)
            )
            background = ImageEnhance.Brightness(background).enhance(
                0.65
            )
            foreground = ImageOps.contain(
                rgb,
                target_size,
                method=Image.LANCZOS,
            )
            canvas = background.convert("RGBA")
            offset = (
                (target_size[0] - foreground.width) // 2,
                (target_size[1] - foreground.height) // 2,
            )
            canvas.paste(foreground, offset)
        saved = _save_png_atomic(canvas.convert("RGB"), target)
        _require_valid_prepared_png(
            saved,
            expected_width=target_size[0],
            expected_height=target_size[1],
        )
        return saved

    return _prepare_cached_broll_artifact(
        cache_path,
        dest,
        suffix=".png",
        build_fn=_build,
    )


def _prepare_contain_rgba(
    source: Path,
    dest: Path,
    profile: KdenliveProfile,
    *,
    shared_cache_dir: str | Path | None = None,
) -> Path:
    cache_path = _prepared_broll_cache_path(
        source,
        operation="contain_rgba",
        profile=profile,
        fit_mode="custom_bg",
        suffix=".png",
        shared_cache_dir=shared_cache_dir,
    )

    def _build(target: Path) -> Path:
        target.parent.mkdir(parents=True, exist_ok=True)
        target_size = _prepared_image_dimensions(profile)
        with Image.open(source) as image:
            rgba = ImageOps.exif_transpose(image).convert("RGBA")
            foreground = ImageOps.contain(
                rgba,
                target_size,
                method=Image.LANCZOS,
            )
            canvas = Image.new("RGBA", target_size, (0, 0, 0, 0))
            offset = (
                (target_size[0] - foreground.width) // 2,
                (target_size[1] - foreground.height) // 2,
            )
            canvas.paste(foreground, offset, foreground)
        saved = _save_png_atomic(canvas, target)
        _require_valid_prepared_png(
            saved,
            expected_width=target_size[0],
            expected_height=target_size[1],
        )
        return saved

    return _prepare_cached_broll_artifact(
        cache_path,
        dest,
        suffix=".png",
        build_fn=_build,
    )


def _prepare_video_clip(
    source: Path,
    dest: Path,
    *,
    source_in_sec: float,
    duration_sec: float,
    probe: Any,
    profile: KdenliveProfile,
    shared_cache_dir: str | Path | None = None,
) -> Path:
    """Cut one placement window, normalized to the exact canvas frame.

    The prepared ``.mkv`` already carries the cover crop (scale +
    center crop to canvas size), so envelope clips must never add a
    second ``avfilter.crop`` on top of it. The output duration is
    the exact slot duration (looped when the source window is short).
    """
    cache_path = _prepared_broll_cache_path(
        source,
        operation="video_clip",
        profile=profile,
        fit_mode="cover",
        suffix=".mkv",
        source_in_sec=source_in_sec,
        duration_sec=duration_sec,
        shared_cache_dir=shared_cache_dir,
    )
    width = int(profile.width)
    height = int(profile.height)
    fps_value = max(
        1, int(round(profile.fps_num / max(1, profile.fps_den)))
    )
    graph = (
        f"scale={width}:{height}:force_original_aspect_ratio=increase,"
        f"crop={width}:{height},setsar=1,fps={fps_value},format=yuv420p"
    )
    available_sec = float(probe.duration_sec) - float(source_in_sec)
    prepare_sec = float(duration_sec) + 0.12

    def _build(target: Path) -> Path:
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_name(
            f"{target.stem}.tmp.{uuid4().hex}{target.suffix}"
        )
        def _build_args(encoder_args: list[str]) -> list[str]:
            args: list[str] = [find_ffmpeg(), "-y"]
            if available_sec < float(duration_sec) + 0.15:
                args += ["-stream_loop", "-1"]
            args += [
                "-ss",
                f"{max(0.0, float(source_in_sec)):.6f}",
                "-i",
                str(source),
                "-vf",
                graph,
                "-an",
                "-t",
                f"{prepare_sec:.6f}",
                *encoder_args,
                "-metadata:s:v:0",
                "rotate=0",
                str(temporary),
            ]
            return args

        try:
            _run_preview_video_encode(
                _build_args,
                stage="broll_prepare_video_clip",
            )
            temporary.replace(target)
        finally:
            temporary.unlink(missing_ok=True)
        return target.resolve()

    return _prepare_cached_broll_artifact(
        cache_path,
        dest,
        suffix=".mkv",
        build_fn=_build,
    )


def _prepare_blur_bg_video(
    source: Path,
    dest: Path,
    *,
    source_in_sec: float,
    duration_sec: float,
    profile: KdenliveProfile,
    probe: Any,
    shared_cache_dir: str | Path | None = None,
) -> Path:
    cache_path = _prepared_broll_cache_path(
        source,
        operation="blur_bg_video",
        profile=profile,
        fit_mode="blur_bg",
        suffix=".mkv",
        source_in_sec=source_in_sec,
        duration_sec=duration_sec,
        shared_cache_dir=shared_cache_dir,
    )
    width = int(profile.width)
    height = int(profile.height)
    graph = (
        "[0:v]split=2[a][b];"
        f"[a]scale={width}:{height}:force_original_aspect_ratio=increase,"
        f"crop={width}:{height},setsar=1,gblur=sigma=20,"
        "eq=brightness=-0.3[bg];"
        f"[b]scale={width}:{height}:force_original_aspect_ratio=decrease,"
        "setsar=1[fg];"
        "[bg][fg]overlay=(W-w)/2:(H-h)/2,setsar=1,format=yuv420p[v]"
    )

    def _build(target: Path) -> Path:
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_name(
            f"{target.stem}.tmp.{uuid4().hex}{target.suffix}"
        )
        def _build_args(encoder_args: list[str]) -> list[str]:
            args: list[str] = [find_ffmpeg(), "-y"]
            if float(probe.duration_sec) < source_in_sec + duration_sec:
                args += ["-stream_loop", "-1"]
            args += [
                "-ss",
                f"{max(0.0, float(source_in_sec)):.6f}",
                "-t",
                f"{float(duration_sec):.6f}",
                "-i",
                str(source),
                "-filter_complex",
                graph,
                "-map",
                "[v]",
                "-an",
                *encoder_args,
                "-metadata:s:v:0",
                "rotate=0",
                str(temporary),
            ]
            return args

        try:
            _run_preview_video_encode(
                _build_args,
                stage="broll_prepare_blur_bg_video",
            )
            temporary.replace(target)
        finally:
            temporary.unlink(missing_ok=True)
        return target.resolve()

    return _prepare_cached_broll_artifact(
        cache_path,
        dest,
        suffix=".mkv",
        build_fn=_build,
    )


def _prepare_custom_fg_video(
    source: Path,
    dest: Path,
    *,
    source_in_sec: float,
    duration_sec: float,
    profile: KdenliveProfile,
    probe: Any,
    shared_cache_dir: str | Path | None = None,
) -> Path:
    cache_path = _prepared_broll_cache_path(
        source,
        operation="custom_fg_video",
        profile=profile,
        fit_mode="custom_bg",
        suffix=".webm",
        source_in_sec=source_in_sec,
        duration_sec=duration_sec,
        shared_cache_dir=shared_cache_dir,
    )
    width = int(profile.width)
    height = int(profile.height)
    fps_value = max(
        1, int(round(profile.fps_num / max(1, profile.fps_den)))
    )
    graph = (
        "[0:v]format=yuva420p,geq=r='0':g='0':b='0':a='0'[bg];"
        f"[1:v]scale={width}:{height}:force_original_aspect_ratio=decrease,"
        "setsar=1,format=yuva420p,setpts=PTS-STARTPTS[fg];"
        "[bg][fg]overlay=(W-w)/2:(H-h)/2,setsar=1,format=yuva420p[v]"
    )

    def _build(target: Path) -> Path:
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_name(
            f"{target.stem}.tmp.{uuid4().hex}{target.suffix}"
        )
        args: list[str] = [
            find_ffmpeg(),
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"color=c=black@0.0:s={width}x{height}:"
            f"d={float(duration_sec):.6f}:r={fps_value}",
        ]
        if float(probe.duration_sec) < source_in_sec + duration_sec:
            args += ["-stream_loop", "-1"]
        args += [
            "-ss",
            f"{max(0.0, float(source_in_sec)):.6f}",
            "-t",
            f"{float(duration_sec):.6f}",
            "-i",
            str(source),
            "-filter_complex",
            graph,
            "-map",
            "[v]",
            "-an",
            "-c:v",
            "libvpx-vp9",
            "-pix_fmt",
            "yuva420p",
            "-auto-alt-ref",
            "0",
            "-b:v",
            "0",
            "-crf",
            "30",
            str(temporary),
        ]
        try:
            run_ffmpeg_safe(
                args,
                timeout=360.0,
                stage="broll_prepare_custom_fg_video",
            )
            temporary.replace(target)
        finally:
            temporary.unlink(missing_ok=True)
        return target.resolve()

    return _prepare_cached_broll_artifact(
        cache_path,
        dest,
        suffix=".webm",
        build_fn=_build,
    )


def _background_asset_entry(
    placement: BrollPlacement,
    bg_prepared: Path,
    profile: KdenliveProfile,
    *,
    asset_id: str,
    duration_frames: int,
) -> AssetEntry:
    width, height = _prepared_image_dimensions(profile)
    return AssetEntry(
        asset_id=asset_id,
        stage="broll",
        kind="image",
        path=str(bg_prepared),
        start_sec=placement.start_sec,
        end_sec=placement.end_sec,
        duration_sec=placement.end_sec - placement.start_sec,
        z_hint=max(0, placement.z_hint - 1),
        screen_zone="fullscreen",
        provider=placement.provider,
        creator=placement.creator,
        license=placement.license,
        license_version=placement.license_version,
        source_url="",
        approved=placement.approved,
        meta={
            "motion": placement.motion,
            "fit_mode": "custom_bg",
            "candidate_id": str(placement.candidate_id or ""),
            "anchor_word": str(placement.anchor_word or ""),
            "anchor_word_sec": (
                float(placement.anchor_word_sec) if placement.anchor_word_sec is not None else None
            ),
            "anchor_lead_sec": round(
                max(
                    0.0,
                    min(
                        MAX_ANCHOR_LEAD_SEC,
                        float(placement.anchor_lead_sec),
                    ),
                ),
                3,
            ),
            "width": width,
            "height": height,
            "asset_duration_frames": duration_frames,
            "transform_keyframes": [
                {
                    "frame_offset": 0,
                    "x": 0,
                    "y": 0,
                    "width": profile.width,
                    "height": profile.height,
                    "opacity": 1.0,
                    "rotation": 0.0,
                }
            ],
        },
    )


def _probe_cached(
    path: Path,
    cache: dict[str, Any] | None,
    lock: threading.Lock | None,
) -> Any:
    """``probe_media`` memoized by resolved path for one apply call."""
    if cache is None:
        return probe_media(path)
    key = str(Path(path).resolve())
    if lock is not None:
        with lock:
            hit = cache.get(key)
    else:
        hit = cache.get(key)
    if hit is not None:
        return hit
    probed = probe_media(path)
    if lock is not None:
        with lock:
            cache[key] = probed
    else:
        cache[key] = probed
    return probed


def _asset_from_placement(
    placement: BrollPlacement,
    local: Path,
    profile: KdenliveProfile,
    *,
    asset_id: str,
    prepared_dir: Path,
    fit_mode: str,
    background_path: Path | None = None,
    probe_cache: dict[str, Any] | None = None,
    probe_lock: threading.Lock | None = None,
    prepared_registry: dict[PreparedAssetKey, Path] | None = None,
    prepared_pending: dict[PreparedAssetKey, threading.Event] | None = None,
    prepared_lock: threading.Lock | None = None,
    shared_cache_dir: str | Path | None = None,
) -> tuple[AssetEntry, AssetEntry | None]:
    duration_frames = max(
        1,
        _frame_at(
            placement.end_sec,
            profile.fps_num,
            profile.fps_den,
        )
        - _frame_at(
            placement.start_sec,
            profile.fps_num,
            profile.fps_den,
        ),
    )
    transition_in = str(placement.transition_in or "").strip()
    transition_out = str(placement.transition_out or "").strip()
    fade_in_frames = (
        0
        if placement.motion in ("slide_in_right", "slide_in_bottom")
        or transition_in in {"cut", "slide_right", "slide_up"}
        else _frame_at(
            placement.fade_in_sec,
            profile.fps_num,
            profile.fps_den,
        )
    )
    fade_out_frames = (
        0
        if transition_out in {"cut", "slide_right", "slide_up"}
        else _frame_at(
            placement.fade_out_sec,
            profile.fps_num,
            profile.fps_den,
        )
    )
    meta: dict[str, object] = {
        "title": str(placement.title or ""),
        "motion": placement.motion,
        "fit_mode": str(fit_mode),
        "candidate_id": str(placement.candidate_id or ""),
        "anchor_word": str(placement.anchor_word or ""),
        "anchor_word_sec": (
            float(placement.anchor_word_sec) if placement.anchor_word_sec is not None else None
        ),
        "anchor_lead_sec": round(
            max(
                0.0,
                min(
                    MAX_ANCHOR_LEAD_SEC,
                    float(placement.anchor_lead_sec),
                ),
            ),
            3,
        ),
        "video_fade_in_frames": fade_in_frames,
        "video_fade_out_frames": fade_out_frames,
        "transition": placement.transition,
        "transition_in": transition_in or "cut",
        "transition_out": transition_out or "cut",
        "query": placement.query,
        "provider": placement.provider,
        "pip_narrator": bool(placement.pip_narrator),
        "pip_corner": str(placement.pip_corner),
        "pip_source_path": str(placement.pip_source_path or ""),
        "pip_face_box": (
            [float(value) for value in placement.pip_face_box]
            if placement.pip_face_box is not None
            else None
        ),
        "vault_asset_id": int(placement.vault_asset_id),
        "peak_frame_ms": max(0, int(placement.peak_frame_ms)),
        "has_alpha": bool(placement.has_alpha),
        "tags": [str(tag) for tag in placement.tags],
        "use_vault_broll": bool(placement.use_vault_broll),
    }
    if placement.anchor_phrase:
        meta["anchor_phrase"] = placement.anchor_phrase
        meta["anchor_resolved_sec"] = round(
            float(placement.anchor_word_sec or placement.start_sec),
            6,
        )
    bg_entry: AssetEntry | None = None
    if placement.kind == "image":
        if fit_mode == "blur_bg":
            prepared = _prepare_deduplicated_asset(
                _prepared_asset_cache_key(
                    local,
                    source_in_sec=0.0,
                    duration_sec=0.0,
                    fit_mode="blur_bg_image",
                    profile=profile,
                ),
                registry=prepared_registry,
                pending=prepared_pending,
                lock=prepared_lock,
                prepare_fn=lambda: _prepare_blur_bg_image(
                    local,
                    prepared_dir / f"{asset_id}.png",
                    profile,
                    shared_cache_dir=shared_cache_dir,
                ),
            )
        elif fit_mode == "custom_bg":
            if background_path is None or not background_path.is_file():
                raise FileNotFoundError("broll_background_missing")
            bg_prepared = _prepare_deduplicated_asset(
                _prepared_asset_cache_key(
                    background_path,
                    source_in_sec=0.0,
                    duration_sec=0.0,
                    fit_mode="background_cover",
                    profile=profile,
                ),
                registry=prepared_registry,
                pending=prepared_pending,
                lock=prepared_lock,
                prepare_fn=lambda: _prepare_cover_image(
                    background_path,
                    prepared_dir / f"{asset_id}_bg.png",
                    profile,
                    shared_cache_dir=shared_cache_dir,
                ),
            )
            bg_entry = _background_asset_entry(
                placement,
                bg_prepared,
                profile,
                asset_id=f"{asset_id}_bg"[:64],
                duration_frames=duration_frames,
            )
            prepared = _prepare_deduplicated_asset(
                _prepared_asset_cache_key(
                    local,
                    source_in_sec=0.0,
                    duration_sec=0.0,
                    fit_mode="contain_rgba",
                    profile=profile,
                ),
                registry=prepared_registry,
                pending=prepared_pending,
                lock=prepared_lock,
                prepare_fn=lambda: _prepare_contain_rgba(
                    local,
                    prepared_dir / f"{asset_id}.png",
                    profile,
                    shared_cache_dir=shared_cache_dir,
                ),
            )
        else:
            prepared = _prepare_deduplicated_asset(
                _prepared_asset_cache_key(
                    local,
                    source_in_sec=0.0,
                    duration_sec=0.0,
                    fit_mode="cover_image",
                    profile=profile,
                ),
                registry=prepared_registry,
                pending=prepared_pending,
                lock=prepared_lock,
                prepare_fn=lambda: _prepare_cover_image(
                    local,
                    prepared_dir / f"{asset_id}.png",
                    profile,
                    shared_cache_dir=shared_cache_dir,
                ),
            )
        width, height = _prepared_image_dimensions(profile)
        meta.update(
            {
                "width": width,
                "height": height,
                "asset_duration_frames": duration_frames,
            }
        )
        meta["transform_keyframes"] = _build_image_motion_keyframes(
            placement.motion,
            canvas_width=profile.width,
            canvas_height=profile.height,
            duration_frames=duration_frames,
            zoom_factor=placement.zoom_factor,
            fps=max(
                1,
                int(round(profile.fps_num / max(1, profile.fps_den))),
            ),
        )
        asset_path = prepared
        kind: Literal["image", "video"] = "image"
    else:
        probe = _probe_cached(local, probe_cache, probe_lock)
        if not probe.has_video:
            raise ValueError("invalid_broll_video")
        if probe.duration_sec < 0.2:
            raise ValueError("broll_video_too_short")
        if probe.duration_sec > 180.0:
            raise ValueError("broll_video_too_long")
        clip_seconds = placement.end_sec - placement.start_sec
        source_in_sec = min(
            placement.source_in_sec,
            max(0.0, float(probe.duration_sec) - clip_seconds),
        )
        if fit_mode == "custom_bg":
            if background_path is None or not background_path.is_file():
                raise FileNotFoundError("broll_background_missing")
            bg_prepared = _prepare_deduplicated_asset(
                _prepared_asset_cache_key(
                    background_path,
                    source_in_sec=0.0,
                    duration_sec=0.0,
                    fit_mode="background_cover",
                    profile=profile,
                ),
                registry=prepared_registry,
                pending=prepared_pending,
                lock=prepared_lock,
                prepare_fn=lambda: _prepare_cover_image(
                    background_path,
                    prepared_dir / f"{asset_id}_bg.png",
                    profile,
                    shared_cache_dir=shared_cache_dir,
                ),
            )
            bg_entry = _background_asset_entry(
                placement,
                bg_prepared,
                profile,
                asset_id=f"{asset_id}_bg"[:64],
                duration_frames=duration_frames,
            )
            prepared = _prepare_deduplicated_asset(
                _prepared_asset_cache_key(
                    local,
                    source_in_sec=source_in_sec,
                    duration_sec=clip_seconds,
                    fit_mode="custom_bg",
                    profile=profile,
                    background_path=background_path,
                ),
                registry=prepared_registry,
                pending=prepared_pending,
                lock=prepared_lock,
                prepare_fn=lambda: _prepare_custom_fg_video(
                    local,
                    prepared_dir / f"{asset_id}.webm",
                    source_in_sec=source_in_sec,
                    duration_sec=clip_seconds,
                    profile=profile,
                    probe=probe,
                    shared_cache_dir=shared_cache_dir,
                ),
            )
        elif fit_mode == "blur_bg":
            prepared = _prepare_deduplicated_asset(
                _prepared_asset_cache_key(
                    local,
                    source_in_sec=source_in_sec,
                    duration_sec=clip_seconds,
                    fit_mode="blur_bg",
                    profile=profile,
                ),
                registry=prepared_registry,
                pending=prepared_pending,
                lock=prepared_lock,
                prepare_fn=lambda: _prepare_blur_bg_video(
                    local,
                    prepared_dir / f"{asset_id}.mkv",
                    source_in_sec=source_in_sec,
                    duration_sec=clip_seconds,
                    profile=profile,
                    probe=probe,
                    shared_cache_dir=shared_cache_dir,
                ),
            )
        else:
            prepared = _prepare_deduplicated_asset(
                _prepared_asset_cache_key(
                    local,
                    source_in_sec=source_in_sec,
                    duration_sec=clip_seconds,
                    fit_mode="cover",
                    profile=profile,
                ),
                registry=prepared_registry,
                pending=prepared_pending,
                lock=prepared_lock,
                prepare_fn=lambda: _prepare_video_clip(
                    local,
                    prepared_dir / f"{asset_id}.mkv",
                    source_in_sec=source_in_sec,
                    duration_sec=clip_seconds,
                    probe=probe,
                    profile=profile,
                    shared_cache_dir=shared_cache_dir,
                ),
            )
        prepared_probe = _probe_cached(prepared, probe_cache, probe_lock)
        meta.update(
            {
                "source_in_frame": 0,
                "asset_duration_frames": duration_frames,
                "width": prepared_probe.width,
                "height": prepared_probe.height,
                "fps_num": prepared_probe.fps_num or profile.fps_num,
                "fps_den": prepared_probe.fps_den or profile.fps_den,
                "video_index": max(0, prepared_probe.video_stream_index),
                "audio_index": (
                    max(0, prepared_probe.audio_stream_index) if prepared_probe.has_audio else -1
                ),
                "file_size": prepared_probe.file_size,
                "bit_rate": prepared_probe.bit_rate,
            }
        )
        if placement.motion != "static":
            meta["transform_keyframes"] = build_ken_burns_keyframes(
                placement.motion,
                canvas_width=profile.width,
                canvas_height=profile.height,
                duration_frames=duration_frames,
                zoom_factor=placement.zoom_factor,
                fps=max(
                    1,
                    int(round(profile.fps_num / max(1, profile.fps_den))),
                ),
            )
        elif placement.pip_narrator:
            meta["transform_keyframes"] = [
                {
                    "frame_offset": 0,
                    "x": 0,
                    "y": 0,
                    "width": profile.width,
                    "height": profile.height,
                    "opacity": 1.0,
                    "rotation": 0.0,
                }
            ]
        asset_path = prepared
        kind = "video"
    duration_ms = max(
        0,
        int(round((placement.end_sec - placement.start_sec) * 1000.0)),
    )
    timing = AssetTimingMeta(
        duration_ms=duration_ms,
        peak_frame_ms=max(0, int(placement.peak_frame_ms)),
        aspect=_aspect_preset_for_profile(profile),
        has_alpha=bool(placement.has_alpha),
        content_hash=_sha256_file(Path(asset_path)),
    )
    meta["timing"] = timing.model_dump(mode="json")
    meta["asset_timing"] = meta["timing"]
    meta["peak_frame_ms"] = timing.peak_frame_ms
    entry = AssetEntry(
        asset_id=asset_id,
        stage="broll",
        kind=kind,
        path=str(asset_path),
        start_sec=placement.start_sec,
        end_sec=placement.end_sec,
        duration_sec=placement.end_sec - placement.start_sec,
        z_hint=placement.z_hint,
        provider=placement.provider,
        creator=placement.creator,
        license=placement.license,
        license_version=placement.license_version,
        source_url=_clean_source_url(placement.source_url),
        approved=placement.approved,
        screen_zone="fullscreen",
        meta=meta,
    )
    return entry, bg_entry


def _prepare_single_placement(
    index: int,
    placement: BrollPlacement,
    local: Path,
    *,
    asset_id: str,
    profile: KdenliveProfile,
    prepared_dir: Path,
    default_fit_mode: str,
    background_image_path: str,
    output: Path,
    cancel_event: threading.Event,
    progress: TaskProgress,
    probe_cache: dict[str, Any] | None = None,
    probe_lock: threading.Lock | None = None,
    prepared_registry: dict[PreparedAssetKey, Path] | None = None,
    prepared_pending: dict[PreparedAssetKey, threading.Event] | None = None,
    prepared_lock: threading.Lock | None = None,
    shared_cache_dir: str | Path | None = None,
) -> tuple[AssetEntry, AssetEntry | None, str | None]:
    """Prepare one placement in isolation (safe for worker threads).

    Returns ``(entry, bg_entry, upscaled_warning)``; the caller
    consolidates results by original index so assets, review items
    and warnings keep the exact sequential order.
    """
    if cancel_event.is_set():
        raise RuntimeError("broll_prepare_cancelled")
    warning: str | None = None
    if placement.kind == "image":
        source_width, source_height = _image_size(local)
        if source_width < min(profile.width, 1200):
            warning = (
                f"broll_image_upscaled: {local.name} "
                f"{source_width}x{source_height} -> canvas "
                f"{profile.width}x{profile.height}"
            )
    fit_mode = _resolve_fit_mode(
        placement,
        default_fit_mode,
        local,
        profile,
        probe_cache=probe_cache,
        probe_lock=probe_lock,
    )
    if (
        placement.kind == "video"
        and fit_mode == "cover"
        and profile.width > profile.height
    ):
        try:
            probed = _probe_cached(local, probe_cache, probe_lock)
            source_width = int(
                getattr(probed, "display_width", 0) or probed.width
            )
            source_height = int(
                getattr(probed, "display_height", 0) or probed.height
            )
        except (CoreMediaError, OSError, ValueError):
            source_width = 0
            source_height = 0
        if (
            source_width > 0
            and source_height > source_width * 1.15
        ):
            raise ValueError(
                "broll_portrait_video_cover_rejected:"
                f"{placement.asset_id or placement.candidate_id or local.name}"
            )
    bg_path = (
        _resolve_background_path(
            placement,
            background_image_path,
            output,
        )
        if fit_mode == "custom_bg"
        else None
    )
    entry, bg_entry = _asset_from_placement(
        placement,
        local,
        profile,
        asset_id=asset_id,
        prepared_dir=prepared_dir,
        fit_mode=fit_mode,
        background_path=bg_path,
        probe_cache=probe_cache,
        probe_lock=probe_lock,
        prepared_registry=prepared_registry,
        prepared_pending=prepared_pending,
        prepared_lock=prepared_lock,
        shared_cache_dir=shared_cache_dir,
    )
    progress.update(
        index + 1,
        f"{placement.kind}: {placement.asset_id}",
    )
    return entry, bg_entry, warning


def source_broll_paths_from_job_state(
    job_state: JobState | Mapping[str, Any] | str | Path,
) -> list[Path]:
    """Extract resolved ``role="b_roll_source"`` paths from ``JobState.inputs``."""
    if isinstance(job_state, JobState):
        job = job_state
    elif isinstance(job_state, Mapping):
        job = JobState.model_validate(dict(job_state))
    else:
        path = Path(job_state).expanduser()
        if not path.is_file():
            return []
        try:
            job = read_json_model(path, JobState)
        except Exception:  # noqa: BLE001 - unreadable job state has no sources
            return []
    base = Path(job.project_dir).expanduser() if job.project_dir else Path.cwd()
    result: list[Path] = []
    for item in job.inputs:
        if item.role != "b_roll_source":
            continue
        candidate = Path(item.path).expanduser()
        if not candidate.is_absolute():
            candidate = base / candidate
        resolved = candidate.resolve()
        if resolved not in result:
            result.append(resolved)
    return result


def _load_transcript_for_broll(
    job: JobState,
    job_path: Path,
    transcript_path: Path | None,
) -> EditedTranscript | None:
    if transcript_path is not None:
        return read_json_model(transcript_path, EditedTranscript)
    if not job.edited_transcript_path:
        return None
    resolved = _resolve_path(job_path.parent, job.edited_transcript_path)
    if not resolved.is_file():
        return None
    return read_json_model(resolved, EditedTranscript)


def _spoken_context_for(
    transcript: EditedTranscript | None,
    start_sec: float,
) -> str:
    if transcript is None:
        return ""
    for sentence in transcript.sentences:
        if sentence.edited_start_sec <= start_sec < sentence.edited_end_sec:
            return sentence.text.strip()
    return ""


def _merge_catalog_payload(
    merged: dict[str, dict[str, Any]],
    payload: Any,
) -> None:
    if isinstance(payload, dict):
        if isinstance(payload.get("candidates"), (dict, list)):
            _merge_catalog_payload(merged, payload.get("candidates"))
        if isinstance(payload.get("results"), list):
            _merge_catalog_payload(merged, payload.get("results"))
        if any(
            key in payload
            for key in ("local_path", "download_url", "kind")
        ) and (
            "candidate_id" in payload or "query" in payload
        ):
            candidate_id = str(payload.get("candidate_id") or "").strip()
            if candidate_id:
                merged[candidate_id] = dict(payload)
            return
        for key, value in payload.items():
            if isinstance(value, dict):
                entry = dict(value)
                candidate_id = str(
                    entry.get("candidate_id") or key
                ).strip()
                if candidate_id and any(
                    field in entry
                    for field in ("local_path", "download_url", "kind")
                ):
                    entry["candidate_id"] = candidate_id
                    merged[candidate_id] = entry
        return
    if isinstance(payload, list):
        for item in payload:
            if not isinstance(item, dict):
                continue
            if isinstance(item.get("candidates"), list):
                _merge_catalog_payload(merged, item)
                continue
            candidate_id = str(item.get("candidate_id") or "").strip()
            if candidate_id and any(
                field in item
                for field in ("local_path", "download_url", "kind")
            ):
                merged[candidate_id] = dict(item)


def _load_broll_catalogs(
    output_dir: Path,
    job_path: Path,
    shared_catalog_path: str | Path | None = None,
) -> dict[str, dict[str, Any]]:
    merged: dict[str, dict[str, Any]] = {}
    catalog_paths: list[Path] = []
    raw_shared = (
        str(shared_catalog_path).strip()
        if shared_catalog_path is not None
        else ""
    )
    if raw_shared:
        shared = Path(raw_shared).expanduser()
        if not shared.is_absolute():
            for base in (Path(output_dir), job_path.parent, Path.cwd()):
                candidate = base / shared
                if candidate.is_file():
                    shared = candidate
                    break
        catalog_paths.append(shared)
    for base in catalog_search_dirs([Path(output_dir), job_path.parent]):
        catalog_paths.append(base / "broll_catalog.json")
    for catalog_path in catalog_paths:
        if not catalog_path.is_file():
            continue
        try:
            payload = json.loads(
                catalog_path.read_text(encoding="utf-8-sig")
            )
        except (OSError, ValueError):
            continue
        _merge_catalog_payload(merged, payload)
    return merged


def _resolve_candidate(
    placement: BrollPlacement,
    catalog: dict[str, dict[str, Any]],
) -> BrollPlacement:
    """Merge catalog credits onto a placement (catalog wins).

    With a ``candidate_id`` present, non-empty catalog fields
    (creator/license/version/source_url/provider) replace stale or
    placeholder placement values so prepared assets never carry
    ``unknown`` credits for catalogued media. Unknown ids fail
    closed unless an explicit ``local_path`` is also given.
    """
    if not placement.candidate_id:
        return placement
    entry = catalog.get(placement.candidate_id)
    if entry is None:
        if placement.local_path:
            return placement
        raise ValueError("broll_candidate_not_found")

    def _pick(field: str, current: str) -> str:
        value = entry.get(field)
        return str(value) if value not in (None, "") else current

    updates: dict[str, Any] = {
        "local_path": _pick("local_path", placement.local_path),
        "creator": _pick("creator", placement.creator),
        "license": _pick("license", placement.license),
        "license_version": _pick("license_version", placement.license_version),
        "source_url": _pick("source_url", placement.source_url),
        "provider": _pick("provider", placement.provider),
        "query": placement.query or str(entry.get("query") or ""),
        "title": placement.title or str(entry.get("title") or ""),
    }
    try:
        catalog_asset_id = int(entry.get("asset_id") or 0)
    except (TypeError, ValueError):
        catalog_asset_id = 0
    if placement.vault_asset_id <= 0 and catalog_asset_id > 0:
        updates["vault_asset_id"] = catalog_asset_id
    try:
        catalog_peak = int(entry.get("peak_frame_ms") or 0)
    except (TypeError, ValueError):
        catalog_peak = 0
    if placement.peak_frame_ms <= 0 and catalog_peak > 0:
        updates["peak_frame_ms"] = catalog_peak
    if "has_alpha" in entry:
        updates["has_alpha"] = bool(entry.get("has_alpha"))
    if isinstance(entry.get("tags"), list):
        updates["tags"] = [str(tag) for tag in entry["tags"]]
    if "use_vault_broll" in entry:
        updates["use_vault_broll"] = bool(entry.get("use_vault_broll"))
    return placement.model_copy(update=updates)


def _catalog_alternatives(
    placement: BrollPlacement,
    catalog: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    """Other catalog candidates from the same query/kind (max 4)."""
    if not placement.candidate_id:
        return []
    own = catalog.get(placement.candidate_id) or {}
    own_query = str(own.get("query") or "")
    if not own_query:
        return []
    alternatives: list[dict[str, Any]] = []
    for candidate_id, entry in catalog.items():
        if candidate_id == placement.candidate_id:
            continue
        if str(entry.get("query") or "") != own_query:
            continue
        if str(entry.get("kind") or "") != placement.kind:
            continue
        alternatives.append(
            {
                "candidate_id": candidate_id,
                "local_path": str(entry.get("local_path") or ""),
                "title": str(entry.get("title") or ""),
                "creator": str(entry.get("creator") or ""),
                "provider": str(entry.get("provider") or ""),
            }
        )
        if len(alternatives) >= 4:
            break
    return alternatives


def _promote_valid_image_placement(
    placement: BrollPlacement,
    local: Path,
    *,
    catalog: dict[str, dict[str, Any]],
    output: Path,
    used_candidate_ids: set[str],
    used_paths: set[str],
) -> tuple[BrollPlacement, Path, str | None]:
    if placement.kind != "image" or _image_source_is_valid(local):
        return placement, local, None
    bad_label = placement.candidate_id or local.name
    candidates: list[dict[str, Any]] = []
    seen_ids: set[str] = {str(placement.candidate_id or "")}
    for alt in placement.alternatives or []:
        if not isinstance(alt, dict):
            continue
        alt_id = str(alt.get("candidate_id") or "")
        if alt_id and alt_id in seen_ids:
            continue
        if alt_id:
            seen_ids.add(alt_id)
        candidates.append(dict(alt))
    own_entry = catalog.get(placement.candidate_id) or {}
    own_query = str(own_entry.get("query") or placement.query or "")
    for candidate_id, entry in catalog.items():
        if candidate_id in seen_ids or str(entry.get("kind") or "") != "image":
            continue
        queries = entry.get("queries")
        query_matches = (
            not own_query
            or str(entry.get("query") or "") == own_query
            or (
                isinstance(queries, list)
                and own_query in {str(item) for item in queries}
            )
        )
        if not query_matches:
            continue
        seen_ids.add(candidate_id)
        candidates.append(
            {
                "candidate_id": candidate_id,
                "local_path": str(entry.get("local_path") or ""),
                "title": str(entry.get("title") or ""),
                "creator": str(entry.get("creator") or ""),
                "provider": str(entry.get("provider") or ""),
            }
        )
    for alt in candidates:
        alt_id = str(alt.get("candidate_id") or "")
        entry = catalog.get(alt_id) or {}
        raw_local = str(alt.get("local_path") or entry.get("local_path") or "")
        if not raw_local:
            continue
        candidate_path = Path(raw_local).expanduser()
        if not candidate_path.is_absolute():
            candidate_path = output / candidate_path
        if not candidate_path.is_file():
            continue
        resolved_path = candidate_path.resolve()
        path_key = str(resolved_path)
        if resolved_path == local.resolve() or path_key in used_paths:
            continue
        if alt_id and alt_id in used_candidate_ids:
            continue
        if not _image_source_is_valid(resolved_path):
            continue
        updates: dict[str, Any] = {
            "local_path": str(resolved_path),
        }
        if alt_id:
            updates["candidate_id"] = alt_id
        for field in (
            "title",
            "creator",
            "provider",
            "license",
            "license_version",
            "source_url",
        ):
            value = alt.get(field)
            if value in (None, ""):
                value = entry.get(field)
            if value not in (None, ""):
                updates[field] = str(value)
        updated = placement.model_copy(update=updates)
        warning = (
            f"broll_image_placeholder_rejected:{bad_label}:"
            f"promoted:{alt_id or resolved_path.name}"
        )
        return updated, resolved_path, warning
    raise ValueError(f"broll_image_placeholder_rejected:{bad_label}")


def _apply_review_overrides(
    placements: list[BrollPlacement],
    overrides_path: Path,
) -> list[BrollPlacement]:
    try:
        payload = json.loads(Path(overrides_path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise ValueError("invalid_review_overrides") from exc
    items = payload.get("items") if isinstance(payload, dict) else payload
    if not isinstance(items, list) or not items:
        return placements
    by_asset = {placement.asset_id: placement for placement in placements}

    def slot_key(pair: tuple[int, object]) -> tuple[int, int]:
        position, item = pair
        raw_slot = item.get("slot_index") if isinstance(item, dict) else None
        slot = (
            raw_slot if isinstance(raw_slot, int) and not isinstance(raw_slot, bool) else position
        )
        return (slot, position)

    result: list[BrollPlacement] = []
    for _position, item in sorted(enumerate(items), key=slot_key):
        if not isinstance(item, dict):
            continue
        base_placement = by_asset.get(str(item.get("asset_id") or ""))
        if base_placement is None:
            raise ValueError("broll_candidate_not_found")
        update: dict[str, Any] = {}
        if item.get("start_sec") is not None:
            update["start_sec"] = float(item["start_sec"])  # type: ignore[arg-type]
        if item.get("end_sec") is not None:
            update["end_sec"] = float(item["end_sec"])  # type: ignore[arg-type]
        if isinstance(item.get("approved"), bool):
            update["approved"] = item["approved"]
        if item.get("motion"):
            update["motion"] = str(item["motion"])
        if item.get("candidate_id"):
            update["candidate_id"] = str(item["candidate_id"])
            update["local_path"] = ""
            update.update(
                {
                    "creator": "",
                    "license": "unknown",
                    "license_version": "",
                    "source_url": "",
                    "provider": "local",
                    "title": "",
                }
            )
        if item.get("local_path"):
            update["local_path"] = str(item["local_path"])
        result.append(base_placement.model_copy(update=update))
    return result or placements


def _resolve_fit_mode(
    placement: BrollPlacement,
    default_fit_mode: str,
    local: Path,
    profile: KdenliveProfile,
    probe_cache: dict[str, Any] | None = None,
    probe_lock: threading.Lock | None = None,
) -> str:
    mode = placement.fit_mode
    if mode == "auto" and default_fit_mode != "auto":
        mode = default_fit_mode
    if mode != "auto":
        return mode
    try:
        if placement.kind == "image":
            src_w, src_h = _image_size(local)
        else:
            probed = _probe_cached(local, probe_cache, probe_lock)
            src_w, src_h = int(probed.width), int(probed.height)
    except (CoreMediaError, OSError, ValueError):
        return "cover"
    if src_w <= 0 or src_h <= 0 or profile.height <= 0:
        return "cover"
    src_ar = src_w / src_h
    canvas_ar = profile.width / profile.height
    return "blur_bg" if abs(src_ar / canvas_ar - 1.0) > 0.22 else "cover"


def _resolve_background_path(
    placement: BrollPlacement,
    default_background: str,
    output: Path,
) -> Path:
    raw = placement.background_image_path or default_background
    if not raw:
        raise FileNotFoundError("broll_background_missing")
    resolved = Path(raw).expanduser()
    if not resolved.is_absolute():
        resolved = output / resolved
    if not resolved.is_file():
        raise FileNotFoundError("broll_background_missing")
    return resolved.resolve()


def cleanup_unused_broll_pool(output_dir: Path) -> dict[str, Any]:
    """Delete ``broll_pool/`` downloads not referenced by the manifest.

    Fails closed when ``manifests/broll.json`` is missing. The pool
    catalog JSON is never removed.
    """
    output = Path(output_dir)
    manifest_path = next(
        (
            candidate
            for candidate in (
                output / "_dados" / "manifests" / "broll.json",
                output / "manifests" / "broll.json",
            )
            if candidate.is_file()
        ),
        output / "manifests" / "broll.json",
    )
    if not manifest_path.is_file():
        raise FileNotFoundError("broll_manifest_missing")
    payload = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    referenced_paths: set[str] = set()
    referenced_names: set[str] = set()
    assets = payload.get("assets") if isinstance(payload, dict) else None
    if isinstance(assets, list):
        for asset in assets:
            if not isinstance(asset, dict):
                continue
            raw = str(asset.get("path") or "")
            if not raw:
                continue
            resolved = Path(raw).expanduser()
            if not resolved.is_absolute():
                resolved = output / resolved
            referenced_paths.add(str(resolved.resolve()).casefold())
            referenced_names.add(Path(raw).name.casefold())
    _shared_paths, _shared_names = collect_referenced_media_paths(output)
    referenced_paths |= _shared_paths
    referenced_names |= {name.casefold() for name in _shared_names}
    pool_dir = output / "broll_pool"
    removed: list[str] = []
    freed_bytes = 0
    kept_referenced_count = 0
    pool_dirs = [pool_dir, output / "_dados" / "assets" / "broll"]
    for _pool in pool_dirs:
        if not _pool.is_dir():
            continue
        for candidate in sorted(_pool.iterdir()):
            if not candidate.is_file():
                continue
            if candidate.name == "broll_catalog.json":
                continue
            if (
                str(candidate.resolve()).casefold() in referenced_paths
                or candidate.name.casefold() in referenced_names
            ):
                kept_referenced_count += 1
                continue
            freed_bytes += candidate.stat().st_size
            candidate.unlink()
            removed.append(candidate.name)
    return {
        "ok": True,
        "pool_dir": str(pool_dir.resolve()),
        "removed": removed,
        "removed_count": len(removed),
        "freed_bytes": freed_bytes,
        "kept_referenced_count": kept_referenced_count,
        "retention_reason": ("pool_originals_removed_processed_assets_kept"),
    }


def _merged_ranges(
    ranges: Sequence[tuple[float, float]],
) -> list[tuple[float, float]]:
    ordered = sorted(
        (float(start), float(end)) for start, end in ranges if float(end) > float(start)
    )
    merged: list[tuple[float, float]] = []
    for start, end in ordered:
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def _free_ranges(
    start: float,
    end: float,
    blockers: Sequence[tuple[float, float]],
) -> list[tuple[float, float]]:
    gaps: list[tuple[float, float]] = []
    cursor = float(start)
    limit = float(end)
    for block_start, block_end in _merged_ranges(blockers):
        if block_end <= start or block_start >= limit:
            continue
        clipped_start = max(block_start, start)
        clipped_end = min(block_end, limit)
        if clipped_start > cursor:
            gaps.append((cursor, clipped_start))
        cursor = max(cursor, clipped_end)
        if cursor >= limit:
            break
    if cursor < limit:
        gaps.append((cursor, limit))
    return gaps


def _reposition_placements_out_of_screen(
    placements: list[BrollPlacement],
    *,
    scene_map: SceneMap | None,
    duration_sec: float,
) -> tuple[list[BrollPlacement], list[str], list[dict[str, Any]]]:
    warnings: list[str] = []
    repositioned_slots: list[dict[str, Any]] = []
    if scene_map is None:
        return placements, warnings, repositioned_slots
    screen_windows = [
        (float(segment.start_sec), float(segment.end_sec))
        for segment in scene_map.segments
        if segment.is_screen_recording and float(segment.end_sec) > float(segment.start_sec)
    ]
    if not screen_windows:
        return placements, warnings, repositioned_slots
    duration = max(
        float(duration_sec),
        max((float(item.end_sec) for item in placements), default=0.0),
    )
    if duration <= 0:
        return placements, warnings, repositioned_slots
    result = list(placements)
    for index, placement in enumerate(placements):
        start = float(placement.start_sec)
        end = float(placement.end_sec)
        overlap = any(
            start < screen_end and end > screen_start for screen_start, screen_end in screen_windows
        )
        if not overlap:
            continue
        span = end - start
        if span <= 0:
            continue
        blockers = list(screen_windows)
        for other_index, other in enumerate(result):
            if other_index == index:
                continue
            if float(other.end_sec) > float(other.start_sec):
                blockers.append((float(other.start_sec), float(other.end_sec)))
        best_start: float | None = None
        best_distance: float | None = None
        for gap_start, gap_end in _free_ranges(0.0, duration, blockers):
            if gap_end - gap_start < span - 1e-9:
                continue
            candidate_start = max(
                gap_start,
                min(
                    min(max(start, gap_start), gap_end - span),
                    gap_end - span,
                ),
            )
            distance = abs(candidate_start - start)
            if (
                best_distance is None
                or distance < best_distance - 1e-9
                or (
                    abs(distance - best_distance) <= 1e-9
                    and best_start is not None
                    and candidate_start < best_start
                )
            ):
                best_start = candidate_start
                best_distance = distance
        original_start = round(start, 6)
        original_end = round(end, 6)
        slot_asset_id = (
            str(placement.asset_id or "")
            or str(placement.candidate_id or "")
            or f"broll_{index:02d}"
        )
        if best_start is None:
            if "broll_over_screen_recording" not in warnings:
                warnings.append("broll_over_screen_recording")
            repositioned_slots.append(
                {
                    "asset_id": slot_asset_id,
                    "original_start_sec": original_start,
                    "original_end_sec": original_end,
                    "new_start_sec": original_start,
                    "new_end_sec": original_end,
                    "reason": "no_non_screen_window_available",
                }
            )
            continue
        new_start = round(best_start, 6)
        new_end = round(best_start + span, 6)
        delta = new_start - start
        update: dict[str, Any] = {
            "start_sec": new_start,
            "end_sec": new_end,
        }
        if placement.anchor_word_sec is not None:
            update["anchor_word_sec"] = round(
                min(
                    max(float(placement.anchor_word_sec) + delta, new_start),
                    new_end,
                ),
                6,
            )
        result[index] = placement.model_copy(update=update)
        repositioned_slots.append(
            {
                "asset_id": slot_asset_id,
                "original_start_sec": original_start,
                "original_end_sec": original_end,
                "new_start_sec": new_start,
                "new_end_sec": new_end,
                "reason": "screen_recording_overlap",
            }
        )
        if "broll_repositioned_screen_recording" not in warnings:
            warnings.append("broll_repositioned_screen_recording")
    return result, warnings, repositioned_slots


def _resolve_v2_overlaps(
    placements: list[BrollPlacement],
    *,
    min_gap_sec: float = 0.10,
) -> tuple[list[BrollPlacement], list[str]]:
    """Guarantee strict non-overlap of approved placements in V2.

    Approved placements are processed in start order: when the next
    starts before ``prev.end + 0.10``, the previous end is trimmed if
    it keeps >= 1.8 s; otherwise the next start is pushed to
    ``prev.end + 0.10`` if it keeps >= 1.5 s, else it is dropped with
    a ``broll_overlap_dropped`` warning. Unapproved placements keep
    their windows (review-only). Output is chronological.
    """
    warnings: list[str] = []
    approved = sorted(
        (item for item in placements if item.approved),
        key=lambda item: (float(item.start_sec), float(item.end_sec)),
    )
    kept_approved: list[BrollPlacement] = []
    for placement in approved:
        if not kept_approved:
            kept_approved.append(placement)
            continue
        previous = kept_approved[-1]
        if float(placement.start_sec) >= float(previous.end_sec) + min_gap_sec - 1e-9:
            kept_approved.append(placement)
            continue
        trimmed_end = float(placement.start_sec) - min_gap_sec
        if trimmed_end - float(previous.start_sec) >= 1.8:
            kept_approved[-1] = previous.model_copy(update={"end_sec": round(trimmed_end, 6)})
            kept_approved.append(placement)
            continue
        pushed_start = float(previous.end_sec) + min_gap_sec
        if float(placement.end_sec) - pushed_start >= 1.5:
            kept_approved.append(placement.model_copy(update={"start_sec": round(pushed_start, 6)}))
            continue
        warnings.append("broll_overlap_dropped")
    # Unapproved placements keep their windows; output chronological.
    normalized = [item for item in placements if not item.approved] + kept_approved
    return (
        sorted(
            normalized,
            key=lambda item: (float(item.start_sec), float(item.end_sec)),
        ),
        warnings,
    )


def _resolve_anchor_phrases(
    placements: list[BrollPlacement],
    transcript: EditedTranscript,
) -> list[BrollPlacement]:
    """Resolve ``anchor_phrase`` placements via ``locate_phrase``."""
    resolved: list[BrollPlacement] = []
    for placement in placements:
        if not placement.anchor_phrase:
            resolved.append(placement)
            continue
        matches = locate_phrase(
            transcript,
            placement.anchor_phrase,
            near_sec=placement.start_sec or None,
            window_sec=30.0,
        )
        explicit_ok = placement.end_sec > placement.start_sec > 0
        if not matches:
            if not explicit_ok:
                raise ValueError("broll_anchor_phrase_not_found")
            resolved.append(placement)
            continue
        match = matches[0]
        lead = min(
            MAX_ANCHOR_LEAD_SEC,
            max(0.0, float(placement.anchor_lead_sec)),
        )
        start = max(0.0, float(match.start_sec) - lead)
        duration = float(placement.duration_sec or 3.2)
        actual_lead = round(max(0.0, float(match.start_sec) - start), 3)
        update: dict[str, Any] = {
            "start_sec": round(start, 6),
            "end_sec": round(start + duration, 6),
            "anchor_word_sec": float(match.start_sec),
            "anchor_lead_sec": min(MAX_ANCHOR_LEAD_SEC, actual_lead),
            "covered_text": match.matched_text or placement.covered_text,
        }
        if not placement.anchor_word and match.matched_text:
            update["anchor_word"] = match.matched_text.split()[0]
        resolved.append(placement.model_copy(update=update))
    return resolved


def _resolve_anchor_lead(
    placements: list[BrollPlacement],
) -> tuple[list[BrollPlacement], list[str]]:
    warnings: list[str] = []
    updated = list(placements)
    for index, placement in enumerate(placements):
        anchored = bool(placement.anchor_phrase or placement.anchor_word)
        if not anchored or placement.anchor_word_sec is None:
            continue
        anchor_sec = float(placement.anchor_word_sec)
        start_sec = float(placement.start_sec)
        if anchor_sec - start_sec <= MAX_ANCHOR_LEAD_SEC:
            actual_lead = round(max(0.0, anchor_sec - start_sec), 3)
            if actual_lead != float(placement.anchor_lead_sec):
                updated[index] = placement.model_copy(update={"anchor_lead_sec": actual_lead})
            continue
        duration = max(0.0, float(placement.end_sec) - start_sec)
        new_start = max(
            0.0,
            round(anchor_sec - DEFAULT_ANCHOR_LEAD_SEC, 3),
        )
        new_end = round(new_start + duration, 6)
        collision = any(
            other_index != index
            and new_start < float(other.end_sec)
            and new_end > float(other.start_sec)
            for other_index, other in enumerate(updated)
        )
        if collision:
            warnings.append(
                "broll_anchor_lead_exceeded:"
                f"{placement.asset_id or placement.candidate_id or f'broll_{index:02d}'}"
            )
            continue
        new_lead = round(max(0.0, anchor_sec - new_start), 3)
        updated[index] = placement.model_copy(
            update={
                "start_sec": new_start,
                "end_sec": new_end,
                "anchor_lead_sec": min(MAX_ANCHOR_LEAD_SEC, new_lead),
            }
        )
    return updated, warnings


def _close_full_cover_gaps(
    placements: list[BrollPlacement],
    duration_sec: float,
) -> list[BrollPlacement]:
    """Close micro-gaps (< 0.5 s) for continuous full coverage."""
    if not placements:
        return placements
    ordered = sorted(placements, key=lambda item: item.start_sec)
    closed: list[BrollPlacement] = []
    for index, placement in enumerate(ordered):
        start = float(placement.start_sec)
        end = float(placement.end_sec)
        if index == 0 and 0.0 < start < 0.5:
            start = 0.0
        if index + 1 < len(ordered):
            next_start = float(ordered[index + 1].start_sec)
            if 0.0 <= next_start - end < 0.5:
                end = next_start
        if index == len(ordered) - 1 and duration_sec > 0 and 0.0 < duration_sec - end < 0.5:
            end = float(duration_sec)
        if end > start:
            closed.append(
                placement.model_copy(
                    update={
                        "start_sec": round(start, 6),
                        "end_sec": round(end, 6),
                        "transition": "cut",
                    }
                )
            )
        else:
            closed.append(placement)
    return closed


def _resolved_broll_local(raw: str, output: Path) -> Path | None:
    if not raw.strip():
        return None
    path = Path(raw).expanduser()
    if not path.is_absolute():
        path = output / path
    try:
        resolved = path.resolve()
    except OSError:
        resolved = path
    return resolved if resolved.is_file() else None


def _descriptor_for_local(
    local: Path,
    *,
    kind: str = "",
    candidate_id: str = "",
    provider: str = "local",
    creator: str = "",
    license_name: str = "local_curated",
    license_version: str = "",
    source_url: str = "",
    title: str = "",
    query: str = "",
    vault_asset_id: int = 0,
    peak_frame_ms: int = 0,
    has_alpha: bool = False,
    tags: Sequence[str] = (),
    use_vault_broll: bool = False,
) -> dict[str, Any]:
    suffix = local.suffix.lower()
    if suffix in {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"}:
        resolved_kind = "image"
    elif suffix in {".mp4", ".mkv", ".mov", ".webm", ".avi", ".m4v"}:
        resolved_kind = "video"
    else:
        resolved_kind = kind if kind in {"video", "image"} else "video"
    if kind in {"video", "image"} and suffix in {
        ".png",
        ".jpg",
        ".jpeg",
        ".webp",
        ".bmp",
        ".gif",
        ".mp4",
        ".mkv",
        ".mov",
        ".webm",
        ".avi",
        ".m4v",
    }:
        resolved_kind = kind
    return {
        "local_path": str(local),
        "kind": resolved_kind,
        "candidate_id": candidate_id,
        "provider": provider or "local",
        "creator": creator,
        "license": license_name or "local_curated",
        "license_version": license_version,
        "source_url": source_url,
        "title": title or local.stem,
        "query": query,
        "vault_asset_id": max(0, int(vault_asset_id or 0)),
        "peak_frame_ms": max(0, int(peak_frame_ms or 0)),
        "has_alpha": bool(has_alpha),
        "tags": [str(tag) for tag in tags],
        "use_vault_broll": bool(use_vault_broll),
        "source_in_sec": 0.0,
    }


def _asset_descriptors_from_placements(
    placements: Sequence[BrollPlacement],
    output: Path,
) -> list[dict[str, Any]]:
    descriptors: list[dict[str, Any]] = []
    for placement in placements:
        local = _resolved_broll_local(placement.local_path, output)
        if local is None:
            continue
        descriptors.append(
            _descriptor_for_local(
                local,
                kind=placement.kind,
                candidate_id=placement.candidate_id,
                provider=placement.provider,
                creator=placement.creator,
                license_name=placement.license,
                license_version=placement.license_version,
                source_url=placement.source_url,
                title=placement.title,
                query=placement.query,
                vault_asset_id=placement.vault_asset_id,
                peak_frame_ms=placement.peak_frame_ms,
                has_alpha=placement.has_alpha,
                tags=placement.tags,
                use_vault_broll=placement.use_vault_broll,
            )
        )
    return descriptors


def _asset_descriptors_from_catalog(
    catalog: Mapping[str, Mapping[str, Any]],
    output: Path,
) -> list[dict[str, Any]]:
    descriptors: list[dict[str, Any]] = []
    for candidate_id, entry in catalog.items():
        if not isinstance(entry, Mapping):
            continue
        local = _resolved_broll_local(
            str(entry.get("local_path") or ""),
            output,
        )
        if local is None:
            continue
        try:
            vault_id = int(entry.get("asset_id") or 0)
        except (TypeError, ValueError):
            vault_id = 0
        try:
            peak = int(entry.get("peak_frame_ms") or 0)
        except (TypeError, ValueError):
            peak = 0
        raw_tags = entry.get("tags")
        tags = (
            [str(tag) for tag in raw_tags if str(tag).strip()]
            if isinstance(raw_tags, list)
            else []
        )
        descriptors.append(
            _descriptor_for_local(
                local,
                kind=str(entry.get("kind") or ""),
                candidate_id=str(candidate_id),
                provider=str(entry.get("provider") or "local"),
                creator=str(entry.get("creator") or ""),
                license_name=str(entry.get("license") or "local_curated"),
                license_version=str(entry.get("license_version") or ""),
                source_url=str(entry.get("source_url") or ""),
                title=str(entry.get("title") or ""),
                query=str(entry.get("query") or ""),
                vault_asset_id=vault_id,
                peak_frame_ms=peak,
                has_alpha=bool(entry.get("has_alpha", False)),
                tags=tags,
                use_vault_broll=bool(
                    entry.get("use_vault_broll", vault_id > 0)
                ),
            )
        )
    return descriptors


def _asset_descriptors_from_vault_db(
    output: Path,
    *,
    job_path: Path,
    catalog: Mapping[str, Mapping[str, Any]],
    vault_data_dir: str | Path | None,
) -> list[dict[str, Any]]:
    try:
        data_dir = _resolve_broll_vault_data_dir(
            vault_data_dir,
            job_path=job_path,
            catalog=catalog,
        )
    except Exception:  # noqa: BLE001 - optional pool enrichment
        return []
    db_path = Path(data_dir) / "broll.db"
    if not db_path.is_file():
        return []
    descriptors: list[dict[str, Any]] = []
    try:
        with sqlite3.connect(
            f"file:{db_path.as_posix()}?mode=ro",
            uri=True,
        ) as connection:
            rows = connection.execute(
                "SELECT id, file_path, source_url, media_type, title, "
                "has_alpha FROM assets WHERE status = 'approved' "
                "AND media_type IN ('video', 'image') ORDER BY id"
            ).fetchall()
    except sqlite3.Error:
        return []
    for row in rows:
        asset_id = int(row[0] or 0)
        local = _resolved_broll_local(str(row[1] or ""), output)
        if local is None:
            continue
        descriptors.append(
            _descriptor_for_local(
                local,
                kind=str(row[3] or ""),
                candidate_id=f"vault-{asset_id}" if asset_id > 0 else "",
                provider="vf_vault",
                creator="",
                license_name="local_curated",
                license_version="",
                source_url=str(row[2] or ""),
                title=str(row[4] or ""),
                vault_asset_id=asset_id,
                has_alpha=bool(row[5]),
                use_vault_broll=True,
            )
        )
    return descriptors


def _asset_descriptors_from_source_slices(
    output: Path,
    source_paths: Sequence[Path],
    *,
    max_slots: int,
    warnings_out: list[str] | None = None,
) -> list[dict[str, Any]]:
    if not source_paths:
        return []
    from .source_slicer import slice_broll_source

    slice_root = output / "broll_source_slices"
    try:
        slice_root.mkdir(parents=True, exist_ok=True)
    except OSError:
        return []
    max_clips = max(
        1,
        min(
            int(_FULL_COVER_MAX_SLICES_PER_VIDEO),
            max(1, int(max_slots)),
        ),
    )
    descriptors: list[dict[str, Any]] = []
    for source in source_paths:
        if not source.is_file():
            continue
        try:
            sliced = slice_broll_source(
                source,
                slice_root,
                min_sec=3.0,
                max_sec=6.0,
                max_clips=max_clips,
                query="full_cover",
            )
        except (CoreMediaError, OSError, ValueError) as exc:
            if warnings_out is not None:
                warning = (
                    f"broll_full_pool_slice_failed:{source.name}:"
                    f"{type(exc).__name__}"
                )
                if warning not in warnings_out:
                    warnings_out.append(warning)
            continue
        for candidate in sliced:
            local = _resolved_broll_local(candidate.local_path, output)
            if local is None:
                continue
            descriptors.append(
                _descriptor_for_local(
                    local,
                    kind="video",
                    candidate_id=candidate.candidate_id,
                    provider="local",
                    creator="",
                    license_name="local_curated",
                    license_version="local_source",
                    source_url="",
                    title=candidate.title,
                    query=candidate.query or "full_cover",
                    has_alpha=False,
                )
            )
    return descriptors


def _broll_cooldown_violation(
    keys: Sequence[str],
    *,
    pool_size: int | None = None,
) -> bool:
    values = [str(key or "") for key in keys]
    if len(values) < 2:
        return False
    unique_count = len({value for value in values if value})
    window = adaptive_broll_cooldown_window(
        unique_count if pool_size is None else int(pool_size)
    )
    for index, value in enumerate(values):
        if not value:
            continue
        limit = min(len(values), index + window + 1)
        if value in values[index + 1 : limit]:
            return True
    return False


def _full_cover_slot_boundaries(
    duration_sec: float,
    *,
    min_sec: float = _FULL_COVER_SLICE_MIN_SEC,
    max_sec: float = _FULL_COVER_SLICE_MAX_SEC,
) -> list[tuple[float, float]]:
    total = round(float(duration_sec), 6)
    if total <= 0.0:
        return []
    low = max(0.1, float(min_sec))
    high = max(low, float(max_sec))
    if total <= high:
        return [(0.0, total)]
    target = min(high, max(low, 6.0))
    count = max(2, int(round(total / target)))
    while count > 1 and total / count < low - 1e-9:
        count -= 1
    while total / count > high + 1e-9:
        count += 1
    base = total / count
    bounds: list[tuple[float, float]] = []
    cursor = 0.0
    for index in range(count):
        end = (
            total
            if index == count - 1
            else round(min(total, cursor + base), 6)
        )
        if end <= cursor:
            return [(0.0, total)]
        bounds.append((round(cursor, 6), end))
        cursor = end
    return bounds


def _expand_full_cover_placements(
    placements: list[BrollPlacement],
    *,
    output: Path,
    job_path: Path,
    catalog: Mapping[str, Mapping[str, Any]],
    source_paths: Sequence[Path],
    vault_data_dir: str | Path | None,
    duration_sec: float,
    reject_synthetic_media: bool,
    forbidden_source_paths: Sequence[str] = (),
    warnings_out: list[str] | None = None,
) -> list[BrollPlacement]:
    """Fill a Dark full-cover timeline using real videos sliced 4-8 s."""
    if not placements or float(duration_sec) <= 0.0:
        return placements
    if _timeline_coverage_ratio(placements, duration_sec) >= 0.99:
        return placements
    from .providers import is_synthetic_media_metadata
    from .source_slicer import slice_broll_source

    forbidden: set[str] = set()
    for raw in forbidden_source_paths:
        try:
            forbidden.add(str(Path(str(raw)).expanduser().resolve()))
        except OSError:
            forbidden.add(str(raw))
    if reject_synthetic_media:
        for placement in placements:
            if is_synthetic_media_metadata(
                paths=[
                    placement.local_path,
                    placement.background_image_path,
                    placement.source_url,
                ],
                tags=placement.tags,
                title=placement.title,
            ):
                raise DarkBrollInsufficientRealMediaError(
                    "mídia sintética/fixture bloqueada em timeline Dark: "
                    f"{placement.asset_id or placement.candidate_id}"
                )
    raw_descriptors: list[dict[str, Any]] = []
    raw_descriptors.extend(_asset_descriptors_from_placements(placements, output))
    raw_descriptors.extend(_asset_descriptors_from_catalog(catalog, output))
    raw_descriptors.extend(
        _asset_descriptors_from_vault_db(
            output,
            job_path=job_path,
            catalog=catalog,
            vault_data_dir=vault_data_dir,
        )
    )
    allowed_descriptors: list[dict[str, Any]] = []
    seen_paths: set[str] = set()
    for descriptor in raw_descriptors:
        raw_local = str(descriptor.get("local_path") or "")
        local = _resolved_broll_local(raw_local, output)
        if local is None:
            continue
        resolved = str(local.resolve())
        if resolved in forbidden or resolved in seen_paths:
            continue
        if reject_synthetic_media and is_synthetic_media_metadata(
            paths=[raw_local, resolved],
            tags=list(descriptor.get("tags") or []),
            title=str(descriptor.get("title") or ""),
        ):
            continue
        seen_paths.add(resolved)
        normalized = dict(descriptor)
        normalized["local_path"] = resolved
        allowed_descriptors.append(normalized)
    if not allowed_descriptors:
        return placements
    slice_root = output / "broll_source_slices"
    slice_sources: list[tuple[Path, dict[str, Any]]] = []
    seen_sources: set[str] = set()
    for descriptor in allowed_descriptors:
        if str(descriptor.get("kind") or "") != "video":
            continue
        local = Path(str(descriptor["local_path"]))
        if not local.is_file():
            continue
        resolved = str(local.resolve())
        if resolved in seen_sources:
            continue
        try:
            probe = probe_media(local)
        except (CoreMediaError, OSError):
            continue
        if (
            not probe.has_video
            or float(probe.duration_sec or 0.0)
            < _FULL_COVER_SLICE_SOURCE_MIN_SEC
        ):
            continue
        seen_sources.add(resolved)
        slice_sources.append((local, descriptor))
    for raw_source in source_paths:
        source = Path(raw_source).expanduser()
        if not source.is_file():
            continue
        resolved = str(source.resolve())
        if resolved in forbidden or resolved in seen_sources:
            continue
        if reject_synthetic_media and is_synthetic_media_metadata(
            paths=[source, resolved],
        ):
            continue
        try:
            probe = probe_media(source)
        except (CoreMediaError, OSError):
            continue
        if (
            not probe.has_video
            or float(probe.duration_sec or 0.0)
            < _FULL_COVER_SLICE_SOURCE_MIN_SEC
        ):
            continue
        seen_sources.add(resolved)
        slice_sources.append(
            (
                source,
                {
                    "local_path": resolved,
                    "kind": "video",
                    "provider": "local",
                    "license": "local_curated",
                    "creator": "",
                    "license_version": "",
                    "source_url": "",
                    "title": source.stem,
                    "query": "full_cover",
                },
            )
        )
    sliced_descriptors: list[dict[str, Any]] = []
    for source, descriptor in slice_sources:
        try:
            sliced = slice_broll_source(
                source,
                slice_root,
                min_sec=_FULL_COVER_SLICE_MIN_SEC,
                max_sec=_FULL_COVER_SLICE_MAX_SEC,
                max_clips=_FULL_COVER_MAX_SLICES_PER_VIDEO,
                query=str(descriptor.get("query") or "full_cover"),
            )
        except (CoreMediaError, OSError, ValueError) as exc:
            if warnings_out is not None:
                warning = (
                    f"broll_full_cover_slice_failed:{source.name}:"
                    f"{type(exc).__name__}"
                )
                if warning not in warnings_out:
                    warnings_out.append(warning)
            continue
        for candidate in sliced:
            sliced_local = _resolved_broll_local(candidate.local_path, output)
            if sliced_local is None:
                continue
            resolved_slice = str(sliced_local.resolve())
            if resolved_slice in seen_paths:
                continue
            seen_paths.add(resolved_slice)
            sliced_descriptors.append(
                {
                    **descriptor,
                    "local_path": resolved_slice,
                    "kind": "video",
                    "candidate_id": candidate.candidate_id,
                    "title": candidate.title or descriptor.get("title") or source.stem,
                    "query": candidate.query or descriptor.get("query") or "full_cover",
                }
            )
    if not sliced_descriptors:
        return placements
    all_videos = [
        descriptor
        for descriptor in allowed_descriptors
        if str(descriptor.get("kind") or "") == "video"
    ]
    all_images = [
        descriptor
        for descriptor in allowed_descriptors
        if str(descriptor.get("kind") or "") == "image"
    ]
    all_videos.extend(sliced_descriptors)
    if not all_videos:
        return placements
    boundaries = _full_cover_slot_boundaries(duration_sec)
    if not boundaries:
        return placements
    template = placements[0]
    expanded: list[BrollPlacement] = []
    video_cursor = 0
    image_cursor = 0
    previous_path = ""
    for index, (start_sec, end_sec) in enumerate(boundaries):
        use_image = bool(all_images) and (
            (not all_videos) or index % 2 == 1
        )
        pool = all_images if use_image else all_videos
        if not pool:
            pool = all_videos or all_images
            use_image = pool is all_images
        descriptor: dict[str, Any] | None = None
        if use_image:
            for offset in range(len(pool)):
                candidate = pool[(image_cursor + offset) % len(pool)]
                if str(candidate.get("local_path") or "") != previous_path:
                    descriptor = candidate
                    image_cursor = image_cursor + offset + 1
                    break
        else:
            for offset in range(len(pool)):
                candidate = pool[(video_cursor + offset) % len(pool)]
                if str(candidate.get("local_path") or "") != previous_path:
                    descriptor = candidate
                    video_cursor = video_cursor + offset + 1
                    break
        if descriptor is None:
            descriptor = pool[0]
        local_path = str(descriptor.get("local_path") or "")
        if not local_path:
            continue
        previous_path = local_path
        kind = "image" if use_image else "video"
        base_id = str(template.asset_id or template.candidate_id or "broll_full")
        expanded.append(
            template.model_copy(
                update={
                    "asset_id": f"{base_id}_{index + 1:03d}"[:64],
                    "candidate_id": str(
                        descriptor.get("candidate_id") or ""
                    ),
                    "local_path": local_path,
                    "kind": kind,
                    "start_sec": round(start_sec, 6),
                    "end_sec": round(end_sec, 6),
                    "source_in_sec": 0.0,
                    "provider": str(descriptor.get("provider") or "local"),
                    "creator": str(descriptor.get("creator") or ""),
                    "license": str(
                        descriptor.get("license") or "local_curated"
                    ),
                    "license_version": str(
                        descriptor.get("license_version") or ""
                    ),
                    "source_url": str(descriptor.get("source_url") or ""),
                    "title": str(descriptor.get("title") or ""),
                    "query": str(
                        descriptor.get("query") or "full_cover"
                    ),
                    "vault_asset_id": int(
                        descriptor.get("vault_asset_id") or 0
                    ),
                    "use_vault_broll": bool(
                        descriptor.get("use_vault_broll", False)
                    ),
                    "peak_frame_ms": int(
                        descriptor.get("peak_frame_ms") or 0
                    ),
                    "has_alpha": bool(descriptor.get("has_alpha", False)),
                    "tags": list(descriptor.get("tags") or []),
                    "approved": True,
                }
            )
        )
    if not expanded:
        return placements
    if _timeline_coverage_ratio(expanded, duration_sec) <= _timeline_coverage_ratio(
        placements,
        duration_sec,
    ):
        return placements
    return expanded


def _rebalance_full_cover_placements(
    placements: list[BrollPlacement],
    *,
    output: Path,
    catalog: Mapping[str, Mapping[str, Any]],
    job_path: Path,
    source_paths: Sequence[Path],
    vault_data_dir: str | Path | None,
    warnings_out: list[str] | None = None,
    force_balance: bool = False,
    reject_synthetic_media: bool = False,
    forbidden_source_paths: Sequence[str] = (),
) -> list[BrollPlacement]:
    if not placements:
        return placements
    forbidden_sources: set[str] = set()
    for raw in forbidden_source_paths:
        try:
            forbidden_sources.add(str(Path(str(raw)).expanduser().resolve()))
        except OSError:
            forbidden_sources.add(str(raw))
    if reject_synthetic_media:
        from .providers import is_synthetic_media_metadata

        def _descriptor_allowed(descriptor: Mapping[str, Any]) -> bool:
            raw_local = str(descriptor.get("local_path") or "")
            local = _resolved_broll_local(raw_local, output)
            resolved_local = str(local.resolve()) if local is not None else raw_local
            if resolved_local and resolved_local in forbidden_sources:
                return False
            raw_tags = descriptor.get("tags")
            tags = raw_tags if isinstance(raw_tags, list) else []
            return not is_synthetic_media_metadata(
                paths=[raw_local, resolved_local],
                tags=tags,
                title=descriptor.get("title") or "",
            )
    else:

        def _descriptor_allowed(descriptor: Mapping[str, Any]) -> bool:
            raw_local = str(descriptor.get("local_path") or "")
            local = _resolved_broll_local(raw_local, output)
            resolved_local = str(local.resolve()) if local is not None else raw_local
            return not (
                resolved_local and resolved_local in forbidden_sources
            )
    current_keys = [
        str(_resolved_broll_local(item.local_path, output) or item.local_path)
        for item in placements
    ]
    if not force_balance and not _broll_cooldown_violation(current_keys):
        return placements
    candidates: list[dict[str, Any]] = []
    candidates.extend(
        _asset_descriptors_from_placements(placements, output)
    )
    candidates.extend(
        _asset_descriptors_from_catalog(catalog, output)
    )
    candidates.extend(
        _asset_descriptors_from_vault_db(
            output,
            job_path=job_path,
            catalog=catalog,
            vault_data_dir=vault_data_dir,
        )
    )
    candidates = [
        descriptor
        for descriptor in candidates
        if _descriptor_allowed(descriptor)
    ]
    slice_sources: list[Path] = []
    seen_sources: set[str] = set()
    for raw_source in source_paths:
        source = Path(raw_source).expanduser()
        if not source.is_file():
            continue
        resolved_source = str(source.resolve())
        if reject_synthetic_media:
            from .providers import is_synthetic_media_metadata

            if is_synthetic_media_metadata(paths=[source, resolved_source]):
                continue
        if resolved_source in forbidden_sources:
            continue
        if resolved_source in seen_sources:
            continue
        seen_sources.add(resolved_source)
        slice_sources.append(source)
    for descriptor in candidates:
        if str(descriptor.get("kind") or "") != "video":
            continue
        local = _resolved_broll_local(
            str(descriptor.get("local_path") or ""),
            output,
        )
        if local is None:
            continue
        resolved_local = str(local.resolve())
        if resolved_local in forbidden_sources:
            continue
        if resolved_local in seen_sources:
            continue
        try:
            probe = probe_media(local)
        except (CoreMediaError, OSError):
            continue
        if not probe.has_video or float(probe.duration_sec or 0.0) < 8.0:
            continue
        seen_sources.add(resolved_local)
        slice_sources.append(local)
    candidates.extend(
        _asset_descriptors_from_source_slices(
            output,
            slice_sources,
            max_slots=max(12, len(placements) * 2),
            warnings_out=warnings_out,
        )
    )
    deduped: dict[str, dict[str, Any]] = {}
    for item in candidates:
        key = str(item.get("local_path") or "")
        if key and key not in deduped:
            deduped[key] = item
    if not deduped:
        return placements
    slot_count = len(placements)
    if (
        not force_balance
        and not _broll_cooldown_violation(
            current_keys,
            pool_size=len(deduped),
        )
    ):
        return placements
    assignment = select_broll_pool_sequence(
        list(deduped.values()),
        slot_count,
        warnings_out=warnings_out,
        seed=slot_count,
        slot_kinds=[
            str(template.kind or "") for template in placements
        ],
    )
    if not assignment:
        return placements
    rebalanced: list[BrollPlacement] = []
    for index, (template, asset) in enumerate(
        zip(placements, assignment, strict=False)
    ):
        asset_id = template.asset_id or f"broll_{index:02d}"
        chosen_path = str(asset.get("local_path") or "")
        template_local = _resolved_broll_local(template.local_path, output)
        keep_source_window = bool(
            template_local is not None
            and chosen_path
            and str(template_local) == chosen_path
        )
        rebalanced.append(
            template.model_copy(
                update={
                    "asset_id": asset_id,
                    "candidate_id": str(asset.get("candidate_id") or ""),
                    "local_path": chosen_path,
                    "kind": asset.get("kind") or template.kind,
                    "source_in_sec": (
                        float(template.source_in_sec or 0.0)
                        if keep_source_window
                        else 0.0
                    ),
                    "provider": str(asset.get("provider") or "local"),
                    "creator": str(asset.get("creator") or ""),
                    "license": str(asset.get("license") or "local_curated"),
                    "license_version": str(
                        asset.get("license_version") or ""
                    ),
                    "source_url": str(asset.get("source_url") or ""),
                    "title": str(asset.get("title") or ""),
                    "query": str(asset.get("query") or ""),
                    "vault_asset_id": int(asset.get("vault_asset_id") or 0),
                    "peak_frame_ms": int(asset.get("peak_frame_ms") or 0),
                    "has_alpha": bool(asset.get("has_alpha", False)),
                    "tags": list(asset.get("tags") or []),
                    "use_vault_broll": bool(
                        asset.get("use_vault_broll", False)
                    ),
                }
            )
        )
    return rebalanced


def _placement_source_window(
    placement: BrollPlacement,
) -> tuple[float, float]:
    source_in = max(0.0, float(placement.source_in_sec or 0.0))
    duration = max(0.0, float(placement.end_sec) - float(placement.start_sec))
    if duration <= 0.0:
        duration = max(0.0, float(getattr(placement, "duration_sec", 0.0) or 0.0))
    return source_in, duration


def _duplicate_windows_conflict(
    kind_a: str,
    in_a: float,
    dur_a: float,
    kind_b: str,
    in_b: float,
    dur_b: float,
) -> bool:
    if kind_a != "video" or kind_b != "video":
        return True
    overlap = (
        in_a < in_b + dur_b - 1e-9
        and in_b < in_a + dur_a - 1e-9
    )
    near = abs(in_a - in_b) < max(3.0, min(dur_a, dur_b))
    return overlap or near


def _resolve_pip_face_box(
    placement: BrollPlacement,
    cache: dict[str, list[float]] | None = None,
) -> BrollPlacement:
    """Detect a stabilized narrator face box for PiP placements."""
    if not placement.pip_narrator or placement.pip_face_box is not None:
        return placement
    raw_source = str(placement.pip_source_path or "").strip()
    if not raw_source:
        return placement
    source = Path(raw_source).expanduser()
    if source.suffix.lower() not in {
        ".mp4",
        ".mkv",
        ".mov",
        ".webm",
        ".avi",
        ".m4v",
    } or not source.is_file():
        return placement
    cache_key = str(source.resolve())
    cached = cache.get(cache_key) if cache is not None else None
    if cached is not None:
        face_box = list(cached)
    else:
        anchor = detect_face_anchor(source)
        face_box = [
            anchor.cx_norm,
            anchor.cy_norm,
            anchor.box_w_norm,
            anchor.box_h_norm,
        ]
        if cache is not None:
            cache[cache_key] = list(face_box)
    return placement.model_copy(update={"pip_face_box": face_box})


def apply_broll_project(
    *,
    output_dir: Path,
    placements: Sequence[BrollPlacement | dict[str, object]],
    job_state_path: Path | None = None,
    video_path: Path | None = None,
    transcript_path: Path | None = None,
    generate_review_html: bool = True,
    project_name: str = "",
    overrides_path: Path | None = None,
    default_fit_mode: str = "auto",
    background_image_path: str = "",
    allow_duplicates: bool = False,
    avoid_screen_recording: bool = True,
    full_cover: bool = False,
    pip_mode: Literal["auto", "none", "always"] = "auto",
    allow_ai_generated: bool = False,
    reject_duplicates: bool = False,
    vault_data_dir: str | Path | None = None,
    vault_runner: object | None = None,
    record_vault_use: bool = True,
    ingest_external_to_vault: bool = False,
    defer_compile: bool = False,
    shared_cache_dir: str | Path | None = None,
    forbid_any_source_reuse: bool = False,
    reject_synthetic_media: bool = False,
    shared_broll_catalog_path: str | Path | None = None,
) -> BrollApplyResult:
    """Compile B-roll placements into a cumulative Kdenlive project."""
    _apply_started = time.perf_counter()
    configure_clean_cli()
    if job_state_path is None and video_path is None:
        raise ValueError("missing_broll_input")
    normalized_pip_mode = str(pip_mode or "auto").strip().lower().replace("-", "_")
    if normalized_pip_mode not in {"auto", "none", "always"}:
        raise ValueError("invalid_pip_mode")
    parsed: list[BrollPlacement] = []
    for item in placements:
        if isinstance(item, BrollPlacement):
            parsed.append(item)
            continue
        raw = dict(item)
        auto_requested = (
            "pip_corner" in raw
            and str(raw.get("pip_corner") or "").strip().lower()
            in {"", "auto"}
        )
        if auto_requested:
            raw["pip_corner"] = "bottom_right"
        placement = BrollPlacement.model_validate(raw)
        if auto_requested and placement.pip_narrator:
            placement = placement.model_copy(update={"pip_corner": "auto"})
        parsed.append(placement)
    if not parsed:
        if reject_synthetic_media:
            raise DarkBrollInsufficientRealMediaError(
                "nenhum placement real disponível para a timeline Dark"
            )
        raise ValueError("empty_broll_placements")
    if normalized_pip_mode == "none":
        parsed = [
            placement.model_copy(
                update={
                    "pip_narrator": False,
                    "pip_source_path": "",
                    "pip_face_box": None,
                }
            )
            for placement in parsed
        ]
    elif normalized_pip_mode == "always":
        pip_always: list[BrollPlacement] = []
        for index, placement in enumerate(parsed):
            corner = str(placement.pip_corner or "")
            if corner not in {"top_right", "top_left"}:
                corner = "top_right" if index % 2 == 0 else "top_left"
            pip_always.append(
                placement.model_copy(
                    update={
                        "pip_narrator": True,
                        "pip_corner": corner,  # type: ignore[arg-type]
                    }
                )
            )
        parsed = pip_always
    output = Path(output_dir)
    for placement in parsed:
        if not placement.local_path:
            continue
        candidate_local = Path(placement.local_path).expanduser()
        if not candidate_local.is_absolute():
            candidate_local = output / candidate_local
        if not candidate_local.is_file():
            raise FileNotFoundError("broll_asset_missing")
    output.mkdir(parents=True, exist_ok=True)
    transcript: EditedTranscript | None
    if job_state_path is not None:
        job_path = _prepare_job_copy(Path(job_state_path), output)
        job = read_json_model(job_path, JobState)
        transcript = _load_transcript_for_broll(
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
    if transcript is not None:
        parsed = _resolve_anchor_phrases(parsed, transcript)
    is_full_cover = bool(
        full_cover
        or normalized_pip_mode == "always"
        or job.hide_v1
        or channel_profile.broll_coverage_mode == "full_cover"
    )
    if overrides_path is not None:
        parsed = _apply_review_overrides(parsed, Path(overrides_path))
    parsed = [_normalize_image_placement_motion(item) for item in parsed]
    parsed, _anchor_warnings = _resolve_anchor_lead(parsed)
    parsed, _overlap_warnings = _resolve_v2_overlaps(
        parsed, min_gap_sec=0.0 if is_full_cover else 0.10
    )
    base = _load_base_timeline(job, job_path)
    profile = base.profile
    hidden_v1_paths = (
        _hidden_v1_source_paths(job, job_path, base)
        if reject_synthetic_media
        else set()
    )
    project_duration = (
        float(transcript.edited_duration_sec)
        if transcript is not None
        else float(base.edited_duration_sec or 0.0)
    )
    catalog = _load_broll_catalogs(
        output,
        job_path,
        shared_broll_catalog_path,
    )
    if (
        reject_synthetic_media
        and is_full_cover
        and project_duration > 0.0
    ):
        raw_coverage_ratio = _timeline_coverage_ratio(
            parsed,
            project_duration,
        )
        if raw_coverage_ratio < 0.99:
            parsed = _expand_full_cover_placements(
                parsed,
                output=output,
                job_path=job_path,
                catalog=catalog,
                source_paths=source_broll_paths_from_job_state(job),
                vault_data_dir=vault_data_dir,
                duration_sec=project_duration,
                reject_synthetic_media=reject_synthetic_media,
                forbidden_source_paths=sorted(hidden_v1_paths),
                warnings_out=_overlap_warnings,
            )
            raw_coverage_ratio = _timeline_coverage_ratio(
                parsed,
                project_duration,
            )
        if raw_coverage_ratio < 0.99:
            raise DarkBrollInsufficientRealMediaError(
                "cobertura real insuficiente antes do fechamento: "
                f"{raw_coverage_ratio:.1%} < 99%"
            )
    if project_duration > 0.0:
        parsed = enforce_broll_spacing(
            parsed,
            project_duration,
            max_gap_sec=35.0,
            min_gap_sec=3.0,
            coverage_mode="full" if is_full_cover else "standard",
            preserve_gap_below_sec=(
                0.0 if is_full_cover or project_duration >= 120.0 else 0.25
            ),
        )
    if is_full_cover:
        parsed = _close_full_cover_gaps(parsed, project_duration)
    scene_map = load_scene_map(job)
    repositioned_slots: list[dict[str, Any]] = []
    if avoid_screen_recording and scene_map is not None:
        screen_duration = project_duration
        parsed, _screen_warnings, repositioned_slots = (
            _reposition_placements_out_of_screen(
                parsed,
                scene_map=scene_map,
                duration_sec=screen_duration,
            )
        )
        _overlap_warnings.extend(_screen_warnings)
        if project_duration > 0.0 and not is_full_cover:
            screen_blocked: list[tuple[float, float]] = []
            if scene_map is not None:
                screen_blocked = [
                    (float(segment.start_sec), float(segment.end_sec))
                    for segment in scene_map.segments
                    if segment.is_screen_recording
                    and float(segment.end_sec) > float(segment.start_sec)
                ]
            parsed = enforce_broll_spacing(
                parsed,
                project_duration,
                max_gap_sec=35.0,
                min_gap_sec=3.0,
                coverage_mode="standard",
                blocked_ranges=screen_blocked or None,
                preserve_gap_below_sec=(
                    0.0 if project_duration >= 120.0 else 0.25
                ),
            )
    if any(placement.pip_narrator for placement in parsed):
        resolved_pip: list[BrollPlacement] = []
        pip_face_box_cache: dict[str, list[float]] = {}
        for placement in parsed:
            raw_corner = str(placement.pip_corner or "").strip().lower()
            if placement.pip_narrator and raw_corner in {"", "auto"}:
                corner = choose_safe_pip_corner(
                    scene_map,
                    float(placement.start_sec),
                    float(placement.end_sec),
                    has_bottom_captions=True,
                )
                placement = placement.model_copy(
                    update={"pip_corner": corner}
                )
            placement = _resolve_pip_face_box(
                placement,
                pip_face_box_cache,
            )
            resolved_pip.append(placement)
        parsed = resolved_pip
    if reject_synthetic_media:
        from .providers import is_synthetic_media_metadata

        for placement in parsed:
            local = _resolved_broll_local(placement.local_path, output)
            local_resolved = (
                str(local.resolve())
                if local is not None
                else str(placement.local_path or "")
            )
            catalog_entry = (
                catalog.get(placement.candidate_id)
                if placement.candidate_id
                else None
            )
            catalog_paths: list[object] = []
            catalog_tags: list[object] = []
            catalog_title = ""
            if isinstance(catalog_entry, Mapping):
                catalog_paths.append(catalog_entry.get("local_path"))
                raw_catalog_tags = catalog_entry.get("tags")
                if isinstance(raw_catalog_tags, list):
                    catalog_tags = raw_catalog_tags
                catalog_title = str(catalog_entry.get("title") or "")
            if is_synthetic_media_metadata(
                paths=[
                    placement.local_path,
                    placement.background_image_path,
                    placement.source_url,
                    *catalog_paths,
                ],
                tags=[*placement.tags, *catalog_tags],
                title=placement.title or catalog_title,
            ):
                raise DarkBrollInsufficientRealMediaError(
                    "mídia sintética/fixture bloqueada em timeline Dark: "
                    f"{placement.asset_id or placement.candidate_id}"
                )
            if (
                bool(job.hide_v1)
                and local_resolved
                and local_resolved in hidden_v1_paths
            ):
                raise DarkBrollInsufficientRealMediaError(
                    "V1 oculta não pode ser usada como B-roll: "
                    f"{placement.asset_id or placement.candidate_id}"
                )
    current_broll_keys = [
        str(
            _resolved_broll_local(item.local_path, output)
            or item.local_path
        )
        for item in parsed
    ]
    duplicate_resource = len(set(current_broll_keys)) < len(current_broll_keys)
    cooldown_violation = _broll_cooldown_violation(current_broll_keys)
    should_rebalance = (
        is_full_cover
        or duplicate_resource
        or (
            not reject_duplicates
            and not forbid_any_source_reuse
            and cooldown_violation
        )
    )
    if should_rebalance:
        parsed = _rebalance_full_cover_placements(
            parsed,
            output=output,
            catalog=catalog,
            job_path=job_path,
            source_paths=source_broll_paths_from_job_state(job),
            vault_data_dir=vault_data_dir,
            warnings_out=_overlap_warnings,
            force_balance=is_full_cover or duplicate_resource,
            reject_synthetic_media=reject_synthetic_media,
            forbidden_source_paths=(
                sorted(hidden_v1_paths) if hidden_v1_paths else ()
            ),
        )
    if reject_synthetic_media and is_full_cover and project_duration > 0.0:
        coverage_ratio = _timeline_coverage_ratio(parsed, project_duration)
        if coverage_ratio < 0.99:
            raise DarkBrollInsufficientRealMediaError(
                f"cobertura real insuficiente: {coverage_ratio:.1%} < 99%"
            )
    resolved: list[tuple[BrollPlacement, Path]] = []
    image_promotion_warnings: list[str] = []
    used_image_candidate_ids: set[str] = set()
    used_image_paths: set[str] = set()
    for placement_index, placement in enumerate(parsed):
        placement = _resolve_candidate(placement, catalog)
        if not placement.asset_id:
            raw_id = placement.candidate_id or (f"broll_{placement_index:02d}")
            sanitized = re.sub(r"[^A-Za-z0-9_-]", "-", raw_id).strip("-")[:64]
            placement = placement.model_copy(
                update={"asset_id": sanitized or f"broll_{placement_index:02d}"}
            )
        if not allow_ai_generated:
            from .providers import is_ai_generated_candidate

            _provider_mode = str(placement.provider or "").strip().casefold()
            _probe_provider = (
                "vf_vault"
                if _provider_mode in {"vf_vault", "vault"}
                else placement.provider
            )
            _probe = BrollCandidate(
                candidate_id=placement.candidate_id or placement.asset_id,
                kind=placement.kind,
                provider=_probe_provider,  # type: ignore[arg-type]
                title=placement.title,
                creator=placement.creator,
                license=placement.license,
                source_url=placement.source_url,
                query=placement.query,
            )
            if is_ai_generated_candidate(_probe):
                raise ValueError("broll_ai_generated_blocked")
        local = Path(placement.local_path).expanduser()
        if not local.is_absolute():
            local = output / local
        if not local.is_file() and channel_profile.local_broll_dir:
            fallback = Path(channel_profile.local_broll_dir).expanduser() / local.name
            if fallback.is_file():
                local = fallback
        if not local.is_file():
            raise FileNotFoundError("broll_asset_missing")
        local = local.resolve()
        if reject_synthetic_media:
            from .providers import is_synthetic_media_metadata

            if is_synthetic_media_metadata(
                paths=[
                    local,
                    placement.local_path,
                    placement.background_image_path,
                    placement.source_url,
                ],
                tags=placement.tags,
                title=placement.title,
            ):
                raise DarkBrollInsufficientRealMediaError(
                    "mídia sintética/fixture bloqueada em timeline Dark: "
                    f"{placement.asset_id or placement.candidate_id}"
                )
            if (
                bool(job.hide_v1)
                and str(local) in hidden_v1_paths
            ):
                raise DarkBrollInsufficientRealMediaError(
                    "V1 oculta não pode ser usada como B-roll: "
                    f"{placement.asset_id or placement.candidate_id}"
                )
        placement, local, promotion_warning = _promote_valid_image_placement(
            placement,
            local,
            catalog=catalog,
            output=output,
            used_candidate_ids=used_image_candidate_ids,
            used_paths=used_image_paths,
        )
        if promotion_warning and promotion_warning not in image_promotion_warnings:
            image_promotion_warnings.append(promotion_warning)
        if placement.kind == "image":
            if placement.candidate_id:
                used_image_candidate_ids.add(placement.candidate_id)
            used_image_paths.add(str(local))
        resolved.append((placement, local))
    if resolved:
        diversified = _apply_sequence_diversity(
            [placement for placement, _local in resolved]
        )
        resolved = [
            (placement, local)
            for placement, (_old, local) in zip(
                diversified,
                resolved,
                strict=True,
            )
        ]
    _layout2 = int(getattr(job, "layout_version", 1) or 1) >= 2
    _layout = ensure_project_layout(output) if _layout2 else None
    prepared_dir = _layout.broll_dir if _layout is not None else output / "assets" / "broll"
    prepared_dir.mkdir(parents=True, exist_ok=True)
    assets: list[AssetEntry] = []
    review_items: list[ReviewItem] = []
    warnings: list[str] = [
        *_overlap_warnings,
        *_anchor_warnings,
        *image_promotion_warnings,
    ]
    _seen_sources: dict[str, list[tuple[str, float, float]]] = {}
    _forbidden_source_keys: set[str] = set()
    duplicate_sources: list[str] = []
    for _placement, _local in resolved:
        _keys: list[str] = []
        if _placement.candidate_id:
            _keys.append(f"candidate:{_placement.candidate_id}")
        if _placement.source_url:
            _keys.append(f"url:{_placement.source_url}")
        _keys.append(f"path:{_local.resolve()}")
        if forbid_any_source_reuse:
            _content_hash = _sha256_file(_local)
            if _content_hash:
                _keys.append(f"hash:{_content_hash}")
            if any(key in _forbidden_source_keys for key in _keys):
                raise ValueError("broll_duplicate_source_forbidden")
            _forbidden_source_keys.update(_keys)
        _kind = str(_placement.kind or "").strip().casefold()
        _source_in, _source_dur = _placement_source_window(_placement)
        _duplicate_hit: str | None = None
        for _key in _keys:
            if any(
                _duplicate_windows_conflict(
                    _kind,
                    _source_in,
                    _source_dur,
                    seen_kind,
                    seen_in,
                    seen_dur,
                )
                for seen_kind, seen_in, seen_dur in _seen_sources.get(_key, [])
            ):
                _duplicate_hit = _key
                break
        for _key in _keys:
            _seen_sources.setdefault(_key, []).append(
                (_kind, _source_in, _source_dur)
            )
        if _duplicate_hit is None:
            continue
        if _duplicate_hit.startswith("candidate:"):
            _dup = _duplicate_hit.split(":", 1)[1]
        elif _duplicate_hit.startswith("url:"):
            _dup = _duplicate_hit.split(":", 1)[1]
        else:
            _dup = _local.name
        if _dup not in duplicate_sources:
            duplicate_sources.append(_dup)
        if reject_duplicates:
            raise ValueError(f"broll_duplicate_source_detected: {_dup}")
        _warning = f"broll_duplicate_source_detected: {_dup}"
        if not allow_duplicates and _warning not in warnings:
            warnings.append(_warning)
    used_ids: set[str] = set()
    tasks: list[tuple[BrollPlacement, Path, str]] = [
        (placement, local, _unique_id(placement.asset_id, used_ids))
        for placement, local in resolved
    ]
    progress = TaskProgress(output, "broll_apply", len(tasks))
    progress.update(0, "broll_apply_start")
    cancel_event = threading.Event()
    prepared: dict[int, tuple[AssetEntry, AssetEntry | None, str | None]] = {}

    probe_cache: dict[str, Any] = {}
    probe_lock = threading.Lock()
    prepared_registry: dict[PreparedAssetKey, Path] = {}
    prepared_pending: dict[PreparedAssetKey, threading.Event] = {}
    prepared_lock = threading.Lock()

    def _run_one(
        task_index: int,
        placement: BrollPlacement,
        local: Path,
        asset_id: str,
    ) -> tuple[AssetEntry, AssetEntry | None, str | None]:
        return _prepare_single_placement(
            task_index,
            placement,
            local,
            asset_id=asset_id,
            profile=profile,
            prepared_dir=prepared_dir,
            default_fit_mode=default_fit_mode,
            background_image_path=background_image_path,
            output=output,
            cancel_event=cancel_event,
            progress=progress,
            probe_cache=probe_cache,
            probe_lock=probe_lock,
            prepared_registry=prepared_registry,
            prepared_pending=prepared_pending,
            prepared_lock=prepared_lock,
            shared_cache_dir=shared_cache_dir,
        )

    indexed_tasks = list(enumerate(tasks))
    if len(indexed_tasks) <= 1:
        for task_index, (placement, local, asset_id) in indexed_tasks:
            prepared[task_index] = _run_one(
                task_index,
                placement,
                local,
                asset_id,
            )
    else:
        def _run_indexed(
            item: tuple[int, tuple[BrollPlacement, Path, str]],
        ) -> tuple[int, tuple[AssetEntry, AssetEntry | None, str | None]]:
            task_index, (placement, local, asset_id) = item
            return (
                task_index,
                _run_one(task_index, placement, local, asset_id),
            )

        try:
            _nvenc_active = bool(probe_nvenc().available)
        except Exception:  # noqa: BLE001 - CPU fallback concurrency
            _nvenc_active = False
        _worker_cap = _broll_ffmpeg_worker_cap(nvenc_active=_nvenc_active)
        for task_index, result in run_parallel_ordered(
            indexed_tasks,
            _run_indexed,
            limit=max(1, min(_worker_cap, len(indexed_tasks))),
        ):
            prepared[task_index] = result
    progress.done("broll_apply_done")
    for task_index, (placement, local, asset_id) in enumerate(tasks):
        entry, bg_entry, upscaled_warning = prepared[task_index]
        if upscaled_warning is not None:
            warnings.append(upscaled_warning)
        anchor_word = placement.anchor_word
        anchor_word_sec = placement.anchor_word_sec
        auto_anchored = False
        if (
            transcript is not None
            and not anchor_word
            and not placement.anchor_phrase
            and anchor_word_sec is None
        ):
            for sentence in transcript.sentences:
                if not (
                    (sentence.edited_start_sec <= placement.start_sec < sentence.edited_end_sec)
                    or (
                        sentence.edited_start_sec < placement.end_sec
                        and sentence.edited_end_sec > placement.start_sec
                    )
                ):
                    continue
                picked = _pick_anchor_word(
                    sentence,
                    window=(
                        float(placement.start_sec),
                        float(placement.end_sec),
                    ),
                )
                if picked is not None:
                    anchor_word = picked.word
                    anchor_word_sec = min(
                        max(
                            float(picked.edited_start_sec),
                            float(placement.start_sec),
                        ),
                        float(placement.end_sec),
                    )
                    auto_anchored = True
                    break
        covered_text = placement.covered_text
        if not covered_text and transcript is not None:
            covered_text = " ".join(
                word.word
                for sentence in transcript.sentences
                for word in sentence.words
                if word.edited_start_sec < placement.end_sec
                and word.edited_end_sec > placement.start_sec
            )
        has_anchor = bool(anchor_word or placement.anchor_phrase) or anchor_word_sec is not None
        if not has_anchor:
            lead_actual = 0.0
        elif anchor_word_sec is not None:
            raw_lead = max(
                0.0,
                float(anchor_word_sec) - float(placement.start_sec),
            )
            if auto_anchored:
                raw_lead = min(MAX_ANCHOR_LEAD_SEC, raw_lead)
            lead_actual = round(raw_lead, 3)
        else:
            lead_actual = round(
                max(
                    0.0,
                    min(
                        MAX_ANCHOR_LEAD_SEC,
                        float(placement.anchor_lead_sec),
                    ),
                ),
                3,
            )
        resolved_meta: dict[str, object] = {
            "motion": placement.motion,
            "fit_mode": str(entry.meta.get("fit_mode") or "cover"),
            "candidate_id": str(placement.candidate_id or ""),
            "anchor_word": str(anchor_word or ""),
            "anchor_word_sec": (float(anchor_word_sec) if anchor_word_sec is not None else None),
            "anchor_lead_sec": lead_actual,
        }
        entry = entry.model_copy(update={"meta": {**entry.meta, **resolved_meta}})
        if bg_entry is not None:
            bg_entry = bg_entry.model_copy(
                update={
                    "meta": {
                        **bg_entry.meta,
                        **resolved_meta,
                        "fit_mode": str(bg_entry.meta.get("fit_mode") or resolved_meta["fit_mode"]),
                    }
                }
            )
            assets.append(bg_entry)
        assets.append(entry)
        alternatives = placement.alternatives or _catalog_alternatives(placement, catalog)
        review_items.append(
            ReviewItem(
                asset_id=asset_id,
                kind=placement.kind,
                local_path=entry.path,
                start_sec=placement.start_sec,
                end_sec=placement.end_sec,
                spoken_context=placement.spoken_context
                or _spoken_context_for(transcript, placement.start_sec),
                title=placement.title or local.stem,
                note=f"motion={placement.motion}",
                creator=placement.creator,
                license=placement.license,
                license_version=placement.license_version,
                provider=placement.provider,
                source_url=_clean_source_url(placement.source_url),
                motion=placement.motion,
                candidate_id=placement.candidate_id,
                anchor_word=anchor_word,
                anchor_word_sec=anchor_word_sec,
                covered_text=covered_text,
                alternatives=alternatives,
            )
        )
    kdenlive_path, stage_path = resolve_target_kdenlive_path(
        output,
        job,
        project_name=project_name,
        stage="broll",
    )
    if project_name:
        stage_path = None
    applied_video_paths: list[str] = []
    for asset in assets:
        if asset.kind != "video" or not asset.approved:
            continue
        raw_asset_path = Path(asset.path).expanduser()
        if not raw_asset_path.is_absolute():
            raw_asset_path = output / raw_asset_path
        if not raw_asset_path.is_file():
            continue
        resolved_path = str(raw_asset_path.resolve())
        if resolved_path not in applied_video_paths:
            applied_video_paths.append(resolved_path)
    asset_timings = {
        asset.asset_id: asset.meta["timing"]
        for asset in assets
        if isinstance(asset.meta.get("timing"), dict)
    }
    pip_assets = [asset.asset_id for asset in assets if bool(asset.meta.get("pip_narrator"))]
    manifest = StageManifest(
        stage="broll",
        base_video=job.base_video or job.source_video,
        assets=assets,
        kdenlive_path="" if defer_compile else str(kdenlive_path.resolve()),
        created_at_utc=datetime.now(UTC).isoformat(),
        meta={
            "applied_video_paths": applied_video_paths,
            "asset_timings": asset_timings,
            "timings": asset_timings,
            "pip_assets": pip_assets,
            "pip_mode": normalized_pip_mode,
            "full_cover": is_full_cover,
            "repositioned_slots": repositioned_slots,
        },
    )
    manifest_path = (
        _layout.manifests_dir / "broll.json"
        if _layout is not None
        else output / "manifests" / "broll.json"
    )
    if defer_compile:
        write_json_atomic(manifest_path, manifest)
    else:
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
    for asset in assets:
        if not asset.approved:
            continue
        try:
            vault_id = int(asset.meta.get("vault_asset_id") or 0)
        except (TypeError, ValueError):
            vault_id = 0
        if vault_id > 0:
            media_type = (
                asset.kind if asset.kind in {"video", "image"} else "image"
            )
            vault_media_types.setdefault(vault_id, media_type)
            if vault_id not in vault_asset_ids:
                vault_asset_ids.append(vault_id)
    if (
        record_vault_use
        and vault_asset_ids
        and vault_adapter.vault_available()
    ):
        resolved_vault_data_dir = _resolve_broll_vault_data_dir(
            vault_data_dir,
            job_path=job_path,
            catalog=catalog,
        )
        _vault_dir_configured = bool(
            (vault_data_dir is not None and str(vault_data_dir).strip())
            or str(os.environ.get("VF_VAULT_DATA_DIR") or "").strip()
            or _job_vault_data_dir_candidates(job_path)
            or _catalog_vault_data_dir_candidates(catalog)
        )
        if _vault_dir_configured:
            valid_vault_ids, _missing_vault_ids = _filter_active_vault_ids(
                vault_asset_ids,
                resolved_vault_data_dir,
            )
        else:
            valid_vault_ids = list(vault_asset_ids)
        diagnostics = (
            f"vault_data_dir={resolved_vault_data_dir}; "
            f"asset_ids={vault_asset_ids}"
        )
        if valid_vault_ids:
            try:
                vault_adapter.record_use(
                    valid_vault_ids,
                    media_types=vault_media_types,
                    data_dir=resolved_vault_data_dir,
                    runner=vault_runner,  # type: ignore[arg-type]
                )
            except Exception as exc:  # noqa: BLE001 - best-effort Vault warning
                code = str(
                    getattr(exc, "code", "")
                    or type(exc).__name__
                )
                warnings.append(
                    f"vault_record_use_failed: {code} "
                    f"({diagnostics})"
                )
    if ingest_external_to_vault:
        try:
            _ingest_external_placements_to_vault(
                resolved,
                vault_data_dir=vault_data_dir,
                vault_runner=vault_runner,
                warnings_out=warnings,
            )
        except Exception as exc:  # noqa: BLE001 - best-effort ingest warning
            code = str(getattr(exc, "code", "") or type(exc).__name__)
            warnings.append(f"vault_ingest_external_failed:{code}")
    if not defer_compile:
        try:
            record_stage_metric(
                output,
                "broll",
                time.perf_counter() - _apply_started,
                {"placement_count": len(assets)},
            )
        except Exception as exc:  # noqa: BLE001 - reported in warnings
            warnings.append(f"run_metrics_failed: {type(exc).__name__}")
    review_path: Path | None = None
    if generate_review_html:
        review_path = build_review_html(
            output,
            review_items,
            output_name=(
                "_dados/revisao/review_broll.html" if _layout is not None else "review_broll.html"
            ),
            title="vf-broll — Revisão de B-roll",
        )
    return BrollApplyResult(
        output_dir=str(output.resolve()),
        kdenlive_path="" if defer_compile else str(kdenlive_path.resolve()),
        manifest_path=str(manifest_path.resolve()),
        review_html_path=(str(review_path.resolve()) if review_path is not None else ""),
        job_state_path=str(job_path.resolve()),
        placement_count=len(assets),
        approved_count=sum(1 for asset in assets if asset.approved),
        warnings=warnings,
        duplicate_sources=duplicate_sources,
        applied_video_paths=applied_video_paths,
    )


def _placements_from_manifest(
    manifest: StageManifest,
    catalog: dict[str, dict[str, Any]],
    profile: KdenliveProfile,
) -> list[BrollPlacement]:
    """Rebuild placements from persisted broll manifest assets."""
    fps = profile.fps_num / max(1, profile.fps_den)
    by_local: dict[str, str] = {}
    by_source: dict[str, str] = {}
    for candidate_id, entry in catalog.items():
        local = str(entry.get("local_path") or "")
        if local:
            by_local[local] = candidate_id
        source_url = str(entry.get("source_url") or "")
        if source_url:
            by_source.setdefault(source_url, candidate_id)
    asset_ids = {asset.asset_id for asset in manifest.assets}
    placements: list[BrollPlacement] = []
    for asset in manifest.assets:
        if asset.asset_id.endswith("_bg") and (asset.asset_id[:-3] in asset_ids):
            continue
        meta = asset.meta or {}
        motion = str(meta.get("motion") or "zoom_in")
        if motion not in {
            "zoom_in",
            "zoom_out",
            "pan_left",
            "pan_right",
            "tilt_up",
            "tilt_down",
            "diagonal_kb",
            "slide_in_right",
            "slide_in_bottom",
            "static",
        }:
            motion = "zoom_in"
        transition_in = str(meta.get("transition_in") or "")
        if transition_in not in {"", "cut", "fade", "slide_right", "slide_up"}:
            transition_in = ""
        transition_out = str(meta.get("transition_out") or "")
        if transition_out not in {"", "cut", "fade", "slide_right", "slide_up"}:
            transition_out = ""
        transition = str(meta.get("transition") or "auto")
        if transition not in {"auto", "fade", "cut"}:
            transition = "auto"
        candidate_id = by_local.get(asset.path) or by_source.get(asset.source_url or "", "") or ""
        pip_narrator_value = bool(meta.get("pip_narrator", False))
        raw_pip_corner = meta.get("pip_corner")
        placement = BrollPlacement(
            asset_id=asset.asset_id,
            candidate_id=candidate_id,
            local_path=asset.path,
            kind="image" if asset.kind == "image" else "video",
            start_sec=float(asset.start_sec),
            end_sec=float(asset.end_sec),
            motion=motion,  # type: ignore[arg-type]
            fade_in_sec=(int(meta.get("video_fade_in_frames") or 0) / fps),
            fade_out_sec=(int(meta.get("video_fade_out_frames") or 0) / fps),
            transition=transition,  # type: ignore[arg-type]
            transition_in=transition_in,  # type: ignore[arg-type]
            transition_out=transition_out,  # type: ignore[arg-type]
            z_hint=int(asset.z_hint),
            approved=bool(asset.approved),
            provider=asset.provider,
            creator=asset.creator,
            license=asset.license,
            license_version=asset.license_version,
            source_url=asset.source_url,
            pip_narrator=pip_narrator_value,
            pip_corner=str(raw_pip_corner or "bottom_right"),
            pip_source_path=str(meta.get("pip_source_path") or ""),
            pip_face_box=(
                [float(value) for value in raw_face_box]
                if isinstance(
                    (raw_face_box := meta.get("pip_face_box")), list
                )
                else None
            ),
            peak_frame_ms=int(
                meta.get("peak_frame_ms")
                or (
                    meta.get("timing", {}).get("peak_frame_ms", 0)
                    if isinstance(meta.get("timing"), dict)
                    else 0
                )
                or 0
            ),
            has_alpha=bool(meta.get("has_alpha", False)),
            vault_asset_id=int(meta.get("vault_asset_id") or 0),
            tags=[
                str(tag)
                for tag in (meta.get("tags") if isinstance(meta.get("tags"), list) else [])
            ],
            use_vault_broll=bool(meta.get("use_vault_broll", False)),
        )
        if (
            pip_narrator_value
            and "pip_corner" in meta
            and str(raw_pip_corner or "").strip().lower() in {"", "auto"}
        ):
            placement = placement.model_copy(update={"pip_corner": "auto"})
        placements.append(placement)
    return placements


def apply_broll_review_overrides(
    job_state_path: Path | str,
    overrides_path: Path | str,
    output_dir: Path | str,
    *,
    theme: str = "",
    compile_kdenlive: bool = True,
    refresh_downstream: bool = True,
) -> dict[str, Any]:
    """Reapply review overrides in one step (compile+validate+dash).

    Reads the persisted ``manifests/broll.json`` items, applies the
    ``review_overrides.json`` diff (candidate/local swap, approved,
    motion, window), re-runs the apply, validates the final project
    (refreshing ``CREDITS.md``) and regenerates the dashboard.
    """
    _ = theme
    _ = compile_kdenlive
    job_path = Path(job_state_path).expanduser().resolve()
    job = read_json_model(job_path, JobState)
    raw_manifest = (job.manifests or {}).get("broll")
    if not raw_manifest:
        raise FileNotFoundError("broll_manifest_missing")
    manifest_path = _resolve_path(job_path.parent, raw_manifest)
    if not manifest_path.is_file():
        raise FileNotFoundError("broll_manifest_missing")
    manifest = read_json_model(manifest_path, StageManifest)
    output = Path(output_dir)
    base = _load_base_timeline(job, job_path)
    catalog = _load_broll_catalogs(output, job_path)
    placements = _placements_from_manifest(manifest, catalog, base.profile)
    overridden = _apply_review_overrides(placements, Path(overrides_path))
    result = apply_broll_project(
        output_dir=output,
        placements=overridden,
        job_state_path=job_path,
    )
    downstream_refresh: dict[str, Any] | None = None
    result_job_path = Path(result.job_state_path)
    try:
        updated_job = read_json_model(result_job_path, JobState)
    except Exception:  # noqa: BLE001 - stale marking is best-effort
        updated_job = None
    if updated_job is not None:
        newly_stale = [
            stage for stage in ("audio", "captions") if stage in (updated_job.manifests or {})
        ]
        merged_stale = list(dict.fromkeys([*(updated_job.stale_stages or []), *newly_stale]))
        if merged_stale != list(updated_job.stale_stages or []):
            write_json_atomic(
                result_job_path,
                updated_job.model_copy(update={"stale_stages": merged_stale}),
            )
    if refresh_downstream:
        downstream_refresh = refresh_downstream_stages(result_job_path)
    validation = validate_final_project(Path(result.kdenlive_path), Path(result.job_state_path))
    dashboard = build_project_dashboard_html(output, job_state_path=Path(result.job_state_path))
    return {
        "ok": True,
        "kdenlive_path": result.kdenlive_path,
        "credits_path": str(validation.get("credits_path") or (output / "CREDITS.md").resolve()),
        "dashboard_path": str(dashboard.resolve()),
        "validation_ok": bool(validation.get("ok")),
        "applied_count": sum(1 for placement in overridden if placement.approved),
        "downstream_refresh": downstream_refresh,
    }


def render_broll_kdenlive(
    kdenlive_path: Path,
    output_mp4_path: Path | None = None,
    *,
    mode: Literal["preview", "final"] = "final",
    use_nvenc: bool = True,
    auto_suffix_if_locked: bool = True,
) -> MeltRenderResult:
    """Render a B-roll .kdenlive to MP4 explicitly through melt."""
    project = Path(kdenlive_path)
    output = Path(output_mp4_path) if output_mp4_path is not None else project.with_suffix(".mp4")
    return render_kdenlive_mp4(
        project,
        output,
        mode=mode,
        use_nvenc=use_nvenc,
        auto_suffix_if_locked=auto_suffix_if_locked,
    )
