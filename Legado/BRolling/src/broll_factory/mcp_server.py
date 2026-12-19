"""Servidor MCP (stdio) do broll-factory para editores semi-automáticos."""

from __future__ import annotations

import contextlib
import hashlib
import inspect
import json
import math
import re
import shutil
import tempfile
from array import array
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
from functools import wraps
from pathlib import Path
from typing import Any, Literal, cast
from urllib.parse import urlparse

import httpx
from PIL import Image, UnidentifiedImageError

try:
    from mcp.server.fastmcp import FastMCP  # type: ignore[attr-defined]
except ImportError:  # mcp >= 2 renomeou FastMCP para MCPServer
    from mcp.server.mcpserver import MCPServer as FastMCP

from broll_factory import __version__
from broll_factory.config import Settings
from broll_factory.db import (
    AssetNotFoundError,
    AssetRecord,
    AssetRepository,
    DuplicateAssetError,
    HtmlTemplateRecord,
    MediaType,
    normalize_tag,
)
from broll_factory.doctor import run_doctor
from broll_factory.extractors.news_meta import extract_news_metadata_from_url
from broll_factory.io_utils import write_bytes_atomic
from broll_factory.logging_utils import (
    ExportFormat,
    LogLevel,
    configure_log_store,
    get_log_store,
)
from broll_factory.media.ffmpeg import (
    KenBurnsMotion,
    compose_video_over_wallpaper,
)
from broll_factory.pipeline.export import export_match_plan_fcpxml
from broll_factory.pipeline.ingest import (
    BatchIngestReport,
    IngestPipeline,
    group_urls_for_ingest,
)
from broll_factory.pipeline.jobs import JobManager
from broll_factory.pipeline.matcher import (
    attach_music_tracks,
    attach_sfx_suggestions,
    group_cues_into_windows,
    match_cues,
    parse_srt,
)
from broll_factory.pipeline.matcher import (
    suggest_assets_for_script as _suggest_assets_for_script_impl,
)
from broll_factory.pipeline.music import MusicIngestPipeline
from broll_factory.pipeline.recipes import (
    list_all_recipes,
    randomize_card_style,
    randomize_site_config,
    resolve_recipe,
)
from broll_factory.pipeline.sfx import SfxIngestPipeline
from broll_factory.pipeline.tagging import infer_smart_tags
from broll_factory.render.cards import (
    CARD_REGISTRY,
    CardKind,
    get_card_catalog,
    get_card_schema,
    render_card,
)
from broll_factory.render.cards import preview_card_png as preview_card_png_unified
from broll_factory.render.renderer import RenderOptions, SiteRenderConfig
from broll_factory.render.styles_config import (
    CARD_STYLE_PRESETS,
    AspectPreset,
    CardStyleConfig,
    EasingCurve,
)
from broll_factory.render.templates_manager import (
    inspect_any_template_schema,
    inspect_html_template_schema,
    render_managed_template,
)
from broll_factory.render.wallpapers import (
    WallpaperConfig,
    render_wallpaper_png,
)
from broll_factory.search.embedder import (
    BatchSearchQuery,
    Embedder,
    SemanticSearchEngine,
    SiglipEmbedder,
)

# Dependências resolvidas sob demanda / injetadas via configure_mcp (testes).
settings: Settings | None = None
repo: AssetRepository | None = None
search_engine: SemanticSearchEngine | None = None
pipeline: IngestPipeline | None = None
embedder: Embedder | None = None
sfx_pipeline: SfxIngestPipeline | None = None
music_pipeline: MusicIngestPipeline | None = None
job_manager: JobManager | None = None


class _Context:
    def __init__(
        self,
        resolved_settings: Settings,
        resolved_repo: AssetRepository,
        resolved_engine: SemanticSearchEngine,
        resolved_pipeline: IngestPipeline,
        resolved_sfx_pipeline: SfxIngestPipeline | None = None,
        resolved_music_pipeline: MusicIngestPipeline | None = None,
        resolved_job_manager: JobManager | None = None,
    ) -> None:
        self.settings = resolved_settings
        self.repo = resolved_repo
        self.search_engine = resolved_engine
        self.pipeline = resolved_pipeline
        self.sfx_pipeline = resolved_sfx_pipeline
        self.music_pipeline = resolved_music_pipeline
        self.job_manager = resolved_job_manager


def configure_mcp(
    settings: Settings | None = None,
    repo: AssetRepository | None = None,
    search_engine: SemanticSearchEngine | None = None,
    pipeline: IngestPipeline | None = None,
    embedder: Embedder | None = None,
    sfx_pipeline: SfxIngestPipeline | None = None,
    music_pipeline: MusicIngestPipeline | None = None,
    job_manager: JobManager | None = None,
) -> _Context:
    """Configura as dependências globais usadas pelas tools (injeção de teste)."""
    previous_job_manager = globals().get("job_manager")
    globals()["settings"] = settings
    globals()["repo"] = repo
    globals()["search_engine"] = search_engine
    globals()["pipeline"] = pipeline
    globals()["embedder"] = embedder
    globals()["sfx_pipeline"] = sfx_pipeline
    globals()["music_pipeline"] = music_pipeline
    globals()["job_manager"] = job_manager
    if previous_job_manager is not None and previous_job_manager is not job_manager:
        with contextlib.suppress(Exception):
            previous_job_manager.shutdown(wait=False)
    return _resolve_context()


def _resolve_context() -> _Context:
    global settings, repo, search_engine, pipeline, embedder
    global sfx_pipeline, music_pipeline, job_manager
    resolved_settings = settings if settings is not None else Settings()
    resolved_settings.ensure_dirs()
    resolved_repo = repo if repo is not None else AssetRepository(resolved_settings)
    resolved_embedder = embedder
    if resolved_embedder is None and search_engine is not None:
        resolved_embedder = search_engine.embedder
    if resolved_embedder is None and pipeline is not None:
        resolved_embedder = pipeline.embedder
    if resolved_embedder is None:
        resolved_embedder = SiglipEmbedder(resolved_settings)
    resolved_engine = (
        search_engine
        if search_engine is not None
        else SemanticSearchEngine(resolved_repo, resolved_embedder)
    )
    resolved_pipeline = (
        pipeline
        if pipeline is not None
        else IngestPipeline(resolved_settings, resolved_repo, resolved_embedder)
    )
    resolved_sfx_pipeline = (
        sfx_pipeline
        if sfx_pipeline is not None
        else SfxIngestPipeline(resolved_settings, resolved_repo, resolved_embedder)
    )
    resolved_music_pipeline = (
        music_pipeline
        if music_pipeline is not None
        else MusicIngestPipeline(resolved_settings, resolved_repo, resolved_embedder)
    )
    resolved_job_manager = (
        job_manager
        if job_manager is not None
        else JobManager(resolved_pipeline, resolved_sfx_pipeline)
    )
    settings = resolved_settings
    repo = resolved_repo
    search_engine = resolved_engine
    pipeline = resolved_pipeline
    embedder = resolved_embedder
    sfx_pipeline = resolved_sfx_pipeline
    music_pipeline = resolved_music_pipeline
    job_manager = resolved_job_manager
    return _Context(
        resolved_settings,
        resolved_repo,
        resolved_engine,
        resolved_pipeline,
        resolved_sfx_pipeline,
        resolved_music_pipeline,
        resolved_job_manager,
    )


def _asset_to_dict(asset: Any) -> dict[str, object]:
    if isinstance(asset, dict):
        return {
            "id": asset.get("id", asset.get("asset_id")),
            "file_path": str(asset.get("file_path", "")),
            "duration_sec": float(asset.get("duration_sec", 0) or 0),
            "has_alpha": bool(asset.get("has_alpha", False)),
            "tags": list(asset.get("tags") or []),
            "media_type": asset.get("media_type", "video"),
            "status": asset.get("status"),
            "title": asset.get("title", ""),
            "description": str(asset.get("description", "") or ""),
            "use_count": asset.get("use_count", 0),
            "last_used_at": str(asset["last_used_at"]) if asset.get("last_used_at") else None,
            "source_url": asset.get("source_url"),
            "labels": list(asset.get("labels") or []),
            "parent_asset_id": asset.get("parent_asset_id"),
            "creator": str(asset.get("creator", "") or ""),
            "license": str(asset.get("license", "local_curated") or "local_curated"),
            "license_version": str(asset.get("license_version", "") or ""),
            "attribution_required": bool(asset.get("attribution_required", False)),
            "peak_offset_sec": asset.get("peak_offset_sec"),
        }
    if isinstance(asset, AssetRecord):
        return {
            "id": asset.id,
            "file_path": str(asset.file_path),
            "duration_sec": float(asset.duration_sec),
            "has_alpha": bool(asset.has_alpha),
            "tags": list(asset.tags),
            "media_type": asset.media_type,
            "status": asset.status,
            "title": asset.title,
            "description": asset.description,
            "use_count": int(asset.use_count),
            "last_used_at": asset.last_used_at.isoformat() if asset.last_used_at else None,
            "source_url": asset.source_url,
            "labels": list(asset.labels),
            "parent_asset_id": asset.parent_asset_id,
            "creator": asset.creator,
            "license": asset.license,
            "license_version": asset.license_version,
            "attribution_required": bool(asset.attribution_required),
            "peak_offset_sec": asset.peak_offset_sec,
        }
    return {
        "id": getattr(asset, "id", getattr(asset, "asset_id", None)),
        "file_path": str(getattr(asset, "file_path", "")),
        "duration_sec": float(getattr(asset, "duration_sec", 0) or 0),
        "has_alpha": bool(getattr(asset, "has_alpha", False)),
        "tags": list(getattr(asset, "tags", []) or []),
        "media_type": getattr(asset, "media_type", "video"),
        "status": getattr(asset, "status", None),
        "title": getattr(asset, "title", ""),
        "description": str(getattr(asset, "description", "") or ""),
        "use_count": getattr(asset, "use_count", 0),
        "last_used_at": str(getattr(asset, "last_used_at", "") or "") or None,
        "source_url": getattr(asset, "source_url", None),
        "labels": list(getattr(asset, "labels", []) or []),
        "parent_asset_id": getattr(asset, "parent_asset_id", None),
        "creator": str(getattr(asset, "creator", "") or ""),
        "license": str(getattr(asset, "license", "local_curated") or "local_curated"),
        "license_version": str(getattr(asset, "license_version", "") or ""),
        "attribution_required": bool(getattr(asset, "attribution_required", False)),
        "peak_offset_sec": getattr(asset, "peak_offset_sec", None),
    }


