"""Sequential worker orchestration for VideoFlow Studio.

Every external worker is called through strict CLI JSON
(``vf_core.cli_bridge.run_worker_json``). This module never imports a sibling
package; it only composes ``vf_core`` contracts/helpers and worker CLIs.
"""

from __future__ import annotations

import hashlib
import importlib.util
import inspect
import json
import math
import os
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
import xml.etree.ElementTree as ET
from collections.abc import Callable, Iterator, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, nullcontext
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from pydantic import ValidationError

from vf_core import __version__ as vf_core_version
from vf_core import cli_bridge as _cli_bridge
from vf_core.contracts import (
    AspectPreset,
    DecupEngine,
    DecupProfile,
    EditedTranscript,
    JobState,
    MediaInputSpec,
    StageManifest,
    VaultEnumCatalog,
    read_json_model,
    safe_area_for,
    write_json_atomic,
)
from vf_core.decup_protocol import DecupHealth, DecupRequest, DecupResult
from vf_core.edit_plan import EditPlan
from vf_core.env import load_workspace_env, user_env_path
from vf_core.envelope import (
    BaseTimeline,
    canonical_final_kdenlive_path,
    compile_envelope_kdenlive,
    strip_final_suffix,
)
from vf_core.face_framing import detect_face_anchor
from vf_core.ffmpeg import (
    CoreMediaError,
    kill_process_tree,
    probe_media,
    probe_webm_has_alpha,
)
from vf_core.golden_benchmark import (
    build_decup_comparison,
    golden_from_value,
    render_decup_comparison_html,
)
from vf_core.kdenlive import KdenliveProfile, KdenliveTrackSpec, validate_kdenlive_file
from vf_core.mcp_common import base_media_health
from vf_core.melt import find_melt, render_kdenlive_mp4
from vf_core.multi_source import (
    attach_auxiliary_inputs,
    build_multi_source_timeline,
    build_narrator_pip_entry,
    merge_media_inputs,
)
from vf_core.parallel import bounded_worker_count, run_parallel_ordered
from vf_core.profiles import ChannelProfile, load_channel_profile
from vf_core.qa_sheet import (
    extract_thumbnail_candidates,
    generate_qa_contact_sheet,
)
from vf_core.recipe_spec import RecipeSpec, RecipeSpecError, load_recipe_spec
from vf_core.scene_map import build_scene_map_cached
from vf_core.validator import validate_final_project, validate_pre_finalize
from vf_core.vault_client import VaultAdapter, resolve_vault_data_dir
from vf_core.video_cache import (
    compute_video_fingerprint,
    is_shared_cache_disabled,
    resolve_shared_media_pool,
    video_cache_dir_name,
)
from vf_core.workspace import (
    build_project_dashboard_html,
    build_youtube_upload_md,
    ensure_project_layout,
    resolve_or_copy_job_state,
    transactional_stage,
)

from . import __version__
from .models import (
    FIXED_STAGE_ORDER,
    RunSummary,
    StudioDecupEngine,
    StudioRunReport,
    StudioRunSpec,
)
from .plan_translator import (
    _KEYS_DOCK,
    _KEYS_SFX_CATEGORY,
    DEFAULT_MIN_FREE_GB_REAL,
    DEFAULT_MIN_FREE_GB_SYNTHETIC,
    is_dark_broll_recipe,
    preflight_studio_run,
    recipe_full_broll_coverage,
    resolve_mograph_template,
    to_audio_payload,
    to_broll_payload,
    to_captions_payload,
    to_mograph_payload,
    validate_plan_preflight,
)

WorkerRunner = Callable[..., dict[str, Any]]

_ORIGINAL_RUN_WORKER_JSON = _cli_bridge.run_worker_json
# Module-level alias kept as a patch point for tests (hf_core bridge also works).
run_worker_json = _ORIGINAL_RUN_WORKER_JSON

_ENGINE_WORKER: dict[DecupEngine, tuple[str, str]] = {
    "vf_cut": ("vf-cut", "vf-cut"),
    "vf_decup": ("vf-decup", "vf-decup"),
}

_WORKER_MODULES: dict[str, str] = {
    "vf-cut": "vf_cut.cli",
    "vf-decup": "vf_decup.cli",
    "vf-vault": "vf_vault.cli",
    "vf-planner": "vf_planner.cli",
    "vf-mograph": "vf_mograph.cli",
    "vf-broll": "vf_broll.cli",
    "vf-audio": "vf_audio.cli",
    "vf-captions": "vf_captions.cli",
    "vf-shorts": "vf_shorts.cli",
}

_STAGE_MARKERS: dict[str, tuple[str, ...]] = {
    "decup": ("decup", "cut"),
    "plan": ("plan",),
    "broll": ("broll",),
    "mograph": ("mograph", "motion"),
    "audio": ("audio",),
    "captions": ("captions",),
    "shorts": ("shorts",),
    "finalize": ("finalize", "final"),
}

_MOGRAPH_DOCKS = _KEYS_DOCK
_SFX_CATEGORIES = _KEYS_SFX_CATEGORY

_MANIFEST_STAGE_KEY = {
    "broll": "broll",
    "mograph": "motion",
    "audio": "audio",
    "captions": "captions",
}

_CACHE_FILE_FIELDS: dict[str, str] = {
    "base_timeline_path": "base_timeline.json",
    "edited_transcript_path": "edited_transcript.json",
    "source_transcript_path": "source_transcript.json",
    "audio_envelope_path": "audio_envelope.json",
    "scene_map_path": "scene_map.json",
    "cut_aligned_words_path": "aligned_words.json",
}

_CACHE_FIELD_BY_FILE = {value: key for key, value in _CACHE_FILE_FIELDS.items()}

_ASPECT_DIMENSIONS: dict[str, tuple[int, int]] = {
    "landscape_16_9": (1920, 1080),
    "portrait_9_16": (1080, 1920),
    "square_1_1": (1080, 1080),
}

_VIDEO_EXTENSIONS = {".mp4", ".mkv", ".mov", ".webm", ".avi", ".m4v"}

_VAULT_PROVIDERS = frozenset({"vf_vault", "vault", "local", "approved"})
_SUMMARY_COUNT_KEYS = (
    "cuts",
    "broll_vault",
    "broll_external",
    "mograph",
    "captions_chunks",
    "sfx",
    "music",
)
_CACHE_STAT_BUCKETS = ("decup", "mograph", "vault")
_CATALOG_ENUM_CACHE_LIMIT = 64
_MEDIA_PROBE_CACHE_LIMIT = 512


def _bounded_cache_put(
    cache: dict[Any, Any],
    key: Any,
    value: Any,
    limit: int,
) -> None:
    cache.pop(key, None)
    cache[key] = value
    while len(cache) > limit:
        cache.pop(next(iter(cache)), None)


def _empty_cache_stats() -> dict[str, dict[str, int]]:
    return {
        bucket: {"hits": 0, "misses": 0}
        for bucket in _CACHE_STAT_BUCKETS
    }


def _normalize_cache_stats(raw: object) -> dict[str, dict[str, int]]:
    stats = _empty_cache_stats()
    if not isinstance(raw, Mapping):
        return stats
    for bucket in _CACHE_STAT_BUCKETS:
        entry = raw.get(bucket)
        if not isinstance(entry, Mapping):
            continue
        for field in ("hits", "misses"):
            value = entry.get(field)
            if (
                isinstance(value, (int, float))
                and not isinstance(value, bool)
                and value >= 0
            ):
                stats[bucket][field] = int(value)
    return stats


def _aggregate_cache_stats_summaries(
    summaries: Sequence[RunSummary],
) -> dict[str, dict[str, int]]:
    stats = _empty_cache_stats()
    for summary in summaries:
        normalized = _normalize_cache_stats(summary.cache_stats)
        for bucket in _CACHE_STAT_BUCKETS:
            for field in ("hits", "misses"):
                stats[bucket][field] += normalized[bucket][field]
    return stats


def _report_cache_stats(report: StudioRunReport) -> dict[str, dict[str, int]]:
    artifacts = report.artifacts if isinstance(report.artifacts, Mapping) else {}
    return _normalize_cache_stats(artifacts.get("cache_stats"))
_SUMMARY_ARTIFACT_KEYS = (
    "kdenlive_path",
    "preview_mp4_path",
    "qa_contact_sheet_path",
    "dashboard_path",
    "ab_benchmark_html_path",
)
_VAULT_FIX_HINT = (
    "Abra videoflow.bat vault-ui (http://127.0.0.1:64011) para importar/aprovar "
    "mídia no Vault ou use uma pasta local aprovada."
)
_MELT_FIX_HINT = (
    "Instale Kdenlive/melt ou defina VF_MELT_PATH; o .kdenlive validado "
    "funciona sem melt (render e QA sheet ficam opcionais)."
)
_PLAYWRIGHT_FIX_HINT = (
    "Instale Playwright/Chromium no ambiente do workspace "
    "(uv run --project packages/vf-mograph playwright install chromium)."
)
_FFMPEG_FIX_HINT = "Instale FFmpeg/ffprobe e garanta ambos no PATH."
_DECUP_ENGINE_FIX_HINT = (
    "Verifique o pacote do motor e rode `uv run --project packages/vf-orchestrator "
    "vf-studio doctor` para os detalhes."
)
_DISK_FREE_MIN_GB = 5.0
_DISK_SPACE_FIX_HINT = "Libere espaço ou execute videoflow.bat clean"
STAGE_TIMEOUT_DEFAULTS_SEC: dict[str, float] = {
    "decup": 600.0,
    "plan": 180.0,
    "broll": 180.0,
    "mograph": 180.0,
    "audio": 90.0,
    "captions": 90.0,
    "shorts": 90.0,
    "finalize": 90.0,
}
STAGE_TIMEOUTS_SEC = STAGE_TIMEOUT_DEFAULTS_SEC
_STAGE_TIMEOUT_DEFAULT_SEC = STAGE_TIMEOUT_DEFAULTS_SEC
_BROLL_API_KEY_ENV_VARS: dict[str, str] = {
    "pexels": "PEXELS_API_KEY",
    "pixabay": "PIXABAY_API_KEY",
    "unsplash": "UNSPLASH_ACCESS_KEY",
    "coverr": "COVERR_API_KEY",
}
_BROLL_API_PROVIDERS = ("pexels", "pixabay", "unsplash", "coverr")
_BROLL_API_NAMES = (
    "pexels",
    "pixabay",
    "unsplash",
    "coverr",
    "freesound",
    "jamendo",
)
_BROLL_SOURCES_FIX_HINT = (
    "Adicione vídeos/imagens aprovados no vf-vault (videoflow.bat vault-ui) "
    "ou configure PEXELS_API_KEY, PIXABAY_API_KEY, UNSPLASH_ACCESS_KEY ou "
    "COVERR_API_KEY."
)


def _default_worker_runner(
    command: Sequence[str],
    *,
    cwd: Path | None = None,
    timeout_sec: float = 600.0,
    env_extra: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Default CLI JSON bridge; honors monkeypatch on either patch point."""
    runner = run_worker_json
    if runner is _ORIGINAL_RUN_WORKER_JSON:
        runner = _cli_bridge.run_worker_json
    return _call_runner(
        runner,
        command,
        cwd=Path(cwd) if cwd is not None else Path.cwd(),
        timeout_sec=timeout_sec,
        env_extra=env_extra,
    )


def _call_runner(
    runner: WorkerRunner,
    command: Sequence[str],
    *,
    cwd: Path,
    timeout_sec: float,
    env_extra: Mapping[str, str] | None = None,
    require_dict: bool = True,
) -> Any:
    try:
        signature = inspect.signature(runner)
    except (TypeError, ValueError):
        signature = None
    if signature is not None:
        params = signature.parameters
        accepts_kwargs = any(
            parameter.kind == inspect.Parameter.VAR_KEYWORD
            for parameter in params.values()
        )
        kwargs: dict[str, Any] = {}
        if accepts_kwargs or "cwd" in params:
            kwargs["cwd"] = cwd
        if accepts_kwargs or "timeout_sec" in params:
            kwargs["timeout_sec"] = timeout_sec
        if env_extra is not None and (accepts_kwargs or "env_extra" in params):
            kwargs["env_extra"] = env_extra
        payload = runner(command, **kwargs)
    else:
        try:
            payload = runner(
                command,
                cwd=cwd,
                timeout_sec=timeout_sec,
                env_extra=env_extra,
            )
        except TypeError:
            payload = runner(command)
    if require_dict and not isinstance(payload, dict):
        raise _cli_bridge.WorkerBridgeError("invalid_worker_json")
    return payload


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _emit_progress(quiet: bool, message: str) -> None:
    if quiet:
        return
    print(message, file=sys.stderr, flush=True)


def default_workspace_root() -> Path:
    override = os.environ.get("VF_WORKSPACE_ROOT", "").strip()
    if override:
        return Path(override).expanduser().resolve()
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "packages" / "vf-core").is_dir():
            return parent
    cwd = Path.cwd().resolve()
    if (cwd / "packages" / "vf-core").is_dir():
        return cwd
    return here.parents[4]


DARK_BROLL_INSUFFICIENT_ERROR_CODE = "dark_broll_insufficient_real_media"
DARK_BROLL_INSUFFICIENT_FIX_HINT = (
    "Aprove B-rolls no vf-vault ou configure as chaves de API "
    "com videoflow.bat apis."
)
_SYNTHETIC_BROLL_PATH_MARKERS = (
    "synthetic_fixtures",
    "showcase_fixtures",
    "generated_broll",
    "seed_broll_",
    "vault_clip_",
    "broll_photo_",
    "/seed_media/",
)
_SYNTHETIC_BROLL_TAG_VALUES = frozenset(
    {"synthetic", "generated", "fixture", "placeholder"}
)
_SYNTHETIC_BROLL_SOURCE_TYPES = frozenset(
    {"synthetic", "generated", "fixture", "placeholder"}
)


def _is_synthetic_broll_path(raw: object) -> bool:
    text = str(raw or "").strip().replace("\\", "/")
    if not text:
        return False
    lowered = f"/{text.casefold().lstrip('/')}"
    return any(marker in lowered for marker in _SYNTHETIC_BROLL_PATH_MARKERS)


def _is_synthetic_broll_payload(payload: Mapping[str, Any]) -> bool:
    source_type = (
        str(payload.get("source_type") or payload.get("origin") or "")
        .strip()
        .casefold()
    )
    if source_type in _SYNTHETIC_BROLL_SOURCE_TYPES:
        return True
    for key in (
        "is_synthetic",
        "synthetic",
        "is_generated",
        "generated",
        "is_fixture",
        "fixture",
    ):
        if payload.get(key) is True:
            return True
    raw_tags = payload.get("tags")
    tags = (
        list(raw_tags)
        if isinstance(raw_tags, (list, tuple))
        else ([raw_tags] if raw_tags else [])
    )
    for tag in tags:
        normalized = str(tag or "").strip().casefold()
        if normalized in {"tipo:synthetic", "source:synthetic"}:
            return True
        if normalized.split(":", 1)[-1].strip() in _SYNTHETIC_BROLL_TAG_VALUES:
            return True
    for key in (
        "local_path",
        "download_url",
        "source_url",
        "file_path",
        "path",
    ):
        if _is_synthetic_broll_path(payload.get(key)):
            return True
    title = (
        str(payload.get("title") or payload.get("name") or "")
        .strip()
        .casefold()
    )
    if title.startswith(("showcase seed ", "vault showcase ", "testsrc")):
        return True
    return "testsrc" in title or "test pattern" in title


def _broll_placements_coverage_ratio(
    placements: Sequence[Mapping[str, Any]],
    duration_sec: float,
) -> float:
    duration = max(0.0, float(duration_sec or 0.0))
    if duration <= 0.0:
        return 1.0
    intervals: list[tuple[float, float]] = []
    for item in placements:
        try:
            start = max(0.0, min(duration, float(item.get("start_sec") or 0.0)))
            end = max(0.0, min(duration, float(item.get("end_sec") or 0.0)))
        except (TypeError, ValueError):
            continue
        if end > start:
            intervals.append((start, end))
    intervals.sort()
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


def _dark_broll_insufficient_failure(detail: str = "") -> StageFailure:
    message = detail or (
        "mídia real insuficiente para B-roll Dark; aprove assets no Vault "
        "ou configure APIs de B-roll"
    )
    return StageFailure(
        "broll",
        DARK_BROLL_INSUFFICIENT_ERROR_CODE,
        message,
        details={"fix_hint": DARK_BROLL_INSUFFICIENT_FIX_HINT},
    )


class StageFailure(RuntimeError):
    """Structured fail-closed error raised by an orchestrator stage."""

    def __init__(
        self,
        stage: str,
        code: str,
        message: str = "",
        *,
        details: Mapping[str, Any] | None = None,
    ) -> None:
        self.stage = stage
        self.code = code
        self.message = message or code
        self.details = dict(details or {})
        super().__init__(f"{stage}: {code}: {self.message}")


def _slug_asset_id(raw: str, fallback: str) -> str:
    cleaned = "".join(
        character if character.isalnum() or character in "-_" else "_"
        for character in str(raw or "").strip()
    ).strip("_")
    return (cleaned or fallback)[:64]


def _valid_source_url(raw: object) -> str:
    value = str(raw or "").strip()
    if not value:
        return ""
    if value.split() != [value]:
        return ""
    if not value.startswith(("http://", "https://")):
        return ""
    if "..." in value:
        return ""
    return value


def _payload_warnings(payload: Mapping[str, Any]) -> list[str]:
    raw = payload.get("warnings")
    if not isinstance(raw, list):
        return []
    return [str(item) for item in raw if isinstance(item, (str, int, float))]


def _playwright_available() -> bool:
    try:
        return importlib.util.find_spec("playwright") is not None
    except (ImportError, ValueError):
        return False


def _dedupe_strings(values: Any) -> list[str]:
    output: list[str] = []
    seen: set[str] = set()
    for value in values or []:
        text = str(value).strip()
        if text and text not in seen:
            seen.add(text)
            output.append(text)
    return output


_WARNING_STAGE_PREFIXES = (
    "broll",
    "decup",
    "mograph",
    "motion",
    "audio",
    "captions",
    "shorts",
    "plan",
    "finalize",
    "pipeline",
    "vault",
)


def _normalize_prefixed_warning(text: str) -> str:
    cleaned = str(text or "").strip()
    if not cleaned:
        return ""
    if cleaned.startswith(
        ("decup_convergence_warning:", "decup_best_effort_continued:")
    ):
        return cleaned
    if cleaned.startswith("pipeline:"):
        remainder = cleaned[len("pipeline:") :].strip()
        if ":" in remainder:
            cleaned = remainder
    first, separator, rest = cleaned.partition(":")
    for stage in _WARNING_STAGE_PREFIXES:
        prefix = f"{stage}_"
        if first.startswith(prefix) and len(first) > len(prefix):
            cleaned = (
                f"{stage}:{first[len(prefix):]}"
                f"{separator}{rest}"
            )
            break
    for _ in range(4):
        head, separator, tail = cleaned.partition(":")
        if not separator or not head or not tail:
            break
        duplicated_prefix = f"{head}_"
        repeated_colon_prefix = f"{head}:"
        if tail.startswith(duplicated_prefix):
            cleaned = f"{head}:{tail[len(duplicated_prefix) :]}"
            continue
        if tail.startswith(repeated_colon_prefix):
            cleaned = f"{head}:{tail[len(repeated_colon_prefix) :]}"
            continue
        break
    return cleaned


def _dedupe_prefixed_warnings(values: Any) -> list[str]:
    """Normalize duplicated warning prefixes and dedupe in stable order."""
    output: list[str] = []
    seen: set[str] = set()
    for value in values or []:
        normalized = _normalize_prefixed_warning(str(value))
        if normalized and normalized not in seen:
            seen.add(normalized)
            output.append(normalized)
    return output


MAX_RUN_SUMMARY_WARNINGS = 100

_WARNING_P0_TOKENS = (
    "p0",
    "critical",
    "fatal",
    "error",
    "failed",
    "failure",
    "blocking",
    "blocked",
    "verify_passed_false",
    "validation_failed",
    "stage_failed",
)
_WARNING_P1_TOKENS = (
    "p1",
    "missing",
    "invalid",
    "unavailable",
    "unfilled",
    "exceeded",
    "duplicate",
    "repeated",
    "desert",
    "micro_flash",
    "micro_sliver",
    "incomplete",
    "mismatch",
)


def _summary_warning_priority(text: str) -> int:
    folded = str(text or "").casefold()
    if folded.startswith("error_detail:"):
        return 0
    if any(token in folded for token in _WARNING_P0_TOKENS):
        return 0
    if any(token in folded for token in _WARNING_P1_TOKENS):
        return 1
    return 2


def _prepare_summary_warnings(
    values: Any,
    *,
    cap: int = MAX_RUN_SUMMARY_WARNINGS,
) -> list[str]:
    """Dedupe, prioritize P0/P1/errors and cap only after deduplication."""
    normalized = _dedupe_prefixed_warnings(values)
    filtered = [
        item for item in normalized if item != "warnings_truncated_count"
    ]
    indexed = list(enumerate(filtered))
    ordered = [
        text
        for _index, text in sorted(
            indexed,
            key=lambda pair: (_summary_warning_priority(pair[1]), pair[0]),
        )
    ]
    limit = max(1, int(cap or MAX_RUN_SUMMARY_WARNINGS))
    if len(ordered) <= limit:
        return ordered
    return ordered[: limit - 1] + ["warnings_truncated_count"]


def _report_error_warning_lines(report: StudioRunReport) -> list[str]:
    if report.ok:
        return []
    lines: list[str] = []
    for error in report.errors:
        code = str(error.get("code") or error.get("error_code") or "").strip()
        detail = str(
            error.get("error_detail")
            or error.get("error")
            or error.get("message")
            or ""
        ).strip()
        if detail:
            lines.append(
                f"error_detail:{code}:{detail}"
                if code
                else f"error_detail:{detail}"
            )
        elif code:
            lines.append(f"error_detail:{code}")
    return lines


def _summary_warnings_for_report(
    report: StudioRunReport,
    base: Any = None,
) -> list[str]:
    values = list(report.warnings if base is None else base)
    values.extend(_report_error_warning_lines(report))
    return _prepare_summary_warnings(values)


def _sha256_file_cached(path: Path | str, cache: dict[str, str]) -> str:
    raw_path = str(path)
    key = os.path.normcase(raw_path)
    cached = cache.get(key)
    if cached is not None:
        return cached
    digest = ""
    try:
        fd = os.open(raw_path, os.O_RDONLY)
    except OSError:
        cache[key] = digest
        return digest
    try:
        hasher = hashlib.sha256()
        while True:
            chunk = os.read(fd, 1024 * 1024)
            if not chunk:
                break
            hasher.update(chunk)
        digest = hasher.hexdigest()
    except OSError:
        digest = ""
    finally:
        try:
            os.close(fd)
        except OSError:
            digest = ""
    cache[key] = digest
    return digest


_BROLL_FALLBACK_QUERIES: tuple[str, ...] = (
    "person working modern desk laptop",
    "hands typing keyboard monitor",
    "minimalist workspace computer screen",
    "office desk notebook coffee laptop",
    "server rack data center lights",
    "city skyline traffic evening",
    "developer coding dual monitor",
    "team collaboration meeting office",
)


def _broll_query_fallbacks(query: str) -> list[str]:
    base = " ".join(str(query or "").split()).strip()
    tokens = [
        token
        for token in "".join(
            character if character.isalnum() else " "
            for character in base.casefold()
        ).split()
        if len(token) >= 3 and token not in {"dynamic", "visual", "video", "image"}
    ]
    variants: list[str] = []
    if len(tokens) >= 2:
        variants.append(" ".join(tokens[:4]))
    seed = sum(ord(character) for character in base) if base else 0
    for offset in range(3):
        candidate = _BROLL_FALLBACK_QUERIES[
            (seed + offset) % len(_BROLL_FALLBACK_QUERIES)
        ]
        if candidate == base or candidate in variants:
            continue
        variants.append(candidate)
    return variants[:4]


def _subtract_ranges(
    start: float,
    end: float,
    blocked: Sequence[tuple[float, float]],
) -> list[tuple[float, float]]:
    free: list[tuple[float, float]] = []
    cursor = float(start)
    for raw_start, raw_end in sorted(blocked, key=lambda item: (item[0], item[1])):
        block_start = max(float(start), float(raw_start))
        block_end = min(float(end), float(raw_end))
        if block_end <= cursor:
            continue
        if block_start > cursor:
            free.append((cursor, min(block_start, float(end))))
        cursor = max(cursor, block_end)
        if cursor >= float(end):
            break
    if cursor < float(end):
        free.append((cursor, float(end)))
    return [(left, right) for left, right in free if right > left + 1e-9]


def _broll_gap_fill_windows(
    placements: Sequence[Mapping[str, Any]],
    duration_sec: float,
    *,
    max_gap_sec: float = 35.0,
    min_gap_sec: float = 3.0,
    fill_duration_sec: float = 4.0,
    blocked_ranges: Sequence[tuple[float, float]] = (),
) -> list[tuple[float, float]]:
    duration = max(0.0, float(duration_sec))
    if duration <= 0.0 or not placements:
        return []
    ordered = sorted(
        (
            max(0.0, float(item.get("start_sec") or 0.0)),
            min(duration, float(item.get("end_sec") or 0.0)),
        )
        for item in placements
        if float(item.get("end_sec") or 0.0) > float(item.get("start_sec") or 0.0)
    )
    if not ordered:
        return []
    gaps: list[tuple[float, float]] = []
    if ordered[0][0] > max_gap_sec + 1e-9:
        gaps.append((0.0, ordered[0][0]))
    for previous, current in zip(ordered, ordered[1:], strict=False):
        if current[0] - previous[1] > max_gap_sec + 1e-9:
            gaps.append((previous[1], current[0]))
    if duration - ordered[-1][1] > max_gap_sec + 1e-9:
        gaps.append((ordered[-1][1], duration))
    windows: list[tuple[float, float]] = []
    for gap_start, gap_end in gaps:
        for free_start, free_end in _subtract_ranges(
            gap_start,
            gap_end,
            blocked_ranges,
        ):
            span = free_end - free_start
            if span <= max_gap_sec + 1e-9:
                continue
            insert_duration = min(
                float(fill_duration_sec),
                max(1.0, span / 2.0),
            )
            needed = max(
                1,
                int(
                    math.ceil(
                        (span - max_gap_sec)
                        / (max_gap_sec + insert_duration)
                        - 1e-9
                    )
                ),
            )
            while (
                needed > 1
                and needed * insert_duration
                + (needed + 1) * min_gap_sec
                > span + 1e-9
            ):
                needed -= 1
            spacing = (span - needed * insert_duration) / float(needed + 1)
            if spacing < min_gap_sec - 1e-9:
                insert_duration = max(
                    0.5,
                    (span - (needed + 1) * min_gap_sec) / max(1, needed),
                )
                spacing = (span - needed * insert_duration) / float(needed + 1)
            if spacing > max_gap_sec + 1e-9:
                spacing = max_gap_sec
            cursor = free_start + max(0.0, spacing)
            for _ in range(needed):
                inserted_end = min(free_end, cursor + insert_duration)
                if inserted_end - cursor >= 1.0:
                    windows.append(
                        (round(cursor, 6), round(inserted_end, 6))
                    )
                cursor = inserted_end + max(0.0, spacing)
    return windows


def _broll_candidate_kind(
    candidate: Mapping[str, Any],
    default_kind: str = "any",
) -> str:
    raw = str(candidate.get("kind") or "").strip().lower()
    if raw in {"video", "image"}:
        return raw
    if default_kind in {"video", "image"}:
        return default_kind
    return "video"


def _vault_has_real_broll_assets(
    vault_data_dir: str | Path | None,
) -> bool:
    """True when the Vault has at least one approved non-fixture B-roll."""
    resolved = resolve_vault_data_dir(vault_data_dir)
    db_path = Path(resolved) / "broll.db"
    if not db_path.is_file():
        return False
    try:
        with sqlite3.connect(
            f"file:{db_path.as_posix()}?mode=ro",
            uri=True,
        ) as connection:
            rows = connection.execute(
                "SELECT source_type, file_path, title FROM assets "
                "WHERE status = 'approved' "
                "AND media_type IN ('video', 'image') "
                "ORDER BY id ASC LIMIT 64"
            ).fetchall()
    except sqlite3.Error:
        return False
    for row in rows:
        payload = {
            "source_type": str(row[0] or ""),
            "file_path": str(row[1] or ""),
            "local_path": str(row[1] or ""),
            "title": str(row[2] or ""),
        }
        if not _is_synthetic_broll_payload(payload):
            return True
    return False


def _vault_asset_is_active(
    vault_data_dir: str | Path | None,
    asset_id: int,
) -> bool:
    """True only for an approved, non-synthetic asset in the active Vault."""
    if int(asset_id) <= 0:
        return False
    resolved = resolve_vault_data_dir(vault_data_dir)
    db_path = Path(resolved) / "broll.db"
    if not db_path.is_file():
        return False
    try:
        with sqlite3.connect(
            f"file:{db_path.as_posix()}?mode=ro",
            uri=True,
        ) as connection:
            row = connection.execute(
                "SELECT status, source_type, file_path, title "
                "FROM assets WHERE id = ?",
                (int(asset_id),),
            ).fetchone()
    except sqlite3.Error:
        return False
    if row is None or str(row[0] or "").strip().casefold() != "approved":
        return False
    payload = {
        "source_type": str(row[1] or ""),
        "file_path": str(row[2] or ""),
        "local_path": str(row[2] or ""),
        "title": str(row[3] or ""),
    }
    return not _is_synthetic_broll_payload(payload)


def _iter_shared_catalog_entries(payload: Any) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []

    def _collect(value: Any) -> None:
        if isinstance(value, Mapping):
            for key in ("candidates", "items", "results"):
                if isinstance(value.get(key), (Mapping, list, tuple)):
                    _collect(value.get(key))
            if any(
                key in value
                for key in ("local_path", "download_url", "file_path")
            ) and (
                "candidate_id" in value
                or "kind" in value
                or "query" in value
            ):
                entries.append(dict(value))
                return
            for key, item in value.items():
                if not isinstance(item, Mapping):
                    continue
                if str(key) in {"filter_stats", "queries", "query"}:
                    continue
                entry = dict(item)
                entry.setdefault("candidate_id", str(key))
                if any(
                    field in entry
                    for field in (
                        "local_path",
                        "download_url",
                        "file_path",
                        "kind",
                    )
                ):
                    entries.append(entry)
        elif isinstance(value, (list, tuple)):
            for item in value:
                if isinstance(item, Mapping):
                    _collect(item)

    _collect(payload)
    return entries


def _shared_broll_catalog_has_real_media(
    path: str | Path | None,
) -> bool:
    raw = str(path or "").strip()
    if not raw:
        return False
    candidate = Path(raw).expanduser()
    if not candidate.is_absolute():
        candidate = (Path.cwd() / candidate).resolve()
    else:
        candidate = candidate.resolve()
    if not candidate.is_file():
        return False
    try:
        payload = json.loads(candidate.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return False
    for entry in _iter_shared_catalog_entries(payload):
        local_raw = str(
            entry.get("local_path")
            or entry.get("file_path")
            or entry.get("download_url")
            or ""
        ).strip()
        if not local_raw:
            continue
        local = Path(local_raw).expanduser()
        if not local.is_absolute():
            local = candidate.parent / local
        try:
            if not local.is_file() or local.stat().st_size <= 0:
                continue
        except OSError:
            continue
        payload_check = {
            "source_type": str(entry.get("source_type") or ""),
            "file_path": str(local),
            "local_path": local_raw,
            "title": str(entry.get("title") or ""),
            "tags": list(entry.get("tags") or [])
            if isinstance(entry.get("tags"), list)
            else [],
        }
        if not _is_synthetic_broll_payload(payload_check):
            return True
    return False


def _default_broll_pool_has_real_media() -> bool:
    raw = os.environ.get("VF_BROLL_POOL_DIR", "").strip()
    if raw:
        roots = [Path(raw).expanduser()]
    else:
        media_pool = os.environ.get("VF_STUDIO_MEDIA_POOL_DIR", "").strip()
        if media_pool:
            roots = [
                Path(media_pool).expanduser() / "broll",
                Path(media_pool).expanduser(),
            ]
        else:
            roots = [Path.home() / ".vf-studio" / "pool"]
    extensions = {
        *_VIDEO_EXTENSIONS,
        ".jpg",
        ".jpeg",
        ".png",
        ".webp",
    }
    for root in roots:
        try:
            if not root.is_dir():
                continue
            for path in sorted(root.rglob("*")):
                try:
                    if (
                        path.is_file()
                        and path.suffix.casefold() in extensions
                        and path.stat().st_size > 0
                        and not _is_synthetic_broll_path(path)
                    ):
                        return True
                except OSError:
                    continue
        except OSError:
            continue
    return False


class _BrollCandidateSelection:
    """Project-wide B-roll uniqueness registry with an unused pool."""

    def __init__(self) -> None:
        self.used_candidate_ids: set[str] = set()
        self.used_source_keys: set[str] = set()
        self.usage_counts: dict[str, int] = {}
        self.hash_cache: dict[str, str] = {}
        self._pool: list[
            tuple[dict[str, Any], str, str, frozenset[str]]
        ] = []
        self._pool_seen_identities: set[
            tuple[str, frozenset[str]]
        ] = set()
        self._pool_cursor = 0
        self._identity_cache: dict[
            tuple[str, int, str, str, str],
            tuple[str, frozenset[str]],
        ] = {}
        self._object_identity_cache: dict[
            int,
            tuple[Mapping[str, Any], tuple[str, frozenset[str]]],
        ] = {}

    def _resolve_local_path(self, raw_path: str) -> str:
        expanded = os.path.expanduser(raw_path)
        absolute = (
            os.path.normpath(expanded)
            if os.path.isabs(expanded)
            else os.path.abspath(expanded)
        )
        if os.path.islink(absolute):
            return os.path.realpath(absolute)
        return absolute

    def _identity_frozen(
        self,
        candidate: Mapping[str, Any],
    ) -> tuple[str, frozenset[str]]:
        object_id = id(candidate)
        cached_object = self._object_identity_cache.get(object_id)
        if cached_object is not None and cached_object[0] is candidate:
            return cached_object[1]
        raw_id = candidate.get("candidate_id")
        candidate_id = str(raw_id).strip() if raw_id else ""
        raw_asset = candidate.get("asset_id")
        if (
            isinstance(raw_asset, (int, float))
            and not isinstance(raw_asset, bool)
            and int(raw_asset) > 0
        ):
            asset_id = int(raw_asset)
        else:
            asset_id = 0
        raw_path = candidate.get("local_path")
        local_path_raw = str(raw_path).strip() if raw_path else ""
        raw_hash = (
            candidate.get("file_hash")
            or candidate.get("content_hash")
            or candidate.get("sha256")
            or ""
        )
        explicit_hash = str(raw_hash).strip() if raw_hash else ""
        raw_url = candidate.get("source_url")
        cache_key = (
            candidate_id,
            asset_id,
            local_path_raw,
            explicit_hash,
            str(raw_url or ""),
        )
        cached = self._identity_cache.get(cache_key)
        if cached is not None:
            self._object_identity_cache[object_id] = (candidate, cached)
            return cached
        source_keys: set[str] = set()
        if candidate_id:
            source_keys.add(f"id:{candidate_id}")
        if asset_id:
            source_keys.add(f"asset:{asset_id}")
        if local_path_raw:
            resolved = self._resolve_local_path(local_path_raw)
            source_keys.add(f"path:{os.path.normcase(resolved)}")
            if not explicit_hash:
                explicit_hash = _sha256_file_cached(
                    resolved,
                    self.hash_cache,
                )
            if explicit_hash:
                source_keys.add(f"hash:{explicit_hash}")
        source_url = _valid_source_url(raw_url)
        if source_url:
            source_keys.add(f"url:{source_url}")
        result = (candidate_id, frozenset(source_keys))
        self._identity_cache[cache_key] = result
        self._object_identity_cache[object_id] = (candidate, result)
        return result

    def _identity(
        self,
        candidate: Mapping[str, Any],
    ) -> tuple[str, set[str]]:
        candidate_id, source_keys = self._identity_frozen(candidate)
        return candidate_id, set(source_keys)

    def remember(
        self,
        candidates: Sequence[Mapping[str, Any]],
        *,
        default_kind: str = "any",
    ) -> None:
        for raw in candidates:
            if not isinstance(raw, dict) and not isinstance(raw, Mapping):
                continue
            if not (raw.get("local_path") or raw.get("candidate_id")):
                continue
            candidate_id, source_keys = self._identity_frozen(raw)
            identity = (candidate_id, source_keys)
            if identity in self._pool_seen_identities:
                continue
            candidate = dict(raw)
            kind = _broll_candidate_kind(candidate, default_kind)
            self._pool_seen_identities.add(identity)
            self._pool.append(
                (candidate, kind, candidate_id, source_keys)
            )

    def _usage_key(
        self,
        candidate: Mapping[str, Any],
        candidate_id: str,
    ) -> str:
        if candidate_id:
            return f"id:{candidate_id}"
        raw_path = candidate.get("local_path")
        if raw_path:
            return f"path:{self._resolve_local_path(str(raw_path))}"
        return ""

    def _consume_with_identity(
        self,
        candidate: Mapping[str, Any],
        candidate_id: str,
        source_keys: frozenset[str],
    ) -> dict[str, Any]:
        selected = dict(candidate)
        if candidate_id:
            self.used_candidate_ids.add(candidate_id)
        self.used_source_keys.update(source_keys)
        usage_key = self._usage_key(candidate, candidate_id)
        if usage_key:
            self.usage_counts[usage_key] = self.usage_counts.get(usage_key, 0) + 1
        return selected

    def choose(
        self,
        candidates: Sequence[Mapping[str, Any]],
        *,
        expected_kind: str = "any",
    ) -> dict[str, Any] | None:
        for raw in candidates:
            if not isinstance(raw, dict) and not isinstance(raw, Mapping):
                continue
            raw_id = raw.get("candidate_id")
            if raw_id:
                if (
                    isinstance(raw_id, str)
                    and raw_id in self.used_candidate_ids
                ):
                    continue
                candidate_id_text = str(raw_id).strip()
                if (
                    candidate_id_text
                    and candidate_id_text in self.used_candidate_ids
                ):
                    continue
            kind = _broll_candidate_kind(raw, expected_kind)
            if expected_kind in {"video", "image"} and kind != expected_kind:
                continue
            candidate_id, source_keys = self._identity_frozen(raw)
            if candidate_id and candidate_id in self.used_candidate_ids:
                continue
            if source_keys & self.used_source_keys:
                continue
            return self._consume_with_identity(
                raw,
                candidate_id,
                source_keys,
            )
        pool = self._pool
        while self._pool_cursor < len(pool):
            candidate, _kind, candidate_id, source_keys = pool[
                self._pool_cursor
            ]
            if (
                (candidate_id and candidate_id in self.used_candidate_ids)
                or bool(source_keys & self.used_source_keys)
            ):
                self._pool_cursor += 1
                continue
            break
        for index in range(self._pool_cursor, len(pool)):
            candidate, _kind, candidate_id, source_keys = pool[index]
            if (
                (candidate_id and candidate_id in self.used_candidate_ids)
                or bool(source_keys & self.used_source_keys)
            ):
                continue
            kind = _broll_candidate_kind(candidate, expected_kind)
            if expected_kind in {"video", "image"} and kind != expected_kind:
                continue
            return self._consume_with_identity(
                candidate,
                candidate_id,
                source_keys,
            )
        return None

    def choose_allow_reuse(
        self,
        candidates: Sequence[Mapping[str, Any]],
        *,
        expected_kind: str = "any",
    ) -> dict[str, Any] | None:
        usable: list[tuple[int, int, Mapping[str, Any], str, frozenset[str]]] = []
        for index, raw in enumerate(candidates):
            if not isinstance(raw, Mapping):
                continue
            if not (raw.get("local_path") or raw.get("candidate_id")):
                continue
            kind = _broll_candidate_kind(raw, expected_kind)
            if expected_kind in {"video", "image"} and kind != expected_kind:
                continue
            candidate_id, source_keys = self._identity_frozen(raw)
            usage = self.usage_counts.get(
                self._usage_key(raw, candidate_id),
                0,
            )
            usable.append((usage, index, raw, candidate_id, source_keys))
        if not usable:
            return None
        usable.sort(key=lambda item: (item[0], item[1]))
        _usage, _index, raw, candidate_id, source_keys = usable[0]
        return self._consume_with_identity(raw, candidate_id, source_keys)

    def choose_from_pool(
        self,
        *,
        expected_kind: str = "any",
    ) -> dict[str, Any] | None:
        return self.choose((), expected_kind=expected_kind)

    def choose_from_pool_allow_reuse(
        self,
        *,
        expected_kind: str = "any",
    ) -> dict[str, Any] | None:
        pool_candidates = [item[0] for item in self._pool]
        return self.choose_allow_reuse(
            pool_candidates,
            expected_kind=expected_kind,
        )

    def excluded_candidate_ids(self) -> list[str]:
        return sorted(self.used_candidate_ids)

def _normalize_validation_payload(
    validation: Mapping[str, Any],
) -> tuple[dict[str, Any], bool]:
    payload = dict(validation)
    raw_errors = payload.get("errors")
    error_list = (
        _dedupe_strings(raw_errors)
        if isinstance(raw_errors, list)
        else []
    )
    ok = payload.get("ok") is True
    if ok and error_list:
        ok = False
    if not ok and not error_list:
        error_list = _validation_failure_reasons(payload)
    changed = (
        payload.get("ok") is not ok
        or payload.get("errors") != error_list
    )
    payload["ok"] = ok
    payload["errors"] = error_list
    return payload, changed


def _validation_failure_reasons(validation: Mapping[str, Any]) -> list[str]:
    reasons: list[str] = []
    if validation.get("kdenlive_ok") is False:
        reasons.append("kdenlive_validation_failed")
    if validation.get("internal_added_ok") is False:
        count = validation.get("internal_added_user_filters")
        reasons.append(
            "user_filters_with_internal_added_237: "
            f"{count if isinstance(count, (int, float)) else 'unparseable'}"
        )
    if validation.get("files_ok") is False:
        count = validation.get("missing_files_count", 0)
        reasons.append(
            f"missing_referenced_files: {int(count) if isinstance(count, (int, float)) else 0}"
        )
    if validation.get("mp4_ok") is False:
        count = validation.get("unexpected_render_mp4s_count", 0)
        reasons.append(
            f"unexpected_mp4_files: {int(count) if isinstance(count, (int, float)) else 0}"
        )
    editorial = validation.get("editorial_checks")
    if isinstance(editorial, Mapping):
        if editorial.get("short_double_crop_detected"):
            reasons.append("short_double_crop_detected")
        if editorial.get("short_letterbox_crop_detected"):
            reasons.append("short_letterbox_crop_detected")
        dark_gaps = editorial.get("dark_channel_black_gaps")
        coverage = editorial.get("dark_channel_coverage_pct")
        if (
            isinstance(dark_gaps, (int, float))
            and dark_gaps > 0
        ) or (
            isinstance(coverage, (int, float))
            and coverage < 99.0
        ):
            reasons.append("dark_channel_incomplete_coverage")
    timeline_sync = validation.get("timeline_sync")
    if isinstance(timeline_sync, Mapping):
        raw = timeline_sync.get("sync_errors")
        if isinstance(raw, list):
            reasons.extend(str(item) for item in raw if str(item).strip())
    subtitle_checks = validation.get("subtitle_checks")
    if isinstance(subtitle_checks, Mapping):
        raw = subtitle_checks.get("errors")
        if isinstance(raw, list):
            reasons.extend(str(item) for item in raw if str(item).strip())
    if not reasons:
        explicit = validation.get("error_code") or validation.get("message")
        reasons.append(str(explicit).strip() if explicit else "final_validation_failed")
    return _dedupe_strings(reasons)


def _read_json_list(path: Path) -> list[Any] | None:
    if not path.is_file():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, json.JSONDecodeError):
        return None
    return payload if isinstance(payload, list) else None


def _load_run_summary(path: Path) -> RunSummary | None:
    if not path.is_file():
        return None
    try:
        return read_json_model(path, RunSummary)
    except (OSError, ValueError, ValidationError):
        return None


def _inspect_decup_plan_verify(
    work_dir: Path,
    plan_path_raw: object = "",
) -> tuple[bool | None, dict[str, Any], list[str], str, int]:
    """Read verify verdict/reasons/signature/residual count from cut_plan.json."""
    candidates: list[Path] = []
    if isinstance(plan_path_raw, str) and plan_path_raw.strip():
        candidate = Path(plan_path_raw).expanduser()
        if not candidate.is_absolute():
            candidate = work_dir / candidate
        candidates.append(candidate)
    candidates.append(Path(work_dir) / "cut_plan.json")
    payload: dict[str, Any] = {}
    for candidate in candidates:
        if not candidate.is_file():
            continue
        try:
            loaded = json.loads(
                candidate.read_text(encoding="utf-8-sig")
            )
        except (OSError, ValueError):
            continue
        if isinstance(loaded, dict):
            payload = loaded
            break
    if not payload:
        return None, {}, [], "", 0
    raw_verify_passed = payload.get("verify_passed")
    verify_passed = (
        raw_verify_passed if isinstance(raw_verify_passed, bool) else None
    )
    raw_blocking = payload.get("blocking_reasons")
    reasons = (
        [str(item) for item in raw_blocking if str(item).strip()]
        if isinstance(raw_blocking, list)
        else []
    )
    summary = payload.get("verify_summary")
    plan_signature = ""
    if isinstance(summary, Mapping):
        raw_signature = summary.get("plan_signature")
        if isinstance(raw_signature, str) and raw_signature.strip():
            plan_signature = raw_signature.strip()
    if not plan_signature:
        raw_signature = payload.get("plan_signature")
        if isinstance(raw_signature, str) and raw_signature.strip():
            plan_signature = raw_signature.strip()
    if isinstance(summary, Mapping):
        dead_count = summary.get("dead_silences_count")
        dead_list = summary.get("dead_silences")
        if not isinstance(dead_count, (int, float)) or isinstance(
            dead_count, bool
        ):
            dead_count = (
                len(dead_list) if isinstance(dead_list, list) else 0
            )
        if int(dead_count or 0) > 0:
            reasons.append(f"dead_silences={int(dead_count)}")
        heard_list = summary.get("heard_repetitions")
        pending = 0
        if isinstance(heard_list, list):
            pending = sum(
                1
                for item in heard_list
                if not (
                    isinstance(item, Mapping)
                    and item.get("status") == "confirmed"
                )
            )
        if pending > 0:
            reasons.append(f"heard_repetitions={pending}")
    raw_residual = payload.get("residual_repetitions")
    residual_count = (
        len(raw_residual) if isinstance(raw_residual, list) else 0
    )
    if residual_count > 0 and not any(
        reason.startswith("residual_repetitions=")
        or reason == "repetition_gate_failed"
        for reason in reasons
    ):
        reasons.append(f"residual_repetitions={residual_count}")
    if verify_passed is False and not reasons:
        reasons.append("verify_passed_false")
    deduped = list(dict.fromkeys(reasons))
    return verify_passed, payload, deduped, plan_signature, residual_count


def _decup_plan_has_best_effort_marker(payload: Mapping[str, Any]) -> bool:
    if payload.get("best_effort_export") is True:
        return True
    blocking = payload.get("blocking_reasons")
    return isinstance(blocking, list) and any(
        "decup_exported_best_effort" in str(item)
        for item in blocking
    )


def _decup_plan_path_for_resume(layout: Any, job_path: Path) -> Path | None:
    candidates: list[Path] = []
    intermediarios = getattr(layout, "intermediarios_dir", None)
    if intermediarios is not None:
        candidates.append(
            Path(intermediarios) / "decup_work" / "cut_plan.json"
        )
    candidates.extend(
        [
            Path(job_path).parent / "decup_work" / "cut_plan.json",
            Path(job_path).parent / "cut_plan.json",
        ]
    )
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


def _decup_saved_plan_allows_reuse(layout: Any, job_path: Path) -> bool:
    plan_path = _decup_plan_path_for_resume(layout, job_path)
    if plan_path is None:
        return True
    try:
        payload = json.loads(plan_path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, json.JSONDecodeError):
        return False
    if not isinstance(payload, dict):
        return False
    if payload.get("verify_passed") is not True:
        return False
    if payload.get("repetition_gate_passed") is not True:
        return False
    if payload.get("export_blocked") is True:
        return False
    if _decup_plan_has_best_effort_marker(payload):
        return False
    verify_summary = payload.get("verify_summary")
    if isinstance(verify_summary, Mapping):
        if verify_summary.get("verify_passed") is False:
            return False
        if verify_summary.get("export_blocked") is True:
            return False
    return True


def _decup_cache_metadata_clean(cache_slot: Path) -> bool:
    entry_path = Path(cache_slot) / "cache_entry.json"
    if not entry_path.is_file():
        return False
    try:
        payload = json.loads(entry_path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, json.JSONDecodeError):
        return False
    if not isinstance(payload, dict):
        return False
    return (
        payload.get("verify_passed") is True
        and payload.get("repetition_gate_passed") is True
        and payload.get("best_effort_export") is not True
    )


def _comparison_artifact_path(
    raw: object,
    summary: Mapping[str, Any],
) -> Path | None:
    text = str(raw or "").strip()
    if not text:
        return None
    path = Path(text).expanduser()
    if path.is_absolute():
        return path.resolve() if path.is_file() else None
    bases: list[Path] = []
    for key in ("output_dir", "project_dir"):
        raw_dir = str(summary.get(key) or "").strip()
        if raw_dir:
            bases.append(Path(raw_dir).expanduser())
    bases.append(Path.cwd())
    for base in bases:
        candidate = base / path
        if candidate.is_file():
            return candidate.resolve()
    return None


def _comparison_artifact_duration(path: Path) -> float | None:
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, json.JSONDecodeError):
        return None
    if not isinstance(payload, Mapping):
        return None
    raw = payload.get("edited_duration_sec")
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        return None
    duration = float(raw)
    if not math.isfinite(duration) or duration <= 0.0:
        return None
    return duration


def _comparison_kdenlive_ok(path: Path) -> bool:
    try:
        root = ET.parse(path).getroot()
    except (ET.ParseError, OSError):
        return False
    return str(root.tag or "").split("}")[-1].casefold() == "mlt"


def _comparison_engine_structural_errors(
    engine: str,
    summary: object,
) -> list[str]:
    if not isinstance(summary, Mapping):
        return [f"{engine}:engine_summary_missing"]
    errors: list[str] = []
    if summary.get("ok") is not True:
        errors.append(f"{engine}:engine_not_ok")
    status = str(summary.get("status") or "").strip().casefold()
    if status in {"failed", "error", "aborted"}:
        errors.append(f"{engine}:engine_status={status}")
    validation = summary.get("validation")
    if isinstance(validation, Mapping) and validation.get("ok") is not True:
        errors.append(f"{engine}:validation_ok=False")
    if summary.get("kdenlive_valid") is False:
        errors.append(f"{engine}:kdenlive_invalid")
    raw_duration = summary.get("edited_duration_sec")
    if raw_duration is not None:
        if (
            isinstance(raw_duration, bool)
            or not isinstance(raw_duration, (int, float))
            or not math.isfinite(float(raw_duration))
            or float(raw_duration) <= 0.0
        ):
            errors.append(f"{engine}:edited_duration_sec<=0")
    for key, label in (
        ("kdenlive_path", "kdenlive"),
        ("base_timeline_path", "base_timeline"),
        ("edited_transcript_path", "edited_transcript"),
    ):
        path = _comparison_artifact_path(summary.get(key), summary)
        if path is None:
            errors.append(f"{engine}:{label}_missing")
            continue
        if label == "kdenlive":
            if not _comparison_kdenlive_ok(path):
                errors.append(f"{engine}:kdenlive_invalid")
        elif _comparison_artifact_duration(path) is None:
            errors.append(f"{engine}:{label}_invalid")
    return list(dict.fromkeys(errors))


def _comparison_engine_best_effort(summary: object) -> bool:
    if not isinstance(summary, Mapping):
        return False
    if summary.get("decup_best_effort_export") is True:
        return True
    if summary.get("best_effort_export") is True:
        return True
    warning = str(summary.get("decup_best_effort_warning") or "")
    if "decup_best_effort_continued" in warning:
        return True
    status = str(summary.get("convergence_status") or "").casefold()
    return status.startswith("best_effort")


def _verify_failure_is_convergeable(
    reasons: Sequence[str],
    status: str,
) -> bool:
    if status == "needs_review" and not reasons:
        return True
    joined = " ".join(reasons).casefold()
    if any(
        token in joined
        for token in (
            "verify",
            "dead_silence",
            "heard_repetition",
            "residual_repetition",
            "repetition_gate",
        )
    ):
        return True
    return False


def _report_error_fields(report: StudioRunReport) -> tuple[str, str]:
    if report.ok:
        return "", ""
    failed_stage = (
        str(report.stages_failed[0])
        if report.stages_failed
        else str((report.errors[0].get("stage") if report.errors else "") or "")
    )
    error_code = report.error_code or "failed"
    return failed_stage, error_code


def _load_final_validation_artifact(
    report: StudioRunReport,
) -> dict[str, Any] | None:
    artifacts = report.artifacts if isinstance(report.artifacts, Mapping) else {}
    candidates: list[Path] = []
    for raw in (
        artifacts.get("final_validation_report"),
        artifacts.get("final_validation_report_path"),
    ):
        if isinstance(raw, str) and raw.strip():
            candidates.append(Path(raw).expanduser())
    if report.output_dir:
        out_dir = Path(report.output_dir).expanduser()
        candidates.extend(
            [
                out_dir / "_dados" / "relatorios" / "final_validation_report.json",
                out_dir / "final_validation_report.json",
            ]
        )
    for candidate in candidates:
        if not candidate.is_file():
            continue
        try:
            payload = json.loads(candidate.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError, json.JSONDecodeError):
            continue
        if isinstance(payload, dict) and "ok" in payload:
            return payload
    return None


def _report_validation_fields(report: StudioRunReport) -> tuple[bool, list[str]]:
    validation = report.validation if isinstance(report.validation, Mapping) else {}
    if not validation or "ok" not in validation:
        artifact = _load_final_validation_artifact(report)
        if artifact is not None:
            validation = artifact
    ok = validation.get("ok") is True
    raw = validation.get("errors")
    errors = (
        [str(item) for item in raw if str(item).strip()]
        if isinstance(raw, list)
        else []
    )
    return ok, errors


def _ensure_validation_errors(
    report: StudioRunReport,
    validation_ok: bool,
    validation_errors: Sequence[str] | None,
) -> list[str]:
    """Keep the fail-closed invariant: validation_ok=False needs errors."""
    errors = _dedupe_strings(validation_errors or [])
    if validation_ok or errors:
        return errors
    failed_stage, error_code = _report_error_fields(report)
    if not report.ok:
        stage = failed_stage or "unknown"
        code = error_code or "failed"
        return [f"stage_failed_before_finalize:{stage}:{code}"]
    completed = set(report.stages_completed or [])
    if "finalize" not in completed:
        return ["finalize_not_executed"]
    return ["final_validation_failed"]


def _report_artifacts(report: StudioRunReport) -> dict[str, str]:
    artifacts = report.artifacts if isinstance(report.artifacts, Mapping) else {}
    kdenlive = str(report.final_kdenlive_path or "").strip()
    if not kdenlive:
        decup = artifacts.get("decup")
        if isinstance(decup, Mapping):
            kdenlive = str(decup.get("kdenlive_path") or "").strip()
    preview = ""
    melt_render = report.melt_render if isinstance(report.melt_render, Mapping) else {}
    for candidate in (
        artifacts.get("preview_mp4"),
        artifacts.get("melt_mp4"),
        melt_render.get("output_path"),
    ):
        if candidate:
            preview = str(candidate)
            break
    qa = str(report.qa_sheet_path or "").strip()
    if not qa:
        qa_payload = artifacts.get("qa_sheet")
        if isinstance(qa_payload, Mapping):
            qa = str(qa_payload.get("qa_sheet_path") or "").strip()
    dashboard = str(report.dashboard_path or artifacts.get("dashboard") or "").strip()
    ab_html = str(artifacts.get("ab_benchmark_html_path") or "").strip()
    if not ab_html:
        benchmark = artifacts.get("ab_benchmark")
        if isinstance(benchmark, Mapping):
            ab_html = str(benchmark.get("html_path") or "").strip()
    paths = {
        "kdenlive_path": kdenlive,
        "preview_mp4_path": preview,
        "qa_contact_sheet_path": qa,
        "dashboard_path": dashboard,
        "ab_benchmark_html_path": ab_html,
    }
    return {key: str(paths.get(key) or "") for key in _SUMMARY_ARTIFACT_KEYS}


def _build_run_summary(
    report: StudioRunReport,
    *,
    counts: Mapping[str, Any],
    timings: Mapping[str, Any],
    cache_stats: Mapping[str, Any] | None = None,
    validation_ok: bool | None = None,
    validation_errors: Sequence[str] | None = None,
    warnings: Sequence[str] | None = None,
) -> RunSummary:
    failed_stage, error_code = _report_error_fields(report)
    val_ok, val_errors = _report_validation_fields(report)
    resolved_val_ok = (
        val_ok if validation_ok is None else bool(validation_ok)
    )
    resolved_val_errors = _ensure_validation_errors(
        report,
        resolved_val_ok,
        val_errors if validation_errors is None else validation_errors,
    )
    timing_payload: dict[str, float] = {}
    for name, raw_value in (timings or {}).items():
        if isinstance(raw_value, bool) or not isinstance(raw_value, (int, float)):
            continue
        timing_payload[str(name)] = round(float(raw_value), 3)
    total = float(report.elapsed_sec or 0.0)
    if total > 0.0 or "total" not in timing_payload:
        timing_payload["total"] = round(total, 3)
    warning_list = _summary_warnings_for_report(
        report,
        report.warnings if warnings is None else warnings,
    )
    return RunSummary(
        schema_version=1,
        ok=bool(report.ok),
        mode=str(report.mode or ""),
        recipe=str(report.recipe_slug or ""),
        decup_engine=str(report.decup_engine or ""),
        decup_profile=str(report.decup_profile or ""),
        aspect_preset=str(report.aspect_preset or ""),
        failed_stage=failed_stage,
        error_code=error_code,
        timings_sec=timing_payload,
        counts={
            key: max(0, int(counts.get(key) or 0))
            for key in _SUMMARY_COUNT_KEYS
        },
        cache_stats=_normalize_cache_stats(
            cache_stats
            if cache_stats is not None
            else _report_cache_stats(report)
        ),
        validation_ok=resolved_val_ok,
        validation_errors=resolved_val_errors,
        warnings=warning_list,
        artifacts=_report_artifacts(report),
        stages_reused=_dedupe_strings(report.stages_reused),
        stages_executed=_dedupe_strings(report.stages_executed),
    )


def _aggregate_run_summaries(
    summaries: Sequence[RunSummary],
) -> tuple[dict[str, int], dict[str, float], bool, list[str], list[str]]:
    counts = {key: 0 for key in _SUMMARY_COUNT_KEYS}
    timings: dict[str, float] = {}
    validation_errors: list[str] = []
    warnings: list[str] = []
    total = 0.0
    for summary in summaries:
        for key in _SUMMARY_COUNT_KEYS:
            raw = summary.counts.get(key, 0)
            if isinstance(raw, int) and not isinstance(raw, bool):
                counts[key] += raw
        for stage, raw_value in summary.timings_sec.items():
            if isinstance(raw_value, bool) or not isinstance(
                raw_value, (int, float)
            ):
                continue
            if stage == "total":
                total += float(raw_value)
            else:
                timings[stage] = round(
                    timings.get(stage, 0.0) + float(raw_value),
                    3,
                )
        validation_errors.extend(summary.validation_errors)
        warnings.extend(summary.warnings)
    timings["total"] = round(total, 3)
    validation_ok = bool(summaries) and all(
        item.validation_ok for item in summaries
    )
    return (
        counts,
        timings,
        validation_ok,
        _dedupe_strings(validation_errors),
        _prepare_summary_warnings(warnings),
    )


def _refresh_batch_summary(report: StudioRunReport) -> str:
    item_paths: list[Path] = []
    for item in report.items:
        refreshed = refresh_run_summary(item)
        if refreshed:
            item_paths.append(Path(refreshed))
    root = (
        Path(report.output_dir).expanduser().resolve()
        if report.output_dir
        else (
            Path(report.run_summary_path).parent
            if report.run_summary_path
            else None
        )
    )
    if root is None:
        return ""
    path = root / "run_summary.json"
    summaries = [
        loaded
        for summary_path in item_paths
        if (loaded := _load_run_summary(summary_path)) is not None
    ]
    counts, timings, val_ok, val_errors, item_warnings = (
        _aggregate_run_summaries(summaries)
    )
    timings["total"] = round(float(report.elapsed_sec), 3)
    warnings = _summary_warnings_for_report(
        report,
        [*report.warnings, *item_warnings],
    )
    resolved_val_ok = val_ok if summaries else False
    resolved_val_errors = _ensure_validation_errors(
        report,
        resolved_val_ok,
        val_errors,
    )
    existing = _load_run_summary(path)
    if existing is None:
        summary = _build_run_summary(
            report,
            counts=counts,
            timings=timings,
            cache_stats=_aggregate_cache_stats_summaries(summaries),
            validation_ok=resolved_val_ok,
            validation_errors=resolved_val_errors,
            warnings=warnings,
        )
    else:
        failed_stage, error_code = _report_error_fields(report)
        summary = existing.model_copy(
            update={
                "ok": bool(report.ok),
                "failed_stage": failed_stage,
                "error_code": error_code,
                "timings_sec": {**existing.timings_sec, **timings},
                "counts": counts if summaries else existing.counts,
                "cache_stats": (
                    _aggregate_cache_stats_summaries(summaries)
                    if summaries
                    else _normalize_cache_stats(existing.cache_stats)
                ),
                "validation_ok": resolved_val_ok,
                "validation_errors": resolved_val_errors,
                "warnings": warnings,
                "artifacts": _report_artifacts(report),
                "stages_reused": _dedupe_strings(report.stages_reused),
                "stages_executed": _dedupe_strings(report.stages_executed),
            }
        )
    try:
        write_json_atomic(path, summary)
    except OSError:
        return ""
    report.run_summary_path = str(path.resolve())
    return report.run_summary_path


def _refresh_single_summary(report: StudioRunReport) -> str:
    if not report.output_dir and not report.run_summary_path:
        return ""
    path = (
        Path(report.run_summary_path)
        if report.run_summary_path
        else Path(report.output_dir) / "run_summary.json"
    )
    existing = _load_run_summary(path)
    if existing is None:
        summary = _build_run_summary(
            report,
            counts={},
            timings=dict(report.timings_sec),
            cache_stats=_report_cache_stats(report),
        )
    else:
        failed_stage, error_code = _report_error_fields(report)
        val_ok, val_errors = _report_validation_fields(report)
        val_errors = _ensure_validation_errors(report, val_ok, val_errors)
        summary = existing.model_copy(
            update={
                "ok": bool(report.ok),
                "failed_stage": failed_stage,
                "error_code": error_code,
                "recipe": str(report.recipe_slug or existing.recipe),
                "aspect_preset": str(
                    report.aspect_preset or existing.aspect_preset
                ),
                "timings_sec": {
                    **existing.timings_sec,
                    "total": round(float(report.elapsed_sec), 3),
                },
                "cache_stats": (
                    _report_cache_stats(report)
                    if report.artifacts.get("cache_stats")
                    else _normalize_cache_stats(existing.cache_stats)
                ),
                "validation_ok": val_ok,
                "validation_errors": val_errors,
                "warnings": _summary_warnings_for_report(report),
                "artifacts": _report_artifacts(report),
                "stages_reused": _dedupe_strings(report.stages_reused),
                "stages_executed": _dedupe_strings(report.stages_executed),
            }
        )
    try:
        write_json_atomic(path, summary)
    except OSError:
        return ""
    report.run_summary_path = str(path.resolve())
    return report.run_summary_path


def refresh_run_summary(report: StudioRunReport) -> str:
    """Persist updated artifacts/status after CLI render mode changes."""
    if report.items:
        return _refresh_batch_summary(report)
    return _refresh_single_summary(report)

def _summary_provider_is_vault(provider: object) -> bool:
    return str(provider or "").strip().lower() in _VAULT_PROVIDERS


def _placement_is_vault(entry: Mapping[str, Any]) -> bool:
    if entry.get("use_vault_broll") is True:
        return True
    raw_id = entry.get("vault_asset_id")
    if isinstance(raw_id, (int, float)) and not isinstance(raw_id, bool):
        if int(raw_id) > 0:
            return True
    candidate_id = str(entry.get("candidate_id") or "")
    if candidate_id.startswith(("vault-", "vault_")):
        return True
    return _summary_provider_is_vault(entry.get("provider"))


def _ordered_unique_stages(
    items: Sequence[StudioRunReport],
    attr: str,
) -> list[str]:
    stages = {
        str(stage)
        for item in items
        for stage in getattr(item, attr, [])
    }
    return sorted(
        stages,
        key=lambda stage: (
            FIXED_STAGE_ORDER.index(stage)
            if stage in FIXED_STAGE_ORDER
            else len(FIXED_STAGE_ORDER)
        ),
    )


def _new_batch_report(
    spec: StudioRunSpec,
    root: Path,
) -> StudioRunReport:
    return StudioRunReport(
        ok=True,
        mode="batch_independent",
        run_id=uuid4().hex,
        output_dir=str(root),
        input_paths=[item.path for item in spec.inputs],
        decup_engine=spec.decup_engine,
        decup_profile=spec.decup_profile,
        channel_profile=spec.channel_profile,
        recipe_slug=spec.recipe_slug,
        aspect_preset=spec.aspect_preset,
        stages_requested=[stage for stage in spec.ordered_stages()],
    )

class StudioRunner:
    """Coordinates all workers for single, batch and multi-source runs."""

    def __init__(
        self,
        *,
        workspace_root: Path | str | None = None,
        worker_runner: WorkerRunner | None = None,
        runner: WorkerRunner | None = None,
        timeout_sec: float = 1800.0,
        stage_timeouts_sec: Mapping[str, float] | None = None,
    ) -> None:
        self.workspace_root = (
            Path(workspace_root).expanduser().resolve()
            if workspace_root is not None
            else default_workspace_root()
        )
        self.worker_runner: WorkerRunner = (
            worker_runner or runner or _default_worker_runner
        )
        self.timeout_sec = float(timeout_sec)
        self.stage_timeouts_sec: dict[str, float] = {}
        for raw_key, raw_value in (stage_timeouts_sec or {}).items():
            key = str(raw_key or "").strip().casefold()
            if not key or isinstance(raw_value, bool):
                continue
            try:
                value = float(raw_value)
            except (TypeError, ValueError):
                continue
            if math.isfinite(value) and value > 0.0:
                self.stage_timeouts_sec[key] = value
        self._run_local = threading.local()
        self._catalog_enum_cache: dict[str, dict[str, Any]] = {}
        self._catalog_enum_cache_lock = threading.Lock()
        self._media_probe_cache: dict[tuple[str, int, int], Any] = {}
        self._media_probe_cache_lock = threading.Lock()
        self._cache_stats_lock = threading.Lock()
        self._job_inputs_lock = threading.RLock()
        self._job_inputs_guard: dict[str, list[MediaInputSpec]] = {}

    @property
    def _active_shared_cache_dir(self) -> str:
        return str(
            getattr(self._run_local, "shared_cache_dir", "") or ""
        )

    @_active_shared_cache_dir.setter
    def _active_shared_cache_dir(self, value: str) -> None:
        self._run_local.shared_cache_dir = str(value or "")

    @property
    def _vault_env_extra(self) -> dict[str, str] | None:
        return getattr(self._run_local, "vault_env_extra", None)

    @_vault_env_extra.setter
    def _vault_env_extra(self, value: dict[str, str] | None) -> None:
        self._run_local.vault_env_extra = value

    @property
    def _active_cache_stats(self) -> dict[str, dict[str, int]] | None:
        return getattr(self._run_local, "active_cache_stats", None)

    @_active_cache_stats.setter
    def _active_cache_stats(
        self,
        value: dict[str, dict[str, int]] | None,
    ) -> None:
        self._run_local.active_cache_stats = value

    def _begin_cache_stats(self) -> None:
        with self._cache_stats_lock:
            self._active_cache_stats = _empty_cache_stats()

    def _bump_cache_stat(self, bucket: str, hit: bool) -> None:
        if bucket not in _CACHE_STAT_BUCKETS:
            return
        with self._cache_stats_lock:
            if self._active_cache_stats is None:
                return
            key = "hits" if hit else "misses"
            self._active_cache_stats[bucket][key] += 1

    def _finish_cache_stats(self) -> dict[str, dict[str, int]]:
        with self._cache_stats_lock:
            stats = _normalize_cache_stats(self._active_cache_stats)
            self._active_cache_stats = None
            return stats

    # ------------------------------------------------------------------
    # Multi-source job input guard (survives worker job_state rewrites)
    # ------------------------------------------------------------------
    @staticmethod
    def _validated_input_list(raw: object) -> list[MediaInputSpec]:
        if not isinstance(raw, list):
            return []
        specs: list[MediaInputSpec] = []
        for item in raw:
            if isinstance(item, MediaInputSpec):
                specs.append(item)
                continue
            if not isinstance(item, Mapping):
                continue
            try:
                specs.append(MediaInputSpec.model_validate(item))
            except (TypeError, ValueError):
                continue
        return specs

    @staticmethod
    def _job_guard_key(job_path: Path) -> str:
        return str(Path(job_path).expanduser().resolve())

    def _reset_job_inputs_guard(self, root: Path) -> None:
        resolved_root = Path(root).expanduser().resolve()
        with self._job_inputs_lock:
            for key in list(self._job_inputs_guard):
                candidate = Path(key)
                if candidate == resolved_root or resolved_root in candidate.parents:
                    self._job_inputs_guard.pop(key, None)

    def _register_job_inputs(
        self,
        job_path: Path,
        inputs: Sequence[MediaInputSpec | Mapping[str, Any]],
    ) -> list[MediaInputSpec]:
        key = self._job_guard_key(job_path)
        with self._job_inputs_lock:
            existing = self._job_inputs_guard.get(key, [])
            merged = merge_media_inputs(existing, list(inputs))
            self._job_inputs_guard[key] = merged
            return list(merged)

    def _preserved_inputs_for_job(self, job_path: Path) -> list[MediaInputSpec]:
        key = self._job_guard_key(job_path)
        with self._job_inputs_lock:
            registered = self._job_inputs_guard.get(key)
            if registered is not None:
                return list(registered)
        if not job_path.is_file():
            return []
        try:
            job = read_json_model(job_path, JobState)
        except (OSError, ValueError):
            return []
        if not job.inputs:
            return []
        return self._register_job_inputs(job_path, job.inputs)

    def _persist_job_inputs(
        self,
        job_path: Path,
        inputs: Sequence[MediaInputSpec],
    ) -> None:
        if not inputs or not job_path.is_file():
            return
        try:
            payload = json.loads(job_path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError, json.JSONDecodeError):
            return
        if not isinstance(payload, dict):
            return
        current = self._validated_input_list(payload.get("inputs"))
        merged = merge_media_inputs(current, list(inputs))
        serialized = [spec.model_dump(mode="json") for spec in merged]
        if payload.get("inputs") == serialized:
            return
        payload["inputs"] = serialized
        write_json_atomic(job_path, payload)

    def _ensure_base_timeline_multi_source(
        self,
        job_path: Path,
        inputs: Sequence[MediaInputSpec],
    ) -> None:
        if not any(spec.role == "b_roll_source" for spec in inputs):
            return
        if not job_path.is_file():
            return
        try:
            payload = json.loads(job_path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError, json.JSONDecodeError):
            return
        if not isinstance(payload, dict):
            return
        raw_base = str(payload.get("base_timeline_path") or "").strip()
        if not raw_base:
            return
        base_path = Path(raw_base).expanduser()
        if not base_path.is_absolute():
            base_path = job_path.parent / base_path
        if not base_path.is_file():
            return
        try:
            base = read_json_model(base_path, BaseTimeline)
        except (OSError, ValueError):
            return
        updates: dict[str, Any] = {}
        roles = list(base.input_roles)
        for spec in inputs:
            if spec.role not in roles:
                roles.append(spec.role)
        if roles != base.input_roles:
            updates["input_roles"] = roles
        if not base.multi_source:
            updates["multi_source"] = True
        if not base.multi_source_mode:
            updates["multi_source_mode"] = "multi_source_single_project"
        if updates:
            write_json_atomic(base_path, base.model_copy(update=updates))

    def _restore_job_guard_state(
        self,
        job_path: Path,
        inputs: Sequence[MediaInputSpec],
    ) -> None:
        self._persist_job_inputs(job_path, inputs)
        self._ensure_base_timeline_multi_source(job_path, inputs)

    @staticmethod
    def _job_state_from_command(command: Sequence[str]) -> Path | None:
        args = [str(item) for item in command]
        raw = ""
        for index, token in enumerate(args):
            if token == "--job-state":
                if index + 1 < len(args):
                    raw = args[index + 1]
                break
            if token.startswith("--job-state="):
                raw = token.split("=", 1)[1]
                break
        cleaned = raw.strip()
        if not cleaned:
            return None
        candidate = Path(cleaned).expanduser()
        if not candidate.is_absolute():
            candidate = Path.cwd() / candidate
        resolved = candidate.resolve()
        return resolved if resolved.is_file() else None

    def _vault_env_for(
        self,
        vault_data_dir: str | Path | None,
    ) -> dict[str, str]:
        env: dict[str, str] = {
            "VF_PROBE_CACHE_DIR": self._probe_cache_dir(),
        }
        raw = str(vault_data_dir or "").strip()
        if raw:
            path = Path(raw).expanduser()
            if not path.is_absolute():
                path = self.workspace_root / path
            env["VF_VAULT_DATA_DIR"] = str(path.resolve())
        return env

    @staticmethod
    def _worker_timing_label(command: Sequence[str]) -> str:
        known = {
            "vf-cut",
            "vf-decup",
            "vf-decupp",
            "vf-broll",
            "vf-mograph",
            "vf-audio",
            "vf-captions",
            "vf-shorts",
            "vf-vault",
            "vf-planner",
        }
        worker = ""
        subcommand = ""
        worker_index = -1
        parts = [str(item) for item in command]
        for index, token in enumerate(parts):
            name = Path(token).name
            if name.casefold().endswith(".exe"):
                name = name[:-4]
            if name.casefold() in known:
                worker = name.casefold().replace("-", "_")
                worker_index = index
                break
        if worker_index >= 0:
            for token in parts[worker_index + 1 :]:
                if not token or token.startswith("-"):
                    continue
                subcommand = token.replace("-", "_")
                break
        return ".".join(item for item in (worker, subcommand) if item) or "worker"

    def _resolve_stage_timeout_sec(
        self,
        spec: StudioRunSpec,
        stage: str,
    ) -> float:
        key = str(stage or "").strip().casefold() or "worker"
        default_candidates: list[float] = []
        for mapping in (
            STAGE_TIMEOUTS_SEC,
            STAGE_TIMEOUT_DEFAULTS_SEC,
            _STAGE_TIMEOUT_DEFAULT_SEC,
        ):
            if not isinstance(mapping, Mapping):
                continue
            raw_default = mapping.get(key)
            if isinstance(raw_default, (int, float)) and not isinstance(
                raw_default,
                bool,
            ):
                parsed_default = float(raw_default)
                if math.isfinite(parsed_default) and parsed_default > 0.0:
                    default_candidates.append(parsed_default)
        value = (
            min(default_candidates)
            if default_candidates
            else float(self.timeout_sec)
        )
        env_key = f"VF_STAGE_TIMEOUT_{key.upper()}_SEC"
        raw_env = str(os.environ.get(env_key, "") or "").strip()
        if raw_env:
            try:
                parsed = float(raw_env)
            except ValueError:
                parsed = 0.0
            if math.isfinite(parsed) and parsed > 0.0:
                value = parsed
        raw_json = str(
            os.environ.get("VF_STAGE_TIMEOUTS_SEC", "") or ""
        ).strip()
        if raw_json:
            try:
                env_payload = json.loads(raw_json)
            except (json.JSONDecodeError, TypeError, ValueError):
                env_payload = None
            if isinstance(env_payload, Mapping) and key in env_payload:
                raw_value = env_payload.get(key)
                if not isinstance(raw_value, bool):
                    try:
                        parsed = float(raw_value)
                    except (TypeError, ValueError):
                        parsed = 0.0
                    if math.isfinite(parsed) and parsed > 0.0:
                        value = parsed
        spec_overrides = getattr(spec, "stage_timeouts_sec", None)
        if isinstance(spec_overrides, Mapping):
            for raw_key, raw_value in spec_overrides.items():
                if str(raw_key or "").strip().casefold() != key:
                    continue
                if isinstance(raw_value, bool):
                    continue
                try:
                    parsed = float(raw_value)
                except (TypeError, ValueError):
                    continue
                if math.isfinite(parsed) and parsed > 0.0:
                    value = parsed
                break
        if key in self.stage_timeouts_sec:
            value = self.stage_timeouts_sec[key]
        caps = [float(self.timeout_sec)]
        spec_worker_timeout = getattr(spec, "worker_timeout_sec", None)
        if (
            isinstance(spec_worker_timeout, (int, float))
            and not isinstance(spec_worker_timeout, bool)
        ):
            parsed_cap = float(spec_worker_timeout)
            if math.isfinite(parsed_cap) and parsed_cap > 0.0:
                caps.append(parsed_cap)
        value = min([value, *caps])
        return max(0.001, value)

    @staticmethod
    def _worker_timeout_failure(
        stage: str,
        timeout_sec: float,
        *,
        detail: str = "",
    ) -> StageFailure:
        stage_key = str(stage or "worker").strip().casefold()
        timeout_value = round(max(0.001, float(timeout_sec)), 3)
        message = detail or (
            f"watchdog worker_timeout no estágio {stage_key} após "
            f"{timeout_value:.3f}s"
        )
        return StageFailure(
            stage_key,
            "worker_timeout",
            message,
            details={
                "stage": stage_key,
                "timeout_sec": timeout_value,
                "fix_hint": (
                    f"Investigue o worker do estágio {stage_key} ou ajuste "
                    "o timeout configurável desse estágio."
                ),
            },
        )

    @contextmanager
    def _stage_watchdog(
        self,
        spec: StudioRunSpec,
        stage: str,
        *,
        timing_sink: dict[str, float] | None = None,
    ) -> Iterator[float]:
        stage_key = str(stage or "").strip().casefold() or "worker"
        timeout_sec = self._resolve_stage_timeout_sec(spec, stage_key)
        previous_stage = getattr(self._run_local, "watchdog_stage", None)
        previous_deadline = getattr(
            self._run_local,
            "watchdog_deadline",
            None,
        )
        previous_timeout = getattr(
            self._run_local,
            "watchdog_timeout_sec",
            None,
        )
        previous_sink = getattr(
            self._run_local,
            "watchdog_timing_sink",
            None,
        )
        now = time.monotonic()
        deadline = now + timeout_sec
        if isinstance(previous_deadline, (int, float)):
            deadline = min(deadline, float(previous_deadline))
        self._run_local.watchdog_stage = stage_key
        self._run_local.watchdog_timeout_sec = timeout_sec
        self._run_local.watchdog_deadline = deadline
        self._run_local.watchdog_timing_sink = timing_sink
        try:
            yield timeout_sec
        finally:
            self._run_local.watchdog_stage = previous_stage
            self._run_local.watchdog_deadline = previous_deadline
            self._run_local.watchdog_timeout_sec = previous_timeout
            self._run_local.watchdog_timing_sink = previous_sink

    def _invoke_with_watchdog(
        self,
        command: Sequence[str],
        *,
        timeout_sec: float,
        env_extra: Mapping[str, str] | None,
        stage: str,
    ) -> dict[str, Any]:
        if self.worker_runner is _default_worker_runner:
            return _call_runner(
                self.worker_runner,
                command,
                cwd=self.workspace_root,
                timeout_sec=timeout_sec,
                env_extra=env_extra,
            )
        result_box: dict[str, Any] = {}

        def _run() -> None:
            try:
                result_box["payload"] = _call_runner(
                    self.worker_runner,
                    command,
                    cwd=self.workspace_root,
                    timeout_sec=timeout_sec,
                    env_extra=env_extra,
                )
            except BaseException as exc:  # noqa: BLE001 - re-raised caller side
                result_box["error"] = exc

        thread = threading.Thread(
            target=_run,
            name=f"vf-watchdog-{stage or 'worker'}",
            daemon=True,
        )
        thread.start()
        thread.join(timeout_sec)
        if thread.is_alive():
            raise self._worker_timeout_failure(stage, timeout_sec)
        if "error" in result_box:
            raise result_box["error"]
        if "payload" not in result_box:
            raise _cli_bridge.WorkerBridgeError("invalid_worker_json")
        return result_box["payload"]

    def _resolve_shared_video_cache_dir(
        self,
        shared_cache_dir: str | Path | None = None,
        *,
        fallback_video: Path | str | None = None,
    ) -> str:
        raw = str(shared_cache_dir or "").strip()
        if not raw:
            raw = (
                os.environ.get("VF_STUDIO_VIDEO_CACHE_DIR", "").strip()
                or os.environ.get("VF_SHARED_CACHE_DIR", "").strip()
            )
        if not raw and fallback_video is not None:
            video = Path(fallback_video).expanduser().resolve()
            raw = str(video.parent / "_vf_cache")
        if not raw:
            return ""
        path = Path(raw).expanduser()
        if not path.is_absolute():
            path = self.workspace_root / path
        return str(path.resolve())

    def _spec_shared_video_cache_dir(self, spec: StudioRunSpec) -> str:
        raw = str(getattr(spec, "shared_cache_dir", "") or "").strip()
        if raw:
            return self._resolve_shared_video_cache_dir(raw)
        fallback: Path | None = None
        for item in spec.inputs:
            try:
                candidate = self._abs_input_path(item.path)
            except (TypeError, ValueError, OSError):
                continue
            if candidate.is_file():
                fallback = candidate
                break
        return self._resolve_shared_video_cache_dir(
            None,
            fallback_video=fallback,
        )

    @contextmanager
    def _decup_cache_env_scope(
        self,
        shared_cache_dir: str | Path | None,
        *,
        video: Path | str | None = None,
    ) -> Iterator[str]:
        previous = self._vault_env_extra
        env = dict(previous or self._vault_env_for(None))
        resolved = self._resolve_shared_video_cache_dir(
            shared_cache_dir,
            fallback_video=video,
        )
        if not resolved and isinstance(previous, Mapping):
            previous_shared = str(
                previous.get("VF_STUDIO_VIDEO_CACHE_DIR")
                or previous.get("VF_SHARED_CACHE_DIR")
                or ""
            ).strip()
            if previous_shared:
                resolved = self._resolve_shared_video_cache_dir(
                    previous_shared
                )
        if resolved:
            env["VF_STUDIO_VIDEO_CACHE_DIR"] = resolved
            env["VF_SHARED_CACHE_DIR"] = resolved
        self._vault_env_extra = env
        try:
            yield resolved
        finally:
            self._vault_env_extra = previous

    @contextmanager
    def _vault_env_scope(self, spec: StudioRunSpec) -> Iterator[None]:
        previous = self._vault_env_extra
        previous_shared = self._active_shared_cache_dir
        env = self._vault_env_for(spec.vault_data_dir)
        explicit_shared = str(
            getattr(spec, "shared_cache_dir", "") or ""
        ).strip()
        shared_cache_dir = self._spec_shared_video_cache_dir(spec)
        if shared_cache_dir:
            env["VF_STUDIO_VIDEO_CACHE_DIR"] = shared_cache_dir
            env["VF_SHARED_CACHE_DIR"] = shared_cache_dir
        if explicit_shared:
            resolved_explicit = self._resolve_shared_video_cache_dir(
                explicit_shared
            )
            env["VF_STUDIO_CACHE_DIR"] = resolved_explicit
            self._active_shared_cache_dir = resolved_explicit
        else:
            self._active_shared_cache_dir = ""
        self._vault_env_extra = env
        try:
            yield
        finally:
            self._vault_env_extra = previous
            self._active_shared_cache_dir = previous_shared

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def run(
        self,
        spec: StudioRunSpec,
        *,
        output_dir: Path | str | None = None,
        runner: WorkerRunner | None = None,
        resume: bool = False,
        quiet: bool = False,
    ) -> StudioRunReport:
        load_workspace_env()
        active = self
        if runner is not None:
            active = StudioRunner(
                workspace_root=self.workspace_root,
                worker_runner=runner,
                timeout_sec=self.timeout_sec,
            )
        with active._vault_env_scope(spec):
            if spec.mode == "batch_independent":
                return active.run_batch(
                    spec,
                    output_dir=output_dir,
                    resume=resume,
                    quiet=quiet,
                )
            if spec.mode == "short_from_long":
                return active._run_short_from_long(
                    spec,
                    output_dir=output_dir,
                    resume=resume,
                    quiet=quiet,
                )
            if spec.mode == "multi_source":
                return active._run_job(
                    spec,
                    output_dir=output_dir,
                    inputs=list(spec.inputs),
                    mode="multi_source",
                    resume=resume,
                    quiet=quiet,
                )
            if spec.mode == "short_standalone":
                short_updates: dict[str, Any] = {
                    "aspect_preset": "portrait_9_16",
                    "auto_graphic": True,
                }
                if "stages" not in spec.model_fields_set:
                    short_updates["stages"] = [
                        "decup",
                        "mograph",
                        "captions",
                        "audio",
                        "finalize",
                    ]
                if "planner_mode" not in spec.model_fields_set:
                    short_updates["planner_mode"] = "off"
                if not str(spec.motion_template or "").strip():
                    short_updates["motion_template"] = "lower_third"
                spec = spec.model_copy(update=short_updates)
                return active._run_job(
                    spec,
                    output_dir=output_dir,
                    inputs=list(spec.inputs),
                    mode="short_standalone",
                    resume=resume,
                    quiet=quiet,
                )
            return active._run_job(
                spec,
                output_dir=output_dir,
                inputs=list(spec.inputs),
                mode="single",
                resume=resume,
                quiet=quiet,
            )

    def run_spec(
        self,
        spec: StudioRunSpec,
        *,
        output_dir: Path | str | None = None,
        runner: WorkerRunner | None = None,
        resume: bool = False,
        quiet: bool = False,
    ) -> StudioRunReport:
        return self.run(
            spec,
            output_dir=output_dir,
            runner=runner,
            resume=resume,
            quiet=quiet,
        )

    def run_plan_only(
        self,
        spec: StudioRunSpec,
        *,
        output_dir: Path | str | None = None,
        runner: WorkerRunner | None = None,
        resume: bool = False,
        quiet: bool = False,
    ) -> StudioRunReport:
        """Run decup + plan only, producing ``edit_plan.json`` without media."""
        plan_spec = spec.model_copy(
            update={"stages": ["decup", "plan"], "render_melt": False}
        )
        return self.run(
            plan_spec,
            output_dir=output_dir,
            runner=runner,
            resume=resume,
            quiet=quiet,
        )

    def run_single(
        self,
        spec: StudioRunSpec,
        *,
        output_dir: Path | str | None = None,
        runner: WorkerRunner | None = None,
        resume: bool = False,
        quiet: bool = False,
    ) -> StudioRunReport:
        return self.run(
            spec,
            output_dir=output_dir,
            runner=runner,
            resume=resume,
            quiet=quiet,
        )

    def _batch_child_report(
        self,
        *,
        spec: StudioRunSpec,
        root: Path,
        item: MediaInputSpec,
        item_path: Path,
        index: int,
        used_names: set[str],
        resume: bool,
        quiet: bool,
    ) -> StudioRunReport:
        stem = item_path.stem or f"video_{index + 1:02d}"
        slug = _slug_asset_id(stem, f"video_{index + 1:02d}")
        folder_name = slug
        suffix = 2
        while folder_name in used_names:
            folder_name = f"{slug}_{suffix}"
            suffix += 1
        used_names.add(folder_name)
        child_spec = spec.model_copy(
            update={
                "mode": "single",
                "inputs": [item],
                "output_dir": str(root / folder_name),
            }
        )
        try:
            child = self._run_job(
                child_spec,
                output_dir=root / folder_name,
                inputs=[item],
                mode="single",
                item_index=index,
                resume=resume,
                quiet=quiet,
            )
        except Exception as exc:  # noqa: BLE001 - batch isolation boundary
            child = StudioRunReport(
                ok=False,
                mode="single",
                output_dir=str(root / folder_name),
                input_path=str(item_path),
                input_paths=[str(item_path)],
                decup_engine=spec.decup_engine,
                decup_profile=spec.decup_profile,
                channel_profile=spec.channel_profile,
                item_index=index,
                stages_failed=["setup"],
                errors=[
                    {
                        "stage": "setup",
                        "code": type(exc).__name__,
                        "message": str(exc),
                        "item_index": index,
                        "input": str(item_path),
                    }
                ],
            )
        child.item_index = index
        return child

    def _write_batch_outputs(
        self,
        report: StudioRunReport,
        root: Path,
    ) -> None:
        try:
            self._write_batch_run_summary(report, root)
        except OSError:
            report.warnings.append("run_summary_write_failed")
        try:
            write_json_atomic(root / "studio_batch_report.json", report)
        except OSError:
            report.warnings.append("batch_report_write_failed")

    def run_batch(
        self,
        spec: StudioRunSpec,
        *,
        output_dir: Path | str | None = None,
        runner: WorkerRunner | None = None,
        resume: bool = False,
        quiet: bool = False,
    ) -> StudioRunReport:
        load_workspace_env()
        active = self
        if runner is not None:
            active = StudioRunner(
                workspace_root=self.workspace_root,
                worker_runner=runner,
                timeout_sec=self.timeout_sec,
            )
        with active._vault_env_scope(spec):
            started = time.perf_counter()
            root = Path(
                output_dir
                or spec.output_dir
                or (Path.cwd() / "studio_batch_out")
            ).expanduser().resolve()
            root.mkdir(parents=True, exist_ok=True)
            report = _new_batch_report(spec, root)
            if not spec.inputs:
                report.ok = False
                report.errors.append(
                    {
                        "stage": "setup",
                        "code": "missing_inputs",
                        "message": "batch_independent requires at least one input",
                    }
                )
                report.stages_failed.append("setup")
                report.elapsed_sec = round(time.perf_counter() - started, 3)
                report.timings_sec["total"] = report.elapsed_sec
                try:
                    active._write_batch_run_summary(report, root)
                except OSError:
                    report.warnings.append("run_summary_write_failed")
                return report
            used_names: set[str] = set()
            for index, item in enumerate(spec.inputs):
                item_path = active._abs_input_path(item.path)
                child = active._batch_child_report(
                    spec=spec,
                    root=root,
                    item=item,
                    item_path=item_path,
                    index=index,
                    used_names=used_names,
                    resume=resume,
                    quiet=quiet,
                )
                report.items.append(child)
                if not child.ok:
                    for error in child.errors:
                        aggregated = dict(error)
                        aggregated.setdefault("item_index", index)
                        aggregated.setdefault("input", str(item_path))
                        report.errors.append(aggregated)
            report.ok = bool(report.items) and all(
                item.ok for item in report.items
            )
            report.stages_completed = _ordered_unique_stages(report.items, "stages_completed")
            report.stages_skipped = _ordered_unique_stages(report.items, "stages_skipped")
            report.stages_failed = _ordered_unique_stages(report.items, "stages_failed")
            report.stages_reused = _ordered_unique_stages(report.items, "stages_reused")
            report.stages_executed = _ordered_unique_stages(report.items, "stages_executed")
            report.elapsed_sec = round(time.perf_counter() - started, 3)
            report.timings_sec["total"] = report.elapsed_sec
            active._write_batch_outputs(report, root)
            return report

    def compare_decup(
        self,
        video_path: Path | str,
        output_dir: Path | str,
        *,
        decup_profile: DecupProfile = "balanced",
        channel_profile: str = "default",
        aspect_preset: str = "landscape_16_9",
        auto_approve_clean: bool = False,
        decup_max_attempts: int = 4,
        shared_cache_dir: str | Path | None = None,
        runner: WorkerRunner | None = None,
        golden_json: str | Path | None = None,
    ) -> dict[str, Any]:
        if aspect_preset not in {
            "landscape_16_9",
            "portrait_9_16",
            "square_1_1",
        }:
            raise ValueError("invalid_aspect_preset")
        load_workspace_env()
        active = self
        if runner is not None:
            active = StudioRunner(
                workspace_root=self.workspace_root,
                worker_runner=runner,
                timeout_sec=self.timeout_sec,
            )
        video = active._abs_input_path(video_path)
        root = Path(output_dir).expanduser().resolve()
        root.mkdir(parents=True, exist_ok=True)
        golden_model = (
            golden_from_value(golden_json) if golden_json is not None else None
        )
        try:
            profile = load_channel_profile(
                channel_profile,
                search_from=active.workspace_root,
            )
        except ValueError:
            profile = load_channel_profile("default")
            channel_profile = "default"
        glossary = list(profile.default_glossary)
        engines: dict[str, dict[str, Any]] = {}
        with active._decup_cache_env_scope(
            shared_cache_dir,
            video=video,
        ) as resolved_shared_cache:
            for engine in ("vf_cut", "vf_decup"):
                folder = "cut" if engine == "vf_cut" else "decup"
                engine_out = root / folder
                layout = ensure_project_layout(engine_out)
                engines[engine] = active._compare_one_engine(
                    engine=engine,
                    video=video,
                    output_dir=engine_out,
                    layout_intermediarios=layout.intermediarios_dir,
                    decup_profile=decup_profile,
                    aspect_preset=aspect_preset,
                    glossary=glossary,
                    auto_approve_clean=auto_approve_clean,
                    max_attempts=decup_max_attempts,
                )
        cut = engines["vf_cut"]
        decup = engines["vf_decup"]
        stem = strip_final_suffix(video.stem or "video")
        report_engines = {
            name: dict(summary) for name, summary in engines.items()
        }
        for engine, folder in (("vf_cut", "cut"), ("vf_decup", "decup")):
            raw_path = str(engines[engine].get("kdenlive_path") or "")
            if not raw_path:
                continue
            source = Path(raw_path).expanduser()
            if not source.is_absolute():
                source = root / source
            if not source.is_file():
                continue
            alias = root / folder / f"{stem}_{engine}_final.kdenlive"
            try:
                if source.resolve() != alias.resolve():
                    alias.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(source, alias)
                report_engines[engine]["kdenlive_path"] = str(alias.resolve())
            except OSError:
                report_engines[engine]["kdenlive_path"] = str(source)
        source_duration = _probe_duration_seconds(video)
        report = build_decup_comparison(
            engines=report_engines,
            profile=decup_profile,
            golden=golden_model,
            golden_mode=(
                "explicit_golden"
                if golden_json is not None
                else "auto_baseline"
            ),
            video_name=video.name,
            source_duration_sec=source_duration,
            output_dir=root,
        )
        html_path = render_decup_comparison_html(
            report,
            root / "decup_comparison.html",
            video_stem=stem,
        )
        comparison_errors: list[str] = []
        for engine_name in ("vf_cut", "vf_decup"):
            summary = report_engines.get(engine_name)
            comparison_errors.extend(
                _comparison_engine_structural_errors(
                    engine_name,
                    summary if isinstance(summary, Mapping) else {},
                )
            )
        degraded_engines = [
            engine_name
            for engine_name in ("vf_cut", "vf_decup")
            if _comparison_engine_best_effort(
                report_engines.get(engine_name)
            )
        ]
        payload: dict[str, Any] = {
            "schema_version": 1,
            "ok": not comparison_errors,
            "errors": list(comparison_errors),
            "comparison_errors": list(comparison_errors),
            "degraded_engines": list(degraded_engines),
            "video": str(video),
            "output_dir": str(root),
            "decup_profile": decup_profile,
            "channel_profile": channel_profile,
            "aspect_preset": aspect_preset,
            "shared_cache_dir": resolved_shared_cache,
            "engines": engines,
            "cut": cut,
            "decup": decup,
            "comparison": report.comparison,
            "results": [cut, decup],
            "outputs": {
                "vf_cut": "cut",
                "vf_decup": "decup",
            },
            "comparison_path": str((root / "decup_comparison.json").resolve()),
            "comparison_html_path": str(html_path.resolve()),
            "golden_mode": report.golden_mode,
            "golden_reference": (
                report.golden.model_dump(mode="json")
                if report.golden is not None
                else None
            ),
            "golden_metrics": {
                name: metric.model_dump(mode="json")
                for name, metric in report.engines.items()
            },
            "winner": report.winner,
            "winner_suggested": report.winner,
            "word_diff": report.word_diff,
            "word_diff_total": report.word_diff_total,
            "warnings": _dedupe_prefixed_warnings(report.warnings),
            "benchmark": report.model_dump(mode="json"),
            "generated_at_utc": _utc_now(),
        }
        write_json_atomic(root / "decup_comparison.json", payload)
        return payload

    # ------------------------------------------------------------------
    # Doctor: objective pre-flight (environment + engines + Vault)
    # ------------------------------------------------------------------
    def _invoke_json_any(
        self,
        command: Sequence[str],
        *,
        allow_nonzero: bool = False,
    ) -> Any:
        if self.worker_runner is _default_worker_runner:
            env = dict(os.environ)
            env["PYTHONUTF8"] = "1"
            env_extra = self._vault_env_extra
            if env_extra:
                env.update(env_extra)
            popen_kwargs: dict[str, Any] = {
                "cwd": self.workspace_root,
                "env": env,
                "stdin": subprocess.DEVNULL,
                "stdout": subprocess.PIPE,
                "stderr": subprocess.PIPE,
                "text": True,
                "encoding": "utf-8",
                "errors": "replace",
            }
            if sys.platform == "win32":
                popen_kwargs["creationflags"] = getattr(
                    subprocess,
                    "CREATE_NO_WINDOW",
                    0,
                ) | getattr(
                    subprocess,
                    "CREATE_NEW_PROCESS_GROUP",
                    0,
                )
            else:
                popen_kwargs["start_new_session"] = True
            process: subprocess.Popen[str] | None = None
            try:
                try:
                    process = subprocess.Popen(
                        [str(item) for item in command],
                        **popen_kwargs,
                    )
                except OSError as exc:
                    raise _cli_bridge.WorkerBridgeError(
                        "worker_launch_failed",
                        stderr_tail=str(exc),
                    ) from exc
                timed_out: subprocess.TimeoutExpired | None = None
                stdout = ""
                stderr = ""
                try:
                    stdout, stderr = process.communicate(
                        timeout=min(self.timeout_sec, 60.0)
                    )
                except subprocess.TimeoutExpired as exc:
                    timed_out = exc
                    kill_process_tree(process)
                finally:
                    if timed_out is not None:
                        try:
                            stdout, stderr = process.communicate(timeout=5.0)
                        except (subprocess.TimeoutExpired, ValueError):
                            stdout, stderr = "", ""
                if timed_out is not None:
                    raise _cli_bridge.WorkerBridgeError(
                        "worker_timeout",
                        stderr_tail=(stderr or str(timed_out))[-2000:],
                    ) from timed_out
                returncode = process.returncode
                stderr_tail = (stderr or "")[-2000:]
                if returncode != 0 and not allow_nonzero:
                    raise _cli_bridge.WorkerBridgeError(
                        "worker_failed",
                        returncode=returncode,
                        stderr_tail=stderr_tail,
                    )
                try:
                    payload = json.loads(stdout or "")
                except json.JSONDecodeError as exc:
                    if allow_nonzero:
                        raise _cli_bridge.WorkerBridgeError(
                            "worker_failed",
                            returncode=returncode,
                            stderr_tail=stderr_tail,
                        ) from exc
                    raise _cli_bridge.WorkerBridgeError(
                        "invalid_worker_json",
                        returncode=returncode,
                        stderr_tail=stderr_tail,
                    ) from exc
                if returncode != 0 and not isinstance(
                    payload, (dict, list)
                ):
                    raise _cli_bridge.WorkerBridgeError(
                        "worker_failed",
                        returncode=returncode,
                        stderr_tail=stderr_tail,
                    )
                return payload
            finally:
                if process is not None and process.poll() is None:
                    kill_process_tree(process)
                    try:
                        process.communicate(timeout=5.0)
                    except (subprocess.TimeoutExpired, ValueError):
                        pass
        return _call_runner(
            self.worker_runner,
            command,
            cwd=self.workspace_root,
            timeout_sec=self.timeout_sec,
            require_dict=False,
        )

    @staticmethod
    def _worker_failure_payload(exc: BaseException) -> dict[str, Any]:
        code = (
            exc.code
            if isinstance(exc, _cli_bridge.WorkerBridgeError)
            else type(exc).__name__
        )
        return {
            "ok": False,
            "error_code": code,
            "message": str(exc),
        }

    def _health_worker_payload(
        self,
        command: Sequence[str],
    ) -> Any:
        try:
            return self._invoke(command)
        except Exception as exc:  # noqa: BLE001 - health aggregates failures
            return self._worker_failure_payload(exc)

    @staticmethod
    def _doctor_engine_error(
        engine: DecupEngine,
        exc: BaseException,
    ) -> dict[str, Any]:
        code = (
            exc.code
            if isinstance(exc, _cli_bridge.WorkerBridgeError)
            else type(exc).__name__
        )
        details: dict[str, Any] = {
            "error_code": code,
            "message": str(exc),
        }
        stderr_tail = str(getattr(exc, "stderr_tail", "") or "")
        if stderr_tail:
            details["stderr_tail"] = stderr_tail
        return DecupHealth(
            ok=False,
            engine=engine,
            details=details,
        ).model_dump(mode="json")

    def _doctor_decup_engine_safe(
        self,
        engine: DecupEngine,
    ) -> dict[str, Any]:
        try:
            return self._doctor_decup_engine(engine)
        except Exception as exc:  # noqa: BLE001 - isolate engine probe
            return self._doctor_engine_error(engine, exc)

    def _doctor_vault_failure(
        self,
        data_dir: str,
        exc: BaseException,
    ) -> tuple[dict[str, Any], list[str], dict[str, str]]:
        code = str(getattr(exc, "code", "") or type(exc).__name__)
        resolved = resolve_vault_data_dir(
            data_dir or None,
            workspace_root=self.workspace_root,
        )
        info: dict[str, Any] = {
            "available": False,
            "data_dir": str(resolved),
            "approved_counts": {
                "video": 0,
                "image": 0,
                "sfx": 0,
                "music": 0,
                "templates": 0,
            },
            "error_code": code,
        }
        return (
            info,
            ["vault_unavailable"],
            {"vault_unavailable": _VAULT_FIX_HINT},
        )

    def _doctor_vault_safe(
        self,
        data_dir: str,
    ) -> tuple[dict[str, Any], list[str], dict[str, str]]:
        try:
            return self._doctor_vault(data_dir)
        except Exception as exc:  # noqa: BLE001 - isolate Vault probe
            return self._doctor_vault_failure(data_dir, exc)

    @staticmethod
    def _vault_media_count(adapter: VaultAdapter, media_type: str) -> int:
        payload = adapter.query_request(
            {
                "media_type": media_type,
                "query": "",
                "limit": 100000,
                "min_score": 0.0,
                "cooldown_window": 0,
                "recent_used_ids": [],
                "strict_enum": False,
                "no_embed": True,
            }
        )
        raw_results = payload.get("results")
        if not isinstance(raw_results, list):
            raw_results = payload.get("items")
        if not isinstance(raw_results, list):
            raw_results = payload.get("assets")
        if isinstance(raw_results, list):
            return len(raw_results)
        if isinstance(payload.get("count"), int) and not isinstance(
            payload.get("count"), bool
        ):
            return int(payload["count"])
        raise ValueError("invalid_count_payload")

    def _vault_templates_count(self, resolved: Path) -> int:
        command = self._vault_command(
            "templates",
            "--json",
            "--data-dir",
            str(resolved),
        )
        raw_templates = self._invoke_json_any(command)
        if isinstance(raw_templates, list):
            return len(raw_templates)
        if isinstance(raw_templates, Mapping) and isinstance(
            raw_templates.get("templates"), list
        ):
            return len(raw_templates["templates"])
        raise ValueError("invalid_templates_payload")

    def _doctor_decup_engine(self, engine: DecupEngine) -> dict[str, Any]:
        package, binary = _ENGINE_WORKER[engine]
        command = self._worker_command(
            package,
            binary,
            "health",
            "--no-probe-aligner",
        )
        try:
            payload = self._invoke_json_any(command, allow_nonzero=True)
        except Exception as exc:  # noqa: BLE001 - doctor aggregates failures
            return self._doctor_engine_error(engine, exc)
        raw = payload if isinstance(payload, Mapping) else {}
        raw_details = raw.get("details")
        details = (
            dict(raw_details)
            if isinstance(raw_details, Mapping)
            else dict(raw)
        )
        ok = raw.get("ok") is True
        if not ok:
            details.setdefault(
                "error_code",
                str(raw.get("error_code") or "health_failed"),
            )
        return DecupHealth(
            ok=ok,
            engine=engine,
            version=str(raw.get("version") or raw.get("package_version") or ""),
            protocol_version=str(raw.get("protocol_version") or "1.0"),
            details=details,
        ).model_dump(mode="json")

    def _doctor_vault(
        self,
        data_dir: str,
    ) -> tuple[dict[str, Any], list[str], dict[str, str]]:
        counts = {
            "video": 0,
            "image": 0,
            "sfx": 0,
            "music": 0,
            "templates": 0,
        }
        resolved = resolve_vault_data_dir(
            data_dir or None,
            workspace_root=self.workspace_root,
        )
        info: dict[str, Any] = {
            "available": False,
            "data_dir": str(resolved),
            "approved_counts": counts,
        }
        warnings: list[str] = []
        fix_hints: dict[str, str] = {}
        runner = (
            None
            if self.worker_runner is _default_worker_runner
            else self.worker_runner
        )
        try:
            adapter = VaultAdapter(
                data_dir=resolved,
                workspace_root=self.workspace_root,
                runner=runner,
            )
            adapter.catalog_enum()
        except Exception as exc:  # noqa: BLE001 - Vault unavailable is reported
            code = str(getattr(exc, "code", "") or type(exc).__name__)
            info["error_code"] = code
            warnings.append("vault_unavailable")
            fix_hints["vault_unavailable"] = _VAULT_FIX_HINT
            return info, warnings, fix_hints
        info["available"] = True
        media_types = ("video", "image", "sfx", "music")
        results: dict[str, int] = {}
        statuses: dict[str, bool] = {}
        with ThreadPoolExecutor(max_workers=4) as executor:
            media_futures = {
                media_type: executor.submit(
                    self._vault_media_count,
                    adapter,
                    media_type,
                )
                for media_type in media_types
            }
            template_future = executor.submit(
                self._vault_templates_count,
                resolved,
            )
            for media_type in media_types:
                try:
                    results[media_type] = media_futures[
                        media_type
                    ].result()
                    statuses[media_type] = True
                except Exception:  # noqa: BLE001 - partial Vault stays actionable
                    statuses[media_type] = False
            try:
                results["templates"] = template_future.result()
                statuses["templates"] = True
            except Exception:  # noqa: BLE001 - optional template count
                statuses["templates"] = False
        failed_counts: set[str] = set()
        for media_type in media_types:
            if statuses[media_type]:
                counts[media_type] = results[media_type]
                continue
            failed_counts.add(media_type)
            warning = f"vault_count_failed:{media_type}"
            warnings.append(warning)
            fix_hints[warning] = _VAULT_FIX_HINT
        if statuses["templates"]:
            counts["templates"] = results["templates"]
        else:
            failed_counts.add("templates")
            warnings.append("vault_templates_failed")
            fix_hints["vault_templates_failed"] = _VAULT_FIX_HINT
        for media_type, value in counts.items():
            if value == 0 and media_type not in failed_counts:
                warning = f"vault_no_approved_{media_type}"
                warnings.append(warning)
                fix_hints[warning] = _VAULT_FIX_HINT
        return info, warnings, fix_hints

    @staticmethod
    def _doctor_llm_info() -> dict[str, Any]:
        base_url = str(os.environ.get("VF_LLM_BASE_URL", "")).strip()
        model = str(os.environ.get("VF_LLM_MODEL", "")).strip()
        return {
            "configured": bool(base_url and model),
            "base_url": base_url,
            "model": model,
            "api_key_set": bool(
                str(os.environ.get("VF_LLM_API_KEY", "")).strip()
            ),
        }

    def _doctor_media_apis(self) -> dict[str, Any]:
        load_workspace_env()
        legacy_paths = (
            self.workspace_root / "Legado" / "VF_Studio" / ".env",
            self.workspace_root / "Legado" / "BRolling" / ".env",
        )
        return {
            "pexels": bool(str(os.environ.get("PEXELS_API_KEY", "")).strip()),
            "pixabay": bool(str(os.environ.get("PIXABAY_API_KEY", "")).strip()),
            "unsplash": bool(
                str(os.environ.get("UNSPLASH_ACCESS_KEY", "")).strip()
            ),
            "coverr": bool(str(os.environ.get("COVERR_API_KEY", "")).strip()),
            "freesound": bool(
                str(os.environ.get("FREESOUND_API_KEY", "")).strip()
            ),
            "jamendo": bool(
                str(os.environ.get("JAMENDO_CLIENT_ID", "")).strip()
            ),
            "user_env_exists": user_env_path().is_file(),
            "legacy_env_detected": any(path.is_file() for path in legacy_paths),
        }

    def _doctor_disk_free_gb(self) -> float:
        try:
            usage = shutil.disk_usage(self.workspace_root)
        except OSError:
            try:
                usage = shutil.disk_usage(Path.cwd())
            except OSError:
                return 0.0
        free = getattr(usage, "free", None)
        if free is None:
            try:
                free = usage[2]
            except (TypeError, IndexError):
                free = 0
        try:
            return round(float(free) / (1024.0**3), 2)
        except (TypeError, ValueError):
            return 0.0

    @staticmethod
    def _doctor_approved_counts(vault_info: Mapping[str, Any]) -> dict[str, int]:
        raw = vault_info.get("approved_counts")
        source = raw if isinstance(raw, Mapping) else {}
        counts: dict[str, int] = {}
        for media_type in ("video", "image", "sfx", "music"):
            value = source.get(media_type, 0)
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                counts[media_type] = 0
                continue
            counts[media_type] = max(0, int(value))
        return counts

    @staticmethod
    def _doctor_apis(
        media_apis: Mapping[str, Any],
    ) -> tuple[dict[str, bool], bool]:
        apis = {
            name: bool(media_apis.get(name))
            for name in _BROLL_API_NAMES
        }
        any_broll = any(apis.get(name) for name in _BROLL_API_PROVIDERS)
        return apis, bool(any_broll)

    @staticmethod
    def _broll_ingest_external_requested(spec: StudioRunSpec) -> bool:
        return bool(getattr(spec, "ingest_external_to_vault", False))

    def _stage_shared_cache_root(self) -> str:
        raw = str(self._active_shared_cache_dir or "").strip()
        if not raw:
            raw = os.environ.get("VF_STUDIO_CACHE_DIR", "").strip()
        if raw:
            return str(Path(raw).expanduser().resolve())
        return ""

    def _broll_shared_cache_dir(self) -> str:
        shared = self._stage_shared_cache_root()
        if shared:
            return shared
        return str(resolve_shared_media_pool("broll"))

    def _append_broll_catalog_args(
        self,
        spec: StudioRunSpec,
        command: list[str],
        *,
        include_offline: bool = True,
    ) -> None:
        raw = str(
            getattr(spec, "shared_broll_catalog_path", "") or ""
        ).strip()
        if raw:
            path = Path(raw).expanduser()
            if not path.is_absolute():
                path = (self.workspace_root / path).resolve()
            else:
                path = path.resolve()
            command.extend(["--shared-catalog", str(path)])
        if include_offline and bool(getattr(spec, "offline", False)):
            command.append("--offline")

    def _audio_shared_cache_dir(self) -> str:
        shared = self._stage_shared_cache_root()
        if shared:
            return shared
        return str(resolve_shared_media_pool("audio"))

    def _probe_cache_dir(self) -> str:
        shared = self._stage_shared_cache_root()
        if shared:
            return str(Path(shared) / "probe_cache")
        return str(resolve_shared_media_pool("audio") / "probe_cache")

    def doctor(self, *, data_dir: str = "") -> dict[str, Any]:
        base = base_media_health()
        ffmpeg_ok = bool(base.get("ffmpeg"))
        ffprobe_ok = bool(base.get("ffprobe"))
        melt_ok = bool(base.get("melt_ok"))
        nvenc_raw = base.get("nvenc")
        nvenc_available = (
            bool(nvenc_raw.get("available"))
            if isinstance(nvenc_raw, Mapping)
            else False
        )
        playwright_ok = _playwright_available()
        disk_free_gb = self._doctor_disk_free_gb()
        warnings: list[str] = []
        fix_hints: dict[str, str] = {}
        if disk_free_gb < _DISK_FREE_MIN_GB:
            warnings.append("disk_space_low")
            fix_hints["disk_space_low"] = _DISK_SPACE_FIX_HINT
        if not ffmpeg_ok:
            warnings.append("ffmpeg_not_found")
            fix_hints["ffmpeg_not_found"] = _FFMPEG_FIX_HINT
        if not ffprobe_ok:
            warnings.append("ffprobe_not_found")
            fix_hints["ffprobe_not_found"] = _FFMPEG_FIX_HINT
        if not melt_ok:
            warnings.append("melt_not_found")
            fix_hints["melt_not_found"] = _MELT_FIX_HINT
        if not playwright_ok:
            warnings.append("playwright_not_found")
            fix_hints["playwright_not_found"] = _PLAYWRIGHT_FIX_HINT
        engine_names: tuple[DecupEngine, ...] = ("vf_cut", "vf_decup")
        with ThreadPoolExecutor(max_workers=4) as executor:
            engine_futures = {
                engine: executor.submit(
                    self._doctor_decup_engine_safe,
                    engine,
                )
                for engine in engine_names
            }
            vault_future = executor.submit(
                self._doctor_vault_safe,
                data_dir,
            )
            engines: dict[str, Any] = {}
            for engine in engine_names:
                try:
                    engines[engine] = engine_futures[engine].result()
                except Exception as exc:  # noqa: BLE001 - isolate engine probe
                    engines[engine] = self._doctor_engine_error(engine, exc)
            try:
                vault_info, vault_warnings, vault_hints = vault_future.result()
            except Exception as exc:  # noqa: BLE001 - isolate Vault probe
                vault_info, vault_warnings, vault_hints = (
                    self._doctor_vault_failure(data_dir, exc)
                )
        for name, payload in engines.items():
            if payload.get("ok") is not True:
                warning = f"decup_engine_failed:{name}"
                warnings.append(warning)
                fix_hints[warning] = _DECUP_ENGINE_FIX_HINT
        warnings.extend(vault_warnings)
        fix_hints.update(vault_hints)
        media_apis = self._doctor_media_apis()
        apis, any_broll_api_configured = self._doctor_apis(media_apis)
        approved_counts = self._doctor_approved_counts(vault_info)
        vault_inventory = {
            "available": vault_info.get("available") is True,
            "approved_counts": approved_counts,
        }
        if (
            approved_counts["video"] + approved_counts["image"] == 0
            and not any_broll_api_configured
        ):
            warnings.append("vault_no_broll_assets_and_no_broll_api")
            fix_hints["vault_no_broll_assets_and_no_broll_api"] = (
                _BROLL_SOURCES_FIX_HINT
            )
        engines_ok = all(
            payload.get("ok") is True for payload in engines.values()
        )
        ok = bool(
            ffmpeg_ok
            and ffprobe_ok
            and playwright_ok
            and engines_ok
            and vault_info.get("available") is True
        )
        return {
            "ok": ok,
            "version": __version__,
            "vf_core_version": vf_core_version,
            "workspace_root": str(self.workspace_root),
            "ffmpeg_ok": ffmpeg_ok,
            "ffprobe_ok": ffprobe_ok,
            "melt_ok": melt_ok,
            "nvenc_available": nvenc_available,
            "playwright_ok": playwright_ok,
            "disk_free_gb": disk_free_gb,
            "llm": self._doctor_llm_info(),
            "media_apis": media_apis,
            "apis": apis,
            "any_broll_api_configured": any_broll_api_configured,
            "decup_engines": engines,
            "vault": vault_info,
            "vault_inventory": vault_inventory,
            "warnings": _dedupe_strings(warnings),
            "fix_hints": fix_hints,
        }

    def health(
        self,
        *,
        include_workers: bool = True,
        data_dir: str = "",
    ) -> dict[str, Any]:
        static_checks: dict[str, Any] = {
            "workspace_root": str(self.workspace_root),
            "uv": shutil.which("uv") or "",
            "ffmpeg": shutil.which("ffmpeg") or "",
            "ffprobe": shutil.which("ffprobe") or "",
            "melt": str(find_melt()) if find_melt() is not None else "",
            "packages": {},
        }
        expected_packages = (
            "vf-core",
            "vf-cut",
            "vf-decup",
            "vf-vault",
            "vf-planner",
            "vf-mograph",
            "vf-broll",
            "vf-audio",
            "vf-captions",
            "vf-shorts",
            "vf-orchestrator",
        )
        for package in expected_packages:
            static_checks["packages"][package] = (
                self.workspace_root / "packages" / package
            ).is_dir()
        workers: dict[str, Any] = {}
        if include_workers:
            worker_commands: dict[str, list[str]] = {
                "vf-cut": self._worker_command(
                    "vf-cut",
                    "vf-cut",
                    "health",
                    "--no-probe-aligner",
                ),
                "vf-decup": self._worker_command(
                    "vf-decup",
                    "vf-decup",
                    "health",
                    "--no-probe-aligner",
                ),
                "vf-vault": self._vault_command(
                    "doctor",
                    "--json",
                    *(["--data-dir", data_dir] if data_dir else []),
                ),
                "vf-planner": self._worker_command(
                    "vf-planner",
                    "vf-planner",
                    "health",
                ),
                "vf-mograph": self._worker_command(
                    "vf-mograph",
                    "vf-mograph",
                    "health",
                ),
                "vf-broll": self._worker_command(
                    "vf-broll",
                    "vf-broll",
                    "health",
                ),
                "vf-audio": self._worker_command(
                    "vf-audio",
                    "vf-audio",
                    "health",
                ),
                "vf-captions": self._worker_command(
                    "vf-captions",
                    "vf-captions",
                    "health",
                ),
                "vf-shorts": self._worker_command(
                    "vf-shorts",
                    "vf-shorts",
                    "health",
                ),
            }
            with ThreadPoolExecutor(max_workers=4) as executor:
                futures = {
                    name: executor.submit(
                        self._health_worker_payload,
                        command,
                    )
                    for name, command in worker_commands.items()
                }
                for name, future in futures.items():
                    try:
                        workers[name] = future.result()
                    except Exception as exc:  # noqa: BLE001 - isolate worker
                        workers[name] = self._worker_failure_payload(exc)
        static_ok = bool(static_checks["uv"]) and all(
            static_checks["packages"].values()
        )
        workers_ok = all(
            isinstance(payload, Mapping) and payload.get("ok") is True
            for payload in workers.values()
        )
        return {
            "ok": bool(static_ok and (workers_ok if include_workers else True)),
            "version": __version__,
            "vf_core_version": vf_core_version,
            "workspace_root": str(self.workspace_root),
            "checks": static_checks,
            "workers": workers,
            "modes": [
                "single",
                "batch_independent",
                "multi_source",
                "short_from_long",
                "short_standalone",
            ],
            "stages": list(FIXED_STAGE_ORDER),
            "planner_modes": ["llm_api", "explicit_plan", "off"],
            "decup_engines": ["vf_cut", "vf_decup"],
            "individual_mcps": {
                "vf_core": "vf-core",
                "vf_cut": "vf-cut-mcp",
                "vf_decup": "vf-decup-mcp",
                "vf_vault": "vf-vault-mcp",
                "vf_planner": "vf-planner-mcp",
                "vf_mograph": "vf-mograph-mcp",
                "vf_broll": "vf-broll-mcp",
                "vf_audio": "vf-audio-mcp",
                "vf_captions": "vf-captions-mcp",
                "vf_shorts": "vf-shorts-mcp",
            },
        }

    def catalog_enum(
        self,
        *,
        data_dir: str = "",
        force_refresh: bool = False,
    ) -> dict[str, Any]:
        cache_key = str(data_dir)
        cached_payload: dict[str, Any] | None = None
        with self._catalog_enum_cache_lock:
            if not force_refresh and cache_key in self._catalog_enum_cache:
                cached_payload = json.loads(
                    json.dumps(self._catalog_enum_cache[cache_key])
                )
        if cached_payload is not None:
            self._bump_cache_stat("vault", True)
            return cached_payload
        command = self._vault_command(
            "catalog-enum",
            *(["--data-dir", data_dir] if data_dir else []),
        )
        payload = self._invoke(command)
        if "tags_by_type" not in payload:
            raise _cli_bridge.WorkerBridgeError("invalid_worker_json")
        stored = json.loads(json.dumps(payload))
        with self._catalog_enum_cache_lock:
            _bounded_cache_put(
                self._catalog_enum_cache,
                cache_key,
                stored,
                _CATALOG_ENUM_CACHE_LIMIT,
            )
        self._bump_cache_stat("vault", False)
        return payload

    def capabilities(self) -> dict[str, Any]:
        return {
            "name": "vf-orchestrator",
            "version": __version__,
            "modes": [
                "single",
                "batch_independent",
                "multi_source",
                "short_from_long",
                "short_standalone",
            ],
            "stages": list(FIXED_STAGE_ORDER),
            "planner_modes": ["llm_api", "explicit_plan", "off"],
            "decup_engines": ["vf_cut", "vf_decup"],
            "decup_profiles": ["conservative", "balanced", "aggressive"],
            "layer": "mcp-facade",
            "individual_mcps_supported": True,
            "individual_mcps": {
                "vf_cut": "vf-cut-mcp",
                "vf_decup": "vf-decup-mcp",
                "vf_vault": "vf-vault-mcp",
                "vf_planner": "vf-planner-mcp",
                "vf_mograph": "vf-mograph-mcp",
                "vf_broll": "vf-broll-mcp",
                "vf_audio": "vf-audio-mcp",
                "vf_captions": "vf-captions-mcp",
                "vf_shorts": "vf-shorts-mcp",
            },
        }

    # ------------------------------------------------------------------
    # Internal execution: single project (also one batch item)
    # ------------------------------------------------------------------
    def _run_job(
        self,
        spec: StudioRunSpec,
        *,
        output_dir: Path | str | None,
        inputs: Sequence[MediaInputSpec],
        mode: str,
        item_index: int | None = None,
        resume: bool = False,
        quiet: bool = False,
    ) -> StudioRunReport:
        started = time.perf_counter()
        normalized_inputs = [
            item
            if isinstance(item, MediaInputSpec)
            else MediaInputSpec.model_validate(item)
            for item in inputs
        ]
        report = StudioRunReport(
            ok=False,
            mode=mode,
            run_id=uuid4().hex,
            decup_engine=spec.decup_engine,
            decup_profile=spec.decup_profile,
            channel_profile=spec.channel_profile,
            recipe_slug=spec.recipe_slug,
            aspect_preset=spec.aspect_preset,
            stages_requested=list(spec.ordered_stages()),
            item_index=item_index,
            input_paths=[str(item.path) for item in normalized_inputs],
        )
        self._begin_cache_stats()
        if mode == "multi_source" and not any(
            item.role in {"a_roll", "audio_narrator"}
            for item in normalized_inputs
        ):
            raise ValueError("multi_source_missing_audio_track")
        current_job_path: Path | None = None
        job: JobState | None = None
        layout = None
        profile: ChannelProfile | None = None
        resolved_output: Path | None = None
        try:
            if not normalized_inputs:
                raise StageFailure(
                    "setup",
                    "missing_inputs",
                    "at least one input is required",
                )
            primary = self._primary_input(normalized_inputs)
            primary_path = self._abs_input_path(primary.path)
            report.input_path = str(primary_path)
            report.input_paths = [
                str(self._abs_input_path(item.path))
                for item in normalized_inputs
            ]
            resolved_output = Path(
                output_dir
                or spec.output_dir
                or (primary_path.parent / f"{primary_path.stem}_studio_out")
            ).expanduser().resolve()
            report.output_dir = str(resolved_output)
            self._reset_job_inputs_guard(resolved_output)
            layout = ensure_project_layout(resolved_output)
            try:
                profile = load_channel_profile(
                    spec.channel_profile,
                    search_from=self.workspace_root,
                )
            except ValueError as exc:
                raise StageFailure(
                    "setup",
                    "unknown_channel_profile",
                    f"unknown_channel_profile: {spec.channel_profile}",
                ) from exc
            engine, decup_profile = self._effective_decup_selection(spec, profile)
            report.decup_engine = engine
            report.decup_profile = decup_profile
            report.channel_profile = profile.name
            explicit_plan, explicit_recipe = (
                self._load_explicit_plan_preflight_inputs(spec)
            )
            self._preflight_studio_environment(
                spec,
                resolved_output=resolved_output,
                primary_path=primary_path,
                explicit_plan=explicit_plan,
                explicit_recipe=explicit_recipe,
                report=report,
            )
            self._preflight_dark_broll_media(
                spec,
                profile,
                normalized_inputs,
            )
            stem = strip_final_suffix(primary_path.stem or "video")
            existing = self._find_existing_job_path(
                resolved_output,
                layout,
                stem,
            )
            if existing is not None:
                try:
                    current_job_path = existing
                    job = read_json_model(existing, JobState)
                    report.job_state_path = str(existing)
                    self._register_job_inputs(
                        existing,
                        merge_media_inputs(job.inputs, normalized_inputs),
                    )
                except (OSError, ValueError, ValidationError):
                    report.warnings.append("existing_job_state_unreadable")
                    current_job_path = None
                    job = None
            parallel_skip_stages: set[str] = set()
            ordered_stages = spec.ordered_stages()
            total_stages = max(1, len(ordered_stages))
            previous_state = (
                self._load_studio_state(layout) if resume else {}
            )
            resume_chain_ok = True
            for stage_index, stage in enumerate(ordered_stages, start=1):
                stage_started = time.perf_counter()
                progress_prefix = f"[{stage_index}/{total_stages}] {stage}..."
                _emit_progress(quiet, f"{progress_prefix} inicio")
                try:
                    with self._stage_watchdog(
                        spec,
                        stage,
                        timing_sink=report.timings_sec,
                    ):
                        if stage in parallel_skip_stages:
                            parallel_skip_stages.discard(stage)
                            elapsed_parallel = round(
                                time.perf_counter() - stage_started,
                                3,
                            )
                            report.timings_sec[stage] = elapsed_parallel
                            _emit_progress(
                                quiet,
                                f"{progress_prefix} ok ({elapsed_parallel:.2f}s)",
                            )
                            continue
                        if stage != "decup" and current_job_path is None:
                            raise StageFailure(
                                stage,
                                "job_state_missing",
                                "job_state not found; run the decup stage first",
                            )
                        reusable = False
                        if (
                            current_job_path is not None
                            and job is not None
                            and self._stage_is_done(job, stage)
                        ):
                            if resume:
                                reusable = (
                                    resume_chain_ok
                                    and self._resume_stage_valid(
                                        spec=spec,
                                        stage=stage,
                                        job=job,
                                        job_path=current_job_path,
                                        layout=layout,
                                        output_dir=resolved_output,
                                        primary=primary_path,
                                        previous_state=previous_state,
                                    )
                                )
                            else:
                                reusable = self._resume_artifacts_ready(
                                    spec,
                                    stage,
                                    layout,
                                )
                        decup_saved_plan_unclean = bool(
                            stage == "decup"
                            and current_job_path is not None
                            and not _decup_saved_plan_allows_reuse(
                                layout,
                                current_job_path,
                            )
                        )
                        if (
                            reusable
                            and stage == "decup"
                            and decup_saved_plan_unclean
                        ):
                            reusable = False
                        if reusable:
                            report.stages_skipped.append(stage)
                            report.stages_completed.append(stage)
                            if stage not in report.stages_reused:
                                report.stages_reused.append(stage)
                            self._hydrate_report_from_job(
                                report,
                                job,
                                current_job_path,
                            )
                            elapsed_reused = round(
                                time.perf_counter() - stage_started,
                                3,
                            )
                            report.timings_sec[stage] = elapsed_reused
                            _emit_progress(quiet, f"{progress_prefix} reused")
                            continue
                        if resume:
                            resume_chain_ok = False
                        if stage not in report.stages_executed:
                            report.stages_executed.append(stage)
                        manifest_key = _MANIFEST_STAGE_KEY.get(stage)
                        stage_manifest_path = None
                        if (
                            manifest_key
                            and current_job_path is not None
                            and job is not None
                        ):
                            stage_manifest_path = self._manifest_path_for_job(
                                job,
                                current_job_path,
                                resolved_output,
                                layout,
                                manifest_key,
                            )
                        transaction = (
                            transactional_stage(
                                current_job_path,
                                stage_manifest_path,
                            )
                            if current_job_path is not None
                            else nullcontext()
                        )
                        with transaction:
                            parallel_pair_ran = False
                            reordered_sequential_ran = False
                            if (
                                stage == "broll"
                                and "mograph" not in parallel_skip_stages
                                and self._parallel_prep_eligible(
                                    spec=spec,
                                    layout=layout,
                                    job=job,
                                    report=report,
                                )
                            ):
                                assert current_job_path is not None and job is not None
                                job = self._run_parallel_mograph_broll(
                                    spec=spec,
                                    job_path=current_job_path,
                                    job=job,
                                    output_dir=resolved_output,
                                    layout=layout,
                                    inputs=normalized_inputs,
                                    profile=profile,
                                    report=report,
                                )
                                report.stages_completed.append("broll")
                                report.stages_completed.append("mograph")
                                if "mograph" not in report.stages_executed:
                                    report.stages_executed.append("mograph")
                                parallel_skip_stages.add("mograph")
                                parallel_pair_ran = True
                                self._hydrate_report_from_job(
                                    report,
                                    job,
                                    current_job_path,
                                )
                                self._persist_run_state(
                                    resolved_output,
                                    layout,
                                    spec,
                                    report,
                                    current_job_path,
                                )
                            elif (
                                stage == "broll"
                                and "mograph" in spec.ordered_stages()
                                and "mograph" not in parallel_skip_stages
                                and current_job_path is not None
                                and job is not None
                                and not self._stage_is_done(job, "broll")
                                and not self._stage_is_done(job, "mograph")
                                and self._active_plan(spec, layout, "broll")
                                is None
                            ):
                                motion_started = time.perf_counter()
                                motion_manifest_path = self._manifest_path_for_job(
                                    job,
                                    current_job_path,
                                    resolved_output,
                                    layout,
                                    "motion",
                                )
                                with transactional_stage(
                                    current_job_path,
                                    motion_manifest_path,
                                ):
                                    self._run_mograph_stage(
                                        spec=spec,
                                        job_path=current_job_path,
                                        job=job,
                                        output_dir=resolved_output,
                                        layout=layout,
                                        profile=profile,
                                        report=report,
                                    )
                                    job = self._mark_stage_done(
                                        current_job_path,
                                        "mograph",
                                    )
                                if "mograph" not in report.stages_executed:
                                    report.stages_executed.append("mograph")
                                report.timings_sec["mograph"] = round(
                                    time.perf_counter() - motion_started,
                                    3,
                                )
                                self._run_broll_stage(
                                    spec=spec,
                                    job_path=current_job_path,
                                    job=job,
                                    output_dir=resolved_output,
                                    layout=layout,
                                    inputs=normalized_inputs,
                                    profile=profile,
                                    report=report,
                                )
                                parallel_skip_stages.add("mograph")
                                reordered_sequential_ran = True
                            elif stage == "decup":
                                if engine == "ab":
                                    current_job_path = self._run_ab_decup_stage(
                                        spec=spec,
                                        output_dir=resolved_output,
                                        layout=layout,
                                        stem=stem,
                                        primary=primary_path,
                                        inputs=normalized_inputs,
                                        profile=profile,
                                        decup_profile=decup_profile,
                                        report=report,
                                    )
                                else:
                                    current_job_path = self._run_decup_stage(
                                        spec=spec,
                                        output_dir=resolved_output,
                                        layout=layout,
                                        stem=stem,
                                        primary=primary_path,
                                        inputs=normalized_inputs,
                                        profile=profile,
                                        engine=engine,
                                        decup_profile=decup_profile,
                                        report=report,
                                        force_convergence=(
                                            decup_saved_plan_unclean
                                        ),
                                    )
                                job = read_json_model(current_job_path, JobState)
                                self._register_job_inputs(
                                    current_job_path,
                                    merge_media_inputs(
                                        job.inputs,
                                        normalized_inputs,
                                    ),
                                )
                                self._restore_job_guard_state(
                                    current_job_path,
                                    self._preserved_inputs_for_job(
                                        current_job_path
                                    ),
                                )
                                report.job_state_path = str(current_job_path)
                                report.cache_hit = bool(
                                    report.artifacts.get("decup", {}).get("cache_hit")
                                )
                                report.cache_key = str(
                                    report.artifacts.get("decup", {}).get("cache_key", "")
                                )
                                report.cache_dir = str(
                                    report.artifacts.get("decup", {}).get("cache_dir", "")
                                )
                            else:
                                assert current_job_path is not None and job is not None
                                if stage == "plan":
                                    self._run_plan_stage(
                                        spec=spec,
                                        job_path=current_job_path,
                                        layout=layout,
                                        report=report,
                                    )
                                elif stage == "broll":
                                    self._run_broll_stage(
                                        spec=spec,
                                        job_path=current_job_path,
                                        job=job,
                                        output_dir=resolved_output,
                                        layout=layout,
                                        inputs=normalized_inputs,
                                        profile=profile,
                                        report=report,
                                    )
                                elif stage == "mograph":
                                    self._run_mograph_stage(
                                        spec=spec,
                                        job_path=current_job_path,
                                        job=job,
                                        output_dir=resolved_output,
                                        layout=layout,
                                        profile=profile,
                                        report=report,
                                    )
                                elif stage == "audio":
                                    self._run_audio_stage(
                                        spec=spec,
                                        job_path=current_job_path,
                                        job=job,
                                        output_dir=resolved_output,
                                        layout=layout,
                                        profile=profile,
                                        report=report,
                                    )
                                elif stage == "captions":
                                    self._run_captions_stage(
                                        spec=spec,
                                        job_path=current_job_path,
                                        job=job,
                                        output_dir=resolved_output,
                                        layout=layout,
                                        profile=profile,
                                        report=report,
                                    )
                                elif stage == "shorts":
                                    self._run_shorts_stage(
                                        spec=spec,
                                        job_path=current_job_path,
                                        job=job,
                                        output_dir=resolved_output,
                                        layout=layout,
                                        inputs=normalized_inputs,
                                        profile=profile,
                                        report=report,
                                    )
                                elif stage == "finalize":
                                    self._run_finalize_stage(
                                        spec=spec,
                                        job_path=current_job_path,
                                        job=job,
                                        output_dir=resolved_output,
                                        primary=primary_path,
                                        profile=profile,
                                        report=report,
                                    )
                                else:
                                    raise StageFailure(
                                        stage,
                                        "unknown_stage",
                                        f"unknown stage: {stage}",
                                    )
                            if not parallel_pair_ran:
                                self._restore_job_guard_state(
                                    current_job_path,
                                    self._preserved_inputs_for_job(
                                        current_job_path
                                    ),
                                )
                                job = self._mark_stage_done(current_job_path, stage)
                                report.stages_completed.append(stage)
                                if reordered_sequential_ran:
                                    report.stages_completed.append("mograph")
                                    if (
                                        "mograph" in job.skipped_stages
                                        and "mograph" not in report.stages_skipped
                                    ):
                                        report.stages_skipped.append("mograph")
                                if (
                                    stage in job.skipped_stages
                                    and stage not in report.stages_skipped
                                ):
                                    report.stages_skipped.append(stage)
                                self._hydrate_report_from_job(
                                    report,
                                    job,
                                    current_job_path,
                                )
                                self._persist_run_state(
                                    resolved_output,
                                    layout,
                                    spec,
                                    report,
                                    current_job_path,
                                )
                        elapsed_stage = round(
                            time.perf_counter() - stage_started,
                            3,
                        )
                        report.timings_sec[stage] = elapsed_stage
                        _emit_progress(
                            quiet,
                            f"{progress_prefix} ok ({elapsed_stage:.2f}s)",
                        )
                except Exception as exc:  # noqa: BLE001 - structured per stage
                    elapsed_stage = round(
                        time.perf_counter() - stage_started,
                        3,
                    )
                    report.timings_sec[stage] = elapsed_stage
                    error = self._stage_error(stage, exc)
                    failed_stage_name = str(error.get("stage") or stage)
                    if failed_stage_name != stage:
                        report.timings_sec[failed_stage_name] = elapsed_stage
                    if item_index is not None:
                        error.setdefault("item_index", item_index)
                        error.setdefault("input", str(primary_path))
                    report.errors.append(error)
                    report.stages_failed.append(failed_stage_name)
                    error_code = str(
                        error.get("code")
                        or error.get("error_code")
                        or "failed"
                    )
                    _emit_progress(
                        quiet,
                        f"{progress_prefix} FAIL ({error_code})",
                    )
                    break
            if current_job_path is not None:
                try:
                    job = read_json_model(current_job_path, JobState)
                    self._hydrate_report_from_job(
                        report,
                        job,
                        current_job_path,
                    )
                except Exception:  # noqa: BLE001 - best-effort hydration
                    pass
            requested = spec.ordered_stages()
            report.ok = (
                not report.errors
                and all(stage in report.stages_completed for stage in requested)
            )
        except Exception as exc:  # noqa: BLE001 - setup boundary
            error = self._stage_error(getattr(exc, "stage", "setup"), exc)
            if item_index is not None:
                error.setdefault("item_index", item_index)
                error.setdefault("input", report.input_path)
            report.errors.append(error)
            stage_name = str(error.get("stage") or "setup")
            if stage_name not in report.stages_failed:
                report.stages_failed.append(stage_name)
            report.ok = False
        finally:
            if resolved_output is not None:
                self._reset_job_inputs_guard(resolved_output)
            report.elapsed_sec = round(time.perf_counter() - started, 3)
            report.timings_sec["total"] = report.elapsed_sec
            report.artifacts["cache_stats"] = self._finish_cache_stats()
            report.warnings = _prepare_summary_warnings(report.warnings)
            if layout is not None:
                try:
                    self._write_run_summary(
                        report,
                        layout=layout,
                        job=job,
                        job_path=current_job_path,
                    )
                except OSError:
                    report.warnings.append("run_summary_write_failed")
                try:
                    self._persist_run_state(
                        Path(report.output_dir),
                        layout,
                        spec,
                        report,
                        current_job_path,
                    )
                except Exception:  # noqa: BLE001 - persistence is best effort
                    pass
        return report

    # ------------------------------------------------------------------
    # Stage: decup (+ cache + multi-source timeline)
    # ------------------------------------------------------------------
    def _run_decup_protocol_convergence(
        self,
        *,
        engine: DecupEngine,
        video_path: Path,
        work_dir: Path,
        output_dir: Path,
        decup_profile: DecupProfile,
        aspect_preset: AspectPreset,
        glossary: Sequence[str],
        auto_approve_clean: bool,
        request_name: str = "decup_request",
        max_attempts: int = 4,
    ) -> tuple[DecupResult, list[str], int]:
        """Run protocol-run with up to ``max_attempts`` convergence passes."""
        attempts_limit = max(1, min(6, int(max_attempts or 4)))
        last_result: DecupResult | None = None
        warnings: list[str] = []
        attempts = 0
        request_auto_approve = bool(auto_approve_clean)
        previous_signature = ""
        previous_reason_count = 0
        previous_residual_count = 0
        for attempt in range(1, attempts_limit + 1):
            attempts = attempt
            result = self._request_decup_protocol(
                engine=engine,
                video_path=video_path,
                work_dir=work_dir,
                output_dir=output_dir,
                decup_profile=decup_profile,
                aspect_preset=aspect_preset,
                glossary=glossary,
                auto_approve_clean=request_auto_approve,
                request_name=request_name,
            )
            last_result = result
            if not result.ok or result.status == "failed":
                return result, warnings, attempts
            (
                verify_passed,
                _plan_payload,
                reasons,
                plan_signature,
                residual_count,
            ) = _inspect_decup_plan_verify(work_dir, result.plan_path)
            if (
                result.status == "completed"
                and verify_passed is not False
            ):
                return result, warnings, attempts
            if not reasons:
                reasons = list(result.blocking_reasons or [])
            review_summary = (
                result.review_summary
                if isinstance(result.review_summary, Mapping)
                else {}
            )
            current_signature = plan_signature
            if not current_signature:
                raw_review_signature = review_summary.get("plan_signature")
                if isinstance(raw_review_signature, str):
                    current_signature = raw_review_signature.strip()
            stagnated_flag = review_summary.get("stagnated") is True
            if attempt >= 2:
                same_signature = bool(current_signature) and (
                    current_signature == previous_signature
                )
                reasons_non_decreasing = (
                    len(reasons) >= previous_reason_count
                )
                residual_non_decreasing = (
                    residual_count >= previous_residual_count
                )
                if request_auto_approve and (
                    stagnated_flag
                    or (
                        same_signature
                        and reasons_non_decreasing
                        and residual_non_decreasing
                    )
                ):
                    detail = (
                        ";".join(reasons)
                        if reasons
                        else (
                            "review_summary_stagnated"
                            if stagnated_flag
                            else f"plan_signature={current_signature}"
                        )
                    )
                    warnings.append(
                        f"verify_not_converged:{engine}:attempts={attempt}"
                        f":stagnated:{detail}"
                    )
                    break
            if not _verify_failure_is_convergeable(
                reasons,
                str(result.status),
            ):
                break
            if attempt >= attempts_limit:
                detail = (
                    ";".join(reasons)
                    if reasons
                    else "verify_passed_false"
                )
                warnings.append(
                    f"verify_not_converged:{engine}:"
                    f"attempts={attempts_limit}:{detail}"
                )
                break
            previous_signature = current_signature
            previous_reason_count = len(reasons)
            previous_residual_count = residual_count
            # Safe convergence is delegated to the engine planner with
            # auto_approve_clean=True + update_mode="merge", which forwards
            # the verify remediation patch before re-verifying.
            request_auto_approve = True
        if last_result is None:
            raise StageFailure(
                "decup",
                "decup_failed",
                f"decup engine {engine} produced no result",
            )
        return last_result, warnings, attempts

    def _request_decup_protocol(
        self,
        *,
        engine: DecupEngine,
        video_path: Path,
        work_dir: Path,
        output_dir: Path,
        decup_profile: DecupProfile,
        aspect_preset: AspectPreset,
        glossary: Sequence[str],
        auto_approve_clean: bool,
        allow_best_effort_export: bool = False,
        request_name: str = "decup_request",
    ) -> DecupResult:
        package, binary = _ENGINE_WORKER[engine]
        request_path = work_dir / f"{request_name}_{engine}.json"
        request = DecupRequest(
            engine=engine,
            video_path=str(video_path),
            work_dir=str(work_dir),
            output_dir=str(output_dir),
            profile=decup_profile,
            aspect_preset=aspect_preset,
            glossary=list(glossary),
            targets=["kdenlive"],
            auto_approve_clean=bool(auto_approve_clean),
            update_mode="merge",
            allow_best_effort_export=bool(allow_best_effort_export),
        )
        write_json_atomic(request_path, request)
        command = self._worker_command(
            package,
            binary,
            "protocol-run",
            "--request-json",
            str(request_path),
        )
        payload = self._invoke(command)
        result = self._decup_result_from_payload(payload, engine)
        if result.engine != engine:
            raise StageFailure(
                "decup",
                "decup_engine_mismatch",
                f"requested {engine}, worker returned {result.engine}",
            )
        return result

    @staticmethod
    def _resolve_decup_export_artifact(
        raw_path: object,
        *,
        work_dir: Path,
        output_dir: Path,
    ) -> Path | None:
        text = str(raw_path or "").strip()
        if not text:
            return None
        candidate = Path(text).expanduser()
        candidates = (
            [candidate]
            if candidate.is_absolute()
            else [output_dir / candidate, work_dir / candidate]
        )
        for item in candidates:
            if item.is_file():
                return item.resolve()
        return None

    @staticmethod
    def _decup_artifact_duration(path: Path | None) -> float:
        if path is None or not path.is_file():
            return 0.0
        try:
            payload = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError, json.JSONDecodeError):
            return 0.0
        if not isinstance(payload, Mapping):
            return 0.0
        raw = payload.get("edited_duration_sec")
        if isinstance(raw, bool) or not isinstance(raw, (int, float)):
            return 0.0
        duration = float(raw)
        if not math.isfinite(duration) or duration <= 0.0:
            return 0.0
        return duration

    @staticmethod
    def _decup_best_effort_reason(result: DecupResult) -> str:
        reasons = _dedupe_strings(
            [str(item) for item in (result.blocking_reasons or [])]
        )
        if not reasons and isinstance(result.review_summary, Mapping):
            raw_reasons = result.review_summary.get("blocking_reasons")
            if isinstance(raw_reasons, list):
                reasons = _dedupe_strings(
                    [str(item) for item in raw_reasons]
                )
        if not reasons:
            status = str(result.convergence_status or "").strip()
            reasons = [status or "decup_needs_review"]
        return ";".join(reasons)

    def _run_best_effort_decup_export(
        self,
        *,
        engine: DecupEngine,
        video_path: Path,
        work_dir: Path,
        output_dir: Path,
        decup_profile: DecupProfile,
        aspect_preset: AspectPreset,
        glossary: Sequence[str],
        request_name: str = "decup_best_effort",
    ) -> tuple[DecupResult, str]:
        result = self._request_decup_protocol(
            engine=engine,
            video_path=video_path,
            work_dir=work_dir,
            output_dir=output_dir,
            decup_profile=decup_profile,
            aspect_preset=aspect_preset,
            glossary=glossary,
            auto_approve_clean=True,
            allow_best_effort_export=True,
            request_name=request_name,
        )
        if not result.ok or result.status == "failed":
            code = result.error_code or "decup_failed"
            raise StageFailure(
                "decup",
                code,
                (
                    f"decup engine {engine} failed during best-effort "
                    f"export: {code}"
                ),
            )
        if result.status != "completed":
            raise StageFailure(
                "decup",
                "decup_export_missing_artifacts",
                (
                    f"decup engine {engine} did not materialize best-effort "
                    f"artifacts (status={result.status})"
                ),
                details={
                    "engine": engine,
                    "status": result.status,
                    "blocking_reasons": list(result.blocking_reasons),
                },
            )
        base_path = self._resolve_decup_export_artifact(
            result.base_timeline_path,
            work_dir=work_dir,
            output_dir=output_dir,
        )
        transcript_path = self._resolve_decup_export_artifact(
            result.edited_transcript_path,
            work_dir=work_dir,
            output_dir=output_dir,
        )
        base_duration = self._decup_artifact_duration(base_path)
        transcript_duration = self._decup_artifact_duration(transcript_path)
        if base_duration <= 0.0 or transcript_duration <= 0.0:
            raise StageFailure(
                "decup",
                "decup_export_missing_artifacts",
                (
                    f"decup engine {engine} best-effort export missing "
                    "base_timeline.json/edited_transcript.json or "
                    "duration <= 0"
                ),
                details={
                    "engine": engine,
                    "base_timeline_path": str(base_path or ""),
                    "edited_transcript_path": str(transcript_path or ""),
                    "base_duration_sec": base_duration,
                    "edited_duration_sec": transcript_duration,
                },
            )
        reason = self._decup_best_effort_reason(result)
        warning = f"decup_best_effort_continued:{engine}:{reason}"
        return result, warning

    def _run_decup_stage(
        self,
        *,
        spec: StudioRunSpec,
        output_dir: Path,
        layout: Any,
        stem: str,
        primary: Path,
        inputs: Sequence[MediaInputSpec],
        profile: ChannelProfile,
        engine: DecupEngine,
        decup_profile: DecupProfile,
        report: StudioRunReport,
        force_convergence: bool = False,
    ) -> Path:
        if not primary.is_file():
            raise StageFailure(
                "decup",
                "file_not_found",
                f"video not found: {primary}",
            )
        try:
            primary_probe = self._probe_cached(primary)
        except Exception as exc:  # noqa: BLE001 - fail-closed media probe
            probe_code = str(getattr(exc, "code", "") or "invalid_media")
            raise StageFailure(
                "decup",
                "worker_failed",
                f"input media probe failed: {exc}",
                details={"probe_error_code": probe_code},
            ) from exc
        probe_duration = float(
            getattr(primary_probe, "duration_sec", 0.0) or 0.0
        )
        if not math.isfinite(probe_duration) or probe_duration <= 0.0:
            raise StageFailure(
                "decup",
                "invalid_media",
                f"input media duration <= 0: {primary}",
            )
        fingerprint = compute_video_fingerprint(primary)
        combined_fingerprint = self._combined_fingerprint(inputs)
        cache_key = f"{combined_fingerprint}:{engine}:{decup_profile}:{spec.aspect_preset}"
        cache_base = self._video_cache_base(
            primary,
            fingerprint,
            cache_root=self._spec_shared_video_cache_dir(spec),
        )
        cache_slot = cache_base / f"engine_{engine}" / f"profile_{decup_profile}"
        report.cache_key = cache_key
        report.cache_dir = str(cache_slot.resolve())
        cache_enabled = bool(spec.use_cache) and not is_shared_cache_disabled()
        if (
            cache_enabled
            and not force_convergence
            and _decup_cache_metadata_clean(cache_slot)
        ):
            cached = self._cache_load(
                cache_slot=cache_slot,
                expected={
                    "video_fingerprint": fingerprint,
                    "combined_fingerprint": combined_fingerprint,
                    "decup_engine": engine,
                    "decup_profile": decup_profile,
                    "aspect_preset": spec.aspect_preset,
                    "cache_key": cache_key,
                },
                output_dir=output_dir,
                layout=layout,
                stem=stem,
                primary=primary,
                inputs=list(inputs),
                profile=profile,
                engine=engine,
                spec=spec,
            )
            if cached is not None:
                self._bump_cache_stat("decup", True)
                if spec.mode == "multi_source":
                    self._apply_multi_source_timeline(
                        job_path=cached,
                        layout=layout,
                        stem=stem,
                        inputs=list(inputs),
                        spec=spec,
                        report=report,
                    )
                report.cache_hit = True
                report.artifacts["decup"] = {
                    "ok": True,
                    "engine": engine,
                    "status": "completed",
                    "cache_hit": True,
                    "cache_key": cache_key,
                    "cache_dir": str(cache_slot.resolve()),
                    "job_state_path": str(cached),
                    "metrics": {},
                }
                return cached

        self._bump_cache_stat("decup", False)
        work_dir = layout.intermediarios_dir / "decup_work"
        work_dir.mkdir(parents=True, exist_ok=True)
        started = time.perf_counter()
        best_effort_export = False
        best_effort_warning = ""
        result, convergence_warnings, convergence_attempts = (
            self._run_decup_protocol_convergence(
                engine=engine,
                video_path=primary,
                work_dir=work_dir,
                output_dir=output_dir,
                decup_profile=decup_profile,
                aspect_preset=spec.aspect_preset,
                glossary=profile.default_glossary,
                auto_approve_clean=bool(spec.auto_approve_clean),
                max_attempts=spec.decup_max_attempts,
            )
        )
        wall_elapsed = time.perf_counter() - started
        if convergence_warnings:
            report.warnings.extend(
                f"decup_convergence_warning:{item}"
                for item in convergence_warnings
            )
            report.artifacts["decup_convergence_warnings"] = list(
                convergence_warnings
            )
        if not result.ok or result.status == "failed":
            code = result.error_code or "decup_failed"
            raise StageFailure("decup", code, f"decup engine {engine} failed: {code}")
        if result.status == "needs_review":
            if spec.decup_fail_policy == "strict_stop":
                raise StageFailure(
                    "decup",
                    "decup_needs_review",
                    "decupagem precisa de revisão antes de continuar",
                    details={
                        "job_state_path": result.job_state_path,
                        "blocking_reasons": list(result.blocking_reasons),
                        "review_summary": dict(result.review_summary),
                        "convergence_warnings": list(convergence_warnings),
                        "convergence_attempts": convergence_attempts,
                    },
                )
            result, best_effort_warning = (
                self._run_best_effort_decup_export(
                    engine=engine,
                    video_path=primary,
                    work_dir=work_dir,
                    output_dir=output_dir,
                    decup_profile=decup_profile,
                    aspect_preset=spec.aspect_preset,
                    glossary=profile.default_glossary,
                    request_name="decup_best_effort",
                )
            )
            best_effort_export = True
            report.warnings.append(best_effort_warning)
            report.artifacts["decup_best_effort_continued"] = {
                "engine": engine,
                "warning": best_effort_warning,
                "convergence_attempts": convergence_attempts,
                "convergence_warnings": list(convergence_warnings),
                "blocking_reasons": list(result.blocking_reasons),
            }
        if not result.job_state_path:
            raise StageFailure(
                "decup",
                "job_state_missing",
                "decup result did not include job_state_path",
            )
        result_job = Path(result.job_state_path).expanduser()
        if not result_job.is_absolute():
            result_job = output_dir / result_job
        if not result_job.is_file():
            raise StageFailure(
                "decup",
                "job_state_missing",
                f"job state not found: {result_job}",
            )
        job_path = resolve_or_copy_job_state(result_job.resolve(), output_dir)
        updated = self._apply_decup_result_to_job(
            job_path=job_path,
            output_dir=output_dir,
            primary=primary,
            inputs=list(inputs),
            profile=profile,
            engine=engine,
            spec=spec,
            result=result,
            fingerprint=fingerprint,
        )
        write_json_atomic(job_path, updated)
        plan_verify_passed, plan_payload, _, _, _ = (
            _inspect_decup_plan_verify(work_dir, result.plan_path)
        )
        plan_best_effort = _decup_plan_has_best_effort_marker(plan_payload)
        cache_clean = bool(
            not best_effort_export
            and not plan_best_effort
            and plan_verify_passed is not False
            and plan_payload.get("repetition_gate_passed") is not False
        )
        if cache_enabled and cache_clean:
            self._cache_save(
                cache_slot=cache_slot,
                metadata={
                    "video_fingerprint": fingerprint,
                    "combined_fingerprint": combined_fingerprint,
                    "decup_engine": engine,
                    "decup_profile": decup_profile,
                    "aspect_preset": spec.aspect_preset,
                    "cache_key": cache_key,
                    "verify_passed": True,
                    "repetition_gate_passed": True,
                    "best_effort_export": False,
                },
                job_path=job_path,
                job=updated,
            )
        if spec.mode == "multi_source":
            self._apply_multi_source_timeline(
                job_path=job_path,
                layout=layout,
                stem=stem,
                inputs=list(inputs),
                spec=spec,
                report=report,
            )
        report.artifacts["decup"] = {
            "ok": True,
            "engine": engine,
            "status": result.status,
            "cache_hit": False,
            "cache_key": cache_key,
            "cache_dir": str(cache_slot.resolve()),
            "job_state_path": str(job_path),
            "kdenlive_path": result.kdenlive_path,
            "metrics": dict(result.metrics),
            "wall_elapsed_sec": round(wall_elapsed, 3),
            "convergence_attempts": convergence_attempts,
            "convergence_warnings": list(convergence_warnings),
            "convergence_status": result.convergence_status,
            "best_effort_export": best_effort_export,
            "best_effort_warning": best_effort_warning,
        }
        if spec.mode == "multi_source":
            report.artifacts["decup"]["multi_source"] = True
        return job_path

    def _run_ab_decup_stage(
        self,
        *,
        spec: StudioRunSpec,
        output_dir: Path,
        layout: Any,
        stem: str,
        primary: Path,
        inputs: Sequence[MediaInputSpec],
        profile: ChannelProfile,
        decup_profile: DecupProfile,
        report: StudioRunReport,
    ) -> Path:
        if not primary.is_file():
            raise StageFailure(
                "decup",
                "file_not_found",
                f"video not found: {primary}",
            )
        self._bump_cache_stat("decup", False)
        ab_root = output_dir / "ab_benchmark"
        ab_root.mkdir(parents=True, exist_ok=True)
        started = time.perf_counter()
        try:
            payload = self.compare_decup(
                primary,
                ab_root,
                decup_profile=decup_profile,
                channel_profile=profile.name,
                aspect_preset=spec.aspect_preset,
                auto_approve_clean=bool(spec.auto_approve_clean),
                decup_max_attempts=spec.decup_max_attempts,
                shared_cache_dir=(
                    str(spec.shared_cache_dir)
                    if str(spec.shared_cache_dir or "").strip()
                    else None
                ),
            )
        except Exception as exc:  # noqa: BLE001 - structured benchmark failure
            raise StageFailure(
                "decup",
                "ab_benchmark_failed",
                f"{type(exc).__name__}: {exc}",
            ) from exc
        wall_elapsed = time.perf_counter() - started
        raw_engines = payload.get("engines") if isinstance(payload, Mapping) else None
        engines: dict[str, Mapping[str, Any]] = {}
        for name in ("vf_cut", "vf_decup"):
            raw_summary = (
                raw_engines.get(name)
                if isinstance(raw_engines, Mapping)
                else None
            )
            engines[name] = (
                dict(raw_summary) if isinstance(raw_summary, Mapping) else {}
            )
        primary_engine: DecupEngine = (
            spec.ab_primary
            if spec.ab_primary in {"vf_cut", "vf_decup"}
            else "vf_cut"
        )
        html_path = str(payload.get("comparison_html_path") or "")
        json_path = str(payload.get("comparison_path") or "")
        report.artifacts["ab_benchmark_html_path"] = html_path
        engine_status: dict[str, dict[str, Any]] = {}
        for name, summary in engines.items():
            elapsed_raw = summary.get("elapsed_sec")
            duration_raw = summary.get("edited_duration_sec")
            clip_raw = summary.get("clip_count")
            engine_status[name] = {
                "ok": summary.get("ok") is True,
                "status": str(
                    summary.get("status")
                    or ("completed" if summary.get("ok") is True else "failed")
                ),
                "error_code": str(summary.get("error_code") or ""),
                "elapsed_sec": (
                    float(elapsed_raw)
                    if isinstance(elapsed_raw, (int, float))
                    and not isinstance(elapsed_raw, bool)
                    else 0.0
                ),
                "edited_duration_sec": (
                    float(duration_raw)
                    if isinstance(duration_raw, (int, float))
                    and not isinstance(duration_raw, bool)
                    else 0.0
                ),
                "clip_count": (
                    int(clip_raw)
                    if isinstance(clip_raw, (int, float))
                    and not isinstance(clip_raw, bool)
                    else 0
                ),
            }
        report.artifacts["ab_benchmark"] = {
            "ok": bool(payload.get("ok")),
            "primary": primary_engine,
            "winner": str(payload.get("winner") or ""),
            "html_path": html_path,
            "json_path": json_path,
            "wall_elapsed_sec": round(wall_elapsed, 3),
            "engines": engine_status,
        }
        for name in ("vf_cut", "vf_decup"):
            summary = engines[name]
            if summary.get("ok") is not True:
                code = str(summary.get("error_code") or "failed")
                report.warnings.append(f"ab_engine_failed:{name}:{code}")
        primary_summary = engines[primary_engine]
        if primary_summary.get("ok") is not True:
            code = str(primary_summary.get("error_code") or "ab_primary_failed")
            raise StageFailure(
                "decup",
                code,
                f"ab primary engine {primary_engine} failed: {code}",
                details={
                    "primary": primary_engine,
                    "ab_benchmark_html_path": html_path,
                },
            )
        result_payload = {
            "ok": primary_summary.get("ok") is True,
            "engine": primary_engine,
            "status": str(primary_summary.get("status") or "completed"),
            "job_state_path": str(primary_summary.get("job_state_path") or ""),
            "base_timeline_path": str(
                primary_summary.get("base_timeline_path") or ""
            ),
            "edited_transcript_path": str(
                primary_summary.get("edited_transcript_path") or ""
            ),
            "aligned_words_path": str(
                primary_summary.get("aligned_words_path") or ""
            ),
            "audio_envelope_path": str(
                primary_summary.get("audio_envelope_path") or ""
            ),
            "kdenlive_path": str(primary_summary.get("kdenlive_path") or ""),
            "metrics": (
                dict(primary_summary.get("metrics"))
                if isinstance(primary_summary.get("metrics"), Mapping)
                else {}
            ),
            "error_code": str(primary_summary.get("error_code") or ""),
        }
        result = self._decup_result_from_payload(
            result_payload,
            primary_engine,
        )
        raw_output = str(primary_summary.get("output_dir") or "")
        engine_out = (
            Path(raw_output).expanduser()
            if raw_output
            else ab_root / ("cut" if primary_engine == "vf_cut" else "decup")
        )
        best_effort_export = False
        best_effort_warning = ""
        if result.status == "needs_review":
            if spec.decup_fail_policy == "strict_stop":
                raise StageFailure(
                    "decup",
                    "decup_needs_review",
                    "decupagem precisa de revisão antes de continuar",
                    details={"job_state_path": result.job_state_path},
                )
            plan_parent = (
                Path(result.plan_path).expanduser().parent
                if result.plan_path
                else engine_out
                / "_dados"
                / "intermediarios"
                / "decup_work"
            )
            result, best_effort_warning = (
                self._run_best_effort_decup_export(
                    engine=primary_engine,
                    video_path=primary,
                    work_dir=plan_parent,
                    output_dir=engine_out,
                    decup_profile=decup_profile,
                    aspect_preset=spec.aspect_preset,
                    glossary=profile.default_glossary,
                    request_name="ab_best_effort",
                )
            )
            best_effort_export = True
            report.warnings.append(best_effort_warning)
            report.artifacts["decup_best_effort_continued"] = {
                "engine": primary_engine,
                "warning": best_effort_warning,
                "blocking_reasons": list(result.blocking_reasons),
            }
        if not result.job_state_path:
            raise StageFailure(
                "decup",
                "job_state_missing",
                "ab primary result did not include job_state_path",
            )
        result_job = Path(result.job_state_path).expanduser()
        if not result_job.is_absolute():
            result_job = engine_out / result_job
        if not result_job.is_file():
            raise StageFailure(
                "decup",
                "job_state_missing",
                f"job state not found: {result_job}",
            )
        job_path = resolve_or_copy_job_state(result_job.resolve(), output_dir)
        updated = self._apply_decup_result_to_job(
            job_path=job_path,
            output_dir=output_dir,
            primary=primary,
            inputs=list(inputs),
            profile=profile,
            engine=primary_engine,
            spec=spec,
            result=result,
            fingerprint=compute_video_fingerprint(primary),
        )
        write_json_atomic(job_path, updated)
        if spec.mode == "multi_source":
            self._apply_multi_source_timeline(
                job_path=job_path,
                layout=layout,
                stem=stem,
                inputs=list(inputs),
                spec=spec,
                report=report,
            )
        report.artifacts["decup"] = {
            "ok": True,
            "engine": primary_engine,
            "selected_engine": primary_engine,
            "requested_engine": "ab",
            "status": result.status,
            "cache_hit": False,
            "cache_key": "",
            "cache_dir": "",
            "job_state_path": str(job_path),
            "kdenlive_path": result.kdenlive_path,
            "metrics": dict(result.metrics),
            "wall_elapsed_sec": round(wall_elapsed, 3),
            "ab_benchmark": True,
            "convergence_status": result.convergence_status,
            "best_effort_export": best_effort_export,
            "best_effort_warning": best_effort_warning,
        }
        if spec.mode == "multi_source":
            report.artifacts["decup"]["multi_source"] = True
        return job_path

    def _apply_decup_result_to_job(
        self,
        *,
        job_path: Path,
        output_dir: Path,
        primary: Path,
        inputs: list[MediaInputSpec],
        profile: ChannelProfile,
        engine: DecupEngine,
        spec: StudioRunSpec,
        result: DecupResult,
        fingerprint: str,
    ) -> JobState:
        job = read_json_model(job_path, JobState)
        updates: dict[str, Any] = {}
        result_paths = {
            "base_timeline_path": result.base_timeline_path,
            "edited_transcript_path": result.edited_transcript_path,
            "audio_envelope_path": result.audio_envelope_path,
            "cut_aligned_words_path": result.aligned_words_path,
            "kdenlive_path": result.kdenlive_path,
        }
        for field, raw in result_paths.items():
            resolved = self._resolve_payload_path(
                raw,
                job_path=job_path,
                output_dir=output_dir,
            )
            if resolved is not None:
                updates[field] = str(resolved)
        update = self._job_identity_updates(
            job,
            output_dir=output_dir,
            primary=primary,
            inputs=inputs,
            profile=profile,
            engine=engine,
            spec=spec,
            fingerprint=fingerprint,
        )
        updates.update(update)
        return job.model_copy(update=updates)

    def _job_identity_updates(
        self,
        job: JobState,
        *,
        output_dir: Path,
        primary: Path,
        inputs: list[MediaInputSpec],
        profile: ChannelProfile,
        engine: DecupEngine,
        spec: StudioRunSpec,
        fingerprint: str,
    ) -> dict[str, Any]:
        completed = list(job.completed_stages)
        for marker in ("decup", "cut"):
            if marker not in completed:
                completed.append(marker)
        glossary = list(job.glossary) if job.glossary else list(profile.default_glossary)
        recipe_hide_v1 = False
        try:
            recipe = self._load_recipe_for_spec(spec, stage="decup")
            recipe_hide_v1 = bool(recipe.hide_v1)
        except StageFailure:
            recipe_hide_v1 = False
        return {
            "project_dir": str(output_dir.resolve()),
            "source_video": str(primary.resolve()),
            "base_video": str(primary.resolve()),
            "decup_engine": engine,
            "aspect_preset": spec.aspect_preset,
            "safe_area": safe_area_for(spec.aspect_preset),
            "inputs": merge_media_inputs(inputs),
            "channel_profile": profile.name,
            "hide_v1": bool(profile.hide_v1 or recipe_hide_v1),
            "glossary": glossary,
            "video_fingerprint": fingerprint,
            "layout_version": 2,
            "completed_stages": completed,
        }

    def _apply_multi_source_timeline(
        self,
        *,
        job_path: Path,
        layout: Any,
        stem: str,
        inputs: list[MediaInputSpec],
        spec: StudioRunSpec,
        report: StudioRunReport,
    ) -> None:
        job = read_json_model(job_path, JobState)
        base_profile = self._base_profile_for_job(job, job_path, spec.aspect_preset)
        existing = self._load_base_timeline(job, job_path)
        roles = {item.role for item in inputs}
        rebuild_without_a_roll = bool(
            "audio_narrator" in roles and "a_roll" not in roles
        )
        consolidated_inputs = merge_media_inputs(inputs)
        try:
            if existing is not None and not rebuild_without_a_roll:
                timeline, consolidated_inputs = attach_auxiliary_inputs(
                    existing,
                    inputs,
                    base_profile,
                    return_inputs=True,
                )
            else:
                timeline = build_multi_source_timeline(inputs, base_profile)
        except Exception as exc:  # noqa: BLE001 - fail-closed multi-source
            raise StageFailure(
                "decup",
                "multi_source_timeline_failed",
                f"{type(exc).__name__}: {exc}",
            ) from exc
        if not any(
            track.name == "V2" and track.kind == "video"
            for track in timeline.tracks
        ):
            timeline = timeline.model_copy(
                update={
                    "tracks": [
                        *timeline.tracks,
                        KdenliveTrackSpec(name="V2", kind="video", clips=[]),
                    ]
                }
            )
        timeline_path = layout.state_dir / f"{stem}_base_timeline.json"
        write_json_atomic(timeline_path, timeline)
        updated = job.model_copy(
            update={
                "base_timeline_path": str(timeline_path.resolve()),
                "source_video": timeline.source_video,
                "base_video": timeline.source_video,
                "inputs": consolidated_inputs,
                "aspect_preset": timeline.aspect_preset,
                "safe_area": timeline.safe_area
                if timeline.safe_area is not None
                else safe_area_for(timeline.aspect_preset),
            }
        )
        write_json_atomic(job_path, updated)
        self._register_job_inputs(job_path, consolidated_inputs)
        report.artifacts["multi_source"] = {
            "mode": timeline.multi_source_mode,
            "multi_source": timeline.multi_source,
            "input_roles": list(timeline.input_roles),
            "edited_duration_sec": timeline.edited_duration_sec,
            "base_timeline_path": str(timeline_path.resolve()),
            "narrator_pip": bool(spec.narrator_pip),
        }

    def _base_profile_for_job(
        self,
        job: JobState,
        job_path: Path,
        aspect_preset: str,
    ) -> KdenliveProfile:
        existing: KdenliveProfile | None = None
        base = self._load_base_timeline(job, job_path)
        if base is not None:
            existing = base.profile
        desired_width, desired_height = _ASPECT_DIMENSIONS.get(
            str(aspect_preset),
            (1920, 1080),
        )
        if existing is None:
            return KdenliveProfile(
                width=desired_width,
                height=desired_height,
                fps_num=30,
                fps_den=1,
            )
        current_aspect = (
            "portrait_9_16"
            if existing.height > existing.width
            else "square_1_1"
            if existing.width == existing.height
            else "landscape_16_9"
        )
        if current_aspect == str(aspect_preset):
            return existing
        return existing.model_copy(
            update={"width": desired_width, "height": desired_height}
        )

    # ------------------------------------------------------------------
    # Stage: plan (EditPlan via vf-planner / explicit / reuse)
    # ------------------------------------------------------------------
    @staticmethod
    def _plan_state_paths(layout: Any) -> tuple[Path, Path]:
        return (
            Path(layout.state_dir) / "edit_plan.json",
            Path(layout.state_dir) / "planner_brief.json",
        )

    def _resume_artifacts_ready(
        self,
        spec: StudioRunSpec,
        stage: str,
        layout: Any,
    ) -> bool:
        if stage != "plan" or spec.planner_mode == "off":
            return True
        plan_path, _brief_path = self._plan_state_paths(layout)
        return self._resume_file_ready(plan_path)

    @staticmethod
    def _load_studio_state(layout: Any) -> dict[str, Any]:
        state_path = Path(layout.state_dir) / "studio_state.json"
        if not state_path.is_file():
            return {}
        try:
            payload = json.loads(
                state_path.read_text(encoding="utf-8-sig")
            )
        except (OSError, ValueError, json.JSONDecodeError):
            return {}
        return payload if isinstance(payload, dict) else {}

    @staticmethod
    def _edit_plan_hash(layout: Any) -> str:
        plan_path, _brief_path = StudioRunner._plan_state_paths(layout)
        if not plan_path.is_file():
            return ""
        try:
            return hashlib.sha256(plan_path.read_bytes()).hexdigest()
        except OSError:
            return ""

    def _resume_manifest_assets_ready(
        self,
        *,
        job: JobState,
        job_path: Path,
        layout: Any,
        output_dir: Path,
        manifest_key: str,
    ) -> bool:
        raw_manifest = str(
            (job.manifests or {}).get(manifest_key) or ""
        ).strip()
        if not raw_manifest:
            return False
        manifest_path = Path(raw_manifest).expanduser()
        if not manifest_path.is_absolute():
            candidates = [
                Path(layout.manifests_dir) / manifest_path,
                job_path.parent / manifest_path,
                output_dir / manifest_path,
            ]
            manifest_path = next(
                (candidate for candidate in candidates if candidate.is_file()),
                candidates[0],
            )
        if not self._resume_file_ready(manifest_path):
            return False
        try:
            manifest = read_json_model(manifest_path, StageManifest)
        except (OSError, ValueError, ValidationError):
            return False
        bases = [
            manifest_path.parent,
            job_path.parent,
            output_dir,
            Path(job.project_dir),
        ]

        def _asset_exists(raw: str) -> bool:
            text = str(raw or "").strip()
            if not text:
                return False
            path = Path(text).expanduser()
            if path.is_absolute():
                return self._resume_file_ready(path)
            return any(
                self._resume_file_ready(base / path) for base in bases
            )

        for asset in manifest.assets:
            if not asset.approved:
                continue
            if not _asset_exists(asset.path):
                return False
        meta = manifest.meta if isinstance(manifest.meta, Mapping) else {}
        raw_dialogue = str(meta.get("dialogue_wav_path") or "").strip()
        if raw_dialogue and not _asset_exists(raw_dialogue):
            return False
        return True

    def _resume_stage_valid(
        self,
        *,
        spec: StudioRunSpec,
        stage: str,
        job: JobState,
        job_path: Path,
        layout: Any,
        output_dir: Path,
        primary: Path,
        previous_state: Mapping[str, Any],
    ) -> bool:
        if not self._resume_artifacts_ready(spec, stage, layout):
            return False
        if not self._resume_file_ready(primary):
            return False
        current_fingerprint = compute_video_fingerprint(primary)
        saved_fingerprint = str(job.video_fingerprint or "")
        if not current_fingerprint or saved_fingerprint != current_fingerprint:
            return False
        if self._edit_plan_hash(layout) != str(
            previous_state.get("edit_plan_hash") or ""
        ):
            return False
        manifest_key = _MANIFEST_STAGE_KEY.get(stage)
        if manifest_key is not None:
            return self._resume_manifest_assets_ready(
                job=job,
                job_path=job_path,
                layout=layout,
                output_dir=output_dir,
                manifest_key=manifest_key,
            )
        if stage == "decup":
            for raw in (
                job.base_timeline_path,
                job.edited_transcript_path,
            ):
                if str(raw or "").strip() and self._resolve_job_file(
                    job_path,
                    str(raw),
                ) is None:
                    return False
        if stage == "finalize":
            raw_final = str(job.kdenlive_path or "").strip()
            if not raw_final or self._resolve_job_file(
                job_path,
                raw_final,
            ) is None:
                return False
        return True

    def _resolve_recipe_path(self, spec: StudioRunSpec) -> Path:
        raw = str(spec.recipe_slug or "").strip()
        if not raw:
            raise StageFailure(
                "plan",
                "recipe_not_found",
                "recipe_slug vazio",
                details={"recipe_slug": raw},
            )
        direct = Path(raw).expanduser()
        candidates: list[Path] = []
        if direct.is_absolute():
            candidates.append(direct)
        else:
            candidates.append(self.workspace_root / direct)
            candidates.append(Path.cwd() / direct)
            candidates.append(self.workspace_root / "recipes" / raw)
            if not raw.endswith(".md"):
                candidates.append(self.workspace_root / "recipes" / f"{raw}.md")
        for candidate in candidates:
            if candidate.is_file():
                return candidate.resolve()
        raise StageFailure(
            "plan",
            "recipe_not_found",
            f"receita não encontrada: {raw}",
            details={"recipe_slug": raw},
        )

    def _load_recipe_for_spec(
        self,
        spec: StudioRunSpec,
        *,
        stage: str = "plan",
    ) -> RecipeSpec:
        path = self._resolve_recipe_path(spec)
        try:
            return load_recipe_spec(path)
        except (RecipeSpecError, ValidationError, OSError, ValueError) as exc:
            raise StageFailure(
                stage,
                "invalid_recipe",
                f"{type(exc).__name__}: {exc}",
                details={"recipe_path": str(path)},
            ) from exc

    def _fetch_vault_enum(self, spec: StudioRunSpec) -> VaultEnumCatalog:
        try:
            payload = self.catalog_enum(data_dir=spec.vault_data_dir)
        except _cli_bridge.WorkerBridgeError as exc:
            raise StageFailure(
                "plan",
                exc.code or "vault_catalog_failed",
                f"vf-vault catalog-enum falhou: {exc}",
            ) from exc
        raw: Any = payload
        if isinstance(payload, Mapping) and isinstance(payload.get("catalog"), Mapping):
            raw = payload["catalog"]
        if not isinstance(raw, Mapping):
            raise StageFailure(
                "plan",
                "invalid_vault_catalog",
                "VaultEnumCatalog inválido",
            )
        clean = {
            str(key): value
            for key, value in raw.items()
            if str(key) != "ok"
        }
        try:
            return VaultEnumCatalog.model_validate(clean)
        except ValidationError as exc:
            raise StageFailure(
                "plan",
                "invalid_vault_catalog",
                str(exc),
            ) from exc

    @staticmethod
    def _schema_violations(exc: ValidationError) -> list[dict[str, Any]]:
        violations: list[dict[str, Any]] = []
        for error in exc.errors()[:8]:
            location = error.get("loc") or ()
            field_path = ".".join(str(part) for part in location) or "$"
            violations.append(
                {
                    "code": "schema_validation_error",
                    "field_path": field_path,
                    "message": str(error.get("msg") or "schema inválido"),
                    "fix_hint": (
                        f"Corrija o campo {field_path} conforme o schema EditPlan."
                    ),
                }
            )
        if not violations:
            violations.append(
                {
                    "code": "schema_validation_error",
                    "field_path": "$",
                    "message": str(exc),
                    "fix_hint": "Corrija o JSON conforme o schema EditPlan.",
                }
            )
        return violations

    def _load_edit_plan_file(self, path: Path) -> EditPlan:
        try:
            text = path.read_text(encoding="utf-8-sig")
        except OSError as exc:
            raise StageFailure(
                "plan",
                "file_not_found",
                f"edit_plan.json não encontrado: {path}",
                details={"violations": []},
            ) from exc
        try:
            payload = json.loads(text)
        except json.JSONDecodeError as exc:
            raise StageFailure(
                "plan",
                "invalid_edit_plan",
                f"JSON inválido em {path}: {exc}",
                details={
                    "violations": [
                        {
                            "code": "invalid_edit_plan_json",
                            "field_path": "$",
                            "message": str(exc),
                            "fix_hint": "Corrija a sintaxe JSON do edit_plan.json.",
                        }
                    ]
                },
            ) from exc
        try:
            return EditPlan.model_validate(payload)
        except ValidationError as exc:
            raise StageFailure(
                "plan",
                "invalid_edit_plan",
                str(exc),
                details={"violations": self._schema_violations(exc)},
            ) from exc

    @staticmethod
    def _permissive_preflight_catalog(plan: EditPlan) -> VaultEnumCatalog:
        tags_by_type: dict[str, set[str]] = {
            "video": set(),
            "image": set(),
            "sfx": set(),
            "music": set(),
        }
        id_lists: dict[str, list[str]] = {
            "video": [],
            "image": [],
            "sfx": [],
            "music": [],
        }

        def _add_ids(kind: str, ids: Sequence[int | None]) -> None:
            for raw_id in ids:
                if raw_id is None:
                    continue
                value = int(raw_id)
                if value <= 0:
                    continue
                entry = f"{value}:preflight"
                if entry not in id_lists[kind]:
                    id_lists[kind].append(entry)

        for broll in plan.brolls:
            tags_by_type["video"].update(str(tag) for tag in broll.required_tags)
            _add_ids("video", [broll.vault_asset_id])
        for sfx in plan.sfx:
            tags_by_type["sfx"].update(str(tag) for tag in sfx.required_tags)
            _add_ids("sfx", [sfx.vault_asset_id])
        for music in plan.music:
            tags_by_type["music"].update(str(tag) for tag in music.required_tags)
            _add_ids("music", [music.vault_asset_id])
        return VaultEnumCatalog(
            schema_version=1,
            tags_by_type={
                kind: sorted(tags)
                for kind, tags in tags_by_type.items()
            },
            labels=["preflight"],
            audio_ids=id_lists,
            updated_at_utc="1970-01-01T00:00:00+00:00",
        )

    @staticmethod
    def _broll_api_keys_configured() -> list[str]:
        return [
            name
            for name, env_var in _BROLL_API_KEY_ENV_VARS.items()
            if str(os.environ.get(env_var, "") or "").strip()
        ]

    def _dark_broll_real_media_sources(
        self,
        spec: StudioRunSpec,
        profile: ChannelProfile,
        inputs: Sequence[MediaInputSpec],
    ) -> list[str]:
        sources: list[str] = []
        offline = bool(getattr(spec, "offline", False))
        if _vault_has_real_broll_assets(spec.vault_data_dir):
            sources.append("vault")
        if _shared_broll_catalog_has_real_media(
            getattr(spec, "shared_broll_catalog_path", "")
        ):
            sources.append("shared_broll_catalog")
        if _default_broll_pool_has_real_media():
            sources.append("pool")
        local_broll_raw = str(profile.local_broll_dir or "").strip()
        if local_broll_raw:
            candidate = Path(local_broll_raw).expanduser()
            if not candidate.is_absolute():
                for base in (self.workspace_root, Path.cwd()):
                    if (base / candidate).is_dir():
                        candidate = base / candidate
                        break
            if candidate.is_dir():
                for entry in sorted(candidate.iterdir()):
                    if not entry.is_file():
                        continue
                    if entry.suffix.casefold() in {
                        *_VIDEO_EXTENSIONS,
                        ".jpg",
                        ".jpeg",
                        ".png",
                        ".webp",
                    }:
                        sources.append("approved_dir")
                        break
        for item in spec.broll_items:
            if not isinstance(item, Mapping):
                continue
            if _is_synthetic_broll_payload(item):
                continue
            raw_path = str(
                item.get("local_path")
                or item.get("path")
                or item.get("file_path")
                or ""
            ).strip()
            if raw_path:
                candidate = Path(raw_path).expanduser()
                if not candidate.is_absolute():
                    candidate = Path.cwd() / candidate
                if candidate.is_file() and not _is_synthetic_broll_path(
                    candidate
                ):
                    sources.append("broll_items")
                    break
            raw_id = item.get("vault_asset_id")
            if (
                isinstance(raw_id, (int, float))
                and not isinstance(raw_id, bool)
                and _vault_asset_is_active(spec.vault_data_dir, int(raw_id))
            ):
                sources.append("broll_items_vault")
                break
        for item in inputs:
            if item.role != "b_roll_source":
                continue
            candidate = self._abs_input_path(item.path)
            if candidate.is_file() and not _is_synthetic_broll_path(candidate):
                sources.append("b_roll_source")
                break
        for raw_source in (spec.b_roll_source, spec.broll_source):
            raw = str(raw_source or "").strip()
            if not raw:
                continue
            candidate = self._abs_input_path(raw)
            if candidate.is_file() and not _is_synthetic_broll_path(candidate):
                sources.append("b_roll_source")
                break
        if spec.allow_external_fallback and not offline:
            keys = self._broll_api_keys_configured()
            if keys:
                sources.append("api:" + ",".join(keys))
        return sources

    def _preflight_dark_broll_media(
        self,
        spec: StudioRunSpec,
        profile: ChannelProfile,
        inputs: Sequence[MediaInputSpec],
    ) -> None:
        if bool(getattr(spec, "allow_synthetic_broll", False)):
            return
        if "broll" not in spec.ordered_stages():
            return
        try:
            recipe = self._load_recipe_for_spec(spec, stage="broll")
        except StageFailure:
            return
        if not is_dark_broll_recipe(recipe, profile):
            return
        if self._dark_broll_real_media_sources(spec, profile, inputs):
            return
        raise _dark_broll_insufficient_failure(
            "pré-condição de produção Dark sem mídia real disponível "
            "(Vault aprovado, pasta aprovada, b_roll_source real ou API "
            "configurada)"
        )

    def _load_explicit_plan_preflight_inputs(
        self,
        spec: StudioRunSpec,
    ) -> tuple[EditPlan | None, RecipeSpec | None]:
        raw = str(spec.edit_plan_path or "").strip()
        if not raw:
            return None, None
        path = Path(raw).expanduser()
        if not path.is_absolute():
            path = Path.cwd() / path
        resolved = path.resolve()
        if not resolved.is_file():
            raise StageFailure(
                "plan",
                "file_not_found",
                f"edit_plan.json não encontrado: {resolved}",
                details={"violations": []},
            )
        plan = self._load_edit_plan_file(resolved)
        recipe = self._load_recipe_for_spec(spec, stage="plan")
        return plan, recipe

    def _preflight_studio_environment(
        self,
        spec: StudioRunSpec,
        *,
        resolved_output: Path,
        primary_path: Path,
        explicit_plan: EditPlan | None,
        explicit_recipe: RecipeSpec | None,
        report: StudioRunReport,
    ) -> None:
        if spec.min_free_gb is not None:
            min_free_gb = float(spec.min_free_gb)
        elif spec.allow_synthetic_broll:
            min_free_gb = DEFAULT_MIN_FREE_GB_SYNTHETIC
        else:
            min_free_gb = DEFAULT_MIN_FREE_GB_REAL
        ordered_stages = spec.ordered_stages()
        probe_input = bool(ordered_stages) and "decup" not in ordered_stages
        edit_plan_path = (
            str(spec.edit_plan_path or "").strip()
            if explicit_plan is None
            else None
        )
        result = preflight_studio_run(
            resolved_output,
            input_video=primary_path,
            min_free_gb=min_free_gb,
            render_melt=bool(spec.render_melt),
            edit_plan=explicit_plan,
            edit_plan_path=edit_plan_path,
            recipe=explicit_recipe,
            vault_enum_loader=(
                (lambda: self._fetch_vault_enum(spec))
                if explicit_plan is not None
                else None
            ),
            probe_input_media=probe_input,
        )
        report.artifacts["preflight"] = {
            "ok": bool(result.get("ok")),
            "error_code": str(result.get("error_code") or ""),
            "warnings": list(result.get("warnings") or []),
            "checks": dict(result.get("checks") or {}),
        }
        if result.get("ok") is True:
            return
        details_list = result.get("error_details")
        first = (
            dict(details_list[0])
            if isinstance(details_list, list)
            and details_list
            and isinstance(details_list[0], Mapping)
            else {}
        )
        stage = str(first.get("stage") or "setup")
        code = str(
            first.get("code")
            or result.get("error_code")
            or "preflight_failed"
        )
        message = str(
            first.get("message")
            or next(
                iter(result.get("errors") or []),
                code,
            )
        )
        details = dict(first.get("details") or {})
        fix_hint = str(first.get("fix_hint") or "")
        if fix_hint:
            details.setdefault("fix_hint", fix_hint)
        for key in ("free_gb", "required_gb"):
            if key in first:
                details.setdefault(key, first[key])
        raise StageFailure(stage, code, message, details=details)

    def _preflight_explicit_edit_plan(self, spec: StudioRunSpec) -> None:
        plan, recipe = self._load_explicit_plan_preflight_inputs(spec)
        if plan is None:
            return
        catalog = self._fetch_vault_enum(spec)
        violations = validate_plan_preflight(
            plan,
            recipe=recipe,
            vault_enum=catalog,
            edited_duration_sec=float(plan.edited_duration_sec),
        )
        if violations:
            raise StageFailure(
                "plan",
                "invalid_edit_plan",
                f"EditPlan inválido: {len(violations)} violação(ões)",
                details={"violations": violations},
            )

    @staticmethod
    def _validate_plan_model(
        plan: EditPlan,
        recipe: RecipeSpec,
        vault_enum: VaultEnumCatalog,
        edited_duration_sec: float,
    ) -> EditPlan:
        violations = validate_plan_preflight(
            plan,
            recipe=recipe,
            vault_enum=vault_enum,
            edited_duration_sec=edited_duration_sec,
        )
        if violations:
            raise StageFailure(
                "plan",
                "invalid_edit_plan",
                f"EditPlan inválido: {len(violations)} violação(ões)",
                details={"violations": violations},
            )
        return plan

    def _invoke_planner_plan(
        self,
        spec: StudioRunSpec,
        *,
        job_path: Path,
        plan_path: Path,
        vault_enum_path: Path | None = None,
    ) -> dict[str, Any]:
        recipe_path = self._resolve_recipe_path(spec)
        planner_cli_mode = (
            "llm_api" if spec.planner_mode == "llm_api" else "brief_only"
        )
        command = self._worker_command(
            "vf-planner",
            "vf-planner",
            "plan",
            "--recipe",
            str(recipe_path),
            "--job-state",
            str(job_path),
            "--output",
            str(plan_path),
            "--mode",
            planner_cli_mode,
            "--workspace-root",
            str(self.workspace_root),
        )
        if vault_enum_path is not None:
            command.extend(["--vault-enum-json", str(vault_enum_path)])
        if spec.vault_data_dir:
            command.extend(["--vault-data-dir", spec.vault_data_dir])
        payload = self._invoke(command)
        if payload.get("ok") is False:
            code = str(payload.get("error_code") or "planner_failed")
            message = str(
                payload.get("error")
                or payload.get("message")
                or "vf-planner plan falhou"
            )
            details: dict[str, Any] = {}
            violations = payload.get("violations")
            if isinstance(violations, list):
                details["violations"] = violations
            raw_details = payload.get("details")
            if isinstance(raw_details, Mapping):
                details.update(dict(raw_details))
            raise StageFailure("plan", code, message, details=details)
        return dict(payload)

    def _edit_plan_from_planner_payload(
        self,
        payload: Mapping[str, Any],
        plan_path: Path,
    ) -> EditPlan:
        raw = payload.get("edit_plan")
        if isinstance(raw, Mapping):
            try:
                return EditPlan.model_validate(dict(raw))
            except ValidationError as exc:
                raise StageFailure(
                    "plan",
                    "edit_plan_validation_failed",
                    str(exc),
                    details={"violations": self._schema_violations(exc)},
                ) from exc
        if plan_path.is_file():
            return self._load_edit_plan_file(plan_path)
        raise StageFailure(
            "plan",
            "invalid_planner_response",
            "vf-planner não retornou edit_plan",
        )

    @staticmethod
    def _vault_empty(vault_enum: VaultEnumCatalog) -> bool:
        return (
            not any(vault_enum.tags_by_type.values())
            and not any(vault_enum.audio_ids.values())
            and not vault_enum.labels
        )

    def _fallback_planner_brief(
        self,
        *,
        spec: StudioRunSpec,
        recipe: RecipeSpec,
        vault_enum: VaultEnumCatalog,
        job: JobState,
        transcript: EditedTranscript,
    ) -> dict[str, Any]:
        available_sources: list[str] = []
        for item in job.inputs:
            if item.role != "b_roll_source":
                continue
            path = str(Path(item.path).expanduser())
            if path and path not in available_sources:
                available_sources.append(path)
        _ = spec
        return {
            "schema_version": 1,
            "recipe_slug": recipe.slug,
            "recipe_name": recipe.name,
            "recipe": recipe.model_dump(mode="json"),
            "edited_duration_sec": round(
                max(0.0, float(transcript.edited_duration_sec)),
                6,
            ),
            "windows": [],
            "vault_empty": self._vault_empty(vault_enum),
            "vault_enum": vault_enum.model_dump(mode="json"),
            "audio_ids": {
                "sfx": list(vault_enum.audio_ids.get("sfx", []))[:20],
                "music": list(vault_enum.audio_ids.get("music", []))[:10],
            },
            "allowed_tags_by_type": {
                key: list(value)
                for key, value in vault_enum.tags_by_type.items()
            },
            "available_b_roll_sources": available_sources,
        }

    def _persist_planner_brief(
        self,
        *,
        spec: StudioRunSpec,
        layout: Any,
        recipe: RecipeSpec,
        vault_enum: VaultEnumCatalog,
        job: JobState,
        job_path: Path,
        transcript: EditedTranscript,
        planner_payload: Mapping[str, Any],
        report: StudioRunReport,
        vault_enum_path: Path | None = None,
    ) -> Path:
        _plan_path, brief_path = self._plan_state_paths(layout)
        raw_brief = planner_payload.get("brief")
        if isinstance(raw_brief, Mapping):
            write_json_atomic(brief_path, dict(raw_brief))
            return brief_path
        if brief_path.is_file():
            return brief_path
        command = self._worker_command(
            "vf-planner",
            "vf-planner",
            "build-brief",
            "--recipe",
            str(self._resolve_recipe_path(spec)),
            "--job-state",
            str(job_path),
            "--output",
            str(brief_path),
            "--workspace-root",
            str(self.workspace_root),
        )
        if vault_enum_path is not None:
            command.extend(["--vault-enum-json", str(vault_enum_path)])
        if spec.vault_data_dir:
            command.extend(["--vault-data-dir", spec.vault_data_dir])
        try:
            payload = self._invoke(command)
        except Exception as exc:  # noqa: BLE001 - brief is diagnostic
            code = str(getattr(exc, "code", "") or type(exc).__name__)
            report.warnings.append(f"planner_brief_failed:{code}")
            payload = {}
        if payload.get("ok") is False:
            code = str(payload.get("error_code") or "planner_brief_failed")
            report.warnings.append(f"planner_brief_failed:{code}")
        else:
            brief = payload.get("brief")
            if isinstance(brief, Mapping):
                write_json_atomic(brief_path, dict(brief))
                return brief_path
            if brief_path.is_file():
                return brief_path
        fallback = self._fallback_planner_brief(
            spec=spec,
            recipe=recipe,
            vault_enum=vault_enum,
            job=job,
            transcript=transcript,
        )
        write_json_atomic(brief_path, fallback)
        report.warnings.append("planner_brief_synthesized")
        return brief_path

    @staticmethod
    def _duration_conflict(
        plan: EditPlan,
        edited_duration_sec: float,
    ) -> StageFailure | None:
        delta = abs(float(plan.edited_duration_sec) - float(edited_duration_sec))
        if delta <= 0.25:
            return None
        return StageFailure(
            "plan",
            "edit_plan_validation_failed",
            (
                f"edited_duration_sec={plan.edited_duration_sec} incompatível "
                f"com a decupagem atual ({edited_duration_sec})"
            ),
            details={
                "violations": [
                    {
                        "code": "edited_duration_mismatch",
                        "field_path": "edited_duration_sec",
                        "message": (
                            "diferença de duração maior que 0.25s invalida o "
                            "reaproveitamento do plano"
                        ),
                        "fix_hint": "Gere um novo EditPlan para a decupagem atual.",
                    }
                ]
            },
        )

    @staticmethod
    def _planner_mode_used(spec: StudioRunSpec, source: str) -> str:
        if source == "llm_api":
            return "llm_api"
        if source == "explicit_plan":
            return "explicit_plan"
        if source == "reused":
            return (
                "llm_api"
                if spec.planner_mode == "llm_api"
                else "explicit_plan"
            )
        return "deterministic"

    def _ensure_scene_map_for_plan(
        self,
        *,
        job_path: Path,
        layout: Any,
        report: StudioRunReport,
    ) -> None:
        job = read_json_model(job_path, JobState)
        if job.scene_map_path:
            existing = Path(job.scene_map_path).expanduser()
            if not existing.is_absolute():
                existing = Path(job.project_dir).expanduser() / existing
            if existing.is_file():
                report.artifacts["scene_map_path"] = str(existing.resolve())
                return
        base = self._load_base_timeline(job, job_path)
        if base is None:
            return
        scene_path = Path(layout.state_dir) / "scene_map.json"
        shared_cache_raw = os.environ.get("VF_STUDIO_CACHE_DIR", "").strip()
        scene_cache_dir = (
            Path(shared_cache_raw).expanduser() / "scene_maps"
            if shared_cache_raw
            else Path(layout.state_dir) / "_scene_map_cache"
        )
        source_fingerprint = str(job.video_fingerprint or "").strip()
        if not source_fingerprint:
            source_candidate = Path(str(base.source_video or "")).expanduser()
            if source_candidate.is_file():
                try:
                    source_fingerprint = compute_video_fingerprint(
                        source_candidate
                    )
                except OSError:
                    source_fingerprint = ""
        try:
            build_scene_map_cached(
                base,
                scene_path,
                cache_dir=scene_cache_dir,
                source_fingerprint=source_fingerprint,
            )
        except (CoreMediaError, OSError, ValueError) as exc:
            code = str(getattr(exc, "code", "") or type(exc).__name__)
            report.warnings.append(f"scene_map_failed:{code}")
            return
        updated = job.model_copy(
            update={"scene_map_path": str(scene_path.resolve())}
        )
        write_json_atomic(job_path, updated)
        report.artifacts["scene_map_path"] = str(scene_path.resolve())

    def _run_plan_stage(
        self,
        *,
        spec: StudioRunSpec,
        job_path: Path,
        layout: Any,
        report: StudioRunReport,
    ) -> None:
        plan_path, brief_path = self._plan_state_paths(layout)
        explicit_raw = str(spec.edit_plan_path or "").strip()
        if spec.planner_mode == "off" and not explicit_raw:
            self._mark_stage_skipped(job_path, "plan")
            report.warnings.append("plan_disabled_by_mode")
            report.artifacts["plan"] = {
                "ok": True,
                "source": "off",
                "planner_mode": spec.planner_mode,
                "planner_mode_used": "deterministic",
                "skipped": True,
                "edit_plan_path": "",
                "planner_brief_path": "",
            }
            report.artifacts["planner_mode_used"] = "deterministic"
            return
        recipe = self._load_recipe_for_spec(spec, stage="plan")
        job = read_json_model(job_path, JobState)
        transcript = self._load_transcript_from_job(job, job_path)
        if transcript is None:
            raise StageFailure(
                "plan",
                "transcript_missing",
                "JobState sem edited_transcript_path para planejar",
            )
        self._ensure_scene_map_for_plan(
            job_path=job_path,
            layout=layout,
            report=report,
        )
        job = read_json_model(job_path, JobState)
        duration = float(transcript.edited_duration_sec)
        vault_enum = self._fetch_vault_enum(spec)
        vault_enum_path = layout.state_dir / "vault_enum.json"
        write_json_atomic(vault_enum_path, vault_enum)
        plan: EditPlan | None = None
        source = ""
        reused = False
        planner_payload: Mapping[str, Any] = {}
        if explicit_raw:
            explicit_path = Path(explicit_raw).expanduser()
            if not explicit_path.is_absolute():
                explicit_path = Path.cwd() / explicit_path
            explicit_path = explicit_path.resolve()
            if not explicit_path.is_file():
                raise StageFailure(
                    "plan",
                    "file_not_found",
                    f"edit_plan.json não encontrado: {explicit_path}",
                    details={"violations": []},
                )
            plan = self._load_edit_plan_file(explicit_path)
            plan = self._validate_plan_model(
                plan,
                recipe,
                vault_enum,
                duration,
            )
            write_json_atomic(plan_path, plan)
            source = "explicit_plan"
        elif spec.planner_mode == "explicit_plan":
            if not plan_path.is_file():
                raise StageFailure(
                    "plan",
                    "edit_plan_path_required",
                    "planner_mode='explicit_plan' exige --edit-plan",
                )
            candidate = self._load_edit_plan_file(plan_path)
            conflict = self._duration_conflict(candidate, duration)
            if conflict is not None:
                raise conflict
            plan = self._validate_plan_model(
                candidate,
                recipe,
                vault_enum,
                duration,
            )
            source = "reused"
            reused = True
        else:
            if spec.reuse_plan and plan_path.is_file():
                candidate: EditPlan | None = None
                try:
                    candidate = self._load_edit_plan_file(plan_path)
                except StageFailure:
                    candidate = None
                if (
                    candidate is not None
                    and self._duration_conflict(candidate, duration) is None
                ):
                    try:
                        plan = self._validate_plan_model(
                            candidate,
                            recipe,
                            vault_enum,
                            duration,
                        )
                    except StageFailure:
                        plan = None
                    else:
                        source = "reused"
                        reused = True
            if plan is None:
                planner_payload = self._invoke_planner_plan(
                    spec,
                    job_path=job_path,
                    plan_path=plan_path,
                    vault_enum_path=vault_enum_path,
                )
                plan = self._edit_plan_from_planner_payload(
                    planner_payload,
                    plan_path,
                )
                plan = self._validate_plan_model(
                    plan,
                    recipe,
                    vault_enum,
                    duration,
                )
                write_json_atomic(plan_path, plan)
                source = "llm_api"
                brief_path = self._persist_planner_brief(
                    spec=spec,
                    layout=layout,
                    recipe=recipe,
                    vault_enum=vault_enum,
                    job=job,
                    job_path=job_path,
                    transcript=transcript,
                    planner_payload=planner_payload,
                    report=report,
                    vault_enum_path=vault_enum_path,
                )
        assert plan is not None
        if not brief_path.is_file():
            write_json_atomic(
                brief_path,
                self._fallback_planner_brief(
                    spec=spec,
                    recipe=recipe,
                    vault_enum=vault_enum,
                    job=job,
                    transcript=transcript,
                ),
            )
        planner_mode_used = self._planner_mode_used(spec, source)
        report.artifacts["plan"] = {
            "ok": True,
            "source": source,
            "reused": reused,
            "planner_mode": spec.planner_mode,
            "planner_mode_used": planner_mode_used,
            "recipe_slug": recipe.slug,
            "edited_duration_sec": float(plan.edited_duration_sec),
            "edit_plan_path": str(plan_path.resolve()),
            "planner_brief_path": str(brief_path.resolve()),
            "counts": {
                "brolls": len(plan.brolls),
                "mographs": len(plan.mographs),
                "camera_fx": len(plan.camera_fx),
                "sfx": len(plan.sfx),
                "music": len(plan.music),
            },
        }
        report.artifacts["planner_mode_used"] = planner_mode_used

    def _active_plan(
        self,
        spec: StudioRunSpec,
        layout: Any,
        stage: str,
    ) -> EditPlan | None:
        if spec.planner_mode == "off" and not spec.edit_plan_path:
            return None
        plan_path, _brief_path = self._plan_state_paths(layout)
        if not plan_path.is_file():
            return None
        try:
            return self._load_edit_plan_file(plan_path)
        except StageFailure as exc:
            raise StageFailure(
                stage,
                exc.code,
                exc.message,
                details=exc.details,
            ) from exc

    def _parallel_prep_eligible(
        self,
        *,
        spec: StudioRunSpec,
        layout: Any,
        job: JobState | None,
        report: StudioRunReport,
    ) -> bool:
        _ = report
        if job is None:
            return False
        ordered = spec.ordered_stages()
        if "broll" not in ordered or "mograph" not in ordered:
            return False
        if self._stage_is_done(job, "broll") or self._stage_is_done(
            job,
            "mograph",
        ):
            return False
        if spec.narrator_pip:
            return False
        plan = self._active_plan(spec, layout, "broll")
        if plan is None:
            return False
        recipe = self._load_recipe_for_spec(spec, stage="broll")
        if not recipe.broll_enabled:
            return False
        if not (recipe.mograph_enabled or recipe.camera_fx_enabled):
            return False
        broll_payload = to_broll_payload(plan, recipe=recipe)
        broll_placements = broll_payload.get("placements")
        if not isinstance(broll_placements, list) or not broll_placements:
            return False
        mograph_payload = to_mograph_payload(plan, recipe=recipe)
        mograph_items = mograph_payload.get("items")
        return isinstance(mograph_items, list) and bool(mograph_items)

    @staticmethod
    def _restore_file_snapshot(
        path: Path,
        snapshot: bytes | None,
    ) -> None:
        if snapshot is None:
            path.unlink(missing_ok=True)
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
        try:
            temporary.write_bytes(snapshot)
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)

    @staticmethod
    def _parallel_stage_failure(
        stage: str,
        exc: BaseException,
    ) -> StageFailure:
        if isinstance(exc, StageFailure):
            return StageFailure(
                stage,
                exc.code,
                exc.message,
                details=exc.details,
            )
        code = str(getattr(exc, "code", "") or type(exc).__name__)
        worker_error = str(getattr(exc, "worker_error", "") or "")
        message = worker_error or str(exc) or code
        details: dict[str, Any] = {}
        fix_hint = str(getattr(exc, "fix_hint", "") or "")
        if fix_hint:
            details["fix_hint"] = fix_hint
        for attr in (
            "worker_error_code",
            "returncode",
            "stdout_tail",
            "stderr_tail",
        ):
            value = getattr(exc, attr, None)
            if value not in (None, ""):
                details[attr] = value
        return StageFailure(stage, code, message, details=details)

    @staticmethod
    def _parallel_manifest_path(
        *,
        stage_report: StudioRunReport,
        artifact_key: str,
        layout: Any,
        manifest_key: str,
        output_dir: Path,
    ) -> Path | None:
        artifact = stage_report.artifacts.get(artifact_key)
        raw = (
            str(artifact.get("manifest_path") or "")
            if isinstance(artifact, Mapping)
            else ""
        )
        candidate = Path(raw).expanduser() if raw else Path()
        if raw:
            if not candidate.is_absolute():
                candidate = output_dir / candidate
            if candidate.is_file():
                return candidate.resolve()
        fallback = Path(layout.manifests_dir) / f"{manifest_key}.json"
        return fallback.resolve() if fallback.is_file() else None

    def _run_parallel_mograph_broll(
        self,
        *,
        spec: StudioRunSpec,
        job_path: Path,
        job: JobState,
        output_dir: Path,
        layout: Any,
        inputs: Sequence[MediaInputSpec],
        profile: ChannelProfile,
        report: StudioRunReport,
    ) -> JobState:
        plan = self._active_plan(spec, layout, "broll")
        if plan is None:
            raise StageFailure(
                "broll",
                "plan_missing",
                "EditPlan ausente para execução paralela",
            )
        recipe = self._load_recipe_for_spec(spec, stage="broll")
        manifests_dir = Path(layout.manifests_dir)
        motion_manifest_path = manifests_dir / "motion.json"
        broll_manifest_path = manifests_dir / "broll.json"
        snapshot_paths = [
            job_path,
            motion_manifest_path,
            broll_manifest_path,
        ]
        snapshots = {
            path: (path.read_bytes() if path.is_file() else None)
            for path in snapshot_paths
        }
        motion_report = StudioRunReport(ok=True)
        broll_report = StudioRunReport(ok=True)

        def _run_motion() -> float:
            started = time.perf_counter()
            with self._stage_watchdog(
                spec,
                "mograph",
                timing_sink=motion_report.timings_sec,
            ):
                self._run_planned_mograph_stage(
                    spec=spec,
                    job_path=job_path,
                    job=job,
                    output_dir=output_dir,
                    layout=layout,
                    profile=profile,
                    report=motion_report,
                    plan=plan,
                    recipe=recipe,
                    defer_compile=True,
                )
            return time.perf_counter() - started

        def _run_broll() -> float:
            started = time.perf_counter()
            with self._stage_watchdog(
                spec,
                "broll",
                timing_sink=broll_report.timings_sec,
            ):
                self._run_planned_broll_stage(
                    spec=spec,
                    job_path=job_path,
                    job=job,
                    output_dir=output_dir,
                    layout=layout,
                    inputs=inputs,
                    profile=profile,
                    report=broll_report,
                    plan=plan,
                    recipe=recipe,
                    defer_compile=True,
                )
            return time.perf_counter() - started

        errors: dict[str, BaseException] = {}
        durations: dict[str, float] = {}
        with ThreadPoolExecutor(max_workers=bounded_worker_count(2)) as executor:
            futures = {
                "mograph": executor.submit(_run_motion),
                "broll": executor.submit(_run_broll),
            }
            for name in ("mograph", "broll"):
                try:
                    durations[name] = float(futures[name].result())
                except BaseException as exc:  # noqa: BLE001 - restored below
                    errors[name] = exc
        if errors:
            for path, snapshot in snapshots.items():
                self._restore_file_snapshot(path, snapshot)
            failed_stage = "mograph" if "mograph" in errors else "broll"
            raise self._parallel_stage_failure(
                failed_stage,
                errors[failed_stage],
            )
        resolved_motion = self._parallel_manifest_path(
            stage_report=motion_report,
            artifact_key="mograph",
            layout=layout,
            manifest_key="motion",
            output_dir=output_dir,
        )
        resolved_broll = self._parallel_manifest_path(
            stage_report=broll_report,
            artifact_key="broll",
            layout=layout,
            manifest_key="broll",
            output_dir=output_dir,
        )
        if resolved_motion is None or resolved_broll is None:
            for path, snapshot in snapshots.items():
                self._restore_file_snapshot(path, snapshot)
            missing_stage = "mograph" if resolved_motion is None else "broll"
            raise StageFailure(
                missing_stage,
                "manifest_missing",
                f"manifesto {missing_stage} não foi gerado",
            )
        report.warnings.extend(motion_report.warnings)
        report.warnings.extend(broll_report.warnings)
        for key, value in motion_report.artifacts.items():
            report.artifacts[key] = value
        for key, value in broll_report.artifacts.items():
            report.artifacts[key] = value
        report.timings_sec["mograph"] = round(
            durations.get("mograph", 0.0),
            3,
        )
        for _stage_timings in (
            motion_report.timings_sec,
            broll_report.timings_sec,
        ):
            for _timing_key, _timing_value in _stage_timings.items():
                if _timing_key in {"total"}:
                    continue
                report.timings_sec[_timing_key] = round(
                    float(_timing_value),
                    3,
                )
        raw_job = snapshots.get(job_path)
        base_job = (
            JobState.model_validate_json(raw_job.decode("utf-8-sig"))
            if raw_job
            else job
        )
        manifests = dict(base_job.manifests)
        manifests["motion"] = str(resolved_motion.resolve())
        manifests["broll"] = str(resolved_broll.resolve())
        completed = list(base_job.completed_stages)
        for marker in ("broll", "mograph", "motion"):
            if marker not in completed:
                completed.append(marker)
        updated = base_job.model_copy(
            update={
                "manifests": manifests,
                "completed_stages": completed,
            }
        )
        write_json_atomic(job_path, updated)
        return updated

    @staticmethod
    def _mark_stage_skipped(job_path: Path, stage: str) -> None:
        job = read_json_model(job_path, JobState)
        skipped = list(job.skipped_stages)
        if stage not in skipped:
            skipped.append(stage)
            write_json_atomic(
                job_path,
                job.model_copy(update={"skipped_stages": skipped}),
            )

    # ------------------------------------------------------------------
    # Stage: broll (+ narrator PiP)
    # ------------------------------------------------------------------
    def _run_broll_stage(
        self,
        *,
        spec: StudioRunSpec,
        job_path: Path,
        job: JobState,
        output_dir: Path,
        layout: Any,
        inputs: Sequence[MediaInputSpec],
        profile: ChannelProfile,
        report: StudioRunReport,
    ) -> None:
        plan = self._active_plan(spec, layout, "broll")
        if plan is not None:
            recipe = self._load_recipe_for_spec(spec, stage="broll")
            self._run_planned_broll_stage(
                spec=spec,
                job_path=job_path,
                job=job,
                output_dir=output_dir,
                layout=layout,
                inputs=inputs,
                profile=profile,
                report=report,
                plan=plan,
                recipe=recipe,
            )
            return
        placements: list[dict[str, Any]] = []
        shared_cache_dir = self._broll_shared_cache_dir()
        recipe_meta: RecipeSpec | None
        try:
            recipe_meta = self._load_recipe_for_spec(spec, stage="broll")
        except StageFailure:
            recipe_meta = None
        dark_broll = bool(
            is_dark_broll_recipe(recipe_meta, profile)
            or bool(getattr(job, "hide_v1", False))
        )
        allow_synthetic_broll = bool(
            getattr(spec, "allow_synthetic_broll", False)
        )
        reject_synthetic_media = bool(
            dark_broll and not allow_synthetic_broll
        )
        if spec.broll_items:
            placements.extend(
                self._prepare_broll_slot_metadata(
                    spec=spec,
                    inputs=inputs,
                    items=[dict(item) for item in spec.broll_items],
                    profile=profile,
                    report=report,
                    reject_synthetic_media=reject_synthetic_media,
                    job=job,
                )
            )
        elif profile.broll_coverage_mode != "off":
            slots_payload: dict[str, Any] = {"slots": []}
            command = self._worker_command(
                "vf-broll",
                "vf-broll",
                "suggest-slots",
                "--job-state",
                str(job_path),
                "--coverage-mode",
                profile.broll_coverage_mode,
                "--slots-per-45s",
                str(profile.broll_slots_per_45s),
                "--min-slot-duration",
                str(profile.broll_min_duration_sec),
                "--max-slot-duration",
                str(profile.broll_max_duration_sec),
                "--max-slots",
                str(max(0, int(spec.max_broll_slots))),
            )
            slots_payload = self._invoke(command)
            self._check_worker_ok("broll", slots_payload)
            report.warnings.extend(_payload_warnings(slots_payload))
            slots = slots_payload.get("slots")
            if not isinstance(slots, list):
                slots = []
            cap = int(spec.max_broll_slots) if spec.max_broll_slots > 0 else 6
            pool_dir = self._broll_pool_dir(
                spec,
                inputs,
                reject_synthetic_media=reject_synthetic_media,
                job=job,
            )
            orientation = (
                "portrait" if spec.aspect_preset == "portrait_9_16" else "landscape"
            )
            allow_external_broll = bool(
                spec.allow_external_fallback
            ) and not bool(getattr(spec, "offline", False))
            source_mode = (
                "vault_first"
                if allow_external_broll
                else "vault_only"
            )
            selection = _BrollCandidateSelection()

            def _search_auto_slot(
                slot: Mapping[str, Any],
                slot_index: int,
                query_text: str,
                kind_value: str,
                *,
                exclude_ids: Sequence[str] = (),
            ) -> list[Mapping[str, Any]]:
                search_cmd = self._worker_command(
                    "vf-broll",
                    "vf-broll",
                    "search",
                    "--query",
                    query_text,
                    "--output-dir",
                    str(output_dir),
                    "--kind",
                    kind_value,
                    "--orientation",
                    orientation,
                    "--limit",
                    str(int(spec.broll_limit)),
                    "--source-mode",
                    source_mode,
                    "--shared-cache-dir",
                    shared_cache_dir,
                    "--job-state",
                    str(job_path),
                    "--context-text",
                    str(slot.get("spoken_context") or ""),
                )
                for excluded_id in list(dict.fromkeys(exclude_ids))[:32]:
                    search_cmd.extend(
                        ["--exclude-candidate-id", excluded_id]
                    )
                if pool_dir:
                    search_cmd.extend(["--local-media-dir", pool_dir])
                if profile.local_broll_dir:
                    search_cmd.extend(
                        ["--approved-dir", profile.local_broll_dir]
                    )
                if spec.vault_data_dir and (
                    not reject_synthetic_media
                    or _vault_has_real_broll_assets(spec.vault_data_dir)
                ):
                    search_cmd.extend(
                        ["--vault-data-dir", spec.vault_data_dir]
                    )
                if reject_synthetic_media:
                    search_cmd.append("--reject-synthetic-media")
                search_cmd.append(
                    "--allow-external-fallback"
                    if allow_external_broll
                    else "--no-external-fallback"
                )
                self._append_broll_catalog_args(spec, search_cmd)
                try:
                    search_payload = self._invoke(search_cmd)
                except _cli_bridge.WorkerBridgeError as exc:
                    report.warnings.append(
                        f"broll_search_failed:{slot_index}:{exc.code}"
                    )
                    return []
                if search_payload.get("ok") is False:
                    code = str(
                        search_payload.get("error_code")
                        or "broll_search_failed"
                    )
                    report.warnings.append(
                        f"broll_search_failed:{slot_index}:{code}"
                    )
                    return []
                report.warnings.extend(_payload_warnings(search_payload))
                candidates = search_payload.get("candidates")
                if not isinstance(candidates, list):
                    return []
                valid = [
                    candidate
                    for candidate in candidates
                    if isinstance(candidate, Mapping)
                    and (
                        str(candidate.get("local_path") or "")
                        or str(candidate.get("candidate_id") or "")
                    )
                    and not (
                        reject_synthetic_media
                        and _is_synthetic_broll_payload(candidate)
                    )
                ]
                if reject_synthetic_media and len(valid) < len(candidates):
                    warning = (
                        f"broll_synthetic_media_blocked:{slot_index}"
                    )
                    if warning not in report.warnings:
                        report.warnings.append(warning)
                selection.remember(
                    valid,
                    default_kind=(
                        kind_value
                        if kind_value in {"video", "image"}
                        else "any"
                    ),
                )
                return valid

            slot_templates: list[dict[str, Any]] = []

            def _choose_auto_candidate(
                candidates: Sequence[Mapping[str, Any]],
                expected_kind: str,
            ) -> dict[str, Any] | None:
                if not candidates:
                    return None
                chosen = selection.choose(
                    candidates,
                    expected_kind=expected_kind,
                )
                if chosen is not None:
                    return chosen
                if expected_kind in {"video", "image"}:
                    chosen = selection.choose(candidates, expected_kind="any")
                    if chosen is not None:
                        return chosen
                chosen = selection.choose_from_pool(
                    expected_kind=expected_kind
                )
                if chosen is not None:
                    return chosen
                if expected_kind in {"video", "image"}:
                    chosen = selection.choose_from_pool(expected_kind="any")
                return chosen

            def _auto_candidate_for_slot(
                slot: Mapping[str, Any],
                slot_index: int,
                query_text: str,
                requested_kind: str,
            ) -> dict[str, Any] | None:
                primary = _search_auto_slot(
                    slot,
                    slot_index,
                    query_text,
                    requested_kind,
                )
                chosen = _choose_auto_candidate(primary, requested_kind)
                if chosen is not None:
                    return chosen
                complement_kind = (
                    "image"
                    if requested_kind == "video"
                    else "video"
                    if requested_kind == "image"
                    else None
                )
                attempts: list[tuple[str, str]] = [
                    (query_text, requested_kind),
                    (f"{query_text} alternate view".strip(), requested_kind),
                    *(
                        (fallback_query, requested_kind)
                        for fallback_query in _broll_query_fallbacks(
                            query_text
                        )[:2]
                    ),
                ]
                if complement_kind is not None:
                    attempts.append((query_text, complement_kind))
                    attempts.extend(
                        (fallback_query, complement_kind)
                        for fallback_query in _broll_query_fallbacks(
                            query_text
                        )[:2]
                    )
                seen_attempts: set[tuple[str, str]] = set()
                for attempt_query, attempt_kind in attempts:
                    attempt_key = (
                        attempt_query.casefold(),
                        attempt_kind,
                    )
                    if attempt_key in seen_attempts:
                        continue
                    seen_attempts.add(attempt_key)
                    supplemental = _search_auto_slot(
                        slot,
                        slot_index,
                        attempt_query,
                        attempt_kind,
                        exclude_ids=selection.excluded_candidate_ids(),
                    )
                    chosen = _choose_auto_candidate(
                        supplemental,
                        attempt_kind,
                    )
                    if chosen is not None:
                        return chosen
                if spec.broll_allow_source_reuse:
                    reused = selection.choose_from_pool_allow_reuse(
                        expected_kind=requested_kind
                    )
                    if reused is None and complement_kind is not None:
                        reused = selection.choose_from_pool_allow_reuse(
                            expected_kind=complement_kind
                        )
                    if reused is None:
                        reused = selection.choose_from_pool_allow_reuse(
                            expected_kind="any"
                        )
                    if reused is not None:
                        warning = (
                            f"broll_pool_reuse_fallback:{slot_index}"
                        )
                        if warning not in report.warnings:
                            report.warnings.append(warning)
                        return reused
                return None

            unfilled_auto_slots: list[tuple[int, float, float]] = []
            for slot_index, raw_slot in enumerate(slots[:cap]):
                if not isinstance(raw_slot, Mapping):
                    continue
                slot = dict(raw_slot)
                slot_templates.append(dict(slot))
                queries = slot.get("suggested_queries")
                query = (
                    str(queries[0])
                    if isinstance(queries, list) and queries
                    else str(slot.get("anchor_word") or "b-roll")
                )
                kind = str(slot.get("recommended_kind") or "video")
                if kind not in {"video", "image", "any"}:
                    kind = "video"
                candidate = _auto_candidate_for_slot(
                    slot,
                    slot_index,
                    query,
                    kind,
                )
                if candidate is None:
                    unfilled_auto_slots.append(
                        (
                            slot_index,
                            float(slot.get("start_sec") or 0.0),
                            float(slot.get("end_sec") or 0.0),
                        )
                    )
                    continue
                placement = self._build_broll_placement(
                    slot=slot,
                    candidate=dict(candidate),
                    query=query,
                    kind=str(candidate.get("kind") or kind),
                )
                if placement is not None:
                    placements.append(placement)
            if placements and slot_templates:
                base_timeline = self._load_base_timeline(job, job_path)
                project_duration = max(
                    float(
                        self._job_duration(
                            job,
                            job_path,
                            base_timeline,
                        )
                    ),
                    max(
                        float(item.get("end_sec") or 0.0)
                        for item in placements
                    ),
                )
                blocked = (
                    []
                    if profile.hide_v1
                    or profile.broll_coverage_mode == "full_cover"
                    else self._job_screen_blocked_ranges(job, job_path)
                )

                def _make_gap_auto(
                    item: Mapping[str, Any],
                    start_sec: float,
                    end_sec: float,
                    index: int,
                ) -> dict[str, Any] | None:
                    del start_sec, end_sec
                    queries = item.get("suggested_queries")
                    gap_query = (
                        str(queries[0])
                        if isinstance(queries, list) and queries
                        else str(item.get("anchor_word") or "b-roll")
                    )
                    gap_kind = str(
                        item.get("recommended_kind") or "video"
                    )
                    if gap_kind not in {"video", "image", "any"}:
                        gap_kind = "video"
                    gap_candidate = _auto_candidate_for_slot(
                        item,
                        len(slot_templates) + index,
                        gap_query,
                        gap_kind,
                    )
                    if gap_candidate is None:
                        return None
                    return self._build_broll_placement(
                        slot=item,
                        candidate=dict(gap_candidate),
                        query=gap_query,
                        kind=str(
                            gap_candidate.get("kind") or gap_kind
                        ),
                    )

                placements = self._close_broll_placement_gaps(
                    placements=placements,
                    duration_sec=project_duration,
                    blocked_ranges=blocked,
                    template_items=slot_templates,
                    make_placement=_make_gap_auto,
                )
            for slot_index, slot_start, slot_end in unfilled_auto_slots:
                covered = any(
                    float(placement.get("start_sec") or 0.0)
                    < slot_end - 1e-6
                    and float(placement.get("end_sec") or 0.0)
                    > slot_start + 1e-6
                    for placement in placements
                )
                if covered:
                    continue
                report.warnings.append(f"broll_slot_unfilled:{slot_index}")
            if reject_synthetic_media and not placements:
                raise _dark_broll_insufficient_failure(
                    "nenhuma mídia real encontrada para os slots Dark"
                )
            if reject_synthetic_media:
                unresolved_slots = [
                    slot_index
                    for slot_index, slot_start, slot_end in unfilled_auto_slots
                    if not any(
                        float(placement.get("start_sec") or 0.0)
                        < slot_end - 1e-6
                        and float(placement.get("end_sec") or 0.0)
                        > slot_start + 1e-6
                        for placement in placements
                    )
                ]
                if unresolved_slots:
                    raise _dark_broll_insufficient_failure(
                        "slots Dark sem mídia real: "
                        + ",".join(str(item) for item in unresolved_slots[:8])
                    )
        elif reject_synthetic_media:
            raise _dark_broll_insufficient_failure(
                "nenhum slot Dark pôde ser preenchido com mídia real"
            )
        if placements:
            items_path = layout.state_dir / "broll_items.json"
            write_json_atomic(items_path, placements)
            apply_cmd = self._worker_command(
                "vf-broll",
                "vf-broll",
                "apply",
                "--output-dir",
                str(output_dir),
                "--items",
                str(items_path),
                "--job-state",
                str(job_path),
                "--video",
                str(self._abs_input_path(job.source_video)),
                "--review",
                "--shared-cache-dir",
                shared_cache_dir,
                "--forbid-any-source-reuse",
            )
            if spec.vault_data_dir:
                apply_cmd.extend(["--vault-data-dir", spec.vault_data_dir])
            if profile.hide_v1 or profile.broll_coverage_mode == "full_cover":
                apply_cmd.append("--full-cover")
            if reject_synthetic_media:
                apply_cmd.append("--reject-synthetic-media")
            if self._broll_ingest_external_requested(spec):
                apply_cmd.append("--ingest-external-to-vault")
            self._append_broll_catalog_args(
                spec,
                apply_cmd,
                include_offline=False,
            )
            apply_payload = self._invoke(apply_cmd)
            self._check_worker_ok("broll", apply_payload)
            report.warnings.extend(_payload_warnings(apply_payload))
            self._record_worker_paths(
                job_path,
                stage="broll",
                payload=apply_payload,
                output_dir=output_dir,
                layout=layout,
            )
            report.artifacts["broll"] = {
                "placement_count": int(
                    apply_payload.get("placement_count") or len(placements)
                ),
                "approved_count": int(
                    apply_payload.get("approved_count") or len(placements)
                ),
                "manifest_path": str(
                    apply_payload.get("manifest_path") or ""
                ),
                "kdenlive_path": str(apply_payload.get("kdenlive_path") or ""),
            }
        elif profile.broll_coverage_mode == "off":
            report.warnings.append("broll_disabled_by_profile")
        else:
            report.warnings.append("broll_no_placements")
        if spec.narrator_pip:
            self._apply_narrator_pip(
                spec=spec,
                job_path=job_path,
                output_dir=output_dir,
                layout=layout,
                inputs=inputs,
                report=report,
            )
        self._ensure_manifest_from_layout(
            job_path,
            layout,
            "broll",
            report,
            stage="broll",
        )

    @staticmethod
    def _candidate_asset_id(candidate: Mapping[str, Any]) -> int:
        raw = candidate.get("asset_id")
        if isinstance(raw, bool):
            return 0
        if isinstance(raw, int):
            return raw if raw > 0 else 0
        if isinstance(raw, str) and raw.strip().isdigit():
            return int(raw.strip())
        return 0

    @staticmethod
    def _plan_orientation(aspect_preset: str) -> str:
        if aspect_preset == "portrait_9_16":
            return "portrait"
        if aspect_preset == "square_1_1":
            return "any"
        return "landscape"

    def _run_planned_broll_stage(
        self,
        *,
        spec: StudioRunSpec,
        job_path: Path,
        job: JobState,
        output_dir: Path,
        layout: Any,
        inputs: Sequence[MediaInputSpec],
        profile: ChannelProfile,
        report: StudioRunReport,
        plan: EditPlan,
        recipe: RecipeSpec,
        defer_compile: bool = False,
    ) -> None:
        if not recipe.broll_enabled:
            if not defer_compile:
                self._mark_stage_skipped(job_path, "broll")
            report.warnings.append("broll_disabled_by_recipe")
            return
        dark_broll = bool(
            is_dark_broll_recipe(recipe, profile)
            or bool(getattr(job, "hide_v1", False))
        )
        allow_synthetic_broll = bool(
            getattr(spec, "allow_synthetic_broll", False)
        )
        reject_synthetic_media = bool(
            dark_broll and not allow_synthetic_broll
        )
        payload = to_broll_payload(
            plan,
            recipe=recipe,
            profile=profile,
            allow_synthetic_broll=allow_synthetic_broll,
        )
        planned = payload.get("placements")
        planned_items = (
            [item for item in planned if isinstance(item, Mapping)]
            if isinstance(planned, list)
            else []
        )
        if not planned_items:
            if reject_synthetic_media:
                raise _dark_broll_insufficient_failure(
                    "plano Dark sem placements de B-roll real"
                )
            if not defer_compile:
                self._mark_stage_skipped(job_path, "broll")
            report.warnings.append("broll_plan_empty")
            return
        planned_items = self._prepare_broll_slot_metadata(
            spec=spec,
            inputs=inputs,
            items=planned_items,
            profile=profile,
            report=report,
            reject_synthetic_media=reject_synthetic_media,
            job=job,
        )
        pool_dir = self._broll_pool_dir(
            spec,
            inputs,
            reject_synthetic_media=reject_synthetic_media,
            job=job,
        )
        full_cover_for_gaps = bool(
            payload.get("full_cover")
        ) or recipe_full_broll_coverage(recipe, profile)
        orientation = self._plan_orientation(plan.aspect_preset)
        placements: list[dict[str, Any]] = []
        selection = _BrollCandidateSelection()
        allow_source_reuse = bool(
            payload.get("full_cover")
            or recipe_full_broll_coverage(recipe, profile)
            or spec.broll_allow_source_reuse
        )
        distinct_media_required = bool(
            payload.get("distinct_media_required")
        ) or str(getattr(recipe, "slug", "") or "") == "long_dynamic_ready_16x9"
        planned_search_limit = max(1, int(spec.broll_limit))
        if distinct_media_required or len(planned_items) >= 8:
            planned_search_limit = max(
                planned_search_limit,
                min(50, len(planned_items)),
            )
        unfilled_slots: list[tuple[str, float, float]] = []
        for raw_item in planned_items:
            item = dict(raw_item)
            slot_label = str(item.get("slot_id") or "")
            candidate = self._search_planned_broll(
                spec=spec,
                item=item,
                job_path=job_path,
                job=job,
                output_dir=output_dir,
                profile=profile,
                report=report,
                pool_dir=pool_dir,
                orientation=orientation,
                selection=selection,
                allow_reuse=allow_source_reuse,
                search_limit=planned_search_limit,
                reject_synthetic_media=reject_synthetic_media,
            )
            if candidate is None:
                unfilled_slots.append(
                    (
                        slot_label,
                        float(item.get("start_sec") or 0.0),
                        float(item.get("end_sec") or 0.0),
                    )
                )
                continue
            placement = self._build_planned_broll_placement(item, candidate)
            if placement is not None:
                placements.append(placement)
        if placements:
            base_timeline = self._load_base_timeline(job, job_path)
            project_duration = max(
                float(
                    self._job_duration(
                        job,
                        job_path,
                        base_timeline,
                    )
                ),
                max(
                    float(item.get("end_sec") or 0.0)
                    for item in placements
                ),
            )
            blocked = (
                []
                if full_cover_for_gaps
                else self._job_screen_blocked_ranges(job, job_path)
            )

            def _make_gap_planned(
                gap_item: Mapping[str, Any],
                start_sec: float,
                end_sec: float,
                index: int,
            ) -> dict[str, Any] | None:
                del start_sec, end_sec, index
                gap_candidate = self._search_planned_broll(
                    spec=spec,
                    item=gap_item,
                    job_path=job_path,
                    job=job,
                    output_dir=output_dir,
                    profile=profile,
                    report=report,
                    pool_dir=pool_dir,
                    orientation=orientation,
                    selection=selection,
                    allow_reuse=allow_source_reuse,
                    search_limit=planned_search_limit,
                    reject_synthetic_media=reject_synthetic_media,
                )
                if gap_candidate is None:
                    return None
                return self._build_planned_broll_placement(
                    gap_item,
                    gap_candidate,
                )

            placements = self._close_broll_placement_gaps(
                placements=placements,
                duration_sec=project_duration,
                blocked_ranges=blocked,
                template_items=planned_items,
                make_placement=_make_gap_planned,
            )
            if reject_synthetic_media and not full_cover_for_gaps:
                unresolved_slots = [
                    slot_label
                    for slot_label, slot_start, slot_end in unfilled_slots
                    if not any(
                        float(placement.get("start_sec") or 0.0)
                        < slot_end - 1e-6
                        and float(placement.get("end_sec") or 0.0)
                        > slot_start + 1e-6
                        for placement in placements
                    )
                ]
                if unresolved_slots:
                    raise _dark_broll_insufficient_failure(
                        "slots Dark sem mídia real: "
                        + ",".join(unresolved_slots[:8])
                    )
                coverage_ratio = _broll_placements_coverage_ratio(
                    placements,
                    project_duration,
                )
                if coverage_ratio < 0.99:
                    raise _dark_broll_insufficient_failure(
                        f"cobertura real Dark insuficiente: "
                        f"{coverage_ratio:.1%} < 99%"
                    )
        for slot_label, slot_start, slot_end in unfilled_slots:
            covered = any(
                float(placement.get("start_sec") or 0.0)
                < slot_end - 1e-6
                and float(placement.get("end_sec") or 0.0)
                > slot_start + 1e-6
                for placement in placements
            )
            if covered:
                continue
            report.warnings.append(f"broll_slot_unfilled:{slot_label}")
        if not placements:
            if reject_synthetic_media:
                raise _dark_broll_insufficient_failure(
                    "nenhuma mídia real disponível para o plano Dark"
                )
            report.warnings.append("broll_no_placements")
            if not defer_compile:
                self._mark_stage_skipped(job_path, "broll")
        else:
            items_path = layout.state_dir / "broll_items.json"
            write_json_atomic(items_path, placements)
            full_cover = bool(payload.get("full_cover")) or recipe_full_broll_coverage(
                recipe,
                profile,
            )
            pip_mode = str(payload.get("pip_mode") or "auto")
            apply_cmd = self._worker_command(
                "vf-broll",
                "vf-broll",
                "apply",
                "--output-dir",
                str(output_dir),
                "--items",
                str(items_path),
                "--job-state",
                str(job_path),
                "--video",
                str(self._abs_input_path(job.source_video)),
                "--review",
                "--shared-cache-dir",
                self._broll_shared_cache_dir(),
            )
            if spec.vault_data_dir:
                apply_cmd.extend(["--vault-data-dir", spec.vault_data_dir])
            if not full_cover and not bool(spec.broll_allow_source_reuse):
                apply_cmd.append("--forbid-any-source-reuse")
            if full_cover or profile.hide_v1 or profile.broll_coverage_mode == "full_cover":
                apply_cmd.append("--full-cover")
                apply_cmd.extend(["--no-avoid-screen-recording", "--allow-duplicates"])
            if reject_synthetic_media:
                apply_cmd.append("--reject-synthetic-media")
            if pip_mode in {"none", "always"}:
                apply_cmd.extend(["--pip-mode", pip_mode])
            if self._broll_ingest_external_requested(spec):
                apply_cmd.append("--ingest-external-to-vault")
            if defer_compile:
                apply_cmd.append("--defer-compile")
            self._append_broll_catalog_args(
                spec,
                apply_cmd,
                include_offline=False,
            )
            apply_payload = self._invoke(apply_cmd)
            self._check_worker_ok("broll", apply_payload)
            report.warnings.extend(_payload_warnings(apply_payload))
            if not defer_compile:
                self._record_worker_paths(
                    job_path,
                    stage="broll",
                    payload=apply_payload,
                    output_dir=output_dir,
                    layout=layout,
                )
            report.artifacts["broll"] = {
                "placement_count": int(
                    apply_payload.get("placement_count") or len(placements)
                ),
                "approved_count": int(
                    apply_payload.get("approved_count") or len(placements)
                ),
                "manifest_path": str(apply_payload.get("manifest_path") or ""),
                "kdenlive_path": str(apply_payload.get("kdenlive_path") or ""),
                "planned": True,
                "defer_compile": bool(defer_compile),
            }
        if spec.narrator_pip and not defer_compile:
            self._apply_narrator_pip(
                spec=spec,
                job_path=job_path,
                output_dir=output_dir,
                layout=layout,
                inputs=inputs,
                report=report,
            )
        if not defer_compile:
            self._ensure_manifest_from_layout(
                job_path,
                layout,
                "broll",
                report,
                stage="broll",
            )

    def _probe_cached(self, path: Path) -> Any:
        try:
            resolved = path.expanduser().resolve()
            stat = resolved.stat()
        except OSError:
            return probe_media(path)
        cache_key = (str(resolved), int(stat.st_mtime_ns), int(stat.st_size))
        with self._media_probe_cache_lock:
            cached = self._media_probe_cache.get(cache_key)
            if cached is not None:
                return cached
        probe = probe_media(resolved)
        with self._media_probe_cache_lock:
            _bounded_cache_put(
                self._media_probe_cache,
                cache_key,
                probe,
                _MEDIA_PROBE_CACHE_LIMIT,
            )
        return probe

    def _broll_source_windows(
        self,
        *,
        inputs: Sequence[MediaInputSpec],
        report: StudioRunReport,
        reject_synthetic_media: bool = False,
        job: JobState | None = None,
    ) -> list[tuple[float, float]]:
        """Probe ``b_roll_source`` inputs and return usable edited windows."""
        if reject_synthetic_media:
            return []
        windows: list[tuple[float, float]] = []
        v1_paths: set[str] = set()
        if job is not None:
            job_base = Path(job.project_dir).expanduser() if job.project_dir else Path.cwd()
            for raw in (job.source_video, job.base_video):
                text = str(raw or "").strip()
                if not text:
                    continue
                candidate = Path(text).expanduser()
                if not candidate.is_absolute():
                    candidate = job_base / candidate
                try:
                    v1_paths.add(str(candidate.resolve()))
                except OSError:
                    v1_paths.add(str(candidate))
            for source_item in job.inputs or ():
                if str(getattr(source_item, "role", "") or "") == "a_roll":
                    text = str(getattr(source_item, "path", "") or "").strip()
                    if not text:
                        continue
                    candidate = Path(text).expanduser()
                    if not candidate.is_absolute():
                        candidate = job_base / candidate
                    try:
                        v1_paths.add(str(candidate.resolve()))
                    except OSError:
                        v1_paths.add(str(candidate))
        for item in inputs:
            if item.role != "b_roll_source":
                continue
            path = self._abs_input_path(item.path)
            label = str(item.label or path.stem or "b_roll_source")
            if reject_synthetic_media:
                try:
                    resolved_path = str(path.expanduser().resolve())
                except OSError:
                    resolved_path = str(path)
                if _is_synthetic_broll_path(path):
                    warning = f"broll_source_synthetic_blocked:{label}"
                    if warning not in report.warnings:
                        report.warnings.append(warning)
                    continue
                if job is not None and bool(job.hide_v1) and resolved_path in v1_paths:
                    warning = f"broll_source_hidden_v1_blocked:{label}"
                    if warning not in report.warnings:
                        report.warnings.append(warning)
                    continue
            if not path.is_file():
                report.warnings.append(f"broll_source_missing:{label}")
                continue
            try:
                probe = self._probe_cached(path)
            except (CoreMediaError, OSError) as exc:
                report.warnings.append(
                    f"broll_source_probe_failed:{label}:{type(exc).__name__}"
                )
                continue
            duration = max(0.0, float(probe.duration_sec or 0.0))
            if not probe.has_video or duration <= 0.0:
                report.warnings.append(
                    f"broll_source_without_video:{label}"
                )
                continue
            start = max(0.0, float(item.start_sec or 0.0))
            start = min(start, max(0.0, duration - 0.001))
            end = (
                float(item.end_sec)
                if item.end_sec is not None
                else duration
            )
            end = min(end, duration)
            if end <= start:
                report.warnings.append(
                    f"broll_source_invalid_window:{label}"
                )
                continue
            windows.append((start, end))
        return windows

    @staticmethod
    def _broll_pip_face_box(
        spec: StudioRunSpec,
        profile: ChannelProfile,
    ) -> list[float] | None:
        raw = spec.narrator_pip_face_box
        if isinstance(raw, list):
            try:
                values = [float(value) for value in raw]
            except (TypeError, ValueError):
                values = []
            if len(values) == 4:
                return values
        elif isinstance(raw, Mapping):
            try:
                if all(key in raw for key in ("cx", "cy", "bw", "bh")):
                    return [
                        float(raw["cx"]),
                        float(raw["cy"]),
                        float(raw["bw"]),
                        float(raw["bh"]),
                    ]
                if all(key in raw for key in ("x", "y", "w", "h")):
                    x = float(raw["x"])
                    y = float(raw["y"])
                    w = float(raw["w"])
                    h = float(raw["h"])
                elif all(
                    key in raw for key in ("left", "top", "width", "height")
                ):
                    x = float(raw["left"])
                    y = float(raw["top"])
                    w = float(raw["width"])
                    h = float(raw["height"])
                else:
                    x = y = w = h = -1.0
                if max(abs(x), abs(y), abs(w), abs(h)) > 1.0:
                    return [x, y, w, h]
                if w >= 0.0 and h >= 0.0:
                    return [x + w / 2.0, y + h / 2.0, w, h]
            except (TypeError, ValueError):
                pass
        hint = profile.speaker_x_hint
        if hint is not None:
            try:
                cx = float(hint)
            except (TypeError, ValueError):
                cx = -1.0
            if 0.0 <= cx <= 1.0:
                return [cx, 0.35, 0.22, 0.30]
        return None

    def _prepare_broll_slot_metadata(
        self,
        *,
        spec: StudioRunSpec,
        inputs: Sequence[MediaInputSpec],
        items: list[dict[str, Any]],
        profile: ChannelProfile,
        report: StudioRunReport,
        reject_synthetic_media: bool = False,
        job: JobState | None = None,
    ) -> list[dict[str, Any]]:
        """Apply distinct b_roll_source offsets and narrator PiP metadata."""
        prepared = [dict(item) for item in items]
        windows = self._broll_source_windows(
            inputs=inputs,
            report=report,
            reject_synthetic_media=reject_synthetic_media,
            job=job,
        )
        source_indexes = [
            index
            for index, item in enumerate(prepared)
            if str(item.get("source") or "").strip() == "b_roll_source"
        ]
        if windows and source_indexes:
            assigned: dict[int, list[int]] = {}
            for sequence, item_index in enumerate(source_indexes):
                source_slot = sequence % len(windows)
                assigned.setdefault(source_slot, []).append(item_index)
            for source_slot, indexes in assigned.items():
                effective_start, effective_end = windows[source_slot]
                usable_span = max(0.0, effective_end - effective_start)
                count_for_source = len(indexes)
                for local_index, item_index in enumerate(indexes):
                    item = prepared[item_index]
                    try:
                        slot_start = float(item.get("start_sec") or 0.0)
                        slot_end = float(item.get("end_sec") or 0.0)
                    except (TypeError, ValueError):
                        slot_start, slot_end = 0.0, 0.0
                    slot_duration = max(0.0, slot_end - slot_start)
                    step = max(
                        slot_duration,
                        usable_span / max(1, count_for_source),
                    )
                    max_source_in = max(
                        effective_start,
                        effective_end - slot_duration,
                    )
                    if usable_span <= 1e-9:
                        source_in = effective_start
                    else:
                        offset = (local_index * step) % usable_span
                        source_in = effective_start + offset
                        source_in = min(
                            max(effective_start, source_in),
                            max_source_in,
                        )
                    item["source_in_sec"] = round(max(0.0, source_in), 6)
        pip_source = self._pip_source_path(spec, inputs)
        pip_source_text = str(pip_source.resolve()) if pip_source is not None else ""
        pip_face_box = self._broll_pip_face_box(spec, profile)
        for item in prepared:
            if item.get("pip_narrator") is not True:
                continue
            if pip_source_text:
                item["pip_source_path"] = pip_source_text
            if pip_face_box is not None:
                item["pip_face_box"] = list(pip_face_box)
        return prepared

    def _close_broll_placement_gaps(
        self,
        *,
        placements: Sequence[Mapping[str, Any]],
        duration_sec: float,
        blocked_ranges: Sequence[tuple[float, float]],
        template_items: Sequence[Mapping[str, Any]],
        make_placement: Any,
    ) -> list[dict[str, Any]]:
        if not placements or not template_items:
            return [dict(item) for item in placements]
        windows = _broll_gap_fill_windows(
            placements,
            duration_sec,
            blocked_ranges=blocked_ranges,
        )
        if not windows:
            return [dict(item) for item in placements]
        result = [dict(item) for item in placements]
        for index, (start_sec, end_sec) in enumerate(windows):
            template = min(
                template_items,
                key=lambda item: abs(
                    float(item.get("start_sec") or 0.0) - start_sec
                ),
            )
            item = dict(template)
            slot_id = f"gap_fill_{len(result) + 1:03d}_{index:02d}"
            item["slot_id"] = slot_id
            item["asset_id"] = slot_id
            item["start_sec"] = round(start_sec, 6)
            item["end_sec"] = round(end_sec, 6)
            if "vault_asset_id" in item:
                item["vault_asset_id"] = None
            if "candidate_id" in item:
                item["candidate_id"] = ""
            if "use_vault_broll" in item:
                item["use_vault_broll"] = False
            placement = make_placement(item, start_sec, end_sec, index)
            if placement is not None:
                result.append(dict(placement))
        return sorted(
            result,
            key=lambda item: (
                float(item.get("start_sec") or 0.0),
                float(item.get("end_sec") or 0.0),
            ),
        )

    def _job_screen_blocked_ranges(
        self,
        job: JobState,
        job_path: Path,
    ) -> list[tuple[float, float]]:
        raw = str(getattr(job, "scene_map_path", "") or "").strip()
        if not raw:
            return []
        resolved = self._resolve_job_file(job_path, raw)
        if resolved is None or not resolved.is_file():
            return []
        try:
            payload = json.loads(resolved.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError, json.JSONDecodeError):
            return []
        segments = payload.get("segments") if isinstance(payload, dict) else None
        if not isinstance(segments, list):
            return []
        ranges: list[tuple[float, float]] = []
        for segment in segments:
            if not isinstance(segment, Mapping):
                continue
            if segment.get("is_screen_recording") is not True:
                continue
            try:
                start = float(segment.get("start_sec"))
                end = float(segment.get("end_sec"))
            except (TypeError, ValueError):
                continue
            if end > start:
                ranges.append((start, end))
        return ranges

    def _search_planned_broll(
        self,
        *,
        spec: StudioRunSpec,
        item: Mapping[str, Any],
        job_path: Path,
        job: JobState,
        output_dir: Path,
        profile: ChannelProfile,
        report: StudioRunReport,
        pool_dir: str,
        orientation: str,
        selection: _BrollCandidateSelection | None = None,
        allow_reuse: bool = False,
        search_limit: int | None = None,
        reject_synthetic_media: bool = False,
    ) -> dict[str, Any] | None:
        _ = job
        state = selection or _BrollCandidateSelection()
        slot_label = str(item.get("slot_id") or "")
        query = str(item.get("query") or "").strip() or "b-roll"
        tags = [
            str(tag)
            for tag in (item.get("required_tags") or [])
            if str(tag).strip()
        ]
        vault_id = int(item.get("vault_asset_id") or 0)
        if (
            vault_id > 0
            and spec.vault_data_dir
            and not _vault_asset_is_active(
                spec.vault_data_dir,
                vault_id,
            )
        ):
            vault_id = 0
            item = dict(item)
            item["vault_asset_id"] = None
            item["use_vault_broll"] = False
        allow_fallback = bool(
            spec.allow_external_fallback
        ) and not bool(getattr(spec, "offline", False))
        source_mode = "vault_first" if allow_fallback else "vault_only"
        requested_kind = str(item.get("kind") or "any").strip().lower()
        if requested_kind not in {"video", "image"}:
            requested_kind = "any"
        effective_search_limit = max(
            1,
            int(
                search_limit
                if search_limit is not None
                else spec.broll_limit
            ),
        )

        def _run_search(
            query_text: str,
            *,
            kind_value: str | None = None,
            exclude_ids: Sequence[str] = (),
            include_vault_id: bool = True,
        ) -> list[Mapping[str, Any]]:
            effective_kind = kind_value or requested_kind
            if effective_kind not in {"video", "image", "any"}:
                effective_kind = "any"
            command = self._worker_command(
                "vf-broll",
                "vf-broll",
                "search",
                "--query",
                query_text,
                "--output-dir",
                str(output_dir),
                "--kind",
                effective_kind,
                "--orientation",
                orientation,
                "--limit",
                str(effective_search_limit),
                "--source-mode",
                source_mode,
                "--shared-cache-dir",
                self._broll_shared_cache_dir(),
                "--job-state",
                str(job_path),
            )
            if include_vault_id and vault_id > 0:
                command.extend(["--asset-id", str(vault_id)])
            for tag in tags:
                command.extend(["--required-tag", tag])
            for excluded_id in list(dict.fromkeys(exclude_ids))[:32]:
                command.extend(["--exclude-candidate-id", excluded_id])
            if pool_dir:
                command.extend(["--local-media-dir", pool_dir])
            if profile.local_broll_dir:
                command.extend(["--approved-dir", profile.local_broll_dir])
            if spec.vault_data_dir and (
                not reject_synthetic_media
                or _vault_has_real_broll_assets(spec.vault_data_dir)
            ):
                command.extend(["--vault-data-dir", spec.vault_data_dir])
            if reject_synthetic_media:
                command.append("--reject-synthetic-media")
            command.append(
                "--allow-external-fallback"
                if allow_fallback
                else "--no-external-fallback"
            )
            self._append_broll_catalog_args(spec, command)
            try:
                payload = self._invoke(command)
            except _cli_bridge.WorkerBridgeError as exc:
                report.warnings.append(
                    f"broll_search_failed:{slot_label}:{exc.code}"
                )
                return []
            if payload.get("ok") is False:
                code = str(payload.get("error_code") or "broll_search_failed")
                report.warnings.append(
                    f"broll_search_failed:{slot_label}:{code}"
                )
                return []
            report.warnings.extend(_payload_warnings(payload))
            candidates = payload.get("candidates")
            if not isinstance(candidates, list):
                return []
            valid = [
                candidate
                for candidate in candidates
                if isinstance(candidate, Mapping)
                and (
                    str(candidate.get("local_path") or "")
                    or str(candidate.get("candidate_id") or "")
                )
                and not (
                    reject_synthetic_media
                    and _is_synthetic_broll_payload(candidate)
                )
            ]
            if reject_synthetic_media and len(valid) < len(candidates):
                warning = f"broll_synthetic_media_blocked:{slot_label}"
                if warning not in report.warnings:
                    report.warnings.append(warning)
            state.remember(
                valid,
                default_kind=(
                    effective_kind
                    if effective_kind in {"video", "image"}
                    else "any"
                ),
            )
            return valid

        def _choose_unique(
            candidates: Sequence[Mapping[str, Any]],
            expected_kind: str,
        ) -> dict[str, Any] | None:
            if not candidates:
                return None
            selected = state.choose(candidates, expected_kind=expected_kind)
            if selected is not None:
                return selected
            if expected_kind in {"video", "image"}:
                selected = state.choose(candidates, expected_kind="any")
                if selected is not None:
                    return selected
            selected = state.choose_from_pool(expected_kind=expected_kind)
            if selected is not None:
                return selected
            if expected_kind in {"video", "image"}:
                selected = state.choose_from_pool(expected_kind="any")
            return selected

        valid_candidates = _run_search(query)
        if vault_id > 0 and valid_candidates:
            matches = [
                candidate
                for candidate in valid_candidates
                if self._candidate_asset_id(candidate) == vault_id
            ]
            if matches:
                selected = _choose_unique(matches, requested_kind)
                if selected is not None:
                    return selected
        else:
            selected = _choose_unique(valid_candidates, requested_kind)
            if selected is not None:
                return selected
        if valid_candidates and vault_id <= 0:
            selected = _choose_unique(valid_candidates, requested_kind)
            if selected is not None:
                return selected

        if vault_id > 0:
            broad_candidates = _run_search(
                query,
                kind_value=requested_kind,
                exclude_ids=state.excluded_candidate_ids(),
                include_vault_id=False,
            )
            selected = _choose_unique(broad_candidates, requested_kind)
            if selected is not None:
                return selected

        complement_kind = (
            "image"
            if requested_kind == "video"
            else "video"
            if requested_kind == "image"
            else None
        )
        attempts: list[tuple[str, str]] = [
            (fallback_query, requested_kind)
            for fallback_query in _broll_query_fallbacks(query)
        ]
        if complement_kind is not None:
            attempts.append((query, complement_kind))
            attempts.extend(
                (fallback_query, complement_kind)
                for fallback_query in _broll_query_fallbacks(query)[:2]
            )
        seen_attempts: set[tuple[str, str]] = set()
        for attempt_query, attempt_kind in attempts:
            attempt_key = (attempt_query.casefold(), attempt_kind)
            if attempt_key in seen_attempts:
                continue
            seen_attempts.add(attempt_key)
            candidates = _run_search(
                attempt_query,
                kind_value=attempt_kind,
                exclude_ids=state.excluded_candidate_ids(),
                include_vault_id=False,
            )
            selected = _choose_unique(candidates, attempt_kind)
            if selected is not None:
                return selected
        if allow_reuse:
            pool_choice = state.choose_from_pool_allow_reuse(
                expected_kind=requested_kind
            )
            if pool_choice is None and complement_kind is not None:
                pool_choice = state.choose_from_pool_allow_reuse(
                    expected_kind=complement_kind
                )
            if pool_choice is None:
                pool_choice = state.choose_from_pool_allow_reuse(
                    expected_kind="any"
                )
            if pool_choice is not None:
                warning = f"broll_pool_reuse_fallback:{slot_label}"
                if warning not in report.warnings:
                    report.warnings.append(warning)
                return pool_choice
        return None

    @staticmethod
    def _build_planned_broll_placement(
        item: Mapping[str, Any],
        candidate: Mapping[str, Any],
    ) -> dict[str, Any] | None:
        candidate_id = str(candidate.get("candidate_id") or "")
        local_path = str(candidate.get("local_path") or "")
        if not candidate_id and not local_path:
            return None
        slot_id = str(item.get("slot_id") or "")
        asset_id = str(
            item.get("asset_id") or _slug_asset_id(slot_id, "broll")
        )
        vault_id = int(candidate.get("asset_id") or 0)
        if vault_id <= 0:
            vault_id = int(item.get("vault_asset_id") or 0)
        kind = str(candidate.get("kind") or "video")
        if kind not in {"video", "image"}:
            kind = "video"
        placement: dict[str, Any] = {
            "asset_id": asset_id,
            "candidate_id": candidate_id,
            "local_path": local_path,
            "kind": kind,
            "start_sec": float(item.get("start_sec") or 0.0),
            "end_sec": float(item.get("end_sec") or 0.0),
            "motion": str(item.get("motion") or "zoom_in"),
            "pip_narrator": bool(item.get("pip_narrator", False)),
            "pip_corner": str(item.get("pip_corner") or "bottom_right"),
            "source_in_sec": round(
                max(0.0, float(item.get("source_in_sec") or 0.0)),
                6,
            ),
            "vault_asset_id": vault_id,
            "use_vault_broll": bool(vault_id > 0),
            "query": str(item.get("query") or ""),
            "title": str(candidate.get("title") or ""),
            "provider": str(candidate.get("provider") or "local"),
            "creator": str(candidate.get("creator") or ""),
            "license": str(candidate.get("license") or "local_curated"),
            "license_version": str(candidate.get("license_version") or ""),
        }
        source_url = _valid_source_url(candidate.get("source_url"))
        if source_url:
            placement["source_url"] = source_url
        if item.get("pip_source_path"):
            placement["pip_source_path"] = str(item.get("pip_source_path"))
        raw_face_box = item.get("pip_face_box")
        if isinstance(raw_face_box, list):
            try:
                placement["pip_face_box"] = [
                    float(value) for value in raw_face_box
                ]
            except (TypeError, ValueError):
                pass
        raw_tags = candidate.get("tags")
        if isinstance(raw_tags, list):
            placement["tags"] = [str(tag) for tag in raw_tags]
        raw_peak = candidate.get("peak_frame_ms")
        if isinstance(raw_peak, (int, float)) and not isinstance(raw_peak, bool):
            placement["peak_frame_ms"] = max(0, int(raw_peak))
        if isinstance(candidate.get("has_alpha"), bool):
            placement["has_alpha"] = bool(candidate["has_alpha"])
        return placement

    def _build_broll_placement(
        self,
        *,
        slot: Mapping[str, Any],
        candidate: Mapping[str, Any],
        query: str,
        kind: str,
    ) -> dict[str, Any] | None:
        candidate_id = str(candidate.get("candidate_id") or "")
        local_path = str(candidate.get("local_path") or "")
        if not candidate_id and not local_path:
            return None
        start_sec = float(slot.get("start_sec") or 0.0)
        end_sec = float(slot.get("end_sec") or 0.0)
        if end_sec <= start_sec:
            return None
        placement: dict[str, Any] = {
            "candidate_id": candidate_id,
            "local_path": local_path,
            "kind": kind if kind in {"video", "image"} else str(candidate.get("kind") or "video"),
            "start_sec": start_sec,
            "end_sec": end_sec,
            "motion": str(slot.get("suggested_motion") or "zoom_in"),
            "anchor_word": str(slot.get("anchor_word") or ""),
            "covered_text": str(slot.get("covered_text") or ""),
            "query": query,
            "provider": str(candidate.get("provider") or "local"),
            "title": str(candidate.get("title") or ""),
            "creator": str(candidate.get("creator") or ""),
            "license": str(candidate.get("license") or "local_curated"),
            "license_version": str(candidate.get("license_version") or ""),
        }
        source_url = _valid_source_url(candidate.get("source_url"))
        if source_url:
            placement["source_url"] = source_url
        raw_asset_id = candidate.get("asset_id")
        if isinstance(raw_asset_id, int) and raw_asset_id > 0:
            placement["vault_asset_id"] = raw_asset_id
        if candidate_id.startswith("vault-"):
            placement["use_vault_broll"] = True
        return placement

    def _broll_pool_dir(
        self,
        spec: StudioRunSpec,
        inputs: Sequence[MediaInputSpec],
        *,
        reject_synthetic_media: bool = False,
        job: JobState | None = None,
    ) -> str:
        if reject_synthetic_media:
            return ""
        raw_paths: list[Path] = []
        explicit_source = spec.b_roll_source or spec.broll_source
        if explicit_source:
            raw_paths.append(self._abs_input_path(explicit_source))
        for item in inputs:
            if item.role == "b_roll_source":
                raw_paths.append(self._abs_input_path(item.path))
        v1_paths: set[str] = set()
        if reject_synthetic_media and job is not None:
            job_base = (
                Path(job.project_dir).expanduser()
                if job.project_dir
                else Path.cwd()
            )
            for raw in (job.source_video, job.base_video):
                text = str(raw or "").strip()
                if not text:
                    continue
                candidate = Path(text).expanduser()
                if not candidate.is_absolute():
                    candidate = job_base / candidate
                try:
                    v1_paths.add(str(candidate.resolve()))
                except OSError:
                    v1_paths.add(str(candidate))
        for path in raw_paths:
            if reject_synthetic_media:
                if _is_synthetic_broll_path(path):
                    continue
                try:
                    resolved_path = str(path.expanduser().resolve())
                except OSError:
                    resolved_path = str(path)
                if (
                    job is not None
                    and bool(job.hide_v1)
                    and resolved_path in v1_paths
                ):
                    continue
            if path.is_dir():
                return str(path)
            if path.parent.is_dir():
                return str(path.parent)
        return ""

    def _apply_narrator_pip(
        self,
        *,
        spec: StudioRunSpec,
        job_path: Path,
        output_dir: Path,
        layout: Any,
        inputs: Sequence[MediaInputSpec],
        report: StudioRunReport,
    ) -> None:
        job = read_json_model(job_path, JobState)
        base = self._load_base_timeline(job, job_path)
        base_profile = self._base_profile_for_job(job, job_path, spec.aspect_preset)
        source_path = self._pip_source_path(spec, inputs)
        if source_path is None:
            report.warnings.append("narrator_pip_source_missing")
            return
        duration = self._job_duration(job, job_path, base)
        start_sec = max(0.0, float(spec.narrator_pip_start_sec))
        end_sec = (
            float(spec.narrator_pip_end_sec)
            if spec.narrator_pip_end_sec is not None
            else duration
        )
        if end_sec <= start_sec:
            report.warnings.append("narrator_pip_invalid_window")
            return
        face_box = spec.narrator_pip_face_box
        if face_box is None and source_path.suffix.lower() in _VIDEO_EXTENSIONS:
            anchor = detect_face_anchor(
                source_path,
                start_sec=start_sec,
                end_sec=end_sec,
            )
            face_box = [
                anchor.cx_norm,
                anchor.cy_norm,
                anchor.box_w_norm,
                anchor.box_h_norm,
            ]
        try:
            entry = build_narrator_pip_entry(
                source_path=source_path,
                start_sec=start_sec,
                end_sec=end_sec,
                face_box=face_box,
                corner=spec.narrator_pip_corner,
                profile=base_profile,
            )
        except ValueError as exc:
            report.warnings.append(f"narrator_pip_skipped:{exc}")
            return
        manifest_path = self._manifest_path_for_job(
            job,
            job_path,
            output_dir,
            layout,
            "broll",
        )
        manifest = self._load_manifest(manifest_path)
        if manifest is None:
            manifest = StageManifest(
                stage="broll",
                base_video=job.base_video or job.source_video,
                assets=[],
                created_at_utc=_utc_now(),
            )
        assets = [
            asset for asset in manifest.assets if asset.asset_id != entry.asset_id
        ]
        assets.append(entry)
        manifest = manifest.model_copy(update={"assets": assets})
        write_json_atomic(manifest_path, manifest)
        manifests = dict(job.manifests)
        manifests["broll"] = str(manifest_path.resolve())
        job = job.model_copy(update={"manifests": manifests})
        write_json_atomic(job_path, job)
        report.artifacts["narrator_pip"] = {
            "enabled": True,
            "source": str(source_path),
            "start_sec": start_sec,
            "end_sec": end_sec,
            "corner": spec.narrator_pip_corner,
            "manifest_path": str(manifest_path.resolve()),
        }

    def _pip_source_path(
        self,
        spec: StudioRunSpec,
        inputs: Sequence[MediaInputSpec],
    ) -> Path | None:
        if spec.narrator_pip_source:
            candidate = self._abs_input_path(spec.narrator_pip_source)
            return candidate if candidate.is_file() else candidate
        for role in ("audio_narrator", "a_roll", "screen", "b_roll_source"):
            for item in inputs:
                if item.role != role:
                    continue
                path = self._abs_input_path(item.path)
                if path.suffix.lower() in _VIDEO_EXTENSIONS:
                    return path
        for item in inputs:
            path = self._abs_input_path(item.path)
            if path.suffix.lower() in _VIDEO_EXTENSIONS:
                return path
        return None

    # ------------------------------------------------------------------
    # Stage: mograph
    # ------------------------------------------------------------------
    def _run_mograph_stage(
        self,
        *,
        spec: StudioRunSpec,
        job_path: Path,
        job: JobState,
        output_dir: Path,
        layout: Any,
        profile: ChannelProfile,
        report: StudioRunReport,
    ) -> None:
        plan = self._active_plan(spec, layout, "mograph")
        if plan is not None:
            recipe = self._load_recipe_for_spec(spec, stage="mograph")
            self._run_planned_mograph_stage(
                spec=spec,
                job_path=job_path,
                job=job,
                output_dir=output_dir,
                layout=layout,
                profile=profile,
                report=report,
                plan=plan,
                recipe=recipe,
            )
            return
        items: list[dict[str, Any]] = [
            dict(item) for item in spec.motion_items
        ] + [dict(item) for item in spec.graphics]
        if (
            (spec.auto_graphic or spec.mode in {"short_standalone", "short_from_long"})
            and profile.motion_graphics_enabled
            and not any(item.get("kind") == "graphic" for item in items)
        ):
            graphic_item = self._render_auto_graphic(
                spec=spec,
                job_path=job_path,
                job=job,
                output_dir=output_dir,
                layout=layout,
                profile=profile,
                report=report,
            )
            if graphic_item is not None:
                items.append(graphic_item)
        if profile.camera_fx_enabled:
            camera_cmd = self._worker_command(
                "vf-mograph",
                "vf-mograph",
                "suggest-camera-fx",
                "--job-state",
                str(job_path),
                "--max-effects",
                str(max(0, int(spec.max_motion_fx))),
            )
            camera_payload = self._invoke(camera_cmd)
            self._check_worker_ok("mograph", camera_payload)
            report.warnings.extend(_payload_warnings(camera_payload))
            suggestions = camera_payload.get("suggestions")
            if isinstance(suggestions, list):
                for suggestion in suggestions:
                    if not isinstance(suggestion, Mapping):
                        continue
                    start_sec = float(suggestion.get("start_sec") or 0.0)
                    end_sec = float(suggestion.get("end_sec") or 0.0)
                    if end_sec <= start_sec:
                        continue
                    items.append(
                        {
                            "kind": "camera_fx",
                            "effect": str(suggestion.get("effect") or "zoom_in"),
                            "start_sec": start_sec,
                            "end_sec": end_sec,
                        }
                    )
        else:
            report.warnings.append("mograph_camera_fx_disabled_by_profile")
        if not profile.motion_graphics_enabled and not profile.camera_fx_enabled:
            report.warnings.append("mograph_disabled_by_profile")
        if not items:
            report.warnings.append("mograph_no_items")
            return
        items_path = layout.state_dir / "motion_items.json"
        write_json_atomic(items_path, items)
        apply_cmd = self._worker_command(
            "vf-mograph",
            "vf-mograph",
            "apply",
            "--output-dir",
            str(output_dir),
            "--job-state",
            str(job_path),
            "--video",
            str(self._abs_input_path(job.source_video)),
            "--items",
            str(items_path),
            "--review",
            "--fallback-matte-error",
        )
        payload = self._invoke(apply_cmd)
        self._check_worker_ok("mograph", payload)
        self._bump_mograph_cache_payload(payload)
        report.warnings.extend(_payload_warnings(payload))
        status = str(payload.get("status") or "")
        if status == "failed":
            raise StageFailure(
                "mograph",
                str(payload.get("error_code") or "motion_apply_failed"),
                str(payload.get("error") or "motion apply failed"),
            )
        self._record_worker_paths(
            job_path,
            stage="mograph",
            payload=payload,
            output_dir=output_dir,
            layout=layout,
        )
        report.artifacts["mograph"] = {
            "placement_count": int(payload.get("placement_count") or len(items)),
            "status": status or "completed",
            "manifest_path": str(payload.get("manifest_path") or ""),
            "kdenlive_path": str(payload.get("kdenlive_path") or ""),
        }
        self._ensure_manifest_from_layout(
            job_path,
            layout,
            "motion",
            report,
            stage="mograph",
        )

    def _run_planned_mograph_stage(
        self,
        *,
        spec: StudioRunSpec,
        job_path: Path,
        job: JobState,
        output_dir: Path,
        layout: Any,
        profile: ChannelProfile,
        report: StudioRunReport,
        plan: EditPlan,
        recipe: RecipeSpec,
        defer_compile: bool = False,
    ) -> None:
        if not recipe.mograph_enabled and not recipe.camera_fx_enabled:
            if not defer_compile:
                self._mark_stage_skipped(job_path, "mograph")
            report.warnings.append("mograph_disabled_by_recipe")
            return
        payload = to_mograph_payload(plan, recipe=recipe, profile=profile)
        allow_broll_overlap = recipe_full_broll_coverage(recipe, profile)
        raw_items = payload.get("items")
        planned_items = (
            [item for item in raw_items if isinstance(item, Mapping)]
            if isinstance(raw_items, list)
            else []
        )
        ordered_entries: list[tuple[str, dict[str, Any]]] = []
        graphics_items: list[dict[str, Any]] = []
        for raw_item in planned_items:
            item = dict(raw_item)
            kind = str(item.get("kind") or "graphic")
            if kind == "camera_fx":
                if not recipe.camera_fx_enabled:
                    continue
                ordered_entries.append(("camera_fx", item))
                continue
            if not recipe.mograph_enabled:
                continue
            ordered_entries.append(("graphic", item))
            graphics_items.append(item)

        rendered_graphics: list[
            tuple[str, int, list[str]]
        ] = []

        def _render_graphic_task(
            indexed_item: tuple[int, dict[str, Any]],
        ) -> tuple[str, int, list[str]]:
            _graphic_index, graphic_item = indexed_item
            local_report = StudioRunReport(ok=True)
            rendered_path, peak_frame_ms = self._render_planned_mograph(
                item=graphic_item,
                plan=plan,
                job_path=job_path,
                output_dir=output_dir,
                layout=layout,
                profile=profile,
                report=local_report,
            )
            return rendered_path, peak_frame_ms, list(local_report.warnings)

        if graphics_items:
            rendered_graphics = run_parallel_ordered(
                list(enumerate(graphics_items)),
                _render_graphic_task,
            )

        worker_items: list[dict[str, Any]] = []
        graphic_cursor = 0
        for kind, item in ordered_entries:
            if kind == "camera_fx":
                worker_items.append(
                    {
                        "kind": "camera_fx",
                        "asset_id": str(item.get("asset_id") or "camera_fx"),
                        "start_sec": float(item.get("start_sec") or 0.0),
                        "end_sec": float(item.get("end_sec") or 0.0),
                        "effect": str(item.get("effect") or "zoom_in"),
                        "approved": True,
                    }
                )
                continue
            rendered_path, peak_frame_ms, item_warnings = rendered_graphics[
                graphic_cursor
            ]
            graphic_cursor += 1
            report.warnings.extend(item_warnings)
            template = str(item.get("template") or "").strip()
            route_kind, canonical_template = resolve_mograph_template(template)
            item_start = float(item.get("start_sec") or 0.0)
            item_end = float(item.get("end_sec") or 0.0)
            overlaps_planned_broll = any(
                item_start < float(broll.end_sec) - 1e-9
                and item_end > float(broll.start_sec) + 1e-9
                for broll in plan.brolls
            )
            worker_item: dict[str, Any] = {
                "kind": "graphic",
                "asset_id": str(item.get("asset_id") or "graphic"),
                "start_sec": item_start,
                "end_sec": item_end,
                "local_path": rendered_path,
                "approved": True,
                "allow_broll_overlap": bool(
                    allow_broll_overlap or overlaps_planned_broll
                ),
                "peak_frame_ms": max(0, int(peak_frame_ms)),
            }
            dock = str(item.get("dock") or "auto")
            if dock in _MOGRAPH_DOCKS:
                worker_item["dock"] = dock
            if route_kind == "template":
                worker_item["template"] = canonical_template
                params = item.get("params")
                worker_item["params"] = (
                    dict(params) if isinstance(params, Mapping) else {}
                )
            worker_items.append(worker_item)
        if not worker_items:
            report.warnings.append("mograph_no_items")
            if not defer_compile:
                self._mark_stage_skipped(job_path, "mograph")
            return
        items_path = layout.state_dir / "motion_items.json"
        write_json_atomic(items_path, worker_items)
        apply_cmd = self._worker_command(
            "vf-mograph",
            "vf-mograph",
            "apply",
            "--output-dir",
            str(output_dir),
            "--job-state",
            str(job_path),
            "--video",
            str(self._abs_input_path(job.source_video)),
            "--items",
            str(items_path),
            "--review",
            "--fallback-matte-error",
        )
        if defer_compile:
            apply_cmd.append("--defer-compile")
        payload_apply = self._invoke(apply_cmd)
        self._check_worker_ok("mograph", payload_apply)
        self._bump_mograph_cache_payload(payload_apply)
        report.warnings.extend(_payload_warnings(payload_apply))
        status = str(payload_apply.get("status") or "")
        if status == "failed":
            raise StageFailure(
                "mograph",
                str(payload_apply.get("error_code") or "motion_apply_failed"),
                str(payload_apply.get("error") or "motion apply failed"),
            )
        if not defer_compile:
            self._record_worker_paths(
                job_path,
                stage="mograph",
                payload=payload_apply,
                output_dir=output_dir,
                layout=layout,
            )
        report.artifacts["mograph"] = {
            "placement_count": int(
                payload_apply.get("placement_count") or len(worker_items)
            ),
            "status": status or "completed",
            "manifest_path": str(payload_apply.get("manifest_path") or ""),
            "kdenlive_path": str(payload_apply.get("kdenlive_path") or ""),
            "planned": True,
            "defer_compile": bool(defer_compile),
        }
        if not defer_compile:
            self._ensure_manifest_from_layout(
                job_path,
                layout,
                "motion",
                report,
                stage="mograph",
            )

    def _bump_mograph_cache_payload(
        self,
        payload: Mapping[str, Any],
    ) -> None:
        raw_cache = payload.get("cache_hit")
        if isinstance(raw_cache, bool):
            self._bump_cache_stat("mograph", raw_cache)
            return
        items_status = payload.get("items_status")
        if not isinstance(items_status, list):
            return
        for entry in items_status:
            if not isinstance(entry, Mapping):
                continue
            cached = entry.get("cached")
            if isinstance(cached, bool):
                self._bump_cache_stat("mograph", cached)

    @staticmethod
    def _mograph_peak_frame_ms(payload: Mapping[str, Any]) -> int:
        raw = payload.get("peak_frame_ms")
        if isinstance(raw, (int, float)) and not isinstance(raw, bool):
            return max(0, int(round(float(raw))))
        timing = payload.get("timing")
        if isinstance(timing, Mapping):
            raw = timing.get("peak_frame_ms")
            if isinstance(raw, (int, float)) and not isinstance(raw, bool):
                return max(0, int(round(float(raw))))
        return 0

    def _render_planned_mograph(
        self,
        *,
        item: Mapping[str, Any],
        plan: EditPlan,
        job_path: Path,
        output_dir: Path,
        layout: Any,
        profile: ChannelProfile,
        report: StudioRunReport,
    ) -> tuple[str, int]:
        template = str(item.get("template") or "").strip()
        route_kind, canonical_template = resolve_mograph_template(template)
        if not route_kind:
            raise StageFailure(
                "mograph",
                "unknown_mograph_template",
                f"template MoGraph desconhecido: {template!r}",
            )
        params = item.get("params")
        params_dict = dict(params) if isinstance(params, Mapping) else {}
        start_sec = float(item.get("start_sec") or 0.0)
        end_sec = float(item.get("end_sec") or 0.0)
        duration = max(0.1, end_sec - start_sec)
        asset_id = _slug_asset_id(str(item.get("asset_id") or "mograph"), "mograph")
        out_path = layout.motion_dir / f"plan_{asset_id}.webm"
        params_json = json.dumps(params_dict, ensure_ascii=False)
        if route_kind == "site_3d":
            command = self._worker_command(
                "vf-mograph",
                "vf-mograph",
                "render-site3d",
                "--payload-json",
                params_json,
                "--out",
                str(out_path),
                "--aspect-preset",
                plan.aspect_preset,
                "--duration",
                str(duration),
            )
        elif route_kind == "card":
            command = self._worker_command(
                "vf-mograph",
                "vf-mograph",
                "render-card",
                "--kind",
                canonical_template,
                "--payload-json",
                params_json,
                "--out",
                str(out_path),
                "--aspect-preset",
                plan.aspect_preset,
                "--duration",
                str(duration),
            )
        else:
            command = self._worker_command(
                "vf-mograph",
                "vf-mograph",
                "render-template",
                "--template",
                canonical_template,
                "--params",
                params_json,
                "--out",
                str(out_path),
                "--aspect-preset",
                plan.aspect_preset,
                "--duration",
                str(duration),
                "--theme",
                profile.theme,
                "--dock",
                str(item.get("dock") or "auto"),
            )
        payload = self._invoke(command)
        self._check_worker_ok("mograph", payload)
        self._bump_mograph_cache_payload(payload)
        if payload.get("has_alpha") is False:
            raise StageFailure(
                "mograph",
                "motion_webm_missing_alpha",
                f"WebM sem alpha para {template or asset_id}",
            )
        raw_path = str(
            payload.get("path")
            or payload.get("output_path")
            or out_path
        )
        path = Path(raw_path).expanduser()
        if not path.is_absolute():
            path = output_dir / path
        report.warnings.extend(_payload_warnings(payload))
        _ = job_path
        return str(path), self._mograph_peak_frame_ms(payload)

    def _render_auto_graphic(
        self,
        *,
        spec: StudioRunSpec,
        job_path: Path,
        job: JobState,
        output_dir: Path,
        layout: Any,
        profile: ChannelProfile,
        report: StudioRunReport,
    ) -> dict[str, Any] | None:
        template = spec.motion_template or "lower_third"
        stem = strip_final_suffix(self._abs_input_path(job.source_video).stem or "video")
        if template == "lower_third":
            params: dict[str, Any] = {
                "name": "VideoFlow Studio",
                "role": profile.name,
                "title": "VideoFlow Studio",
                "subtitle": profile.name,
                "kicker": "Short",
                "position": "bottom_left",
            }
        elif template == "news_card":
            params = {
                "headline": stem.replace("_", " ").title(),
                "source": "VideoFlow",
            }
        elif template == "kinetic_title":
            params = {"title": stem.replace("_", " ").title()}
        else:
            params = {"text": stem.replace("_", " ").title()}
        graphic_path = layout.motion_dir / f"auto_{_slug_asset_id(template, 'graphic')}.webm"
        aspect_preset = (
            "portrait_9_16"
            if spec.mode in {"short_standalone", "short_from_long"}
            or str(getattr(job, "aspect_preset", "") or "") == "portrait_9_16"
            else spec.aspect_preset
        )
        command = self._worker_command(
            "vf-mograph",
            "vf-mograph",
            "render-template",
            "--template",
            template,
            "--params",
            json.dumps(params, ensure_ascii=False),
            "--out",
            str(graphic_path),
            "--aspect-preset",
            aspect_preset,
            "--duration",
            "3.5",
            "--theme",
            profile.theme,
        )
        try:
            payload = self._invoke(command)
        except _cli_bridge.WorkerBridgeError as exc:
            report.warnings.append(f"mograph_auto_graphic_failed:{exc.code}")
            return None
        if payload.get("ok") is False:
            code = str(payload.get("error_code") or "render_failed")
            report.warnings.append(f"mograph_auto_graphic_failed:{code}")
            return None
        self._bump_mograph_cache_payload(payload)
        if payload.get("has_alpha") is False:
            raise StageFailure(
                "mograph",
                "mograph_alpha_missing",
                f"WebM sem alpha para template {template}",
            )
        resolved = self._resolve_payload_path(
            str(payload.get("path") or payload.get("output_path") or graphic_path),
            job_path=job_path,
            output_dir=output_dir,
        )
        if (
            resolved is not None
            and payload.get("has_alpha") is not True
            and resolved.suffix.lower() == ".webm"
            and resolved.is_file()
            and not probe_webm_has_alpha(resolved)
        ):
            raise StageFailure(
                "mograph",
                "mograph_alpha_missing",
                f"WebM sem alpha real para template {template}: {resolved}",
            )
        if resolved is None:
            report.warnings.append("mograph_auto_graphic_path_missing")
            return None
        duration = self._job_duration(
            job,
            job_path,
            self._load_base_timeline(job, job_path),
        )
        start_sec = min(0.15, max(0.0, duration * 0.1))
        end_sec = min(duration - 0.05, start_sec + min(3.0, max(0.3, duration * 0.5)))
        if end_sec <= start_sec:
            report.warnings.append("mograph_auto_graphic_too_short")
            return None
        return {
            "kind": "graphic",
            "template": template,
            "params": params,
            "local_path": str(resolved),
            "start_sec": start_sec,
            "end_sec": end_sec,
            "title": str(params.get("headline") or params.get("title") or params.get("name") or ""),
            "aspect_preset": aspect_preset,
            "safe_area": safe_area_for(aspect_preset).model_dump(mode="json"),
            "enforce_reading_time": False,
        }

    # ------------------------------------------------------------------
    # Stage: audio
    # ------------------------------------------------------------------
    def _run_audio_stage(
        self,
        *,
        spec: StudioRunSpec,
        job_path: Path,
        job: JobState,
        output_dir: Path,
        layout: Any,
        profile: ChannelProfile,
        report: StudioRunReport,
    ) -> None:
        plan = self._active_plan(spec, layout, "audio")
        if plan is not None:
            recipe = self._load_recipe_for_spec(spec, stage="audio")
            self._run_planned_audio_stage(
                spec=spec,
                job_path=job_path,
                job=job,
                output_dir=output_dir,
                layout=layout,
                profile=profile,
                report=report,
                plan=plan,
                recipe=recipe,
            )
            return
        music_items: list[dict[str, Any]] = [dict(item) for item in spec.audio_music]
        sfx_items: list[dict[str, Any]] = [dict(item) for item in spec.audio_sfx]
        if (
            (profile.music_enabled or profile.sfx_enabled)
            and not music_items
            and not sfx_items
        ):
            cues_cmd = self._worker_command(
                "vf-audio",
                "vf-audio",
                "suggest-cues",
                "--job-state",
                str(job_path),
                "--max-sfx",
                str(max(0, int(spec.max_sfx))),
            )
            cues_payload = self._invoke(cues_cmd)
            self._check_worker_ok("audio", cues_payload)
            report.warnings.extend(_payload_warnings(cues_payload))
            cues = cues_payload.get("cues")
            if not isinstance(cues, list):
                cues = []
            visual_events = self._visual_events(job, job_path)
            for cue_index, raw_cue in enumerate(cues):
                if not isinstance(raw_cue, Mapping):
                    continue
                cue = dict(raw_cue)
                kind = str(cue.get("kind") or "music")
                if kind == "music" and not profile.music_enabled:
                    continue
                if kind == "sfx" and not profile.sfx_enabled:
                    continue
                queries = cue.get("suggested_queries")
                query = (
                    str(queries[0])
                    if isinstance(queries, list) and queries
                    else kind
                )
                local_dir = (
                    profile.local_music_dir if kind == "music" else profile.local_sfx_dir
                )
                audio_fallback = bool(spec.audio_allow_external_fallback)
                search_cmd = self._worker_command(
                    "vf-audio",
                    "vf-audio",
                    "search",
                    "--query",
                    query,
                    "--output-dir",
                    str(output_dir),
                    "--kind",
                    kind,
                    "--limit",
                    "2",
                    "--source-mode",
                    "vault_first" if audio_fallback else "vault_only",
                    "--shared-cache-dir",
                    self._audio_shared_cache_dir(),
                )
                if local_dir:
                    search_cmd.extend(["--local-audio-dir", local_dir])
                if spec.vault_data_dir:
                    search_cmd.extend(["--vault-data-dir", spec.vault_data_dir])
                if audio_fallback:
                    search_cmd.append("--allow-external-fallback")
                try:
                    search_payload = self._invoke(search_cmd)
                except _cli_bridge.WorkerBridgeError as exc:
                    report.warnings.append(
                        f"audio_search_failed:{cue_index}:{exc.code}"
                    )
                    continue
                if search_payload.get("ok") is False:
                    code = str(
                        search_payload.get("error_code") or "audio_search_failed"
                    )
                    report.warnings.append(
                        f"audio_search_failed:{cue_index}:{code}"
                    )
                    continue
                report.warnings.extend(_payload_warnings(search_payload))
                candidates = search_payload.get("candidates")
                if not isinstance(candidates, list) or not candidates:
                    report.warnings.append(f"audio_cue_unfilled:{cue_index}")
                    continue
                candidate = next(
                    (
                        item
                        for item in candidates
                        if isinstance(item, Mapping)
                        and (
                            str(item.get("local_path") or "")
                            or str(item.get("candidate_id") or "")
                        )
                    ),
                    None,
                )
                if candidate is None:
                    report.warnings.append(f"audio_cue_unfilled:{cue_index}")
                    continue
                candidate_payload = dict(candidate)
                if kind == "music":
                    placement = self._build_music_placement(
                        cue=cue,
                        candidate=candidate_payload,
                        index=cue_index,
                    )
                    if placement is not None:
                        music_items.append(placement)
                else:
                    placement = self._build_sfx_placement(
                        cue=cue,
                        candidate=candidate_payload,
                        index=cue_index,
                        visual_events=visual_events,
                    )
                    if placement is not None:
                        sfx_items.append(placement)
        apply_cmd = self._worker_command(
            "vf-audio",
            "vf-audio",
            "apply",
            "--output-dir",
            str(output_dir),
            "--job-state",
            str(job_path),
            "--video",
            str(self._abs_input_path(job.source_video)),
            "--normalize-dialogue",
            "--dialogue-mode",
            "auto",
            "--target-lufs",
            "-16.0",
            "--voice-polish",
            profile.voice_polish,
            "--ducking-mode",
            profile.ducking_mode,
            "--shared-cache-dir",
            self._audio_shared_cache_dir(),
            "--review",
        )
        if music_items:
            music_path = layout.state_dir / "audio_music.json"
            write_json_atomic(music_path, music_items)
            apply_cmd.extend(["--music", str(music_path)])
        if sfx_items:
            sfx_path = layout.state_dir / "audio_sfx.json"
            write_json_atomic(sfx_path, sfx_items)
            apply_cmd.extend(["--sfx", str(sfx_path)])
        if spec.vault_data_dir:
            apply_cmd.extend(["--vault-data-dir", spec.vault_data_dir])
        payload = self._invoke(apply_cmd)
        self._check_worker_ok("audio", payload)
        report.warnings.extend(_payload_warnings(payload))
        self._record_worker_paths(
            job_path,
            stage="audio",
            payload=payload,
            output_dir=output_dir,
            layout=layout,
        )
        report.artifacts["audio"] = {
            "music_count": int(payload.get("music_count") or len(music_items)),
            "sfx_count": int(payload.get("sfx_count") or len(sfx_items)),
            "dialogue_gain_db": payload.get("dialogue_gain_db"),
            "measured_lufs": payload.get("measured_lufs"),
            "true_peak_dbtp": payload.get("true_peak_dbtp"),
            "effective_lufs": payload.get("effective_lufs"),
            "target_reached": payload.get("target_reached"),
            "dialogue_mode_used": payload.get("dialogue_mode_used"),
            "manifest_path": str(payload.get("manifest_path") or ""),
            "kdenlive_path": str(payload.get("kdenlive_path") or ""),
        }
        self._ensure_manifest_from_layout(
            job_path,
            layout,
            "audio",
            report,
            stage="audio",
        )

    def _run_planned_audio_stage(
        self,
        *,
        spec: StudioRunSpec,
        job_path: Path,
        job: JobState,
        output_dir: Path,
        layout: Any,
        profile: ChannelProfile,
        report: StudioRunReport,
        plan: EditPlan,
        recipe: RecipeSpec,
    ) -> None:
        if not recipe.music_enabled and not recipe.sfx_enabled:
            self._mark_stage_skipped(job_path, "audio")
            report.warnings.append("audio_disabled_by_recipe")
            return
        payload = to_audio_payload(plan)
        source_mode = str(payload.get("source_mode") or "vault_only")
        raw_music = payload.get("music")
        raw_sfx = payload.get("sfx")
        planned_music = (
            [item for item in raw_music if isinstance(item, Mapping)]
            if isinstance(raw_music, list)
            else []
        )
        planned_sfx = (
            [item for item in raw_sfx if isinstance(item, Mapping)]
            if isinstance(raw_sfx, list)
            else []
        )
        slot_durations: dict[str, float] = {}
        for broll in plan.brolls:
            slot_durations[broll.slot_id] = float(broll.end_sec - broll.start_sec)
        for mograph in plan.mographs:
            slot_durations[mograph.slot_id] = float(
                mograph.end_sec - mograph.start_sec
            )
        for camera in plan.camera_fx:
            slot_durations[camera.slot_id] = float(
                camera.end_sec - camera.start_sec
            )
        music_items: list[dict[str, Any]] = []
        sfx_items: list[dict[str, Any]] = []
        if recipe.music_enabled:
            for raw_item in planned_music:
                item = dict(raw_item)
                slot_label = str(item.get("slot_id") or "")
                candidate = self._search_planned_audio(
                    spec=spec,
                    item=item,
                    kind="music",
                    source_mode=source_mode,
                    job_path=job_path,
                    output_dir=output_dir,
                    profile=profile,
                    report=report,
                )
                if candidate is None:
                    report.warnings.append(
                        f"audio_cue_unfilled:{slot_label}"
                    )
                    continue
                placement = self._build_planned_music_placement(
                    item,
                    candidate,
                )
                if placement is not None:
                    music_items.append(placement)
        if recipe.sfx_enabled:
            for raw_item in planned_sfx:
                item = dict(raw_item)
                slot_label = str(item.get("slot_id") or "")
                candidate = self._search_planned_audio(
                    spec=spec,
                    item=item,
                    kind="sfx",
                    source_mode=source_mode,
                    job_path=job_path,
                    output_dir=output_dir,
                    profile=profile,
                    report=report,
                )
                if candidate is None:
                    report.warnings.append(
                        f"audio_cue_unfilled:{slot_label}"
                    )
                    continue
                placement = self._build_planned_sfx_placement(
                    item,
                    candidate,
                    slot_durations=slot_durations,
                )
                if placement is not None:
                    sfx_items.append(placement)
        apply_cmd = self._worker_command(
            "vf-audio",
            "vf-audio",
            "apply",
            "--output-dir",
            str(output_dir),
            "--job-state",
            str(job_path),
            "--video",
            str(self._abs_input_path(job.source_video)),
            "--normalize-dialogue",
            "--dialogue-mode",
            "auto",
            "--target-lufs",
            "-16.0",
            "--voice-polish",
            profile.voice_polish,
            "--ducking-mode",
            profile.ducking_mode,
            "--shared-cache-dir",
            self._audio_shared_cache_dir(),
            "--review",
        )
        music_path: Path | None = None
        sfx_path: Path | None = None
        if music_items:
            music_path = layout.state_dir / "audio_music.json"
            write_json_atomic(music_path, music_items)
            apply_cmd.extend(["--music", str(music_path)])
        if sfx_items:
            sfx_path = layout.state_dir / "audio_sfx.json"
            write_json_atomic(sfx_path, sfx_items)
            apply_cmd.extend(["--sfx", str(sfx_path)])
        if spec.vault_data_dir:
            apply_cmd.extend(["--vault-data-dir", spec.vault_data_dir])
        payload_apply = self._invoke(apply_cmd)
        self._check_worker_ok("audio", payload_apply)
        report.warnings.extend(_payload_warnings(payload_apply))
        self._record_worker_paths(
            job_path,
            stage="audio",
            payload=payload_apply,
            output_dir=output_dir,
            layout=layout,
        )
        report.artifacts["audio"] = {
            "music_count": int(
                payload_apply.get("music_count") or len(music_items)
            ),
            "sfx_count": int(
                payload_apply.get("sfx_count") or len(sfx_items)
            ),
            "dialogue_gain_db": payload_apply.get("dialogue_gain_db"),
            "measured_lufs": payload_apply.get("measured_lufs"),
            "true_peak_dbtp": payload_apply.get("true_peak_dbtp"),
            "effective_lufs": payload_apply.get("effective_lufs"),
            "target_reached": payload_apply.get("target_reached"),
            "dialogue_mode_used": payload_apply.get("dialogue_mode_used"),
            "manifest_path": str(payload_apply.get("manifest_path") or ""),
            "kdenlive_path": str(payload_apply.get("kdenlive_path") or ""),
            "planned": True,
            "source_mode": source_mode,
        }
        self._ensure_manifest_from_layout(
            job_path,
            layout,
            "audio",
            report,
            stage="audio",
        )

    def _search_planned_audio(
        self,
        *,
        spec: StudioRunSpec,
        item: Mapping[str, Any],
        kind: str,
        source_mode: str,
        job_path: Path,
        output_dir: Path,
        profile: ChannelProfile,
        report: StudioRunReport,
    ) -> dict[str, Any] | None:
        _ = job_path
        slot_label = str(item.get("slot_id") or "")
        query = str(item.get("query") or "").strip() or kind
        tags = [
            str(tag)
            for tag in (item.get("required_tags") or [])
            if str(tag).strip()
        ]
        vault_id = int(item.get("vault_asset_id") or 0)
        local_dir = (
            profile.local_music_dir if kind == "music" else profile.local_sfx_dir
        )
        audio_fallback = bool(spec.audio_allow_external_fallback)
        effective_source_mode = (
            "vault_first"
            if audio_fallback
            else (source_mode or "vault_only")
        )
        command = self._worker_command(
            "vf-audio",
            "vf-audio",
            "search",
            "--query",
            query,
            "--output-dir",
            str(output_dir),
            "--kind",
            kind,
            "--limit",
            "2",
            "--source-mode",
            effective_source_mode,
            "--shared-cache-dir",
            self._audio_shared_cache_dir(),
        )
        if vault_id > 0:
            command.extend(["--asset-id", str(vault_id)])
        for tag in tags:
            command.extend(["--required-tag", tag])
        if local_dir:
            command.extend(["--local-audio-dir", local_dir])
        if spec.vault_data_dir:
            command.extend(["--vault-data-dir", spec.vault_data_dir])
        if audio_fallback:
            command.append("--allow-external-fallback")
        try:
            payload = self._invoke(command)
        except _cli_bridge.WorkerBridgeError as exc:
            report.warnings.append(
                f"audio_search_failed:{slot_label}:{exc.code}"
            )
            return None
        if payload.get("ok") is False:
            code = str(payload.get("error_code") or "audio_search_failed")
            report.warnings.append(
                f"audio_search_failed:{slot_label}:{code}"
            )
            return None
        report.warnings.extend(_payload_warnings(payload))
        candidates = payload.get("candidates")
        if not isinstance(candidates, list) or not candidates:
            return None
        valid = [
            candidate
            for candidate in candidates
            if isinstance(candidate, Mapping)
            and (
                str(candidate.get("local_path") or "")
                or str(candidate.get("candidate_id") or "")
            )
        ]
        if not valid:
            return None
        if vault_id > 0:
            matches = [
                candidate
                for candidate in valid
                if self._candidate_asset_id(candidate) == vault_id
            ]
            if matches:
                return dict(matches[0])
            mismatched = [
                candidate
                for candidate in valid
                if self._candidate_asset_id(candidate) not in {0, vault_id}
            ]
            if mismatched:
                return None
        return dict(valid[0])

    def _build_planned_music_placement(
        self,
        item: Mapping[str, Any],
        candidate: Mapping[str, Any],
    ) -> dict[str, Any] | None:
        candidate_id = str(candidate.get("candidate_id") or "")
        local_path = str(candidate.get("local_path") or "")
        if not candidate_id and not local_path:
            return None
        vault_id = int(candidate.get("asset_id") or 0)
        if vault_id <= 0:
            vault_id = int(item.get("vault_asset_id") or 0)
        placement: dict[str, Any] = {
            "asset_id": str(item.get("asset_id") or "music"),
            "candidate_id": candidate_id,
            "local_path": local_path,
            "start_sec": float(item.get("start_sec") or 0.0),
            "end_sec": float(item.get("end_sec") or 0.0),
            "loop": bool(item.get("loop", True)),
            "base_gain_db": float(item.get("base_gain_db", -18.0)),
            "duck_gain_db": float(item.get("duck_gain_db", -28.0)),
            "title": str(candidate.get("title") or ""),
            "provider": str(candidate.get("provider") or "local"),
            "creator": str(candidate.get("creator") or ""),
            "license": str(candidate.get("license") or "local_curated"),
            "license_version": str(candidate.get("license_version") or ""),
            "vault_asset_id": vault_id,
        }
        source_url = _valid_source_url(candidate.get("source_url"))
        if source_url:
            placement["source_url"] = source_url
        return placement

    def _build_planned_sfx_placement(
        self,
        item: Mapping[str, Any],
        candidate: Mapping[str, Any],
        *,
        slot_durations: Mapping[str, float],
    ) -> dict[str, Any] | None:
        candidate_id = str(candidate.get("candidate_id") or "")
        local_path = str(candidate.get("local_path") or "")
        if not candidate_id and not local_path:
            return None
        vault_id = int(candidate.get("asset_id") or 0)
        if vault_id <= 0:
            vault_id = int(item.get("vault_asset_id") or 0)
        linked_slot_id = str(item.get("linked_slot_id") or "")
        linked_asset_id = str(
            item.get("event_asset_id")
            or item.get("linked_asset_id")
            or ""
        )
        if not linked_asset_id and linked_slot_id:
            linked_asset_id = _slug_asset_id(linked_slot_id, "")
        linked_duration = float(slot_durations.get(linked_slot_id, 2.5))
        max_duration = max(0.1, min(15.0, linked_duration))
        category = str(item.get("category") or "whoosh")
        if category not in _SFX_CATEGORIES:
            category = "whoosh"
        placement: dict[str, Any] = {
            "asset_id": str(item.get("asset_id") or "sfx"),
            "candidate_id": candidate_id,
            "local_path": local_path,
            "at_sec": float(item.get("at_sec") or 0.0),
            "max_duration_sec": max_duration,
            "category": category,
            "gain_db": float(item.get("gain_db", -18.0)),
            "align_peak": True,
            "sync_to_visual": True,
            "reason": str(item.get("reason") or ""),
            "title": str(candidate.get("title") or ""),
            "provider": str(candidate.get("provider") or "local"),
            "creator": str(candidate.get("creator") or ""),
            "license": str(candidate.get("license") or "local_curated"),
            "license_version": str(candidate.get("license_version") or ""),
            "event_asset_id": linked_asset_id,
            "vault_asset_id": vault_id,
        }
        source_url = _valid_source_url(candidate.get("source_url"))
        if source_url:
            placement["source_url"] = source_url
        return placement

    def _build_music_placement(
        self,
        *,
        cue: Mapping[str, Any],
        candidate: Mapping[str, Any],
        index: int,
    ) -> dict[str, Any] | None:
        candidate_id = str(candidate.get("candidate_id") or "")
        local_path = str(candidate.get("local_path") or "")
        if not candidate_id and not local_path:
            return None
        start_sec = float(cue.get("start_sec") or 0.0)
        end_sec = float(cue.get("end_sec") or 0.0)
        placement: dict[str, Any] = {
            "asset_id": _slug_asset_id(
                candidate_id or f"music_{index:02d}",
                f"music_{index:02d}",
            ),
            "candidate_id": candidate_id,
            "local_path": local_path,
            "start_sec": start_sec,
            "end_sec": end_sec,
            "loop": True,
            "base_gain_db": -18.0,
            "duck_gain_db": -30.0,
            "title": str(candidate.get("title") or ""),
            "provider": str(candidate.get("provider") or "local"),
            "creator": str(candidate.get("creator") or ""),
            "license": str(candidate.get("license") or "local_curated"),
            "license_version": str(candidate.get("license_version") or ""),
        }
        source_url = _valid_source_url(candidate.get("source_url"))
        if source_url:
            placement["source_url"] = source_url
        raw_asset_id = candidate.get("asset_id")
        if isinstance(raw_asset_id, int) and raw_asset_id > 0:
            placement["vault_asset_id"] = raw_asset_id
        return placement

    def _build_sfx_placement(
        self,
        *,
        cue: Mapping[str, Any],
        candidate: Mapping[str, Any],
        index: int,
        visual_events: Sequence[Mapping[str, Any]],
    ) -> dict[str, Any] | None:
        candidate_id = str(candidate.get("candidate_id") or "")
        local_path = str(candidate.get("local_path") or "")
        if not candidate_id and not local_path:
            return None
        at_sec = max(0.0, float(cue.get("start_sec") or 0.0))
        cue_end = float(cue.get("end_sec") or at_sec + 2.5)
        max_duration = min(15.0, max(0.1, cue_end - at_sec or 2.5))
        matched = self._match_visual_event(at_sec, visual_events)
        placement: dict[str, Any] = {
            "asset_id": _slug_asset_id(
                candidate_id or f"sfx_{index:02d}",
                f"sfx_{index:02d}",
            ),
            "candidate_id": candidate_id,
            "local_path": local_path,
            "at_sec": at_sec,
            "max_duration_sec": max_duration,
            "category": str(cue.get("category") or "whoosh"),
            "gain_db": float(cue.get("gain_db") or -18.0),
            "align_peak": True,
            "sync_to_visual": True,
            "reason": str(cue.get("reason") or ""),
            "title": str(candidate.get("title") or ""),
            "provider": str(candidate.get("provider") or "local"),
            "creator": str(candidate.get("creator") or ""),
            "license": str(candidate.get("license") or "local_curated"),
            "license_version": str(candidate.get("license_version") or ""),
        }
        if matched is not None:
            placement["event_asset_id"] = str(matched.get("asset_id") or "")
            placement["peak_frame_ms"] = int(matched.get("peak_frame_ms") or 0)
        source_url = _valid_source_url(candidate.get("source_url"))
        if source_url:
            placement["source_url"] = source_url
        raw_asset_id = candidate.get("asset_id")
        if isinstance(raw_asset_id, int) and raw_asset_id > 0:
            placement["vault_asset_id"] = raw_asset_id
        return placement

    def _visual_events(
        self,
        job: JobState,
        job_path: Path,
    ) -> list[dict[str, Any]]:
        events: list[dict[str, Any]] = []
        for stage in ("motion", "broll"):
            manifest = self._manifest_for_job(job, job_path, stage)
            if manifest is None:
                continue
            meta = manifest.meta if isinstance(manifest.meta, dict) else {}
            timing_maps: list[Mapping[str, Any]] = []
            for key in ("asset_timings", "timings", "asset_timing"):
                mapping = meta.get(key)
                if isinstance(mapping, Mapping):
                    timing_maps.append(mapping)
            for asset in manifest.assets:
                if not asset.approved or asset.kind not in {"video", "image", "card"}:
                    continue
                peak_ms: int | None = None
                asset_meta = asset.meta if isinstance(asset.meta, dict) else {}
                for candidate_meta in (asset_meta,):
                    timing = candidate_meta.get("timing")
                    if isinstance(timing, Mapping):
                        raw = timing.get("peak_frame_ms")
                        if isinstance(raw, (int, float)) and not isinstance(raw, bool):
                            peak_ms = int(raw)
                    raw = candidate_meta.get("peak_frame_ms")
                    if (
                        peak_ms is None
                        and isinstance(raw, (int, float))
                        and not isinstance(raw, bool)
                    ):
                        peak_ms = int(raw)
                if peak_ms is None:
                    for mapping in timing_maps:
                        entry = mapping.get(asset.asset_id)
                        if isinstance(entry, Mapping):
                            raw = entry.get("peak_frame_ms")
                            if isinstance(raw, (int, float)) and not isinstance(raw, bool):
                                peak_ms = int(raw)
                                break
                        elif isinstance(entry, (int, float)) and not isinstance(entry, bool):
                            peak_ms = int(entry)
                            break
                if peak_ms is None:
                    continue
                events.append(
                    {
                        "asset_id": asset.asset_id,
                        "stage": manifest.stage or stage,
                        "start_sec": float(asset.start_sec),
                        "end_sec": float(asset.end_sec),
                        "duration_sec": float(asset.duration_sec),
                        "peak_frame_ms": max(0, peak_ms),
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

    @staticmethod
    def _match_visual_event(
        at_sec: float,
        events: Sequence[Mapping[str, Any]],
    ) -> Mapping[str, Any] | None:
        best: Mapping[str, Any] | None = None
        best_distance = float("inf")
        for event in events:
            start_sec = float(event.get("start_sec") or 0.0)
            peak_sec = float(event.get("peak_frame_ms") or 0.0) / 1000.0
            distance = min(
                abs(at_sec - start_sec),
                abs(at_sec - (start_sec + peak_sec)),
            )
            tolerance = max(1.25, peak_sec + 0.35)
            if distance <= tolerance and distance < best_distance:
                best = event
                best_distance = distance
        return best

    # ------------------------------------------------------------------
    # Stage: captions
    # ------------------------------------------------------------------
    def _run_captions_stage(
        self,
        *,
        spec: StudioRunSpec,
        job_path: Path,
        job: JobState,
        output_dir: Path,
        layout: Any,
        profile: ChannelProfile,
        report: StudioRunReport,
    ) -> None:
        plan = self._active_plan(spec, layout, "captions")
        if plan is not None:
            recipe = self._load_recipe_for_spec(spec, stage="captions")
            self._run_planned_captions_stage(
                spec=spec,
                job_path=job_path,
                job=job,
                output_dir=output_dir,
                layout=layout,
                profile=profile,
                report=report,
                plan=plan,
                recipe=recipe,
            )
            return
        caption_mode = profile.caption_mode
        cli_mode = "first_30s" if caption_mode == "first_seconds" else caption_mode
        if cli_mode == "ranges":
            cli_mode = "smart"
        portrait_short = bool(
            spec.mode in {"short_standalone", "short_from_long"}
            or str(getattr(job, "aspect_preset", "") or "") == "portrait_9_16"
        )
        if portrait_short:
            cli_mode = "full"
        caption_size = "grande" if portrait_short else profile.caption_size
        caption_position = (
            "lower_third" if portrait_short else profile.caption_position
        )
        caption_preset = (
            "opus_punch" if portrait_short else profile.caption_preset
        )
        command = self._worker_command(
            "vf-captions",
            "vf-captions",
            "generate",
            "--output-dir",
            str(output_dir),
            "--job-state",
            str(job_path),
            "--channel-profile",
            profile.name,
            "--preset",
            caption_preset,
            "--mode",
            cli_mode,
            "--caption-size",
            caption_size,
            "--caption-position",
            caption_position,
            "--align-words",
            "auto",
            "--theme",
            profile.theme,
            "--allow-over-broll"
            if profile.captions_allow_over_broll
            else "--no-allow-over-broll",
        )
        payload = self._invoke(command)
        self._check_worker_ok("captions", payload)
        report.warnings.extend(_payload_warnings(payload))
        self._record_worker_paths(
            job_path,
            stage="captions",
            payload=payload,
            output_dir=output_dir,
            layout=layout,
        )
        report.artifacts["captions"] = {
            "manifest_path": str(payload.get("manifest_path") or ""),
            "ass_path": str(payload.get("ass_path") or ""),
            "kdenlive_path": str(payload.get("kdenlive_path") or ""),
            "preset_used": str(payload.get("preset_used") or ""),
            "chunk_count": int(payload.get("chunk_count") or 0),
            "reused_cut_alignments": int(
                payload.get("reused_cut_alignments") or 0
            ),
        }
        self._ensure_manifest_from_layout(
            job_path,
            layout,
            "captions",
            report,
            stage="captions",
        )

    def _run_planned_captions_stage(
        self,
        *,
        spec: StudioRunSpec,
        job_path: Path,
        job: JobState,
        output_dir: Path,
        layout: Any,
        profile: ChannelProfile,
        report: StudioRunReport,
        plan: EditPlan,
        recipe: RecipeSpec,
    ) -> None:
        payload = to_captions_payload(plan, recipe=recipe, profile=profile)
        mode = str(payload.get("mode") or "off")
        if (
            recipe.captions_mode == "off"
            or not bool(payload.get("enabled"))
            or mode == "off"
        ):
            self._mark_stage_skipped(job_path, "captions")
            report.warnings.append("captions_disabled_by_recipe")
            return
        if mode not in {"smart", "full"}:
            mode = "smart"
        caption_preset = (
            str(getattr(recipe, "caption_preset", "") or "").strip()
            or str(payload.get("preset") or "").strip()
            or profile.caption_preset
        )
        allow_over_broll = bool(
            profile.captions_allow_over_broll
            or recipe_full_broll_coverage(recipe, profile)
            or str(getattr(recipe, "slug", "") or "")
            == "long_dynamic_ready_16x9"
        )
        command = self._worker_command(
            "vf-captions",
            "vf-captions",
            "generate",
            "--output-dir",
            str(output_dir),
            "--job-state",
            str(job_path),
            "--channel-profile",
            profile.name,
            "--preset",
            caption_preset,
            "--mode",
            mode,
            "--caption-size",
            profile.caption_size,
            "--caption-position",
            profile.caption_position,
            "--align-words",
            "auto",
            "--theme",
            profile.theme,
            "--allow-over-broll"
            if allow_over_broll
            else "--no-allow-over-broll",
        )
        style_rotation = [
            str(name).strip()
            for name in (payload.get("style_rotation") or [])
            if str(name).strip()
        ]
        if style_rotation:
            command.extend(["--style-rotation", ",".join(style_rotation)])
        size_rotation = [
            str(name).strip()
            for name in (payload.get("size_rotation") or [])
            if str(name).strip()
        ]
        if size_rotation:
            command.extend(["--size-rotation", ",".join(size_rotation)])
        payload_captions = self._invoke(command)
        self._check_worker_ok("captions", payload_captions)
        report.warnings.extend(_payload_warnings(payload_captions))
        self._record_worker_paths(
            job_path,
            stage="captions",
            payload=payload_captions,
            output_dir=output_dir,
            layout=layout,
        )
        report.artifacts["captions"] = {
            "manifest_path": str(payload_captions.get("manifest_path") or ""),
            "ass_path": str(payload_captions.get("ass_path") or ""),
            "kdenlive_path": str(payload_captions.get("kdenlive_path") or ""),
            "preset_used": str(payload_captions.get("preset_used") or ""),
            "chunk_count": int(payload_captions.get("chunk_count") or 0),
            "reused_cut_alignments": int(
                payload_captions.get("reused_cut_alignments") or 0
            ),
            "mode": mode,
            "aspect_preset": str(payload.get("aspect_preset") or plan.aspect_preset),
            "safe_area_enforced": bool(payload.get("safe_area_enforced", True)),
            "planned": True,
        }
        self._ensure_manifest_from_layout(
            job_path,
            layout,
            "captions",
            report,
            stage="captions",
        )
        _ = job
        _ = spec

    # ------------------------------------------------------------------
    # Stage: shorts (optional)
    # ------------------------------------------------------------------
    def _run_shorts_stage(
        self,
        *,
        spec: StudioRunSpec,
        job_path: Path,
        job: JobState,
        output_dir: Path,
        layout: Any,
        inputs: Sequence[MediaInputSpec],
        profile: ChannelProfile,
        report: StudioRunReport,
    ) -> None:
        windows: list[dict[str, Any]] = [dict(item) for item in spec.short_windows]
        if not windows:
            hooks_cmd = self._worker_command(
                "vf-shorts",
                "vf-shorts",
                "suggest-hooks",
                "--job-state",
                str(job_path),
                "--max-hooks",
                str(max(1, int(spec.short_count))),
            )
            hooks_payload = self._invoke(hooks_cmd)
            self._check_worker_ok("shorts", hooks_payload)
            report.warnings.extend(_payload_warnings(hooks_payload))
            hooks = hooks_payload.get("hooks")
            if not isinstance(hooks, list):
                hooks = []
            layouts = ["full_face", "split_screen", "screen_speaker_split"]
            for index, raw_hook in enumerate(hooks[: max(0, int(spec.short_count))]):
                if not isinstance(raw_hook, Mapping):
                    continue
                hook = dict(raw_hook)
                windows.append(
                    {
                        "start_sec": float(hook.get("start_sec") or 0.0),
                        "end_sec": float(hook.get("end_sec") or 0.0),
                        "layout": str(
                            hook.get("recommended_layout")
                            or layouts[index % len(layouts)]
                        ),
                        "short_name": f"short_{index + 1:02d}",
                    }
                )
        if not windows:
            report.warnings.append("shorts_no_hooks")
            report.artifacts["shorts"] = []
            return
        created: list[dict[str, Any]] = []
        for index, window in enumerate(windows):
            short_name = _slug_asset_id(
                str(window.get("short_name") or f"short_{index + 1:02d}"),
                f"short_{index + 1:02d}",
            )
            short_dir = output_dir / short_name
            ensure_project_layout(short_dir)
            default_source_mode = (
                "standalone_vertical"
                if spec.mode == "short_standalone"
                else "from_long_job"
            )
            source_mode = str(
                window.get("source_mode") or default_source_mode
            )
            layout_kind = str(window.get("layout") or "full_face")
            start_sec = float(window.get("start_sec") or 0.0)
            end_sec = float(window.get("end_sec") or 0.0)
            if end_sec <= start_sec:
                raise StageFailure(
                    "shorts",
                    "invalid_short_bounds",
                    f"short {short_name} has invalid bounds",
                )
            command = self._worker_command(
                "vf-shorts",
                "vf-shorts",
                "create",
                "--output-dir",
                str(short_dir),
                "--start",
                str(start_sec),
                "--end",
                str(end_sec),
                "--layout",
                layout_kind,
                "--source-mode",
                source_mode,
                "--short-name",
                short_name,
                "--generate-qa-sheet",
            )
            video_path = window.get("video") or window.get("video_path")
            if source_mode == "standalone_vertical":
                if not video_path:
                    video_path = next(
                        (
                            item.path
                            for item in inputs
                            if Path(str(item.path)).suffix.lower()
                            in {".mp4", ".mkv", ".mov", ".webm", ".m4v"}
                        ),
                        None,
                    )
                if video_path:
                    command.extend(
                        ["--video", str(self._abs_input_path(str(video_path)))]
                    )
                else:
                    command.extend(["--job-state", str(job_path)])
            else:
                command.extend(["--job-state", str(job_path)])
            if window.get("bottom_media"):
                command.extend(["--bottom-media", str(window["bottom_media"])])
            if window.get("pip_corner"):
                command.extend(["--pip-corner", str(window["pip_corner"])])
            payload = self._invoke(command)
            self._check_worker_ok("shorts", payload)
            report.warnings.extend(_payload_warnings(payload))
            project_dir_raw = str(payload.get("output_dir") or "").strip()
            short_project_dir = (
                Path(project_dir_raw).expanduser().resolve()
                if project_dir_raw
                else short_dir.resolve()
            )
            short_record = {
                "short_name": short_name,
                "output_dir": str(short_project_dir),
                "layout": layout_kind,
                "source_mode": source_mode,
                "start_sec": start_sec,
                "end_sec": end_sec,
                "kdenlive_path": str(payload.get("kdenlive_path") or ""),
                "job_state_path": str(payload.get("job_state_path") or ""),
                "qa_sheet_path": str(payload.get("qa_sheet_path") or ""),
                "upload_md_path": str(payload.get("upload_md_path") or ""),
                "warnings": _payload_warnings(payload),
            }
            if (
                spec.mode in {"short_from_long", "short_standalone"}
                and short_record["job_state_path"]
            ):
                short_job_path = Path(short_record["job_state_path"])
                if short_job_path.is_file():
                    short_job = read_json_model(short_job_path, JobState)
                    short_updates: dict[str, Any] = {
                        "aspect_preset": "portrait_9_16",
                        "safe_area": safe_area_for("portrait_9_16"),
                        "project_dir": str(short_project_dir),
                    }
                    if not short_job.edited_transcript_path and job.edited_transcript_path:
                        short_updates["edited_transcript_path"] = str(
                            job.edited_transcript_path
                        )
                    if not short_job.base_timeline_path and job.base_timeline_path:
                        short_updates["base_timeline_path"] = str(
                            job.base_timeline_path
                        )
                    if not short_job.source_video:
                        short_updates["source_video"] = str(job.source_video)
                    short_job = short_job.model_copy(update=short_updates)
                    write_json_atomic(short_job_path, short_job)
            if (
                spec.shorts_captions or spec.mode == "short_from_long"
            ) and short_record["job_state_path"]:
                short_job = Path(short_record["job_state_path"])
                if short_job.is_file():
                    captions_cmd = self._worker_command(
                        "vf-captions",
                        "vf-captions",
                        "generate",
                        "--output-dir",
                        str(short_project_dir),
                        "--job-state",
                        str(short_job),
                        "--preset",
                        "opus_punch",
                        "--mode",
                        "full",
                        "--align-words",
                        "auto",
                        "--caption-size",
                        "grande",
                        "--caption-position",
                        "lower_third",
                        "--channel-profile",
                        profile.name,
                    )
                    try:
                        captions_payload = self._invoke(captions_cmd)
                        if captions_payload.get("ok") is False:
                            code = str(
                                captions_payload.get("error_code")
                                or "shorts_captions_failed"
                            )
                            report.warnings.append(
                                f"shorts_captions_failed:{short_name}:{code}"
                            )
                        else:
                            short_record["captions_ass_path"] = str(
                                captions_payload.get("ass_path") or ""
                            )
                    except _cli_bridge.WorkerBridgeError as exc:
                        report.warnings.append(
                            f"shorts_captions_failed:{short_name}:{exc.code}"
                        )
            created.append(short_record)
        report.artifacts["shorts"] = created

    def _run_short_from_long(
        self,
        spec: StudioRunSpec,
        *,
        output_dir: Path | str | None = None,
        resume: bool = False,
        quiet: bool = False,
    ) -> StudioRunReport:
        """Derive portrait Shorts from an existing long JobState without decup."""
        _ = (resume, quiet)
        started = time.perf_counter()
        report = StudioRunReport(
            ok=False,
            mode="short_from_long",
            run_id=uuid4().hex,
            decup_engine=spec.decup_engine,
            decup_profile=spec.decup_profile,
            channel_profile=spec.channel_profile,
            recipe_slug=spec.recipe_slug,
            aspect_preset=spec.aspect_preset,
            stages_requested=list(spec.ordered_stages()),
        )
        root: Path | None = None
        layout: Any = None
        source_job: JobState | None = None
        source_job_path: Path | None = None
        try:
            explicit_root = output_dir or spec.output_dir
            if explicit_root:
                root = Path(explicit_root).expanduser().resolve()
                root.mkdir(parents=True, exist_ok=True)
                report.output_dir = str(root)
                layout = ensure_project_layout(root)
            raw_source = str(spec.source_job_state or "").strip()
            if not raw_source:
                for item in spec.inputs:
                    candidate = Path(str(item.path)).expanduser()
                    if candidate.suffix.lower() == ".json":
                        raw_source = str(item.path)
                        break
            if not raw_source:
                raise StageFailure(
                    "shorts",
                    "missing_source_job_state",
                    "short_from_long requires source_job_state",
                )
            source_path = Path(raw_source).expanduser()
            if not source_path.is_absolute():
                cwd_candidate = Path.cwd() / source_path
                if cwd_candidate.is_file():
                    source_path = cwd_candidate
                else:
                    source_path = self.workspace_root / source_path
            source_path = source_path.resolve()
            if not source_path.is_file():
                raise StageFailure(
                    "shorts",
                    "file_not_found",
                    f"source_job_state not found: {source_path}",
                    details={"source_job_state": str(source_path)},
                )
            source_job_path = source_path
            source_job = read_json_model(source_path, JobState)
            report.input_path = str(source_path)
            report.input_paths = [str(source_path)]
            report.job_state_path = str(source_path)
            transcript_raw = str(source_job.edited_transcript_path or "").strip()
            if not transcript_raw:
                raise StageFailure(
                    "shorts",
                    "missing_source_transcript",
                    "source_job_state não possui edited_transcript_path",
                    details={"source_job_state": str(source_path)},
                )
            transcript_path = Path(transcript_raw).expanduser()
            if not transcript_path.is_absolute():
                transcript_path = source_path.parent / transcript_path
            if not transcript_path.is_file():
                raise StageFailure(
                    "shorts",
                    "missing_source_transcript",
                    f"transcript do job longo não encontrado: {transcript_path}",
                    details={
                        "source_job_state": str(source_path),
                        "edited_transcript_path": str(transcript_path),
                    },
                )
            if root is None:
                root = Path(
                    source_path.parent / f"{source_path.stem}_shorts"
                ).expanduser().resolve()
                root.mkdir(parents=True, exist_ok=True)
            report.output_dir = str(root)
            if layout is None:
                layout = ensure_project_layout(root)
            profile = load_channel_profile(
                spec.channel_profile,
                search_from=self.workspace_root,
            )
            report.channel_profile = profile.name
            shorts_started = time.perf_counter()
            with self._stage_watchdog(
                spec,
                "shorts",
                timing_sink=report.timings_sec,
            ):
                self._run_shorts_stage(
                    spec=spec,
                    job_path=source_path,
                    job=source_job,
                    output_dir=root,
                    layout=layout,
                    inputs=list(spec.inputs),
                    profile=profile,
                    report=report,
                )
            report.timings_sec["shorts"] = round(
                time.perf_counter() - shorts_started,
                3,
            )
            created = report.artifacts.get("shorts")
            if not isinstance(created, list):
                created = []
            reused: dict[str, Any] = {}
            short_spec = spec.model_copy(
                update={
                    "aspect_preset": "portrait_9_16",
                    "edit_plan_path": "",
                    "planner_mode": "off",
                    "auto_graphic": True,
                    "motion_template": str(
                        spec.motion_template or "lower_third"
                    ),
                }
            )
            for raw_record in created:
                if not isinstance(raw_record, dict):
                    continue
                short_name = str(raw_record.get("short_name") or "")
                short_job_raw = str(raw_record.get("job_state_path") or "")
                short_job_path = Path(short_job_raw) if short_job_raw else None
                if short_job_path is None or not short_job_path.is_file():
                    continue
                short_dir = Path(
                    str(raw_record.get("output_dir") or short_job_path.parent)
                ).expanduser().resolve()
                short_job = read_json_model(short_job_path, JobState)
                short_updates: dict[str, Any] = {
                    "aspect_preset": "portrait_9_16",
                    "safe_area": safe_area_for("portrait_9_16"),
                    "project_dir": str(short_dir),
                }
                if not short_job.edited_transcript_path:
                    short_updates["edited_transcript_path"] = str(
                        transcript_path.resolve()
                    )
                if not short_job.base_timeline_path and source_job.base_timeline_path:
                    short_updates["base_timeline_path"] = str(
                        source_job.base_timeline_path
                    )
                if not short_job.source_video:
                    short_updates["source_video"] = str(source_job.source_video)
                short_job = short_job.model_copy(update=short_updates)
                write_json_atomic(short_job_path, short_job)
                raw_record["aspect_preset"] = "portrait_9_16"
                raw_record["safe_area"] = safe_area_for(
                    "portrait_9_16"
                ).model_dump(mode="json")
                reused[short_name or short_job_path.stem] = {
                    "source_job_state": str(source_path),
                    "source_transcript_path": str(transcript_path),
                    "reused_decup": True,
                    "aspect_preset": "portrait_9_16",
                    "safe_area": safe_area_for("portrait_9_16").model_dump(
                        mode="json"
                    ),
                }
                short_layout = ensure_project_layout(short_dir)
                mograph_started = time.perf_counter()
                with self._stage_watchdog(
                    short_spec,
                    "mograph",
                    timing_sink=report.timings_sec,
                ):
                    self._run_mograph_stage(
                        spec=short_spec,
                        job_path=short_job_path,
                        job=short_job,
                        output_dir=short_dir,
                        layout=short_layout,
                        profile=profile,
                        report=report,
                    )
                report.timings_sec["mograph"] = round(
                    float(report.timings_sec.get("mograph", 0.0))
                    + (time.perf_counter() - mograph_started),
                    3,
                )
                short_job = read_json_model(short_job_path, JobState)
                if "captions" not in (short_job.manifests or {}):
                    captions_started = time.perf_counter()
                    with self._stage_watchdog(
                        short_spec,
                        "captions",
                        timing_sink=report.timings_sec,
                    ):
                        self._run_captions_stage(
                            spec=short_spec,
                            job_path=short_job_path,
                            job=short_job,
                            output_dir=short_dir,
                            layout=short_layout,
                            profile=profile,
                            report=report,
                        )
                    report.timings_sec["captions"] = round(
                        float(report.timings_sec.get("captions", 0.0))
                        + (time.perf_counter() - captions_started),
                        3,
                    )
                audio_enabled = True
                try:
                    audio_recipe = self._load_recipe_for_spec(
                        short_spec,
                        stage="audio",
                    )
                    audio_enabled = bool(
                        audio_recipe.music_enabled
                        or audio_recipe.sfx_enabled
                    )
                except StageFailure:
                    audio_enabled = True
                if audio_enabled:
                    audio_started = time.perf_counter()
                    with self._stage_watchdog(
                        short_spec,
                        "audio",
                        timing_sink=report.timings_sec,
                    ):
                        self._run_audio_stage(
                            spec=short_spec,
                            job_path=short_job_path,
                            job=short_job,
                            output_dir=short_dir,
                            layout=short_layout,
                            profile=profile,
                            report=report,
                        )
                    report.timings_sec["audio"] = round(
                        float(report.timings_sec.get("audio", 0.0))
                        + (time.perf_counter() - audio_started),
                        3,
                    )
                short_final_path = Path(
                    str(
                        raw_record.get("kdenlive_path")
                        or (short_dir / f"{short_name}.kdenlive")
                    )
                ).expanduser()
                if not short_final_path.is_absolute():
                    short_final_path = short_dir / short_final_path
                short_final_path.parent.mkdir(parents=True, exist_ok=True)
                compile_envelope_kdenlive(
                    short_job_path,
                    short_final_path,
                )
                short_job = read_json_model(short_job_path, JobState)
                short_job = short_job.model_copy(
                    update={
                        "kdenlive_path": str(short_final_path.resolve())
                    }
                )
                write_json_atomic(short_job_path, short_job)
                validation = validate_final_project(
                    short_final_path,
                    short_job_path,
                    output_dir=short_dir,
                    require_zero_mp4=True,
                    write_reports=False,
                    strict_editorial=False,
                )
                if validation.get("ok") is not True:
                    validation_errors = [
                        str(item)
                        for item in (validation.get("errors") or [])
                    ]
                    raise StageFailure(
                        "shorts",
                        "short_validation_failed",
                        "; ".join(validation_errors)
                        or f"Short inválido: {short_name}",
                        details={
                            "short_name": short_name,
                            "errors": validation_errors,
                        },
                    )
                report.validation = validation
                raw_record["kdenlive_path"] = str(
                    short_final_path.resolve()
                )
                raw_record["validation"] = validation
                raw_record["manifests"] = dict(short_job.manifests or {})
                raw_record["mograph_manifest_path"] = str(
                    (short_job.manifests or {}).get("motion") or ""
                )
                raw_record["audio_manifest_path"] = str(
                    (short_job.manifests or {}).get("audio") or ""
                )
                raw_record["captions_manifest_path"] = str(
                    (short_job.manifests or {}).get("captions") or ""
                )
                if not raw_record.get("captions_ass_path"):
                    captions_manifest_raw = str(
                        (short_job.manifests or {}).get("captions") or ""
                    )
                    captions_manifest_path = Path(captions_manifest_raw)
                    if captions_manifest_path.is_file():
                        try:
                            captions_manifest = read_json_model(
                                captions_manifest_path,
                                StageManifest,
                            )
                            for asset in captions_manifest.assets:
                                if asset.kind == "subtitle":
                                    raw_record["captions_ass_path"] = str(
                                        asset.path
                                    )
                                    break
                        except (OSError, ValueError):
                            pass
                reused[short_name or short_job_path.stem].update(
                    {
                        "kdenlive_path": str(short_final_path.resolve()),
                        "mograph_manifest_path": raw_record[
                            "mograph_manifest_path"
                        ],
                        "audio_manifest_path": raw_record[
                            "audio_manifest_path"
                        ],
                        "captions_manifest_path": raw_record[
                            "captions_manifest_path"
                        ],
                        "validated": True,
                    }
                )
                if not report.final_kdenlive_path:
                    report.final_kdenlive_path = str(
                        short_final_path.resolve()
                    )
                report.job_state_path = str(short_job_path)
            report.artifacts["short_from_long"] = {
                "source_job_state": str(source_path),
                "source_transcript_path": str(transcript_path),
                "reused_decup": True,
                "aspect_preset": "portrait_9_16",
                "safe_area": safe_area_for("portrait_9_16").model_dump(
                    mode="json"
                ),
                "shorts": reused,
            }
            report.stages_completed = ["shorts"]
            if created:
                report.stages_completed.append("mograph")
                if any(
                    str(item.get("captions_ass_path") or "")
                    for item in created
                    if isinstance(item, Mapping)
                ):
                    report.stages_completed.append("captions")
                if any(
                    str(item.get("audio_manifest_path") or "")
                    for item in created
                    if isinstance(item, Mapping)
                ):
                    report.stages_completed.append("audio")
            report.stages_executed = list(report.stages_completed)
            report.ok = not report.errors and bool(created)
            if not created:
                report.errors.append(
                    {
                        "stage": "shorts",
                        "code": "shorts_not_created",
                        "message": "nenhum Short foi criado a partir do job longo",
                    }
                )
                report.stages_failed.append("shorts")
        except StageFailure as exc:
            report.errors.append(self._stage_error("shorts", exc))
            if exc.stage not in report.stages_failed:
                report.stages_failed.append(exc.stage)
            report.ok = False
        except Exception as exc:  # noqa: BLE001 - fail-closed setup boundary
            report.errors.append(self._stage_error("shorts", exc))
            report.stages_failed.append("shorts")
            report.ok = False
        finally:
            report.elapsed_sec = round(time.perf_counter() - started, 3)
            report.timings_sec["total"] = report.elapsed_sec
            report.warnings = _prepare_summary_warnings(report.warnings)
            if root is not None and root.is_dir():
                if layout is None:
                    layout = ensure_project_layout(root)
                try:
                    self._write_run_summary(
                        report,
                        layout=layout,
                        job=source_job,
                        job_path=source_job_path,
                    )
                except OSError:
                    report.warnings.append("run_summary_write_failed")
                try:
                    write_json_atomic(root / "studio_short_report.json", report)
                except OSError:
                    pass
        return report

    # ------------------------------------------------------------------
    # Stage: finalize
    # ------------------------------------------------------------------
    def _run_finalize_stage(
        self,
        *,
        spec: StudioRunSpec,
        job_path: Path,
        job: JobState,
        output_dir: Path,
        primary: Path,
        profile: ChannelProfile,
        report: StudioRunReport,
    ) -> None:
        _ = profile
        stem = strip_final_suffix(primary.stem or "video")
        final_path = canonical_final_kdenlive_path(output_dir, stem)
        compile_started = time.perf_counter()
        try:
            compile_envelope_kdenlive(job_path, final_path)
        except Exception as exc:  # noqa: BLE001 - fallback only if valid file exists
            existing = self._resolve_payload_path(
                str(final_path),
                job_path=job_path,
                output_dir=output_dir,
            )
            if existing is None and job.kdenlive_path:
                existing = self._resolve_payload_path(
                    job.kdenlive_path,
                    job_path=job_path,
                    output_dir=output_dir,
                )
            if existing is None:
                raise StageFailure(
                    "finalize",
                    "final_compile_failed",
                    f"{type(exc).__name__}: {exc}",
                ) from exc
            final_path = existing
            report.warnings.append(
                f"finalize_compile_fallback_existing:{type(exc).__name__}"
            )
        finally:
            report.timings_sec["finalize.compile"] = round(
                time.perf_counter() - compile_started,
                3,
            )
        report.final_kdenlive_path = str(final_path.resolve())
        parsed_root: ET.Element | None = None
        kdenlive_report: dict[str, Any] | None = None
        try:
            parsed_root = ET.parse(final_path).getroot()
            kdenlive_report = validate_kdenlive_file(
                final_path,
                parsed_root=parsed_root,
            )
        except (ET.ParseError, OSError, ValueError):
            parsed_root = None
            kdenlive_report = None
        pre_finalize_started = time.perf_counter()
        pre_finalize = validate_pre_finalize(
            final_path,
            job_path,
            output_dir=output_dir,
            parsed_root=parsed_root,
        )
        report.timings_sec["finalize.pre_finalize"] = round(
            time.perf_counter() - pre_finalize_started,
            3,
        )
        report.artifacts["pre_finalize"] = {
            "ok": bool(pre_finalize.get("ok")),
            "errors": list(pre_finalize.get("errors") or []),
            "checks": dict(pre_finalize.get("checks") or {}),
        }
        if pre_finalize.get("ok") is not True:
            pre_errors = [
                str(item)
                for item in (pre_finalize.get("errors") or [])
                if str(item).strip()
            ]
            raise StageFailure(
                "finalize",
                "pre_finalize_failed",
                "; ".join(pre_errors[:8]) or "pre-finalize validation failed",
                details={
                    "errors": pre_errors,
                    "checks": dict(pre_finalize.get("checks") or {}),
                },
            )

        def _run_qa_contact_sheet() -> dict[str, Any]:
            qa_kwargs: dict[str, Any] = {
                "job_state_path": job_path,
                "timeout_sec": float(spec.qa_timeout_sec),
            }
            try:
                qa_params = inspect.signature(
                    generate_qa_contact_sheet
                ).parameters
            except (TypeError, ValueError):
                qa_params = {}
            qa_accepts_kwargs = not qa_params or any(
                parameter.kind == inspect.Parameter.VAR_KEYWORD
                for parameter in qa_params.values()
            )
            if kdenlive_report is not None and (
                qa_accepts_kwargs
                or "prevalidated_kdenlive_report" in qa_params
            ):
                qa_kwargs["prevalidated_kdenlive_report"] = kdenlive_report
            if parsed_root is not None and (
                qa_accepts_kwargs or "parsed_project_root" in qa_params
            ):
                qa_kwargs["parsed_project_root"] = parsed_root
            try:
                return generate_qa_contact_sheet(
                    final_path,
                    output_dir,
                    **qa_kwargs,
                )
            except Exception as exc:  # noqa: BLE001 - QA sheet is best-effort
                qa_code = str(
                    getattr(exc, "code", "") or type(exc).__name__
                )
                return {
                    "ok": False,
                    "error_code": qa_code,
                    "message": str(exc),
                }

        def _run_validation() -> dict[str, Any]:
            validate_kwargs: dict[str, Any] = {
                "output_dir": output_dir,
                "require_zero_mp4": True,
                "write_reports": True,
                "strict_editorial": False,
            }
            try:
                validate_params = inspect.signature(
                    validate_final_project
                ).parameters
            except (TypeError, ValueError):
                validate_params = {}
            validate_accepts_kwargs = not validate_params or any(
                parameter.kind == inspect.Parameter.VAR_KEYWORD
                for parameter in validate_params.values()
            )
            if parsed_root is not None and (
                validate_accepts_kwargs or "parsed_root" in validate_params
            ):
                validate_kwargs["parsed_root"] = parsed_root
            if kdenlive_report is not None and (
                validate_accepts_kwargs
                or "precomputed_kdenlive_report" in validate_params
            ):
                validate_kwargs["precomputed_kdenlive_report"] = (
                    kdenlive_report
                )
            return validate_final_project(
                final_path,
                job_path,
                **validate_kwargs,
            )

        def _run_thumbnails() -> dict[str, Any]:
            try:
                result = extract_thumbnail_candidates(
                    final_path,
                    output_dir,
                    job_state_path=job_path,
                    count=5,
                )
            except Exception as exc:  # noqa: BLE001 - best effort
                return {
                    "ok": False,
                    "error_code": str(
                        getattr(exc, "code", "") or type(exc).__name__
                    ),
                    "message": str(exc),
                    "thumbnails": [],
                    "sheet_path": "",
                }
            if isinstance(result, Mapping):
                return dict(result)
            return {
                "ok": False,
                "error_code": "thumbnail_failed",
                "thumbnails": [],
                "sheet_path": "",
            }

        def _run_dashboard() -> Path:
            return build_project_dashboard_html(
                output_dir,
                job_state_path=job_path,
            )

        def _run_youtube_upload() -> Path:
            return build_youtube_upload_md(
                output_dir,
                job_state_path=job_path,
            )

        def _timed_finalize_task(
            task_name: str,
            task_fn: Callable[[], Any],
        ) -> Callable[[], Any]:
            def _wrapped() -> Any:
                task_started = time.perf_counter()
                try:
                    return task_fn()
                finally:
                    report.timings_sec[f"finalize.{task_name}"] = round(
                        time.perf_counter() - task_started,
                        3,
                    )

            return _wrapped

        finalize_tasks: list[tuple[str, Callable[[], Any]]] = [
            ("qa_sheet", _timed_finalize_task("qa_sheet", _run_qa_contact_sheet)),
            ("validation", _timed_finalize_task("validation", _run_validation)),
            ("thumbnails", _timed_finalize_task("thumbnails", _run_thumbnails)),
            ("dashboard", _timed_finalize_task("dashboard", _run_dashboard)),
            (
                "youtube_upload",
                _timed_finalize_task("youtube_upload", _run_youtube_upload),
            ),
        ]
        finalize_results_list = run_parallel_ordered(
            finalize_tasks,
            lambda item: item[1](),
            limit=3,
        )
        finalize_results = {
            key: value
            for (key, _task_fn), value in zip(
                finalize_tasks,
                finalize_results_list,
                strict=True,
            )
        }
        validation = finalize_results["validation"]
        qa_result = finalize_results["qa_sheet"]
        thumbnail_result = finalize_results["thumbnails"]
        validation, validation_changed = _normalize_validation_payload(
            validation
        )
        if validation_changed:
            report_path_raw = str(validation.get("report_path") or "").strip()
            report_path = (
                Path(report_path_raw).expanduser()
                if report_path_raw
                else (
                    output_dir
                    / "_dados"
                    / "relatorios"
                    / "final_validation_report.json"
                )
            )
            report_path.parent.mkdir(parents=True, exist_ok=True)
            write_json_atomic(report_path, validation)
            validation["report_path"] = str(report_path.resolve())
        report.validation = validation
        report.artifacts["final_validation_report"] = str(
            validation.get("report_path") or ""
        )
        report.artifacts["credits_path"] = str(validation.get("credits_path") or "")
        if not report.output_dir:
            report.output_dir = str(Path(output_dir).resolve())
        refresh_started = time.perf_counter()
        try:
            refresh_run_summary(report)
        except OSError:
            report.warnings.append("run_summary_write_failed")
        finally:
            report.timings_sec["finalize.refresh_summary"] = round(
                time.perf_counter() - refresh_started,
                3,
            )
        if validation.get("ok") is not True:
            errors = validation.get("errors")
            message = (
                "; ".join(str(item) for item in errors)
                if isinstance(errors, list) and errors
                else "final project validation failed"
            )
            if spec.strict_validation:
                raise StageFailure(
                    "finalize",
                    "final_validation_failed",
                    message,
                    details={
                        "errors": errors if isinstance(errors, list) else [],
                        "warnings": validation.get("warnings") or [],
                    },
                )
            report.warnings.append("final_validation_failed")
        report.artifacts["qa_sheet"] = qa_result
        if qa_result.get("ok") is True:
            report.qa_sheet_path = str(qa_result.get("qa_sheet_path") or "")
        else:
            qa_code = str(qa_result.get("error_code") or "unknown")
            if qa_code == "melt_not_found":
                report.warnings.append("qa_sheet_skipped_melt_missing")
            else:
                report.warnings.append(f"qa_sheet_failed:{qa_code}")
        report.artifacts["thumbnails"] = thumbnail_result
        if thumbnail_result.get("ok") is True:
            thumbnail_sheet = str(
                thumbnail_result.get("sheet_path") or ""
            ).strip()
            if thumbnail_sheet:
                report.artifacts["thumbnails_sheet"] = str(
                    Path(thumbnail_sheet).resolve()
                )
        else:
            thumb_code = str(
                thumbnail_result.get("error_code") or "unknown"
            )
            if thumb_code not in {
                "melt_not_found",
                "thumbnail_no_frames",
                "thumbnail_source_not_found",
            }:
                report.warnings.append(f"thumbnails_failed:{thumb_code}")
        dashboard = finalize_results["dashboard"]
        youtube = finalize_results["youtube_upload"]
        report.dashboard_path = str(Path(dashboard).resolve())
        report.youtube_upload_path = str(Path(youtube).resolve())
        report.artifacts["dashboard"] = report.dashboard_path
        report.artifacts["youtube_upload"] = report.youtube_upload_path
        if spec.render_melt:
            output_mp4 = output_dir / f"{stem}_final.mp4"
            melt_started = time.perf_counter()
            try:
                rendered = render_kdenlive_mp4(
                    final_path,
                    output_mp4,
                    mode="final",
                )
            except Exception as exc:  # noqa: BLE001 - structured melt failure
                code = str(getattr(exc, "code", "") or type(exc).__name__)
                raise StageFailure(
                    "finalize",
                    "melt_render_failed",
                    f"{code}: {exc}",
                ) from exc
            finally:
                report.timings_sec["finalize.melt_render"] = round(
                    time.perf_counter() - melt_started,
                    3,
                )
            report.melt_render = rendered.model_dump(mode="json")
            report.artifacts["melt_mp4"] = rendered.output_path
        updated = read_json_model(job_path, JobState)
        write_json_atomic(
            job_path,
            updated.model_copy(update={"kdenlive_path": str(final_path.resolve())}),
        )

    # ------------------------------------------------------------------
    # Compare-decup internals
    # ------------------------------------------------------------------
    def _compare_one_engine(
        self,
        *,
        engine: DecupEngine,
        video: Path,
        output_dir: Path,
        layout_intermediarios: Path,
        decup_profile: DecupProfile,
        aspect_preset: str,
        glossary: list[str],
        auto_approve_clean: bool,
        max_attempts: int = 4,
    ) -> dict[str, Any]:
        summary: dict[str, Any] = {
            "engine": engine,
            "ok": False,
            "status": "failed",
            "error_code": "",
            "message": "",
            "output_dir": str(output_dir),
            "job_state_path": "",
            "base_timeline_path": "",
            "edited_transcript_path": "",
            "aligned_words_path": "",
            "audio_envelope_path": "",
            "kdenlive_path": "",
            "edited_duration_sec": 0.0,
            "clip_count": 0,
            "words_kept": 0,
            "elapsed_sec": 0.0,
            "kdenlive_valid": False,
            "metrics": {},
        }
        if not video.is_file():
            summary["error_code"] = "file_not_found"
            summary["message"] = f"video not found: {video}"
            return summary
        work_dir = layout_intermediarios / "decup_work"
        work_dir.mkdir(parents=True, exist_ok=True)
        started = time.perf_counter()
        convergence_warnings: list[str] = []
        convergence_attempts = 0
        try:
            result, convergence_warnings, convergence_attempts = (
                self._run_decup_protocol_convergence(
                    engine=engine,
                    video_path=video,
                    work_dir=work_dir,
                    output_dir=output_dir,
                    decup_profile=decup_profile,
                    aspect_preset=aspect_preset,  # type: ignore[arg-type]
                    glossary=glossary,
                    auto_approve_clean=auto_approve_clean,
                    request_name="compare_request",
                    max_attempts=max_attempts,
                )
            )
            wall_elapsed = time.perf_counter() - started
        except Exception as exc:  # noqa: BLE001 - compare reports per engine
            wall_elapsed = time.perf_counter() - started
            summary["error_code"] = (
                exc.code
                if isinstance(exc, _cli_bridge.WorkerBridgeError)
                else type(exc).__name__
            )
            summary["message"] = str(exc)
            summary["elapsed_sec"] = round(wall_elapsed, 3)
            return summary
        summary.update(
            {
                "ok": bool(result.ok),
                "status": result.status,
                "error_code": result.error_code,
                "job_state_path": result.job_state_path,
                "base_timeline_path": result.base_timeline_path,
                "edited_transcript_path": result.edited_transcript_path,
                "aligned_words_path": result.aligned_words_path,
                "audio_envelope_path": result.audio_envelope_path,
                "kdenlive_path": result.kdenlive_path,
                "metrics": dict(result.metrics),
            }
        )
        duration = result.metrics.get("edited_duration_sec")
        clip_count = result.metrics.get("segment_count")
        words_kept = result.metrics.get("kept_word_count")
        elapsed = result.metrics.get("elapsed_sec")
        kdenlive_valid = bool(result.metrics.get("kdenlive_valid"))
        if result.job_state_path:
            job_candidate = Path(result.job_state_path).expanduser()
            if job_candidate.is_file():
                try:
                    job = read_json_model(job_candidate, JobState)
                    transcript = self._load_transcript_from_job(job, job_candidate)
                    if transcript is not None:
                        if not duration:
                            duration = transcript.edited_duration_sec
                        if words_kept in (None, 0):
                            words_kept = sum(
                                len(sentence.words)
                                for sentence in transcript.sentences
                            )
                        if clip_count in (None, 0):
                            clip_count = len(transcript.sentences)
                    if clip_count in (None, 0):
                        base = self._load_base_timeline(job, job_candidate)
                        if base is not None:
                            for track in base.tracks:
                                if track.name == "V1" and track.clips:
                                    clip_count = len(track.clips)
                                    break
                except Exception:  # noqa: BLE001 - metrics stay partial
                    pass
        if result.kdenlive_path:
            kdenlive_path = Path(result.kdenlive_path).expanduser()
            if kdenlive_path.is_file():
                try:
                    kdenlive_valid = bool(
                        validate_kdenlive_file(kdenlive_path).get("ok")
                    )
                except (OSError, ValueError):
                    kdenlive_valid = False
        summary["edited_duration_sec"] = round(float(duration or 0.0), 6)
        summary["clip_count"] = int(clip_count or 0)
        summary["words_kept"] = int(words_kept or 0)
        summary["elapsed_sec"] = round(
            float(elapsed if elapsed not in (None, 0) else wall_elapsed),
            3,
        )
        summary["kdenlive_valid"] = kdenlive_valid
        summary["convergence_attempts"] = convergence_attempts
        summary["convergence_warnings"] = list(convergence_warnings)
        summary["best_effort_export"] = bool(result.best_effort_export)
        summary["decup_best_effort_export"] = bool(
            result.best_effort_export
        )
        summary["convergence_status"] = str(
            result.convergence_status or ""
        )
        if not result.ok:
            summary["message"] = result.error_code or "decup_failed"
        return summary

    # ------------------------------------------------------------------
    # Cache helpers
    # ------------------------------------------------------------------
    @staticmethod
    def _video_cache_base(
        video: Path,
        fingerprint: str,
        *,
        cache_root: str | Path | None = None,
    ) -> Path:
        env_value = (
            str(cache_root or "").strip()
            or os.environ.get("VF_STUDIO_VIDEO_CACHE_DIR", "").strip()
            or os.environ.get("VF_SHARED_CACHE_DIR", "").strip()
        )
        root = (
            Path(env_value).expanduser()
            if env_value
            else video.resolve().parent / "_vf_cache"
        )
        return root / video_cache_dir_name(video, fingerprint)

    def _cache_save(
        self,
        *,
        cache_slot: Path,
        metadata: Mapping[str, Any],
        job_path: Path,
        job: JobState,
    ) -> None:
        try:
            cache_slot.mkdir(parents=True, exist_ok=True)
            for field, cache_name in _CACHE_FILE_FIELDS.items():
                raw = str(getattr(job, field) or "")
                if not raw:
                    continue
                source = self._resolve_job_file(job_path, raw)
                if source is not None and source.is_file():
                    shutil.copyfile(source, cache_slot / cache_name)
            job_payload = job.model_dump(mode="json")
            write_json_atomic(cache_slot / "job_state.json", job_payload)
            payload = {
                "schema_version": 1,
                **dict(metadata),
                "source_video": job.source_video,
                "created_at_utc": _utc_now(),
            }
            write_json_atomic(cache_slot / "cache_entry.json", payload)
        except OSError:
            pass

    def _cache_load(
        self,
        *,
        cache_slot: Path,
        expected: Mapping[str, Any],
        output_dir: Path,
        layout: Any,
        stem: str,
        primary: Path,
        inputs: list[MediaInputSpec],
        profile: ChannelProfile,
        engine: DecupEngine,
        spec: StudioRunSpec,
    ) -> Path | None:
        entry_path = cache_slot / "cache_entry.json"
        job_snapshot_path = cache_slot / "job_state.json"
        if not entry_path.is_file() or not job_snapshot_path.is_file():
            return None
        try:
            entry = json.loads(entry_path.read_text(encoding="utf-8-sig"))
            snapshot = json.loads(job_snapshot_path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError, json.JSONDecodeError):
            return None
        if not isinstance(entry, dict) or not isinstance(snapshot, dict):
            return None
        for key, expected_value in expected.items():
            if entry.get(key) != expected_value:
                return None
        for required_file in ("base_timeline.json", "edited_transcript.json"):
            if not (cache_slot / required_file).is_file():
                return None
        try:
            job = JobState.model_validate(snapshot)
        except ValidationError:
            return None
        copied: dict[str, Path] = {}
        for cache_name in _CACHE_FILE_FIELDS.values():
            source = cache_slot / cache_name
            if not source.is_file():
                continue
            destination = layout.state_dir / f"{stem}_{cache_name}"
            shutil.copyfile(source, destination)
            copied[cache_name] = destination
        updates: dict[str, Any] = {
            "kdenlive_path": "",
            "manifests": {},
        }
        for cache_name, destination in copied.items():
            field = _CACHE_FIELD_BY_FILE.get(cache_name)
            if field:
                updates[field] = str(destination.resolve())
        updates.update(
            self._job_identity_updates(
                job,
                output_dir=output_dir,
                primary=primary,
                inputs=inputs,
                profile=profile,
                engine=engine,
                spec=spec,
                fingerprint=str(expected.get("video_fingerprint") or ""),
            )
        )
        updated = job.model_copy(update=updates)
        job_path = layout.state_dir / f"{stem}_job_state.json"
        write_json_atomic(job_path, updated)
        return job_path

    # ------------------------------------------------------------------
    # Worker / payload helpers
    # ------------------------------------------------------------------
    def _worker_command(
        self,
        package: str,
        binary: str,
        *args: str,
    ) -> list[str]:
        project = self.workspace_root / "packages" / package
        worker_args = [str(arg) for arg in args]
        module_name = _WORKER_MODULES.get(
            package,
            f"{package.replace('-', '_')}.cli",
        )
        fast_command = _cli_bridge.build_worker_command(
            project,
            binary,
            module_name,
            worker_args,
        )
        if self.worker_runner is not _default_worker_runner:
            return [
                "uv",
                "run",
                "--project",
                str(project),
                binary,
                *worker_args,
            ]
        return fast_command

    def _vault_command(self, *args: str) -> list[str]:
        return self._worker_command("vf-vault", "vf-vault", *args)

    def _invoke(
        self,
        command: Sequence[str],
        *,
        timeout_sec: float | None = None,
    ) -> dict[str, Any]:
        job_path = self._job_state_from_command(command)
        preserved_inputs = (
            self._preserved_inputs_for_job(job_path)
            if job_path is not None
            else []
        )
        if job_path is not None and preserved_inputs:
            self._restore_job_guard_state(job_path, preserved_inputs)
        payload: dict[str, Any] | None = None
        caught: BaseException | None = None
        active_stage = str(
            getattr(self._run_local, "watchdog_stage", "") or ""
        )
        stage_deadline = getattr(
            self._run_local,
            "watchdog_deadline",
            None,
        )
        stage_timeout = getattr(
            self._run_local,
            "watchdog_timeout_sec",
            None,
        )
        effective_timeout = (
            float(timeout_sec)
            if timeout_sec is not None
            else float(self.timeout_sec)
        )
        if (
            active_stage
            and timeout_sec is None
            and isinstance(stage_deadline, (int, float))
        ):
            remaining = float(stage_deadline) - time.monotonic()
            configured = float(stage_timeout or self.timeout_sec)
            if remaining <= 0.001:
                failure = self._worker_timeout_failure(
                    active_stage,
                    configured,
                )
                if job_path is not None and preserved_inputs:
                    try:
                        self._restore_job_guard_state(
                            job_path,
                            preserved_inputs,
                        )
                    except Exception:
                        pass
                raise failure
            effective_timeout = min(effective_timeout, remaining)
        invocation_started = time.perf_counter()
        try:
            env_extra = self._vault_env_extra
            if env_extra is None:
                env_extra = self._vault_env_for(None)
            try:
                payload = self._invoke_with_watchdog(
                    command,
                    timeout_sec=effective_timeout,
                    env_extra=env_extra,
                    stage=active_stage,
                )
            except _cli_bridge.WorkerBridgeError as exc:
                if str(getattr(exc, "code", "") or "") == "worker_timeout":
                    raise self._worker_timeout_failure(
                        active_stage or "worker",
                        (
                            float(stage_timeout)
                            if timeout_sec is None
                            and isinstance(stage_timeout, (int, float))
                            else effective_timeout
                        ),
                        detail=str(exc),
                    ) from exc
                raise
        except BaseException as exc:
            caught = exc
        finally:
            sink = getattr(
                self._run_local,
                "watchdog_timing_sink",
                None,
            )
            if isinstance(sink, dict) and active_stage:
                label = self._worker_timing_label(command)
                key = f"{active_stage}.{label}"
                sink[key] = round(
                    float(sink.get(key, 0.0) or 0.0)
                    + (time.perf_counter() - invocation_started),
                    3,
                )
        if job_path is not None and preserved_inputs:
            try:
                self._restore_job_guard_state(job_path, preserved_inputs)
            except Exception:
                if caught is None:
                    raise
        if caught is not None:
            raise caught
        assert payload is not None
        return payload

    @staticmethod
    def _check_worker_ok(stage: str, payload: Mapping[str, Any]) -> None:
        if payload.get("ok") is False:
            code = str(payload.get("error_code") or f"{stage}_failed")
            message = str(
                payload.get("error")
                or payload.get("message")
                or code
            )
            details: dict[str, Any] = {"worker_payload": payload}
            fix_hint = str(payload.get("fix_hint") or "")
            if fix_hint:
                details["fix_hint"] = fix_hint
            elif code == DARK_BROLL_INSUFFICIENT_ERROR_CODE:
                details["fix_hint"] = DARK_BROLL_INSUFFICIENT_FIX_HINT
            raise StageFailure(stage, code, message, details=details)

    @staticmethod
    def _decup_result_from_payload(
        payload: Mapping[str, Any],
        engine: DecupEngine,
    ) -> DecupResult:
        known = {
            "ok": payload.get("ok", False),
            "engine": payload.get("engine", engine),
            "status": payload.get("status")
            or ("completed" if payload.get("ok") else "failed"),
            "job_state_path": payload.get("job_state_path", ""),
            "base_timeline_path": payload.get("base_timeline_path", ""),
            "edited_transcript_path": payload.get("edited_transcript_path", ""),
            "aligned_words_path": payload.get("aligned_words_path", ""),
            "audio_envelope_path": payload.get("audio_envelope_path", ""),
            "kdenlive_path": payload.get("kdenlive_path", ""),
            "metrics": payload.get("metrics") if isinstance(payload.get("metrics"), dict) else {},
            "error_code": payload.get("error_code", ""),
            "blocking_reasons": payload.get("blocking_reasons")
            if isinstance(payload.get("blocking_reasons"), list)
            else [],
            "plan_path": str(payload.get("plan_path") or ""),
            "verify_report_path": str(
                payload.get("verify_report_path") or ""
            ),
            "review_summary": payload.get("review_summary")
            if isinstance(payload.get("review_summary"), dict)
            else {},
            "best_effort_export": payload.get("best_effort_export") is True,
            "convergence_status": str(
                payload.get("convergence_status") or ""
            ),
        }
        try:
            return DecupResult.model_validate(known)
        except ValidationError as exc:
            raise StageFailure(
                "decup",
                "invalid_decup_result",
                str(exc),
            ) from exc

    def _record_worker_paths(
        self,
        job_path: Path,
        *,
        stage: str,
        payload: Mapping[str, Any],
        output_dir: Path,
        layout: Any,
    ) -> None:
        job = read_json_model(job_path, JobState)
        manifests = dict(job.manifests)
        manifest_path_raw = payload.get("manifest_path")
        if isinstance(manifest_path_raw, str) and manifest_path_raw:
            resolved = self._resolve_payload_path(
                manifest_path_raw,
                job_path=job_path,
                output_dir=output_dir,
            )
            if resolved is not None:
                manifest_key = _MANIFEST_STAGE_KEY.get(stage, stage)
                manifests[manifest_key] = str(resolved)
        updates: dict[str, Any] = {"manifests": manifests}
        kdenlive_raw = payload.get("kdenlive_path")
        if isinstance(kdenlive_raw, str) and kdenlive_raw:
            resolved_kdenlive = self._resolve_payload_path(
                kdenlive_raw,
                job_path=job_path,
                output_dir=output_dir,
            )
            if resolved_kdenlive is not None:
                updates["kdenlive_path"] = str(resolved_kdenlive)
        updated = job.model_copy(update=updates)
        write_json_atomic(job_path, updated)
        _ = layout

    def _ensure_manifest_from_layout(
        self,
        job_path: Path,
        layout: Any,
        manifest_key: str,
        report: StudioRunReport,
        *,
        stage: str,
    ) -> None:
        job = read_json_model(job_path, JobState)
        if job.manifests.get(manifest_key):
            return
        candidate = layout.manifests_dir / f"{manifest_key}.json"
        if not candidate.is_file():
            return
        manifests = dict(job.manifests)
        manifests[manifest_key] = str(candidate.resolve())
        write_json_atomic(job_path, job.model_copy(update={"manifests": manifests}))
        report.warnings.append(f"{stage}_manifest_recovered_from_layout")

    # ------------------------------------------------------------------
    # Job state / path helpers
    # ------------------------------------------------------------------
    def _mark_stage_done(self, job_path: Path, stage: str) -> JobState:
        job = read_json_model(job_path, JobState)
        completed = list(job.completed_stages)
        for marker in _STAGE_MARKERS.get(stage, (stage,)):
            if marker not in completed:
                completed.append(marker)
        updated = job.model_copy(update={"completed_stages": completed})
        write_json_atomic(job_path, updated)
        return updated

    @staticmethod
    def _stage_is_done(job: JobState, stage: str) -> bool:
        completed = set(job.completed_stages)
        return any(
            marker in completed
            for marker in _STAGE_MARKERS.get(stage, (stage,))
        )

    @staticmethod
    def _effective_decup_selection(
        spec: StudioRunSpec,
        profile: ChannelProfile,
    ) -> tuple[StudioDecupEngine, DecupProfile]:
        fields_set = spec.model_fields_set
        engine: StudioDecupEngine = (
            spec.decup_engine
            if "decup_engine" in fields_set
            else profile.decup_engine
        )
        if spec.mode == "short_standalone" and "decup_profile" not in fields_set:
            return engine, "aggressive"
        decup_profile = (
            spec.decup_profile
            if "decup_profile" in fields_set
            else profile.decup_profile
        )
        return engine, decup_profile

    @staticmethod
    def _primary_input(inputs: Sequence[MediaInputSpec]) -> MediaInputSpec:
        role_order = ("a_roll", "audio_narrator", "screen", "b_roll_source")
        for role in role_order:
            for item in inputs:
                if item.role != role:
                    continue
                try:
                    suffix = Path(str(item.path)).suffix.lower()
                except (TypeError, ValueError):
                    suffix = ""
                if suffix in _VIDEO_EXTENSIONS:
                    return item
        for role in role_order:
            for item in inputs:
                if item.role == role:
                    return item
        return inputs[0]

    @staticmethod
    def _abs_input_path(raw: Path | str) -> Path:
        path = Path(raw).expanduser()
        if not path.is_absolute():
            path = Path.cwd() / path
        return path.resolve()

    def _combined_fingerprint(self, inputs: Sequence[MediaInputSpec]) -> str:
        if len(inputs) <= 1:
            path = self._abs_input_path(inputs[0].path) if inputs else Path("")
            return compute_video_fingerprint(path) if path.is_file() else ""
        parts: list[str] = []
        for item in inputs:
            path = self._abs_input_path(item.path)
            try:
                digest = compute_video_fingerprint(path)
            except OSError:
                digest = "missing"
            parts.append(f"{item.role}:{digest}")
        return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()

    @staticmethod
    def _resume_file_ready(path: Path) -> bool:
        try:
            return path.is_file() and path.stat().st_size > 0
        except OSError:
            return False

    @classmethod
    def _resolve_job_file(cls, job_path: Path, raw: str) -> Path | None:
        if not raw:
            return None
        path = Path(raw).expanduser()
        if not path.is_absolute():
            path = job_path.parent / path
        if not cls._resume_file_ready(path):
            return None
        return path.resolve()

    @staticmethod
    def _resolve_payload_path(
        raw: str,
        *,
        job_path: Path,
        output_dir: Path,
    ) -> Path | None:
        if not raw:
            return None
        path = Path(str(raw)).expanduser()
        if path.is_absolute():
            return path.resolve() if path.is_file() else None
        for base in (output_dir, job_path.parent, Path.cwd()):
            candidate = base / path
            if candidate.is_file():
                return candidate.resolve()
        return None

    def _load_manifest(self, manifest_path: Path) -> StageManifest | None:
        if not manifest_path.is_file():
            return None
        try:
            return read_json_model(manifest_path, StageManifest)
        except (OSError, ValueError, ValidationError):
            return None

    def _manifest_path_for_job(
        self,
        job: JobState,
        job_path: Path,
        output_dir: Path,
        layout: Any,
        stage: str,
    ) -> Path:
        raw = job.manifests.get(stage)
        if raw:
            resolved = self._resolve_payload_path(
                raw,
                job_path=job_path,
                output_dir=output_dir,
            )
            if resolved is not None:
                return resolved
            path = Path(raw).expanduser()
            if not path.is_absolute():
                path = output_dir / path
            return path
        return layout.manifests_dir / f"{stage}.json"

    def _manifest_for_job(
        self,
        job: JobState,
        job_path: Path,
        stage: str,
    ) -> StageManifest | None:
        raw = job.manifests.get(stage)
        if not raw:
            return None
        resolved = self._resolve_job_file(job_path, raw)
        if resolved is None:
            return None
        return self._load_manifest(resolved)

    def _load_base_timeline(
        self,
        job: JobState,
        job_path: Path,
    ) -> BaseTimeline | None:
        if not job.base_timeline_path:
            return None
        resolved = self._resolve_job_file(job_path, job.base_timeline_path)
        if resolved is None:
            return None
        try:
            return read_json_model(resolved, BaseTimeline)
        except (OSError, ValueError, ValidationError):
            return None

    def _load_transcript_from_job(
        self,
        job: JobState,
        job_path: Path,
    ) -> EditedTranscript | None:
        if not job.edited_transcript_path:
            return None
        resolved = self._resolve_job_file(job_path, job.edited_transcript_path)
        if resolved is None:
            return None
        try:
            return read_json_model(resolved, EditedTranscript)
        except (OSError, ValueError, ValidationError):
            return None

    def _job_duration(
        self,
        job: JobState,
        job_path: Path,
        base: BaseTimeline | None,
    ) -> float:
        transcript = self._load_transcript_from_job(job, job_path)
        if transcript is not None and transcript.edited_duration_sec > 0:
            return float(transcript.edited_duration_sec)
        if base is not None and base.edited_duration_sec > 0:
            return float(base.edited_duration_sec)
        return 1.0

    def _find_existing_job_path(
        self,
        output_dir: Path,
        layout: Any,
        stem: str,
    ) -> Path | None:
        state_file = layout.state_dir / "studio_state.json"
        if state_file.is_file():
            try:
                payload = json.loads(state_file.read_text(encoding="utf-8-sig"))
            except (OSError, ValueError, json.JSONDecodeError):
                payload = {}
            if isinstance(payload, dict):
                raw = str(payload.get("job_state_path") or "")
                if raw:
                    candidate = Path(raw).expanduser()
                    if not candidate.is_absolute():
                        candidate = output_dir / candidate
                    if candidate.is_file():
                        return candidate.resolve()
        candidates = [
            layout.state_dir / f"{stem}_job_state.json",
            layout.state_dir / "job_state.json",
            output_dir / f"{stem}_job_state.json",
        ]
        for candidate in candidates:
            if candidate.is_file():
                return candidate.resolve()
        globbed = sorted(layout.state_dir.glob("*_job_state.json"))
        if len(globbed) == 1:
            return globbed[0].resolve()
        return None

    # ------------------------------------------------------------------
    # Run summary (strict compact artifact)
    # ------------------------------------------------------------------
    def _summary_counts(
        self,
        report: StudioRunReport,
        *,
        layout: Any = None,
        job: JobState | None = None,
        job_path: Path | None = None,
    ) -> dict[str, int]:
        artifacts = (
            report.artifacts
            if isinstance(report.artifacts, Mapping)
            else {}
        )
        counts = {key: 0 for key in _SUMMARY_COUNT_KEYS}
        state_dir = (
            Path(layout.state_dir)
            if layout is not None and getattr(layout, "state_dir", None)
            else None
        )
        manifests_dir = (
            Path(layout.manifests_dir)
            if layout is not None
            and getattr(layout, "manifests_dir", None)
            else None
        )
        decup_payload = artifacts.get("decup")
        metrics = (
            decup_payload.get("metrics")
            if isinstance(decup_payload, Mapping)
            else None
        )
        cuts = 0
        if isinstance(metrics, Mapping):
            for key in ("clip_count", "segment_count", "cut_count"):
                raw = metrics.get(key)
                if isinstance(raw, (int, float)) and not isinstance(raw, bool):
                    cuts = int(raw)
                    break
        if cuts <= 0 and job is not None and job_path is not None:
            transcript = self._load_transcript_from_job(job, job_path)
            if transcript is not None:
                cuts = len(transcript.sentences)
        counts["cuts"] = max(0, cuts)

        placements = (
            _read_json_list(state_dir / "broll_items.json")
            if state_dir is not None
            else None
        )
        if placements is not None:
            for entry in placements:
                if not isinstance(entry, Mapping):
                    continue
                if _placement_is_vault(entry):
                    counts["broll_vault"] += 1
                else:
                    counts["broll_external"] += 1
        else:
            manifest = (
                self._manifest_for_job(job, job_path, "broll")
                if job is not None and job_path is not None
                else None
            )
            if manifest is None and manifests_dir is not None:
                manifest = self._load_manifest(manifests_dir / "broll.json")
            if manifest is not None:
                for asset in manifest.assets:
                    meta = asset.meta if isinstance(asset.meta, Mapping) else {}
                    is_vault = meta.get("use_vault_broll") is True
                    raw_id = meta.get("vault_asset_id")
                    if (
                        isinstance(raw_id, (int, float))
                        and not isinstance(raw_id, bool)
                        and int(raw_id) > 0
                    ):
                        is_vault = True
                    if _summary_provider_is_vault(asset.provider):
                        is_vault = True
                    if is_vault:
                        counts["broll_vault"] += 1
                    else:
                        counts["broll_external"] += 1
            else:
                broll_artifact = artifacts.get("broll")
                if isinstance(broll_artifact, Mapping):
                    raw_count = broll_artifact.get("placement_count")
                    if isinstance(raw_count, (int, float)) and not isinstance(
                        raw_count, bool
                    ):
                        counts["broll_vault"] = max(0, int(raw_count))

        motion_items = (
            _read_json_list(state_dir / "motion_items.json")
            if state_dir is not None
            else None
        )
        if motion_items is not None:
            counts["mograph"] = len(motion_items)
        else:
            mograph_artifact = artifacts.get("mograph")
            raw_count = (
                mograph_artifact.get("placement_count")
                if isinstance(mograph_artifact, Mapping)
                else None
            )
            if isinstance(raw_count, (int, float)) and not isinstance(
                raw_count, bool
            ):
                counts["mograph"] = max(0, int(raw_count))
            else:
                manifest = (
                    self._manifest_for_job(job, job_path, "motion")
                    if job is not None and job_path is not None
                    else None
                )
                if manifest is None and manifests_dir is not None:
                    manifest = self._load_manifest(manifests_dir / "motion.json")
                if manifest is not None:
                    counts["mograph"] = len(manifest.assets)

        captions_artifact = artifacts.get("captions")
        raw_chunks = (
            captions_artifact.get("chunk_count")
            if isinstance(captions_artifact, Mapping)
            else None
        )
        chunks: int | None = None
        if isinstance(raw_chunks, (int, float)) and not isinstance(
            raw_chunks, bool
        ):
            chunks = max(0, int(raw_chunks))
        if chunks is None and state_dir is not None:
            metrics_path = state_dir / "run_metrics.json"
            try:
                metrics_payload = json.loads(
                    metrics_path.read_text(encoding="utf-8-sig")
                )
            except (OSError, ValueError, json.JSONDecodeError):
                metrics_payload = None
            if isinstance(metrics_payload, Mapping):
                stages = metrics_payload.get("stages")
                caps = (
                    stages.get("captions")
                    if isinstance(stages, Mapping)
                    else None
                )
                last_meta = (
                    caps.get("last_meta") if isinstance(caps, Mapping) else None
                )
                raw = (
                    last_meta.get("chunks")
                    if isinstance(last_meta, Mapping)
                    else None
                )
                if isinstance(raw, (int, float)) and not isinstance(raw, bool):
                    chunks = max(0, int(raw))
        if chunks is None:
            manifest = (
                self._manifest_for_job(job, job_path, "captions")
                if job is not None and job_path is not None
                else None
            )
            if manifest is None and manifests_dir is not None:
                manifest = self._load_manifest(manifests_dir / "captions.json")
            chunks = len(manifest.assets) if manifest is not None else 0
        counts["captions_chunks"] = chunks

        audio_manifest: StageManifest | None = None
        audio_manifest_loaded = False
        for key, file_name, kind in (
            ("sfx", "audio_sfx.json", "sfx"),
            ("music", "audio_music.json", "music"),
        ):
            entries = (
                _read_json_list(state_dir / file_name)
                if state_dir is not None
                else None
            )
            if entries is not None:
                counts[key] = len(entries)
                continue
            audio_artifact = artifacts.get("audio")
            raw_count = (
                audio_artifact.get(f"{key}_count")
                if isinstance(audio_artifact, Mapping)
                else None
            )
            if isinstance(raw_count, (int, float)) and not isinstance(
                raw_count, bool
            ):
                counts[key] = max(0, int(raw_count))
                continue
            if not audio_manifest_loaded:
                audio_manifest = (
                    self._manifest_for_job(job, job_path, "audio")
                    if job is not None and job_path is not None
                    else None
                )
                if audio_manifest is None and manifests_dir is not None:
                    audio_manifest = self._load_manifest(
                        manifests_dir / "audio.json"
                    )
                audio_manifest_loaded = True
            if audio_manifest is not None:
                counts[key] = sum(
                    1 for asset in audio_manifest.assets if asset.kind == kind
                )
        return counts

    def _effective_validation_payload(
        self,
        report: StudioRunReport,
        *,
        job_path: Path | None,
    ) -> dict[str, Any] | None:
        if (
            isinstance(report.validation, Mapping)
            and "ok" in report.validation
        ):
            normalized, _changed = _normalize_validation_payload(
                report.validation
            )
            return normalized
        artifact = _load_final_validation_artifact(report)
        if artifact is not None:
            normalized, _changed = _normalize_validation_payload(artifact)
            return normalized
        if isinstance(report.validation, Mapping) and report.validation:
            normalized, _changed = _normalize_validation_payload(
                report.validation
            )
            return normalized
        if "finalize" not in report.stages_completed:
            return None
        artifacts = (
            report.artifacts
            if isinstance(report.artifacts, Mapping)
            else {}
        )
        final_raw = str(report.final_kdenlive_path or "").strip()
        if not final_raw:
            final_raw = str(artifacts.get("kdenlive_path") or "").strip()
        if not final_raw or job_path is None or not job_path.is_file():
            return None
        final_path = Path(final_raw).expanduser()
        if not final_path.is_file():
            return None
        out_dir = (
            Path(report.output_dir).expanduser()
            if report.output_dir
            else final_path.parent
        )
        try:
            validation = validate_final_project(
                final_path,
                job_path,
                output_dir=out_dir,
                require_zero_mp4=True,
                write_reports=False,
                strict_editorial=False,
            )
        except Exception:  # noqa: BLE001 - summary keeps last valid payload
            return None
        normalized, _changed = _normalize_validation_payload(validation)
        return normalized

    def _write_run_summary(
        self,
        report: StudioRunReport,
        *,
        layout: Any = None,
        job: JobState | None = None,
        job_path: Path | None = None,
    ) -> str:
        if not report.output_dir:
            return ""
        effective_validation = self._effective_validation_payload(
            report,
            job_path=job_path,
        )
        if effective_validation is not None:
            report.validation = effective_validation
        validation_ok, validation_errors = _report_validation_fields(
            report
        )
        counts = self._summary_counts(
            report,
            layout=layout,
            job=job,
            job_path=job_path,
        )
        summary = _build_run_summary(
            report,
            counts=counts,
            timings=dict(report.timings_sec),
            cache_stats=_report_cache_stats(report),
            validation_ok=validation_ok,
            validation_errors=validation_errors,
        )
        path = Path(report.output_dir).expanduser().resolve() / "run_summary.json"
        write_json_atomic(path, summary)
        report.run_summary_path = str(path.resolve())
        return report.run_summary_path

    def _write_batch_run_summary(
        self,
        report: StudioRunReport,
        root: Path,
    ) -> str:
        summaries: list[RunSummary] = []
        for item in report.items:
            summary_path = (
                Path(item.run_summary_path)
                if item.run_summary_path
                else (
                    Path(item.output_dir) / "run_summary.json"
                    if item.output_dir
                    else None
                )
            )
            if summary_path is None:
                continue
            loaded = _load_run_summary(summary_path)
            if loaded is not None:
                summaries.append(loaded)
        counts, timings, validation_ok, validation_errors, item_warnings = (
            _aggregate_run_summaries(summaries)
        )
        if not summaries:
            counts = {key: 0 for key in _SUMMARY_COUNT_KEYS}
            timings = {}
            validation_ok = False
            validation_errors = []
            item_warnings = []
        timings["total"] = round(float(report.elapsed_sec), 3)
        warnings = _dedupe_prefixed_warnings(
            [*report.warnings, *item_warnings]
        )
        summary = _build_run_summary(
            report,
            counts=counts,
            timings=timings,
            cache_stats=_aggregate_cache_stats_summaries(summaries),
            validation_ok=validation_ok if summaries else False,
            validation_errors=validation_errors,
            warnings=warnings,
        )
        path = Path(root).expanduser().resolve() / "run_summary.json"
        write_json_atomic(path, summary)
        report.run_summary_path = str(path.resolve())
        return report.run_summary_path

    def _persist_run_state(
        self,
        output_dir: Path,
        layout: Any,
        spec: StudioRunSpec,
        report: StudioRunReport,
        current_job_path: Path | None,
    ) -> None:
        report_warnings = _summary_warnings_for_report(report)
        payload = {
            "schema_version": 1,
            "run_id": report.run_id,
            "mode": spec.mode,
            "inputs": [item.model_dump(mode="json") for item in spec.inputs],
            "decup_engine": report.decup_engine,
            "decup_profile": report.decup_profile,
            "channel_profile": report.channel_profile,
            "job_state_path": str(current_job_path) if current_job_path else "",
            "cache_key": report.cache_key,
            "cache_hit": report.cache_hit,
            "cache_dir": report.cache_dir,
            "stages_completed": report.stages_completed,
            "stages_skipped": report.stages_skipped,
            "stages_reused": report.stages_reused,
            "stages_executed": report.stages_executed,
            "stages_failed": report.stages_failed,
            "edit_plan_hash": self._edit_plan_hash(layout),
            "errors": report.errors,
            "warnings": report_warnings,
            "updated_at_utc": _utc_now(),
        }
        write_json_atomic(layout.state_dir / "studio_state.json", payload)
        if report.errors or report.stages_completed:
            write_json_atomic(
                layout.state_dir / "studio_run_report.json",
                report.model_copy(update={"warnings": report_warnings}),
            )
        _ = output_dir

    @staticmethod
    def _hydrate_report_from_job(
        report: StudioRunReport,
        job: JobState,
        job_path: Path,
    ) -> None:
        report.job_state_path = str(job_path)
        report.manifests = dict(job.manifests)
        if report.decup_engine != "ab":
            report.decup_engine = job.decup_engine
        report.channel_profile = job.channel_profile or report.channel_profile
        if job.kdenlive_path:
            report.final_kdenlive_path = job.kdenlive_path
        if job.safe_area is not None:
            report.artifacts["safe_area"] = job.safe_area.model_dump(mode="json")

    @staticmethod
    def _stage_error(stage: str, exc: BaseException) -> dict[str, Any]:
        if isinstance(exc, StageFailure):
            error: dict[str, Any] = {
                "stage": exc.stage,
                "code": exc.code,
                "error_code": exc.code,
                "message": exc.message,
            }
            if exc.details:
                error["details"] = exc.details
                for key in (
                    "timeout_sec",
                    "stage_timeout_sec",
                    "free_gb",
                    "required_gb",
                ):
                    if key in exc.details:
                        error[key] = exc.details[key]
                fix_hint = str(exc.details.get("fix_hint") or "")
                if fix_hint:
                    error["fix_hint"] = fix_hint
            return error
        if isinstance(exc, _cli_bridge.WorkerBridgeError):
            code = str(getattr(exc, "code", "") or "worker_failed")
            worker_error = str(getattr(exc, "worker_error", "") or "")
            detail = worker_error or str(exc)
            return {
                "stage": stage,
                "code": code,
                "error_code": code,
                "message": str(exc),
                "error": detail,
                "error_detail": detail,
                "worker_error_code": str(
                    getattr(exc, "worker_error_code", "") or code
                ),
                "fix_hint": str(getattr(exc, "fix_hint", "") or ""),
                "returncode": getattr(exc, "returncode", None),
                "stdout_tail": str(getattr(exc, "stdout_tail", "") or ""),
                "stderr_tail": str(getattr(exc, "stderr_tail", "") or ""),
            }
        return {
            "stage": stage,
            "code": type(exc).__name__,
            "message": str(exc),
        }


def _probe_duration_seconds(video: Path) -> float | None:
    try:
        probe = probe_media(video)
    except Exception:  # noqa: BLE001 - duration is optional metadata
        return None
    duration = float(getattr(probe, "duration_sec", 0.0) or 0.0)
    return duration if duration > 0.0 else None


def run_studio(
    spec: StudioRunSpec,
    *,
    output_dir: Path | str | None = None,
    runner: WorkerRunner | None = None,
    workspace_root: Path | str | None = None,
    timeout_sec: float = 1800.0,
    resume: bool = False,
    quiet: bool = False,
) -> StudioRunReport:
    """Convenience function: run ``spec`` with a fresh ``StudioRunner``."""
    studio = StudioRunner(
        workspace_root=workspace_root,
        worker_runner=runner,
        timeout_sec=timeout_sec,
    )
    return studio.run(
        spec,
        output_dir=output_dir,
        resume=resume,
        quiet=quiet,
    )


def run_plan_only(
    spec: StudioRunSpec,
    *,
    output_dir: Path | str | None = None,
    runner: WorkerRunner | None = None,
    workspace_root: Path | str | None = None,
    timeout_sec: float = 1800.0,
    resume: bool = False,
    quiet: bool = False,
) -> StudioRunReport:
    """Convenience function: run only decup + plan stages."""
    studio = StudioRunner(
        workspace_root=workspace_root,
        worker_runner=runner,
        timeout_sec=timeout_sec,
    )
    return studio.run_plan_only(
        spec,
        output_dir=output_dir,
        resume=resume,
        quiet=quiet,
    )


run_studio_spec = run_studio


def run_batch(
    spec: StudioRunSpec,
    *,
    output_dir: Path | str | None = None,
    runner: WorkerRunner | None = None,
    workspace_root: Path | str | None = None,
    resume: bool = False,
    quiet: bool = False,
) -> StudioRunReport:
    batch_spec = spec if spec.mode == "batch_independent" else spec.model_copy(
        update={"mode": "batch_independent"}
    )
    return run_studio(
        batch_spec,
        output_dir=output_dir,
        runner=runner,
        workspace_root=workspace_root,
        resume=resume,
        quiet=quiet,
    )


def compare_decup(
    video_path: Path | str,
    output_dir: Path | str,
    *,
    decup_profile: DecupProfile = "balanced",
    channel_profile: str = "default",
    aspect_preset: str = "landscape_16_9",
    auto_approve_clean: bool = False,
    decup_max_attempts: int = 4,
    shared_cache_dir: str | Path | None = None,
    runner: WorkerRunner | None = None,
    workspace_root: Path | str | None = None,
    golden_json: str | Path | None = None,
) -> dict[str, Any]:
    studio = StudioRunner(
        workspace_root=workspace_root,
        worker_runner=runner,
    )
    return studio.compare_decup(
        video_path,
        output_dir,
        decup_profile=decup_profile,
        channel_profile=channel_profile,
        decup_max_attempts=decup_max_attempts,
        shared_cache_dir=shared_cache_dir,
        aspect_preset=aspect_preset,
        auto_approve_clean=auto_approve_clean,
        golden_json=golden_json,
    )


def health(
    *,
    workspace_root: Path | str | None = None,
    runner: WorkerRunner | None = None,
    include_workers: bool = True,
) -> dict[str, Any]:
    studio = StudioRunner(
        workspace_root=workspace_root,
        worker_runner=runner,
    )
    return studio.health(include_workers=include_workers)


def run_doctor(
    *,
    workspace_root: Path | str | None = None,
    runner: WorkerRunner | None = None,
    data_dir: str = "",
    timeout_sec: float = 60.0,
) -> dict[str, Any]:
    """Run the objective pre-flight doctor for environment, engines and Vault."""
    studio = StudioRunner(
        workspace_root=workspace_root,
        worker_runner=runner,
        timeout_sec=timeout_sec,
    )
    return studio.doctor(data_dir=data_dir)


__all__ = [
    "StageFailure",
    "StudioRunner",
    "WorkerRunner",
    "compare_decup",
    "default_workspace_root",
    "health",
    "refresh_run_summary",
    "run_batch",
    "run_doctor",
    "run_plan_only",
    "run_studio",
    "run_studio_spec",
]
