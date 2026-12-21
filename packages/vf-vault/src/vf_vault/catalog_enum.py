"""Closed enum catalog, strict validator and JSON query worker for vf-vault."""

from __future__ import annotations

import json
import os
import re
import unicodedata
import warnings
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from vf_core.contracts import VaultEnumCatalog

from vf_vault.db import (
    AssetRecord,
    AssetRepository,
    MediaType,
    OrientationFilter,
)
from vf_vault.pipeline.matcher import (
    apply_cooldown_policy,
    gain_jitter_db,
    min_cooldown_uses,
)
from vf_vault.search.embedder import SiglipEmbedder

MEDIA_TYPES: tuple[MediaType, ...] = ("video", "image", "sfx", "music")
MAX_SFX_IDS = 20
MAX_MUSIC_IDS = 10
DEFAULT_COOLDOWN_WINDOW = min_cooldown_uses
ORPHAN_ASSET_WARNING = "vault_orphan_asset_skipped"
CATALOG_CACHE_FILENAME = "_catalog_enum_cache.json"
_CATALOG_SCHEMA_VERSION = 1
_LEADING_ID_RE = re.compile(r"^\s*(\d+)")
_TOKEN_RE = re.compile(r"[a-z0-9]+")


def _asset_on_disk(asset: AssetRecord) -> bool:
    raw_path = str(asset.file_path or "").strip()
    if not raw_path:
        return False
    return Path(raw_path).expanduser().is_file()


def _orphan_warning(asset: AssetRecord) -> str:
    return f"{ORPHAN_ASSET_WARNING}:{int(asset.id)}"


def _orphan_warnings(
    repo: AssetRepository,
    media_type: MediaType,
) -> list[str]:
    assets = repo.list_assets(
        status="approved",
        media_type=media_type,
        limit=100000,
    )
    return [
        _orphan_warning(asset)
        for asset in assets
        if not _asset_on_disk(asset)
    ]


class EnumValidationError(ValueError):
    """Fail-closed validation error for closed-enum queries."""

    def __init__(self, code: str, message: str = "") -> None:
        self.code = code
        super().__init__(f"{code}: {message}" if message else code)


def _coerce_id_list(value: object) -> list[int]:
    if value is None:
        return []
    if isinstance(value, (str, int)):
        raw_list: Sequence[object] = [value]
    elif isinstance(value, Sequence):
        raw_list = value
    else:
        raise ValueError("expected list of asset ids")
    ids: list[int] = []
    for item in raw_list:
        if isinstance(item, bool):
            raise ValueError("asset id inválido")
        if isinstance(item, int):
            asset_id = item
        elif isinstance(item, str):
            match = _LEADING_ID_RE.match(item)
            if match is None:
                raise ValueError(f"asset id inválido: {item!r}")
            asset_id = int(match.group(1))
        else:
            raise ValueError(f"asset id inválido: {item!r}")
        if asset_id <= 0:
            raise ValueError(f"asset id deve ser > 0: {asset_id}")
        ids.append(asset_id)
    return list(dict.fromkeys(ids))


class VaultQueryRequest(BaseModel):
    """Strict JSON request accepted by ``vf-vault query-json``."""

    model_config = ConfigDict(extra="forbid")

    media_type: MediaType
    query: str = ""
    required_tags: list[str] = Field(default_factory=list)
    prefer_tags: list[str] = Field(default_factory=list)
    asset_ids: list[int] = Field(default_factory=list)
    orientation: OrientationFilter = "any"
    min_score: float = Field(default=0.0, ge=-1.0, le=1.0)
    limit: int = Field(default=10, ge=0)
    exclude_ids: list[int] = Field(default_factory=list)
    recent_used_ids: list[int] = Field(default_factory=list)
    cooldown_window: int = Field(default=DEFAULT_COOLDOWN_WINDOW, ge=0)
    strict_enum: bool = True
    no_embed: bool = False

    @field_validator("asset_ids", "exclude_ids", "recent_used_ids", mode="before")
    @classmethod
    def _validate_id_lists(cls, value: object) -> list[int]:
        return _coerce_id_list(value)