def _hit_to_dict(hit: Any) -> dict[str, object] | None:
    if isinstance(hit, dict):
        asset_obj = hit.get("asset")
        score_value = hit.get("score", hit.get("final_score", 0.0))
        status = asset_obj.get("status") if isinstance(asset_obj, dict) else hit.get("status")
        if status is not None and status != "approved":
            return None
        base: dict[str, object] = {
            "id": hit.get("asset_id", hit.get("id")),
            "score": float(score_value or 0.0),
            "base_similarity": float(
                hit.get(
                    "base_similarity",
                    hit.get("cosine_similarity", score_value),
                )
                or 0.0
            ),
        }
        if isinstance(asset_obj, dict):
            base.update(_asset_to_dict(asset_obj))
            base["score"] = float(score_value or 0.0)
        else:
            base.update(
                {
                    "file_path": str(hit.get("file_path", "")),
                    "duration_sec": float(hit.get("duration_sec", 0) or 0),
                    "has_alpha": bool(hit.get("has_alpha", False)),
                    "tags": list(hit.get("tags") or []),
                }
            )
        return base
    asset = getattr(hit, "asset", None)
    status_value = getattr(asset, "status", None) if asset is not None else None
    if status_value is not None and status_value != "approved":
        return None
    score_obj = getattr(hit, "score", None)
    if score_obj is None:
        score_obj = getattr(hit, "final_score", 0.0)
    base_obj = getattr(hit, "base_similarity", None)
    if base_obj is None:
        base_obj = getattr(hit, "cosine_similarity", score_obj)
    result: dict[str, object] = {
        "score": float(score_obj or 0.0),
        "base_similarity": float(base_obj or 0.0),
    }
    if asset is not None:
        result.update(_asset_to_dict(asset))
        result["score"] = float(score_obj or 0.0)
    else:
        result.update(
            {
                "id": getattr(hit, "asset_id", getattr(hit, "id", None)),
                "file_path": str(getattr(hit, "file_path", "")),
                "duration_sec": float(getattr(hit, "duration_sec", 0) or 0),
                "has_alpha": bool(getattr(hit, "has_alpha", False)),
                "tags": list(getattr(hit, "tags", []) or []),
            }
        )
    return result


def _report_to_dict(report: Any) -> dict[str, object]:
    if isinstance(report, dict):
        created_obj = report.get("created") or []
        errors_obj = report.get("errors") or []
    elif isinstance(report, BatchIngestReport):
        created_obj = report.created
        errors_obj = report.errors
    else:
        created_obj = getattr(report, "created", []) or []
        errors_obj = getattr(report, "errors", []) or []
    created: list[dict[str, object]] = []
    for item in created_obj:
        created.append(_asset_to_dict(item))
    errors: list[tuple[str, str, str]] = []
    for error in errors_obj:
        if isinstance(error, (list, tuple)) and len(error) >= 3:
            errors.append((str(error[0]), str(error[1]), str(error[2])))
        elif isinstance(error, dict):
            errors.append(
                (
                    str(error.get("url", "")),
                    str(error.get("type", error.get("error_type", "Error"))),
                    str(error.get("message", error.get("error", ""))),
                )
            )
        else:
            errors.append((str(error), "Error", str(error)))
    return {"created": created, "errors": errors}


_FIX_HINTS: dict[str, str] = {
    "asset_not_found": (
        "confirme o asset_id com search_broll/search_sfx/search_music/search_images "
        "ou list_assets"
    ),
    "duplicate_asset": "o arquivo já está na biblioteca; busque pelo sha256/título existente",
    "invalid_media_type": (
        "use a tool correspondente ao media_type do asset "
        "(video/image/sfx/music)"
    ),
    "validation_error": (
        "corrija os parâmetros (query vazia, min_score ou faixa de duração inválida)"
    ),
    "not_found": (
        "confira os slugs/kinds disponíveis com list_available_templates"
    ),
    "file_not_found": "verifique se o caminho existe e se o diretório de dados está correto",
    "media_error": "verifique o ffmpeg/ffprobe e a integridade do arquivo de mídia",
    "embedder_unavailable": (
        "instale o extra de IA (pip install \"broll-factory[ai]\") ou rode o doctor"
    ),
    "unexpected_error": "consulte o doctor (broll-factory doctor) e tente novamente",
}


def _error_code(exc: BaseException) -> str:
    if isinstance(exc, AssetNotFoundError):
        return "asset_not_found"
    if isinstance(exc, DuplicateAssetError):
        return "duplicate_asset"
    if isinstance(exc, FileNotFoundError):
        return "file_not_found"
    if type(exc).__name__ in ("MediaProcessingError", "VideoExtractionError"):
        return "media_error"
    if isinstance(exc, ValueError):
        message = str(exc).casefold()
        if (
            "não é sfx" in message
            or "não é música" in message
            or "não é vídeo" in message
            or "não é imagem" in message
            or "media_type" in message
        ):
            return "invalid_media_type"
        return "validation_error"
    if isinstance(exc, LookupError):
        return "not_found"
    if isinstance(exc, RuntimeError):
        message = str(exc).casefold()
        if any(term in message for term in ("siglip", "embedder", "transformers", "torch")):
            return "embedder_unavailable"
    return "unexpected_error"


def _clean_labels(labels: Sequence[str] | None) -> list[str]:
    cleaned: list[str] = []
    for raw in labels or []:
        value = str(raw or "").strip()
        if value and value not in cleaned:
            cleaned.append(value)
    return cleaned


def _label_match_groups(
    repo_obj: AssetRepository,
    labels: Sequence[str] | None,
    include_sublabels: bool = True,
) -> list[list[str]]:
    cleaned = _clean_labels(labels)
    if not cleaned:
        return []
    if not include_sublabels:
        return [[label] for label in cleaned]
    labels_payload = repo_obj.list_labels()
    children: dict[str, list[str]] = {}
    for item in labels_payload:
        parent = item.parent_slug
        if parent:
            children.setdefault(str(parent), []).append(str(item.slug))
    groups: list[list[str]] = []
    for root in cleaned:
        group = [root]
        queue = [root]
        while queue:
            current = queue.pop(0)
            for child in children.get(current, []):
                if child not in group:
                    group.append(child)
                    queue.append(child)
        groups.append(group)
    return groups


def _labels_satisfied_groups(
    asset_labels: Sequence[str], groups: Sequence[Sequence[str]]
) -> bool:
    if not groups:
        return True
    present = {str(label) for label in asset_labels}
    return all(
        any(label in present for label in group) for group in groups
    )


def _hit_asset_labels(
    hit: Any, mapped: Mapping[str, object], repo_obj: AssetRepository
) -> list[str]:
    asset = getattr(hit, "asset", None)
    if isinstance(asset, AssetRecord):
        return list(asset.labels)
    if isinstance(hit, dict):
        raw_asset = hit.get("asset")
        if isinstance(raw_asset, AssetRecord):
            return list(raw_asset.labels)
        if isinstance(raw_asset, dict):
            return [str(label) for label in (raw_asset.get("labels") or [])]
    mapped_labels = mapped.get("labels")
    if isinstance(mapped_labels, list) and mapped_labels:
        return [str(label) for label in mapped_labels]
    mapped_id = mapped.get("id")
    if mapped_id is not None:
        record = repo_obj.get_asset(int(str(mapped_id)))
        if record is not None:
            return list(record.labels)
    if isinstance(mapped_labels, list):
        return [str(label) for label in mapped_labels]
    return []


def _map_hits(
    hits: Sequence[Any],
    *,
    limit: int,
    labels: Sequence[str] | None,
    repo_obj: AssetRepository,
    expected_media_type: str | None = None,
    include_sublabels: bool = True,
) -> list[dict[str, object]]:
    groups = _label_match_groups(repo_obj, labels, include_sublabels)
    if int(limit) <= 0:
        return []
    results: list[dict[str, object]] = []
    for hit in list(hits):
        mapped = _hit_to_dict(hit)
        if mapped is None:
            continue
        if (
            expected_media_type is not None
            and str(mapped.get("media_type") or "") != expected_media_type
        ):
            continue
        status = mapped.get("status")
        if status is not None and str(status) != "approved":
            continue
        if groups and not _labels_satisfied_groups(
            _hit_asset_labels(hit, mapped, repo_obj), groups
        ):
            continue
        results.append(mapped)
        if len(results) >= int(limit):
            break
    return results


def _decode_vector(raw: bytes) -> list[float]:
    values = array("f")
    values.frombytes(raw)
    return [float(value) for value in values]


def _normalize_values(values: Sequence[float]) -> list[float]:
    norm = math.sqrt(sum(float(value) * float(value) for value in values))
    if norm <= 0.0:
        return []
    return [float(value) / norm for value in values]


def _effective_query_limit(limit: int, labels: Sequence[str] | None) -> int:
    if int(limit) < 0:
        raise ValueError("limit deve ser >= 0")
    if _clean_labels(labels) and int(limit) > 0:
        return max(int(limit) * 5, 50)
    return int(limit)


def _accepts_keyword(fn: object, keyword: str) -> bool:
    try:
        signature = inspect.signature(cast(Any, fn))
    except (TypeError, ValueError):
        return False
    if keyword in signature.parameters:
        return True
    return any(
        parameter.kind is inspect.Parameter.VAR_KEYWORD
        for parameter in signature.parameters.values()
    )


