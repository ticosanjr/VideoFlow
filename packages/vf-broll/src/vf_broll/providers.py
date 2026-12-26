"""Free B-roll provider cascade with keyless fallbacks and safe downloads."""

from __future__ import annotations

import concurrent.futures
import hashlib
import html
import json
import math
import os
import re
import shutil
import threading
import time
import unicodedata
from collections.abc import Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from pathlib import Path
from typing import Any, Literal
from urllib.parse import quote
from uuid import uuid4

import httpx
from PIL import Image, UnidentifiedImageError
from vf_core.approved_media import list_approved_media
from vf_core.env import load_workspace_env
from vf_core.ffmpeg import CoreMediaError, probe_media
from vf_core.transcript import fold_text as _fold
from vf_core.video_cache import (
    is_shared_cache_disabled,
    resolve_shared_media_pool,
)
from vf_core.workspace import SearchCache, resolve_shared_cache_dir

from . import vault_adapter
from .models import BrollCandidate
from .slot_selector import (
    _FALLBACK_QUERIES,
    _GENERIC_BANNED_FOLDED,
    _scene_for_folded,
    sanitize_search_query_en,
)
from .source_slicer import slice_broll_source

USER_AGENT = "VFStudio/2.0 (https://github.com/ticosanjr/vf-studio; contact@bernardes.ai) httpx"
_DEFAULT_MAX_VIDEO_BYTES = 25 * 1024 * 1024
MAX_VIDEO_BYTES = _DEFAULT_MAX_VIDEO_BYTES
MAX_DOWNLOAD_BYTES = _DEFAULT_MAX_VIDEO_BYTES
MAX_IMAGE_DOWNLOAD_BYTES = 25 * 1024 * 1024
MAX_SEARCH_LIMIT = 100
MAX_BATCH_WORKERS = 16
_DOWNLOAD_CHUNK_BYTES = 65536
MAX_VIDEO_DURATION_SEC = 180.0
_SECRET_ENV_VARS = (
    "PIXABAY_API_KEY",
    "PEXELS_API_KEY",
    "UNSPLASH_ACCESS_KEY",
    "COVERR_API_KEY",
)
_SECRET_QUERY_PARAM_RE = re.compile(
    r"(?i)([?&](?:api_key|apikey|access_token|client_id|token|key)=)"
    r"([^&#\s\"'<>]+)"
)
_CATALOG_LOCK = threading.Lock()
_DEFAULT_THREAD_POOL_EXECUTOR = ThreadPoolExecutor


def _thread_pool_executor_class() -> type[Any]:
    module_cls = ThreadPoolExecutor
    if module_cls is not _DEFAULT_THREAD_POOL_EXECUTOR:
        return module_cls
    std_cls = concurrent.futures.ThreadPoolExecutor
    if std_cls is not _DEFAULT_THREAD_POOL_EXECUTOR:
        return std_cls
    return module_cls


def _max_video_bytes_limit() -> int:
    if MAX_DOWNLOAD_BYTES != _DEFAULT_MAX_VIDEO_BYTES:
        return int(MAX_DOWNLOAD_BYTES)
    return int(MAX_VIDEO_BYTES)


def _clamp_external_limit(limit: int) -> int:
    return max(0, min(int(limit), MAX_SEARCH_LIMIT))


def _sanitize_error_text(text: str) -> str:
    cleaned = _SECRET_QUERY_PARAM_RE.sub(r"\1***", str(text or ""))
    for env_name in _SECRET_ENV_VARS:
        secret = os.environ.get(env_name, "")
        if secret:
            cleaned = cleaned.replace(secret, "***")
    return cleaned


def _search_page_size(limit: int) -> int:
    requested = max(1, min(int(limit), MAX_SEARCH_LIMIT))
    if requested >= 6:
        return min(MAX_SEARCH_LIMIT, max(12, requested * 2))
    return requested


_UNSAFE_CONTENT_TERMS = (
    "shooting",
    "gunman",
    "murder",
    "homicide",
    "assassination",
    "massacre",
    "terrorist",
    "dead body",
    "corpse",
    "gore",
    "bloodshed",
    "cctv crime",
    "nsfw",
    "porn",
    "xxx",
    "nude",
    "naked",
    "prostitution",
    "red light district",
    "strip club",
    "execution",
    "suicide",
)
ARCHIVE_MAX_VIDEO_BYTES = MAX_VIDEO_BYTES
HTTP_TIMEOUT_SEC = 10.0
MAX_REQUEST_TIMEOUT_SEC = 12.0
DEFAULT_BATCH_TIMEOUT_SEC = 45.0
DARK_FULL_COVER_MAX_SLICES_PER_VIDEO = 4
DEFAULT_BROLL_POOL_ENV = "VF_BROLL_POOL_DIR"


def default_broll_pool_dir() -> Path:
    """Persistent shared B-roll pool (``$VF_BROLL_POOL_DIR`` or home)."""
    raw = os.environ.get(DEFAULT_BROLL_POOL_ENV, "").strip()
    if raw:
        return Path(raw).expanduser()
    return Path.home() / ".vf-studio" / "pool"
MIN_LONG_SIDE = 960
MIN_VIDEO_LONG_SIDE = 960
_SPACE_QUERY_TERMS = (
    "space",
    "nasa",
    "orbit",
    "satellite",
    "mars",
    "moon",
    "planet",
    "galaxy",
    "rocket",
    "astronaut",
    "earth",
    "solar",
    "cosmos",
    "iss",
    "telescope",
)
SearchKind = Literal["any", "video", "image"]
Orientation = Literal["landscape", "portrait", "any"]
VaultSourceMode = Literal[
    "vault_first",
    "vault_only",
    "online_only",
    "auto",
    "approved_only",
]

VIDEO_EXTENSIONS = {".mp4", ".webm", ".mov", ".m4v"}
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}
_OPENVERSE_LICENSES = ("cc0", "pdm", "by", "by-sa")
_WIKIMEDIA_API = "https://commons.wikimedia.org/w/api.php"
RETRY_STATUS_CODES = frozenset({429, 500, 502, 503, 504})
RETRY_DELAYS = (0.4, 1.2)
_RATE_LIMIT_THRESHOLD = 3
_KEYLESS_RATE_LIMIT_PROVIDERS = frozenset({"openverse", "wikimedia"})
_MAX_BATCH_WARNINGS = 25


_CIRCUIT_FAILURE_THRESHOLD = 2

DARK_BROLL_INSUFFICIENT_ERROR_CODE = "dark_broll_insufficient_real_media"
DARK_BROLL_INSUFFICIENT_FIX_HINT = (
    "Aprove B-rolls no vf-vault ou configure as chaves de API "
    "com videoflow.bat apis."
)

_SYNTHETIC_SOURCE_TYPES = frozenset(
    {"synthetic", "generated", "fixture", "placeholder"}
)
_SYNTHETIC_PATH_MARKERS = (
    "synthetic_fixtures",
    "showcase_fixtures",
    "generated_broll",
    "seed_broll_",
    "vault_clip_",
    "broll_photo_",
    "/seed_media/",
)
_SYNTHETIC_TAG_VALUES = frozenset(
    {"synthetic", "generated", "fixture", "placeholder"}
)
_SYNTHETIC_TITLE_PREFIXES = (
    "showcase seed ",
    "vault showcase ",
    "testsrc",
)


class DarkBrollInsufficientRealMediaError(ValueError):
    """Fail-closed error when Dark B-roll has no valid real media."""

    code = DARK_BROLL_INSUFFICIENT_ERROR_CODE
    error_code = DARK_BROLL_INSUFFICIENT_ERROR_CODE
    fix_hint = DARK_BROLL_INSUFFICIENT_FIX_HINT

    def __init__(self, detail: str = "") -> None:
        self.detail = str(detail or "").strip()
        message = (
            f"{self.code}: {self.detail}" if self.detail else self.code
        )
        super().__init__(message)


def _is_synthetic_tag(tag: object) -> bool:
    normalized = str(tag or "").strip().casefold()
    if not normalized:
        return False
    if normalized in {"tipo:synthetic", "source:synthetic"}:
        return True
    suffix = normalized.split(":", 1)[-1].strip()
    return suffix in _SYNTHETIC_TAG_VALUES


def is_synthetic_media_path(path: object) -> bool:
    """True when a media path explicitly belongs to generated test media."""
    raw = str(path or "").strip().replace("\\", "/")
    if not raw:
        return False
    lowered = f"/{raw.casefold().lstrip('/')}"
    return any(marker in lowered for marker in _SYNTHETIC_PATH_MARKERS)


def is_synthetic_media_metadata(
    *,
    paths: Sequence[object] = (),
    tags: Sequence[object] = (),
    source_type: object = "",
    title: object = "",
) -> bool:
    """Classify explicit synthetic/fixture/placeholder media markers."""
    if (
        str(source_type or "").strip().casefold()
        in _SYNTHETIC_SOURCE_TYPES
    ):
        return True
    if any(is_synthetic_media_path(path) for path in paths):
        return True
    if any(_is_synthetic_tag(tag) for tag in tags):
        return True
    folded_title = str(title or "").strip().casefold()
    if folded_title.startswith(_SYNTHETIC_TITLE_PREFIXES):
        return True
    return "testsrc" in folded_title or "test pattern" in folded_title


def _raw_vault_item_is_synthetic(item: Mapping[str, Any]) -> bool:
    source_type = (
        item.get("source_type")
        or item.get("origin")
        or item.get("media_origin")
        or ""
    )
    if (
        str(source_type).strip().casefold()
        in _SYNTHETIC_SOURCE_TYPES
    ):
        return True
    for key in (
        "is_synthetic",
        "synthetic",
        "is_generated",
        "generated",
        "is_fixture",
        "fixture",
    ):
        if item.get(key) is True:
            return True
    raw_tags = item.get("tags")
    tags = (
        list(raw_tags)
        if isinstance(raw_tags, (list, tuple))
        else ([raw_tags] if raw_tags else [])
    )
    paths = [
        item.get(key)
        for key in (
            "file_path",
            "local_path",
            "path",
            "source_url",
            "url",
        )
        if item.get(key)
    ]
    return is_synthetic_media_metadata(
        paths=paths,
        tags=tags,
        source_type=source_type,
        title=item.get("title") or item.get("name") or "",
    )


def is_synthetic_media_candidate(candidate: BrollCandidate) -> bool:
    """True when a candidate is synthetic/fixture/placeholder media."""
    paths = [
        candidate.local_path,
        candidate.download_url,
        candidate.source_url,
    ]
    return is_synthetic_media_metadata(
        paths=paths,
        tags=candidate.tags,
        title=candidate.title,
    )