def _iso_utc(now: datetime | None) -> str:
    moment = now or datetime.now(UTC)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return moment.astimezone(UTC).isoformat()


def _catalog_cache_path(db_path: Path) -> Path:
    return db_path.parent / CATALOG_CACHE_FILENAME


def _stat_entry(path: Path) -> tuple[int, int]:
    try:
        stat = path.stat()
    except OSError:
        return (0, 0)
    return (int(stat.st_mtime_ns), int(stat.st_size))


def _catalog_cache_key(db_path: Path) -> dict[str, int]:
    db_mtime_ns, db_size = _stat_entry(db_path)
    wal_mtime_ns, wal_size = _stat_entry(Path(f"{db_path}-wal"))
    return {
        "db_mtime_ns": db_mtime_ns,
        "db_size": db_size,
        "wal_mtime_ns": wal_mtime_ns,
        "wal_size": wal_size,
        "schema_version": _CATALOG_SCHEMA_VERSION,
    }


def _read_cached_catalog(
    cache_path: Path,
    cache_key: Mapping[str, int],
) -> VaultEnumCatalog | None:
    if not cache_path.is_file():
        return None
    try:
        raw = json.loads(cache_path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        warnings.warn(
            f"vault_catalog_cache_read_failed:{type(exc).__name__}",
            RuntimeWarning,
            stacklevel=2,
        )
        return None
    if not isinstance(raw, dict) or raw.get("stat_key") != dict(cache_key):
        return None
    catalog_raw = raw.get("catalog")
    if not isinstance(catalog_raw, dict):
        return None
    try:
        return VaultEnumCatalog.model_validate(catalog_raw)
    except ValidationError:
        return None


def _write_cached_catalog(
    cache_path: Path,
    cache_key: Mapping[str, int],
    catalog: VaultEnumCatalog,
) -> None:
    payload = {
        "stat_key": dict(cache_key),
        "catalog": catalog.model_dump(mode="json"),
    }
    temporary = cache_path.with_name(f".{cache_path.name}.{uuid4().hex}.tmp")
    try:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        temporary.write_text(
            json.dumps(payload, ensure_ascii=False),
            encoding="utf-8",
        )
        os.replace(temporary, cache_path)
    except OSError as exc:
        warnings.warn(
            f"vault_catalog_cache_write_failed:{type(exc).__name__}",
            RuntimeWarning,
            stacklevel=2,
        )
    finally:
        temporary.unlink(missing_ok=True)


def build_vault_enum_catalog(
    repo: AssetRepository,
    *,
    now: datetime | None = None,
) -> VaultEnumCatalog:
    """Build the closed enum catalog from approved assets and labels."""
    db_path = Path(repo.db_path)
    cache_path = _catalog_cache_path(db_path)
    if now is None:
        cached = _read_cached_catalog(cache_path, _catalog_cache_key(db_path))
        if cached is not None:
            return cached
    tags_by_type: dict[str, list[str]] = {}
    approved_by_type: dict[str, list[AssetRecord]] = {}
    for media_type in MEDIA_TYPES:
        assets = repo.list_assets(
            status="approved",
            media_type=media_type,
            limit=100000,
        )
        valid_assets: list[AssetRecord] = []
        for asset in assets:
            if _asset_on_disk(asset):
                valid_assets.append(asset)
            else:
                warnings.warn(
                    _orphan_warning(asset),
                    RuntimeWarning,
                    stacklevel=2,
                )
        approved_by_type[media_type] = valid_assets
        tags_by_type[media_type] = sorted(
            {tag for asset in valid_assets for tag in asset.tags}
        )
    label_slugs = sorted({label.slug for label in repo.list_labels()})

    def audio_entries(media_type: MediaType, maximum: int) -> list[str]:
        ordered = sorted(
            approved_by_type[media_type],
            key=lambda item: (int(item.id), item.title),
        )
        entries: list[str] = []
        for asset in ordered[:maximum]:
            title = asset.title.strip() or Path(asset.file_path).stem
            entries.append(f"{asset.id}:{title}")
        return entries

    catalog = VaultEnumCatalog(
        tags_by_type=tags_by_type,
        labels=label_slugs,
        audio_ids={
            "sfx": audio_entries("sfx", MAX_SFX_IDS),
            "music": audio_entries("music", MAX_MUSIC_IDS),
        },
        updated_at_utc=_iso_utc(now),
    )
    if now is None:
        _write_cached_catalog(
            cache_path,
            _catalog_cache_key(db_path),
            catalog,
        )
    return catalog


def _coerce_catalog(
    catalog: VaultEnumCatalog | AssetRepository | Mapping[str, Any],
) -> VaultEnumCatalog:
    if isinstance(catalog, VaultEnumCatalog):
        return catalog
    if isinstance(catalog, AssetRepository):
        return build_vault_enum_catalog(catalog)
    return VaultEnumCatalog.model_validate(catalog)


def validate_enum_request(
    request: Mapping[str, Any] | VaultQueryRequest,
    catalog: VaultEnumCatalog | AssetRepository | Mapping[str, Any],
    *,
    strict_enum: bool | None = None,
) -> VaultQueryRequest:
    """Validate a query request against the closed enum catalog.

    Raises ``EnumValidationError(code="invalid_enum_tag")`` fail-closed when
    ``strict_enum`` is enabled and any required tag is outside the catalog.
    """
    validated = (
        request
        if isinstance(request, VaultQueryRequest)
        else VaultQueryRequest.model_validate(request)
    )
    effective_strict = (
        validated.strict_enum if strict_enum is None else bool(strict_enum)
    )
    if not effective_strict or not validated.required_tags:
        return validated
    resolved_catalog = _coerce_catalog(catalog)
    allowed = set(resolved_catalog.tags_by_type.get(validated.media_type, []))
    for tag in validated.required_tags:
        if tag not in allowed:
            raise EnumValidationError(
                "invalid_enum_tag",
                f"tag {tag!r} não pertence ao Enum fechado de {validated.media_type}",
            )
    return validated


def _fold_text(value: object) -> str:
    decomposed = unicodedata.normalize("NFKD", str(value))
    ascii_text = decomposed.encode("ascii", "ignore").decode("ascii")
    return ascii_text.casefold()


def _tokens(text: object) -> set[str]:
    return set(_TOKEN_RE.findall(_fold_text(text)))


def _orientation_matches(asset: AssetRecord, orientation: OrientationFilter) -> bool:
    if orientation == "landscape":
        return int(asset.width) >= int(asset.height) and int(asset.width) > 0
    if orientation == "portrait":
        return int(asset.height) > int(asset.width) and int(asset.height) > 0
    return True


def _normalize_vector(vector: object) -> np.ndarray:
    arr = np.asarray(vector, dtype=np.float32).reshape(-1)
    norm = float(np.linalg.norm(arr))
    if norm > 0:
        arr = (arr / norm).astype(np.float32)
    return arr


def _lexical_candidates(
    repo: AssetRepository,
    request: VaultQueryRequest,
) -> list[tuple[AssetRecord, float]]:
    assets = repo.list_assets(
        status="approved",
        media_type=request.media_type,
        tags=list(request.required_tags) if request.required_tags else None,
        orientation=request.orientation,
        limit=100000,
    )
    excluded = set(request.exclude_ids)
    prefer = set(request.prefer_tags)
    query_tokens = _tokens(request.query)
    scored: list[tuple[AssetRecord, float]] = []
    for asset in assets:
        if int(asset.id) in excluded or not _asset_on_disk(asset):
            continue
        haystack = _tokens(" ".join([asset.title, asset.description, *asset.tags]))
        base = (
            len(query_tokens & haystack) / len(query_tokens)
            if query_tokens
            else 0.0
        )
        if base < float(request.min_score):
            continue
        boost = 0.0
        if prefer:
            matched = len(prefer & set(asset.tags))
            boost = 0.12 * (matched / len(prefer))
        scored.append((asset, float(base + boost)))
    scored.sort(key=lambda item: (-item[1], int(item[0].id)))
    return scored


def _semantic_candidates(
    repo: AssetRepository,
    request: VaultQueryRequest,
    embedder: Any,
) -> list[tuple[AssetRecord, float]] | None:
    rows = repo.load_embeddings(
        status="approved",
        tags=list(request.required_tags) if request.required_tags else None,
        media_type=request.media_type,
    )
    if not rows:
        return None
    model_id = str(getattr(embedder, "model_id", ""))
    compatible = [row for row in rows if row.model_id == model_id]
    if not compatible:
        return None
    query_vector = _normalize_vector(embedder.embed_text(request.query))
    if query_vector.size == 0:
        return []
    assets = repo.get_assets_by_ids([int(row.asset_id) for row in compatible])
    excluded = set(request.exclude_ids)
    prefer = set(request.prefer_tags)
    scored: list[tuple[AssetRecord, float]] = []
    for row in compatible:
        asset = assets.get(int(row.asset_id))
        if asset is None or int(asset.id) in excluded:
            continue
        if asset.status != "approved" or asset.media_type != request.media_type:
            continue
        if not _asset_on_disk(asset):
            continue
        if not _orientation_matches(asset, request.orientation):
            continue
        asset_vector = np.frombuffer(row.vector, dtype=np.float32)
        if asset_vector.size != int(row.dim) or asset_vector.size != query_vector.size:
            continue
        vector = _normalize_vector(asset_vector)
        base = float(np.dot(query_vector, vector))
        if base < float(request.min_score):
            continue
        boost = 0.0
        if prefer:
            matched = len(prefer & set(asset.tags))
            boost = 0.12 * (matched / len(prefer))
        scored.append((asset, float(base + boost)))
    scored.sort(key=lambda item: (-item[1], int(item[0].id)))
    return scored


def _asset_item(
    asset: AssetRecord,
    score: float,
    *,
    search_mode: str,
    cooldown_relaxed: bool,
    jitter: float,
) -> dict[str, Any]:
    peak_offset = (
        float(asset.peak_offset_sec)
        if asset.peak_offset_sec is not None
        else 0.0
    )
    return {
        "asset_id": int(asset.id),
        "file_path": str(asset.file_path),
        "media_type": asset.media_type,
        "title": asset.title,
        "description": asset.description,
        "duration_ms": int(round(float(asset.duration_sec) * 1000.0)),
        "peak_frame_ms": int(round(peak_offset * 1000.0)),
        "has_alpha": bool(asset.has_alpha),
        "bpm": float(asset.bpm) if asset.bpm is not None else None,
        "tags": list(asset.tags),
        "labels": list(asset.labels),
        "license": asset.license,
        "creator": asset.creator,
        "source_url": str(asset.source_url or ""),
        "score": float(score),
        "cooldown_relaxed": bool(cooldown_relaxed),
        "gain_jitter_db": float(jitter),
        "search_mode": search_mode,
    }


def _resolve_asset_ids(
    repo: AssetRepository,
    request: VaultQueryRequest,
) -> list[tuple[AssetRecord, float]]:
    excluded = set(request.exclude_ids)
    required = set(request.required_tags)
    resolved: list[tuple[AssetRecord, float]] = []
    seen: set[int] = set()
    for asset_id in request.asset_ids:
        if asset_id in seen:
            continue
        seen.add(asset_id)
        asset = repo.get_asset(asset_id)
        if asset is None or asset.status != "approved":
            continue
        if asset.media_type != request.media_type or not _asset_on_disk(asset):
            continue
        if asset_id in excluded:
            continue
        if required and not required.issubset(set(asset.tags)):
            continue
        if not _orientation_matches(asset, request.orientation):
            continue
        resolved.append((asset, 1.0))
    return resolved[: int(request.limit)]


def execute_vault_query(
    repo: AssetRepository,
    payload: Mapping[str, Any] | VaultQueryRequest,
    *,
    catalog: VaultEnumCatalog | None = None,
    settings: Any | None = None,
    embedder: Any | None = None,
) -> dict[str, Any]:
    """Execute a validated JSON query with semantic/lexical fallback + cooldown."""
    resolved_catalog = catalog or build_vault_enum_catalog(repo)
    request = validate_enum_request(payload, resolved_catalog)
    if request.asset_ids:
        chosen = _resolve_asset_ids(repo, request)
        mode = "asset_ids"
        relaxed = False
    else:
        scored: list[tuple[AssetRecord, float]] | None = None
        mode = "lexical"
        if request.query.strip() and not request.no_embed:
            candidate_embedder = embedder
            if candidate_embedder is None:
                try:
                    candidate_embedder = SiglipEmbedder(settings)
                except (ImportError, RuntimeError, TypeError):
                    candidate_embedder = None
            if candidate_embedder is not None:
                try:
                    scored = _semantic_candidates(repo, request, candidate_embedder)
                except (ImportError, RuntimeError, OSError):
                    scored = None
                if scored is not None:
                    mode = "semantic"
        if scored is None:
            scored = _lexical_candidates(repo, request)
            mode = "lexical"
        candidate_ids = [int(asset.id) for asset, _score in scored]
        pool_total = repo.count_assets(
            status="approved",
            media_type=request.media_type,
        )
        allowed_ids, relaxed = apply_cooldown_policy(
            candidate_ids,
            request.recent_used_ids,
            cooldown_window=request.cooldown_window,
            pool_total=pool_total,
        )
        if (
            not relaxed
            and int(request.cooldown_window) > 0
            and pool_total <= int(request.cooldown_window)
            and bool(candidate_ids)
        ):
            relaxed = True
        allowed_set = set(allowed_ids)
        chosen = [
            (asset, score)
            for asset, score in scored
            if int(asset.id) in allowed_set
        ][: int(request.limit)]
    items: list[dict[str, Any]] = []
    for index, (asset, score) in enumerate(chosen):
        jitter = gain_jitter_db(
            int(asset.id),
            occurrence=index,
            seed=f"{request.media_type}:{request.query}",
        )
        items.append(
            _asset_item(
                asset,
                score,
                search_mode=mode,
                cooldown_relaxed=relaxed,
                jitter=jitter,
            )
        )
    return {
        "ok": True,
        "media_type": request.media_type,
        "search_mode": mode,
        "cooldown_window": int(request.cooldown_window),
        "cooldown_relaxed": bool(relaxed),
        "count": len(items),
        "results": items,
        "items": items,
        "assets": items,
        "warnings": _orphan_warnings(repo, request.media_type),
    }


def ingest_asset_payload(
    repo: AssetRepository,
    payload: Mapping[str, Any],
) -> AssetRecord:
    """Register one asset from a JSON worker payload (approved by default)."""
    from vf_vault.db import AssetCreate

    data = dict(payload)
    file_path = data.get("file_path")
    if not isinstance(file_path, str) or not file_path.strip():
        raise ValueError("file_path é obrigatório")
    data["file_path"] = Path(file_path)
    media_type = str(data.get("media_type") or "video")
    data.setdefault("media_type", media_type)
    data.setdefault("source_type", media_type)
    data.setdefault("status", "approved")
    if not data.get("sha256"):
        source = Path(file_path)
        if source.is_file():
            data["sha256"] = _sha256_file(source)
        else:
            data["sha256"] = _sha256_text(str(source))
    create = AssetCreate.model_validate(data)
    return repo.create_asset(create)


def _sha256_file(path: Path) -> str:
    import hashlib

    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _sha256_text(text: str) -> str:
    import hashlib

    return hashlib.sha256(text.encode("utf-8")).hexdigest()


__all__ = [
    "CATALOG_CACHE_FILENAME",
    "DEFAULT_COOLDOWN_WINDOW",
    "MEDIA_TYPES",
    "ORPHAN_ASSET_WARNING",
    "EnumValidationError",
    "VaultQueryRequest",
    "build_vault_enum_catalog",
    "execute_vault_query",
    "ingest_asset_payload",
    "validate_enum_request",
]