def tool_guard(fn: Callable[..., Any]) -> Callable[..., Any]:
    """Envelopa erros em ``{ok, error_code, message, fix_hint}`` preservando a assinatura.

    Em sucesso retorna o payload; dicts ganham ``ok: True`` (se ainda não o têm).
    As funções puras continuam lançando exceções — o guard vale só no registro MCP.
    """

    @wraps(fn)
    def guarded(*args: Any, **kwargs: Any) -> Any:
        try:
            result = fn(*args, **kwargs)
        except Exception as exc:
            code = _error_code(exc)
            return {
                "ok": False,
                "error_code": code,
                "message": f"{type(exc).__name__}: {exc}",
                "fix_hint": _FIX_HINTS.get(code, _FIX_HINTS["unexpected_error"]),
            }
        if isinstance(result, dict) and "ok" not in result:
            return {"ok": True, **result}
        return result

    try:
        evaluated_signature = inspect.signature(fn, eval_str=True)
    except Exception:
        evaluated_signature = inspect.signature(fn)
    guarded.__signature__ = evaluated_signature  # type: ignore[attr-defined]
    return guarded


def call_guarded(fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
    """Chama ``fn`` através do ``tool_guard`` (envelope estruturado de erro)."""
    return tool_guard(fn)(*args, **kwargs)


mcp = FastMCP("broll-factory")


def search_broll(
    query: str,
    tags: list[str] | None = None,
    prefer_tags: list[str] | None = None,
    min_score: float | None = None,
    limit: int = 5,
    exclude_ids: list[int] | None = None,
    orientation: Literal["landscape", "portrait", "any"] = "any",
    min_duration_sec: float | None = None,
    max_duration_sec: float | None = None,
    labels: list[str] | None = None,
    include_sublabels: bool = True,
) -> list[dict[str, object]]:
    """Busca B-rolls aprovados (sempre ``media_type='video'``)."""
    context = _resolve_context()
    effective_limit = _effective_query_limit(int(limit), labels)
    resolved_min_score = (
        context.settings.min_search_score
        if min_score is None
        else float(min_score)
    )
    hits = context.search_engine.search(
        query,
        tags=tags,
        prefer_tags=prefer_tags,
        min_score=resolved_min_score,
        limit=effective_limit,
        exclude_ids=exclude_ids,
        orientation=orientation,
        min_duration_sec=min_duration_sec,
        max_duration_sec=max_duration_sec,
        media_type="video",
    )
    return _map_hits(
        list(hits),
        limit=int(limit),
        labels=labels,
        repo_obj=context.repo,
        expected_media_type="video",
        include_sublabels=include_sublabels,
    )


def search_videos(
    query: str,
    tags: list[str] | None = None,
    prefer_tags: list[str] | None = None,
    labels: list[str] | None = None,
    limit: int = 5,
    exclude_ids: list[int] | None = None,
    min_score: float = 0.0,
) -> list[dict[str, object]]:
    """Alias explícito de busca de B-rolls: sempre ``media_type='video'``."""
    return search_broll(
        query,
        tags=tags,
        prefer_tags=prefer_tags,
        min_score=float(min_score),
        limit=int(limit),
        exclude_ids=exclude_ids,
        labels=labels,
    )


def match_script_brolls(
    srt_content: str,
    min_score: float | None = None,
    min_window_sec: float = 2.0,
    max_window_sec: float = 8.0,
    allow_intra_video_reuse: bool = False,
    include_sfx: bool = True,
    include_music: bool = False,
    music_query: str = "",
) -> dict[str, object]:
    """Casa um roteiro SRT com B-rolls locais e retorna o plano (com gaps)."""
    context = _resolve_context()
    resolved_min_score = (
        context.settings.min_search_score
        if min_score is None
        else float(min_score)
    )
    cues = group_cues_into_windows(
        parse_srt(srt_content),
        min_window_sec=float(min_window_sec),
        max_window_sec=float(max_window_sec),
    )
    plan = match_cues(
        cues,
        context.search_engine,
        min_score=resolved_min_score,
        allow_intra_video_reuse=bool(allow_intra_video_reuse),
    )
    if include_sfx:
        attach_sfx_suggestions(plan, context.repo, context.search_engine)
    if include_music:
        attach_music_tracks(
            plan,
            context.repo,
            context.search_engine,
            music_query=music_query,
        )
    return plan.model_dump(mode="json")


def suggest_assets_for_script(
    script_or_srt: str,
    max_per_class: int = 3,
    min_score: float = 0.15,
    labels: list[str] | None = None,
) -> dict[str, object]:
    """Sugere múltiplos assets aprovados separados por classe para o roteiro."""
    context = _resolve_context()
    report = _suggest_assets_for_script_impl(
        script_or_srt,
        context.repo,
        context.search_engine,
        max_per_class=int(max_per_class),
        min_score=float(min_score),
        labels=_clean_labels(labels),
    )
    return report.model_dump(mode="json")


def search_sfx(
    query: str,
    tags: list[str] | None = None,
    prefer_tags: list[str] | None = None,
    limit: int = 5,
    exclude_ids: list[int] | None = None,
    min_duration_sec: float | None = None,
    max_duration_sec: float | None = None,
    labels: list[str] | None = None,
    include_sublabels: bool = True,
) -> list[dict[str, object]]:
    """Busca efeitos sonoros aprovados (sempre ``media_type='sfx'``)."""
    context = _resolve_context()
    effective_limit = _effective_query_limit(int(limit), labels)
    hits = context.search_engine.search_sfx(
        query,
        tags=tags,
        prefer_tags=prefer_tags,
        limit=effective_limit,
        exclude_ids=exclude_ids,
        min_duration_sec=min_duration_sec,
        max_duration_sec=max_duration_sec,
    )
    return _map_hits(
        list(hits),
        limit=int(limit),
        labels=labels,
        repo_obj=context.repo,
        expected_media_type="sfx",
        include_sublabels=include_sublabels,
    )


def _image_result_dicts(
    scored: Sequence[tuple[float, int, AssetRecord]], limit: int
) -> list[dict[str, object]]:
    ordered = sorted(scored, key=lambda item: (-item[0], item[1]))
    results: list[dict[str, object]] = []
    for score, _asset_id, asset in ordered[: max(0, int(limit))]:
        item = _asset_to_dict(asset)
        item["score"] = float(score)
        item["base_similarity"] = float(score)
        results.append(item)
    return results


def search_images(
    query: str,
    tags: list[str] | None = None,
    labels: list[str] | None = None,
    limit: int = 5,
    exclude_ids: list[int] | None = None,
    include_sublabels: bool = True,
) -> list[dict[str, object]]:
    """Busca exclusivamente imagens aprovadas (``media_type='image'``)."""
    context = _resolve_context()
    if not isinstance(query, str) or not query.strip():
        raise ValueError("query de busca de imagens não pode ser vazia")
    if int(limit) < 0:
        raise ValueError("limit deve ser >= 0")
    if int(limit) == 0:
        return []
    groups = _label_match_groups(
        context.repo, labels, include_sublabels
    )
    excluded = {int(item) for item in (exclude_ids or [])}
    tag_filter = [str(tag) for tag in tags] if tags else None
    rows = context.repo.load_embeddings(
        status="approved", tags=tag_filter, media_type="image"
    )
    model_id = str(getattr(context.search_engine.embedder, "model_id", ""))
    compatible = [row for row in rows if str(row.model_id) == model_id]
    scored: list[tuple[float, int, AssetRecord]] = []
    if compatible:
        query_vector = _normalize_values(
            [
                float(value)
                for value in context.search_engine.embedder.embed_text(query)
            ]
        )
        if query_vector:
            ids = [int(row.asset_id) for row in compatible]
            get_batch = getattr(context.repo, "get_assets_by_ids", None)
            assets_by_id: dict[int, AssetRecord]
            if callable(get_batch):
                assets_by_id = cast(
                    dict[int, AssetRecord], get_batch(ids)
                )
            else:
                assets_by_id = {}
                for image_id in ids:
                    record = context.repo.get_asset(image_id)
                    if record is not None:
                        assets_by_id[image_id] = record
            for row in compatible:
                asset_id = int(row.asset_id)
                if asset_id in excluded:
                    continue
                asset = assets_by_id.get(asset_id)
                if (
                    asset is None
                    or asset.media_type != "image"
                    or asset.status != "approved"
                ):
                    continue
                if not _labels_satisfied_groups(asset.labels, groups):
                    continue
                raw_vector = _decode_vector(row.vector)
                if len(raw_vector) != len(query_vector):
                    continue
                vector = _normalize_values(raw_vector)
                if not vector:
                    continue
                score = sum(
                    left * right
                    for left, right in zip(
                        query_vector, vector, strict=True
                    )
                )
                if score <= 0.0:
                    continue
                scored.append((float(score), asset_id, asset))
    if scored:
        return _image_result_dicts(scored, int(limit))

    query_tokens = {
        token
        for token in re.findall(r"[a-z0-9]+", query.casefold())
        if token
    }
    if not query_tokens:
        return []
    search_text_fn = getattr(context.repo, "search_assets_by_text", None)
    if callable(search_text_fn):
        raw_candidates = search_text_fn(
            query,
            media_type="image",
            status="approved",
            tags=tag_filter,
            limit=100000,
        )
        candidates = list(cast(Sequence[AssetRecord], raw_candidates))
    else:
        candidates = context.repo.list_assets(
            status="approved",
            media_type="image",
            tags=tag_filter,
            limit=100000,
        )
    for asset in candidates:
        if asset.media_type != "image" or asset.status != "approved":
            continue
        if int(asset.id) in excluded:
            continue
        if not _labels_satisfied_groups(asset.labels, groups):
            continue
        searchable = (
            f"{asset.title} {asset.description} {' '.join(asset.tags)}"
        ).casefold()
        field_tokens = set(re.findall(r"[a-z0-9]+", searchable))
        overlap = len(query_tokens & field_tokens)
        if overlap <= 0:
            continue
        scored.append(
            (overlap / len(query_tokens), int(asset.id), asset)
        )
    return _image_result_dicts(scored, int(limit))


def search_all_resources(
    query: str,
    labels: list[str] | None = None,
    limit_per_type: int = 5,
    include_sublabels: bool = True,
) -> dict[str, object]:
    """Busca separadamente vídeos, imagens, SFX e músicas aprovados."""
    if not isinstance(query, str) or not query.strip():
        raise ValueError("query de busca não pode ser vazia")
    if int(limit_per_type) < 0:
        raise ValueError("limit_per_type deve ser >= 0")
    limit = int(limit_per_type)
    return {
        "videos": search_broll(
            query,
            labels=labels,
            limit=limit,
            include_sublabels=include_sublabels,
        ),
        "images": search_images(
            query,
            labels=labels,
            limit=limit,
            include_sublabels=include_sublabels,
        ),
        "sfx": search_sfx(
            query,
            labels=labels,
            limit=limit,
            include_sublabels=include_sublabels,
        ),
        "music": search_music(
            query,
            labels=labels,
            limit=limit,
            include_sublabels=include_sublabels,
        ),
    }


def mark_sfx_used(asset_id: int) -> dict[str, object]:
    """Marca um SFX como usado (valida ``media_type == "sfx"``)."""
    context = _resolve_context()
    record = context.repo.get_asset(int(asset_id))
    if record is None:
        raise AssetNotFoundError(f"asset não encontrado: {asset_id}")
    if record.media_type != "sfx":
        raise ValueError(f"asset {asset_id} não é SFX (media_type={record.media_type})")
    return _asset_to_dict(context.repo.mark_used(int(asset_id)))


def ingest_sfx(
    source: str,
    extra_tags: list[str] | None = None,
    auto_approve: bool = False,
) -> dict[str, object]:
    """Ingere SFX de URL, arquivo ou pasta local."""
    context = _resolve_context()
    assert context.sfx_pipeline is not None
    tags = list(extra_tags or [])
    source_text = str(source)
    if source_text.startswith(("http://", "https://")):
        path_stem = Path(urlparse(source_text).path).stem
        inferred = infer_smart_tags(
            media_type="sfx",
            title=path_stem,
            source_url=source_text,
            extra_text=path_stem,
        )
        tags = list(dict.fromkeys([*tags, *inferred]))
        record = context.sfx_pipeline.ingest_url(
            source_text, extra_tags=tags, auto_approve=bool(auto_approve)
        )
        return _asset_to_dict(record)
    source_path = Path(source_text)
    if source_path.is_dir():
        report = context.sfx_pipeline.ingest_folder(
            source_path, extra_tags=tags, auto_approve=bool(auto_approve)
        )
        return _report_to_dict(report)
    if source_path.is_file():
        inferred = infer_smart_tags(
            media_type="sfx",
            title=source_path.stem,
            extra_text=source_path.stem,
        )
        tags = list(dict.fromkeys([*tags, *inferred]))
        record = context.sfx_pipeline.ingest_file(
            source_path, extra_tags=tags, auto_approve=bool(auto_approve)
        )
        return _asset_to_dict(record)
    raise FileNotFoundError(f"fonte SFX não encontrada: {source}")


def export_timeline_fcpxml(
    srt_content: str,
    output_path: str,
    project_name: str = "broll_plan",
    fps: int = 30,
    include_sfx: bool = True,
    min_score: float | None = None,
    include_music: bool = False,
    music_query: str = "",
) -> dict[str, object]:
    """Gera o MatchPlan do SRT e exporta FCPXML com B-rolls + SFX."""
    context = _resolve_context()
    resolved_min_score = (
        context.settings.min_search_score
        if min_score is None
        else float(min_score)
    )
    cues = group_cues_into_windows(parse_srt(srt_content))
    plan = match_cues(
        cues,
        context.search_engine,
        min_score=resolved_min_score,
    )
    if include_sfx:
        attach_sfx_suggestions(plan, context.repo, context.search_engine)
    if include_music:
        attach_music_tracks(
            plan,
            context.repo,
            context.search_engine,
            music_query=music_query,
        )
    destination = export_match_plan_fcpxml(
        plan,
        Path(output_path),
        project_name=project_name,
        fps=int(fps),
    )
    return {
        "output_path": str(destination),
        "project_name": project_name,
        "fps": int(fps),
        "total_cues": int(plan.total_cues),
        "matched_count": int(plan.matched_count),
        "gap_count": int(plan.gap_count),
        "coverage_ratio": float(plan.coverage_ratio),
        "sfx_count": len(plan.sfx_suggestions),
        "sfx_suggestions": len(plan.sfx_suggestions),
        "music_count": len(plan.music_tracks),
    }


def search_music(
    query: str,
    tags: list[str] | None = None,
    prefer_tags: list[str] | None = None,
    min_bpm: float | None = None,
    max_bpm: float | None = None,
    limit: int = 5,
    exclude_ids: list[int] | None = None,
    min_duration_sec: float | None = None,
    max_duration_sec: float | None = None,
    labels: list[str] | None = None,
    include_sublabels: bool = True,
) -> list[dict[str, object]]:
    """Busca músicas de fundo aprovadas (sempre ``media_type='music'``)."""
    context = _resolve_context()
    effective_limit = _effective_query_limit(int(limit), labels)
    hits = context.search_engine.search_music(
        query,
        tags=tags,
        prefer_tags=prefer_tags,
        min_bpm=min_bpm,
        max_bpm=max_bpm,
        limit=effective_limit,
        exclude_ids=exclude_ids,
        min_duration_sec=min_duration_sec,
        max_duration_sec=max_duration_sec,
    )
    return _map_hits(
        list(hits),
        limit=int(limit),
        labels=labels,
        repo_obj=context.repo,
        expected_media_type="music",
        include_sublabels=include_sublabels,
    )


def mark_music_used(asset_id: int) -> dict[str, object]:
    """Marca uma música como usada (valida ``media_type == "music"``)."""
    context = _resolve_context()
    record = context.repo.get_asset(int(asset_id))
    if record is None:
        raise AssetNotFoundError(f"asset não encontrado: {asset_id}")
    if record.media_type != "music":
        raise ValueError(
            f"asset {asset_id} não é música (media_type={record.media_type})"
        )
    return _asset_to_dict(context.repo.mark_used(int(asset_id)))


def ingest_music(
    source: str,
    extra_tags: list[str] | None = None,
    auto_approve: bool = False,
) -> dict[str, object]:
    """Ingere música de URL, arquivo ou pasta local."""
    context = _resolve_context()
    assert context.music_pipeline is not None
    tags = list(extra_tags or [])
    source_text = str(source)
    if source_text.startswith(("http://", "https://")):
        path_stem = Path(urlparse(source_text).path).stem
        inferred = infer_smart_tags(
            media_type="music",
            title=path_stem,
            source_url=source_text,
            extra_text=path_stem,
        )
        tags = list(dict.fromkeys([*tags, *inferred]))
        record = context.music_pipeline.ingest_url(
            source_text, extra_tags=tags, auto_approve=bool(auto_approve)
        )
        return _asset_to_dict(record)
    source_path = Path(source_text)
    if source_path.is_dir():
        report = context.music_pipeline.ingest_folder(
            source_path, extra_tags=tags, auto_approve=bool(auto_approve)
        )
        return _report_to_dict(report)
    if source_path.is_file():
        inferred = infer_smart_tags(
            media_type="music",
            title=source_path.stem,
            extra_text=source_path.stem,
        )
        tags = list(dict.fromkeys([*tags, *inferred]))
        record = context.music_pipeline.ingest_file(
            source_path, extra_tags=tags, auto_approve=bool(auto_approve)
        )
        return _asset_to_dict(record)
    raise FileNotFoundError(f"fonte de música não encontrada: {source}")


def _mcp_image_suffix(source_url: str, content_type: str) -> str:
    suffix = Path(urlparse(source_url).path).suffix.lower()
    if suffix in (".png", ".jpg", ".jpeg", ".webp", ".gif"):
        return suffix
    mime = content_type.split(";", 1)[0].strip().lower()
    return {
        "image/png": ".png",
        "image/jpeg": ".jpg",
        "image/webp": ".webp",
        "image/gif": ".gif",
    }.get(mime, ".png")


def ingest_image(
    source: str,
    extra_tags: list[str] | None = None,
    labels: list[str] | None = None,
    source_url: str | None = None,
    generate_broll: bool = False,
    auto_approve: bool = False,
) -> dict[str, object]:
    """Ingere imagem local ou URL como ``media_type='image'`` (preserva origem)."""
    context = _resolve_context()
    raw_source = str(source).strip()
    if not raw_source:
        raise ValueError("source não pode ser vazio")
    validated_extra = [normalize_tag(tag) for tag in (extra_tags or [])]
    cleaned_labels = _clean_labels(labels)
    temp_dir: Path | None = None
    try:
        is_url = raw_source.startswith(("http://", "https://"))
        if is_url:
            tmp_root = Path(
                context.settings.tmp_dir
                or (Path(context.settings.data_dir) / "tmp")
            )
            tmp_root.mkdir(parents=True, exist_ok=True)
            temp_dir = Path(
                tempfile.mkdtemp(prefix="mcp-image-", dir=str(tmp_root))
            )
            with httpx.Client(
                timeout=30.0, follow_redirects=True
            ) as client:
                response = client.get(raw_source)
                response.raise_for_status()
                content = response.content
            if len(content) > 50 * 1024 * 1024:
                raise ValueError("imagem excede 50 MB")
            suffix = _mcp_image_suffix(
                raw_source, response.headers.get("content-type", "")
            )
            input_path = temp_dir / f"source{suffix}"
            write_bytes_atomic(input_path, content)
            resolved_title = (
                Path(urlparse(raw_source).path).stem or "image"
            )
        else:
            input_path = Path(raw_source)
            if not input_path.exists():
                raise FileNotFoundError(
                    f"imagem não encontrada: {raw_source}"
                )
            resolved_title = input_path.stem or "image"
        try:
            with Image.open(input_path) as probe:
                width = int(probe.size[0])
                height = int(probe.size[1])
        except (UnidentifiedImageError, OSError, ValueError) as exc:
            raise ValueError(
                f"imagem inválida: {raw_source}: {exc}"
            ) from exc
        resolved_source_url = (
            str(source_url).strip() if source_url is not None else ""
        )
        if not resolved_source_url and is_url:
            resolved_source_url = raw_source
        inferred = infer_smart_tags(
            media_type="image",
            title=resolved_title,
            source_url=resolved_source_url or None,
            source_type="image",
            file_path=input_path,
            width=width,
            height=height,
        )
        merged_tags = list(dict.fromkeys([*validated_extra, *inferred]))
        records = context.pipeline.ingest_image_file(
            input_path,
            title=resolved_title,
            extra_tags=merged_tags,
            labels=cleaned_labels,
            source_url=resolved_source_url or None,
            auto_approve=bool(auto_approve),
            generate_broll=bool(generate_broll),
        )
        if not records:
            raise RuntimeError("ingest_image não retornou asset")
        return _asset_to_dict(records[0])
    finally:
        if temp_dir is not None:
            shutil.rmtree(temp_dir, ignore_errors=True)


def generate_broll_from_image(
    image_asset_id: int,
    motion: str = "zoom_in",
    duration_sec: float = 5.0,
    animation_mode: Literal[
        "ken_burns", "3d_orbit", "3d_tilt", "3d_zoom"
    ] = "ken_burns",
    wallpaper: dict[str, object] | WallpaperConfig | None = None,
    alpha: bool = False,
    easing: EasingCurve = "slow_fast_slow",
    extra_tags: list[str] | None = None,
    auto_approve: bool = False,
) -> dict[str, object]:
    """Gera B-roll ``video`` filho de um asset ``image`` sem destruir o original."""
    context = _resolve_context()
    image_record = context.repo.get_asset(int(image_asset_id))
    if image_record is None:
        raise AssetNotFoundError(f"asset não encontrado: {image_asset_id}")
    if image_record.media_type != "image":
        raise ValueError(
            f"asset {image_asset_id} não é imagem "
            f"(media_type={image_record.media_type})"
        )
    if float(duration_sec) <= 0:
        raise ValueError("duration_sec deve ser > 0")
    if animation_mode not in ("ken_burns", "3d_orbit", "3d_tilt", "3d_zoom"):
        raise ValueError(f"animation_mode inválido: {animation_mode!r}")
    resolved_wallpaper: WallpaperConfig | None = None
    if wallpaper is not None:
        if isinstance(wallpaper, WallpaperConfig):
            resolved_wallpaper = wallpaper
        elif isinstance(wallpaper, Mapping):
            resolved_wallpaper = WallpaperConfig.model_validate(dict(wallpaper))
        else:
            raise ValueError("wallpaper deve ser um objeto JSON ou WallpaperConfig")
    validated_extra = [normalize_tag(tag) for tag in (extra_tags or [])]
    inferred = infer_smart_tags(
        media_type="video",
        title=image_record.title,
        source_url=image_record.source_url,
        source_type="image",
        file_path=Path("image_broll.mp4"),
        width=int(image_record.width),
        height=int(image_record.height),
        duration_sec=float(duration_sec),
    )
    merged_tags = list(dict.fromkeys([*validated_extra, *inferred]))
    record = context.pipeline.generate_broll_from_image(
        int(image_asset_id),
        motion=cast(KenBurnsMotion, motion),
        duration_sec=float(duration_sec),
        encoder=context.settings.video_encoder,
        animation_mode=animation_mode,
        wallpaper=resolved_wallpaper,
        alpha=bool(alpha),
        easing=easing,
        extra_tags=merged_tags,
        auto_approve=bool(auto_approve),
    )
    return _asset_to_dict(record)


def extract_images_from_video(
    video_asset_id: int,
    count: int = 4,
    timestamps: list[float] | None = None,
    extra_tags: list[str] | None = None,
    labels: list[str] | None = None,
    auto_approve: bool = False,
) -> list[dict[str, object]]:
    """Extrai frames de um asset ``video`` como novos assets ``image``."""
    context = _resolve_context()
    video_id = int(video_asset_id)
    video_record = context.repo.get_asset(video_id)
    if video_record is None:
        raise AssetNotFoundError(f"asset não encontrado: {video_id}")
    if video_record.media_type != "video":
        raise ValueError(
            f"asset {video_id} não é vídeo "
            f"(media_type={video_record.media_type})"
        )
    validated_extra = [normalize_tag(tag) for tag in (extra_tags or [])]
    cleaned_labels = _clean_labels(labels)
    parsed_timestamps = (
        [float(value) for value in timestamps]
        if timestamps is not None
        else None
    )
    records = context.pipeline.extract_images_from_video(
        video_id,
        count=int(count),
        timestamps=parsed_timestamps,
        extra_tags=validated_extra,
        labels=cleaned_labels,
        auto_approve=bool(auto_approve),
    )
    return [_asset_to_dict(record) for record in records]


def list_labels() -> list[dict[str, object]]:
    """Lista Labels (pastas) cadastradas com contagem de assets."""
    context = _resolve_context()
    return [
        label.model_dump(mode="json")
        for label in context.repo.list_labels()
    ]


def list_related_tags(
    media_type: MediaType,
    current_tags: list[str] | None = None,
    limit: int = 24,
) -> list[dict[str, object]]:
    """Lista tags correlatas na mesma classe de asset (nunca mistura classes)."""
    if str(media_type) not in ("video", "image", "sfx", "music"):
        raise ValueError(f"classe de mídia inválida: {media_type!r}")
    context = _resolve_context()
    return context.repo.list_related_tags(
        media_type,
        current_tags=tuple(current_tags or ()),
        limit=int(limit),
    )


def create_label(
    name: str,
    parent_slug: str | None = None,
    color: str = "#4f8cff",
    description: str = "",
) -> dict[str, object]:
    """Cria uma Label (ou Sublabel hierárquica) e retorna seus metadados."""
    context = _resolve_context()
    label = context.repo.create_label(
        str(name),
        color=str(color),
        description=str(description),
        parent_slug=parent_slug,
    )
    return label.model_dump(mode="json")


def assign_labels(asset_id: int, labels: list[str]) -> dict[str, object]:
    """Atribui Labels (pastas) ao asset informado."""
    context = _resolve_context()
    record = context.repo.set_asset_labels(
        int(asset_id), _clean_labels(labels)
    )
    return _asset_to_dict(record)


def copy_tags_between_assets(
    source_asset_id: int,
    target_asset_ids: list[int],
    mode: Literal["merge", "replace"] = "merge",
    include_labels: bool = False,
) -> dict[str, object]:
    """Propaga tags (e opcionalmente labels) preservando metadados dos alvos."""
    context = _resolve_context()
    source_id = int(source_asset_id)
    if context.repo.get_asset(source_id) is None:
        raise AssetNotFoundError(f"asset não encontrado: {source_id}")
    cleaned_targets = [int(item) for item in target_asset_ids]
    if not cleaned_targets:
        raise ValueError("target_asset_ids não pode ser vazio")
    updated = context.repo.copy_tags_between_assets(
        source_id,
        cleaned_targets,
        mode=mode,
        include_labels=bool(include_labels),
    )
    return {
        "updated": [_asset_to_dict(record) for record in updated],
        "mode": mode,
    }


def list_recipes() -> list[dict[str, object]]:
    """Lista receitas built-in e customizadas."""
    context = _resolve_context()
    return [
        recipe.model_dump(mode="json")
        for recipe in list_all_recipes(context.repo.list_custom_recipes())
    ]


def list_html_templates() -> list[dict[str, object]]:
    """Lista templates HTML gerenciados persistidos no banco."""
    context = _resolve_context()
    return [
        record.model_dump(mode="json")
        for record in context.repo.list_html_templates()
    ]


def _builtin_html_template_records() -> list[HtmlTemplateRecord]:
    templates_dir = (
        Path(__file__).resolve().parent / "render" / "templates"
    )
    card_by_file = {
        info.template_name: info for info in CARD_REGISTRY.values()
    }
    created_at = datetime(2026, 1, 1, tzinfo=UTC)
    records: list[HtmlTemplateRecord] = []
    for index, path in enumerate(
        sorted(templates_dir.glob("*.html"), key=lambda item: item.name),
        start=1,
    ):
        info = card_by_file.get(path.name)
        if info is not None:
            slug = str(info.kind)
            name = info.label
            description = info.description
            tags = [info.default_tag]
            sample_data = dict(info.example)
        elif path.name == "site_3d.html":
            slug = "site_3d"
            name = "Site 3D"
            description = "Página web em perspectiva 3D com scroll suave."
            tags = ["tipo:template"]
            sample_data = {}
        else:
            slug = path.stem
            name = path.stem.replace("_", " ").title()
            description = "Template HTML built-in."
            tags = ["tipo:template"]
            sample_data = {}
        records.append(
            HtmlTemplateRecord(
                id=-index,
                slug=slug,
                name=name,
                description=description,
                file_path=path,
                sample_data=sample_data,
                default_duration_sec=5.0,
                tags=tags,
                labels=[],
                created_at=created_at,
                updated_at=created_at,
            )
        )
    return records


def list_available_templates() -> dict[str, object]:
    """Lista cards e templates HTML disponíveis com campos resumidos."""
    context = _resolve_context()
    cards: list[dict[str, object]] = []
    for kind, info in CARD_REGISTRY.items():
        schema = get_card_schema(kind)
        schema_fields = cast(list[dict[str, object]], schema["fields"])
        cards.append(
            {
                "id": kind,
                "kind": kind,
                "slug": kind,
                "label": info.label,
                "name": info.label,
                "description": info.description,
                "default_tag": info.default_tag,
                "fields": [
                    str(field["name"]) for field in schema_fields
                ],
                "supports": schema["supports"],
            }
        )
    html_templates: list[dict[str, object]] = []
    seen_slugs: set[str] = set()
    records = [
        *_builtin_html_template_records(),
        *context.repo.list_html_templates(),
    ]
    for record in records:
        if record.slug in seen_slugs:
            continue
        seen_slugs.add(record.slug)
        schema = inspect_html_template_schema(record)
        schema_fields = cast(list[dict[str, object]], schema["fields"])
        html_templates.append(
            {
                "id": record.slug,
                "slug": record.slug,
                "label": record.name,
                "name": record.name,
                "description": record.description,
                "fields": [
                    str(field["name"]) for field in schema_fields
                ],
                "supports": schema["supports"],
            }
        )
    return {"cards": cards, "html_templates": html_templates}


def inspect_template_schema(
    slug_or_kind: str,
) -> dict[str, object]:
    """Retorna o schema completo de um card ou template HTML."""
    context = _resolve_context()
    clean = str(slug_or_kind or "").strip()
    if not clean:
        raise LookupError("slug_or_kind não pode ser vazio")
    try:
        return inspect_any_template_schema(clean, repo=context.repo)
    except ValueError as exc:
        message = str(exc).casefold()
        if "não encontrado" in message or "desconhecido" in message:
            raise LookupError(str(exc)) from exc
        raise


def _managed_template_payload_alpha(
    payload: Mapping[str, object] | None,
    sample_data: Mapping[str, object],
) -> bool:
    if payload is not None:
        if bool(payload.get("alpha")):
            return True
        style_value: object = payload.get("style")
    else:
        if bool(sample_data.get("alpha")):
            return True
        style_value = sample_data.get("style")
    if isinstance(style_value, Mapping):
        if bool(style_value.get("alpha")):
            return True
        wallpaper = style_value.get("wallpaper")
        if (
            isinstance(wallpaper, Mapping)
            and str(wallpaper.get("mode", "")) == "transparent"
        ):
            return True
    return False


def render_html_template_broll(
    slug: str,
    payload: dict[str, object] | None = None,
    source_url: str = "",
    duration_sec: float = 5.0,
    extra_tags: list[str] | None = None,
    labels: list[str] | None = None,
    auto_approve: bool = False,
) -> dict[str, object]:
    """Renderiza um template HTML gerenciado como B-roll animado."""
    context = _resolve_context()
    if float(duration_sec) <= 0:
        raise ValueError("duration_sec deve ser > 0")
    template_record = context.repo.get_html_template(str(slug))
    if template_record is None:
        raise ValueError(f"template não encontrado: {slug!r}")
    validated_extra = [normalize_tag(tag) for tag in (extra_tags or [])]
    cleaned_labels = _clean_labels(labels)
    alpha_effective = _managed_template_payload_alpha(
        payload, template_record.sample_data
    )
    tmp_root = Path(
        context.settings.tmp_dir
        or (Path(context.settings.data_dir) / "tmp")
    )
    tmp_root.mkdir(parents=True, exist_ok=True)
    work_dir = Path(
        tempfile.mkdtemp(prefix="mcp-template-", dir=str(tmp_root))
    )
    try:
        suffix = (
            f".{context.settings.default_alpha_format}"
            if alpha_effective
            else ".mp4"
        )
        temp_output = (
            work_dir / f"template-{template_record.slug}{suffix}"
        )
        render_managed_template(
            template_record,
            temp_output,
            payload=dict(payload) if payload is not None else None,
            options=RenderOptions(
                duration_sec=float(duration_sec),
                fps=30,
                alpha=alpha_effective,
                alpha_format=context.settings.default_alpha_format,
                encoder=context.settings.video_encoder,
            ),
            wallpapers_dir=_mcp_wallpapers_dir(context),
        )
        cleaned_source_url = str(source_url or "").strip()
        uso_tag = "uso:alpha" if alpha_effective else "uso:fullscreen"
        inferred = infer_smart_tags(
            media_type="video",
            title=template_record.name,
            source_url=cleaned_source_url or None,
            source_type="template",
            file_path=temp_output,
            width=1920,
            height=1080,
            has_alpha=alpha_effective,
            duration_sec=float(duration_sec),
        )
        tags = list(
            dict.fromkeys(
                [
                    *template_record.tags,
                    uso_tag,
                    *validated_extra,
                    *inferred,
                ]
            )
        )
        record = context.pipeline._register_file(
            temp_file=temp_output,
            stem_hint=f"template_{template_record.slug}",
            source_url=cleaned_source_url or None,
            source_type="template",
            title=template_record.name,
            tags=tags,
            labels=cleaned_labels,
        )
        if auto_approve and record.status != "approved":
            record = context.repo.set_status(record.id, "approved")
        return _asset_to_dict(record)
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)