class _RateLimitBreaker:
    """Session circuit breaker keyed by provider (legacy) or (provider, kind)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._counts: dict[str, int] = {}
        self._open: set[str] = set()
        self._warned: set[str] = set()
        self._kind_failures: dict[tuple[str, str], int] = {}
        self._open_kinds: set[tuple[str, str]] = set()
        self._warned_kinds: set[tuple[str, str]] = set()
        self._inflight_kinds: dict[tuple[str, str], int] = {}

    def is_open(
        self,
        provider: str,
        kind: str | None = None,
    ) -> bool:
        with self._lock:
            if kind is None:
                return provider in self._open
            key = (provider, str(kind))
            return key in self._open_kinds or provider in self._open

    def begin_attempt(self, provider: str, kind: str) -> bool:
        with self._lock:
            key = (provider, str(kind))
            if key in self._open_kinds or provider in self._open:
                return False
            failures = self._kind_failures.get(key, 0)
            if failures >= _CIRCUIT_FAILURE_THRESHOLD:
                return False
            if failures == 0:
                return True
            inflight = self._inflight_kinds.get(key, 0)
            if failures + inflight >= _CIRCUIT_FAILURE_THRESHOLD:
                return False
            self._inflight_kinds[key] = inflight + 1
            return True

    def end_attempt(
        self,
        provider: str,
        kind: str,
        *,
        success: bool,
        open_immediately: bool = False,
    ) -> tuple[bool, bool]:
        """Finish one provider query; return (opened, first_open_warning)."""
        with self._lock:
            key = (provider, str(kind))
            inflight = self._inflight_kinds.get(key, 0)
            if inflight <= 1:
                self._inflight_kinds.pop(key, None)
            elif inflight > 1:
                self._inflight_kinds[key] = inflight - 1
            if success:
                self._kind_failures[key] = 0
                return False, False
            failures = self._kind_failures.get(key, 0) + 1
            if open_immediately:
                failures = max(failures, _CIRCUIT_FAILURE_THRESHOLD)
            self._kind_failures[key] = failures
            opened_now = failures >= _CIRCUIT_FAILURE_THRESHOLD
            if opened_now:
                self._open_kinds.add(key)
            warned_now = False
            if opened_now and key not in self._warned_kinds:
                self._warned_kinds.add(key)
                warned_now = True
            return opened_now, warned_now

    def _register_rate_limit(
        self,
        provider: str,
        kind: str | None = None,
    ) -> bool:
        with self._lock:
            if kind is not None:
                key = (provider, str(kind))
                failures = self._kind_failures.get(key, 0) + 1
                self._kind_failures[key] = failures
                if failures >= _CIRCUIT_FAILURE_THRESHOLD:
                    self._open_kinds.add(key)
                return key in self._open_kinds
            self._counts[provider] = self._counts.get(provider, 0) + 1
            threshold = (
                1
                if provider in _KEYLESS_RATE_LIMIT_PROVIDERS
                else _RATE_LIMIT_THRESHOLD
            )
            if self._counts[provider] >= threshold:
                self._open.add(provider)
            return provider in self._open

    def record_rate_limit(
        self,
        provider: str,
        kind: str | None = None,
    ) -> bool:
        """Count one 429 opening; True only once when opening warning."""
        with self._lock:
            if kind is not None:
                key = (provider, str(kind))
                failures = self._kind_failures.get(key, 0) + 1
                self._kind_failures[key] = failures
                if failures >= _CIRCUIT_FAILURE_THRESHOLD:
                    self._open_kinds.add(key)
                if (
                    key in self._open_kinds
                    and key not in self._warned_kinds
                ):
                    self._warned_kinds.add(key)
                    return True
                return False
            self._counts[provider] = self._counts.get(provider, 0) + 1
            threshold = (
                1
                if provider in _KEYLESS_RATE_LIMIT_PROVIDERS
                else _RATE_LIMIT_THRESHOLD
            )
            if self._counts[provider] >= threshold:
                self._open.add(provider)
            if provider in self._open and provider not in self._warned:
                self._warned.add(provider)
                return True
            return False


def _is_rate_limit_error(exc: BaseException) -> bool:
    response = getattr(exc, "response", None)
    return bool(
        isinstance(exc, httpx.HTTPStatusError)
        and response is not None
        and response.status_code == 429
    )


def _cap_batch_warnings(warnings: Sequence[str]) -> list[str]:
    """Deduplicate (order-preserving) and cap batch warnings at 25."""
    unique = list(dict.fromkeys(warnings))
    if len(unique) <= _MAX_BATCH_WARNINGS:
        return unique
    return unique[: _MAX_BATCH_WARNINGS - 1] + ["warnings_truncated_count"]


_FILTER_CATEGORY_KEYS = (
    "low_relevance_match",
    "negative_mismatch_filtered",
    "image_below_hd_resolution",
    "low_resolution_rejected",
    "video_too_large_skipped",
    "video_too_long",
    "synthetic_media_filtered",
    "duplicate_candidate_excluded",
)


def _new_filter_stats() -> dict[str, Any]:
    counts = {key: 0 for key in _FILTER_CATEGORY_KEYS}
    stats: dict[str, Any] = {
        "total": 0,
        "counts": dict(counts),
        "by_provider": {},
        "by_query": {},
    }
    stats.update(counts)
    return stats


def _ensure_filter_stats(stats: dict[str, Any]) -> dict[str, Any]:
    counts = stats.get("counts")
    if not isinstance(counts, dict):
        counts = {}
        stats["counts"] = counts
    for key in _FILTER_CATEGORY_KEYS:
        value = stats.get(key, counts.get(key, 0))
        try:
            count = max(0, int(value or 0))
        except (TypeError, ValueError):
            count = 0
        counts[key] = count
        stats[key] = count
    if not isinstance(stats.get("by_provider"), dict):
        stats["by_provider"] = {}
    if not isinstance(stats.get("by_query"), dict):
        stats["by_query"] = {}
    stats["total"] = sum(int(value or 0) for value in counts.values())
    return stats


def _record_filter_stat(
    stats: dict[str, Any] | None,
    category: str,
    *,
    provider: str = "unknown",
    query: str = "",
    count: int = 1,
    lock: threading.Lock | None = None,
) -> None:
    if stats is None or count <= 0:
        return
    if not isinstance(stats.get("counts"), dict):
        _ensure_filter_stats(stats)
    elif category not in stats.get("counts", {}):
        stats["counts"][category] = 0
        stats[category] = 0

    def _apply() -> None:
        counts = stats.setdefault("counts", {})
        counts[category] = int(counts.get(category, 0)) + int(count)
        stats[category] = counts[category]
        stats["total"] = int(stats.get("total", 0)) + int(count)
        provider_key = str(provider or "unknown")
        by_provider = stats.setdefault("by_provider", {})
        provider_counts = by_provider.setdefault(provider_key, {})
        provider_counts[category] = (
            int(provider_counts.get(category, 0)) + int(count)
        )
        query_key = str(query or "")
        by_query = stats.setdefault("by_query", {})
        query_counts = by_query.setdefault(query_key, {})
        query_counts[category] = (
            int(query_counts.get(category, 0)) + int(count)
        )

    if lock is not None:
        with lock:
            _apply()
    else:
        _apply()


def _merge_filter_stats(
    target: dict[str, Any],
    source: Mapping[str, Any] | None,
) -> dict[str, Any]:
    _ensure_filter_stats(target)
    if not isinstance(source, Mapping):
        return _ensure_filter_stats(target)
    source_counts = source.get("counts")
    if not isinstance(source_counts, Mapping):
        source_counts = {
            key: source.get(key, 0)
            for key in _FILTER_CATEGORY_KEYS
            if source.get(key)
        }
    for category, raw_count in source_counts.items():
        try:
            count = max(0, int(raw_count or 0))
        except (TypeError, ValueError):
            continue
        if count <= 0:
            continue
        category_key = str(category)
        counts = target.setdefault("counts", {})
        counts[category_key] = int(counts.get(category_key, 0)) + count
        target[category_key] = counts[category_key]
        target["total"] = int(target.get("total", 0)) + count
    source_by_provider = source.get("by_provider")
    if isinstance(source_by_provider, Mapping):
        by_provider = target.setdefault("by_provider", {})
        for provider_key, raw_counts in source_by_provider.items():
            if not isinstance(raw_counts, Mapping):
                continue
            target_counts = by_provider.setdefault(str(provider_key), {})
            for category, raw_count in raw_counts.items():
                try:
                    count = max(0, int(raw_count or 0))
                except (TypeError, ValueError):
                    continue
                if count <= 0:
                    continue
                key = str(category)
                target_counts[key] = int(target_counts.get(key, 0)) + count
    source_by_query = source.get("by_query")
    if isinstance(source_by_query, Mapping):
        by_query = target.setdefault("by_query", {})
        for query_key, raw_counts in source_by_query.items():
            if not isinstance(raw_counts, Mapping):
                continue
            target_counts = by_query.setdefault(str(query_key), {})
            for category, raw_count in raw_counts.items():
                try:
                    count = max(0, int(raw_count or 0))
                except (TypeError, ValueError):
                    continue
                if count <= 0:
                    continue
                key = str(category)
                target_counts[key] = int(target_counts.get(key, 0)) + count
    return _ensure_filter_stats(target)


def _write_json_atomic_simple(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    try:
        temporary.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _persist_filter_stats(
    output: Path,
    stats: Mapping[str, Any],
    *,
    queries: Sequence[Any] | None = None,
) -> dict[str, Any]:
    output = Path(output)
    existing_stats: Mapping[str, Any] | None = None
    queries_payload: Any = list(queries or [])
    queries_path = output / "broll_api_queries.json"
    existing_doc: Any = None
    if queries_path.is_file():
        try:
            existing_doc = json.loads(
                queries_path.read_text(encoding="utf-8-sig")
            )
        except (OSError, ValueError):
            existing_doc = None
    if isinstance(existing_doc, Mapping):
        if isinstance(existing_doc.get("filter_stats"), Mapping):
            existing_stats = existing_doc["filter_stats"]
        if queries is None:
            queries_payload = existing_doc.get("queries", [])
    elif isinstance(existing_doc, list):
        queries_payload = existing_doc
    merged = _new_filter_stats()
    _merge_filter_stats(merged, existing_stats)
    _merge_filter_stats(merged, stats)
    merged = _ensure_filter_stats(merged)
    try:
        _write_json_atomic_simple(
            output / "broll_filter_stats.json",
            merged,
        )
        _write_json_atomic_simple(
            output / "cache" / "broll_filter_stats.json",
            merged,
        )
        _write_json_atomic_simple(
            queries_path,
            {
                "queries": queries_payload,
                "filter_stats": merged,
            },
        )
    except OSError:
        pass
    return merged


def load_filter_stats(output_dir: Path | str) -> dict[str, Any]:
    output = Path(output_dir)
    for candidate in (
        output / "cache" / "broll_filter_stats.json",
        output / "broll_filter_stats.json",
    ):
        if not candidate.is_file():
            continue
        try:
            payload = json.loads(candidate.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            continue
        if isinstance(payload, dict):
            return _ensure_filter_stats(payload)
    queries_path = output / "broll_api_queries.json"
    if queries_path.is_file():
        try:
            payload = json.loads(queries_path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            payload = None
        if isinstance(payload, dict) and isinstance(
            payload.get("filter_stats"), dict
        ):
            return _ensure_filter_stats(dict(payload["filter_stats"]))
    return _new_filter_stats()


def _append_zero_valid_filter_warning(
    stats: Mapping[str, Any],
    warnings: list[str],
    *,
    query: str = "",
) -> None:
    counts = stats.get("counts") if isinstance(stats, Mapping) else None
    if not isinstance(counts, Mapping):
        return
    nonzero = {
        str(key): int(value or 0)
        for key, value in counts.items()
        if int(value or 0) > 0
    }
    if not nonzero:
        return
    warning_by_category = {
        "low_relevance_match": "broll_low_relevance_filtered",
        "negative_mismatch_filtered": "broll_negative_mismatch_filtered",
        "video_too_large_skipped": "broll_video_too_large_skipped",
        "video_too_long": "broll_video_too_long_skipped",
    }
    candidate_categories = [
        key for key in nonzero if key in warning_by_category
    ]
    if len(candidate_categories) == 1:
        warning = warning_by_category[candidate_categories[0]]
    elif candidate_categories:
        detail = ",".join(
            f"{key}={nonzero[key]}"
            for key in sorted(candidate_categories)
        )
        warning = f"broll_filters_zeroed_results:{detail}"
    else:
        return
    if warning not in warnings:
        warnings.append(warning)


def providers_status() -> dict[str, Any]:
    """Report optional API keys and the always-available keyless providers."""
    load_workspace_env()
    return {
        "pexels": {
            "configured": bool(os.environ.get("PEXELS_API_KEY")),
            "requires_key": True,
        },
        "pixabay": {
            "configured": bool(os.environ.get("PIXABAY_API_KEY")),
            "requires_key": True,
        },
        "openverse": {
            "configured": True,
            "requires_key": False,
        },
        "wikimedia": {
            "configured": True,
            "requires_key": False,
        },
        "archive": {
            "configured": True,
            "requires_key": False,
        },
        "nasa": {
            "configured": True,
            "requires_key": False,
        },
        "unsplash": {
            "configured": bool(os.environ.get("UNSPLASH_ACCESS_KEY")),
            "requires_key": True,
        },
        "coverr": {
            "configured": bool(os.environ.get("COVERR_API_KEY")),
            "requires_key": True,
        },
        "vf_vault": {
            "configured": vault_adapter.vault_available(),
            "requires_key": False,
        },
    }


def _build_client(
    transport: httpx.BaseTransport | None = None,
) -> httpx.Client:
    return httpx.Client(
        headers={
            "User-Agent": USER_AGENT,
            "Api-User-Agent": USER_AGENT,
        },
        timeout=min(float(HTTP_TIMEOUT_SEC), MAX_REQUEST_TIMEOUT_SEC),
        follow_redirects=True,
        transport=transport,
    )


def _request_with_retry(
    client: httpx.Client,
    url: str,
    *,
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    retry_delays: Sequence[float] | None = None,
    timeout: float | None = None,
    retry_rate_limit: bool = True,
    rate_limit_state: _RateLimitBreaker | None = None,
    provider: str = "",
    rate_limit_kind: str = "",
) -> httpx.Response:
    delays = list(RETRY_DELAYS if retry_delays is None else retry_delays)
    kind_key = str(rate_limit_kind or "").strip()
    if (
        kind_key
        and rate_limit_state is not None
        and provider
    ):
        # Batch circuit-breaker attempts never stack internal retry sleeps;
        # a single provider failure is attributed to the session breaker.
        delays = []
    while True:
        if (
            rate_limit_state is not None
            and provider
            and rate_limit_state.is_open(provider, kind_key or None)
        ):
            request = client.build_request(
                "GET",
                url,
                params=params,
                headers=headers,
            )
            return httpx.Response(429, request=request)
        try:
            request_kwargs: dict[str, Any] = {
                "params": params,
                "headers": headers,
            }
            if timeout is not None:
                request_kwargs["timeout"] = timeout
            response = client.get(url, **request_kwargs)
        except httpx.TimeoutException:
            if not delays:
                raise
            time.sleep(delays.pop(0))
            continue
        if response.status_code == 429:
            if (
                rate_limit_state is not None
                and provider
                and kind_key
            ):
                return response
            if (
                rate_limit_state is not None
                and provider
                and rate_limit_state._register_rate_limit(provider)
            ):
                return response
            if not retry_rate_limit:
                return response
        if response.status_code in RETRY_STATUS_CODES and delays:
            time.sleep(delays.pop(0))
            continue
        return response


def _get_json(
    client: httpx.Client,
    url: str,
    *,
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    retry_delays: Sequence[float] | None = None,
    retry_rate_limit: bool = True,
    rate_limit_state: _RateLimitBreaker | None = None,
    provider: str = "",
    rate_limit_kind: str = "",
) -> Any:
    response = _request_with_retry(
        client,
        url,
        params=params,
        headers=headers,
        retry_delays=retry_delays,
        retry_rate_limit=retry_rate_limit,
        rate_limit_state=rate_limit_state,
        provider=provider,
        rate_limit_kind=rate_limit_kind,
    )
    response.raise_for_status()
    return response.json()


def _orientation_matches(
    width: int,
    height: int,
    orientation: Orientation,
) -> bool:
    if orientation == "any" or width <= 0 or height <= 0:
        return True
    if orientation == "landscape":
        return width >= height
    return height > width


def _safe_stem(value: str) -> str:
    stem = re.sub(r"[^a-zA-Z0-9_-]+", "-", value).strip("-_")
    return (stem or "broll")[:60]


def _clean_source_url(value: object) -> str:
    """Drop truncated/malformed source URLs instead of propagating them."""
    text = str(value or "").strip()
    if not text or "..." in text:
        return ""
    if any(character.isspace() for character in text):
        return ""
    if not text.startswith(("http://", "https://")):
        return ""
    return text


def _fold_tokens(text: str) -> list[str]:
    folded = unicodedata.normalize("NFKD", text.casefold())
    folded = "".join(character for character in folded if not unicodedata.combining(character))
    return [token for token in re.findall(r"[a-z0-9]+", folded) if len(token) >= 3]


_NEGATIVE_MISMATCH_TERMS: dict[str, tuple[str, ...]] = {
    "developer": (
        "axe",
        "woodworking",
        "carpenter",
        "carpentry",
        "saw",
        "lumber",
        "timber",
        "furniture",
        "welding",
        "farming",
        "tractor",
        "cooking",
    ),
    "programmer": (
        "axe",
        "woodworking",
        "carpenter",
        "carpentry",
        "saw",
        "lumber",
        "timber",
        "furniture",
        "welding",
        "farming",
        "tractor",
        "cooking",
    ),
    "programming": (
        "axe",
        "woodworking",
        "carpenter",
        "carpentry",
        "saw",
        "lumber",
        "timber",
        "furniture",
        "welding",
        "farming",
        "tractor",
        "cooking",
    ),
    "coding": (
        "axe",
        "woodworking",
        "carpenter",
        "carpentry",
        "saw",
        "lumber",
        "timber",
        "furniture",
        "welding",
        "farming",
        "tractor",
        "cooking",
    ),
    "code": (
        "axe",
        "woodworking",
        "carpenter",
        "carpentry",
        "saw",
        "lumber",
        "timber",
        "furniture",
        "welding",
        "farming",
        "tractor",
        "cooking",
    ),
    "typing": (
        "axe",
        "woodworking",
        "carpenter",
        "carpentry",
        "saw",
        "lumber",
        "timber",
        "furniture",
        "welding",
        "farming",
        "tractor",
        "cooking",
    ),
    "laptop": (
        "axe",
        "woodworking",
        "carpenter",
        "carpentry",
        "saw",
        "lumber",
        "timber",
        "furniture",
        "welding",
        "farming",
        "tractor",
        "cooking",
    ),
    "software": (
        "axe",
        "woodworking",
        "carpenter",
        "carpentry",
        "saw",
        "lumber",
        "timber",
        "furniture",
        "welding",
        "farming",
        "tractor",
        "cooking",
    ),
    "computer": (
        "axe",
        "woodworking",
        "carpenter",
        "carpentry",
        "saw",
        "lumber",
        "timber",
        "furniture",
        "welding",
        "farming",
        "tractor",
        "cooking",
    ),
    "monitor": (
        "axe",
        "woodworking",
        "carpenter",
        "carpentry",
        "saw",
        "lumber",
        "timber",
        "furniture",
        "welding",
        "farming",
        "tractor",
        "cooking",
    ),
    "keyboard": (
        "axe",
        "woodworking",
        "carpenter",
        "carpentry",
        "saw",
        "lumber",
        "timber",
        "furniture",
        "welding",
        "farming",
        "tractor",
        "cooking",
    ),
    "interface": (
        "axe",
        "woodworking",
        "carpenter",
        "carpentry",
        "saw",
        "lumber",
        "timber",
        "furniture",
        "welding",
        "farming",
        "tractor",
        "cooking",
    ),
    "workspace": (
        "axe",
        "woodworking",
        "carpenter",
        "carpentry",
        "saw",
        "lumber",
        "timber",
        "furniture",
        "welding",
        "farming",
        "tractor",
        "cooking",
    ),
    "website": (
        "axe",
        "woodworking",
        "carpenter",
        "carpentry",
        "saw",
        "lumber",
        "timber",
        "furniture",
        "welding",
        "farming",
        "tractor",
        "cooking",
    ),
    "browser": (
        "axe",
        "woodworking",
        "carpenter",
        "carpentry",
        "saw",
        "lumber",
        "timber",
        "furniture",
        "welding",
        "farming",
        "tractor",
        "cooking",
    ),
    "data": (
        "axe",
        "woodworking",
        "carpenter",
        "carpentry",
        "saw",
        "lumber",
        "timber",
        "furniture",
        "welding",
        "farming",
        "tractor",
        "cooking",
    ),
}


def _negative_mismatch_hits(query: str, title: str) -> list[str]:
    """Title terms that contradict the query domain (negative filter)."""
    query_tokens = set(_fold_tokens(query))
    if not query_tokens:
        return []
    negative: set[str] = set()
    for domain, terms in _NEGATIVE_MISMATCH_TERMS.items():
        if domain in query_tokens:
            negative.update(_fold_tokens(" ".join(terms)))
    if not negative:
        return []
    title_tokens = set(_fold_tokens(title))
    return sorted(negative & title_tokens)


def _relevance_score(query: str, title: str) -> float:
    query_tokens = set(_fold_tokens(query))
    if not query_tokens:
        return 0.0
    if _negative_mismatch_hits(query, title):
        return 0.0
    title_tokens = set(_fold_tokens(title))
    matched = len(query_tokens & title_tokens)
    return matched / len(query_tokens)


def _resolution_bonus(width: int) -> float:
    """Deterministic image-resolution ranking bonus (tie-break)."""
    if width >= 1920:
        return 3.0
    if width >= 1600:
        return 0.0
    return -1.5


def _license_version_from_text(raw: object) -> str:
    match = re.search(r"(\d+\.\d+)", str(raw or ""))
    return match.group(1) if match else ""


def _split_license_version(label: str) -> tuple[str, str]:
    match = re.match(r"^(.*?)\s+(\d+\.\d+(?:\.\d+)?)$", label.strip())
    if match:
        return match.group(1).strip(), match.group(2)
    return label.strip(), ""


def _clean_creator(raw: object) -> str:
    if isinstance(raw, (list, tuple)):
        raw = ", ".join(str(item) for item in raw if str(item).strip())
    text = re.sub(r"<[^>]+>", " ", str(raw or ""))
    text = " ".join(html.unescape(text).split())
    return text or "Unknown"


def _pexels_candidates(
    client: httpx.Client,
    query: str,
    kind: Literal["video", "image"],
    orientation: Orientation,
    limit: int,
    *,
    page: int = 1,
    rate_limit_state: _RateLimitBreaker | None = None,
) -> list[BrollCandidate]:
    key = os.environ.get("PEXELS_API_KEY", "")
    if not key:
        return []
    limit = _clamp_external_limit(limit)
    headers = {"Authorization": key}
    params: dict[str, Any] = {
        "query": query,
        "per_page": _search_page_size(limit),
        "page": max(1, int(page)),
    }
    if orientation != "any":
        params["orientation"] = orientation
    if kind == "video":
        payload = _get_json(
            client,
            "https://api.pexels.com/videos/search",
            params=params,
            headers=headers,
            rate_limit_state=rate_limit_state,
            provider="pexels",
            rate_limit_kind=kind,
        )
        candidates: list[BrollCandidate] = []
        for item in (payload.get("videos") or [])[:limit]:
            files = [entry for entry in item.get("video_files") or [] if entry.get("link")]
            if not files:
                continue
            chosen = max(
                files,
                key=lambda entry: (
                    entry.get("width") or 0,
                    entry.get("height") or 0,
                ),
            )
            user = item.get("user") or {}
            candidates.append(
                BrollCandidate(
                    candidate_id=f"pexels-video-{item.get('id')}",
                    kind="video",
                    provider="pexels",
                    title=f"Pexels video {item.get('id')}",
                    creator=str(user.get("name") or "") if isinstance(user, dict) else "",
                    license="Pexels License",
                    source_url=_clean_source_url(item.get("url")),
                    download_url=str(chosen["link"]),
                    width=int(chosen.get("width") or 0),
                    height=int(chosen.get("height") or 0),
                    duration_sec=float(item.get("duration") or 0.0),
                    query=query,
                )
            )
        return candidates
    payload = _get_json(
        client,
        "https://api.pexels.com/v1/search",
        params=params,
        headers=headers,
        rate_limit_state=rate_limit_state,
        provider="pexels",
        rate_limit_kind=kind,
    )
    candidates = []
    for item in (payload.get("photos") or [])[:limit]:
        source = item.get("src") or {}
        url = source.get("original") or source.get("large2x") or source.get("large")
        if not url:
            continue
        candidates.append(
            BrollCandidate(
                candidate_id=f"pexels-image-{item.get('id')}",
                kind="image",
                provider="pexels",
                title=str(item.get("alt") or f"Pexels photo {item.get('id')}"),
                creator=str(item.get("photographer") or ""),
                license="Pexels License",
                source_url=_clean_source_url(item.get("url")),
                download_url=str(url),
                width=int(item.get("width") or 0),
                height=int(item.get("height") or 0),
                query=query,
            )
        )
    return candidates


def _pixabay_stream_size(entry: dict[str, Any]) -> int:
    raw = entry.get("size")
    try:
        return int(raw) if raw not in (None, "") else 0
    except (TypeError, ValueError):
        return 0


def _pixabay_stream_fits(entry: dict[str, Any]) -> bool:
    if not entry.get("url"):
        return False
    size = _pixabay_stream_size(entry)
    return size <= _max_video_bytes_limit()


def _pixabay_medium_dims_ok(entry: dict[str, Any]) -> bool:
    try:
        width = int(entry.get("width") or 0)
        height = int(entry.get("height") or 0)
    except (TypeError, ValueError):
        return False
    return width >= 1280 and height >= 720


def _pixabay_video_stream(
    videos: Any,
) -> dict[str, Any] | None:
    if not isinstance(videos, dict):
        return None
    large = videos.get("large")
    medium = videos.get("medium")
    large = large if isinstance(large, dict) else {}
    medium = medium if isinstance(medium, dict) else {}
    if large.get("url"):
        if _pixabay_stream_fits(large):
            return large
        if medium.get("url") and _pixabay_medium_dims_ok(medium):
            return medium
    for name in ("large", "medium", "small", "tiny"):
        entry = videos.get(name)
        if not isinstance(entry, dict) or not entry.get("url"):
            continue
        if name == "large" and not _pixabay_stream_fits(entry):
            continue
        if name == "medium" and not _pixabay_medium_dims_ok(entry):
            continue
        if _pixabay_stream_fits(entry):
            return entry
    for name in ("medium", "large"):
        entry = videos.get(name)
        if isinstance(entry, dict) and entry.get("url"):
            return entry
    return None


def _pixabay_candidates(
    client: httpx.Client,
    query: str,
    kind: Literal["video", "image"],
    orientation: Orientation,
    limit: int,
    *,
    allow_ai_generated: bool = False,
    page: int = 1,
    rate_limit_state: _RateLimitBreaker | None = None,
) -> list[BrollCandidate]:
    key = os.environ.get("PIXABAY_API_KEY", "")
    if not key:
        return []
    limit = _clamp_external_limit(limit)
    per_page = min(_search_page_size(limit), MAX_SEARCH_LIMIT)
    if kind == "video":
        payload = _get_json(
            client,
            "https://pixabay.com/api/videos/",
            params={
                "key": key,
                "q": query,
                "per_page": per_page,
                "page": max(1, int(page)),
                "safesearch": "true",
            },
            rate_limit_state=rate_limit_state,
            provider="pixabay",
            rate_limit_kind=kind,
        )
        candidates: list[BrollCandidate] = []
        for item in (payload.get("hits") or [])[:limit]:
            if not allow_ai_generated and _is_ai_generated_item(
                item,
                str(item.get("tags") or ""),
                item.get("tags"),
            ):
                continue
            chosen = _pixabay_video_stream(item.get("videos"))
            if chosen is None:
                continue
            candidates.append(
                BrollCandidate(
                    candidate_id=f"pixabay-video-{item.get('id')}",
                    kind="video",
                    provider="pixabay",
                    title=str(item.get("tags") or f"Pixabay video {item.get('id')}"),
                    creator=str(item.get("user") or ""),
                    license="Pixabay License",
                    source_url=_clean_source_url(item.get("pageURL")),
                    download_url=str(chosen["url"]),
                    width=int(chosen.get("width") or 0),
                    height=int(chosen.get("height") or 0),
                    duration_sec=float(item.get("duration") or 0.0),
                    query=query,
                )
            )
        return candidates
    params: dict[str, Any] = {
        "key": key,
        "q": query,
        "image_type": "photo",
        "per_page": per_page,
        "page": max(1, int(page)),
        "safesearch": "true",
    }
    if orientation == "landscape":
        params["orientation"] = "horizontal"
    elif orientation == "portrait":
        params["orientation"] = "vertical"
    payload = _get_json(
        client,
        "https://pixabay.com/api/",
        params=params,
        rate_limit_state=rate_limit_state,
        provider="pixabay",
        rate_limit_kind=kind,
    )
    candidates = []
    for item in (payload.get("hits") or [])[:limit]:
        if not allow_ai_generated and _is_ai_generated_item(
            item,
            str(item.get("tags") or ""),
            item.get("tags"),
        ):
            continue
        url = item.get("fullHDURL") or item.get("imageURL") or item.get("largeImageURL")
        if not url:
            continue
        candidates.append(
            BrollCandidate(
                candidate_id=f"pixabay-image-{item.get('id')}",
                kind="image",
                provider="pixabay",
                title=str(item.get("tags") or f"Pixabay image {item.get('id')}"),
                creator=str(item.get("user") or ""),
                license="Pixabay License",
                source_url=_clean_source_url(item.get("pageURL")),
                download_url=str(url),
                width=int(item.get("imageWidth") or 0),
                height=int(item.get("imageHeight") or 0),
                query=query,
            )
        )
    return candidates


def _openverse_candidates(
    client: httpx.Client,
    query: str,
    limit: int,
    *,
    page: int = 1,
    rate_limit_state: _RateLimitBreaker | None = None,
) -> list[BrollCandidate]:
    limit = _clamp_external_limit(limit)
    payload = _get_json(
        client,
        "https://api.openverse.org/v1/images/",
        params={
            "q": query,
            "license": ",".join(_OPENVERSE_LICENSES),
            "page_size": max(1, limit),
            "page": max(1, int(page)),
        },
        retry_rate_limit=False,
        rate_limit_state=rate_limit_state,
        provider="openverse",
        rate_limit_kind="image",
    )
    candidates: list[BrollCandidate] = []
    for item in (payload.get("results") or [])[:limit]:
        license_name = str(item.get("license") or "").lower()
        url = item.get("url")
        if license_name not in _OPENVERSE_LICENSES or not url:
            continue
        candidates.append(
            BrollCandidate(
                candidate_id=f"openverse-{item.get('id')}",
                kind="image",
                provider="openverse",
                title=str(item.get("title") or query),
                creator=_clean_creator(item.get("creator")),
                license=license_name.upper(),
                license_version=str(
                    item.get("license_version")
                    or _license_version_from_text(item.get("license"))
                    or ""
                ),
                source_url=_clean_source_url(item.get("foreign_landing_url")),
                download_url=str(url),
                width=int(item.get("width") or 0),
                height=int(item.get("height") or 0),
                duration_sec=float(item.get("duration") or 0.0),
                query=query,
            )
        )
    return candidates


def _wikimedia_candidates(
    client: httpx.Client,
    query: str,
    kind: Literal["video", "image"],
    limit: int,
    *,
    rate_limit_state: _RateLimitBreaker | None = None,
) -> list[BrollCandidate]:
    limit = _clamp_external_limit(limit)
    filetype = "video" if kind == "video" else "bitmap"
    params = {
        "action": "query",
        "format": "json",
        "generator": "search",
        "gsrnamespace": 6,
        "gsrsearch": f"{query} filetype:{filetype}",
        "gsrlimit": max(1, limit),
        "prop": "imageinfo",
        "iiprop": "url|size|mime|extmetadata",
        "iilimit": 1,
    }
    info_key = "imageinfo"
    mime_prefix = "video/" if kind == "video" else "image/"
    payload = _get_json(
        client,
        _WIKIMEDIA_API,
        params=params,
        retry_rate_limit=False,
        rate_limit_state=rate_limit_state,
        provider="wikimedia",
        rate_limit_kind=kind,
    )
    pages = (payload.get("query") or {}).get("pages") or {}
    candidates: list[BrollCandidate] = []
    for page in pages.values():
        infos = page.get(info_key) or []
        if not infos:
            continue
        info = infos[0]
        mime = str(info.get("mime") or "")
        url = info.get("url")
        if not mime.startswith(mime_prefix) or not url:
            continue
        metadata = info.get("extmetadata") or {}
        license_label, license_version = _split_license_version(
            str((metadata.get("LicenseShortName") or {}).get("value") or "Wikimedia Commons")
        )
        candidates.append(
            BrollCandidate(
                candidate_id=f"wikimedia-{page.get('pageid')}",
                kind=kind,
                provider="wikimedia",
                title=str(page.get("title") or query),
                creator=_clean_creator(
                    (metadata.get("Artist") or {}).get("value")
                    or (metadata.get("Credit") or {}).get("value")
                    or (metadata.get("Attribution") or {}).get("value")
                ),
                license=license_label,
                license_version=license_version,
                source_url=_clean_source_url(info.get("descriptionurl")),
                download_url=str(url),
                width=int(info.get("width") or 0),
                height=int(info.get("height") or 0),
                duration_sec=float(info.get("duration") or 0.0),
                query=query,
            )
        )
    return candidates


def _parse_ia_duration(raw: object) -> float:
    if isinstance(raw, bool) or raw is None:
        return 0.0
    if isinstance(raw, (int, float)):
        return float(raw)
    text = str(raw).strip()
    if not text:
        return 0.0
    if ":" in text:
        total = 0.0
        for part in text.split(":"):
            try:
                total = total * 60.0 + float(part)
            except ValueError:
                return 0.0
        return total
    try:
        return float(text)
    except ValueError:
        return 0.0


def _archive_license_label(raw: object) -> str | None:
    text = " ".join(str(raw or "").upper().split())
    if not text:
        return None
    if "NC" in text or "ND" in text:
        return None
    if "PUBLICDOMAIN" in text or "PUBLIC DOMAIN" in text or "/ZERO/" in text or "CC0" in text:
        return "CC0"
    if "CC-BY-SA" in text or "CC BY-SA" in text or text == "BY-SA":
        return "CC-BY-SA"
    if "CC-BY" in text or "CC BY" in text or text == "BY":
        return "CC-BY"
    return None


def _archive_video_candidates(
    client: httpx.Client,
    query: str,
    limit: int,
    *,
    page: int = 1,
    rate_limit_state: _RateLimitBreaker | None = None,
) -> list[BrollCandidate]:
    limit = _clamp_external_limit(limit)
    payload = _get_json(
        client,
        "https://archive.org/advancedsearch.php",
        params={
            "q": f"{query} AND mediatype:video",
            "fl[]": ["identifier", "title", "license", "duration"],
            "rows": max(1, limit),
            "page": str(max(1, int(page))),
            "output": "json",
        },
        rate_limit_state=rate_limit_state,
        provider="archive",
        rate_limit_kind="video",
    )
    docs = ((payload.get("response") or {}).get("docs") or [])[:limit]
    candidates: list[BrollCandidate] = []
    for doc in docs:
        identifier = str(doc.get("identifier") or "")
        if not identifier:
            continue
        metadata_payload = _get_json(
            client,
            f"https://archive.org/metadata/{quote(identifier, safe='')}",
            rate_limit_state=rate_limit_state,
            provider="archive",
            rate_limit_kind="video",
        )
        metadata = metadata_payload.get("metadata") or {}
        license_label = _archive_license_label(metadata.get("license") or doc.get("license"))
        if license_label is None:
            continue
        files = metadata_payload.get("files") or []

        def _mp4_size(entry: dict[str, Any]) -> int:
            try:
                return int(entry.get("size") or 0)
            except (TypeError, ValueError):
                return 0

        mp4_files = [
            entry
            for entry in files
            if str(entry.get("name") or "").lower().endswith(".mp4")
            and _mp4_size(entry) <= ARCHIVE_MAX_VIDEO_BYTES
        ]
        if not mp4_files:
            continue
        chosen = max(mp4_files, key=_mp4_size)
        filename = str(chosen.get("name") or "")
        if not filename:
            continue
        candidates.append(
            BrollCandidate(
                candidate_id=f"archive-{identifier}",
                kind="video",
                provider="archive",
                title=str(metadata.get("title") or doc.get("title") or query),
                creator=_clean_creator(metadata.get("creator") or doc.get("creator")),
                license=license_label,
                license_version=_license_version_from_text(
                    metadata.get("license") or doc.get("license")
                ),
                source_url=(f"https://archive.org/details/{quote(identifier, safe='')}"),
                download_url=(
                    "https://archive.org/download/"
                    f"{quote(identifier, safe='')}/{quote(filename, safe='')}"
                ),
                duration_sec=_parse_ia_duration(metadata.get("duration") or doc.get("duration")),
                query=query,
            )
        )
    return candidates


def _nasa_video_candidates(
    client: httpx.Client,
    query: str,
    limit: int,
    *,
    page: int = 1,
    rate_limit_state: _RateLimitBreaker | None = None,
) -> list[BrollCandidate]:
    limit = _clamp_external_limit(limit)
    payload = _get_json(
        client,
        "https://images-api.nasa.gov/search",
        params={
            "q": query,
            "media_type": "video",
            "page_size": max(1, limit),
            "page": max(1, int(page)),
        },
        rate_limit_state=rate_limit_state,
        provider="nasa",
        rate_limit_kind="video",
    )
    items = ((payload.get("collection") or {}).get("items") or [])[:limit]
    candidates: list[BrollCandidate] = []
    for item in items:
        data_list = item.get("data") or []
        if not data_list:
            continue
        data = data_list[0]
        if str(data.get("media_type") or "video") != "video":
            continue
        nasa_id = str(data.get("nasa_id") or "")
        collection_url = str(item.get("href") or "")
        download_url = ""
        if collection_url.lower().endswith(".mp4"):
            download_url = collection_url
        elif collection_url:
            listing = _get_json(
                client,
                collection_url,
                rate_limit_state=rate_limit_state,
                provider="nasa",
                rate_limit_kind="video",
            )
            urls = (
                [entry for entry in listing if isinstance(entry, str)]
                if isinstance(listing, list)
                else []
            )
            mp4_urls = [url for url in urls if url.lower().endswith(".mp4")]
            preferred = [url for url in mp4_urls if "orig" in url.lower()]
            chosen_pool = preferred or mp4_urls
            if chosen_pool:
                download_url = chosen_pool[0]
        if not download_url:
            continue
        candidates.append(
            BrollCandidate(
                candidate_id=f"nasa-{nasa_id or len(candidates)}",
                kind="video",
                provider="nasa",
                title=str(data.get("title") or query),
                creator=str(data.get("creator") or ""),
                license="Public Domain",
                source_url=(
                    f"https://images.nasa.gov/details/{quote(nasa_id, safe='')}"
                    if nasa_id
                    else collection_url
                ),
                download_url=download_url,
                duration_sec=0.0,
                query=query,
            )
        )
    return candidates


def _local_candidate_paths(
    root: Path,
    extensions: set[str],
) -> list[Path]:
    try:
        entries = sorted(root.iterdir())
    except OSError:
        return []
    paths: list[Path] = []
    for path in entries:
        try:
            if not path.is_file():
                continue
        except OSError:
            continue
        if path.suffix.lower() in extensions:
            paths.append(path)
    return paths


def _local_path_matches_query(path: Path, query_tokens: set[str]) -> bool:
    if not query_tokens:
        return False
    path_tokens = set(_fold_tokens(f"{path.parent.name} {path.stem}"))
    return bool(query_tokens & path_tokens)


def _local_candidates(
    query: str,
    kind: Literal["video", "image"],
    orientation: Orientation,
    limit: int,
    local_media_dir: Path | str | None,
    warnings_out: list[str] | None = None,
    *,
    excluded_ids: set[str] | None = None,
    used_ids: set[str] | None = None,
    used_lock: threading.Lock | None = None,
    filter_stats: dict[str, Any] | None = None,
    stats_lock: threading.Lock | None = None,
) -> list[BrollCandidate]:
    if limit <= 0 or not local_media_dir:
        return []
    root = Path(local_media_dir).expanduser()
    if not root.is_dir():
        return []
    extensions = VIDEO_EXTENSIONS if kind == "video" else IMAGE_EXTENSIONS
    paths = _local_candidate_paths(root, extensions)
    query_tokens = set(_fold_tokens(query))
    matching: list[Path] = []
    remaining: list[Path] = []
    for path in paths:
        if _local_path_matches_query(path, query_tokens):
            matching.append(path)
        else:
            remaining.append(path)
    candidates: list[BrollCandidate] = []
    for path in [*matching, *remaining]:
        if len(candidates) >= limit:
            break
        candidate_id = _safe_stem(f"local-{path.stem}")
        if excluded_ids and candidate_id in excluded_ids:
            continue
        if _candidate_key_is_used(used_ids, used_lock, candidate_id):
            continue
        rotation = 0
        try:
            if kind == "video":
                probe = probe_media(path)
                if not probe.has_video or probe.duration_sec <= 0:
                    continue
                if float(probe.duration_sec or 0.0) >= _LOCAL_SLICE_MIN_DURATION_SEC:
                    continue
                width, height = _display_dims(probe)
                rotation = int(getattr(probe, "rotation", 0) or 0)
                duration = probe.duration_sec
            else:
                with Image.open(path) as image:
                    image.load()
                    width, height = image.size
                duration = 0.0
        except (CoreMediaError, OSError, UnidentifiedImageError):
            continue
        if max(width, height) < MIN_LONG_SIDE:
            _record_filter_stat(
                filter_stats,
                "low_resolution_rejected",
                provider="local",
                query=query,
                lock=stats_lock,
            )
            if kind == "video" and warnings_out is not None:
                warning = "local: ValueError: asset_below_min_resolution"
                if warning not in warnings_out:
                    warnings_out.append(warning)
            continue
        if not _orientation_matches(width, height, orientation):
            if kind == "video" and rotation in (90, 270) and warnings_out is not None:
                _warning = "broll_video_rotated_orientation_mismatch:" + _safe_stem(
                    f"local-{path.stem}"
                )
                if _warning not in warnings_out:
                    warnings_out.append(_warning)
            continue
        candidates.append(
            BrollCandidate(
                candidate_id=candidate_id,
                kind=kind,
                provider="local",
                title=path.stem,
                license="local",
                source_url=str(path),
                download_url=str(path),
                local_path=str(path.resolve()),
                width=width,
                height=height,
                duration_sec=duration,
                query=query,
            )
        )
    return candidates


def _source_broll_candidates(
    query: str,
    kind: SearchKind,
    orientation: Orientation,
    limit: int,
    source_broll_paths: Sequence[Path | str] | None,
    output: Path,
    *,
    min_long_side: int,
    excluded_ids: set[str],
    warnings_out: list[str] | None = None,
    reject_synthetic_media: bool = False,
) -> list[BrollCandidate]:
    """Slice ``b_roll_source`` inputs into prioritized local candidates."""
    if kind == "image" or not source_broll_paths:
        return []
    slice_root = output / "broll_source_slices"
    candidates: list[BrollCandidate] = []
    for raw in source_broll_paths:
        if len(candidates) >= limit:
            break
        path = Path(raw).expanduser()
        if reject_synthetic_media and is_synthetic_media_path(path):
            warning = f"broll_synthetic_media_blocked:{path.name or raw}"
            if warnings_out is not None and warning not in warnings_out:
                warnings_out.append(warning)
            continue
        if not path.is_file():
            warning = f"broll_source_missing:{path.name or raw}"
            if warnings_out is not None and warning not in warnings_out:
                warnings_out.append(warning)
            continue
        try:
            sliced = slice_broll_source(path, slice_root, query=query)
        except (CoreMediaError, OSError, ValueError) as exc:
            warning = (
                f"broll_source_slice_failed:{path.name}:{type(exc).__name__}"
            )
            if warnings_out is not None and warning not in warnings_out:
                warnings_out.append(warning)
            continue
        for candidate in sliced:
            if len(candidates) >= limit:
                break
            if candidate.candidate_id in excluded_ids:
                continue
            if max(candidate.width, candidate.height) < max(
                min_long_side,
                MIN_VIDEO_LONG_SIDE,
            ):
                continue
            if not _orientation_matches(
                candidate.width,
                candidate.height,
                orientation,
            ):
                continue
            if candidate.duration_sec > MAX_VIDEO_DURATION_SEC:
                continue
            if reject_synthetic_media and is_synthetic_media_candidate(
                candidate
            ):
                continue
            candidates.append(candidate.model_copy(update={"query": query}))
    return candidates


def _validate_image_file(
    path: Path,
    min_long_side: int,
) -> tuple[int, int]:
    try:
        with Image.open(path) as image:
            image.load()
            width, height = image.size
    except (UnidentifiedImageError, OSError) as exc:
        raise ValueError("invalid_image_asset") from exc
    if max(width, height) < min_long_side:
        raise ValueError("asset_below_min_resolution")
    return width, height


def _display_dims(probe: Any) -> tuple[int, int]:
    """Physical display dimensions (post-rotation metadata)."""
    return (
        int(getattr(probe, "display_width", 0) or probe.width),
        int(getattr(probe, "display_height", 0) or probe.height),
    )


def _validate_video_file(
    path: Path,
    min_long_side: int,
    orientation: Orientation = "any",
) -> tuple[int, int, float]:
    try:
        probe = probe_media(path)
    except CoreMediaError as exc:
        raise ValueError("invalid_video_asset") from exc
    if not probe.has_video or probe.duration_sec <= 0:
        raise ValueError("invalid_video_asset")
    width, height = _display_dims(probe)
    if max(width, height) < max(min_long_side, MIN_VIDEO_LONG_SIDE):
        raise ValueError("asset_below_min_resolution")
    if int(getattr(probe, "rotation", 0) or 0) in (90, 270) and not _orientation_matches(
        width, height, orientation
    ):
        raise ValueError("broll_video_rotated_orientation_mismatch")
    return width, height, probe.duration_sec


def _video_suffix(url: str) -> str:
    suffix = Path(url.split("?", 1)[0]).suffix.lower()
    return suffix if suffix in VIDEO_EXTENSIONS else ".mp4"


def _candidate_filename(candidate: BrollCandidate) -> str:
    stem = _safe_stem(candidate.candidate_id)
    if candidate.kind == "image":
        return f"{stem}.png"
    return f"{stem}{_video_suffix(candidate.download_url)}"


def _validate_download_url(url: str) -> str:
    if (
        not isinstance(url, str)
        or not url.startswith(("http://", "https://"))
        or any(
            character.isspace()
            or ord(character) < 32
            or ord(character) == 127
            for character in url
        )
    ):
        raise ValueError("invalid_download_url")
    return url


def _invalid_media_content_type(value: object) -> bool:
    content_type = str(value or "").strip().casefold()
    return (
        content_type.startswith("text/")
        or content_type.startswith("application/json")
    )


def _encode_request_download_url(url: str) -> str:
    """Percent-encode whitespace/control chars in provider-supplied URLs."""
    return re.sub(
        r"[\x00-\x20\x7f]",
        lambda match: f"%{ord(match.group(0)):02X}",
        url,
    )


def _download_with_limit(
    client: httpx.Client,
    url: str,
    dest_tmp: Path,
    *,
    is_video: bool,
) -> int:
    download_url = _validate_download_url(url)
    max_video_bytes = _max_video_bytes_limit()
    max_image_bytes = int(MAX_IMAGE_DOWNLOAD_BYTES)
    limit_bytes = max_video_bytes if is_video else max_image_bytes
    too_large_error = (
        "broll_video_too_large" if is_video else "broll_image_too_large"
    )
    request_timeout = min(
        MAX_REQUEST_TIMEOUT_SEC,
        float(HTTP_TIMEOUT_SEC),
    )
    try:
        if is_video:
            try:
                head = client.head(download_url, timeout=request_timeout)
            except httpx.HTTPError:
                head = None
            if head is not None and head.status_code < 400:
                if _invalid_media_content_type(
                    head.headers.get("content-type")
                ):
                    raise ValueError("invalid_media_content_type")
                length_header = head.headers.get("content-length")
                if length_header is not None:
                    try:
                        declared = int(length_header)
                    except ValueError:
                        declared = 0
                    if declared > limit_bytes:
                        raise ValueError(too_large_error)
        total = 0
        with client.stream(
            "GET",
            download_url,
            timeout=request_timeout,
        ) as response:
            response.raise_for_status()
            if _invalid_media_content_type(
                response.headers.get("content-type")
            ):
                raise ValueError("invalid_media_content_type")
            length_header = response.headers.get("content-length")
            if length_header is not None:
                try:
                    declared = int(length_header)
                except ValueError:
                    declared = 0
                if declared > limit_bytes:
                    raise ValueError(too_large_error)
            with dest_tmp.open("wb") as handle:
                for chunk in response.iter_bytes(
                    chunk_size=_DOWNLOAD_CHUNK_BYTES
                ):
                    if not chunk:
                        continue
                    total += len(chunk)
                    if total > limit_bytes:
                        raise ValueError(too_large_error)
                    handle.write(chunk)
        return total
    except BaseException:
        dest_tmp.unlink(missing_ok=True)
        raise


def _shared_downloads_dir(
    output_dir: Path,
    shared_cache_dir: str | Path | None,
) -> Path | None:
    """Shared downloads dir when a shared cache is active."""
    if shared_cache_dir is None and not os.environ.get("VF_STUDIO_CACHE_DIR", "").strip():
        if is_shared_cache_disabled():
            return None
        return resolve_shared_media_pool("broll")
    return resolve_shared_cache_dir(output_dir, shared_cache_dir) / "downloads"


def _broll_pool_write_dir() -> Path:
    if os.environ.get(DEFAULT_BROLL_POOL_ENV, "").strip():
        return default_broll_pool_dir()
    media_pool = os.environ.get("VF_STUDIO_MEDIA_POOL_DIR", "").strip()
    if media_pool:
        return Path(media_pool).expanduser() / "broll"
    return default_broll_pool_dir()


def _store_in_persistent_pool(filename: str, prepared: Path) -> None:
    try:
        pool_dir = _broll_pool_write_dir()
        pool_dir.mkdir(parents=True, exist_ok=True)
        destination = pool_dir / filename
        try:
            if (
                destination.is_file()
                and destination.stat().st_size
                == prepared.stat().st_size
                and destination.stat().st_size > 0
            ):
                return
        except OSError:
            pass
        temporary = pool_dir / f".{filename}.{uuid4().hex}.tmp"
        try:
            shutil.copyfile(prepared, temporary)
            os.replace(temporary, destination)
        finally:
            temporary.unlink(missing_ok=True)
    except OSError:
        pass


def _hydrate_broll_pool(candidates: Sequence[BrollCandidate]) -> None:
    """Copy valid catalog media into the persistent pool (best effort)."""
    for candidate in candidates:
        raw = str(candidate.local_path or "").strip()
        if not raw:
            continue
        local = Path(raw).expanduser()
        try:
            if not local.is_file() or local.stat().st_size <= 0:
                continue
        except OSError:
            continue
        _store_in_persistent_pool(local.name, local)


def _cached_download_file(
    downloads_dir: Path | None,
    filename: str,
) -> Path | None:
    if downloads_dir is None:
        return None
    candidate = downloads_dir / filename
    try:
        if candidate.is_file() and candidate.stat().st_size > 0:
            return candidate
    except OSError:
        return None
    return None


def _store_in_download_cache(
    downloads_dir: Path | None,
    filename: str,
    prepared: Path,
) -> None:
    if downloads_dir is None:
        return
    downloads_dir.mkdir(parents=True, exist_ok=True)
    dest = downloads_dir / filename
    temporary = downloads_dir / f".{filename}.{uuid4().hex}.tmp"
    try:
        shutil.copyfile(prepared, temporary)
        os.replace(temporary, dest)
    finally:
        temporary.unlink(missing_ok=True)


def _validated_candidate(
    candidate: BrollCandidate,
    destination_dir: Path,
    client: httpx.Client,
    *,
    min_long_side: int,
    orientation: Orientation,
    downloads_dir: Path | None = None,
) -> BrollCandidate:
    if candidate.provider == "local":
        local = Path(candidate.local_path or candidate.download_url)
        if not local.is_file():
            raise FileNotFoundError("broll_asset_missing")
        if candidate.kind == "image":
            if candidate.width > 0 and candidate.height > 0:
                width, height = candidate.width, candidate.height
                if max(width, height) < min_long_side:
                    raise ValueError("asset_below_min_resolution")
            else:
                width, height = _validate_image_file(local, min_long_side)
            duration = candidate.duration_sec
        else:
            width, height, duration = _validate_video_file(
                local,
                min_long_side,
                orientation,
            )
        if not _orientation_matches(width, height, orientation):
            raise ValueError("asset_orientation_mismatch")
        return candidate.model_copy(
            update={
                "local_path": str(local.resolve()),
                "width": width,
                "height": height,
                "duration_sec": duration,
            }
        )
    if not candidate.download_url:
        raise ValueError("missing_download_url")
    destination_dir.mkdir(parents=True, exist_ok=True)
    destination = destination_dir / _candidate_filename(candidate)
    temporary = destination.with_name(f"{destination.name}.tmp.{uuid4().hex}")
    try:
        cached = _cached_download_file(downloads_dir, destination.name)
        same_file = False
        if cached is not None:
            try:
                same_file = cached.resolve() == destination.resolve()
            except OSError:
                same_file = False
        if same_file:
            if candidate.kind == "image":
                width, height = _validate_image_file(
                    destination,
                    min_long_side,
                )
                duration = candidate.duration_sec
            else:
                width, height, duration = _validate_video_file(
                    destination,
                    min_long_side,
                    orientation,
                )
                if duration > MAX_VIDEO_DURATION_SEC:
                    raise ValueError("broll_video_too_long")
            if not _orientation_matches(width, height, orientation):
                raise ValueError("asset_orientation_mismatch")
            return candidate.model_copy(
                update={
                    "local_path": str(destination.resolve()),
                    "width": width,
                    "height": height,
                    "duration_sec": duration,
                }
            )
        if cached is not None:
            shutil.copyfile(cached, temporary)
        else:
            _download_with_limit(
                client,
                _encode_request_download_url(candidate.download_url),
                temporary,
                is_video=candidate.kind == "video",
            )
        if candidate.kind == "image":
            width, height = _validate_image_file(
                temporary,
                min_long_side,
            )
            if not _orientation_matches(width, height, orientation):
                raise ValueError("asset_orientation_mismatch")
            converted = destination.with_name(f"{destination.stem}.tmp.{uuid4().hex}.png")
            try:
                with Image.open(temporary) as image:
                    image.convert("RGB").save(
                        converted,
                        format="PNG",
                    )
                os.replace(converted, destination)
            finally:
                converted.unlink(missing_ok=True)
            duration = candidate.duration_sec
        else:
            width, height, duration = _validate_video_file(
                temporary,
                min_long_side,
                orientation,
            )
            if duration > MAX_VIDEO_DURATION_SEC:
                raise ValueError("broll_video_too_long")
            if not _orientation_matches(width, height, orientation):
                raise ValueError("asset_orientation_mismatch")
            os.replace(temporary, destination)
        validated = candidate.model_copy(
            update={
                "local_path": str(destination.resolve()),
                "width": width,
                "height": height,
                "duration_sec": duration,
            }
        )
        _store_in_download_cache(downloads_dir, destination.name, destination)
        _store_in_persistent_pool(destination.name, destination)
        return validated
    finally:
        temporary.unlink(missing_ok=True)


def download_candidate(
    candidate: BrollCandidate,
    destination_dir: Path,
    *,
    transport: httpx.BaseTransport | None = None,
    min_long_side: int = MIN_LONG_SIDE,
    orientation: Orientation = "any",
    shared_cache_dir: str | Path | None = None,
) -> BrollCandidate:
    """Download and validate one candidate into ``destination_dir``."""
    dest_dir = Path(destination_dir)
    with _build_client(transport) as client:
        return _validated_candidate(
            candidate,
            dest_dir,
            client,
            min_long_side=min_long_side,
            orientation=orientation,
            downloads_dir=_shared_downloads_dir(dest_dir, shared_cache_dir),
        )


def _is_space_query(query: str) -> bool:
    folded = unicodedata.normalize("NFKD", (query or "").casefold())
    folded = "".join(character for character in folded if not unicodedata.combining(character))
    return any(re.search(rf"\b{re.escape(term)}\b", folded) for term in _SPACE_QUERY_TERMS)


def _unsplash_candidates(
    client: httpx.Client,
    query: str,
    limit: int,
    orientation: Orientation = "any",
    *,
    page: int = 1,
    rate_limit_state: _RateLimitBreaker | None = None,
) -> list[BrollCandidate]:
    key = os.environ.get("UNSPLASH_ACCESS_KEY", "")
    if not key:
        return []
    limit = _clamp_external_limit(limit)
    params: dict[str, Any] = {
        "query": query,
        "per_page": _search_page_size(limit),
        "page": max(1, int(page)),
    }
    if orientation in {"landscape", "portrait"}:
        params["orientation"] = orientation
    payload = _get_json(
        client,
        "https://api.unsplash.com/search/photos",
        params=params,
        headers={
            "Authorization": f"Client-ID {key}",
            "Accept-Version": "v1",
        },
        rate_limit_state=rate_limit_state,
        provider="unsplash",
        rate_limit_kind="image",
    )
    candidates: list[BrollCandidate] = []
    for item in (payload.get("results") or [])[:limit]:
        if not isinstance(item, dict):
            continue
        width = int(item.get("width") or 0)
        height = int(item.get("height") or 0)
        if not _orientation_matches(width, height, orientation):
            continue
        urls = item.get("urls") or {}
        download_url = urls.get("raw") or urls.get("full") or urls.get("regular")
        if not download_url:
            continue
        links = item.get("links") or {}
        user = item.get("user") or {}
        candidates.append(
            BrollCandidate(
                candidate_id=f"unsplash-{item.get('id')}",
                kind="image",
                provider="unsplash",
                title=str(
                    item.get("alt_description")
                    or item.get("description")
                    or f"Unsplash photo {item.get('id')}"
                ),
                creator=_clean_creator(user.get("name") if isinstance(user, dict) else ""),
                license="Unsplash",
                attribution_required=True,
                source_url=_clean_source_url(links.get("html")),
                download_url=str(download_url),
                download_location=str(links.get("download_location") or ""),
                width=width,
                height=height,
                query=query,
            )
        )
    return candidates


def _coverr_candidates(
    client: httpx.Client,
    query: str,
    limit: int,
    *,
    allow_ai_generated: bool = False,
    page: int = 1,
    rate_limit_state: _RateLimitBreaker | None = None,
) -> tuple[list[BrollCandidate], int]:
    key = os.environ.get("COVERR_API_KEY", "")
    if not key:
        return [], 0
    limit = _clamp_external_limit(limit)
    payload = _get_json(
        client,
        "https://coverr.co/api/videos",
        params={
            "query": query,
            "page_size": max(1, limit),
            "page": max(1, int(page)),
        },
        headers={"Authorization": f"Bearer {key}"},
        rate_limit_state=rate_limit_state,
        provider="coverr",
        rate_limit_kind="video",
    )
    if isinstance(payload, list):
        items = payload
    elif isinstance(payload, dict):
        items = payload.get("videos") or payload.get("results") or payload.get("hits") or []
    else:
        items = []
    candidates: list[BrollCandidate] = []
    filtered_ai = 0
    for item in list(items)[: max(1, limit) + 50]:
        if not isinstance(item, dict):
            continue
        is_ai = item.get("is_ai") is True or (item.get("ai_generated") is True)
        if is_ai and not allow_ai_generated:
            filtered_ai += 1
            continue
        download_url = ""
        for field in (
            "download_url",
            "video_url",
            "mp4_url",
            "file_url",
            "url",
        ):
            value = item.get(field)
            if isinstance(value, str) and value.startswith(("http://", "https://")):
                download_url = value
                break
        if not download_url:
            continue
        creator_raw = (
            item.get("creator") or item.get("author") or (item.get("user") or {}).get("name")
            if isinstance(item.get("user"), dict)
            else item.get("creator") or item.get("author")
        )
        candidates.append(
            BrollCandidate(
                candidate_id=f"coverr-{item.get('id')}",
                kind="video",
                provider="coverr",
                title=str(
                    item.get("title") or item.get("name") or f"Coverr video {item.get('id')}"
                ),
                creator=_clean_creator(creator_raw or "Coverr"),
                license="Coverr",
                attribution_required=True,
                source_url=_clean_source_url(item.get("page_url") or item.get("url")),
                download_url=download_url,
                width=int(item.get("width") or 0),
                height=int(item.get("height") or 0),
                duration_sec=_parse_ia_duration(item.get("duration")),
                query=query,
            )
        )
        if len(candidates) >= limit:
            break
    return candidates, filtered_ai


def _fetch_provider_page(
    client: httpx.Client,
    provider: str,
    query: str,
    kind: Literal["video", "image"],
    orientation: Orientation,
    limit: int,
    *,
    page: int = 1,
    allow_ai_generated: bool = False,
    local_media_dir: Path | str | None = None,
    warnings_out: list[str] | None = None,
    rate_limit_state: _RateLimitBreaker | None = None,
    filter_stats: dict[str, Any] | None = None,
    stats_lock: threading.Lock | None = None,
) -> tuple[list[BrollCandidate], int]:
    if provider == "local":
        return (
            _local_candidates(
                query,
                kind,
                orientation,
                limit,
                local_media_dir,
                warnings_out=warnings_out,
                filter_stats=filter_stats,
                stats_lock=stats_lock,
            ),
            0,
        )
    if provider == "pexels":
        return (
            _pexels_candidates(
                client,
                query,
                kind,
                orientation,
                limit,
                page=page,
                rate_limit_state=rate_limit_state,
            ),
            0,
        )
    if provider == "pixabay":
        return (
            _pixabay_candidates(
                client,
                query,
                kind,
                orientation,
                limit,
                allow_ai_generated=allow_ai_generated,
                page=page,
                rate_limit_state=rate_limit_state,
            ),
            0,
        )
    if provider == "openverse":
        return (
            _openverse_candidates(
                client,
                query,
                limit,
                page=page,
                rate_limit_state=rate_limit_state,
            ),
            0,
        )
    if provider == "archive":
        return (
            _archive_video_candidates(
                client,
                query,
                limit,
                page=page,
                rate_limit_state=rate_limit_state,
            ),
            0,
        )
    if provider == "unsplash":
        return (
            _unsplash_candidates(
                client,
                query,
                limit,
                orientation=orientation,
                page=page,
                rate_limit_state=rate_limit_state,
            ),
            0,
        )
    if provider == "coverr":
        return _coverr_candidates(
            client,
            query,
            limit,
            allow_ai_generated=allow_ai_generated,
            page=page,
            rate_limit_state=rate_limit_state,
        )
    if provider == "nasa":
        return (
            _nasa_video_candidates(
                client,
                query,
                limit,
                page=page,
                rate_limit_state=rate_limit_state,
            ),
            0,
        )
    return (
        _wikimedia_candidates(
            client,
            query,
            kind,
            limit,
            rate_limit_state=rate_limit_state,
        ),
        0,
    )


def _provider_order(
    kind: Literal["video", "image"],
    providers: Sequence[str] | None,
    query: str = "",
) -> list[str]:
    if kind == "image":
        image_allowed = {
            "unsplash",
            "pexels",
            "pixabay",
            "openverse",
            "wikimedia",
            "local",
        }
        image_base = [
            "unsplash",
            "pexels",
            "pixabay",
            "openverse",
            "wikimedia",
            "local",
        ]
        priority = [
            name
            for name, env_name in (
                ("unsplash", "UNSPLASH_ACCESS_KEY"),
                ("pexels", "PEXELS_API_KEY"),
                ("pixabay", "PIXABAY_API_KEY"),
            )
            if os.environ.get(env_name)
        ]
        default = [
            *priority,
            *(name for name in image_base if name not in priority),
        ]
        if providers is None:
            return default
        return [name for name in providers if name in image_allowed]
    default = ["pexels", "pixabay"]
    default.extend(["coverr", "wikimedia", "archive", "nasa", "local"])
    if providers is None:
        # Explicit allowlist always wins; without one, NASA only
        # serves space-themed queries.
        if not _is_space_query(query):
            default = [name for name in default if name != "nasa"]
        return default
    allowed = set(default)
    return [name for name in providers if name in allowed]


def _is_unsafe_content(candidate: BrollCandidate) -> bool:
    """True when title/creator/URLs match unsafe-content terms."""
    folded = unicodedata.normalize(
        "NFKD",
        " ".join(
            str(field or "")
            for field in (
                candidate.title,
                candidate.creator,
                candidate.source_url,
                candidate.download_url,
            )
        ).casefold(),
    )
    folded = "".join(character for character in folded if not unicodedata.combining(character))
    return any(re.search(rf"\b{re.escape(term)}\b", folded) for term in _UNSAFE_CONTENT_TERMS)


def _mark_used(
    used_ids: set[str] | None,
    used_lock: threading.Lock | None,
    candidate_id: str,
) -> None:
    if used_ids is None:
        return
    if used_lock is not None:
        with used_lock:
            used_ids.add(candidate_id)
    else:
        used_ids.add(candidate_id)


def _claim_used(
    used_ids: set[str] | None,
    used_lock: threading.Lock | None,
    candidate_id: str,
) -> bool:
    """Atomically claim ``candidate_id``; True when newly claimed."""
    if used_ids is None:
        return True
    if used_lock is not None:
        with used_lock:
            if candidate_id in used_ids:
                return False
            used_ids.add(candidate_id)
            return True
    if candidate_id in used_ids:
        return False
    used_ids.add(candidate_id)
    return True


def _release_used(
    used_ids: set[str] | None,
    used_lock: threading.Lock | None,
    candidate_id: str,
) -> None:
    if used_ids is None:
        return
    if used_lock is not None:
        with used_lock:
            used_ids.discard(candidate_id)
    else:
        used_ids.discard(candidate_id)


def _approved_candidates(
    query: str,
    kind: SearchKind,
    orientation: Orientation,
    *,
    approved_dir: str | Path | None,
    search_from: Path,
    warnings_out: list[str] | None = None,
    filter_stats: dict[str, Any] | None = None,
    stats_lock: threading.Lock | None = None,
) -> list[BrollCandidate]:
    """Ranked approved-folder candidates (provider="approved")."""
    media_filter = kind if kind in {"video", "image"} else "all"
    files = list_approved_media(
        "broll",
        explicit_dir=approved_dir,
        search_from=search_from,
        media_filter=media_filter,  # type: ignore[arg-type]
    )
    candidates: list[BrollCandidate] = []
    for path in files:
        suffix = path.suffix.lower()
        is_video = suffix in VIDEO_EXTENSIONS
        rotation = 0
        try:
            if is_video:
                probe = probe_media(path)
                if not probe.has_video or probe.duration_sec <= 0:
                    continue
                if probe.duration_sec > MAX_VIDEO_DURATION_SEC:
                    continue
                width, height = _display_dims(probe)
                rotation = int(getattr(probe, "rotation", 0) or 0)
                duration = float(probe.duration_sec)
                cand_kind: Literal["video", "image"] = "video"
            else:
                with Image.open(path) as image:
                    image.load()
                    width, height = image.size
                duration = 0.0
                cand_kind = "image"
        except (CoreMediaError, OSError, UnidentifiedImageError):
            continue
        if max(width, height) < MIN_LONG_SIDE:
            _record_filter_stat(
                filter_stats,
                "low_resolution_rejected",
                provider="approved",
                query=query,
                lock=stats_lock,
            )
            continue
        if not _orientation_matches(width, height, orientation):
            if is_video and rotation in (90, 270) and warnings_out is not None:
                _warning = "broll_video_rotated_orientation_mismatch:" + _safe_stem(
                    f"approved-{path.stem}"
                )
                if _warning not in warnings_out:
                    warnings_out.append(_warning)
            continue
        suffix_hash = hashlib.sha1(str(path.resolve()).encode("utf-8")).hexdigest()[:6]
        scoring_text = f"{path.parent.name} {path.stem}"
        candidates.append(
            BrollCandidate(
                candidate_id=_safe_stem(f"approved-{path.stem}-{suffix_hash}"),
                kind=cand_kind,
                provider="approved",
                title=path.stem,
                creator="Unknown",
                license="local_curated",
                source_url=str(path.resolve()),
                download_url=str(path.resolve()),
                local_path=str(path.resolve()),
                width=int(width),
                height=int(height),
                duration_sec=duration,
                query=query,
                relevance_score=_relevance_score(query, scoring_text),
            )
        )
    candidates.sort(key=lambda item: (-item.relevance_score, item.local_path))
    return candidates


def _vault_candidate_from_item(
    item: dict[str, Any],
    *,
    query: str,
    kind_filter: SearchKind = "any",
    orientation: Orientation = "landscape",
) -> BrollCandidate | None:
    """Map one vf-vault query-json item to a BrollCandidate."""
    media_type = str(item.get("media_type") or "").strip().lower()
    if media_type not in {"video", "image"}:
        path = Path(str(item.get("file_path") or item.get("local_path") or ""))
        suffix = path.suffix.lower()
        media_type = "video" if suffix in VIDEO_EXTENSIONS else "image"
    if kind_filter != "any" and media_type != kind_filter:
        return None
    raw_id = item.get("asset_id")
    try:
        asset_id = int(raw_id) if raw_id is not None else 0
    except (TypeError, ValueError):
        asset_id = 0
    local_raw = str(item.get("file_path") or item.get("local_path") or "").strip()
    if not local_raw:
        return None
    local = Path(local_raw).expanduser()
    width = int(item.get("width") or 0)
    height = int(item.get("height") or 0)
    duration = max(0.0, float(item.get("duration_ms") or 0) / 1000.0)
    if local.is_file():
        if media_type == "video":
            try:
                probe = probe_media(local)
            except CoreMediaError:
                return None
            if not probe.has_video:
                return None
            width, height = _display_dims(probe)
            duration = float(probe.duration_sec or duration)
        else:
            try:
                with Image.open(local) as image:
                    image.load()
                    width, height = image.size
            except (OSError, UnidentifiedImageError):
                return None
    if width > 0 and height > 0 and not _orientation_matches(width, height, orientation):
        return None
    score_raw = item.get("score")
    try:
        score = 1.0 if score_raw is None else float(score_raw)
    except (TypeError, ValueError):
        score = 1.0
    score = max(0.0, min(1.0, score))
    title = str(item.get("title") or local.stem)
    candidate_id = f"vault-{asset_id}" if asset_id > 0 else _safe_stem(f"vault-{local.stem}")
    license_value = str(item.get("license") or "local_curated")
    try:
        peak_frame_ms = max(0, int(item.get("peak_frame_ms") or 0))
    except (TypeError, ValueError):
        peak_frame_ms = 0
    tags = item.get("tags")
    return BrollCandidate(
        candidate_id=candidate_id,
        kind=media_type,  # type: ignore[arg-type]
        provider="vf_vault",
        title=title,
        creator=str(item.get("creator") or ""),
        license=license_value,
        license_version=str(item.get("license_version") or ""),
        relevance_score=score,
        attribution_required=license_value.upper().startswith("CC-BY"),
        source_url=_clean_source_url(item.get("source_url") or ""),
        download_url=local_raw,
        local_path=local_raw,
        width=max(0, width),
        height=max(0, height),
        duration_sec=max(0.0, duration),
        query=query,
        asset_id=asset_id,
        peak_frame_ms=peak_frame_ms,
        has_alpha=bool(item.get("has_alpha", False)),
        tags=[str(tag) for tag in tags] if isinstance(tags, list) else [],
    )


def _vault_search_candidates(
    query: str,
    kind: SearchKind,
    orientation: Orientation,
    limit: int,
    *,
    min_score: float,
    required_tags: Sequence[str] = (),
    prefer_tags: Sequence[str] = (),
    asset_ids: Sequence[int | str] | int | str | None = None,
    exclude_candidate_ids: Sequence[str] = (),
    recent_used_ids: Sequence[int | str] | int | str | None = None,
    cooldown_window: int = vault_adapter.DEFAULT_COOLDOWN_WINDOW,
    vault_data_dir: str | Path | None = None,
    vault_runner: object | None = None,
    vault_adapter_instance: object | None = None,
    reject_synthetic_media: bool = False,
    warnings_out: list[str] | None = None,
) -> list[BrollCandidate]:
    media_types: list[str] = ["video", "image"] if kind == "any" else [str(kind)]
    exclude_int_ids: list[int] = []
    for raw in exclude_candidate_ids:
        text = str(raw)
        if text.startswith("vault-"):
            text = text[len("vault-") :]
        if text.isdigit():
            exclude_int_ids.append(int(text))
    combined: list[BrollCandidate] = []
    seen: set[str] = set()
    for media_type in media_types:
        query_limit = (
            max(int(limit) * 3, 8)
            if reject_synthetic_media
            else int(limit)
        )
        query_kwargs = {
            "required_tags": required_tags,
            "prefer_tags": prefer_tags,
            "asset_ids": asset_ids,
            "orientation": orientation,
            "min_score": float(min_score),
            "limit": query_limit,
            "exclude_ids": exclude_int_ids,
            "recent_used_ids": recent_used_ids,
            "cooldown_window": int(cooldown_window),
            "strict_enum": True,
        }
        if vault_adapter_instance is not None:
            payload = vault_adapter_instance.query(media_type, query, **query_kwargs)
        else:
            payload = vault_adapter.query_vault(
                media_type,
                query,
                **query_kwargs,
                data_dir=vault_data_dir,
                runner=vault_runner,  # type: ignore[arg-type]
            )
        items = payload.get("results") or payload.get("items") or []
        if not isinstance(items, list):
            continue
        for item in items:
            if not isinstance(item, dict):
                continue
            if reject_synthetic_media and _raw_vault_item_is_synthetic(item):
                raw_id = item.get("asset_id") or item.get("id")
                label = (
                    f"vault-{raw_id}"
                    if raw_id not in (None, "")
                    else Path(
                        str(item.get("file_path") or item.get("local_path") or "vault")
                    ).stem
                )
                warning = f"broll_synthetic_media_blocked:{label}"
                if warnings_out is not None and warning not in warnings_out:
                    warnings_out.append(warning)
                continue
            candidate = _vault_candidate_from_item(
                item,
                query=query,
                kind_filter=kind,
                orientation=orientation,
            )
            if candidate is None or candidate.candidate_id in seen:
                continue
            if reject_synthetic_media and is_synthetic_media_candidate(
                candidate
            ):
                warning = (
                    f"broll_synthetic_media_blocked:"
                    f"{candidate.candidate_id}"
                )
                if warnings_out is not None and warning not in warnings_out:
                    warnings_out.append(warning)
                continue
            seen.add(candidate.candidate_id)
            combined.append(candidate)
    combined.sort(key=lambda item: (-item.relevance_score, item.asset_id, item.candidate_id))
    return combined[: max(0, int(limit))]


def _canonical_vault_value(value: Any) -> Any:
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, (list, tuple, set)):
        normalized = [_canonical_vault_value(item) for item in value]
        normalized.sort(
            key=lambda item: json.dumps(
                item,
                sort_keys=True,
                ensure_ascii=False,
                default=str,
            )
        )
        return normalized
    return str(value)


def _vault_query_key(
    media_type: str,
    query: str,
    kwargs: Mapping[str, Any],
) -> str:
    return json.dumps(
        {
            "media_type": str(media_type),
            "query": str(query),
            "kwargs": {
                str(key): _canonical_vault_value(value)
                for key, value in kwargs.items()
            },
        },
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
        default=str,
    )


def _vault_id_values(value: Any) -> list[int | str]:
    if value is None:
        return []
    if isinstance(value, (str, int)) and not isinstance(value, bool):
        return [value]
    if isinstance(value, Sequence):
        return [
            item
            for item in value
            if isinstance(item, (str, int)) and not isinstance(item, bool)
        ]
    return []


def _vault_batch_request(
    media_type: str,
    query: str,
    kwargs: Mapping[str, Any],
) -> dict[str, Any]:
    request: dict[str, Any] = {
        "media_type": str(media_type),
        "query": str(query),
        "required_tags": [
            str(tag) for tag in (kwargs.get("required_tags") or ())
        ],
        "prefer_tags": [
            str(tag) for tag in (kwargs.get("prefer_tags") or ())
        ],
        "asset_ids": _vault_id_values(kwargs.get("asset_ids")),
        "orientation": str(kwargs.get("orientation") or "any"),
        "min_score": float(kwargs.get("min_score", 0.0)),
        "limit": int(kwargs.get("limit", 10)),
        "exclude_ids": _vault_id_values(kwargs.get("exclude_ids")),
        "cooldown_window": int(
            kwargs.get("cooldown_window", vault_adapter.DEFAULT_COOLDOWN_WINDOW)
        ),
        "strict_enum": bool(kwargs.get("strict_enum", True)),
    }
    recent = kwargs.get("recent_used_ids")
    if recent is not None:
        request["recent_used_ids"] = _vault_id_values(recent)
    return request


class _PrefetchedVaultAdapter:
    """Serve batch-prefetched vault payloads and delegate everything else."""

    def __init__(
        self,
        base: Any,
        payloads: dict[str, dict[str, Any]],
    ) -> None:
        self._base = base
        self._payloads = payloads

    def query(
        self,
        media_type: str,
        query: str = "",
        **kwargs: Any,
    ) -> dict[str, Any]:
        key = _vault_query_key(media_type, query, kwargs)
        cached = self._payloads.get(key)
        if cached is None:
            return self._base.query(media_type, query, **kwargs)
        if not cached.get("ok", False):
            raise vault_adapter.VaultAdapterError(
                str(cached.get("error_code") or "vault_query_failed"),
                str(cached.get("error") or cached.get("message") or ""),
            )
        return cached

    def query_batch(
        self,
        queries: Sequence[Mapping[str, Any]],
    ) -> list[dict[str, Any]]:
        return self._base.query_batch(queries)

    def catalog_payload(self, *, force_refresh: bool = False) -> dict[str, Any]:
        return self._base.catalog_payload(force_refresh=force_refresh)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._base, name)


def _prefetch_broll_vault_adapter(
    unique: Mapping[tuple[str, str, str, int], dict[str, Any]],
    *,
    shared_adapter: Any,
    source_mode: str,
    min_score: float,
    required_tags: Sequence[str],
    prefer_tags: Sequence[str],
    asset_ids: Sequence[int | str] | int | str | None,
    vault_required_tags: Sequence[str],
    vault_prefer_tags: Sequence[str],
    vault_asset_ids: Sequence[int | str] | int | str | None,
    exclude_candidate_ids: Sequence[str] | None,
    recent_used_ids: Sequence[int | str] | int | str | None,
    cooldown_window: int,
) -> Any:
    if source_mode not in {"vault_first", "vault_only"} or len(unique) < 2:
        return shared_adapter
    combined_required = (*required_tags, *vault_required_tags)
    combined_prefer = (*prefer_tags, *vault_prefer_tags)
    effective_asset_ids = (
        asset_ids if asset_ids is not None else vault_asset_ids
    )
    requested_ids = _explicit_vault_asset_ids(asset_ids, vault_asset_ids)
    exclude_int_ids: list[int] = []
    for raw in exclude_candidate_ids or ():
        text = str(raw)
        if text.startswith("vault-"):
            text = text[len("vault-") :]
        if text.isdigit():
            exclude_int_ids.append(int(text))
    requests_by_key: dict[str, dict[str, Any]] = {}
    for item in unique.values():
        raw_query = str(item["query"]).strip()
        if not raw_query and not requested_ids:
            continue
        kind = str(item["kind"])
        orientation = str(item["orientation"])
        if (
            kind not in {"any", "video", "image"}
            or orientation not in {"landscape", "portrait", "any"}
        ):
            continue
        query = raw_query or "broll"
        query, _expanded = _sanitize_visual_query(
            query,
            context_text=str(item.get("context_text") or ""),
        )
        media_types = ["video", "image"] if kind == "any" else [kind]
        limit = int(item["limit"])
        for media_type in media_types:
            if requested_ids:
                kwargs: dict[str, Any] = {
                    "required_tags": (),
                    "prefer_tags": (),
                    "asset_ids": requested_ids,
                    "orientation": "any",
                    "min_score": 0.0,
                    "limit": max(max(1, limit), len(requested_ids)),
                    "exclude_ids": [],
                    "recent_used_ids": recent_used_ids,
                    "cooldown_window": int(cooldown_window),
                    "strict_enum": True,
                }
            else:
                kwargs = {
                    "required_tags": combined_required,
                    "prefer_tags": combined_prefer,
                    "asset_ids": effective_asset_ids,
                    "orientation": orientation,
                    "min_score": float(min_score),
                    "limit": limit,
                    "exclude_ids": exclude_int_ids,
                    "recent_used_ids": recent_used_ids,
                    "cooldown_window": int(cooldown_window),
                    "strict_enum": True,
                }
            key = _vault_query_key(media_type, query, kwargs)
            if key in requests_by_key:
                continue
            requests_by_key[key] = _vault_batch_request(
                media_type,
                query,
                kwargs,
            )
    if not requests_by_key:
        return shared_adapter
    ordered_keys = list(requests_by_key)
    responses = shared_adapter.query_batch(
        [requests_by_key[key] for key in ordered_keys]
    )
    payloads = {
        key: response
        for key, response in zip(ordered_keys, responses, strict=False)
    }
    if not payloads:
        return shared_adapter
    return _PrefetchedVaultAdapter(shared_adapter, payloads)


def _persist_catalog_locked(
    output_dir: Path,
    candidates: Sequence[BrollCandidate],
    extra_queries: dict[str, list[str]] | None = None,
    *,
    catalog_path: Path | None = None,
) -> None:
    catalog_path = (
        Path(catalog_path).expanduser()
        if catalog_path is not None
        else Path(output_dir) / "broll_catalog.json"
    )
    catalog: dict[str, Any] = {}
    if catalog_path.is_file():
        try:
            existing = json.loads(catalog_path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            existing = None
        if isinstance(existing, dict):
            catalog = existing
    for candidate in candidates:
        if not candidate.local_path:
            continue
        _existing = catalog.get(candidate.candidate_id)
        _queries: list[str] = []
        if isinstance(_existing, dict):
            _prev = _existing.get("queries")
            if isinstance(_prev, list):
                _queries = [str(q) for q in _prev]
            elif _existing.get("query"):
                _queries = [str(_existing["query"])]
        if candidate.query and candidate.query not in _queries:
            _queries.append(candidate.query)
        for _extra_q in (extra_queries or {}).get(candidate.candidate_id, []):
            if _extra_q and _extra_q not in _queries:
                _queries.append(_extra_q)
        catalog[candidate.candidate_id] = {
            "queries": _queries,
            "queries_matched": list(_queries),
            "candidate_id": candidate.candidate_id,
            "local_path": candidate.local_path,
            "kind": candidate.kind,
            "title": candidate.title,
            "creator": candidate.creator,
            "license": candidate.license,
            "license_version": candidate.license_version,
            "source_url": candidate.source_url,
            "width": candidate.width,
            "height": candidate.height,
            "duration_sec": candidate.duration_sec,
            "attribution_required": (candidate.attribution_required),
            "download_location": candidate.download_location,
            "provider": candidate.provider,
            "query": candidate.query,
            "asset_id": candidate.asset_id,
            "peak_frame_ms": candidate.peak_frame_ms,
            "has_alpha": candidate.has_alpha,
            "tags": list(candidate.tags),
        }
    for _cid, _qs in (extra_queries or {}).items():
        _entry = catalog.get(_cid)
        if not isinstance(_entry, dict):
            continue
        _merged = [str(q) for q in (_entry.get("queries") or [])]
        for _q in _qs:
            if _q and _q not in _merged:
                _merged.append(_q)
        _entry["queries"] = _merged
        _entry["queries_matched"] = list(_merged)
    if not catalog:
        return
    _hydrate_broll_pool(candidates)
    catalog_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = catalog_path.with_name(f".{catalog_path.name}.tmp.{uuid4().hex}")
    try:
        temporary.write_text(
            json.dumps(catalog, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        os.replace(temporary, catalog_path)
    finally:
        temporary.unlink(missing_ok=True)


def _persist_catalog(
    output_dir: Path,
    candidates: Sequence[BrollCandidate],
    extra_queries: dict[str, list[str]] | None = None,
    *,
    catalog_path: Path | None = None,
) -> None:
    with _CATALOG_LOCK:
        _persist_catalog_locked(
            output_dir,
            candidates,
            extra_queries,
            catalog_path=catalog_path,
        )


_AI_GENERATED_MARKERS = (
    "ai generated",
    "ai-generated",
    "midjourney",
    "dall-e",
    "dalle",
    "stable diffusion",
    "sora",
    "generative ai",
    "generated by ai",
    "ai art",
)


def is_ai_generated_candidate(candidate: BrollCandidate) -> bool:
    """True for unambiguously AI-generated media (never approved).

    Approved local media is always trusted; detection requires
    explicit phrases/markers, never the bare token ``ai``.
    """
    if candidate.provider == "approved":
        return False
    haystack = " ".join(
        [
            candidate.title or "",
            candidate.creator or "",
            candidate.query or "",
            candidate.source_url or "",
        ]
    ).casefold()
    haystack = haystack.replace("_", " ").replace("-", " ")
    return any(marker in haystack for marker in _AI_GENERATED_MARKERS)


_AI_GENERATED_BOOL_KEYS = (
    "is_ai",
    "ai_generated",
    "isAiGenerated",
    "aiGenerated",
)
_AI_GENERATED_TEXT_RE = re.compile(
    r"\bai[\s_-]?generated\b|midjourney|stable\s+diffusion|"
    r"dall-?e|generative\s+ai",
    re.IGNORECASE,
)


def _is_ai_generated_item(
    raw_payload: dict[str, Any] | None,
    title: str,
    tags: str | list[str] | None = None,
) -> bool:
    """Structural AI-generated check on raw provider payloads.

    True when boolean AI flags are set, ``content_type == "ai"``,
    or title/tags text carries explicit AI-generation markers.
    """
    payload = raw_payload if isinstance(raw_payload, dict) else {}
    for key in _AI_GENERATED_BOOL_KEYS:
        if payload.get(key) is True:
            return True
    if str(payload.get("content_type") or "").casefold() == "ai":
        return True
    if isinstance(tags, list):
        tags_text = " ".join(str(tag) for tag in tags)
    else:
        tags_text = str(tags or "")
    haystack = " ".join(
        [
            str(title or ""),
            tags_text,
            str(payload.get("tags") or ""),
            str(payload.get("title") or ""),
            str(payload.get("alt_description") or ""),
        ]
    )
    return bool(_AI_GENERATED_TEXT_RE.search(haystack))


_GENERIC_SCENE_FALLBACKS: dict[str, str] = {
    "person": "portrait person natural light",
    "people": "crowd walking city street",
    "man": "man working laptop office",
    "woman": "woman smiling portrait sunlight",
    "human": "human hands working tools",
    "thing": "everyday objects wooden table",
    "tech": "technology circuit board macro",
    "technology": "technology circuit board macro",
    "ai": "robotic arm laboratory closeup",
    "data": "data center server room",
    "work": "person working laptop office",
    "business": "business meeting office glass",
    "money": "coins wallet wooden table",
    "world": "earth globe space view",
    "time": "hourglass time passing sand",
    "life": "daily life morning routine",
    "video": "cinema camera filming scene",
    "image": "photography camera lens studio",
    "system": "computer system screens monitoring",
    "pessoa": "portrait person natural light",
    "pessoas": "crowd walking city street",
    "tecnologia": "technology circuit board macro",
    "trabalho": "person working laptop office",
    "dinheiro": "coins wallet wooden table",
    "mundo": "earth globe space view",
    "tempo": "hourglass time passing sand",
}


def _sanitize_visual_query(query: str, *, context_text: str = "") -> tuple[str, bool]:
    """Expand single generic terms into concrete visual scenes.

    Returns ``(query, expanded)``; only 1-token queries in the
    banned set are rewritten (context keywords win, then the
    per-term fallback scene).
    """
    tokens = _fold_tokens(query)
    if len(tokens) != 1 or tokens[0] not in _GENERIC_BANNED_FOLDED:
        return query, False
    scene = _scene_for_folded(f"{query} {context_text}")
    if scene is None:
        scene = _GENERIC_SCENE_FALLBACKS.get(tokens[0])
    if scene is None:
        return query, False
    return scene, True


def _explicit_vault_asset_ids(
    asset_ids: Sequence[int | str] | int | str | None,
    vault_asset_ids: Sequence[int | str] | int | str | None,
) -> list[int]:
    raw = asset_ids if asset_ids is not None else vault_asset_ids
    if raw is None:
        return []
    values: Sequence[object]
    if isinstance(raw, (int, str)) and not isinstance(raw, bool):
        values = [raw]
    else:
        values = list(raw)
    ids: list[int] = []
    for value in values:
        if isinstance(value, bool):
            continue
        if isinstance(value, int):
            candidate = value
        else:
            text = str(value).strip()
            if text.startswith("vault-"):
                text = text[len("vault-") :]
            match = re.match(r"^\s*(\d+)", text)
            if match is None:
                continue
            candidate = int(match.group(1))
        if candidate > 0 and candidate not in ids:
            ids.append(candidate)
    return ids


def _search_broll_explicit_vault_ids(
    requested_ids: Sequence[int],
    *,
    query: str,
    output: Path,
    kind: SearchKind,
    limit: int,
    source_mode: str,
    persist_catalog: bool,
    recent_used_ids: Sequence[int | str] | int | str | None,
    cooldown_window: int,
    vault_data_dir: str | Path | None,
    vault_runner: object | None,
    vault_adapter_instance: object | None,
    reject_synthetic_media: bool = False,
) -> tuple[list[BrollCandidate], list[str]]:
    warnings: list[str] = []
    vault_unavailable_code = ""
    try:
        candidates = _vault_search_candidates(
            query,
            kind,
            "any",
            max(max(1, int(limit)), len(requested_ids)),
            min_score=0.0,
            required_tags=(),
            prefer_tags=(),
            asset_ids=list(requested_ids),
            exclude_candidate_ids=(),
            recent_used_ids=recent_used_ids,
            cooldown_window=cooldown_window,
            vault_data_dir=vault_data_dir,
            vault_runner=vault_runner,
            vault_adapter_instance=vault_adapter_instance,
            reject_synthetic_media=reject_synthetic_media,
            warnings_out=warnings,
        )
    except vault_adapter.VaultAdapterError as exc:
        if exc.code in {"invalid_enum_tag", "vault_invalid_request"}:
            raise ValueError(str(exc)) from exc
        candidates = []
        vault_unavailable_code = str(exc.code or "vault_unavailable")
    candidates = [
        candidate
        for candidate in candidates
        if candidate.local_path
        and Path(candidate.local_path).expanduser().is_file()
        and not (
            reject_synthetic_media
            and is_synthetic_media_candidate(candidate)
        )
    ]
    found_ids = {
        int(candidate.asset_id)
        for candidate in candidates
        if int(candidate.asset_id) > 0
    }
    missing_ids = [
        asset_id
        for asset_id in requested_ids
        if asset_id not in found_ids
    ]
    for asset_id in missing_ids:
        warning = f"vault_asset_id_not_found:{asset_id}"
        if warning not in warnings:
            warnings.append(warning)
    if missing_ids and source_mode == "vault_only":
        if reject_synthetic_media:
            raise DarkBrollInsufficientRealMediaError(
                "vault asset_ids indisponíveis para mídia real"
            )
        raise ValueError(f"vault_asset_id_not_found:{missing_ids[0]}")
    if vault_unavailable_code:
        warnings.append(
            f"vault_unavailable: {_sanitize_error_text(vault_unavailable_code)}"
        )
    requested_set = set(requested_ids)
    results = [
        candidate
        for candidate in candidates
        if int(candidate.asset_id) in requested_set
    ][: max(1, int(limit))]
    if (
        reject_synthetic_media
        and not results
        and DARK_BROLL_INSUFFICIENT_ERROR_CODE not in warnings
    ):
        warnings.append(DARK_BROLL_INSUFFICIENT_ERROR_CODE)
    if persist_catalog and results:
        _persist_catalog(output, results)
    return results, warnings


_LOCAL_SLICE_MIN_DURATION_SEC = 8.0


def _fallback_query_variants(query: str) -> list[str]:
    variants: list[str] = []
    for index in range(3):
        candidate = sanitize_search_query_en(query, fallback_index=index)
        if candidate and candidate.casefold() not in {
            query.casefold(),
            *(item.casefold() for item in variants),
        }:
            variants.append(candidate)
    for index in range(len(_FALLBACK_QUERIES)):
        candidate = _FALLBACK_QUERIES[index]
        if candidate and candidate.casefold() not in {
            query.casefold(),
            *(item.casefold() for item in variants),
        }:
            variants.append(candidate)
        if len(variants) >= 4:
            break
    return variants[:4]


def _candidate_key_is_used(
    used_ids: set[str] | None,
    used_lock: threading.Lock | None,
    candidate_id: str,
) -> bool:
    if not used_ids or not candidate_id:
        return False
    prefix = f"{candidate_id}|"
    if used_lock is not None:
        with used_lock:
            return any(
                key == candidate_id or key.startswith(prefix)
                for key in used_ids
            )
    return any(
        key == candidate_id or key.startswith(prefix)
        for key in used_ids
    )


def _local_pool_slice_candidates(
    query: str,
    kind: SearchKind,
    orientation: Orientation,
    limit: int,
    local_media_dir: Path | str | None,
    output: Path,
    *,
    excluded_ids: set[str],
    warnings_out: list[str] | None = None,
    source_paths: Sequence[Path | str] = (),
    used_ids: set[str] | None = None,
    used_lock: threading.Lock | None = None,
    reject_synthetic_media: bool = False,
) -> list[BrollCandidate]:
    if limit <= 0:
        return []
    del kind  # video slices can fill either modality as complement fallback
    slice_sources: list[Path] = []
    seen_paths: set[str] = set()
    roots: list[Path] = []
    if local_media_dir:
        root = Path(local_media_dir).expanduser()
        if root.is_dir() and not (
            reject_synthetic_media and is_synthetic_media_path(root)
        ):
            roots.append(root)
    for root in roots:
        for path in _local_candidate_paths(root, VIDEO_EXTENSIONS):
            if reject_synthetic_media and is_synthetic_media_path(path):
                continue
            resolved = str(path.resolve())
            if resolved not in seen_paths:
                seen_paths.add(resolved)
                slice_sources.append(path)
    for raw_path in source_paths:
        path = Path(raw_path).expanduser()
        if reject_synthetic_media and is_synthetic_media_path(path):
            continue
        if not path.is_file():
            continue
        resolved = str(path.resolve())
        if resolved not in seen_paths:
            seen_paths.add(resolved)
            slice_sources.append(path)
    if not slice_sources:
        return []
    slice_root = output / "broll_source_slices"
    max_clips = max(
        32,
        min(128, max(12, int(limit) * 16)),
    )
    results: list[BrollCandidate] = []
    for path in slice_sources:
        if len(results) >= limit:
            break
        try:
            probe = probe_media(path)
        except (CoreMediaError, OSError):
            continue
        if (
            not probe.has_video
            or float(probe.duration_sec or 0.0)
            < _LOCAL_SLICE_MIN_DURATION_SEC
        ):
            continue
        try:
            sliced = slice_broll_source(
                path,
                slice_root,
                min_sec=3.0,
                max_sec=6.0,
                max_clips=max_clips,
                query=query,
            )
        except (CoreMediaError, OSError, ValueError) as exc:
            if warnings_out is not None:
                warning = (
                    f"broll_local_slice_failed:{path.name}:"
                    f"{type(exc).__name__}"
                )
                if warning not in warnings_out:
                    warnings_out.append(warning)
            continue
        for candidate in sliced:
            if len(results) >= limit:
                break
            if candidate.candidate_id in excluded_ids:
                continue
            if _candidate_key_is_used(
                used_ids,
                used_lock,
                candidate.candidate_id,
            ):
                continue
            if max(candidate.width, candidate.height) < MIN_LONG_SIDE:
                continue
            if not _orientation_matches(
                candidate.width,
                candidate.height,
                orientation,
            ):
                continue
            if reject_synthetic_media and is_synthetic_media_candidate(
                candidate
            ):
                continue
            results.append(candidate.model_copy(update={"query": query}))
    return results


def _expand_real_video_slices(
    candidates: Sequence[BrollCandidate],
    output: Path,
    *,
    query: str,
    limit: int,
    warnings_out: list[str] | None = None,
) -> list[BrollCandidate]:
    """Slice long real video candidates into 4-8 s distinct clips."""
    expanded = list(candidates)
    if not expanded or len(expanded) >= limit:
        return expanded
    seen_ids = {candidate.candidate_id for candidate in expanded}
    seen_paths = {
        str(Path(candidate.local_path).expanduser().resolve())
        for candidate in expanded
        if candidate.local_path
    }
    slice_root = output / "broll_source_slices"
    for candidate in list(candidates):
        if len(expanded) >= limit:
            break
        if candidate.kind != "video":
            continue
        if candidate.duration_sec < 10.0:
            continue
        local_raw = str(candidate.local_path or "").strip()
        if not local_raw:
            continue
        local = Path(local_raw).expanduser()
        if not local.is_file() or is_synthetic_media_path(local):
            continue
        try:
            sliced = slice_broll_source(
                local,
                slice_root,
                min_sec=4.0,
                max_sec=8.0,
                max_clips=DARK_FULL_COVER_MAX_SLICES_PER_VIDEO,
                query=query,
            )
        except (CoreMediaError, OSError, ValueError) as exc:
            if warnings_out is not None:
                warning = (
                    f"broll_real_video_slice_failed:{local.name}:"
                    f"{type(exc).__name__}"
                )
                if warning not in warnings_out:
                    warnings_out.append(warning)
            continue
        for item in sliced:
            if len(expanded) >= limit:
                break
            if item.candidate_id in seen_ids:
                continue
            resolved_slice = str(Path(item.local_path).expanduser().resolve())
            if resolved_slice in seen_paths:
                continue
            seen_ids.add(item.candidate_id)
            seen_paths.add(resolved_slice)
            expanded.append(
                item.model_copy(
                    update={
                        "provider": candidate.provider,
                        "creator": candidate.creator,
                        "license": candidate.license,
                        "license_version": candidate.license_version,
                        "source_url": candidate.source_url,
                        "query": query,
                    }
                )
            )
    return expanded


_CATALOG_PROVIDER_VALUES = frozenset(
    {
        "approved",
        "vf_vault",
        "pexels",
        "pixabay",
        "unsplash",
        "coverr",
        "openverse",
        "wikimedia",
        "archive",
        "nasa",
        "local",
    }
)


def _read_shared_catalog_entries(
    catalog_path: Path,
) -> list[tuple[str, dict[str, Any]]]:
    try:
        if not catalog_path.is_file():
            return []
        payload = json.loads(catalog_path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return []
    collected: list[tuple[str, dict[str, Any]]] = []
    seen: set[str] = set()

    def _add(key: str, entry: Mapping[str, Any]) -> None:
        normalized = dict(entry)
        candidate_id = str(
            normalized.get("candidate_id") or key or ""
        ).strip()
        if not candidate_id:
            raw_local = str(
                normalized.get("local_path")
                or normalized.get("download_url")
                or ""
            ).strip()
            if raw_local:
                candidate_id = _safe_stem(f"shared-{Path(raw_local).stem}")
        if not candidate_id or candidate_id in seen:
            return
        if not any(
            key_name in normalized
            for key_name in ("local_path", "download_url", "kind")
        ):
            return
        normalized["candidate_id"] = candidate_id
        seen.add(candidate_id)
        collected.append((candidate_id, normalized))

    def _collect(value: Any) -> None:
        if isinstance(value, Mapping):
            if isinstance(value.get("candidates"), (Mapping, list, tuple)):
                _collect(value["candidates"])
            if isinstance(value.get("items"), (Mapping, list, tuple)):
                _collect(value["items"])
            if isinstance(value.get("results"), (list, tuple)):
                _collect(value["results"])
            if any(
                key_name in value
                for key_name in ("local_path", "download_url")
            ) and (
                "candidate_id" in value
                or "kind" in value
                or "query" in value
            ):
                _add(str(value.get("candidate_id") or ""), value)
                return
            for key, item in value.items():
                if not isinstance(item, Mapping):
                    continue
                if str(key) in {"filter_stats", "queries", "query"}:
                    continue
                _add(str(key), item)
        elif isinstance(value, (list, tuple)):
            for item in value:
                if isinstance(item, Mapping):
                    _collect(item)

    _collect(payload)
    return collected


def _shared_catalog_candidate(
    entry: Mapping[str, Any],
    fallback_id: str,
    *,
    query: str,
    catalog_dir: Path,
    output: Path,
    pool_roots: Sequence[Path],
    reject_synthetic_media: bool,
) -> BrollCandidate | None:
    raw_local = str(
        entry.get("local_path")
        or entry.get("file_path")
        or entry.get("download_url")
        or ""
    ).strip()
    if not raw_local:
        return None
    raw_path = Path(raw_local).expanduser()
    candidates: list[Path] = []
    if raw_path.is_absolute():
        candidates.append(raw_path)
    else:
        candidates.extend(
            [
                catalog_dir / raw_path,
                output / raw_path,
                *(root / raw_path for root in pool_roots),
            ]
        )
    if raw_path.name:
        candidates.extend(root / raw_path.name for root in pool_roots)
    local: Path | None = None
    for candidate_path in candidates:
        try:
            if (
                candidate_path.is_file()
                and candidate_path.stat().st_size > 0
            ):
                local = candidate_path.resolve()
                break
        except OSError:
            continue
    if local is None:
        return None
    kind_raw = str(entry.get("kind") or "").strip().casefold()
    if kind_raw not in {"video", "image"}:
        suffix = local.suffix.lower()
        if suffix in VIDEO_EXTENSIONS:
            kind_raw = "video"
        elif suffix in IMAGE_EXTENSIONS:
            kind_raw = "image"
        else:
            return None
    provider_raw = str(entry.get("provider") or "local").strip().casefold()
    if provider_raw in {"vault", "vf-vault"}:
        provider_raw = "vf_vault"
    if provider_raw not in _CATALOG_PROVIDER_VALUES:
        provider_raw = "local"
    raw_tags = entry.get("tags")
    tags = (
        [str(tag) for tag in raw_tags]
        if isinstance(raw_tags, list)
        else []
    )
    title = str(entry.get("title") or local.stem)
    source_type = str(
        entry.get("source_type") or entry.get("origin") or ""
    )
    if str(entry.get("source_type") or "").strip().casefold() in {
        "synthetic",
        "generated",
        "fixture",
        "placeholder",
    }:
        source_type = str(entry.get("source_type") or "")
    raw_queries = entry.get("queries")
    query_list: list[str] = []
    if isinstance(raw_queries, list):
        query_list = [str(item) for item in raw_queries if str(item).strip()]
    elif isinstance(entry.get("queries_matched"), list):
        query_list = [
            str(item)
            for item in entry["queries_matched"]
            if str(item).strip()
        ]
    entry_query = str(entry.get("query") or "").strip()
    if entry_query and entry_query not in query_list:
        query_list.append(entry_query)
    try:
        width = max(0, int(entry.get("width") or 0))
        height = max(0, int(entry.get("height") or 0))
    except (TypeError, ValueError):
        width, height = 0, 0
    try:
        duration_sec = max(0.0, float(entry.get("duration_sec") or 0.0))
    except (TypeError, ValueError):
        duration_sec = 0.0
    try:
        asset_id = max(0, int(entry.get("asset_id") or 0))
    except (TypeError, ValueError):
        asset_id = 0
    try:
        peak_frame_ms = max(0, int(entry.get("peak_frame_ms") or 0))
    except (TypeError, ValueError):
        peak_frame_ms = 0
    candidate_id = str(
        entry.get("candidate_id") or fallback_id or ""
    ).strip()
    if not candidate_id:
        return None
    if reject_synthetic_media and is_synthetic_media_metadata(
        paths=[local, raw_local, entry.get("source_url")],
        tags=tags,
        source_type=source_type,
        title=title,
    ):
        return None
    query_norm = " ".join(query.casefold().split())
    haystack = " ".join(
        [
            title,
            entry_query,
            *query_list,
            str(entry.get("creator") or ""),
        ]
    ).casefold()
    exact = any(
        " ".join(item.casefold().split()) == query_norm
        for item in query_list
        if item.strip()
    ) or (
        bool(entry_query)
        and " ".join(entry_query.casefold().split()) == query_norm
    )
    query_terms = set(_fold_tokens(query))
    overlap = len(query_terms & set(_fold_tokens(haystack)))
    overlap_ratio = (
        overlap / len(query_terms) if query_terms else 0.0
    )
    score = max(
        _relevance_score(query, haystack),
        0.35 + (0.40 if exact else 0.0) + 0.20 * overlap_ratio,
    )
    score = max(0.0, min(1.0, score))
    license_value = str(
        entry.get("license") or "local_curated"
    )
    try:
        return BrollCandidate(
            candidate_id=candidate_id,
            kind=kind_raw,  # type: ignore[arg-type]
            provider=provider_raw,  # type: ignore[arg-type]
            title=title,
            creator=str(entry.get("creator") or ""),
            license=license_value,
            license_version=str(entry.get("license_version") or ""),
            relevance_score=score,
            attribution_required=bool(
                entry.get("attribution_required")
                or license_value.upper().startswith("CC-BY")
            ),
            download_location=str(entry.get("download_location") or ""),
            source_url=_clean_source_url(
                entry.get("source_url") or ""
            ),
            download_url=str(
                entry.get("download_url") or local
            ),
            local_path=str(local),
            width=width,
            height=height,
            duration_sec=duration_sec,
            query=query,
            asset_id=asset_id,
            peak_frame_ms=peak_frame_ms,
            has_alpha=bool(entry.get("has_alpha", False)),
            tags=tags,
        )
    except ValueError:
        return None


def _shared_catalog_candidates(
    catalog_path: Path,
    *,
    output: Path,
    query: str,
    kind: SearchKind,
    orientation: Orientation,
    limit: int,
    excluded_ids: set[str],
    used_ids: set[str] | None,
    used_lock: threading.Lock | None,
    reject_synthetic_media: bool,
    filter_stats: dict[str, Any] | None = None,
    stats_lock: threading.Lock | None = None,
    min_long_side: int = MIN_LONG_SIDE,
) -> list[BrollCandidate]:
    if limit <= 0 or not catalog_path.is_file():
        return []
    pool_roots = [default_broll_pool_dir()]
    media_pool = os.environ.get("VF_STUDIO_MEDIA_POOL_DIR", "").strip()
    if media_pool:
        candidate_pool = Path(media_pool).expanduser() / "broll"
        if candidate_pool not in pool_roots:
            pool_roots.append(candidate_pool)
    entries = _read_shared_catalog_entries(catalog_path)
    available: list[BrollCandidate] = []
    for fallback_id, entry in entries:
        candidate = _shared_catalog_candidate(
            entry,
            fallback_id,
            query=query,
            catalog_dir=catalog_path.parent,
            output=output,
            pool_roots=pool_roots,
            reject_synthetic_media=reject_synthetic_media,
        )
        if candidate is None:
            if reject_synthetic_media:
                _record_filter_stat(
                    filter_stats,
                    "synthetic_media_filtered",
                    provider=str(entry.get("provider") or "shared"),
                    query=query,
                    lock=stats_lock,
                )
            continue
        if candidate.candidate_id in excluded_ids:
            continue
        if kind != "any" and candidate.kind != kind:
            continue
        if (
            candidate.width > 0
            and candidate.height > 0
            and max(candidate.width, candidate.height) < min_long_side
        ):
            _record_filter_stat(
                filter_stats,
                "low_resolution_rejected",
                provider=candidate.provider,
                query=query,
                lock=stats_lock,
            )
            continue
        if not _orientation_matches(
            candidate.width,
            candidate.height,
            orientation,
        ):
            continue
        available.append(candidate)
    available.sort(
        key=lambda item: (
            -item.relevance_score,
            item.candidate_id,
        )
    )
    selected: list[BrollCandidate] = []
    for candidate in available:
        if len(selected) >= limit:
            break
        claim_key = (
            f"{candidate.candidate_id}|"
            f"{candidate.download_url or candidate.local_path}"
        )
        if not _claim_used(used_ids, used_lock, claim_key):
            continue
        selected.append(candidate)
    return selected


def _pool_media_roots() -> list[Path]:
    roots = [default_broll_pool_dir()]
    media_pool = os.environ.get("VF_STUDIO_MEDIA_POOL_DIR", "").strip()
    if media_pool:
        candidate = Path(media_pool).expanduser() / "broll"
        if candidate not in roots:
            roots.append(candidate)
    return [root for root in roots if root.is_dir()]


def _pool_media_paths(
    *,
    kind: Literal["video", "image"],
) -> list[Path]:
    extensions = VIDEO_EXTENSIONS if kind == "video" else IMAGE_EXTENSIONS
    paths: list[Path] = []
    seen: set[str] = set()
    for root in _pool_media_roots():
        try:
            candidates = sorted(root.rglob("*"))
        except OSError:
            continue
        for path in candidates:
            try:
                if not path.is_file() or path.suffix.lower() not in extensions:
                    continue
            except OSError:
                continue
            resolved = str(path.resolve())
            if resolved in seen:
                continue
            seen.add(resolved)
            paths.append(path)
    return paths


def search_broll(
    query: str,
    output_dir: Path,
    *,
    kind: SearchKind = "any",
    orientation: Orientation = "landscape",
    limit: int = 5,
    page: int = 1,
    local_media_dir: Path | str | None = None,
    source_broll_paths: Sequence[Path | str] | None = None,
    providers: Sequence[str] | None = None,
    transport: httpx.BaseTransport | None = None,
    min_long_side: int = MIN_LONG_SIDE,
    allow_ai_generated: bool = False,
    reject_synthetic_media: bool = False,
    use_cache: bool = True,
    client: httpx.Client | None = None,
    persist_catalog: bool = True,
    shared_cache_dir: str | Path | None = None,
    rate_limit_state: _RateLimitBreaker | None = None,
    source_mode: VaultSourceMode = "vault_first",
    approved_dir: str | Path | None = None,
    allow_external_fallback: bool | None = None,
    min_score: float = 0.22,
    required_tags: Sequence[str] = (),
    prefer_tags: Sequence[str] = (),
    asset_ids: Sequence[int | str] | int | str | None = None,
    recent_used_ids: Sequence[int | str] | int | str | None = None,
    cooldown_window: int = vault_adapter.DEFAULT_COOLDOWN_WINDOW,
    vault_data_dir: str | Path | None = None,
    vault_runner: object | None = None,
    vault_adapter_instance: object | None = None,
    use_vault_broll: bool = False,
    vault_required_tags: Sequence[str] = (),
    vault_prefer_tags: Sequence[str] = (),
    vault_asset_ids: Sequence[int | str] | int | str | None = None,
    vault_recent_used_ids: Sequence[int | str] | int | str | None = None,
    _used_ids: set[str] | None = None,
    _used_lock: threading.Lock | None = None,
    context_text: str = "",
    min_relevance_score: float = 0.18,
    exclude_candidate_ids: Sequence[str] | None = None,
    _filter_stats: dict[str, Any] | None = None,
    _persist_filter_stats_output: bool = True,
    _allow_fallback: bool = True,
    _deadline_monotonic: float | None = None,
    _provider_rotation: int = 0,
    shared_broll_catalog_path: str | Path | None = None,
    offline: bool = False,
) -> tuple[list[BrollCandidate], list[str]]:
    """Vault-first cascade with automatic external fallback and safe downloads."""
    load_workspace_env()
    if offline:
        allow_external_fallback = False
        source_mode = "vault_only"
    if allow_external_fallback is None:
        allow_external_fallback = source_mode == "vault_first"
    requested_asset_ids = _explicit_vault_asset_ids(
        asset_ids, vault_asset_ids
    )
    query = query.strip()
    if not query and not requested_asset_ids:
        raise ValueError("missing_broll_query")
    if not query:
        query = "broll"
    query, _generic_expanded = _sanitize_visual_query(query, context_text=context_text)
    if kind not in {"any", "video", "image"}:
        raise ValueError("invalid_kind")
    if orientation not in {"landscape", "portrait", "any"}:
        raise ValueError("invalid_orientation")
    if limit < 0:
        raise ValueError("invalid_limit")
    if limit == 0:
        return [], []
    kinds: list[Literal["video", "image"]] = ["video", "image"] if kind == "any" else [kind]
    output = Path(output_dir)
    filter_stats = (
        _filter_stats
        if isinstance(_filter_stats, dict)
        else _new_filter_stats()
    )
    _ensure_filter_stats(filter_stats)
    stats_lock = threading.Lock()
    excluded_ids = set(exclude_candidate_ids or [])
    excluded_queries: dict[str, list[str]] = {}
    results: list[BrollCandidate] = []
    warnings: list[str] = []
    vault_slice_sources: list[Path] = []
    deadline = _deadline_monotonic

    def _deadline_exceeded() -> bool:
        return deadline is not None and time.monotonic() >= deadline

    def _finalize(items: list[BrollCandidate], limit_value: int) -> list[BrollCandidate]:
        if not reject_synthetic_media or not items:
            return items[:limit_value]
        return _expand_real_video_slices(
            items,
            output,
            query=query,
            limit=limit_value,
            warnings_out=warnings,
        )[:limit_value]
    vault_slice_discovery_attempted = False

    def _reject_synthetic_candidate(
        candidate: BrollCandidate,
        provider_label: str = "",
    ) -> bool:
        if not reject_synthetic_media:
            return False
        if not is_synthetic_media_candidate(candidate):
            return False
        warning = (
            f"broll_synthetic_media_blocked:"
            f"{candidate.candidate_id}"
        )
        if warning not in warnings:
            warnings.append(warning)
        _record_filter_stat(
            filter_stats,
            "synthetic_media_filtered",
            provider=candidate.provider or provider_label or "unknown",
            query=query,
            lock=stats_lock,
        )
        return True

    cache = (
        SearchCache(
            resolve_shared_cache_dir(output, shared_cache_dir),
            ttl_sec=86400.0,
        )
        if use_cache
        else None
    )
    cache_namespace = "broll"
    normalized_query = " ".join(query.casefold().split())
    cache_key = (
        f"{normalized_query}|{kind}|{orientation}|{source_mode}"
        f"{'|reject_synthetic' if reject_synthetic_media else ''}"
    )

    def _cache_store_results(items: Sequence[BrollCandidate]) -> None:
        if cache is None or not items:
            return
        cache.set(
            cache_namespace,
            cache_key,
            [candidate.model_dump(mode="json") for candidate in items],
        )

    def _restore_cache() -> list[BrollCandidate] | None:
        if cache is None:
            return None
        cached_items = cache.get(cache_namespace, cache_key)
        if cached_items is None:
            return None
        restored: list[BrollCandidate] = []
        downloads_dir = _shared_downloads_dir(output, shared_cache_dir)
        for raw_item in cached_items:
            try:
                candidate = BrollCandidate.model_validate(raw_item)
            except Exception:  # noqa: BLE001 - stale cache refetches
                return None
            local = Path(str(candidate.local_path or "")).expanduser()
            if not local.is_file():
                cached_file = _cached_download_file(
                    downloads_dir,
                    local.name,
                )
                if cached_file is None:
                    return None
                destination = output / "broll_pool" / local.name
                try:
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(cached_file, destination)
                except OSError:
                    return None
                candidate = candidate.model_copy(
                    update={"local_path": str(destination.resolve())}
                )
                local = destination
            if candidate.candidate_id in excluded_ids:
                continue
            if _reject_synthetic_candidate(candidate, "cache"):
                continue
            claim_key = (
                f"{candidate.candidate_id}|"
                f"{candidate.download_url or candidate.local_path}"
            )
            if not _claim_used(_used_ids, _used_lock, claim_key):
                continue
            restored.append(candidate)
        return restored or None

    def _run_fallback_cascade(*, local_only: bool = False) -> None:
        if not _allow_fallback or limit <= 0 or len(results) >= limit:
            return
        attempts: list[tuple[str, SearchKind]] = []
        for fallback_query in _fallback_query_variants(query)[:2]:
            attempts.append((fallback_query, kind))
        allow_complement = kind == "image" or (
            kind == "video"
            and source_mode
            in {"vault_first", "vault_only", "auto", "approved_only"}
        )
        if allow_complement:
            complement: SearchKind = (
                "image" if kind == "video" else "video"
            )
            for fallback_query in (query, *_fallback_query_variants(query)[:2]):
                attempts.append((fallback_query, complement))
        seen_attempts: set[tuple[str, str]] = set()
        for attempt_query, attempt_kind in attempts:
            if len(results) >= limit or _deadline_exceeded():
                break
            attempt_key = (attempt_query.casefold(), str(attempt_kind))
            if attempt_key in seen_attempts:
                continue
            seen_attempts.add(attempt_key)
            exclude = list(
                dict.fromkeys(
                    [
                        *excluded_ids,
                        *(candidate.candidate_id for candidate in results),
                    ]
                )
            )
            fallback_items, fallback_warnings = search_broll(
                attempt_query,
                output,
                kind=attempt_kind,
                orientation=orientation,
                limit=max(1, limit - len(results)),
                page=page,
                local_media_dir=local_media_dir,
                source_broll_paths=source_broll_paths,
                providers=providers,
                transport=transport,
                min_long_side=min_long_side,
                allow_ai_generated=allow_ai_generated,
                reject_synthetic_media=reject_synthetic_media,
                use_cache=use_cache,
                client=client,
                persist_catalog=False,
                shared_cache_dir=shared_cache_dir,
                rate_limit_state=rate_limit_state,
                source_mode=(
                    "vault_only" if local_only else source_mode
                ),
                approved_dir=approved_dir,
                allow_external_fallback=(
                    False if local_only else allow_external_fallback
                ),
                min_score=min_score,
                required_tags=required_tags,
                prefer_tags=prefer_tags,
                asset_ids=asset_ids,
                recent_used_ids=recent_used_ids,
                cooldown_window=cooldown_window,
                vault_data_dir=vault_data_dir,
                vault_runner=vault_runner,
                vault_adapter_instance=vault_adapter_instance,
                use_vault_broll=use_vault_broll,
                vault_required_tags=vault_required_tags,
                vault_prefer_tags=vault_prefer_tags,
                vault_asset_ids=vault_asset_ids,
                vault_recent_used_ids=vault_recent_used_ids,
                _used_ids=_used_ids,
                _used_lock=_used_lock,
                context_text=context_text,
                min_relevance_score=min_relevance_score,
                exclude_candidate_ids=exclude,
                _filter_stats=filter_stats,
                _persist_filter_stats_output=False,
                _allow_fallback=False,
                _deadline_monotonic=_deadline_monotonic,
                _provider_rotation=_provider_rotation,
                shared_broll_catalog_path=shared_broll_catalog_path,
                offline=offline,
            )
            for warning in fallback_warnings:
                if warning in {
                    "gap_unfilled",
                    "vault_empty_no_fallback",
                    "broll_vault_fallback_to_external",
                    DARK_BROLL_INSUFFICIENT_ERROR_CODE,
                }:
                    if local_only or fallback_items:
                        continue
                if warning not in warnings:
                    warnings.append(warning)
            existing_result_ids = {
                candidate.candidate_id for candidate in results
            }
            for candidate in fallback_items:
                if len(results) >= limit:
                    break
                if (
                    candidate.candidate_id in excluded_ids
                    or candidate.candidate_id in existing_result_ids
                ):
                    continue
                if _reject_synthetic_candidate(candidate, "fallback"):
                    continue
                results.append(candidate)
                existing_result_ids.add(candidate.candidate_id)
        if results:
            warnings[:] = [
                warning for warning in warnings if warning != "gap_unfilled"
            ]

    def _used_candidate_ids() -> set[str]:
        if not _used_ids:
            return set()
        if _used_lock is not None:
            with _used_lock:
                keys = list(_used_ids)
        else:
            keys = list(_used_ids)
        return {
            str(key).split("|", 1)[0]
            for key in keys
            if str(key).strip()
        }

    def _discover_vault_slice_sources() -> list[Path]:
        nonlocal vault_slice_discovery_attempted
        if source_mode not in {"vault_first", "vault_only"}:
            return []
        if vault_slice_discovery_attempted:
            return list(vault_slice_sources)
        vault_slice_discovery_attempted = True
        try:
            extra = _vault_search_candidates(
                query,
                "video",
                orientation,
                max(8, int(limit)),
                min_score=0.0,
                required_tags=(),
                prefer_tags=(),
                asset_ids=None,
                exclude_candidate_ids=[],
                recent_used_ids=recent_used_ids,
                cooldown_window=cooldown_window,
                vault_data_dir=vault_data_dir,
                vault_runner=vault_runner,
                vault_adapter_instance=vault_adapter_instance,
                reject_synthetic_media=reject_synthetic_media,
                warnings_out=warnings,
            )
        except vault_adapter.VaultAdapterError:
            extra = []
        for candidate in extra:
            if _reject_synthetic_candidate(candidate, "vf_vault"):
                continue
            raw_local = str(candidate.local_path or "").strip()
            if not raw_local:
                continue
            source_path = Path(raw_local).expanduser()
            if reject_synthetic_media and is_synthetic_media_path(
                source_path
            ):
                continue
            if source_path.is_file() and source_path not in vault_slice_sources:
                vault_slice_sources.append(source_path)
        return list(vault_slice_sources)

    def _collect_local_only() -> None:
        if len(results) >= limit:
            return
        existing_ids = {item.candidate_id for item in results}
        if approved_dir:
            for _cand in _approved_candidates(
                query,
                kind,
                orientation,
                approved_dir=approved_dir,
                search_from=output,
                warnings_out=warnings,
                filter_stats=filter_stats,
                stats_lock=stats_lock,
            ):
                if len(results) >= limit:
                    break
                if _negative_mismatch_hits(query, _cand.title):
                    continue
                if _reject_synthetic_candidate(_cand, "approved"):
                    continue
                if (
                    _cand.candidate_id in excluded_ids
                    or _cand.candidate_id in existing_ids
                ):
                    continue
                if not _claim_used(
                    _used_ids,
                    _used_lock,
                    f"{_cand.candidate_id}|{_cand.local_path}",
                ):
                    continue
                results.append(_cand)
                existing_ids.add(_cand.candidate_id)
        local_kinds = (
            [kind]
            if kind in {"video", "image"}
            else ["video", "image"]
        )
        if kind == "video" and "image" not in local_kinds:
            local_kinds.append("image")
        elif kind == "image" and "video" not in local_kinds:
            local_kinds.append("video")
        pool_roots = (
            _pool_media_roots()
            if (offline or shared_catalog is not None)
            else []
        )
        pool_slice_sources = [
            path
            for current_kind in ("video",)
            for path in _pool_media_paths(kind=current_kind)
        ]
        slice_sources = [
            *(
                Path(raw).expanduser()
                for raw in (source_broll_paths or ())
                if not (
                    reject_synthetic_media
                    and is_synthetic_media_path(raw)
                )
            ),
            *pool_slice_sources,
            *_discover_vault_slice_sources(),
        ]
        local_roots: list[Path | str | None] = [local_media_dir]
        if kind in {"video", "image"}:
            local_roots.extend(pool_roots)
        elif pool_roots:
            local_roots.extend(pool_roots)
        for current_kind in local_kinds:
            if len(results) >= limit:
                break
            local_candidates: list[BrollCandidate] = []
            for local_root in local_roots:
                if not local_root or len(results) + len(local_candidates) >= limit:
                    continue
                try:
                    local_candidates.extend(
                        _local_candidates(
                            query,
                            current_kind,
                            orientation,
                            max(
                                1,
                                limit
                                - len(results)
                                - len(local_candidates),
                            ),
                            local_root,
                            warnings_out=warnings,
                            excluded_ids=excluded_ids | existing_ids,
                            used_ids=_used_ids,
                            used_lock=_used_lock,
                            filter_stats=filter_stats,
                            stats_lock=stats_lock,
                        )
                    )
                except (CoreMediaError, OSError, ValueError):
                    continue
            for candidate in local_candidates:
                if len(results) >= limit:
                    break
                if _reject_synthetic_candidate(candidate, "local"):
                    continue
                if (
                    candidate.candidate_id in existing_ids
                    or candidate.candidate_id in excluded_ids
                ):
                    continue
                claim_key = (
                    f"{candidate.candidate_id}|"
                    f"{candidate.download_url or candidate.local_path}"
                )
                if not _claim_used(_used_ids, _used_lock, claim_key):
                    continue
                try:
                    validated = _validated_candidate(
                        candidate,
                        output / "broll_pool",
                        None,  # type: ignore[arg-type]
                        min_long_side=min_long_side,
                        orientation=orientation,
                        downloads_dir=_shared_downloads_dir(
                            output,
                            shared_cache_dir,
                        ),
                    )
                except (httpx.HTTPError, OSError, ValueError):
                    continue
                results.append(validated)
                existing_ids.add(validated.candidate_id)
                _mark_used(
                    _used_ids,
                    _used_lock,
                    f"{validated.candidate_id}|"
                    f"{validated.download_url or validated.local_path}",
                )
            if len(results) >= limit:
                break
            slices = _local_pool_slice_candidates(
                query,
                current_kind if current_kind in {"video", "image"} else "video",
                orientation,
                limit - len(results),
                local_media_dir,
                output,
                excluded_ids=excluded_ids | existing_ids,
                warnings_out=warnings,
                source_paths=slice_sources,
                used_ids=_used_ids,
                used_lock=_used_lock,
                reject_synthetic_media=reject_synthetic_media,
            )
            for slice_candidate in slices:
                if len(results) >= limit:
                    break
                if _reject_synthetic_candidate(slice_candidate, "local"):
                    continue
                claim_key = (
                    f"{slice_candidate.candidate_id}|"
                    f"{slice_candidate.download_url or slice_candidate.local_path}"
                )
                if not _claim_used(_used_ids, _used_lock, claim_key):
                    continue
                results.append(slice_candidate)
                existing_ids.add(slice_candidate.candidate_id)

    def _finalize_stats_output() -> None:
        _ensure_filter_stats(filter_stats)
        if _persist_filter_stats_output and int(filter_stats.get("total", 0)) > 0:
            _persist_filter_stats(output, filter_stats, queries=[query])

    if _generic_expanded:
        warnings.append("broll_generic_query_expanded")
    if source_mode not in {
        "vault_first",
        "vault_only",
        "online_only",
        "auto",
        "approved_only",
    }:
        raise ValueError("invalid_source_mode")
    legacy_source_mode = str(source_mode)
    required_tags = (*required_tags, *vault_required_tags)
    prefer_tags = (*prefer_tags, *vault_prefer_tags)
    if asset_ids is None:
        asset_ids = vault_asset_ids
    if recent_used_ids is None:
        recent_used_ids = vault_recent_used_ids
    if requested_asset_ids:
        return _search_broll_explicit_vault_ids(
            requested_asset_ids,
            query=query,
            output=output,
            kind=kind,
            limit=limit,
            source_mode=source_mode,
            persist_catalog=persist_catalog,
            recent_used_ids=recent_used_ids,
            cooldown_window=cooldown_window,
            vault_data_dir=vault_data_dir,
            vault_runner=vault_runner,
            vault_adapter_instance=vault_adapter_instance,
            reject_synthetic_media=reject_synthetic_media,
        )
    shared_catalog = (
        Path(str(shared_broll_catalog_path)).expanduser()
        if shared_broll_catalog_path is not None
        and str(shared_broll_catalog_path).strip()
        else None
    )
    if shared_catalog is not None:
        shared_candidates = _shared_catalog_candidates(
            shared_catalog,
            output=output,
            query=query,
            kind=kind,
            orientation=orientation,
            limit=limit,
            excluded_ids=excluded_ids,
            used_ids=_used_ids,
            used_lock=_used_lock,
            reject_synthetic_media=reject_synthetic_media,
            filter_stats=filter_stats,
            stats_lock=stats_lock,
            min_long_side=min_long_side,
        )
        if shared_candidates:
            results.extend(shared_candidates)
            if len(results) >= limit:
                _cache_store_results(results[:limit])
                if persist_catalog:
                    _persist_catalog(
                        output,
                        results[:limit],
                        excluded_queries,
                        catalog_path=shared_catalog,
                    )
                _finalize_stats_output()
                return _finalize(results[:limit], limit), warnings
    restored_from_cache = _restore_cache()
    if restored_from_cache:
        merged = results + [
            item
            for item in restored_from_cache
            if item.candidate_id
            not in {existing.candidate_id for existing in results}
        ]
        merged = merged[:limit]
        if persist_catalog:
            _persist_catalog(
                output,
                merged,
                excluded_queries,
                catalog_path=shared_catalog,
            )
        _finalize_stats_output()
        return merged, warnings
    if source_broll_paths and kind != "image" and source_mode != "online_only":
        source_candidates = _source_broll_candidates(
            query,
            kind,
            orientation,
            limit,
            source_broll_paths,
            output,
            min_long_side=min_long_side,
            excluded_ids=excluded_ids,
            warnings_out=warnings,
            reject_synthetic_media=reject_synthetic_media,
        )
        for candidate in source_candidates:
            if len(results) >= limit:
                break
            if candidate.candidate_id in excluded_ids:
                continue
            if _reject_synthetic_candidate(candidate, "local"):
                continue
            claim_key = (
                f"{candidate.candidate_id}|"
                f"{candidate.download_url or candidate.local_path}"
            )
            if not _claim_used(_used_ids, _used_lock, claim_key):
                continue
            results.append(candidate)
        if len(results) >= limit:
            _cache_store_results(results[:limit])
            if persist_catalog:
                _persist_catalog(
                    output,
                    results[:limit],
                    excluded_queries,
                    catalog_path=shared_catalog,
                )
            _finalize_stats_output()
            return _finalize(results, limit), warnings
    if source_mode in {"vault_first", "vault_only"}:
        vault_unavailable_code = ""
        vault_candidates: list[BrollCandidate] = []
        vault_sufficient = False
        for _vault_attempt in range(6):
            used_before = _used_candidate_ids()
            vault_query_limit = (
                int(limit)
                if _vault_attempt == 0
                else max(int(limit), 8)
            )
            try:
                queried = _vault_search_candidates(
                    query,
                    kind,
                    orientation,
                    vault_query_limit,
                    min_score=float(min_score),
                    required_tags=required_tags,
                    prefer_tags=prefer_tags,
                    asset_ids=asset_ids,
                    exclude_candidate_ids=list(
                        excluded_ids | used_before
                    ),
                    recent_used_ids=recent_used_ids,
                    cooldown_window=cooldown_window,
                    vault_data_dir=vault_data_dir,
                    vault_runner=vault_runner,
                    vault_adapter_instance=vault_adapter_instance,
                    reject_synthetic_media=reject_synthetic_media,
                    warnings_out=warnings,
                )
            except vault_adapter.VaultAdapterError as exc:
                if exc.code in {"invalid_enum_tag", "vault_invalid_request"}:
                    raise ValueError(str(exc)) from exc
                vault_candidates = []
                vault_unavailable_code = str(exc.code or "vault_unavailable")
                warning = (
                    "vault_unavailable: "
                    f"{_sanitize_error_text(vault_unavailable_code)}"
                )
                if warning not in warnings:
                    warnings.append(warning)
                break
            vault_candidates = [
                candidate
                for candidate in queried
                if not _reject_synthetic_candidate(candidate, "vf_vault")
            ]
            best_score = max(
                (item.relevance_score for item in vault_candidates),
                default=0.0,
            )
            vault_sufficient = bool(vault_candidates) and best_score >= float(
                min_score
            )
            results_before_vault = len(results)
            if vault_sufficient:
                seen_result_ids = {item.candidate_id for item in results}
                for candidate in vault_candidates:
                    if len(results) >= limit:
                        break
                    if candidate.candidate_id in seen_result_ids:
                        continue
                    claim_key = (
                        f"{candidate.candidate_id}|"
                        f"{candidate.download_url or candidate.local_path}"
                    )
                    if not _claim_used(_used_ids, _used_lock, claim_key):
                        continue
                    results.append(candidate)
                    seen_result_ids.add(candidate.candidate_id)
            if len(results) >= limit:
                break
            if not vault_candidates:
                break
            used_after = _used_candidate_ids()
            if (
                len(results) > results_before_vault
                and used_after == used_before
            ):
                break
            if used_after == used_before:
                break
        if source_mode == "vault_only" or not bool(allow_external_fallback):
            if len(results) < limit:
                _run_fallback_cascade(local_only=True)
            if len(results) < limit:
                _collect_local_only()
            if (
                source_mode == "vault_only"
                and not vault_candidates
                and not results
            ):
                if "vault_empty_no_fallback" not in warnings:
                    warnings.append("vault_empty_no_fallback")
            if (not vault_sufficient or len(results) < limit) and not results:
                if "gap_unfilled" not in warnings:
                    warnings.append("gap_unfilled")
            if results:
                warnings[:] = [
                    warning
                    for warning in warnings
                    if warning not in {"gap_unfilled", "vault_empty_no_fallback"}
                ]
            if (
                reject_synthetic_media
                and not results
                and DARK_BROLL_INSUFFICIENT_ERROR_CODE not in warnings
            ):
                warnings.append(DARK_BROLL_INSUFFICIENT_ERROR_CODE)
            _cache_store_results(results[:limit])
            if persist_catalog and results:
                _persist_catalog(
                    output,
                    results,
                    excluded_queries,
                    catalog_path=shared_catalog,
                )
            _finalize_stats_output()
            return _finalize(results, limit), warnings
        if vault_sufficient and len(results) >= limit:
            _cache_store_results(results[:limit])
            if persist_catalog:
                _persist_catalog(
                    output,
                    results,
                    excluded_queries,
                    catalog_path=shared_catalog,
                )
            _finalize_stats_output()
            return _finalize(results, limit), warnings
        # Fill Vault gaps locally (slices/complement) before touching external
        # providers or emitting a misleading vault_fallback_to_external warning.
        for _vault_candidate in vault_candidates:
            if _vault_candidate.kind != "video":
                continue
            _local_raw = str(_vault_candidate.local_path or "").strip()
            if not _local_raw:
                continue
            _local_path = Path(_local_raw).expanduser()
            if (
                _local_path.is_file()
                and _local_path not in vault_slice_sources
            ):
                vault_slice_sources.append(_local_path)
        if len(results) < limit:
            _run_fallback_cascade(local_only=True)
        if len(results) < limit:
            _collect_local_only()
        if len(results) >= limit:
            warnings[:] = [
                warning
                for warning in warnings
                if warning not in {"gap_unfilled", "vault_empty_no_fallback"}
            ]
            _cache_store_results(results[:limit])
            if persist_catalog:
                _persist_catalog(
                    output,
                    results,
                    excluded_queries,
                    catalog_path=shared_catalog,
                )
            _finalize_stats_output()
            return _finalize(results, limit), warnings
        # vault_first + fallback permitted: fill gaps via external providers.
        if vault_unavailable_code:
            if "broll_vault_unavailable_fallback_external" not in warnings:
                warnings.append("broll_vault_unavailable_fallback_external")
        if "broll_vault_fallback_to_external" not in warnings:
            warnings.append("broll_vault_fallback_to_external")
        legacy_source_mode = "online_only"
    if legacy_source_mode != "online_only":
        for _cand in _approved_candidates(
            query,
            kind,
            orientation,
            approved_dir=approved_dir,
            search_from=output,
            warnings_out=warnings,
            filter_stats=filter_stats,
            stats_lock=stats_lock,
        ):
            if len(results) >= limit:
                break
            if _negative_mismatch_hits(query, _cand.title):
                _record_filter_stat(
                    filter_stats,
                    "negative_mismatch_filtered",
                    provider="approved",
                    query=query,
                    lock=stats_lock,
                )
                continue
            if _reject_synthetic_candidate(_cand, "approved"):
                continue
            if _cand.candidate_id in excluded_ids:
                continue
            if not _claim_used(
                _used_ids,
                _used_lock,
                f"{_cand.candidate_id}|{_cand.local_path}",
            ):
                continue
            results.append(_cand)
    if legacy_source_mode == "approved_only":
        if len(results) < limit:
            _run_fallback_cascade()
        if len(results) < limit:
            _collect_local_only()
        if not results:
            warnings.append("approved_broll_dir_empty")
            _append_zero_valid_filter_warning(
                filter_stats,
                warnings,
                query=query,
            )
        if (
            reject_synthetic_media
            and not results
            and DARK_BROLL_INSUFFICIENT_ERROR_CODE not in warnings
        ):
            warnings.append(DARK_BROLL_INSUFFICIENT_ERROR_CODE)
        _cache_store_results(results[:limit])
        if persist_catalog and results:
            _persist_catalog(
                    output,
                    results,
                    excluded_queries,
                    catalog_path=shared_catalog,
                )
        _finalize_stats_output()
        return _finalize(results, limit), warnings
    if len(results) >= limit:
        _cache_store_results(results[:limit])
        if persist_catalog:
            _persist_catalog(
                    output,
                    results[:limit],
                    excluded_queries,
                    catalog_path=shared_catalog,
                )
        _finalize_stats_output()
        return _finalize(results, limit), warnings
    start_page = max(1, int(page or 1))
    fallback_signals = {"duplicate_skip": False}

    def collect(
        effective_query: str,
        current_kind: Literal["video", "image"],
        client: httpx.Client,
        *,
        provider_query_override: str | None = None,
    ) -> None:
        order = _provider_order(current_kind, providers, query=effective_query)
        if _provider_rotation and len(order) > 1:
            non_local = [name for name in order if name != "local"]
            local_names = [name for name in order if name == "local"]
            if non_local:
                shift = int(_provider_rotation) % len(non_local)
                order = [*non_local[shift:], *non_local[:shift], *local_names]
        fallback_index = sum(
            ord(character) for character in effective_query.casefold()
        ) % 5
        if provider_query_override is not None:
            provider_query = provider_query_override
        else:
            provider_query = sanitize_search_query_en(
                effective_query,
                fallback_index=fallback_index,
            )
            raw_query = effective_query.strip()
            if (
                provider_query in _FALLBACK_QUERIES
                and re.fullmatch(r"[A-Za-z0-9]+", raw_query)
                and any(character.isdigit() for character in raw_query)
            ):
                provider_query = raw_query
        for provider in order:
            if len(results) >= limit or _deadline_exceeded():
                break
            if provider == "local" and not local_media_dir:
                continue
            if (
                rate_limit_state is not None
                and rate_limit_state.is_open(provider, current_kind)
            ):
                continue
            breaker_attempt = False
            if rate_limit_state is not None and provider != "local":
                breaker_attempt = rate_limit_state.begin_attempt(
                    provider,
                    current_kind,
                )
                if not breaker_attempt:
                    continue
            provider_results_before = len(results)
            remaining = limit - len(results)
            fetch_limit = min(50, max(remaining * 6, 12))
            query_for_provider = (
                effective_query if provider == "local" else provider_query
            )
            try:
                page_limit = remaining if provider == "local" else fetch_limit
                candidates, filtered_ai = _fetch_provider_page(
                    client,
                    provider,
                    query_for_provider,
                    current_kind,
                    orientation,
                    page_limit,
                    page=start_page,
                    allow_ai_generated=allow_ai_generated,
                    local_media_dir=local_media_dir,
                    warnings_out=warnings,
                    rate_limit_state=rate_limit_state,
                    filter_stats=filter_stats,
                    stats_lock=stats_lock,
                )
                if limit >= 8 and len(candidates) < min(fetch_limit, limit):
                    seen_page_ids = {
                        candidate.candidate_id for candidate in candidates
                    }
                    for page_offset in range(1, 3):
                        if _deadline_exceeded():
                            break
                        if len(candidates) >= min(fetch_limit, limit):
                            break
                        next_page, filtered_ai_next = _fetch_provider_page(
                            client,
                            provider,
                            query_for_provider,
                            current_kind,
                            orientation,
                            page_limit,
                            page=start_page + page_offset,
                            allow_ai_generated=allow_ai_generated,
                            local_media_dir=local_media_dir,
                            warnings_out=warnings,
                            rate_limit_state=rate_limit_state,
                            filter_stats=filter_stats,
                            stats_lock=stats_lock,
                        )
                        filtered_ai += filtered_ai_next
                        new_candidates = [
                            candidate
                            for candidate in next_page
                            if candidate.candidate_id not in seen_page_ids
                        ]
                        if not new_candidates:
                            break
                        for candidate in new_candidates:
                            seen_page_ids.add(candidate.candidate_id)
                            candidates.append(candidate)
                if filtered_ai:
                    warnings.append("coverr_filtered_ai_videos")
            except (
                httpx.HTTPError,
                AttributeError,
                KeyError,
                TypeError,
                ValueError,
            ) as exc:
                warnings.append(
                    f"{provider}: {type(exc).__name__}: "
                    f"{_sanitize_error_text(str(exc))}"
                )
                if (
                    rate_limit_state is not None
                    and provider != "local"
                    and breaker_attempt
                ):
                    _opened, warned_now = rate_limit_state.end_attempt(
                        provider,
                        current_kind,
                        success=False,
                        open_immediately=(
                            provider in _KEYLESS_RATE_LIMIT_PROVIDERS
                            and _is_rate_limit_error(exc)
                        ),
                    )
                    if warned_now:
                        warning = (
                            f"{provider}_rate_limited_circuit_open"
                            if _is_rate_limit_error(exc)
                            else f"{provider}_{current_kind}_circuit_open"
                        )
                        if warning not in warnings:
                            warnings.append(warning)
                continue
            if provider != "local" and provider_query != effective_query:
                candidates = [
                    candidate.model_copy(update={"query": effective_query})
                    for candidate in candidates
                ]
            mismatched = [
                candidate
                for candidate in candidates
                if _negative_mismatch_hits(effective_query, candidate.title)
                or _negative_mismatch_hits(provider_query, candidate.title)
            ]
            if mismatched:
                _record_filter_stat(
                    filter_stats,
                    "negative_mismatch_filtered",
                    provider=provider,
                    query=effective_query,
                    count=len(mismatched),
                    lock=stats_lock,
                )
                candidates = [
                    candidate
                    for candidate in candidates
                    if not _negative_mismatch_hits(
                        effective_query, candidate.title
                    )
                    and not _negative_mismatch_hits(
                        provider_query, candidate.title
                    )
                ]
            if current_kind == "video":
                kept_videos: list[BrollCandidate] = []
                for candidate in candidates:
                    if candidate.duration_sec > MAX_VIDEO_DURATION_SEC:
                        _record_filter_stat(
                            filter_stats,
                            "video_too_long",
                            provider=provider,
                            query=effective_query,
                            lock=stats_lock,
                        )
                        continue
                    kept_videos.append(candidate)
                candidates = kept_videos
            if provider != "local":
                candidates = [
                    candidate.model_copy(
                        update={
                            "relevance_score": max(
                                _relevance_score(
                                    effective_query,
                                    candidate.title,
                                ),
                                _relevance_score(
                                    provider_query,
                                    candidate.title,
                                ),
                            )
                        }
                    )
                    for candidate in candidates
                ]
                relevant = [candidate for candidate in candidates if candidate.relevance_score > 0]
                if relevant:
                    dropped_count = sum(
                        1
                        for dropped in candidates
                        if dropped.relevance_score <= 0
                    )
                    if dropped_count:
                        _record_filter_stat(
                            filter_stats,
                            "low_relevance_match",
                            provider=provider,
                            query=effective_query,
                            count=dropped_count,
                            lock=stats_lock,
                        )
                    candidates = sorted(
                        relevant,
                        key=lambda item: -item.relevance_score,
                    )
                _original_tokens = [
                    token
                    for token in dict.fromkeys(_fold_tokens(effective_query))
                    if token not in _GENERIC_BANNED_FOLDED
                ]
                _specific_tokens = (
                    _original_tokens if len(_original_tokens) >= 2 else []
                )
                if len(_specific_tokens) >= 2 and min_relevance_score > 0:

                    def _passes_relevance(
                        candidate: BrollCandidate,
                        _tokens: tuple[str, ...] = tuple(_specific_tokens),
                        _min: float = float(min_relevance_score),
                    ) -> bool:
                        if candidate.relevance_score >= _min:
                            return True
                        folded_title = _fold(candidate.title or "")
                        return any(token in folded_title for token in _tokens)

                    kept = [candidate for candidate in candidates if _passes_relevance(candidate)]
                    if len(kept) < len(candidates):
                        _record_filter_stat(
                            filter_stats,
                            "low_relevance_match",
                            provider=provider,
                            query=effective_query,
                            count=len(candidates) - len(kept),
                            lock=stats_lock,
                        )
                    candidates = kept
                if current_kind == "image":
                    candidates = sorted(
                        candidates,
                        key=lambda item: -(item.relevance_score + _resolution_bonus(item.width)),
                    )
            def _validate_claimed_candidate(
                claimed_item: tuple[BrollCandidate, str],
                *,
                _provider: str = provider,
            ) -> tuple[
                BrollCandidate,
                str,
                BrollCandidate | None,
                list[str],
            ]:
                candidate, claim_key = claimed_item
                candidate_warnings: list[str] = []
                try:
                    validated = _validated_candidate(
                        candidate,
                        output / "broll_pool",
                        client,
                        min_long_side=min_long_side,
                        orientation=orientation,
                        downloads_dir=_shared_downloads_dir(
                            output,
                            shared_cache_dir,
                        ),
                    )
                except (
                    httpx.HTTPError,
                    OSError,
                    ValueError,
                ) as exc:
                    if isinstance(exc, ValueError) and "broll_video_too_large" in str(exc):
                        _record_filter_stat(
                            filter_stats,
                            "video_too_large_skipped",
                            provider=_provider,
                            query=effective_query,
                            lock=stats_lock,
                        )
                    elif isinstance(exc, ValueError) and "asset_below_min_resolution" in str(exc):
                        _record_filter_stat(
                            filter_stats,
                            "low_resolution_rejected",
                            provider=_provider,
                            query=effective_query,
                            lock=stats_lock,
                        )
                    else:
                        candidate_warnings.append(
                            f"{_provider}: {type(exc).__name__}: "
                            f"{_sanitize_error_text(str(exc))}"
                        )
                    return candidate, claim_key, None, candidate_warnings
                if (
                    validated.kind == "image"
                    and max(validated.width, validated.height) < 1600
                ):
                    _record_filter_stat(
                        filter_stats,
                        "image_below_hd_resolution",
                        provider=validated.provider or _provider,
                        query=effective_query,
                        lock=stats_lock,
                    )
                return candidate, claim_key, validated, candidate_warnings

            cursor = 0
            while cursor < len(candidates) and len(results) < limit:
                needed = limit - len(results)
                claimed_batch: list[tuple[BrollCandidate, str]] = []
                while cursor < len(candidates) and len(claimed_batch) < needed:
                    candidate = candidates[cursor]
                    cursor += 1
                    if candidate.candidate_id in excluded_ids:
                        fallback_signals["duplicate_skip"] = True
                        excluded_queries.setdefault(
                            candidate.candidate_id, []
                        ).append(effective_query)
                        _record_filter_stat(
                            filter_stats,
                            "duplicate_candidate_excluded",
                            provider=provider,
                            query=effective_query,
                            lock=stats_lock,
                        )
                        continue
                    if _reject_synthetic_candidate(candidate, provider):
                        continue
                    if (
                        not allow_ai_generated
                        and provider != "local"
                        and is_ai_generated_candidate(candidate)
                    ):
                        warnings.append(
                            f"{provider}: ai_generated_dropped {candidate.candidate_id}"
                        )
                        continue
                    if provider != "local" and _is_unsafe_content(candidate):
                        warnings.append(
                            f"{provider}: unsafe_content_dropped {candidate.candidate_id}"
                        )
                        continue
                    claim_key = (
                        f"{candidate.candidate_id}|"
                        f"{candidate.download_url or candidate.local_path}"
                    )
                    if not _claim_used(_used_ids, _used_lock, claim_key):
                        fallback_signals["duplicate_skip"] = True
                        excluded_queries.setdefault(
                            candidate.candidate_id, []
                        ).append(effective_query)
                        _record_filter_stat(
                            filter_stats,
                            "duplicate_candidate_excluded",
                            provider=provider,
                            query=effective_query,
                            lock=stats_lock,
                        )
                        continue
                    claimed_batch.append((candidate, claim_key))
                if not claimed_batch:
                    continue
                if len(claimed_batch) <= 1:
                    batch_results = [
                        _validate_claimed_candidate(claimed_batch[0])
                    ]
                else:
                    with _thread_pool_executor_class()(
                        max_workers=min(6, len(claimed_batch))
                    ) as executor:
                        batch_results = list(
                            executor.map(
                                _validate_claimed_candidate,
                                claimed_batch,
                            )
                        )
                for batch_index, (
                    _candidate,
                    _claim_key,
                    validated,
                    candidate_warnings,
                ) in enumerate(batch_results):
                    if len(results) >= limit:
                        for _c, unused_key, _v, _w in batch_results[
                            batch_index:
                        ]:
                            _release_used(
                                _used_ids,
                                _used_lock,
                                unused_key,
                            )
                        break
                    for warning in candidate_warnings:
                        if warning not in warnings:
                            warnings.append(warning)
                    if validated is None:
                        continue
                    results.append(validated)
                    _mark_used(
                        _used_ids,
                        _used_lock,
                        f"{validated.candidate_id}|"
                        f"{validated.download_url or validated.local_path}",
                    )
                    if (
                        validated.provider == "unsplash"
                        and validated.download_location
                    ):
                        try:
                            client.get(
                                validated.download_location,
                                timeout=5.0,
                            )
                        except httpx.HTTPError:
                            warnings.append(
                                "unsplash: download_location_ping_failed"
                            )
            if (
                rate_limit_state is not None
                and provider != "local"
                and breaker_attempt
            ):
                provider_succeeded = len(results) > provider_results_before
                _opened, warned_now = rate_limit_state.end_attempt(
                    provider,
                    current_kind,
                    success=provider_succeeded,
                )
                if warned_now:
                    warning = f"{provider}_{current_kind}_circuit_open"
                    if warning not in warnings:
                        warnings.append(warning)

    def append_local_pool_fallback(
        client: httpx.Client,
    ) -> None:
        if (
            not local_media_dir
            or len(results) >= limit
            or (
                reject_synthetic_media
                and is_synthetic_media_path(local_media_dir)
            )
        ):
            return
        existing_ids = {item.candidate_id for item in results}
        for current_kind in kinds:
            if len(results) >= limit:
                break
            try:
                local_candidates = _local_candidates(
                    query,
                    current_kind,
                    orientation,
                    max(1, limit - len(results)),
                    local_media_dir,
                    warnings_out=warnings,
                    excluded_ids=excluded_ids | existing_ids,
                    used_ids=_used_ids,
                    used_lock=_used_lock,
                    filter_stats=filter_stats,
                    stats_lock=stats_lock,
                )
            except (CoreMediaError, OSError, ValueError):
                local_candidates = []
            for candidate in local_candidates:
                if len(results) >= limit:
                    break
                if _reject_synthetic_candidate(candidate, "local"):
                    continue
                if (
                    candidate.candidate_id in existing_ids
                    or candidate.candidate_id in excluded_ids
                ):
                    continue
                claim_key = (
                    f"{candidate.candidate_id}|"
                    f"{candidate.download_url or candidate.local_path}"
                )
                if not _claim_used(_used_ids, _used_lock, claim_key):
                    continue
                try:
                    validated = _validated_candidate(
                        candidate,
                        output / "broll_pool",
                        client,
                        min_long_side=min_long_side,
                        orientation=orientation,
                        downloads_dir=_shared_downloads_dir(
                            output,
                            shared_cache_dir,
                        ),
                    )
                except (httpx.HTTPError, OSError, ValueError):
                    continue
                results.append(validated)
                existing_ids.add(validated.candidate_id)
                _mark_used(
                    _used_ids,
                    _used_lock,
                    f"{validated.candidate_id}|"
                    f"{validated.download_url or validated.local_path}",
                )
        slice_sources = [
            *(
                Path(raw).expanduser()
                for raw in (source_broll_paths or ())
                if not (
                    reject_synthetic_media
                    and is_synthetic_media_path(raw)
                )
            ),
            *_discover_vault_slice_sources(),
        ]
        for slice_candidate in _local_pool_slice_candidates(
            query,
            "video" if "video" in kinds else kinds[0],
            orientation,
            limit - len(results),
            local_media_dir,
            output,
            excluded_ids=excluded_ids | existing_ids,
            warnings_out=warnings,
            source_paths=slice_sources,
            used_ids=_used_ids,
            used_lock=_used_lock,
            reject_synthetic_media=reject_synthetic_media,
        ):
            if len(results) >= limit:
                break
            if _reject_synthetic_candidate(slice_candidate, "local"):
                continue
            claim_key = (
                f"{slice_candidate.candidate_id}|"
                f"{slice_candidate.download_url or slice_candidate.local_path}"
            )
            if not _claim_used(_used_ids, _used_lock, claim_key):
                continue
            results.append(slice_candidate)
            existing_ids.add(slice_candidate.candidate_id)

    def collect_generic_fallbacks(client: httpx.Client) -> None:
        if results:
            return
        base_index = sum(
            ord(character) for character in query.casefold()
        ) % 5
        attempted = {query.casefold()}
        for offset in range(2):
            if results:
                break
            fallback_query = sanitize_search_query_en(
                "",
                fallback_index=(base_index + offset) % 5,
            )
            fallback_key = fallback_query.casefold()
            if not fallback_query or fallback_key in attempted:
                continue
            attempted.add(fallback_key)
            for current_kind in kinds:
                if results:
                    break
                collect(
                    fallback_query,
                    current_kind,
                    client,
                    provider_query_override=fallback_query,
                )

    client_ctx = nullcontext(client) if client is not None else _build_client(transport)
    with client_ctx as client:
        for current_kind in kinds:
            if _deadline_exceeded():
                break
            collect(query, current_kind, client)
        if kind == "video" and not results and not _deadline_exceeded():
            tokens = [
                token
                for token in re.findall(r"[A-Za-zÀ-ÿ0-9]+", query)
                if len(token) >= 2 or token.isdigit()
            ]
            if len(tokens) > 1:
                before = len(results)
                collect(tokens[0], "video", client)
                for index in range(before, len(results)):
                    results[index] = results[index].model_copy(update={"query": query})
        has_filtered_candidates = int(filter_stats.get("total", 0)) > 0
        allow_fallbacks = (
            not fallback_signals.get("duplicate_skip")
            and not has_filtered_candidates
        )
        if not results and allow_fallbacks:
            collect_generic_fallbacks(client)
        if not results and allow_fallbacks:
            append_local_pool_fallback(client)
        if not results and allow_fallbacks:
            _run_fallback_cascade()
    _cache_store_results(results)
    if source_mode == "vault_first" and not results:
        if "gap_unfilled" not in warnings:
            warnings.append("gap_unfilled")
    if reject_synthetic_media and not results:
        if DARK_BROLL_INSUFFICIENT_ERROR_CODE not in warnings:
            warnings.append(DARK_BROLL_INSUFFICIENT_ERROR_CODE)
    if results:
        warnings[:] = [
            warning
            for warning in warnings
            if warning
            not in {"gap_unfilled", DARK_BROLL_INSUFFICIENT_ERROR_CODE}
        ]
    if not results:
        _append_zero_valid_filter_warning(
            filter_stats,
            warnings,
            query=query,
        )
    finalized = _finalize(results, limit)
    if persist_catalog:
        _persist_catalog(
            output,
            finalized,
            excluded_queries,
            catalog_path=shared_catalog,
        )
    _finalize_stats_output()
    return finalized, warnings


def _candidates_html(
    output: Path,
    results_by_query: list[dict[str, Any]],
) -> Path:
    """Write an offline top-3-per-query candidate curation page."""
    import html as _html

    sections: list[str] = []
    for entry in results_by_query:
        items = list(entry.get("items") or [])[:3]
        if not items:
            continue
        query = _html.escape(str(entry.get("query") or ""))
        cards: list[str] = []
        for item in items:
            local = str(getattr(item, "local_path", "") or "")
            local_path = Path(local).expanduser() if local else None
            preview = ""
            if local_path is not None and local_path.is_file():
                try:
                    uri = local_path.resolve().as_uri()
                except (OSError, ValueError):
                    uri = ""
                if uri:
                    if getattr(item, "kind", "") == "video":
                        preview = (
                            f'<video controls muted preload="metadata" '
                            f'src="{_html.escape(uri, quote=True)}">'
                            f"</video>"
                        )
                    else:
                        preview = (
                            f'<img loading="lazy" src="{_html.escape(uri, quote=True)}" alt="">'
                        )
            width = int(getattr(item, "width", 0) or 0)
            height = int(getattr(item, "height", 0) or 0)
            resolution = f"{width}x{height}" if width and height else "-"
            duration = float(getattr(item, "duration_sec", 0.0) or 0.0)
            duration_label = f"{duration:.1f}s" if duration > 0 else "-"
            candidate_id = str(getattr(item, "candidate_id", "") or "")
            title_html = _html.escape(str(getattr(item, "title", "") or ""))
            provider_html = _html.escape(str(getattr(item, "provider", "") or ""))
            license_html = _html.escape(str(getattr(item, "license", "") or ""))
            cards.append(
                "<article>"
                + preview
                + f"<h3>{title_html}</h3>"
                + "<dl>"
                + f"<dt>Provedor</dt><dd>{provider_html}</dd>"
                + f"<dt>Resolução</dt><dd>{resolution}</dd>"
                + f"<dt>Duração</dt><dd>{duration_label}</dd>"
                + f"<dt>Licença</dt><dd>{license_html}</dd>"
                + "</dl>"
                + '<code data-candidate-id="'
                + _html.escape(candidate_id, quote=True)
                + '">'
                + _html.escape(candidate_id)
                + "</code>"
                + '<button type="button" '
                + 'onclick="navigator.clipboard.writeText('
                + "this.previousElementSibling.dataset.candidateId)"
                + '">Copiar candidate_id</button>'
                + "</article>"
            )
        sections.append(
            f"<section><h2>Query: {query}</h2><div>" + "".join(cards) + "</div></section>"
        )
    document = (
        '<!DOCTYPE html><html lang="pt-BR"><head>'
        '<meta charset="utf-8">'
        "<title>B-roll candidates</title>"
        "<style>body{font-family:sans-serif;margin:2rem}"
        "div{display:flex;gap:1rem;flex-wrap:wrap}"
        "article{max-width:320px;border:1px solid #ccc;"
        "border-radius:8px;padding:1rem}"
        "img,video{max-width:100%;height:auto}</style>"
        "</head><body><h1>Top candidatos por query</h1>" + "".join(sections) + "</body></html>"
    )
    target = (
        output / "_dados" / "revisao" / "broll_candidates.html"
        if (output / "_dados").is_dir()
        else output / "broll_candidates.html"
    )
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(f".{target.name}.{uuid4().hex}.tmp")
    try:
        temporary.write_text(document, encoding="utf-8")
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)
    return target


def search_broll_batch(
    queries: Sequence[dict[str, Any] | str],
    output_dir: Path,
    *,
    kind: SearchKind = "any",
    orientation: Orientation = "landscape",
    limit: int = 2,
    local_media_dir: Path | str | None = None,
    source_broll_paths: Sequence[Path | str] | None = None,
    providers: Sequence[str] | None = None,
    transport: httpx.BaseTransport | None = None,
    allow_ai_generated: bool = False,
    reject_synthetic_media: bool = False,
    use_cache: bool = True,
    client: httpx.Client | None = None,
    shared_cache_dir: str | Path | None = None,
    source_mode: VaultSourceMode = "vault_first",
    approved_dir: str | Path | None = None,
    allow_external_fallback: bool | None = None,
    min_score: float = 0.22,
    required_tags: Sequence[str] = (),
    prefer_tags: Sequence[str] = (),
    asset_ids: Sequence[int | str] | int | str | None = None,
    recent_used_ids: Sequence[int | str] | int | str | None = None,
    cooldown_window: int = vault_adapter.DEFAULT_COOLDOWN_WINDOW,
    vault_data_dir: str | Path | None = None,
    vault_runner: object | None = None,
    use_vault_broll: bool = False,
    vault_required_tags: Sequence[str] = (),
    vault_prefer_tags: Sequence[str] = (),
    vault_asset_ids: Sequence[int | str] | int | str | None = None,
    vault_recent_used_ids: Sequence[int | str] | int | str | None = None,
    context_text: str = "",
    min_relevance_score: float = 0.18,
    exclude_candidate_ids: Sequence[str] | None = None,
    media_kind: SearchKind | None = None,
    min_pool: int = 0,
    max_workers: int = 6,
    batch_timeout_sec: float = DEFAULT_BATCH_TIMEOUT_SEC,
    shared_broll_catalog_path: str | Path | None = None,
    offline: bool = False,
) -> tuple[list[dict[str, Any]], list[str]]:
    """Run N searches sharing one HTTP client and one catalog write.

    Identical queries (normalized query/kind/orientation/limit) are
    deduplicated to a single execution within the batch; unique
    queries run with at most 2 concurrent workers. The catalog is
    persisted exactly once at the end. Output order and count match
    the input list exactly, duplicates included.
    """
    load_workspace_env()
    if offline:
        allow_external_fallback = False
        source_mode = "vault_only"
    if limit < 0:
        raise ValueError("invalid_limit")
    try:
        batch_timeout = float(batch_timeout_sec)
    except (TypeError, ValueError) as exc:
        raise ValueError("invalid_batch_timeout") from exc
    if not math.isfinite(batch_timeout) or batch_timeout <= 0.0:
        raise ValueError("invalid_batch_timeout")
    deadline = time.monotonic() + batch_timeout
    output = Path(output_dir)
    parsed: list[dict[str, Any]] = []
    default_kind = media_kind or kind
    for entry in queries:
        if isinstance(entry, dict):
            requested_limit = int(entry.get("limit") or limit)
            if int(min_pool or 0) > requested_limit:
                requested_limit = int(min_pool)
            if requested_limit < 0:
                raise ValueError("invalid_limit")
            parsed.append(
                {
                    "query": str(entry.get("query") or ""),
                    "kind": (
                        entry.get("media_kind")
                        or entry.get("kind")
                        or default_kind
                    ),
                    "page": max(1, int(entry.get("page") or 1)),
                    "limit": requested_limit,
                    "orientation": entry.get("orientation") or orientation,
                    "context_text": str(entry.get("context_text") or context_text),
                }
            )
        else:
            parsed.append(
                {
                    "query": str(entry),
                    "kind": default_kind,
                    "page": 1,
                    "limit": max(limit, int(min_pool or 0)),
                    "orientation": orientation,
                    "context_text": context_text,
                }
            )

    def dedup_key(item: dict[str, Any]) -> tuple[str, str, str, int, int]:
        normalized_query = " ".join(item["query"].casefold().split())
        return (
            normalized_query,
            str(item["kind"]),
            str(item["orientation"]),
            int(item["page"]),
            int(item["limit"]),
        )

    unique: dict[tuple[str, str, str, int, int], dict[str, Any]] = {}
    for item in parsed:
        unique.setdefault(dedup_key(item), item)
    for rotation_index, item in enumerate(unique.values()):
        item["_provider_rotation"] = rotation_index
    shared_vault_adapter = vault_adapter.VaultAdapter(
        data_dir=vault_data_dir,
        runner=vault_runner,
    )
    effective_vault_adapter = _prefetch_broll_vault_adapter(
        unique,
        shared_adapter=shared_vault_adapter,
        source_mode=str(source_mode),
        min_score=float(min_score),
        required_tags=required_tags,
        prefer_tags=prefer_tags,
        asset_ids=asset_ids,
        vault_required_tags=vault_required_tags,
        vault_prefer_tags=vault_prefer_tags,
        vault_asset_ids=vault_asset_ids,
        exclude_candidate_ids=exclude_candidate_ids,
        recent_used_ids=recent_used_ids,
        cooldown_window=cooldown_window,
    )

    def run_one(
        item: dict[str, Any],
    ) -> tuple[list[BrollCandidate], list[str], dict[str, Any]]:
        local_stats = _new_filter_stats()
        if not item["query"].strip():
            return [], ["missing_broll_query"], local_stats
        if time.monotonic() >= deadline:
            return [], [], local_stats
        try:
            candidates_result, warnings_result = search_broll(
                item["query"],
                output,
                kind=item["kind"],
                orientation=item["orientation"],
                limit=item["limit"],
                page=int(item.get("page") or 1),
                local_media_dir=local_media_dir,
                source_broll_paths=source_broll_paths,
                providers=providers,
                allow_ai_generated=allow_ai_generated,
                reject_synthetic_media=reject_synthetic_media,
                use_cache=use_cache,
                client=shared_client,
                persist_catalog=False,
                shared_cache_dir=shared_cache_dir,
                rate_limit_state=breaker,
                source_mode=source_mode,
                approved_dir=approved_dir,
                allow_external_fallback=allow_external_fallback,
                min_score=min_score,
                required_tags=required_tags,
                prefer_tags=prefer_tags,
                asset_ids=asset_ids,
                recent_used_ids=recent_used_ids,
                cooldown_window=cooldown_window,
                vault_data_dir=vault_data_dir,
                vault_runner=vault_runner,
                vault_adapter_instance=effective_vault_adapter,
                use_vault_broll=use_vault_broll,
                vault_required_tags=vault_required_tags,
                vault_prefer_tags=vault_prefer_tags,
                vault_asset_ids=vault_asset_ids,
                vault_recent_used_ids=vault_recent_used_ids,
                _used_ids=used_ids,
                _used_lock=used_lock,
                context_text=str(item.get("context_text") or ""),
                min_relevance_score=min_relevance_score,
                exclude_candidate_ids=exclude_candidate_ids,
                _filter_stats=local_stats,
                _persist_filter_stats_output=False,
                _deadline_monotonic=deadline,
                _provider_rotation=int(item.get("_provider_rotation") or 0),
                shared_broll_catalog_path=shared_broll_catalog_path,
                offline=offline,
            )
            return candidates_result, warnings_result, local_stats
        except ValueError as exc:
            return [], [_sanitize_error_text(str(exc))], local_stats

    results_by_key: dict[
        tuple[str, str, str, int, int],
        tuple[list[BrollCandidate], list[str]],
    ] = {}
    stats_by_key: dict[
        tuple[str, str, str, int, int],
        dict[str, Any],
    ] = {}
    breaker = _RateLimitBreaker()
    used_ids: set[str] = set()
    used_lock = threading.Lock()
    workers = max(
        1,
        min(int(max_workers), MAX_BATCH_WORKERS, len(unique)),
    )
    client_ctx = nullcontext(client) if client is not None else _build_client(transport)
    with client_ctx as shared_client:
        executor = _thread_pool_executor_class()(max_workers=workers)
        try:
            futures = {
                executor.submit(run_one, item): key
                for key, item in unique.items()
            }
            pending = set(futures)
            while pending:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    for pending_future in pending:
                        pending_future.cancel()
                    break
                done, _not_done = concurrent.futures.wait(
                    pending,
                    timeout=min(remaining, 0.5),
                    return_when=concurrent.futures.FIRST_COMPLETED,
                )
                if not done:
                    continue
                for fut in done:
                    pending.discard(fut)
                    key = futures[fut]
                    if fut.cancelled():
                        continue
                    try:
                        items, item_warnings, item_stats = fut.result()
                    except ValueError as exc:
                        items = []
                        item_warnings = [_sanitize_error_text(str(exc))]
                        item_stats = _new_filter_stats()
                    results_by_key[key] = (items, item_warnings)
                    stats_by_key[key] = item_stats
        finally:
            executor.shutdown(wait=False, cancel_futures=True)
        for key, item in unique.items():
            requested_limit = int(item["limit"])
            if requested_limit < 8:
                continue
            items, item_warnings = results_by_key.get(
                key,
                ([], []),
            )
            if len(items) >= requested_limit:
                continue
            expanded_items = list(items)
            expanded_warnings = list(item_warnings)
            expanded_stats = stats_by_key.setdefault(
                key,
                _new_filter_stats(),
            )
            seen_ids = {candidate.candidate_id for candidate in expanded_items}
            base_query = sanitize_search_query_en(
                str(item["query"]),
                fallback_index=len(expanded_items),
            )
            variants = [
                f"{base_query} {suffix}".strip()
                for suffix in (
                    "closeup view",
                    "aerial view",
                    "closeup scene",
                )
            ]
            for variant in variants:
                if len(expanded_items) >= requested_limit:
                    break
                if time.monotonic() >= deadline:
                    break
                variant_items, variant_warnings, variant_stats = run_one(
                    {
                        **item,
                        "query": variant,
                        "limit": requested_limit - len(expanded_items),
                    }
                )
                _merge_filter_stats(expanded_stats, variant_stats)
                expanded_warnings.extend(variant_warnings)
                for candidate in variant_items:
                    if candidate.candidate_id in seen_ids:
                        continue
                    seen_ids.add(candidate.candidate_id)
                    expanded_items.append(candidate)
                    if len(expanded_items) >= requested_limit:
                        break
            results_by_key[key] = (expanded_items, expanded_warnings)
    all_candidates = [
        candidate
        for item in unique.values()
        for candidate in results_by_key.get(
            dedup_key(item),
            ([], []),
        )[0]
    ]
    shared_catalog_path_obj = (
        Path(str(shared_broll_catalog_path)).expanduser()
        if shared_broll_catalog_path is not None
        and str(shared_broll_catalog_path).strip()
        else None
    )
    if all_candidates:
        _persist_catalog(
            output,
            all_candidates,
            catalog_path=shared_catalog_path_obj,
        )
    aggregate_stats = _new_filter_stats()
    for key in unique:
        _merge_filter_stats(aggregate_stats, stats_by_key.get(key))
    aggregate_stats = _ensure_filter_stats(aggregate_stats)
    persist_queries: list[Any] = [
        {
            "query": item["query"],
            "kind": item["kind"],
            "orientation": item["orientation"],
            "limit": item["limit"],
            "page": item["page"],
        }
        for item in parsed
    ]
    if int(aggregate_stats.get("total", 0)) > 0 or (
        output / "broll_api_queries.json"
    ).is_file():
        _persist_filter_stats(output, aggregate_stats, queries=persist_queries)
    results_by_query: list[dict[str, Any]] = []
    all_warnings: list[str] = []
    for item in parsed:
        key = dedup_key(item)
        items, warnings = results_by_key.get(key, ([], []))
        item_stats = _ensure_filter_stats(
            stats_by_key.get(key) or _new_filter_stats()
        )
        results_by_query.append(
            {
                "query": item["query"],
                "kind": item["kind"],
                "items": items,
                "warnings": warnings,
                "filter_stats": item_stats,
            }
        )
        all_warnings.extend(warnings)
    if all_candidates:
        _candidates_html(output, results_by_query)
    capped = _cap_batch_warnings(all_warnings)
    if len(set(all_warnings)) > 25:
        log_path = output / "cache" / "broll_warnings.json"
        log_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = log_path.with_name(f".{log_path.name}.{uuid4().hex}.tmp")
        try:
            temporary.write_text(
                json.dumps(
                    list(dict.fromkeys(all_warnings)),
                    ensure_ascii=False,
                    indent=2,
                )
                + "\n",
                encoding="utf-8",
            )
            temporary.replace(log_path)
        finally:
            temporary.unlink(missing_ok=True)
    return results_by_query, capped