def get_library_stats() -> dict[str, object]:
    """Retorna estatísticas da biblioteca (totais, tipos, status e tops)."""
    context = _resolve_context()
    return context.repo.get_stats().model_dump(mode="json")


def search_broll_batch(
    queries: list[dict[str, object] | str],
    exclude_ids: list[int] | None = None,
    deduplicate_across_batch: bool = True,
    default_orientation: Literal["landscape", "portrait", "any"] = "any",
    default_limit: int = 2,
    min_score: float | None = None,
) -> dict[str, object]:
    """Busca em lote com exclusão mútua entre slots (zero repetição se deduplicar)."""
    context = _resolve_context()
    converted: list[BatchSearchQuery] = []
    for raw_item in list(queries):
        if isinstance(raw_item, str):
            converted.append(
                BatchSearchQuery(
                    query=raw_item,
                    orientation=default_orientation,
                    limit=int(default_limit),
                    min_score=min_score,
                )
            )
        elif isinstance(raw_item, dict):
            data = dict(raw_item)
            if "orientation" not in data:
                data["orientation"] = default_orientation
            if "limit" not in data:
                data["limit"] = int(default_limit)
            if min_score is not None and "min_score" not in data:
                data["min_score"] = float(min_score)
            converted.append(BatchSearchQuery.model_validate(data))
        else:
            raise ValueError(
                f"query inválida no lote (esperado str ou dict): {raw_item!r}"
            )
    response = context.search_engine.search_batch(
        converted,
        exclude_ids=list(exclude_ids or []),
        deduplicate_across_batch=bool(deduplicate_across_batch),
        default_min_score=(
            float(min_score)
            if min_score is not None
            else float(context.settings.min_search_score)
        ),
    )
    results: list[dict[str, object]] = []
    for item in response.results:
        mapped_hits: list[dict[str, object]] = []
        for hit in item.hits:
            mapped = _hit_to_dict(hit)
            if mapped is not None:
                mapped_hits.append(mapped)
        results.append(
            {
                "query": item.query,
                "media_type": item.media_type,
                "hits": mapped_hits,
                "count": len(mapped_hits),
            }
        )
    return {
        "results": results,
        "query_count": int(response.query_count),
        "claimed_ids": list(response.claimed_ids),
    }


def health_check() -> dict[str, object]:
    """Saúde do ambiente: doctor + versão + estatísticas da biblioteca."""
    context = _resolve_context()
    report = run_doctor(context.settings)
    return {
        "ok": bool(report.ok),
        "version": __version__,
        "checks": report.model_dump(mode="json")["checks"],
        "stats": context.repo.get_stats().model_dump(mode="json"),
    }


def mark_broll_used(asset_id: int) -> dict[str, object]:
    """Marca um B-roll como usado agora (anti-repetição)."""
    context = _resolve_context()
    record = context.repo.mark_used(int(asset_id))
    return _asset_to_dict(record)


def ingest_urls(
    urls: list[str],
    extra_tags: list[str] | None = None,
    alpha: bool = False,
    site_config: dict[str, object] | None = None,
    slice_long_videos: bool = False,
    clips_per_video: int = 5,
    recipe: str | None = None,
    url_recipes: dict[str, str] | None = None,
    labels: list[str] | None = None,
    style_variants: list[str] | None = None,
    randomize_styles: bool = False,
) -> dict[str, object]:
    """Ingere URLs (X, YouTube/Facebook, sites) para o inbox via pipeline."""
    context = _resolve_context()
    resolved_site_config = (
        SiteRenderConfig.model_validate(site_config)
        if site_config is not None
        else None
    )
    cleaned_labels = _clean_labels(labels)
    custom_recipes = context.repo.list_custom_recipes()
    cleaned_variants: list[str] = []
    for raw_variant in style_variants or []:
        slug = str(raw_variant or "").strip()
        if not slug or slug in cleaned_variants:
            continue
        resolve_recipe(slug, custom_recipes)
        cleaned_variants.append(slug)
    style_requested = bool(cleaned_variants) or bool(randomize_styles)

    def _style_kwargs_for(fn: object) -> dict[str, object]:
        if not style_requested:
            return {}
        extra: dict[str, object] = {}
        if _accepts_keyword(fn, "style_variants"):
            extra["style_variants"] = list(cleaned_variants)
        if _accepts_keyword(fn, "randomize_styles"):
            extra["randomize_styles"] = bool(randomize_styles)
        return extra

    if url_recipes:
        ingest_one = getattr(context.pipeline, "ingest_url", None)
        if callable(ingest_one):
            report = BatchIngestReport()
            for raw_url in list(urls):
                url = str(raw_url)
                effective_recipe = url_recipes.get(url) or recipe
                call_kwargs: dict[str, object] = {
                    "extra_tags": list(extra_tags or []),
                    "alpha": bool(alpha),
                    "site_config": resolved_site_config,
                    "slice_long_videos": bool(slice_long_videos),
                    "clips_per_video": int(clips_per_video),
                    "labels": cleaned_labels,
                    "recipe": effective_recipe,
                }
                call_kwargs.update(_style_kwargs_for(ingest_one))
                try:
                    records = cast(
                        list[Any],
                        ingest_one(url, **call_kwargs),
                    )
                    report.created.extend(records)
                except Exception as exc:
                    report.errors.append(
                        (url, type(exc).__name__, str(exc))
                    )
            return _report_to_dict(report)
        batch_fn = cast(Any, context.pipeline.ingest_urls_batch)
        batch_kwargs: dict[str, object] = {
            "extra_tags": list(extra_tags or []),
            "alpha": bool(alpha),
            "site_config": resolved_site_config,
            "slice_long_videos": bool(slice_long_videos),
            "clips_per_video": int(clips_per_video),
            "labels": cleaned_labels,
            "recipe": recipe,
            "url_recipes": url_recipes,
        }
        batch_kwargs.update(_style_kwargs_for(batch_fn))
        report = batch_fn(list(urls), **batch_kwargs)
        return _report_to_dict(report)
    batch_fn = cast(Any, context.pipeline.ingest_urls_batch)
    batch_kwargs = {
        "extra_tags": list(extra_tags or []),
        "alpha": bool(alpha),
        "site_config": resolved_site_config,
        "slice_long_videos": bool(slice_long_videos),
        "clips_per_video": int(clips_per_video),
        "labels": cleaned_labels,
        "recipe": recipe,
    }
    style_kwargs = _style_kwargs_for(batch_fn)
    if style_requested and not style_kwargs:
        base_config = resolved_site_config or SiteRenderConfig()
        ingest_one = getattr(context.pipeline, "ingest_url", None)
        if randomize_styles or not cleaned_variants:
            if not callable(ingest_one):
                raise ValueError(
                    "pipeline não suporta randomize_styles por URL"
                )
            combined = BatchIngestReport()
            targets: list[tuple[str | None, int, str]]
            if cleaned_variants:
                targets = [
                    (variant_slug, variant_index, str(raw_url))
                    for variant_index, variant_slug in enumerate(
                        cleaned_variants
                    )
                    for raw_url in urls
                ]
            else:
                targets = [
                    (recipe, 0, str(raw_url)) for raw_url in urls
                ]
            for variant_slug, variant_index, url in targets:
                effective_config = base_config
                if randomize_styles:
                    seed_text = (
                        f"{url}|{variant_slug}|{variant_index}"
                        if cleaned_variants
                        else url
                    )
                    seed = int.from_bytes(
                        hashlib.sha256(
                            seed_text.encode("utf-8")
                        ).digest()[:8],
                        "big",
                    )
                    effective_config = randomize_site_config(
                        base_config, seed=seed
                    )
                try:
                    records = cast(
                        list[Any],
                        ingest_one(
                            url,
                            extra_tags=list(extra_tags or []),
                            alpha=bool(alpha),
                            site_config=effective_config,
                            slice_long_videos=bool(slice_long_videos),
                            clips_per_video=int(clips_per_video),
                            labels=cleaned_labels,
                            recipe=variant_slug,
                        ),
                    )
                    combined.created.extend(records)
                except Exception as exc:
                    combined.errors.append(
                        (url, type(exc).__name__, str(exc))
                    )
            return _report_to_dict(combined)
        combined = BatchIngestReport()
        for variant_slug in cleaned_variants:
            try:
                part = context.pipeline.ingest_urls_batch(
                    list(urls),
                    extra_tags=list(extra_tags or []),
                    alpha=bool(alpha),
                    site_config=base_config,
                    slice_long_videos=bool(slice_long_videos),
                    clips_per_video=int(clips_per_video),
                    labels=cleaned_labels,
                    recipe=variant_slug,
                )
                combined.created.extend(part.created)
                combined.errors.extend(part.errors)
            except Exception as exc:
                combined.errors.extend(
                    (str(url), type(exc).__name__, str(exc))
                    for url in urls
                )
        return _report_to_dict(combined)
    batch_kwargs.update(style_kwargs)
    run_batch = cast(Any, context.pipeline.ingest_urls_batch)
    report = run_batch(list(urls), **batch_kwargs)
    return _report_to_dict(report)


def group_urls(
    urls: list[str],
    site_config: dict[str, object] | None = None,
) -> dict[str, object]:
    """Agrupa URLs por tipo e prevê criação/reúso/dedupe (sem baixar nada)."""
    context = _resolve_context()
    resolved_site_config = (
        SiteRenderConfig.model_validate(site_config)
        if isinstance(site_config, dict)
        else None
    )
    plan = group_urls_for_ingest(
        list(urls), repo=context.repo, site_config=resolved_site_config
    )
    return plan.model_dump(mode="json")


def cancel_job(job_id: str) -> dict[str, object] | None:
    """Cancela um job (queued imediato; running cooperativo). None se inexistente."""
    context = _resolve_context()
    manager = context.job_manager
    if manager is None:
        raise RuntimeError("job_manager não configurado no contexto MCP")
    record = manager.cancel_job(str(job_id))
    return record.model_dump(mode="json") if record is not None else None


def export_debug_logs(
    output_path: str,
    fmt: Literal["zip", "jsonl", "txt"] = "zip",
    job_id: str | None = None,
    level: str | None = None,
) -> dict[str, object]:
    """Exporta logs de debug (segredos redigidos) para ``output_path`` atomicamente."""
    normalized_fmt = str(fmt).strip().lower()
    if normalized_fmt not in ("zip", "jsonl", "txt"):
        raise ValueError(f"formato não suportado: {fmt!r} (use zip, jsonl ou txt)")
    normalized_level: LogLevel | None = None
    if level is not None and str(level).strip():
        candidate = str(level).strip().upper()
        if candidate not in ("DEBUG", "INFO", "WARNING", "ERROR"):
            raise ValueError(f"level inválido: {level!r}")
        normalized_level = cast(LogLevel, candidate)
    context = _resolve_context()
    store = get_log_store() or configure_log_store(context.settings)
    entry_count = len(
        store.query(level=normalized_level, job_id=job_id, limit=1_000_000)
    )
    extra_files: dict[str, bytes] = {}
    if normalized_fmt == "zip":
        extra_files["stats.json"] = json.dumps(
            context.repo.get_stats().model_dump(mode="json"), ensure_ascii=False
        ).encode("utf-8")
        extra_files["doctor.json"] = json.dumps(
            run_doctor(context.settings).model_dump(mode="json"),
            ensure_ascii=False,
        ).encode("utf-8")
    payload, _media_type, _filename = store.export_bytes(
        cast(ExportFormat, normalized_fmt),
        job_id=job_id,
        level=normalized_level,
        extra_files=extra_files,
    )
    destination = Path(output_path)
    write_bytes_atomic(destination, payload)
    return {
        "output_path": str(destination),
        "format": normalized_fmt,
        "size_bytes": int(len(payload)),
        "entry_count": int(entry_count),
    }


def list_entities() -> list[str]:
    """Lista as entidades (tags ``ent:``) presentes no banco, ordenadas."""
    context = _resolve_context()
    resolved_repo: Any = context.repo
    all_tags: list[str] = []
    list_all = getattr(resolved_repo, "list_all_tags", None)
    if callable(list_all):
        all_tags = [str(tag) for tag in list_all()]
    else:
        seen: set[str] = set()
        for asset in resolved_repo.list_assets(limit=10000):
            for tag in list(getattr(asset, "tags", []) or []):
                seen.add(str(tag))
        all_tags = sorted(seen)
    entities = [tag for tag in all_tags if tag.startswith("ent:")]
    return sorted(entities)


def _resolve_card_preset(name: str, repo: AssetRepository) -> CardStyleConfig:
    if name in CARD_STYLE_PRESETS:
        return CARD_STYLE_PRESETS[name]
    for record in repo.list_card_presets():
        if record.name == name:
            return record.style
    raise ValueError(f"style_preset desconhecido: {name!r}")


def _mcp_card_payload(
    payload: dict[str, object],
    style_preset: str | None,
    repo: AssetRepository,
) -> dict[str, object]:
    merged = dict(payload)
    if style_preset is not None and merged.get("style") is None:
        merged["style"] = _resolve_card_preset(
            style_preset, repo
        ).model_dump(mode="json")
    return merged


def _mcp_card_title(payload: dict[str, object], kind: str) -> str:
    for key in ("title", "label", "headline", "quote", "text", "author_name"):
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()[:80]
    return f"card-{kind}"


def list_card_types_and_effects() -> dict[str, object]:
    """Catálogo completo: 13 cards, presets (built-in + custom) e efeitos."""
    context = _resolve_context()
    custom = {
        record.name: record.style
        for record in context.repo.list_card_presets()
    }
    return get_card_catalog(custom)


def _mcp_wallpapers_dir(context: _Context) -> Path:
    directory = Path(
        context.settings.wallpapers_dir
        or (context.settings.data_dir / "wallpapers")
    )
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def preview_card_broll(
    kind: CardKind,
    payload: dict[str, object],
    output_path: str,
    sample_t: float = 0.5,
    style_preset: str | None = None,
    aspect_preset: AspectPreset = "landscape_16_9",
    alpha: bool | None = None,
) -> dict[str, object]:
    """Gera um PNG de preview de card em ``sample_t``."""
    context = _resolve_context()
    merged = _mcp_card_payload(payload, style_preset, context.repo)
    result = preview_card_png_unified(
        kind,
        merged,
        Path(output_path),
        sample_t=float(sample_t),
        aspect_preset=aspect_preset,
        alpha=alpha,
        wallpapers_dir=_mcp_wallpapers_dir(context),
    )
    return {
        "output_path": str(result),
        "kind": kind,
        "aspect_preset": aspect_preset,
    }


def _card_alpha_effective(kind: CardKind, merged: Mapping[str, object]) -> bool:
    alpha_effective = bool(merged.get("alpha"))
    info = CARD_REGISTRY.get(kind)
    if info is not None:
        try:
            validated = info.payload_model.model_validate(merged)
        except Exception:
            validated = None
        if validated is not None:
            alpha_effective = alpha_effective or bool(
                getattr(validated, "alpha", False)
            )
            style = getattr(validated, "style", None)
            if isinstance(style, CardStyleConfig):
                alpha_effective = alpha_effective or bool(style.alpha)
                if (
                    style.wallpaper is not None
                    and style.wallpaper.mode == "transparent"
                ):
                    alpha_effective = True
    style_raw = merged.get("style")
    if isinstance(style_raw, dict):
        alpha_effective = alpha_effective or bool(style_raw.get("alpha"))
        wallpaper_raw = style_raw.get("wallpaper")
        if (
            isinstance(wallpaper_raw, dict)
            and wallpaper_raw.get("mode") == "transparent"
        ):
            alpha_effective = True
    return alpha_effective


def _render_card_asset_record(
    context: _Context,
    kind: CardKind,
    payload: dict[str, object],
    *,
    extra_tags: Sequence[str],
    labels: Sequence[str] = (),
    duration_sec: float = 5.0,
    fps: int = 30,
    aspect_preset: AspectPreset = "landscape_16_9",
    auto_approve: bool = False,
) -> AssetRecord:
    info = CARD_REGISTRY.get(kind)
    if info is None:
        raise ValueError(f"kind de card desconhecido: {kind!r}")
    if float(duration_sec) <= 0:
        raise ValueError("duration_sec deve ser > 0")
    if int(fps) not in (24, 25, 30, 50, 60):
        raise ValueError("fps deve ser um de (24, 25, 30, 50, 60)")
    validated_tags = [normalize_tag(tag) for tag in extra_tags]
    alpha_effective = _card_alpha_effective(kind, payload)
    tmp_root = context.settings.tmp_dir or (context.settings.data_dir / "tmp")
    tmp_root.mkdir(parents=True, exist_ok=True)
    work_dir = Path(tempfile.mkdtemp(prefix="mcp-card-", dir=str(tmp_root)))
    try:
        suffix = (
            f".{context.settings.default_alpha_format}"
            if alpha_effective
            else ".mp4"
        )
        temp_output = work_dir / f"card-{kind}{suffix}"
        render_card(
            kind,
            payload,
            temp_output,
            RenderOptions(
                duration_sec=float(duration_sec),
                fps=int(fps),
                alpha=alpha_effective,
                alpha_format=context.settings.default_alpha_format,
                encoder=context.settings.video_encoder,
            ),
            aspect_preset=aspect_preset,
            wallpapers_dir=_mcp_wallpapers_dir(context),
        )
        uso_tag = "uso:alpha" if alpha_effective else "uso:fullscreen"
        tags = list(dict.fromkeys([info.default_tag, uso_tag, *validated_tags]))
        record = context.pipeline._register_file(
            temp_file=temp_output,
            stem_hint=f"card-{kind}",
            source_url=None,
            source_type=kind,
            title=_mcp_card_title(payload, kind),
            tags=tags,
            labels=list(labels),
        )
        if auto_approve and record.status != "approved":
            record = context.repo.set_status(record.id, "approved")
        return record
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)


def generate_card_broll(
    kind: CardKind,
    payload: dict[str, object],
    extra_tags: list[str] | None = None,
    duration_sec: float = 5.0,
    fps: int = 30,
    style_preset: str | None = None,
    aspect_preset: AspectPreset = "landscape_16_9",
    auto_approve: bool = False,
) -> dict[str, object]:
    """Renderiza um card, registra no banco e retorna o asset."""
    context = _resolve_context()
    merged = _mcp_card_payload(payload, style_preset, context.repo)
    record = _render_card_asset_record(
        context,
        kind,
        merged,
        extra_tags=extra_tags or [],
        duration_sec=float(duration_sec),
        fps=int(fps),
        aspect_preset=aspect_preset,
        auto_approve=auto_approve,
    )
    return _asset_to_dict(record)


def generate_card_variants(
    kind: CardKind,
    payload: dict[str, object],
    count: int = 3,
    style_presets: list[str] | None = None,
    randomize: bool = True,
    duration_sec: float = 5.0,
    fps: int = 30,
    aspect_preset: AspectPreset = "landscape_16_9",
    extra_tags: list[str] | None = None,
    labels: list[str] | None = None,
    auto_approve: bool = False,
) -> list[dict[str, object]]:
    """Gera múltiplas variações de estilo de um card e retorna os assets."""
    context = _resolve_context()
    if kind not in CARD_REGISTRY:
        raise ValueError(f"kind de card desconhecido: {kind!r}")
    total = int(count)
    if not (1 <= total <= 6):
        raise ValueError("count deve estar entre 1 e 6")
    if float(duration_sec) <= 0:
        raise ValueError("duration_sec deve ser > 0")
    if int(fps) not in (24, 25, 30, 50, 60):
        raise ValueError("fps deve ser um de (24, 25, 30, 50, 60)")
    resolved_presets = [
        _resolve_card_preset(name, context.repo) for name in (style_presets or [])
    ]
    validated_tags = [normalize_tag(tag) for tag in (extra_tags or [])]
    cleaned_labels = _clean_labels(labels)
    used_styles: set[str] = set()
    records: list[AssetRecord] = []
    for index in range(total):
        style: CardStyleConfig | None = None
        if index < len(resolved_presets):
            style = resolved_presets[index]
        elif randomize:
            offset = 0
            while True:
                candidate = randomize_card_style(seed=index + offset)
                candidate_key = candidate.model_dump_json()
                if candidate_key not in used_styles or offset >= 64:
                    style = candidate
                    break
                offset += 1
        elif resolved_presets:
            style = resolved_presets[index % len(resolved_presets)]
        merged = dict(payload)
        if style is not None:
            used_styles.add(style.model_dump_json())
            merged["style"] = style.model_dump(mode="json")
        record = _render_card_asset_record(
            context,
            kind,
            merged,
            extra_tags=validated_tags,
            labels=cleaned_labels,
            duration_sec=float(duration_sec),
            fps=int(fps),
            aspect_preset=aspect_preset,
            auto_approve=auto_approve,
        )
        records.append(record)
    return [_asset_to_dict(record) for record in records]


def apply_wallpaper_to_broll(
    asset_id: int,
    wallpaper: dict[str, object],
    extra_tags: list[str] | None = None,
    auto_approve: bool = False,
) -> dict[str, object]:
    """Compõe novo MP4 opaco sobre wallpaper mantendo o master alpha."""
    context = _resolve_context()
    record = context.repo.get_asset(int(asset_id))
    if record is None:
        raise AssetNotFoundError(f"asset não encontrado: {asset_id}")
    if record.media_type != "video":
        raise ValueError("apply_wallpaper_to_broll exige um asset de vídeo")
    if not record.has_alpha:
        raise ValueError(
            "asset sem transparência (has_alpha=False); "
            "use um master alpha (.mov/.webm)"
        )
    config = WallpaperConfig.model_validate(wallpaper)
    if config.mode == "transparent":
        raise ValueError("wallpaper transparente não gera versão opaca MP4")
    validated_tags = [normalize_tag(tag) for tag in (extra_tags or [])]
    source_path = Path(record.file_path)
    if not source_path.exists():
        raise FileNotFoundError(f"arquivo de mídia ausente: {source_path}")
    tmp_root = context.settings.tmp_dir or (context.settings.data_dir / "tmp")
    tmp_root.mkdir(parents=True, exist_ok=True)
    work_dir = Path(
        tempfile.mkdtemp(prefix="mcp-wallpaper-", dir=str(tmp_root))
    )
    try:
        wallpaper_png = work_dir / "wallpaper.png"
        render_wallpaper_png(
            config,
            wallpaper_png,
            width=max(1, int(record.width)),
            height=max(1, int(record.height)),
            wallpapers_dir=_mcp_wallpapers_dir(context),
        )
        composed_path = work_dir / f"wallpaper-{record.id}.mp4"
        compose_video_over_wallpaper(
            source_path,
            wallpaper_png,
            composed_path,
            encoder=context.settings.video_encoder,
        )
        base_tags = [tag for tag in record.tags if tag != "uso:alpha"]
        tags = list(
            dict.fromkeys([*base_tags, "uso:fullscreen", *validated_tags])
        )
        new_record = context.pipeline._register_file(
            temp_file=composed_path,
            stem_hint=f"wallpaper_{record.id}",
            source_url=None,
            source_type=record.source_type,
            title=record.title or "wallpaper",
            tags=tags,
        )
        if auto_approve and new_record.status != "approved":
            new_record = context.repo.set_status(new_record.id, "approved")
        return _asset_to_dict(new_record)
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)


def extract_news_brief_metadata(url: str) -> dict[str, object]:
    """Extrai metadados base da notícia (OG/JSON-LD) sem baixar a matéria."""
    metadata = extract_news_metadata_from_url(url)
    return metadata.model_dump(mode="json")


# Registro MCP: apenas as versões com tool_guard entram no FastMCP; as funções
# puras acima (importadas pelos testes) seguem lançando exceções de domínio.
for _tool_fn in (
    search_broll,
    search_videos,
    search_broll_batch,
    match_script_brolls,
    suggest_assets_for_script,
    search_sfx,
    search_images,
    search_all_resources,
    mark_sfx_used,
    ingest_sfx,
    export_timeline_fcpxml,
    generate_card_broll,
    generate_card_variants,
    apply_wallpaper_to_broll,
    extract_news_brief_metadata,
    search_music,
    mark_music_used,
    ingest_music,
    ingest_image,
    generate_broll_from_image,
    extract_images_from_video,
    list_labels,
    list_related_tags,
    create_label,
    assign_labels,
    copy_tags_between_assets,
    list_recipes,
    list_html_templates,
    list_available_templates,
    inspect_template_schema,
    render_html_template_broll,
    get_library_stats,
    health_check,
    mark_broll_used,
    ingest_urls,
    list_card_types_and_effects,
    list_entities,
    group_urls,
    cancel_job,
    export_debug_logs,
    preview_card_broll,
):
    mcp.tool()(tool_guard(_tool_fn))
del _tool_fn


def run_mcp_server(settings: Settings | None = None) -> None:
    """Inicia o servidor MCP em stdio."""
    configure_mcp(settings=settings)
    mcp.run(transport="stdio")


# Compatibilidade: alguns chamadores usam o nome ``settings`` para a função.
run_server = run_mcp_server

__all__ = [
    "apply_wallpaper_to_broll",
    "assign_labels",
    "call_guarded",
    "cancel_job",
    "configure_mcp",
    "copy_tags_between_assets",
    "create_label",
    "export_debug_logs",
    "export_timeline_fcpxml",
    "extract_images_from_video",
    "extract_news_brief_metadata",
    "generate_broll_from_image",
    "generate_card_broll",
    "generate_card_variants",
    "get_library_stats",
    "group_urls",
    "health_check",
    "ingest_image",
    "ingest_music",
    "ingest_sfx",
    "ingest_urls",
    "inspect_template_schema",
    "job_manager",
    "list_available_templates",
    "list_card_types_and_effects",
    "list_entities",
    "list_html_templates",
    "list_labels",
    "list_recipes",
    "list_related_tags",
    "mark_broll_used",
    "mark_music_used",
    "mark_sfx_used",
    "music_pipeline",
    "match_script_brolls",
    "mcp",
    "preview_card_broll",
    "render_html_template_broll",
    "repo",
    "run_mcp_server",
    "search_all_resources",
    "search_broll",
    "search_broll_batch",
    "search_engine",
    "search_images",
    "search_music",
    "search_sfx",
    "search_videos",
    "settings",
    "sfx_pipeline",
    "suggest_assets_for_script",
    "tool_guard",
]
