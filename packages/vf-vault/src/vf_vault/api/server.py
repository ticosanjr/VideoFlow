"""API local FastAPI: assets, busca, ingestão, mídia e UI de aprovação."""

from __future__ import annotations

import asyncio
import contextlib
import hmac
import inspect
import json
import mimetypes
import shutil
import tempfile
import threading
from collections.abc import AsyncIterator, Callable, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any, Literal, cast
from urllib.parse import parse_qs

import httpx
from fastapi import FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from vf_vault import __version__
from vf_vault import render_bridge as _render_bridge
from vf_vault.config import Settings
from vf_vault.db import (
    AssetNotFoundError,
    AssetRecord,
    AssetRepository,
    AssetSortBy,
    AssetStatus,
    BatchUpdateResult,
    CardPresetRecord,
    DuplicateAssetError,
    HtmlTemplateRecord,
    LabelRecord,
    LibraryStats,
    MediaType,
    OrientationFilter,
    coerce_tag,
    normalize_tag,
)
from vf_vault.doctor import DoctorReport, run_doctor
from vf_vault.extractors.news_meta import (
    NewsMetadata,
    extract_news_metadata_from_url,
)
from vf_vault.extractors.video import (
    DiscoveredVideo,
    VideoExtractionError,
    search_youtube_urls,
)
from vf_vault.io_utils import read_text_utf8
from vf_vault.logging_utils import (
    ExportFormat,
    LogEntry,
    LogLevel,
    configure_log_store,
    log_event,
    redact_secrets,
)
from vf_vault.media.audio import SUPPORTED_AUDIO_EXTENSIONS
from vf_vault.media.ffmpeg import (
    WEB_NATIVE_VIDEO_SUFFIXES,
    FitMode,
    KenBurnsMotion,
    VideoLookEffect,
    VideoTransitionEffect,
    build_web_preview_mp4,
    compose_video_over_wallpaper,
    image_to_ken_burns,
    normalize_video,
)
from vf_vault.pipeline.export_plan import export_match_plan_json
from vf_vault.pipeline.ingest import (
    BatchIngestReport,
    IngestPipeline,
    UrlGroupingPlan,
    group_urls_for_ingest,
)
from vf_vault.pipeline.jobs import JobManager, JobRecord
from vf_vault.pipeline.maintenance import (
    GcReport,
    backfill_dhashes,
    backup_database,
    garbage_collect,
    reindex_embeddings,
)
from vf_vault.pipeline.matcher import (
    MatchPlan,
    ScriptCue,
    ScriptSuggestionReport,
    attach_music_tracks,
    attach_sfx_suggestions,
    group_cues_into_windows,
    match_cues,
    parse_srt,
    suggest_assets_for_script,
)
from vf_vault.pipeline.music import MusicIngestPipeline
from vf_vault.pipeline.recipes import (
    BUILTIN_RECIPES,
    IngestRecipe,
    list_all_recipes,
    randomize_card_style,
)
from vf_vault.pipeline.sfx import SfxIngestPipeline
from vf_vault.render.cards import (
    CARD_REGISTRY,
    CardKind,
    render_card,
)
from vf_vault.render.cards import preview_card_png as preview_card_png_unified
from vf_vault.render.renderer import (
    HeadlineCardPayload,
    QuoteCardPayload,
    RenderOptions,
    SiteRenderConfig,
    TweetCardPayload,
)
from vf_vault.render.styles_config import (
    CARD_STYLE_PRESETS,
    AspectPreset,
    CardStyleConfig,
    EasingCurve,
)
from vf_vault.render.templates_manager import (
    inspect_html_template_schema,
    preview_managed_template_lorem,
    render_managed_template,
)
from vf_vault.render.wallpapers import (
    WALLPAPER_PRESETS,
    WallpaperConfig,
    delete_wallpaper_image,
    list_saved_wallpapers,
    render_wallpaper_png,
    save_wallpaper_image,
)
from vf_vault.render_bridge import (
    RenderBridgeError,
    builtin_templates_via_mograph,
    card_schema_via_mograph,
    cards_catalog_via_mograph,
)
from vf_vault.search.embedder import (
    BatchSearchItemResult,
    BatchSearchQuery,
    BatchSearchResponse,
    Embedder,
    SearchHit,
    SemanticSearchEngine,
    SiglipEmbedder,
    search_music_lexical,
    search_sfx_lexical,
)

_FIT_MODE_FORM: Any = Form(default="auto")
_MOTION_FORM: Any = Form(default="zoom_in")
_LOOK_FORM: Any = Form(default="none")
_TRANSITION_FORM: Any = Form(default="none")
_STATIC_INDEX = Path(__file__).parent / "static" / "index.html"
_STATIC_DIR = Path(__file__).parent / "static"
_BUILTIN_TEMPLATE_CREATED_AT = datetime(2026, 1, 1, tzinfo=UTC)
_IMAGE_UPLOAD_EXTENSIONS = frozenset({".png", ".jpg", ".jpeg", ".webp", ".gif"})
_IMAGE_MIME_TYPES: dict[str, str] = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
}
_MEDIA_TYPE_FILTERS: frozenset[str] = frozenset(
    {"video", "image", "sfx", "music"}
)

_ORIGINAL_BUILTIN_TEMPLATES = builtin_templates_via_mograph
_ORIGINAL_CARD_SCHEMA = card_schema_via_mograph
_ORIGINAL_CARDS_CATALOG = cards_catalog_via_mograph


def _bridge_builtin_templates() -> dict[str, object]:
    fn = builtin_templates_via_mograph
    if fn is _ORIGINAL_BUILTIN_TEMPLATES:
        fn = _render_bridge.builtin_templates_via_mograph
    return fn()


def _bridge_card_schema(kind: str) -> dict[str, object]:
    fn = card_schema_via_mograph
    if fn is _ORIGINAL_CARD_SCHEMA:
        fn = _render_bridge.card_schema_via_mograph
    return fn(kind)


def _bridge_cards_catalog() -> dict[str, object]:
    fn = cards_catalog_via_mograph
    if fn is _ORIGINAL_CARDS_CATALOG:
        fn = _render_bridge.cards_catalog_via_mograph
    return fn()


class TagsUpdate(BaseModel):
    tags: list[str] = Field(default_factory=list)


class CopyTagsRequest(BaseModel):
    source_asset_id: int
    target_asset_ids: list[int] = Field(default_factory=list)
    mode: Literal["merge", "replace"] = "merge"
    include_labels: bool = False


class ExtractImagesRequest(BaseModel):
    count: int = 4
    timestamps: list[float] | None = None
    extra_tags: list[str] = Field(default_factory=list)
    labels: list[str] = Field(default_factory=list)
    auto_approve: bool = False


class ScriptSuggestRequest(BaseModel):
    script_content: str
    max_per_class: int = 3
    min_score: float = 0.15
    labels: list[str] = Field(default_factory=list)


class SearchRequest(BaseModel):
    query: str
    tags: list[str] | None = None
    prefer_tags: list[str] | None = None
    min_score: float | None = None
    limit: int = 10
    exclude_ids: list[int] | None = None
    orientation: OrientationFilter = "any"
    min_duration_sec: float | None = None
    max_duration_sec: float | None = None


class SearchBatchRequest(BaseModel):
    queries: list[BatchSearchQuery | str] = Field(default_factory=list)
    exclude_ids: list[int] = Field(default_factory=list)
    deduplicate_across_batch: bool = True
    default_media_type: MediaType = "video"
    default_orientation: OrientationFilter = "any"
    default_limit: int = 2
    default_min_score: float | None = None


class MatchScriptRequest(BaseModel):
    srt_content: str | None = None
    cues: list[ScriptCue] | None = None
    min_window_sec: float = 2.0
    max_window_sec: float = 8.0
    min_score: float | None = None
    allow_intra_video_reuse: bool = False
    include_sfx: bool = True
    include_music: bool = False
    music_query: str = ""
    music_prefer_tags: list[str] | None = None


class SfxSearchRequest(BaseModel):
    query: str
    tags: list[str] | None = None
    prefer_tags: list[str] | None = None
    limit: int = 10
    min_score: float = 0.0
    exclude_ids: list[int] | None = None
    min_duration_sec: float | None = None
    max_duration_sec: float | None = None


class SfxFolderRequest(BaseModel):
    folder_path: str
    extra_tags: list[str] = Field(default_factory=list)
    auto_approve: bool = False
    recursive: bool = True


class SfxUrlRequest(BaseModel):
    url: str
    start_sec: float | None = None
    end_sec: float | None = None
    title: str | None = None
    extra_tags: list[str] = Field(default_factory=list)
    auto_approve: bool = False


class ExportKdenlivePlanRequest(BaseModel):
    plan: MatchPlan
    project_name: str = "broll_plan"
    aspect_preset: AspectPreset = "landscape_16_9"
    fps: int = 30


class JobsIngestRequest(BaseModel):
    urls: list[str] = Field(default_factory=list)
    extra_tags: list[str] = Field(default_factory=list)
    alpha: bool = False
    include_ken_burns: bool = False
    fit_mode: FitMode = "auto"
    site_config: SiteRenderConfig | None = None
    slice_long_videos: bool = False
    clips_per_video: int = Field(default=5, ge=1, le=40)
    look_effect: VideoLookEffect = "none"
    transition_effect: VideoTransitionEffect = "none"
    default_recipe: str | None = None
    url_recipes: dict[str, str] | None = None
    labels: list[str] = Field(default_factory=list)
    style_variants: list[str] = Field(default_factory=list)
    randomize_styles: bool = False


class JobSliceRequest(BaseModel):
    url_or_path: str
    entity_slug: str
    max_clips: int = 30
    auto_approve: bool = False
    fit_mode: FitMode = "auto"


class BatchStatusRequest(BaseModel):
    asset_ids: list[int] = Field(default_factory=list)
    status: Literal["approved", "rejected"]
    delete_files: bool = False


class BatchStatusResult(BaseModel):
    updated: list[int] = Field(default_factory=list)
    missing: list[int] = Field(default_factory=list)


class AssetMetadataUpdate(BaseModel):
    title: str | None = None
    description: str | None = None
    bpm: float | None = None
    musical_key: str | None = None
    peak_offset_sec: float | None = None
    creator: str | None = None
    license: str | None = None
    license_version: str | None = None
    attribution_required: bool | None = None


class BatchTagsRequest(BaseModel):
    asset_ids: list[int] = Field(default_factory=list)
    add_tags: list[str] = Field(default_factory=list)
    remove_tags: list[str] = Field(default_factory=list)


class BatchTagsResult(BaseModel):
    updated: list[int] = Field(default_factory=list)
    missing: list[int] = Field(default_factory=list)


class StatsResponse(LibraryStats):
    disk_usage_mb: dict[str, float] = Field(default_factory=dict)


class MusicSearchRequest(BaseModel):
    query: str
    tags: list[str] | None = None
    prefer_tags: list[str] | None = None
    min_bpm: float | None = None
    max_bpm: float | None = None
    limit: int = 10
    min_score: float = 0.0
    exclude_ids: list[int] | None = None
    min_duration_sec: float | None = None
    max_duration_sec: float | None = None


class MusicFolderRequest(BaseModel):
    folder_path: str
    extra_tags: list[str] = Field(default_factory=list)
    auto_approve: bool = False
    recursive: bool = True


class MusicUrlRequest(BaseModel):
    url: str
    start_sec: float | None = None
    end_sec: float | None = None
    title: str | None = None
    description: str = ""
    bpm: float | None = None
    musical_key: str = ""
    extra_tags: list[str] = Field(default_factory=list)
    auto_approve: bool = False


class ManualTweetRequest(BaseModel):
    payload: TweetCardPayload
    extra_tags: list[str] = Field(default_factory=list)
    duration_sec: float = 5.0


class ManualHeadlineRequest(BaseModel):
    payload: HeadlineCardPayload
    extra_tags: list[str] = Field(default_factory=list)
    duration_sec: float = 5.0


class ManualQuoteRequest(BaseModel):
    payload: QuoteCardPayload
    extra_tags: list[str] = Field(default_factory=list)
    duration_sec: float = 5.0


class CardPreviewRequest(BaseModel):
    kind: str
    payload: dict[str, object]
    sample_t: float = 0.5
    style_preset: str | None = None
    aspect_preset: AspectPreset = "landscape_16_9"
    alpha: bool | None = None


class CardGenerateRequest(BaseModel):
    kind: str
    payload: dict[str, object]
    extra_tags: list[str] = Field(default_factory=list)
    duration_sec: float = 5.0
    fps: int = 30
    style_preset: str | None = None
    aspect_preset: AspectPreset = "landscape_16_9"
    auto_approve: bool = False


class CardVariantsRequest(BaseModel):
    kind: str
    payload: dict[str, object]
    count: int = 3
    style_presets: list[str] = Field(default_factory=list)
    randomize: bool = True
    extra_tags: list[str] = Field(default_factory=list)
    labels: list[str] = Field(default_factory=list)
    duration_sec: float = 5.0
    fps: int = 30
    aspect_preset: AspectPreset = "landscape_16_9"
    auto_approve: bool = False


class CardPresetCreateRequest(BaseModel):
    name: str
    style: CardStyleConfig


class ApplyWallpaperRequest(BaseModel):
    wallpaper: WallpaperConfig
    extra_tags: list[str] = Field(default_factory=list)
    auto_approve: bool = False


class ExtractNewsMetaRequest(BaseModel):
    url: str


class AssetStatusUpdate(BaseModel):
    status: AssetStatus


class MaintenanceReindexRequest(BaseModel):
    force: bool = False


class MaintenanceGcRequest(BaseModel):
    dry_run: bool = True


class IngestRequest(BaseModel):
    urls: list[str] = Field(default_factory=list)
    extra_tags: list[str] | None = None
    alpha: bool = False
    site_config: SiteRenderConfig | None = None
    slice_long_videos: bool = False
    clips_per_video: int = Field(default=5, ge=1, le=40)
    look_effect: VideoLookEffect = "none"
    transition_effect: VideoTransitionEffect = "none"


class PreviewUrlsRequest(BaseModel):
    urls: list[str] = Field(default_factory=list)
    site_config: SiteRenderConfig | None = None


class PreviewUrlsResponse(UrlGroupingPlan):
    recipes: list[IngestRecipe] = Field(default_factory=list)


class GenerateBrollRequest(BaseModel):
    motion: KenBurnsMotion = "zoom_in"
    duration_sec: float = 5.0
    look_effect: VideoLookEffect = "none"
    transition_effect: VideoTransitionEffect = "none"
    animation_mode: Literal[
        "ken_burns", "3d_orbit", "3d_tilt", "3d_zoom"
    ] = "ken_burns"
    wallpaper: WallpaperConfig | None = None
    alpha: bool = False
    easing: EasingCurve = "slow_fast_slow"
    extra_tags: list[str] = Field(default_factory=list)
    auto_approve: bool = False


class LabelCreateRequest(BaseModel):
    name: str
    color: str = "#4f8cff"
    description: str = ""
    slug: str | None = None
    parent_slug: str | None = None


class LabelUpdateRequest(BaseModel):
    name: str | None = None
    color: str | None = None
    description: str | None = None
    parent_slug: str | None = None


class AssetLabelsUpdate(BaseModel):
    labels: list[str] = Field(default_factory=list)


class BatchLabelsRequest(BaseModel):
    asset_ids: list[int] = Field(default_factory=list)
    add_labels: list[str] = Field(default_factory=list)
    remove_labels: list[str] = Field(default_factory=list)


class TagCount(BaseModel):
    tag: str
    count: int
    media_type: str


class TagRenameRequest(BaseModel):
    old_tag: str
    new_tag: str
    media_type: MediaType | None = None


class HtmlTemplateCreateRequest(BaseModel):
    name: str
    html_content: str
    description: str = ""
    slug: str | None = None
    sample_data: dict[str, object] = Field(default_factory=dict)
    default_duration_sec: float = 5.0
    tags: list[str] = Field(default_factory=list)
    labels: list[str] = Field(default_factory=list)


class HtmlTemplateUpdateRequest(BaseModel):
    name: str | None = None
    html_content: str | None = None
    description: str | None = None
    sample_data: dict[str, object] | None = None
    default_duration_sec: float | None = None
    tags: list[str] | None = None
    labels: list[str] | None = None


class HtmlTemplatePreviewRequest(BaseModel):
    sample_data: dict[str, object] | None = None
    style: dict[str, object] | None = None
    aspect_preset: AspectPreset = "landscape_16_9"
    sample_t: float = 0.5


class HtmlTemplateRenderRequest(BaseModel):
    payload: dict[str, object] | None = None
    style: dict[str, object] | None = None
    duration_sec: float = 5.0
    fps: int = 30
    aspect_preset: AspectPreset = "landscape_16_9"
    source_url: str = ""
    extra_tags: list[str] = Field(default_factory=list)
    labels: list[str] = Field(default_factory=list)
    auto_approve: bool = False


class RecipeCreateRequest(BaseModel):
    slug: str
    name: str
    description: str = ""
    target_kind: str = "any"
    config: dict[str, object] = Field(default_factory=dict)


def _builtin_html_templates() -> list[HtmlTemplateRecord]:
    """Registros dos templates HTML embutidos, resolvidos via vf-mograph."""
    payload = _bridge_builtin_templates()
    raw_templates = payload.get("templates")
    if not isinstance(raw_templates, list):
        raise RenderBridgeError(
            "invalid_mograph_response",
            "builtin-templates sem lista templates",
        )
    records: list[HtmlTemplateRecord] = []
    for index, raw in enumerate(raw_templates, start=1):
        if not isinstance(raw, Mapping):
            continue
        slug = str(raw.get("slug") or "").strip()
        file_path = str(raw.get("file_path") or "").strip()
        if not slug or not file_path:
            continue
        raw_tags = raw.get("tags")
        tags = (
            [str(tag) for tag in raw_tags]
            if isinstance(raw_tags, list)
            else []
        )
        raw_sample = raw.get("sample_data")
        sample_data = dict(raw_sample) if isinstance(raw_sample, Mapping) else {}
        records.append(
            HtmlTemplateRecord(
                id=-index,
                slug=slug,
                name=str(raw.get("name") or slug),
                description=str(raw.get("description") or ""),
                file_path=Path(file_path),
                sample_data=sample_data,
                default_duration_sec=5.0,
                tags=tags,
                labels=[],
                created_at=_BUILTIN_TEMPLATE_CREATED_AT,
                updated_at=_BUILTIN_TEMPLATE_CREATED_AT,
            )
        )
    return records


def _managed_template_effective_alpha(
    payload_data: Mapping[str, object],
    style: object,
) -> bool:
    """Detecta alpha efetivo de payload/style de template HTML gerenciado."""
    if bool(payload_data.get("alpha")):
        return True
    candidates: list[object] = [style]
    payload_style = payload_data.get("style")
    if isinstance(payload_style, Mapping):
        candidates.append(payload_style)
    for candidate in candidates:
        if not isinstance(candidate, Mapping):
            continue
        if bool(candidate.get("alpha")):
            return True
        wallpaper = candidate.get("wallpaper")
        if (
            isinstance(wallpaper, Mapping)
            and str(wallpaper.get("mode", "")) == "transparent"
        ):
            return True
    return False


def _not_found(asset_id: int) -> HTTPException:
    return HTTPException(status_code=404, detail=f"asset não encontrado: {asset_id}")


def _media_type(path: Path) -> str:
    mime, _encoding = mimetypes.guess_type(str(path))
    return mime or "application/octet-stream"


def _image_media_type(path: Path) -> str:
    return _IMAGE_MIME_TYPES.get(path.suffix.lower(), _media_type(path))


_PREVIEW_LOCKS_GUARD = threading.Lock()
_PREVIEW_LOCKS: dict[int, threading.Lock] = {}


def _preview_lock_for(asset_id: int) -> threading.Lock:
    with _PREVIEW_LOCKS_GUARD:
        lock = _PREVIEW_LOCKS.get(int(asset_id))
        if lock is None:
            lock = threading.Lock()
            _PREVIEW_LOCKS[int(asset_id)] = lock
        return lock


def _preview_proxy_path(settings: Settings, asset: AssetRecord) -> Path:
    thumb_dir = Path(settings.thumb_dir or (settings.data_dir / "thumbs"))
    return thumb_dir / f"preview_v2_{asset.id}_{asset.sha256[:12]}.mp4"


def _asset_files_to_delete(settings: Settings, asset: AssetRecord) -> list[Path]:
    """Lista master, thumbnail e proxies ``preview_v2_*`` do asset."""
    thumb_dir = Path(settings.thumb_dir or (settings.data_dir / "thumbs"))
    paths: list[Path] = [Path(asset.file_path)]
    if asset.thumb_path is not None:
        paths.append(Path(asset.thumb_path))
    paths.append(_preview_proxy_path(settings, asset))
    if thumb_dir.exists():
        paths.extend(
            sorted(thumb_dir.glob(f"preview_v2_{int(asset.id)}_*.mp4"))
        )
    return list(dict.fromkeys(paths))


_UNSET = object()


def _curation_details(asset: AssetRecord) -> dict[str, object]:
    return {
        "asset_id": int(asset.id),
        "media_type": str(asset.media_type),
        "title": str(asset.title),
        "tags": list(asset.tags),
        "labels": list(asset.labels),
    }


def _verbose_curation_details(
    asset: AssetRecord,
    *,
    status_before: object = _UNSET,
    status_after: object = _UNSET,
    added_tags: Sequence[str] = (),
    removed_tags: Sequence[str] = (),
    deleted_files: bool = False,
    **extra: object,
) -> dict[str, object]:
    before_value: object = (
        str(asset.status) if status_before is _UNSET else status_before
    )
    after_value: object = (
        str(asset.status) if status_after is _UNSET else status_after
    )
    details: dict[str, object] = {
        **_curation_details(asset),
        "status_before": (
            str(before_value) if before_value is not None else None
        ),
        "status_after": str(after_value) if after_value is not None else None,
        "added_tags": list(added_tags),
        "removed_tags": list(removed_tags),
        "deleted_files": bool(deleted_files),
    }
    details.update(extra)
    return details


def _tag_diff(
    before: Sequence[str], after: Sequence[str]
) -> tuple[list[str], list[str]]:
    before_set = set(before)
    after_set = set(after)
    added = [str(tag) for tag in after if str(tag) not in before_set]
    removed = [str(tag) for tag in before if str(tag) not in after_set]
    return added, removed


def _call_with_supported_kwargs(
    fn: Callable[..., Any], *args: Any, **kwargs: Any
) -> Any:
    """Invoca ``fn`` filtrando kwargs que assinaturas antigas não aceitam."""
    try:
        signature = inspect.signature(fn)
    except (TypeError, ValueError):
        return fn(*args, **kwargs)
    has_var_kwargs = any(
        parameter.kind is inspect.Parameter.VAR_KEYWORD
        for parameter in signature.parameters.values()
    )
    if has_var_kwargs:
        return fn(*args, **kwargs)
    supported = {
        key: value for key, value in kwargs.items() if key in signature.parameters
    }
    return fn(*args, **supported)


def _ensure_preview_proxy(
    settings: Settings, asset: AssetRecord, media_path: Path
) -> Path:
    proxy_path = _preview_proxy_path(settings, asset)
    if proxy_path.exists():
        return proxy_path
    with _preview_lock_for(int(asset.id)):
        if proxy_path.exists():
            return proxy_path
        proxy_path.parent.mkdir(parents=True, exist_ok=True)
        build_web_preview_mp4(
            media_path,
            proxy_path,
            has_alpha=bool(asset.has_alpha),
        )
    return proxy_path


class _TokenAuthMiddleware:
    """ASGI middleware: token opcional via Bearer, X-API-Key ou ?token=."""

    def __init__(self, app: Any, token: str) -> None:
        self.app = app
        self.token = token
        self.public_paths = {"/", "/api/health", "/docs", "/openapi.json"}

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return
        path = str(scope.get("path", ""))
        method = str(scope.get("method", "GET")).upper()
        if path in self.public_paths or path.startswith("/static/") or method == "OPTIONS":
            await self.app(scope, receive, send)
            return
        headers: dict[str, str] = {}
        for key, value in scope.get("headers", []):
            headers[bytes(key).decode("latin-1").lower()] = bytes(value).decode(
                "latin-1"
            )
        provided: str | None = None
        authorization = headers.get("authorization", "")
        if authorization.lower().startswith("bearer "):
            provided = authorization[7:].strip()
        if provided is None:
            provided = headers.get("x-api-key")
        if provided is None:
            query_params = parse_qs(
                bytes(scope.get("query_string", b"")).decode("latin-1")
            )
            token_values = query_params.get("token")
            provided = token_values[0] if token_values else None
        if provided is None or not hmac.compare_digest(provided, self.token):
            response = JSONResponse(
                {"detail": "token inválido ou ausente"}, status_code=401
            )
            await response(scope, receive, send)
            return
        await self.app(scope, receive, send)


def _directory_size_mb(directory: Path) -> float:
    if not directory.exists() or not directory.is_dir():
        return 0.0
    total = sum(
        entry.stat().st_size
        for entry in directory.rglob("*")
        if entry.is_file()
    )
    return round(total / 1_000_000.0, 3)


def create_app(
    settings: Settings | None = None,
    repo: AssetRepository | None = None,
    search_engine: SemanticSearchEngine | None = None,
    pipeline: IngestPipeline | None = None,
    embedder: Embedder | None = None,
    sfx_pipeline: SfxIngestPipeline | None = None,
    job_manager: JobManager | None = None,
    music_pipeline: MusicIngestPipeline | None = None,
) -> FastAPI:
    """Cria a aplicação FastAPI com dependências injetáveis (testável)."""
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
    if sfx_pipeline is not None:
        resolved_sfx_pipeline = sfx_pipeline
    else:
        sfx_embedder: Embedder | None = None
        if search_engine is not None:
            sfx_embedder = search_engine.embedder
        elif embedder is not None:
            sfx_embedder = embedder
        resolved_sfx_pipeline = SfxIngestPipeline(
            resolved_settings, resolved_repo, sfx_embedder
        )

    resolved_job_manager = (
        job_manager
        if job_manager is not None
        else JobManager(resolved_pipeline, resolved_sfx_pipeline)
    )
    resolved_log_store = configure_log_store(resolved_settings)

    @contextlib.asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        try:
            yield
        finally:
            resolved_job_manager.shutdown(wait=False)
            resolved_log_store.close()

    app = FastAPI(title="vf-vault", version=__version__, lifespan=lifespan)
    app.state.settings = resolved_settings
    app.state.repo = resolved_repo
    app.state.search_engine = resolved_engine
    app.state.pipeline = resolved_pipeline
    app.state.embedder = resolved_embedder
    app.state.sfx_pipeline = resolved_sfx_pipeline
    app.state.job_manager = resolved_job_manager
    app.state.log_store = resolved_log_store
    if music_pipeline is not None:
        resolved_music_pipeline = music_pipeline
    else:
        music_embedder: Embedder | None = (
            search_engine.embedder if search_engine is not None else None
        )
        resolved_music_pipeline = MusicIngestPipeline(
            resolved_settings, resolved_repo, music_embedder
        )
    app.state.music_pipeline = resolved_music_pipeline

    @app.exception_handler(RenderBridgeError)
    async def render_bridge_error_handler(
        _request: Request, exc: RenderBridgeError
    ) -> JSONResponse:
        status_code = 503 if exc.code == "mograph_unavailable" else 502
        return JSONResponse(
            status_code=status_code,
            content={"detail": str(exc), "error_code": exc.code},
        )

    cors_origins = resolved_settings.parsed_cors_origins()
    if cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=cors_origins,
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )
    if resolved_settings.api_token:
        app.add_middleware(_TokenAuthMiddleware, token=resolved_settings.api_token)
    app.mount("/static", StaticFiles(directory=str(_STATIC_DIR)), name="static")

    def _get_asset_or_404(asset_id: int) -> AssetRecord:
        record = resolved_repo.get_asset(int(asset_id))
        if record is None:
            raise _not_found(int(asset_id))
        return record

    def _validate_extra_tags(tags: Sequence[str]) -> list[str]:
        try:
            return [normalize_tag(tag) for tag in tags]
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    def _tmp_dir() -> Path:
        tmp_dir = Path(
            resolved_settings.tmp_dir or (resolved_settings.data_dir / "tmp")
        )
        tmp_dir.mkdir(parents=True, exist_ok=True)
        return tmp_dir

    def _wallpapers_dir() -> Path:
        directory = Path(
            resolved_settings.wallpapers_dir
            or (resolved_settings.data_dir / "wallpapers")
        )
        directory.mkdir(parents=True, exist_ok=True)
        return directory

    def _templates_dir() -> Path:
        directory = Path(
            resolved_settings.templates_dir
            or (resolved_settings.data_dir / "templates")
        )
        directory.mkdir(parents=True, exist_ok=True)
        return directory

    def _thumb_dir() -> Path:
        directory = Path(
            resolved_settings.thumb_dir
            or (resolved_settings.data_dir / "thumbs")
        )
        directory.mkdir(parents=True, exist_ok=True)
        return directory

    def _template_thumb_path(
        template_record: HtmlTemplateRecord,
    ) -> Path:
        stamp = template_record.updated_at.strftime("%Y%m%d%H%M%S%f")
        return _thumb_dir() / f"tpl_{template_record.slug}_{stamp}.png"

    def _remove_template_thumbs(slug: str) -> list[str]:
        removed: list[str] = []
        for path in sorted(_thumb_dir().glob(f"tpl_{slug}_*.png")):
            if not path.exists():
                continue
            with contextlib.suppress(OSError):
                path.unlink(missing_ok=True)
            if not path.exists():
                removed.append(str(path))
        return removed

    def _template_log_details(
        template_record: HtmlTemplateRecord,
        *,
        status_before: str | None,
        status_after: str,
        added_tags: Sequence[str] = (),
        removed_tags: Sequence[str] = (),
        deleted_files: bool = False,
        **extra: object,
    ) -> dict[str, object]:
        details: dict[str, object] = {
            "asset_id": None,
            "template_id": int(template_record.id),
            "slug": str(template_record.slug),
            "name": str(template_record.name),
            "title": str(template_record.name),
            "media_type": "html_template",
            "status_before": status_before,
            "status_after": str(status_after),
            "added_tags": list(added_tags),
            "removed_tags": list(removed_tags),
            "deleted_files": bool(deleted_files),
            "tags": list(template_record.tags),
            "labels": list(template_record.labels),
        }
        details.update(extra)
        return details

    def _parse_media_type_filter(value: str | None) -> MediaType | None:
        cleaned = str(value or "").strip().lower()
        if not cleaned:
            return None
        if cleaned not in _MEDIA_TYPE_FILTERS:
            raise HTTPException(
                status_code=400, detail=f"media_type inválido: {value!r}"
            )
        return cast(MediaType, cleaned)

    def _coerce_tags(tags: Sequence[str]) -> list[str]:
        try:
            return list(
                dict.fromkeys(coerce_tag(tag) for tag in tags)
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    def _clean_labels(labels: Sequence[str]) -> list[str]:
        return list(
            dict.fromkeys(
                str(label).strip() for label in labels if str(label).strip()
            )
        )

    def _ingest_image_file_fn() -> Callable[..., list[AssetRecord]]:
        fn = getattr(resolved_pipeline, "ingest_image_file", None)
        if callable(fn):
            return cast(Callable[..., list[AssetRecord]], fn)
        fallback = IngestPipeline(
            resolved_settings, resolved_repo, resolved_embedder
        )
        return cast(Callable[..., list[AssetRecord]], fallback.ingest_image_file)

    def _generate_broll_image_fn() -> Callable[..., AssetRecord]:
        fn = getattr(resolved_pipeline, "generate_broll_from_image", None)
        if callable(fn):
            return cast(Callable[..., AssetRecord], fn)
        fallback = IngestPipeline(
            resolved_settings, resolved_repo, resolved_embedder
        )
        return cast(
            Callable[..., AssetRecord], fallback.generate_broll_from_image
        )

    def _extract_images_from_video_fn() -> Callable[..., list[AssetRecord]]:
        fn = getattr(resolved_pipeline, "extract_images_from_video", None)
        if callable(fn):
            return cast(Callable[..., list[AssetRecord]], fn)
        fallback = IngestPipeline(
            resolved_settings, resolved_repo, resolved_embedder
        )
        return cast(
            Callable[..., list[AssetRecord]],
            fallback.extract_images_from_video,
        )

    def _get_template_or_404(slug: str) -> HtmlTemplateRecord:
        existing = resolved_repo.get_html_template(slug)
        if existing is not None:
            return existing
        for builtin in _builtin_html_templates():
            if builtin.slug == slug:
                return builtin
        raise HTTPException(
            status_code=404, detail=f"template não encontrado: {slug!r}"
        )

    def _register_manual_file(
        temp_file: Path,
        stem_hint: str,
        source_type: str,
        title: str,
        tags: Sequence[str],
        *,
        source_url: str | None = None,
        labels: Sequence[str] = (),
    ) -> AssetRecord:
        registrar = IngestPipeline(
            resolved_settings, resolved_repo, resolved_embedder
        )
        return registrar._register_file(
            temp_file=temp_file,
            stem_hint=stem_hint,
            source_url=source_url,
            source_type=source_type,
            title=title,
            tags=list(tags),
            labels=list(labels),
        )

    def _register_rendered_card(
        *,
        render_fn: Callable[..., Any],
        payload: Any,
        duration_sec: float,
        alpha: bool,
        file_stem: str,
        stem_hint: str,
        source_type: str,
        title: str,
        tipo_tag: str,
        validated_tags: list[str],
    ) -> AssetRecord:
        """Renderiza um card manual e o registra (thumbnail/dhash/embedding inclusos)."""
        work_dir = Path(
            tempfile.mkdtemp(prefix=f"{file_stem}-", dir=str(_tmp_dir()))
        )
        try:
            suffix = (
                f".{resolved_settings.default_alpha_format}" if alpha else ".mp4"
            )
            temp_output = work_dir / f"{file_stem}{suffix}"
            render_fn(
                payload,
                temp_output,
                RenderOptions(
                    duration_sec=float(duration_sec),
                    alpha=bool(alpha),
                    alpha_format=resolved_settings.default_alpha_format,
                    encoder=resolved_settings.video_encoder,
                ),
            )
            uso_tag = "uso:alpha" if alpha else "uso:fullscreen"
            tags = list(dict.fromkeys([tipo_tag, uso_tag, *validated_tags]))
            return _register_manual_file(
                temp_output,
                stem_hint,
                source_type,
                title,
                tags,
            )
        finally:
            shutil.rmtree(work_dir, ignore_errors=True)

    def _render_manual_tweet(
        body: ManualTweetRequest, validated_tags: list[str]
    ) -> AssetRecord:
        return _register_rendered_card(
            render_fn=lambda payload, out, options: render_card(
                "tweet", payload, out, options
            ),
            payload=body.payload,
            duration_sec=float(body.duration_sec),
            alpha=bool(body.payload.alpha),
            file_stem="manual-tweet",
            stem_hint=f"manual-tweet_{body.payload.author_handle}",
            source_type="tweet",
            title=(body.payload.text or "")[:80],
            tipo_tag="tipo:tweet",
            validated_tags=validated_tags,
        )

    def _render_manual_headline(
        body: ManualHeadlineRequest, validated_tags: list[str]
    ) -> AssetRecord:
        return _register_rendered_card(
            render_fn=lambda payload, out, options: render_card(
                "headline", payload, out, options
            ),
            payload=body.payload,
            duration_sec=float(body.duration_sec),
            alpha=bool(body.payload.alpha),
            file_stem="manual-headline",
            stem_hint=f"manual-headline_{body.payload.source_name}",
            source_type="headline",
            title=(body.payload.headline or "")[:80],
            tipo_tag="tipo:headline",
            validated_tags=validated_tags,
        )

    def _render_manual_quote(
        body: ManualQuoteRequest, validated_tags: list[str]
    ) -> AssetRecord:
        return _register_rendered_card(
            render_fn=lambda payload, out, options: render_card(
                "quote", payload, out, options
            ),
            payload=body.payload,
            duration_sec=float(body.duration_sec),
            alpha=bool(body.payload.alpha),
            file_stem="manual-quote",
            stem_hint=f"manual-quote_{body.payload.author}",
            source_type="quote",
            title=(body.payload.quote or "")[:80],
            tipo_tag="tipo:quote",
            validated_tags=validated_tags,
        )

    @app.get("/", include_in_schema=False)
    async def root() -> FileResponse:
        return FileResponse(str(_STATIC_INDEX), media_type="text/html")

    @app.get("/api/health")
    async def health() -> dict[str, str]:
        return {"status": "ok", "version": __version__}

    @app.get("/api/doctor", response_model=DoctorReport)
    async def doctor() -> DoctorReport:
        return await asyncio.to_thread(run_doctor, resolved_settings)

    @app.get("/api/mcp-config")
    async def mcp_config() -> dict[str, object]:
        project_dir = Path.cwd().resolve()
        return {
            "mcpServers": {
                "vf-vault": {
                    "command": str(project_dir / "vf-vault.bat"),
                    "args": ["mcp"],
                    "cwd": str(project_dir),
                }
            }
        }

    @app.post("/api/maintenance/reindex")
    async def maintenance_reindex(
        body: MaintenanceReindexRequest | None = None,
    ) -> dict[str, object]:
        force = bool(body.force) if body is not None else False

        def _run_reindex() -> dict[str, object]:
            dhash_report = backfill_dhashes(resolved_repo)
            engine_obj: Any = resolved_engine
            if engine_obj is None:
                return {
                    "dhashes_updated": int(dhash_report.updated),
                    "indexed": 0,
                    "skipped": 0,
                    "errors": [list(error) for error in dhash_report.errors],
                    "embeddings_skipped_reason": "search_engine não configurado",
                }
            report = reindex_embeddings(
                resolved_repo,
                resolved_engine,
                force=force,
                run_backfill=False,
            )
            return {
                "dhashes_updated": int(dhash_report.updated),
                "indexed": int(report.indexed),
                "skipped": int(report.skipped),
                "errors": [
                    list(error)
                    for error in [*dhash_report.errors, *report.errors]
                ],
            }

        try:
            return await asyncio.to_thread(_run_reindex)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except (OSError, RuntimeError) as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc

    @app.post("/api/maintenance/gc", response_model=GcReport)
    async def maintenance_gc(
        body: MaintenanceGcRequest | None = None,
    ) -> GcReport:
        dry_run = bool(body.dry_run) if body is not None else True
        try:
            return await asyncio.to_thread(
                garbage_collect, resolved_settings, resolved_repo, dry_run
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except (OSError, RuntimeError) as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc

    @app.post("/api/maintenance/backup")
    async def maintenance_backup() -> dict[str, object]:
        db_path = resolved_settings.db_path
        if db_path is None or not Path(db_path).exists():
            raise HTTPException(status_code=404, detail="banco de dados não encontrado")
        timestamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
        dest = resolved_settings.data_dir / "backups" / f"broll-{timestamp}.db"
        try:
            backup_path = await asyncio.to_thread(
                backup_database, Path(db_path), dest
            )
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except (OSError, RuntimeError) as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc
        return {
            "backup_path": str(backup_path),
            "size_bytes": int(Path(backup_path).stat().st_size),
        }

    @app.get("/api/assets", response_model=list[AssetRecord])
    async def list_assets(
        response: Response,
        status: AssetStatus | None = None,
        tags: Annotated[list[str] | None, Query()] = None,
        labels: Annotated[list[str] | None, Query()] = None,
        limit: Annotated[int, Query(ge=0)] = 100,
        offset: Annotated[int, Query(ge=0)] = 0,
        media_type: str | None = None,
        q: str | None = None,
        sort_by: AssetSortBy = "newest",
        min_bpm: float | None = None,
        max_bpm: float | None = None,
        orientation: OrientationFilter = "any",
        min_duration_sec: float | None = None,
        max_duration_sec: float | None = None,
        include_sublabels: bool = True,
    ) -> list[AssetRecord]:
        def _flatten(values: Sequence[str] | None) -> list[str]:
            parts: list[str] = []
            for item in values or []:
                for part in str(item).split(","):
                    cleaned = part.strip()
                    if cleaned:
                        parts.append(cleaned)
            return parts

        normalized_tags = _flatten(tags)
        normalized_labels = _flatten(labels)
        effective_tags: list[str] | None = normalized_tags or None
        effective_labels: list[str] | None = normalized_labels or None
        resolved_media_type = _parse_media_type_filter(media_type)
        try:
            total = resolved_repo.count_assets(
                status=status,
                media_type=resolved_media_type,
                tags=effective_tags,
                labels=effective_labels,
                search_text=q,
                orientation=orientation,
                min_duration_sec=min_duration_sec,
                max_duration_sec=max_duration_sec,
                include_sublabels=include_sublabels,
            )
            assets = resolved_repo.list_assets(
                status=status,
                tags=effective_tags,
                labels=effective_labels,
                limit=limit,
                offset=offset,
                media_type=resolved_media_type,
                search_text=q,
                sort_by=sort_by,
                min_bpm=min_bpm,
                max_bpm=max_bpm,
                orientation=orientation,
                min_duration_sec=min_duration_sec,
                max_duration_sec=max_duration_sec,
                include_sublabels=include_sublabels,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        response.headers["X-Total-Count"] = str(total)
        return assets

    @app.post("/api/assets/{asset_id}/approve", response_model=AssetRecord)
    async def approve_asset(asset_id: int) -> AssetRecord:
        before = _get_asset_or_404(asset_id)
        try:
            record = resolved_repo.set_status(asset_id, "approved")
        except AssetNotFoundError as exc:
            raise _not_found(asset_id) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        log_event(
            "INFO",
            "curation",
            "asset_approved",
            f"asset #{int(record.id)} aprovado",
            details=_curation_details(record),
        )
        log_event(
            "INFO",
            "curation",
            "asset_approved_verbose",
            f"asset #{int(record.id)} aprovado (detalhes completos)",
            details=_verbose_curation_details(
                record,
                status_before=before.status,
                status_after=record.status,
            ),
        )
        return record

    @app.post("/api/assets/{asset_id}/reject", response_model=AssetRecord)
    async def reject_asset(asset_id: int, delete_file: bool = True) -> AssetRecord:
        record = _get_asset_or_404(asset_id)
        if not delete_file:
            try:
                rejected = resolved_repo.set_status(asset_id, "rejected")
            except AssetNotFoundError as exc:
                raise _not_found(asset_id) from exc
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            log_event(
                "INFO",
                "curation",
                "asset_rejected",
                f"asset #{asset_id} rejeitado",
                details={
                    **_curation_details(rejected),
                    "deleted_files": False,
                },
            )
            log_event(
                "INFO",
                "curation",
                "asset_rejected_verbose",
                f"asset #{asset_id} rejeitado (detalhes completos)",
                details=_verbose_curation_details(
                    rejected,
                    status_before=record.status,
                    status_after=rejected.status,
                    deleted_files=False,
                    delete_file=False,
                ),
            )
            return rejected
        files = _asset_files_to_delete(resolved_settings, record)
        resolved_repo.delete_asset(asset_id)
        removed_paths: list[str] = []
        for path in files:
            target = Path(path)
            if target.exists():
                with contextlib.suppress(OSError):
                    target.unlink(missing_ok=True)
                if not target.exists():
                    removed_paths.append(str(target))
        log_event(
            "INFO",
            "curation",
            "asset_rejected_deleted",
            f"asset #{asset_id} rejeitado e arquivos removidos",
            details={
                "asset_id": int(record.id),
                "media_type": str(record.media_type),
                "title": str(record.title),
                "deleted_files": True,
            },
        )
        log_event(
            "INFO",
            "curation",
            "asset_rejected_deleted_verbose",
            f"asset #{asset_id} rejeitado e arquivos removidos (detalhes completos)",
            details=_verbose_curation_details(
                record,
                status_before=record.status,
                status_after="rejected",
                deleted_files=bool(removed_paths),
                deleted_file_paths=removed_paths,
                delete_file=True,
            ),
        )
        return record.model_copy(update={"status": "rejected"})

    @app.post("/api/assets/copy-tags")
    async def copy_tags_between_assets_endpoint(
        body: CopyTagsRequest,
    ) -> dict[str, object]:
        if not body.target_asset_ids:
            raise HTTPException(
                status_code=400, detail="target_asset_ids não pode ser vazio"
            )
        source_record = resolved_repo.get_asset(int(body.source_asset_id))
        if source_record is None:
            raise _not_found(int(body.source_asset_id))
        targets_before = {
            int(target_id): resolved_repo.get_asset(int(target_id))
            for target_id in body.target_asset_ids
        }
        try:
            updated = resolved_repo.copy_tags_between_assets(
                int(body.source_asset_id),
                list(body.target_asset_ids),
                mode=body.mode,
                include_labels=bool(body.include_labels),
            )
        except AssetNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            detail = str(exc)
            status_code = 404 if "não encontrado" in detail else 400
            raise HTTPException(status_code=status_code, detail=detail) from exc
        updated_ids = [int(record.id) for record in updated]
        updated_details: list[dict[str, object]] = []
        for record in updated:
            before = targets_before.get(int(record.id))
            added_tags, removed_tags = _tag_diff(
                before.tags if before is not None else (), record.tags
            )
            updated_details.append(
                _verbose_curation_details(
                    record,
                    status_before=(
                        before.status if before is not None else None
                    ),
                    status_after=record.status,
                    added_tags=added_tags,
                    removed_tags=removed_tags,
                    deleted_files=False,
                )
            )
        summary = (
            updated_details[0]
            if updated_details
            else _verbose_curation_details(
                source_record,
                status_before=source_record.status,
                status_after=source_record.status,
                deleted_files=False,
            )
        )
        log_event(
            "INFO",
            "curation",
            "asset_tags_copied",
            (
                f"tags copiadas do asset #{body.source_asset_id} "
                f"para {len(updated_ids)} asset(s)"
            ),
            details={
                "source_asset_id": int(body.source_asset_id),
                "target_asset_ids": updated_ids,
                "mode": body.mode,
                "include_labels": bool(body.include_labels),
                "updated_ids": updated_ids,
            },
        )
        log_event(
            "INFO",
            "curation",
            "asset_tags_copied_verbose",
            (
                f"tags copiadas do asset #{body.source_asset_id} "
                f"para {len(updated_ids)} asset(s) (detalhes completos)"
            ),
            details={
                **summary,
                "source_asset_id": int(body.source_asset_id),
                "target_asset_ids": updated_ids,
                "mode": body.mode,
                "include_labels": bool(body.include_labels),
                "updated_ids": updated_ids,
                "updated_assets": updated_details,
            },
        )
        return {"updated": updated, "mode": body.mode}

    @app.post(
        "/api/assets/{asset_id}/extract-images",
        status_code=201,
        response_model=list[AssetRecord],
    )
    async def extract_images_endpoint(
        asset_id: int,
        body: ExtractImagesRequest | None = None,
    ) -> list[AssetRecord]:
        request = body or ExtractImagesRequest()
        record = _get_asset_or_404(asset_id)
        if record.media_type != "video":
            raise HTTPException(
                status_code=400,
                detail="extract-images exige um asset de vídeo",
            )
        if not (1 <= int(request.count) <= 20):
            raise HTTPException(
                status_code=400,
                detail="count deve estar entre 1 e 20",
            )
        validated_tags = _validate_extra_tags(request.extra_tags)
        cleaned_labels = _clean_labels(request.labels)
        extract_fn = _extract_images_from_video_fn()
        try:
            return await asyncio.to_thread(
                extract_fn,
                asset_id,
                count=int(request.count),
                timestamps=request.timestamps,
                extra_tags=validated_tags,
                labels=cleaned_labels,
                auto_approve=bool(request.auto_approve),
            )
        except HTTPException:
            raise
        except ValueError as exc:
            detail = str(exc)
            status_code = 404 if "não encontrado" in detail else 400
            raise HTTPException(status_code=status_code, detail=detail) from exc
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except (OSError, RuntimeError) as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc

    @app.put("/api/assets/{asset_id}/tags", response_model=AssetRecord)
    async def replace_asset_tags(asset_id: int, body: TagsUpdate) -> AssetRecord:
        coerced_tags = _coerce_tags(body.tags)
        before = _get_asset_or_404(asset_id)
        try:
            updated = resolved_repo.replace_tags(asset_id, coerced_tags)
        except AssetNotFoundError as exc:
            raise _not_found(asset_id) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except DuplicateAssetError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        added_tags, removed_tags = _tag_diff(before.tags, updated.tags)
        log_event(
            "INFO",
            "curation",
            "asset_tags_updated",
            f"tags do asset #{asset_id} atualizadas",
            details=_curation_details(updated),
        )
        log_event(
            "INFO",
            "curation",
            "asset_tags_updated_verbose",
            f"tags do asset #{asset_id} atualizadas (detalhes completos)",
            details=_verbose_curation_details(
                updated,
                status_before=before.status,
                status_after=updated.status,
                added_tags=added_tags,
                removed_tags=removed_tags,
                deleted_files=False,
            ),
        )
        return updated

    @app.post("/api/assets/{asset_id}/mark-used", response_model=AssetRecord)
    async def mark_asset_used(asset_id: int) -> AssetRecord:
        try:
            return resolved_repo.mark_used(asset_id)
        except AssetNotFoundError as exc:
            raise _not_found(asset_id) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post(
        "/api/assets/{asset_id}/apply-wallpaper",
        status_code=201,
        response_model=AssetRecord,
    )
    async def apply_wallpaper_to_asset(
        asset_id: int, body: ApplyWallpaperRequest
    ) -> AssetRecord:
        record = _get_asset_or_404(asset_id)
        if record.media_type != "video":
            raise HTTPException(
                status_code=400,
                detail="apply-wallpaper exige um asset de vídeo",
            )
        if not record.has_alpha:
            raise HTTPException(
                status_code=400,
                detail=(
                    "asset sem transparência (has_alpha=False); "
                    "use um master alpha (.mov/.webm)"
                ),
            )
        if body.wallpaper.mode == "transparent":
            raise HTTPException(
                status_code=400,
                detail="wallpaper transparente não gera versão opaca MP4",
            )
        validated_tags = _validate_extra_tags(body.extra_tags)
        source_path = Path(record.file_path)

        def _apply_job() -> AssetRecord:
            if not source_path.exists():
                raise FileNotFoundError(
                    f"arquivo de mídia ausente: {source_path}"
                )
            work_dir = Path(
                tempfile.mkdtemp(
                    prefix="apply-wallpaper-", dir=str(_tmp_dir())
                )
            )
            try:
                wallpaper_png = work_dir / "wallpaper.png"
                render_wallpaper_png(
                    body.wallpaper,
                    wallpaper_png,
                    width=max(1, int(record.width)),
                    height=max(1, int(record.height)),
                    wallpapers_dir=_wallpapers_dir(),
                )
                composed_path = work_dir / f"wallpaper-{record.id}.mp4"
                compose_video_over_wallpaper(
                    source_path,
                    wallpaper_png,
                    composed_path,
                    encoder=resolved_settings.video_encoder,
                )
                base_tags = [
                    tag for tag in record.tags if tag != "uso:alpha"
                ]
                tags = list(
                    dict.fromkeys(
                        [
                            *base_tags,
                            "uso:fullscreen",
                            *validated_tags,
                        ]
                    )
                )
                new_record = _register_manual_file(
                    composed_path,
                    f"wallpaper_{record.id}",
                    record.source_type,
                    record.title or "wallpaper",
                    tags,
                )
                if body.auto_approve and new_record.status != "approved":
                    new_record = resolved_repo.set_status(
                        new_record.id, "approved"
                    )
                return new_record
            finally:
                shutil.rmtree(work_dir, ignore_errors=True)

        try:
            return await asyncio.to_thread(_apply_job)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except (OSError, RuntimeError) as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc

    @app.post("/api/search", response_model=list[SearchHit])
    async def search_assets(body: SearchRequest) -> list[SearchHit]:
        resolved_min_score = (
            resolved_settings.min_search_score
            if body.min_score is None
            else float(body.min_score)
        )
        try:
            return resolved_engine.search(
                body.query,
                tags=body.tags,
                prefer_tags=body.prefer_tags,
                min_score=resolved_min_score,
                limit=body.limit,
                exclude_ids=body.exclude_ids,
                orientation=body.orientation,
                min_duration_sec=body.min_duration_sec,
                max_duration_sec=body.max_duration_sec,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/search/batch", response_model=BatchSearchResponse)
    async def search_batch(body: SearchBatchRequest) -> BatchSearchResponse:
        if not body.queries:
            raise HTTPException(status_code=400, detail="queries não pode ser vazia")
        if len(body.queries) > 200:
            raise HTTPException(
                status_code=400, detail="queries excede o máximo de 200 itens"
            )
        converted: list[BatchSearchQuery] = []
        for raw_item in body.queries:
            item = (
                raw_item
                if isinstance(raw_item, BatchSearchQuery)
                else BatchSearchQuery(
                    query=str(raw_item),
                    media_type=body.default_media_type,
                    orientation=body.default_orientation,
                    limit=int(body.default_limit),
                )
            )
            if item.min_score is None:
                if body.default_min_score is not None:
                    filled_min_score = float(body.default_min_score)
                elif item.media_type == "video":
                    filled_min_score = float(resolved_settings.min_search_score)
                else:
                    filled_min_score = 0.0
                item = item.model_copy(update={"min_score": filled_min_score})
            converted.append(item)
        try:
            search_batch_fn = getattr(resolved_engine, "search_batch", None)
            if callable(search_batch_fn):
                batch_result = search_batch_fn(
                    converted,
                    exclude_ids=list(body.exclude_ids),
                    deduplicate_across_batch=bool(body.deduplicate_across_batch),
                    default_min_score=0.0,
                )
                return cast(BatchSearchResponse, batch_result)
            if any(item.media_type == "video" for item in converted):
                raise HTTPException(
                    status_code=400,
                    detail="search_batch indisponível para media_type video neste engine",
                )
            initial_excluded: set[int] = {int(item) for item in body.exclude_ids}
            claimed: set[int] = set(initial_excluded)
            newly_claimed: list[int] = []
            fallback_results: list[BatchSearchItemResult] = []
            for item in converted:
                effective_exclude: set[int] = (
                    set(claimed)
                    if body.deduplicate_across_batch
                    else set(initial_excluded)
                )
                if item.media_type == "sfx":
                    hits = search_sfx_lexical(
                        resolved_repo,
                        item.query,
                        tags=item.tags,
                        prefer_tags=item.prefer_tags,
                        limit=int(item.limit),
                        status="approved",
                        exclude_ids=sorted(effective_exclude),
                        min_duration_sec=item.min_duration_sec,
                        max_duration_sec=item.max_duration_sec,
                    )
                else:
                    hits = search_music_lexical(
                        resolved_repo,
                        item.query,
                        tags=item.tags,
                        prefer_tags=item.prefer_tags,
                        min_bpm=item.min_bpm,
                        max_bpm=item.max_bpm,
                        limit=int(item.limit),
                        status="approved",
                        exclude_ids=sorted(effective_exclude),
                        min_duration_sec=item.min_duration_sec,
                        max_duration_sec=item.max_duration_sec,
                    )
                fallback_results.append(
                    BatchSearchItemResult(
                        query=str(item.query),
                        media_type=item.media_type,
                        hits=list(hits),
                        count=len(list(hits)),
                    )
                )
                if body.deduplicate_across_batch:
                    for hit in hits:
                        if int(hit.asset_id) not in claimed:
                            claimed.add(int(hit.asset_id))
                            newly_claimed.append(int(hit.asset_id))
            return BatchSearchResponse(
                results=fallback_results,
                query_count=len(fallback_results),
                claimed_ids=newly_claimed,
            )
        except HTTPException:
            raise
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/ingest", response_model=BatchIngestReport)
    async def ingest_urls(body: IngestRequest) -> BatchIngestReport:
        extra_tags: Sequence[str] = list(body.extra_tags or [])
        return await asyncio.to_thread(
            resolved_pipeline.ingest_urls_batch,
            list(body.urls),
            extra_tags=extra_tags,
            alpha=bool(body.alpha),
            site_config=body.site_config,
            slice_long_videos=bool(body.slice_long_videos),
            clips_per_video=int(body.clips_per_video),
            look_effect=body.look_effect,
            transition_effect=body.transition_effect,
        )

    @app.post("/api/jobs/ingest", status_code=202, response_model=JobRecord)
    async def submit_ingest_job(body: JobsIngestRequest) -> JobRecord:
        submit_fn = resolved_job_manager.submit_ingest_urls
        parameters = list(inspect.signature(submit_fn).parameters.values())

        def _accepts(name: str) -> bool:
            return any(
                parameter.name == name
                or parameter.kind is inspect.Parameter.VAR_KEYWORD
                for parameter in parameters
            )

        submit_kwargs: dict[str, object] = {
            "extra_tags": list(body.extra_tags),
            "alpha": bool(body.alpha),
            "include_ken_burns": bool(body.include_ken_burns),
            "fit_mode": body.fit_mode,
            "site_config": body.site_config,
            "slice_long_videos": bool(body.slice_long_videos),
            "clips_per_video": int(body.clips_per_video),
            "look_effect": body.look_effect,
            "transition_effect": body.transition_effect,
            "default_recipe": body.default_recipe,
            "url_recipes": body.url_recipes,
        }
        if _accepts("labels"):
            submit_kwargs["labels"] = list(body.labels)
        if _accepts("style_variants"):
            submit_kwargs["style_variants"] = list(body.style_variants)
        if _accepts("randomize_styles"):
            submit_kwargs["randomize_styles"] = bool(body.randomize_styles)
        try:
            return cast(
                JobRecord,
                cast(Any, submit_fn)(list(body.urls), **submit_kwargs),
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/ingest/preview-urls", response_model=PreviewUrlsResponse)
    async def preview_ingest_urls(body: PreviewUrlsRequest) -> PreviewUrlsResponse:
        if not body.urls:
            raise HTTPException(status_code=400, detail="urls não pode ser vazia")
        plan = group_urls_for_ingest(
            list(body.urls),
            repo=resolved_repo,
            site_config=body.site_config,
        )
        recipes = list_all_recipes(resolved_repo.list_custom_recipes())
        data = plan.model_dump()
        data["recipes"] = [recipe.model_dump() for recipe in recipes]
        return PreviewUrlsResponse.model_validate(data)

    @app.get("/api/web/session-status")
    async def web_session_status() -> dict[str, object]:
        storage_path = resolved_settings.web_storage_state_path
        user_data_dir = resolved_settings.web_user_data_dir
        return {
            "browser_channel": resolved_settings.web_browser_channel,
            "cdp_configured": bool(resolved_settings.web_cdp_url),
            "user_data_dir_exists": bool(
                user_data_dir is not None and Path(user_data_dir).exists()
            ),
            "storage_state_exists": bool(
                storage_path is not None and Path(storage_path).exists()
            ),
            "headless": bool(resolved_settings.web_headless),
            "default_locale": resolved_settings.web_default_locale,
            "site_default_duration_sec": float(
                resolved_settings.site_default_duration_sec
            ),
            "hint": (
                "Sem sessão salva, sites com login/Cloudflare podem bloquear; "
                "rode 'vf-vault web-login <url>' ou configure "
                "WEB_CDP_URL/WEB_USER_DATA_DIR/WEB_STORAGE_STATE_PATH no .env."
            ),
        }

    @app.post("/api/jobs/slice-entity", status_code=202, response_model=JobRecord)
    async def submit_slice_job(body: JobSliceRequest) -> JobRecord:
        try:
            return resolved_job_manager.submit_slice_entity(
                body.url_or_path,
                body.entity_slug,
                max_clips=int(body.max_clips),
                auto_approve=bool(body.auto_approve),
                fit_mode=body.fit_mode,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/jobs", response_model=list[JobRecord])
    async def list_jobs(limit: int = 20) -> list[JobRecord]:
        try:
            return resolved_job_manager.list_jobs(limit=int(limit))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/jobs/{job_id}", response_model=JobRecord)
    async def get_job(job_id: str) -> JobRecord:
        record = resolved_job_manager.get_job(job_id)
        if record is None:
            raise HTTPException(status_code=404, detail=f"job não encontrado: {job_id}")
        return record

    @app.post("/api/jobs/{job_id}/cancel", response_model=JobRecord)
    async def cancel_job(job_id: str) -> JobRecord:
        record = resolved_job_manager.cancel_job(job_id)
        if record is None:
            raise HTTPException(status_code=404, detail=f"job não encontrado: {job_id}")
        return record

    @app.get("/api/logs", response_model=list[LogEntry])
    async def list_logs(
        level: str | None = Query(default=None),
        job_id: str | None = Query(default=None),
        q: str | None = Query(default=None),
        limit: int = Query(default=200, ge=1, le=2000),
    ) -> list[LogEntry]:
        normalized_level: LogLevel | None = None
        if level is not None and str(level).strip():
            candidate = str(level).strip().upper()
            if candidate not in ("DEBUG", "INFO", "WARNING", "ERROR"):
                raise HTTPException(status_code=400, detail=f"level inválido: {level}")
            normalized_level = cast(LogLevel, candidate)
        return resolved_log_store.query(
            level=normalized_level,
            job_id=job_id,
            q=q,
            limit=int(limit),
        )

    @app.get("/api/logs/export")
    async def export_logs(
        format: str = Query(default="zip"),
        job_id: str | None = Query(default=None),
        level: str | None = Query(default=None),
        include_doctor: bool = Query(default=True),
    ) -> Response:
        normalized_format = str(format).strip().lower()
        if normalized_format not in ("jsonl", "txt", "zip"):
            raise HTTPException(
                status_code=400, detail=f"formato não suportado: {format}"
            )
        normalized_level: LogLevel | None = None
        if level is not None and str(level).strip():
            candidate_level = str(level).strip().upper()
            if candidate_level not in ("DEBUG", "INFO", "WARNING", "ERROR"):
                raise HTTPException(status_code=400, detail=f"level inválido: {level}")
            normalized_level = cast(LogLevel, candidate_level)
        extra_files: dict[str, bytes] = {}
        if normalized_format == "zip":
            stats_dump = redact_secrets(
                resolved_repo.get_stats().model_dump(mode="json")
            )
            extra_files["stats.json"] = json.dumps(
                stats_dump, ensure_ascii=False
            ).encode("utf-8")
            jobs_dump = redact_secrets(
                {
                    "jobs": [
                        job.model_dump(mode="json")
                        for job in resolved_job_manager.list_jobs(limit=50)
                    ]
                }
            )
            extra_files["jobs.json"] = json.dumps(
                jobs_dump, ensure_ascii=False
            ).encode("utf-8")
            if include_doctor:
                doctor_report = await asyncio.to_thread(
                    run_doctor, resolved_settings
                )
                doctor_dump = redact_secrets(
                    doctor_report.model_dump(mode="json")
                )
                extra_files["doctor.json"] = json.dumps(
                    doctor_dump, ensure_ascii=False
                ).encode("utf-8")
        payload, media_type, filename = resolved_log_store.export_bytes(
            cast(ExportFormat, normalized_format),
            job_id=job_id,
            level=normalized_level,
            extra_files=extra_files,
        )
        return Response(
            content=payload,
            media_type=media_type,
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"'
            },
        )

    @app.delete("/api/logs")
    async def clear_logs() -> dict[str, int]:
        cleared = resolved_log_store.clear()
        return {"cleared": int(cleared)}

    @app.post("/api/assets/batch-status", response_model=BatchStatusResult)
    async def batch_status(body: BatchStatusRequest) -> BatchStatusResult:
        asset_ids = list(dict.fromkeys(int(item) for item in body.asset_ids))
        if not asset_ids:
            raise HTTPException(status_code=400, detail="asset_ids não pode ser vazio")
        updated: list[int] = []
        missing: list[int] = []
        for asset_id in asset_ids:
            record = resolved_repo.get_asset(asset_id)
            if record is None:
                missing.append(asset_id)
                continue
            if body.status == "rejected" and body.delete_files:
                files = [record.file_path]
                if record.thumb_path is not None:
                    files.append(record.thumb_path)
                files.append(_preview_proxy_path(resolved_settings, record))
                resolved_repo.delete_asset(asset_id)
                removed_paths: list[str] = []
                for path in files:
                    target = Path(path)
                    if target.exists():
                        with contextlib.suppress(OSError):
                            target.unlink(missing_ok=True)
                        if not target.exists():
                            removed_paths.append(str(target))
                log_event(
                    "INFO",
                    "curation",
                    "asset_batch_status_updated",
                    f"asset #{asset_id} rejeitado e arquivos removidos em lote",
                    details=_verbose_curation_details(
                        record,
                        status_before=record.status,
                        status_after="rejected",
                        deleted_files=bool(removed_paths),
                        deleted_file_paths=removed_paths,
                        batch=True,
                        delete_file=True,
                    ),
                )
            else:
                changed = resolved_repo.set_status(asset_id, body.status)
                log_event(
                    "INFO",
                    "curation",
                    "asset_batch_status_updated",
                    f"status do asset #{asset_id} atualizado em lote",
                    details=_verbose_curation_details(
                        changed,
                        status_before=record.status,
                        status_after=changed.status,
                        deleted_files=False,
                        batch=True,
                    ),
                )
            updated.append(asset_id)
        return BatchStatusResult(updated=updated, missing=missing)

    @app.patch("/api/assets/{asset_id}", response_model=AssetRecord)
    async def patch_asset(asset_id: int, body: AssetMetadataUpdate) -> AssetRecord:
        before = _get_asset_or_404(asset_id)
        try:
            updated = resolved_repo.update_metadata(
                asset_id,
                title=body.title,
                description=body.description,
                bpm=body.bpm,
                musical_key=body.musical_key,
                peak_offset_sec=body.peak_offset_sec,
                creator=body.creator,
                license=body.license,
                license_version=body.license_version,
                attribution_required=body.attribution_required,
            )
        except AssetNotFoundError as exc:
            raise _not_found(asset_id) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        log_event(
            "INFO",
            "curation",
            "asset_metadata_updated",
            f"metadados do asset #{asset_id} atualizados",
            details=_verbose_curation_details(
                updated,
                status_before=before.status,
                status_after=updated.status,
                changed_fields=sorted(body.model_fields_set),
                previous_title=str(before.title),
            ),
        )
        return updated

    @app.post("/api/assets/{asset_id}/status", response_model=AssetRecord)
    async def set_asset_status(
        asset_id: int, body: AssetStatusUpdate
    ) -> AssetRecord:
        before = _get_asset_or_404(asset_id)
        try:
            updated = resolved_repo.set_status(asset_id, body.status)
        except AssetNotFoundError as exc:
            raise _not_found(asset_id) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        log_event(
            "INFO",
            "curation",
            "asset_status_updated",
            f"status do asset #{asset_id} atualizado",
            details=_verbose_curation_details(
                updated,
                status_before=before.status,
                status_after=updated.status,
            ),
        )
        return updated

    @app.delete("/api/assets/{asset_id}")
    async def delete_asset(asset_id: int, delete_file: bool = True) -> dict[str, object]:
        record = _get_asset_or_404(asset_id)
        removed_paths: list[str] = []
        if delete_file:
            targets = [Path(record.file_path)]
            if record.thumb_path is not None:
                targets.append(Path(record.thumb_path))
            targets.append(_preview_proxy_path(resolved_settings, record))
            for target in targets:
                existed = target.exists()
                with contextlib.suppress(OSError):
                    target.unlink(missing_ok=True)
                if existed and not target.exists():
                    removed_paths.append(str(target))
        resolved_repo.delete_asset(asset_id)
        log_event(
            "INFO",
            "curation",
            "asset_deleted",
            f"asset #{asset_id} excluído",
            details=_verbose_curation_details(
                record,
                status_before=record.status,
                status_after="deleted",
                deleted_files=bool(removed_paths),
                deleted_file_paths=removed_paths,
                delete_file=bool(delete_file),
            ),
        )
        return {
            "deleted": True,
            "asset_id": int(asset_id),
            "files_removed": bool(removed_paths),
        }

    @app.post("/api/assets/batch-tags", response_model=BatchTagsResult)
    async def batch_tags(body: BatchTagsRequest) -> BatchTagsResult:
        if not body.asset_ids:
            raise HTTPException(status_code=400, detail="asset_ids não pode ser vazio")
        if not body.add_tags and not body.remove_tags:
            raise HTTPException(
                status_code=400, detail="informe add_tags e/ou remove_tags"
            )
        coerced_add = _coerce_tags(body.add_tags)
        coerced_remove = _coerce_tags(body.remove_tags)
        before_assets = {
            int(asset_id): resolved_repo.get_asset(int(asset_id))
            for asset_id in body.asset_ids
        }
        try:
            result = resolved_repo.batch_update_tags(
                list(body.asset_ids),
                add_tags=coerced_add,
                remove_tags=coerced_remove,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        updated_ids = [int(item) for item in result["updated"]]
        for asset_id in updated_ids:
            after_record = resolved_repo.get_asset(asset_id)
            if after_record is None:
                continue
            before_record = before_assets.get(asset_id)
            added_tags, removed_tags = _tag_diff(
                before_record.tags if before_record is not None else (),
                after_record.tags,
            )
            log_event(
                "INFO",
                "curation",
                "asset_tags_batch_updated",
                f"tags do asset #{asset_id} atualizadas em lote",
                details=_verbose_curation_details(
                    after_record,
                    status_before=(
                        before_record.status
                        if before_record is not None
                        else None
                    ),
                    status_after=after_record.status,
                    added_tags=added_tags,
                    removed_tags=removed_tags,
                    deleted_files=False,
                    batch=True,
                ),
            )
        return BatchTagsResult(
            updated=updated_ids, missing=list(result["missing"])
        )

    @app.get("/api/stats", response_model=StatsResponse)
    async def stats() -> StatsResponse:
        def _build_stats() -> StatsResponse:
            base = resolved_repo.get_stats()
            media_dir = Path(
                resolved_settings.media_dir or (resolved_settings.data_dir / "media")
            )
            sfx_dir = Path(
                resolved_settings.sfx_dir or (resolved_settings.data_dir / "sfx")
            )
            music_dir = Path(
                resolved_settings.music_dir or (resolved_settings.data_dir / "music")
            )
            thumb_dir = Path(
                resolved_settings.thumb_dir or (resolved_settings.data_dir / "thumbs")
            )
            db_size = 0.0
            if resolved_settings.db_path is not None and resolved_settings.db_path.exists():
                db_size = round(resolved_settings.db_path.stat().st_size / 1_000_000.0, 3)
            usage = {
                "media": _directory_size_mb(media_dir),
                "sfx": _directory_size_mb(sfx_dir),
                "music": _directory_size_mb(music_dir),
                "thumbs": _directory_size_mb(thumb_dir),
                "db": db_size,
            }
            usage["total"] = round(sum(usage.values()), 3)
            return StatsResponse(**base.model_dump(), disk_usage_mb=usage)

        return await asyncio.to_thread(_build_stats)

    @app.get("/api/discover", response_model=list[DiscoveredVideo])
    async def discover(
        query: str = "",
        max_results: int = 5,
        min_sec: float = 120.0,
        max_sec: float = 7200.0,
    ) -> list[DiscoveredVideo]:
        if not query.strip() or not (1 <= int(max_results) <= 25):
            raise HTTPException(
                status_code=400,
                detail="query vazia ou max_results fora do intervalo 1..25",
            )
        try:
            return await asyncio.to_thread(
                search_youtube_urls,
                query,
                max_results=int(max_results),
                min_duration_sec=float(min_sec),
                max_duration_sec=float(max_sec),
                cookies_file=resolved_settings.ytdlp_cookies_file,
                js_runtime=resolved_settings.ytdlp_js_runtime,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except (OSError, RuntimeError, VideoExtractionError) as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc

    @app.post("/api/music/search", response_model=list[SearchHit])
    async def search_music(body: MusicSearchRequest) -> list[SearchHit]:
        try:
            search_music_fn = getattr(resolved_engine, "search_music", None)
            hits: list[SearchHit]
            if callable(search_music_fn):
                hits = search_music_fn(
                    body.query,
                    tags=body.tags,
                    prefer_tags=body.prefer_tags,
                    min_bpm=body.min_bpm,
                    max_bpm=body.max_bpm,
                    limit=body.limit,
                    min_score=float(body.min_score),
                    exclude_ids=body.exclude_ids,
                    min_duration_sec=body.min_duration_sec,
                    max_duration_sec=body.max_duration_sec,
                )
            else:
                hits = search_music_lexical(
                    resolved_repo,
                    body.query,
                    tags=body.tags,
                    prefer_tags=body.prefer_tags,
                    min_bpm=body.min_bpm,
                    max_bpm=body.max_bpm,
                    limit=body.limit,
                    status="approved",
                    exclude_ids=body.exclude_ids,
                    min_duration_sec=body.min_duration_sec,
                    max_duration_sec=body.max_duration_sec,
                )
            return hits
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post(
        "/api/music/seed",
        response_model=list[AssetRecord],
        include_in_schema=False,
    )
    async def seed_music(auto_approve: bool = True) -> list[AssetRecord]:
        """Test-only fixture route (explicit opt-in; never auto-run in production)."""
        try:
            return await asyncio.to_thread(
                resolved_music_pipeline.seed_starter_pack, bool(auto_approve)
            )
        except (OSError, RuntimeError) as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc

    @app.post("/api/music/ingest-folder", response_model=BatchIngestReport)
    async def ingest_music_folder(body: MusicFolderRequest) -> BatchIngestReport:
        try:
            return await asyncio.to_thread(
                resolved_music_pipeline.ingest_folder,
                Path(body.folder_path),
                extra_tags=list(body.extra_tags),
                auto_approve=bool(body.auto_approve),
                recursive=bool(body.recursive),
            )
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except (NotADirectoryError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/music/ingest-url", status_code=201, response_model=AssetRecord)
    async def ingest_music_url(body: MusicUrlRequest) -> AssetRecord:
        try:
            return await asyncio.to_thread(
                resolved_music_pipeline.ingest_url,
                body.url,
                start_sec=body.start_sec,
                end_sec=body.end_sec,
                title=body.title,
                description=body.description,
                bpm=body.bpm,
                musical_key=body.musical_key,
                extra_tags=list(body.extra_tags),
                auto_approve=bool(body.auto_approve),
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except (OSError, RuntimeError, VideoExtractionError) as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc

    @app.post("/api/upload/music", status_code=201, response_model=AssetRecord)
    async def upload_music(
        file: Annotated[UploadFile, File()],
        title: str = Form(default=""),
        description: str = Form(default=""),
        tags: str = Form(default=""),
        bpm: str = Form(default=""),
        musical_key: str = Form(default=""),
        auto_approve: bool = Form(default=False),
    ) -> AssetRecord:
        suffix = Path(file.filename or "").suffix.lower()
        if suffix not in SUPPORTED_AUDIO_EXTENSIONS:
            raise HTTPException(
                status_code=400,
                detail=f"extensão de áudio não suportada: {suffix or '<sem extensão>'}",
            )
        bpm_text = str(bpm or "").strip()
        resolved_bpm: float | None = None
        if bpm_text:
            try:
                resolved_bpm = float(bpm_text)
            except ValueError:
                raise HTTPException(
                    status_code=400, detail="bpm inválido: informe número ou deixe vazio"
                ) from None
            if not (30.0 <= float(resolved_bpm) <= 300.0):
                raise HTTPException(status_code=400, detail="bpm fora do intervalo [30, 300]")
        parsed_tags = [part.strip() for part in tags.replace(",", " ").split() if part.strip()]
        validated_tags = _validate_extra_tags(parsed_tags)
        content = await file.read()
        if len(content) > 150 * 1024 * 1024:
            raise HTTPException(status_code=413, detail="arquivo excede 150 MB")
        temp_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                prefix="upload-music-",
                suffix=suffix,
                dir=str(_tmp_dir()),
                delete=False,
            ) as handle:
                handle.write(content)
                temp_path = Path(handle.name)
            return await asyncio.to_thread(
                resolved_music_pipeline.ingest_file,
                temp_path,
                title=title or None,
                description=description,
                bpm=resolved_bpm,
                musical_key=musical_key,
                extra_tags=validated_tags,
                auto_approve=bool(auto_approve),
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except (OSError, RuntimeError) as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc
        finally:
            if temp_path is not None:
                with contextlib.suppress(OSError):
                    temp_path.unlink(missing_ok=True)
            await file.close()

    @app.post("/api/match-script", response_model=MatchPlan)
    async def match_script(body: MatchScriptRequest) -> MatchPlan:
        has_srt = body.srt_content is not None
        has_cues = body.cues is not None
        if has_srt == has_cues:
            raise HTTPException(
                status_code=400,
                detail="informe exatamente um entre srt_content e cues",
            )
        resolved_min_score = (
            resolved_settings.min_search_score
            if body.min_score is None
            else float(body.min_score)
        )

        def _run_match() -> MatchPlan:
            raw_cues = (
                parse_srt(body.srt_content or "")
                if body.srt_content is not None
                else list(body.cues or [])
            )
            windowed = group_cues_into_windows(
                raw_cues,
                min_window_sec=float(body.min_window_sec),
                max_window_sec=float(body.max_window_sec),
            )
            plan = match_cues(
                windowed,
                resolved_engine,
                min_score=resolved_min_score,
                allow_intra_video_reuse=bool(body.allow_intra_video_reuse),
            )
            if body.include_sfx:
                attach_sfx_suggestions(plan, resolved_repo, resolved_engine)
            if body.include_music:
                attach_music_tracks(
                    plan,
                    resolved_repo,
                    resolved_engine,
                    music_query=body.music_query or "ambient tech background",
                    prefer_tags=body.music_prefer_tags,
                )
            return plan

        try:
            return await asyncio.to_thread(_run_match)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post(
        "/api/script/suggest-assets", response_model=ScriptSuggestionReport
    )
    async def suggest_script_assets(
        body: ScriptSuggestRequest,
    ) -> ScriptSuggestionReport:
        if not str(body.script_content or "").strip():
            raise HTTPException(
                status_code=400, detail="script_content não pode ser vazio"
            )

        def _run_suggest() -> ScriptSuggestionReport:
            return suggest_assets_for_script(
                body.script_content,
                resolved_repo,
                resolved_engine,
                max_per_class=int(body.max_per_class),
                min_score=float(body.min_score),
                labels=list(body.labels) or None,
            )

        try:
            return await asyncio.to_thread(_run_suggest)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/preview/tweet")
    async def preview_tweet(body: TweetCardPayload) -> Response:
        try:
            content = await asyncio.to_thread(
                _render_card_preview_bytes,
                "tweet",
                body.model_dump(mode="json"),
                0.5,
                "landscape_16_9",
                bool(body.alpha),
                _wallpapers_dir(),
            )
            return Response(content=content, media_type="image/png")
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except (OSError, RuntimeError) as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc

    @app.post("/api/preview/headline")
    async def preview_headline(body: HeadlineCardPayload) -> Response:
        try:
            content = await asyncio.to_thread(
                _render_card_preview_bytes,
                "headline",
                body.model_dump(mode="json"),
                0.5,
                "landscape_16_9",
                bool(body.alpha),
                _wallpapers_dir(),
            )
            return Response(content=content, media_type="image/png")
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except (OSError, RuntimeError) as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc

    @app.post("/api/preview/quote")
    async def preview_quote(body: QuoteCardPayload) -> Response:
        try:
            content = await asyncio.to_thread(
                _render_card_preview_bytes,
                "quote",
                body.model_dump(mode="json"),
                0.5,
                "landscape_16_9",
                bool(body.alpha),
                _wallpapers_dir(),
            )
            return Response(content=content, media_type="image/png")
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except (OSError, RuntimeError) as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc

    @app.post("/api/ingest/manual-tweet", status_code=201, response_model=AssetRecord)
    async def ingest_manual_tweet(body: ManualTweetRequest) -> AssetRecord:
        validated_tags = _validate_extra_tags(body.extra_tags)
        try:
            return await asyncio.to_thread(
                _render_manual_tweet, body, validated_tags
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except (OSError, RuntimeError) as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc

    @app.post("/api/ingest/headline", status_code=201, response_model=AssetRecord)
    async def ingest_headline(body: ManualHeadlineRequest) -> AssetRecord:
        validated_tags = _validate_extra_tags(body.extra_tags)
        try:
            return await asyncio.to_thread(
                _render_manual_headline, body, validated_tags
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except (OSError, RuntimeError) as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc

    @app.post("/api/ingest/quote", status_code=201, response_model=AssetRecord)
    async def ingest_quote(body: ManualQuoteRequest) -> AssetRecord:
        validated_tags = _validate_extra_tags(body.extra_tags)
        if float(body.duration_sec) <= 0:
            raise HTTPException(status_code=400, detail="duration_sec deve ser > 0")
        try:
            return await asyncio.to_thread(
                _render_manual_quote, body, validated_tags
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except (OSError, RuntimeError) as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc

    def _resolve_card_preset(name: str) -> CardStyleConfig:
        if name in CARD_STYLE_PRESETS:
            return CARD_STYLE_PRESETS[name]
        for record in resolved_repo.list_card_presets():
            if record.name == name:
                return record.style
        raise HTTPException(
            status_code=400, detail=f"style_preset desconhecido: {name!r}"
        )

    def _card_payload_with_preset(
        payload: dict[str, object], style_preset: str | None
    ) -> dict[str, object]:
        merged = dict(payload)
        if style_preset is not None and merged.get("style") is None:
            merged["style"] = _resolve_card_preset(
                style_preset
            ).model_dump(mode="json")
        return merged

    def _render_card_preview_bytes(
        kind: str,
        payload: dict[str, object],
        sample_t: float,
        aspect_preset: AspectPreset,
        alpha: bool | None,
        wallpapers_dir: Path,
    ) -> bytes:
        with tempfile.NamedTemporaryFile(
            prefix="card-preview-",
            suffix=".png",
            dir=str(_tmp_dir()),
            delete=False,
        ) as tmp_handle:
            temp_path = Path(tmp_handle.name)
        try:
            preview_card_png_unified(
                cast(CardKind, kind),
                payload,
                temp_path,
                sample_t=float(sample_t),
                aspect_preset=aspect_preset,
                alpha=alpha,
                wallpapers_dir=wallpapers_dir,
            )
            return temp_path.read_bytes()
        finally:
            with contextlib.suppress(OSError):
                temp_path.unlink(missing_ok=True)

    def _card_title(payload: dict[str, object], kind: str) -> str:
        for key in ("title", "label", "headline", "quote", "text", "author_name"):
            value = payload.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()[:80]
        return f"card-{kind}"

    def _card_alpha_effective(
        kind: str, payload: dict[str, object]
    ) -> bool:
        info = CARD_REGISTRY.get(cast(CardKind, kind))
        if info is not None:
            try:
                validated = info.payload_model.model_validate(payload)
            except Exception:
                validated = None
            if validated is not None:
                style = getattr(validated, "style", None)
                alpha = bool(getattr(validated, "alpha", False))
                if isinstance(style, CardStyleConfig):
                    alpha = alpha or bool(style.alpha)
                    if (
                        style.wallpaper is not None
                        and style.wallpaper.mode == "transparent"
                    ):
                        alpha = True
                return alpha
        style_raw = payload.get("style")
        alpha = bool(
            payload.get("alpha")
            or (isinstance(style_raw, dict) and style_raw.get("alpha"))
        )
        if isinstance(style_raw, dict):
            wallpaper_raw = style_raw.get("wallpaper")
            if (
                isinstance(wallpaper_raw, dict)
                and wallpaper_raw.get("mode") == "transparent"
            ):
                alpha = True
        return alpha

    def _render_card_asset(
        *,
        kind: str,
        payload: dict[str, object],
        duration_sec: float,
        fps: int,
        aspect_preset: AspectPreset,
        validated_tags: Sequence[str],
        labels: Sequence[str] = (),
        auto_approve: bool = False,
    ) -> tuple[AssetRecord, bool]:
        alpha_effective = _card_alpha_effective(kind, payload)
        work_dir = Path(
            tempfile.mkdtemp(prefix="card-generate-", dir=str(_tmp_dir()))
        )
        try:
            suffix = (
                f".{resolved_settings.default_alpha_format}"
                if alpha_effective
                else ".mp4"
            )
            temp_output = work_dir / f"card-{kind}{suffix}"
            render_card(
                cast(CardKind, kind),
                payload,
                temp_output,
                RenderOptions(
                    duration_sec=float(duration_sec),
                    fps=int(fps),
                    alpha=alpha_effective,
                    alpha_format=resolved_settings.default_alpha_format,
                    encoder=resolved_settings.video_encoder,
                ),
                aspect_preset=aspect_preset,
                wallpapers_dir=_wallpapers_dir(),
            )
            uso_tag = "uso:alpha" if alpha_effective else "uso:fullscreen"
            tipo_tag = CARD_REGISTRY[cast(CardKind, kind)].default_tag
            tags = list(dict.fromkeys([tipo_tag, uso_tag, *validated_tags]))
            record = _register_manual_file(
                temp_output,
                f"card-{kind}",
                kind,
                _card_title(payload, kind),
                tags,
                labels=labels,
            )
            if auto_approve and record.status != "approved":
                record = resolved_repo.set_status(record.id, "approved")
            return record, alpha_effective
        finally:
            shutil.rmtree(work_dir, ignore_errors=True)

    def _generate_card(
        body: CardGenerateRequest, validated_tags: list[str]
    ) -> AssetRecord:
        payload = _card_payload_with_preset(body.payload, body.style_preset)
        record, _alpha_effective = _render_card_asset(
            kind=body.kind,
            payload=payload,
            duration_sec=float(body.duration_sec),
            fps=int(body.fps),
            aspect_preset=body.aspect_preset,
            validated_tags=validated_tags,
            auto_approve=bool(body.auto_approve),
        )
        return record

    def _log_card_generated(
        record: AssetRecord,
        *,
        kind: str,
        event: str = "card_generated",
        status_before: object = _UNSET,
        **extra: object,
    ) -> None:
        details = _verbose_curation_details(
            record,
            status_before=status_before,
            status_after=record.status,
            added_tags=list(record.tags),
            removed_tags=[],
            deleted_files=False,
            kind=str(kind),
            **extra,
        )
        log_event(
            "INFO",
            "cards",
            event,
            f"card {kind} gerado: asset #{int(record.id)}",
            details=details,
        )

    @app.get("/api/cards/catalog")
    async def cards_catalog() -> dict[str, object]:
        payload = _bridge_cards_catalog()
        catalog: dict[str, object] = {
            key: value for key, value in payload.items() if key != "ok"
        }
        style_presets = dict(
            cast(Mapping[str, object], catalog.get("style_presets") or {})
        )
        for record in resolved_repo.list_card_presets():
            style = record.style
            style_presets[record.name] = (
                style.model_dump(mode="json")
                if hasattr(style, "model_dump")
                else dict(cast(Mapping[str, object], style))
            )
        catalog["style_presets"] = style_presets
        catalog["presets"] = style_presets
        return catalog

    @app.get("/api/cards/{kind}/schema")
    async def card_schema_endpoint(kind: str) -> dict[str, object]:
        if kind not in CARD_REGISTRY:
            raise HTTPException(
                status_code=404, detail=f"kind de card desconhecido: {kind!r}"
            )
        payload = _bridge_card_schema(kind)
        schema = payload.get("schema")
        if not isinstance(schema, Mapping):
            raise HTTPException(
                status_code=502, detail="schema de card inválido do vf-mograph"
            )
        return dict(schema)

    @app.post("/api/cards/preview")
    async def cards_preview(body: CardPreviewRequest) -> Response:
        try:
            payload = _card_payload_with_preset(
                body.payload, body.style_preset
            )
            content = await asyncio.to_thread(
                _render_card_preview_bytes,
                body.kind,
                payload,
                float(body.sample_t),
                body.aspect_preset,
                body.alpha,
                _wallpapers_dir(),
            )
            return Response(content=content, media_type="image/png")
        except HTTPException:
            raise
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except (OSError, RuntimeError) as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc

    @app.post(
        "/api/cards/generate", status_code=201, response_model=AssetRecord
    )
    async def cards_generate(body: CardGenerateRequest) -> AssetRecord:
        if body.kind not in CARD_REGISTRY:
            raise HTTPException(
                status_code=400, detail=f"kind de card desconhecido: {body.kind!r}"
            )
        validated_tags = _validate_extra_tags(body.extra_tags)
        if float(body.duration_sec) <= 0:
            raise HTTPException(status_code=400, detail="duration_sec deve ser > 0")
        if int(body.fps) not in (24, 25, 30, 50, 60):
            raise HTTPException(
                status_code=400, detail="fps deve ser um de (24, 25, 30, 50, 60)"
            )
        try:
            record = await asyncio.to_thread(
                _generate_card, body, validated_tags
            )
        except HTTPException:
            raise
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except (OSError, RuntimeError) as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc
        _log_card_generated(
            record,
            kind=body.kind,
            event="card_generated",
            status_before=None,
            style_preset=body.style_preset,
            fps=int(body.fps),
            aspect_preset=body.aspect_preset,
            auto_approve=bool(body.auto_approve),
        )
        return record

    @app.post(
        "/api/cards/generate-variants",
        status_code=201,
        response_model=list[AssetRecord],
    )
    async def cards_generate_variants(
        body: CardVariantsRequest,
    ) -> list[AssetRecord]:
        if body.kind not in CARD_REGISTRY:
            raise HTTPException(
                status_code=400,
                detail=f"kind de card desconhecido: {body.kind!r}",
            )
        count = int(body.count)
        if not (1 <= count <= 6):
            raise HTTPException(
                status_code=400, detail="count deve estar entre 1 e 6"
            )
        if float(body.duration_sec) <= 0:
            raise HTTPException(
                status_code=400, detail="duration_sec deve ser > 0"
            )
        if int(body.fps) not in (24, 25, 30, 50, 60):
            raise HTTPException(
                status_code=400,
                detail="fps deve ser um de (24, 25, 30, 50, 60)",
            )
        validated_tags = _validate_extra_tags(body.extra_tags)
        cleaned_labels = _clean_labels(body.labels)
        preset_styles = [
            _resolve_card_preset(name) for name in body.style_presets
        ]

        def _generate_variants_job() -> list[AssetRecord]:
            records: list[AssetRecord] = []
            used_style_keys: set[str] = set()
            for index in range(count):
                style: CardStyleConfig | None = None
                if index < len(preset_styles):
                    style = preset_styles[index]
                elif body.randomize:
                    offset = 0
                    while True:
                        candidate = randomize_card_style(seed=index + offset)
                        candidate_key = candidate.model_dump_json()
                        if candidate_key not in used_style_keys or offset >= 64:
                            style = candidate
                            break
                        offset += 1
                elif preset_styles:
                    style = preset_styles[index % len(preset_styles)]
                payload = dict(body.payload)
                if style is not None:
                    used_style_keys.add(style.model_dump_json())
                    payload["style"] = style.model_dump(mode="json")
                record, _alpha_effective = _render_card_asset(
                    kind=body.kind,
                    payload=payload,
                    duration_sec=float(body.duration_sec),
                    fps=int(body.fps),
                    aspect_preset=body.aspect_preset,
                    validated_tags=validated_tags,
                    labels=cleaned_labels,
                    auto_approve=bool(body.auto_approve),
                )
                records.append(record)
            return records

        try:
            records = await asyncio.to_thread(_generate_variants_job)
        except HTTPException:
            raise
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except (OSError, RuntimeError) as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc
        for record in records:
            _log_card_generated(
                record,
                kind=body.kind,
                event="card_variant_generated",
                status_before=None,
                labels=cleaned_labels,
                randomize=bool(body.randomize),
            )
        if records:
            first = records[0]
            log_event(
                "INFO",
                "cards",
                "card_variants_generated",
                f"{len(records)} variações do card {body.kind} geradas",
                details=_verbose_curation_details(
                    first,
                    status_before=None,
                    status_after=first.status if body.auto_approve else "inbox",
                    added_tags=list(first.tags),
                    removed_tags=[],
                    deleted_files=False,
                    asset_ids=[int(record.id) for record in records],
                    count=len(records),
                    kind=body.kind,
                    style_presets=list(body.style_presets),
                    randomize=bool(body.randomize),
                    labels=cleaned_labels,
                    fps=int(body.fps),
                    duration_sec=float(body.duration_sec),
                    aspect_preset=body.aspect_preset,
                    auto_approve=bool(body.auto_approve),
                ),
            )
        return records

    @app.post(
        "/api/cards/extract-news-meta", response_model=NewsMetadata
    )
    async def extract_news_meta(
        body: ExtractNewsMetaRequest,
    ) -> NewsMetadata:
        try:
            return await asyncio.to_thread(
                extract_news_metadata_from_url, body.url
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except (
            httpx.HTTPError,
            OSError,
            RuntimeError,
        ) as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc

    @app.get("/api/wallpapers")
    async def list_wallpapers_endpoint() -> dict[str, object]:
        directory = _wallpapers_dir()
        presets = [
            {
                "id": name,
                "label": str(preset["label"]),
                "preview_css": str(preset["preview_css"]),
                "color_a": str(preset["color_a"]),
                "color_b": str(preset["color_b"]),
                "angle_deg": float(str(preset["angle_deg"])),
            }
            for name, preset in WALLPAPER_PRESETS.items()
        ]
        images = [
            {
                "name": entry.name,
                "size_bytes": int(entry.stat().st_size),
                "url": f"/wallpapers/{entry.name}",
            }
            for entry in list_saved_wallpapers(directory)
        ]
        return {"presets": presets, "images": images}

    @app.post("/api/wallpapers", status_code=201)
    async def upload_wallpaper_endpoint(
        file: Annotated[UploadFile, File()],
    ) -> dict[str, object]:
        try:
            content = await file.read()
            saved = await asyncio.to_thread(
                save_wallpaper_image,
                _wallpapers_dir(),
                file.filename or "",
                content,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except OSError as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc
        finally:
            await file.close()
        return {
            "name": saved.name,
            "size_bytes": int(saved.stat().st_size),
            "url": f"/wallpapers/{saved.name}",
        }

    @app.delete("/api/wallpapers/{name:path}")
    async def delete_wallpaper_endpoint(name: str) -> dict[str, object]:
        if "/" in name or "\\" in name or ".." in name:
            raise HTTPException(
                status_code=400, detail=f"nome de wallpaper inválido: {name!r}"
            )
        try:
            deleted = delete_wallpaper_image(_wallpapers_dir(), name)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if not deleted:
            raise HTTPException(
                status_code=404, detail=f"wallpaper não encontrado: {name!r}"
            )
        return {"deleted": True, "name": name}

    @app.get("/api/cards/presets", response_model=list[CardPresetRecord])
    async def list_card_presets_endpoint() -> list[CardPresetRecord]:
        builtin = [
            CardPresetRecord(name=name, style=style, builtin=True)
            for name, style in CARD_STYLE_PRESETS.items()
        ]
        return [*builtin, *resolved_repo.list_card_presets()]

    @app.post(
        "/api/cards/presets", status_code=201, response_model=CardPresetRecord
    )
    async def create_card_preset(
        body: CardPresetCreateRequest,
    ) -> CardPresetRecord:
        try:
            return resolved_repo.save_card_preset(body.name, body.style)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.delete("/api/cards/presets/{name}")
    async def delete_card_preset_endpoint(name: str) -> dict[str, object]:
        if name in CARD_STYLE_PRESETS:
            raise HTTPException(
                status_code=400,
                detail=f"não é possível apagar preset built-in: {name!r}",
            )
        try:
            deleted = resolved_repo.delete_card_preset(name)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if not deleted:
            raise HTTPException(
                status_code=404, detail=f"preset não encontrado: {name!r}"
            )
        return {"deleted": True, "name": name}

    @app.post("/api/sfx/search", response_model=list[SearchHit])
    async def search_sfx(body: SfxSearchRequest) -> list[SearchHit]:
        try:
            search_sfx_fn = getattr(resolved_engine, "search_sfx", None)
            hits: list[SearchHit]
            if callable(search_sfx_fn):
                hits = search_sfx_fn(
                    body.query,
                    tags=body.tags,
                    prefer_tags=body.prefer_tags,
                    limit=body.limit,
                    min_score=float(body.min_score),
                    exclude_ids=body.exclude_ids,
                    min_duration_sec=body.min_duration_sec,
                    max_duration_sec=body.max_duration_sec,
                )
            else:
                hits = search_sfx_lexical(
                    resolved_repo,
                    body.query,
                    tags=body.tags,
                    prefer_tags=body.prefer_tags,
                    limit=body.limit,
                    status="approved",
                    exclude_ids=body.exclude_ids,
                    min_duration_sec=body.min_duration_sec,
                    max_duration_sec=body.max_duration_sec,
                )
            return hits
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post(
        "/api/sfx/seed",
        response_model=list[AssetRecord],
        include_in_schema=False,
    )
    async def seed_sfx(auto_approve: bool = True) -> list[AssetRecord]:
        """Test-only fixture route (explicit opt-in; never auto-run in production)."""
        try:
            return await asyncio.to_thread(
                resolved_sfx_pipeline.seed_starter_pack, bool(auto_approve)
            )
        except (OSError, RuntimeError) as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc

    @app.post("/api/sfx/ingest-folder", response_model=BatchIngestReport)
    async def ingest_sfx_folder(body: SfxFolderRequest) -> BatchIngestReport:
        try:
            return await asyncio.to_thread(
                resolved_sfx_pipeline.ingest_folder,
                Path(body.folder_path),
                extra_tags=list(body.extra_tags),
                auto_approve=bool(body.auto_approve),
                recursive=bool(body.recursive),
            )
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except (NotADirectoryError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/sfx/ingest-url", status_code=201, response_model=AssetRecord)
    async def ingest_sfx_url(body: SfxUrlRequest) -> AssetRecord:
        try:
            return await asyncio.to_thread(
                resolved_sfx_pipeline.ingest_url,
                body.url,
                start_sec=body.start_sec,
                end_sec=body.end_sec,
                title=body.title,
                extra_tags=list(body.extra_tags),
                auto_approve=bool(body.auto_approve),
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except (OSError, RuntimeError, VideoExtractionError) as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc

    @app.post("/api/upload/sfx", status_code=201, response_model=AssetRecord)
    async def upload_sfx(
        file: Annotated[UploadFile, File()],
        title: str = Form(default=""),
        description: str = Form(default=""),
        tags: str = Form(default=""),
        auto_approve: bool = Form(default=False),
    ) -> AssetRecord:
        suffix = Path(file.filename or "").suffix.lower()
        if suffix not in SUPPORTED_AUDIO_EXTENSIONS:
            raise HTTPException(
                status_code=400,
                detail=f"extensão de áudio não suportada: {suffix or '<sem extensão>'}",
            )
        content = await file.read()
        if len(content) > 50 * 1024 * 1024:
            raise HTTPException(status_code=413, detail="arquivo excede 50 MB")
        parsed_tags = [part.strip() for part in tags.replace(",", " ").split() if part.strip()]
        validated_tags = _validate_extra_tags(parsed_tags)
        temp_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                prefix="upload-sfx-",
                suffix=suffix,
                dir=str(_tmp_dir()),
                delete=False,
            ) as handle:
                handle.write(content)
                temp_path = Path(handle.name)
            return await asyncio.to_thread(
                resolved_sfx_pipeline.ingest_file,
                temp_path,
                title=title or None,
                description=description,
                extra_tags=validated_tags,
                auto_approve=bool(auto_approve),
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except (OSError, RuntimeError) as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc
        finally:
            if temp_path is not None:
                with contextlib.suppress(OSError):
                    temp_path.unlink(missing_ok=True)
            await file.close()

    @app.post("/api/upload/media", status_code=201, response_model=AssetRecord)
    async def upload_media(
        file: Annotated[UploadFile, File()],
        tags: str = Form(default=""),
        ken_burns: bool = Form(default=True),
        auto_approve: bool = Form(default=False),
        fit_mode: FitMode = _FIT_MODE_FORM,
        motion: KenBurnsMotion = _MOTION_FORM,
        look_effect: VideoLookEffect = _LOOK_FORM,
        transition_effect: VideoTransitionEffect = _TRANSITION_FORM,
    ) -> AssetRecord:
        suffix = Path(file.filename or "").suffix.lower()
        video_exts = {".mp4", ".mov", ".mkv", ".webm"}
        image_exts = {".png", ".jpg", ".jpeg", ".webp"}
        if suffix not in video_exts and suffix not in image_exts:
            raise HTTPException(
                status_code=400, detail=f"extensão de mídia não suportada: {suffix}"
            )
        parsed_tags = [part.strip() for part in tags.replace(",", " ").split() if part.strip()]
        validated_tags = _validate_extra_tags(parsed_tags)
        temp_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                prefix="upload-media-",
                suffix=suffix,
                dir=str(_tmp_dir()),
                delete=False,
            ) as handle:
                temp_path = Path(handle.name)
                total = 0
                while True:
                    chunk = await file.read(1024 * 1024)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > 500 * 1024 * 1024:
                        raise HTTPException(
                            status_code=413, detail="arquivo excede 500 MB"
                        )
                    handle.write(chunk)

            def _process_upload() -> AssetRecord:
                assert temp_path is not None
                work_dir = Path(
                    tempfile.mkdtemp(prefix="upload-media-", dir=str(_tmp_dir()))
                )
                try:
                    normalized_temp = work_dir / "normalized.mp4"
                    if suffix in image_exts:
                        image_to_ken_burns(
                            temp_path,
                            normalized_temp,
                            zoom_end=1.12 if ken_burns else 1.0,
                            encoder=resolved_settings.video_encoder,
                            motion=motion,
                            look_effect=look_effect,
                            transition_effect=transition_effect,
                        )
                    else:
                        normalize_video(
                            temp_path,
                            normalized_temp,
                            encoder=resolved_settings.video_encoder,
                            fit_mode=fit_mode,
                            look_effect=look_effect,
                            transition_effect=transition_effect,
                        )
                    merged_tags = list(
                        dict.fromkeys(
                            ["tipo:footage", "uso:fullscreen", *validated_tags]
                        )
                    )
                    record = _register_manual_file(
                        normalized_temp,
                        Path(file.filename or "media").stem,
                        "video",
                        Path(file.filename or "media").stem,
                        merged_tags,
                    )
                    if auto_approve and record.status != "approved":
                        record = resolved_repo.set_status(record.id, "approved")
                    return record
                finally:
                    shutil.rmtree(work_dir, ignore_errors=True)

            return await asyncio.to_thread(_process_upload)
        except HTTPException:
            raise
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except (OSError, RuntimeError) as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc
        finally:
            if temp_path is not None:
                with contextlib.suppress(OSError):
                    temp_path.unlink(missing_ok=True)
            await file.close()

    @app.post("/api/export/kdenlive-plan")
    async def export_kdenlive_plan(body: ExportKdenlivePlanRequest) -> Response:
        try:
            draft = await asyncio.to_thread(
                export_match_plan_json,
                body.plan,
                project_name=body.project_name,
                aspect_preset=str(body.aspect_preset),
                fps=int(body.fps),
            )
            safe_name = (
                str(body.project_name).replace('"', "_").replace("/", "_").strip()
                or "broll_plan"
            )
            return Response(
                content=json.dumps(
                    draft, ensure_ascii=False, indent=2
                ).encode("utf-8"),
                media_type="application/json",
                headers={
                    "Content-Disposition": f'attachment; filename="{safe_name}.json"'
                },
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except (OSError, RuntimeError) as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc

    # -- labels (pastas) -------------------------------------------------

    @app.get("/api/labels", response_model=list[LabelRecord])
    async def list_labels_endpoint() -> list[LabelRecord]:
        return resolved_repo.list_labels()

    @app.post("/api/labels", status_code=201, response_model=LabelRecord)
    async def create_label_endpoint(body: LabelCreateRequest) -> LabelRecord:
        try:
            return resolved_repo.create_label(
                body.name,
                color=body.color,
                description=body.description,
                slug=body.slug,
                parent_slug=body.parent_slug,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.patch("/api/labels/{slug}", response_model=LabelRecord)
    async def update_label_endpoint(
        slug: str, body: LabelUpdateRequest
    ) -> LabelRecord:
        existing = next(
            (
                item
                for item in resolved_repo.list_labels()
                if item.slug == slug
            ),
            None,
        )
        if existing is None:
            raise HTTPException(
                status_code=404, detail=f"label não encontrada: {slug}"
            )
        try:
            if "parent_slug" in body.model_fields_set:
                return resolved_repo.update_label(
                    slug,
                    name=body.name,
                    color=body.color,
                    description=body.description,
                    parent_slug=body.parent_slug,
                )
            return resolved_repo.update_label(
                slug,
                name=body.name,
                color=body.color,
                description=body.description,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.delete("/api/labels/{slug}")
    async def delete_label_endpoint(slug: str) -> dict[str, object]:
        deleted = resolved_repo.delete_label(slug)
        if not deleted:
            raise HTTPException(
                status_code=404, detail=f"label não encontrada: {slug}"
            )
        return {"deleted": True, "slug": slug}

    @app.put("/api/assets/{asset_id}/labels", response_model=AssetRecord)
    async def replace_asset_labels(
        asset_id: int, body: AssetLabelsUpdate
    ) -> AssetRecord:
        before = _get_asset_or_404(asset_id)
        try:
            updated = resolved_repo.set_asset_labels(asset_id, body.labels)
        except AssetNotFoundError as exc:
            raise _not_found(asset_id) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        added_labels, removed_labels = _tag_diff(before.labels, updated.labels)
        log_event(
            "INFO",
            "curation",
            "asset_labels_updated",
            f"labels do asset #{asset_id} atualizadas",
            details=_curation_details(updated),
        )
        log_event(
            "INFO",
            "curation",
            "asset_labels_updated_verbose",
            f"labels do asset #{asset_id} atualizadas (detalhes completos)",
            details=_verbose_curation_details(
                updated,
                status_before=before.status,
                status_after=updated.status,
                added_labels=added_labels,
                removed_labels=removed_labels,
            ),
        )
        return updated

    @app.post("/api/assets/batch-labels", response_model=BatchUpdateResult)
    async def batch_labels(body: BatchLabelsRequest) -> BatchUpdateResult:
        if not body.asset_ids:
            raise HTTPException(status_code=400, detail="asset_ids não pode ser vazio")
        if not body.add_labels and not body.remove_labels:
            raise HTTPException(
                status_code=400, detail="informe add_labels e/ou remove_labels"
            )
        before_assets = {
            int(asset_id): resolved_repo.get_asset(int(asset_id))
            for asset_id in body.asset_ids
        }
        try:
            result = resolved_repo.batch_update_labels(
                list(body.asset_ids),
                add_labels=list(body.add_labels),
                remove_labels=list(body.remove_labels),
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        for asset_id in [int(item) for item in result.updated]:
            after_record = resolved_repo.get_asset(asset_id)
            if after_record is None:
                continue
            before_record = before_assets.get(asset_id)
            added_labels, removed_labels = _tag_diff(
                before_record.labels if before_record is not None else (),
                after_record.labels,
            )
            log_event(
                "INFO",
                "curation",
                "asset_labels_batch_updated",
                f"labels do asset #{asset_id} atualizadas em lote",
                details=_verbose_curation_details(
                    after_record,
                    status_before=(
                        before_record.status
                        if before_record is not None
                        else None
                    ),
                    status_after=after_record.status,
                    deleted_files=False,
                    batch=True,
                    added_labels=added_labels,
                    removed_labels=removed_labels,
                ),
            )
        return result

    # -- tags por media_type ---------------------------------------------

    @app.get("/api/tags", response_model=list[TagCount])
    async def list_tags_endpoint(
        media_type: str | None = Query(default=None),
    ) -> list[TagCount]:
        resolved_media_type = _parse_media_type_filter(media_type)
        try:
            rows = resolved_repo.list_tags_by_media_type(resolved_media_type)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return [
            TagCount(
                tag=str(item.get("tag", "")),
                count=int(cast(int, item.get("count", 0))),
                media_type=str(item.get("media_type", "")),
            )
            for item in rows
        ]

    @app.get("/api/tags/related")
    async def list_related_tags_endpoint(
        media_type: str | None = Query(default=None),
        tags: Annotated[list[str] | None, Query()] = None,
        limit: Annotated[int, Query(ge=0, le=200)] = 24,
    ) -> list[dict[str, object]]:
        resolved_media_type = _parse_media_type_filter(media_type)
        if resolved_media_type is None:
            raise HTTPException(
                status_code=400, detail="media_type é obrigatório"
            )
        flattened_tags: list[str] = []
        for raw in tags or []:
            for part in str(raw).split(","):
                cleaned = part.strip()
                if cleaned and cleaned not in flattened_tags:
                    flattened_tags.append(cleaned)
        try:
            return resolved_repo.list_related_tags(
                resolved_media_type,
                current_tags=flattened_tags,
                limit=int(limit),
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/tags/rename")
    async def rename_tag_endpoint(body: TagRenameRequest) -> dict[str, int]:
        try:
            old_tag = coerce_tag(body.old_tag)
            new_tag = coerce_tag(body.new_tag)
            updated = resolved_repo.rename_tag(old_tag, new_tag, body.media_type)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"updated": int(updated)}

    @app.delete("/api/tags")
    async def delete_tag_endpoint(
        tag: str,
        media_type: str | None = Query(default=None),
    ) -> dict[str, int]:
        resolved_media_type = _parse_media_type_filter(media_type)
        try:
            normalized = coerce_tag(tag)
            removed = resolved_repo.delete_tag(normalized, resolved_media_type)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"removed": int(removed)}

    # -- imagens & conversão B-roll --------------------------------------

    @app.post(
        "/api/upload/image", status_code=201, response_model=list[AssetRecord]
    )
    async def upload_image(
        file: Annotated[UploadFile, File()],
        tags: str = Form(default=""),
        labels: str = Form(default=""),
        source_url: str = Form(default=""),
        generate_broll: bool = Form(default=False),
        auto_approve: bool = Form(default=False),
    ) -> list[AssetRecord]:
        suffix = Path(file.filename or "").suffix.lower()
        if suffix not in _IMAGE_UPLOAD_EXTENSIONS:
            raise HTTPException(
                status_code=400,
                detail=(
                    "extensão de imagem não suportada: "
                    f"{suffix or '<sem extensão>'}"
                ),
            )
        parsed_tags = [
            part.strip()
            for part in tags.replace(",", " ").split()
            if part.strip()
        ]
        validated_tags = _validate_extra_tags(parsed_tags)
        parsed_labels = [
            part.strip()
            for part in labels.replace(",", " ").replace(";", " ").split()
            if part.strip()
        ]
        temp_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                prefix="upload-image-",
                suffix=suffix,
                dir=str(_tmp_dir()),
                delete=False,
            ) as handle:
                temp_path = Path(handle.name)
                total = 0
                while True:
                    chunk = await file.read(1024 * 1024)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > 100 * 1024 * 1024:
                        raise HTTPException(
                            status_code=413, detail="arquivo excede 100 MB"
                        )
                    handle.write(chunk)
            ingest_image_fn = _ingest_image_file_fn()
            records = await asyncio.to_thread(
                ingest_image_fn,
                temp_path,
                title=Path(file.filename or "image").stem or "image",
                source_url=str(source_url or "").strip() or None,
                extra_tags=validated_tags,
                labels=parsed_labels,
                auto_approve=bool(auto_approve),
                generate_broll=bool(generate_broll),
            )
            return records
        except HTTPException:
            raise
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except (OSError, RuntimeError) as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc
        finally:
            if temp_path is not None:
                with contextlib.suppress(OSError):
                    temp_path.unlink(missing_ok=True)
            await file.close()

    @app.post(
        "/api/assets/{asset_id}/generate-broll",
        status_code=201,
        response_model=AssetRecord,
    )
    async def generate_broll_endpoint(
        asset_id: int,
        body: GenerateBrollRequest | None = None,
    ) -> AssetRecord:
        request = body or GenerateBrollRequest()
        record = _get_asset_or_404(asset_id)
        if record.media_type != "image":
            raise HTTPException(
                status_code=400,
                detail="generate-broll exige um asset de imagem",
            )
        if float(request.duration_sec) <= 0:
            raise HTTPException(
                status_code=400, detail="duration_sec deve ser > 0"
            )
        validated_tags = _validate_extra_tags(request.extra_tags)
        generate_fn = _generate_broll_image_fn()

        def _run_generate_broll() -> Any:
            return _call_with_supported_kwargs(
                generate_fn,
                asset_id,
                motion=request.motion,
                duration_sec=float(request.duration_sec),
                encoder=resolved_settings.video_encoder,
                look_effect=request.look_effect,
                transition_effect=request.transition_effect,
                animation_mode=request.animation_mode,
                wallpaper=request.wallpaper,
                alpha=bool(request.alpha),
                easing=request.easing,
                extra_tags=validated_tags,
                auto_approve=bool(request.auto_approve),
            )

        try:
            created = await asyncio.to_thread(_run_generate_broll)
            return cast(AssetRecord, created)
        except HTTPException:
            raise
        except ValueError as exc:
            detail = str(exc)
            status_code = 404 if "não encontrado" in detail else 400
            raise HTTPException(status_code=status_code, detail=detail) from exc
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except (OSError, RuntimeError) as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc

    # -- templates HTML gerenciados --------------------------------------

    @app.get("/api/templates", response_model=list[HtmlTemplateRecord])
    async def list_templates_endpoint() -> list[HtmlTemplateRecord]:
        return [*_builtin_html_templates(), *resolved_repo.list_html_templates()]

    @app.get("/api/templates/catalog")
    async def templates_catalog_endpoint() -> dict[str, object]:
        catalog_payload = _bridge_cards_catalog()
        raw_cards = catalog_payload.get("cards")
        cards: list[dict[str, object]] = []
        if isinstance(raw_cards, list):
            for raw_card in raw_cards:
                if not isinstance(raw_card, Mapping):
                    continue
                kind = str(raw_card.get("kind") or "").strip()
                if not kind:
                    continue
                schema_payload = _bridge_card_schema(kind)
                schema_raw = schema_payload.get("schema")
                if not isinstance(schema_raw, Mapping):
                    continue
                schema = dict(schema_raw)
                label = str(raw_card.get("label") or kind)
                cards.append(
                    {
                        "id": kind,
                        "slug": kind,
                        "kind": kind,
                        "label": label,
                        "name": label,
                        "description": str(raw_card.get("description") or ""),
                        "schema": schema,
                        "supports": schema.get("supports"),
                    }
                )
        html_templates: list[dict[str, object]] = []
        for template_record in [
            *_builtin_html_templates(),
            *resolved_repo.list_html_templates(),
        ]:
            schema = inspect_html_template_schema(template_record)
            html_templates.append(
                {
                    "id": template_record.slug,
                    "slug": template_record.slug,
                    "label": template_record.name,
                    "name": template_record.name,
                    "description": template_record.description,
                    "schema": schema,
                    "supports": schema["supports"],
                }
            )
        return {"cards": cards, "html_templates": html_templates}

    @app.get("/api/templates/{slug}/schema")
    async def template_schema_endpoint(slug: str) -> dict[str, object]:
        template_record = _get_template_or_404(slug)
        try:
            return inspect_html_template_schema(template_record)
        except FileNotFoundError as exc:
            raise HTTPException(
                status_code=404,
                detail=f"arquivo do template não encontrado: {exc}",
            ) from exc
        except OSError as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc

    @app.get("/api/templates/{slug}")
    async def get_template_endpoint(slug: str) -> dict[str, object]:
        template_record = _get_template_or_404(slug)
        try:
            html_content = read_text_utf8(Path(template_record.file_path))
        except FileNotFoundError as exc:
            raise HTTPException(
                status_code=404,
                detail=f"arquivo do template não encontrado: {exc}",
            ) from exc
        except OSError as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc
        payload = template_record.model_dump(mode="json")
        payload["html_content"] = html_content
        return payload

    @app.get("/api/templates/{slug}/thumb")
    async def template_thumb_endpoint(slug: str) -> Response:
        template_record = _get_template_or_404(slug)
        thumb_path = _template_thumb_path(template_record)
        if not thumb_path.exists():
            try:
                await asyncio.to_thread(
                    preview_managed_template_lorem,
                    template_record,
                    thumb_path,
                    sample_t=0.5,
                    wallpapers_dir=_wallpapers_dir(),
                )
            except HTTPException:
                raise
            except FileNotFoundError as exc:
                raise HTTPException(status_code=404, detail=str(exc)) from exc
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            except (OSError, RuntimeError) as exc:
                raise HTTPException(status_code=500, detail=str(exc)) from exc
        if not thumb_path.exists():
            raise HTTPException(
                status_code=500, detail="falha ao gerar thumbnail do template"
            )
        return FileResponse(thumb_path, media_type="image/png")

    @app.post(
        "/api/templates", status_code=201, response_model=HtmlTemplateRecord
    )
    async def create_template_endpoint(
        body: HtmlTemplateCreateRequest,
    ) -> HtmlTemplateRecord:
        if not str(body.html_content or "").strip():
            raise HTTPException(
                status_code=400, detail="html_content não pode ser vazio"
            )
        validated_tags = _validate_extra_tags(body.tags)
        labels = _clean_labels(body.labels)
        try:
            record = resolved_repo.create_html_template(
                body.name,
                description=body.description,
                slug=body.slug,
                sample_data=body.sample_data,
                default_duration_sec=float(body.default_duration_sec),
                tags=validated_tags,
                labels=labels,
                html_content=body.html_content,
                templates_dir=_templates_dir(),
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        log_event(
            "INFO",
            "templates",
            "template_created",
            f"template HTML criado: {record.slug}",
            details=_template_log_details(
                record,
                status_before=None,
                status_after="created",
                added_tags=list(record.tags),
                deleted_files=False,
                file_path=str(record.file_path),
            ),
        )
        return record

    @app.put("/api/templates/{slug}", response_model=HtmlTemplateRecord)
    async def update_template_endpoint(
        slug: str, body: HtmlTemplateUpdateRequest
    ) -> HtmlTemplateRecord:
        existing = resolved_repo.get_html_template(slug)
        if existing is None:
            if any(item.slug == slug for item in _builtin_html_templates()):
                raise HTTPException(
                    status_code=400,
                    detail=f"template built-in não pode ser alterado: {slug!r}",
                )
            raise HTTPException(
                status_code=404, detail=f"template não encontrado: {slug!r}"
            )
        if body.html_content is not None and not body.html_content.strip():
            raise HTTPException(
                status_code=400, detail="html_content não pode ser vazio"
            )
        tags_to_update: list[str] | None = None
        if body.tags is not None:
            tags_to_update = _validate_extra_tags(body.tags)
        labels_to_update = (
            _clean_labels(body.labels) if body.labels is not None else None
        )
        try:
            updated = resolved_repo.update_html_template(
                slug,
                name=body.name,
                description=body.description,
                sample_data=body.sample_data,
                default_duration_sec=(
                    float(body.default_duration_sec)
                    if body.default_duration_sec is not None
                    else None
                ),
                tags=tags_to_update,
                labels=labels_to_update,
                html_content=body.html_content,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        removed_thumbs = _remove_template_thumbs(slug)
        added_tags, removed_tags = _tag_diff(existing.tags, updated.tags)
        log_event(
            "INFO",
            "templates",
            "template_updated",
            f"template HTML atualizado: {updated.slug}",
            details=_template_log_details(
                updated,
                status_before="exists",
                status_after="updated",
                added_tags=added_tags,
                removed_tags=removed_tags,
                deleted_files=bool(removed_thumbs),
                deleted_file_paths=removed_thumbs,
                changed_fields=sorted(body.model_fields_set),
                file_path=str(updated.file_path),
            ),
        )
        return updated

    @app.delete("/api/templates/{slug}")
    async def delete_template_endpoint(slug: str) -> dict[str, object]:
        existing = resolved_repo.get_html_template(slug)
        if existing is None:
            if any(item.slug == slug for item in _builtin_html_templates()):
                raise HTTPException(
                    status_code=400,
                    detail=f"template built-in não pode ser deletado: {slug!r}",
                )
            raise HTTPException(
                status_code=404, detail=f"template não encontrado: {slug!r}"
            )
        deleted = resolved_repo.delete_html_template(slug)
        removed_paths: list[str] = []
        if deleted:
            html_path = Path(existing.file_path)
            if html_path.exists():
                with contextlib.suppress(OSError):
                    html_path.unlink(missing_ok=True)
                if not html_path.exists():
                    removed_paths.append(str(html_path))
            removed_paths.extend(_remove_template_thumbs(slug))
        log_event(
            "INFO",
            "templates",
            "template_deleted",
            f"template HTML removido: {slug}",
            details=_template_log_details(
                existing,
                status_before="exists",
                status_after="deleted",
                removed_tags=list(existing.tags),
                deleted_files=bool(removed_paths),
                deleted_file_paths=removed_paths,
            ),
        )
        return {"deleted": True, "slug": slug}

    @app.post("/api/templates/{slug}/preview")
    async def preview_template_endpoint(
        slug: str,
        body: HtmlTemplatePreviewRequest | None = None,
    ) -> Response:
        template_record = _get_template_or_404(slug)
        request = body or HtmlTemplatePreviewRequest()
        temp_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                prefix="template-preview-",
                suffix=".png",
                dir=str(_tmp_dir()),
                delete=False,
            ) as handle:
                temp_path = Path(handle.name)
            await asyncio.to_thread(
                preview_managed_template_lorem,
                template_record,
                temp_path,
                sample_data=request.sample_data,
                style=request.style,
                aspect_preset=request.aspect_preset,
                sample_t=float(request.sample_t),
                wallpapers_dir=_wallpapers_dir(),
            )
            return Response(
                content=temp_path.read_bytes(), media_type="image/png"
            )
        except HTTPException:
            raise
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except (OSError, RuntimeError) as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc
        finally:
            if temp_path is not None:
                with contextlib.suppress(OSError):
                    temp_path.unlink(missing_ok=True)

    @app.post(
        "/api/templates/{slug}/render",
        status_code=201,
        response_model=AssetRecord,
    )
    async def render_template_endpoint(
        slug: str,
        body: HtmlTemplateRenderRequest | None = None,
    ) -> AssetRecord:
        template_record = _get_template_or_404(slug)
        request = body or HtmlTemplateRenderRequest()
        if float(request.duration_sec) <= 0:
            raise HTTPException(
                status_code=400, detail="duration_sec deve ser > 0"
            )
        if int(request.fps) not in (24, 25, 30, 50, 60):
            raise HTTPException(
                status_code=400,
                detail="fps deve ser um de (24, 25, 30, 50, 60)",
            )
        validated_tags = _validate_extra_tags(request.extra_tags)
        labels = _clean_labels(request.labels)
        effective_payload: Mapping[str, object] = (
            request.payload
            if request.payload is not None
            else (template_record.sample_data or {})
        )
        effective_style: object = request.style
        if effective_style is None:
            raw_style = effective_payload.get("style")
            effective_style = raw_style if isinstance(raw_style, Mapping) else None
        alpha_effective = _managed_template_effective_alpha(
            effective_payload, effective_style
        )

        def _render_job() -> AssetRecord:
            work_dir = Path(
                tempfile.mkdtemp(
                    prefix="template-render-", dir=str(_tmp_dir())
                )
            )
            try:
                suffix = (
                    f".{resolved_settings.default_alpha_format}"
                    if alpha_effective
                    else ".mp4"
                )
                temp_output = (
                    work_dir / f"template-{template_record.slug}{suffix}"
                )
                render_managed_template(
                    template_record,
                    temp_output,
                    payload=request.payload,
                    style=request.style,
                    options=RenderOptions(
                        duration_sec=float(request.duration_sec),
                        fps=int(request.fps),
                        alpha=alpha_effective,
                        alpha_format=resolved_settings.default_alpha_format,
                        encoder=resolved_settings.video_encoder,
                    ),
                    aspect_preset=request.aspect_preset,
                    wallpapers_dir=_wallpapers_dir(),
                )
                uso_tag = "uso:alpha" if alpha_effective else "uso:fullscreen"
                tags = list(
                    dict.fromkeys(
                        [*template_record.tags, uso_tag, *validated_tags]
                    )
                )
                record = _register_manual_file(
                    temp_output,
                    f"template_{template_record.slug}",
                    "template",
                    template_record.name,
                    tags,
                    source_url=str(request.source_url or "").strip() or None,
                    labels=labels,
                )
                if request.auto_approve and record.status != "approved":
                    record = resolved_repo.set_status(record.id, "approved")
                return record
            finally:
                shutil.rmtree(work_dir, ignore_errors=True)

        try:
            record = await asyncio.to_thread(_render_job)
        except HTTPException:
            raise
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except (OSError, RuntimeError) as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc
        log_event(
            "INFO",
            "templates",
            "template_rendered",
            f"template {slug} renderizado como asset #{int(record.id)}",
            details={
                **_verbose_curation_details(
                    record,
                    status_before=None,
                    status_after=record.status,
                    added_tags=list(record.tags),
                    removed_tags=[],
                    deleted_files=False,
                ),
                "template_slug": slug,
                "labels": labels,
            },
        )
        return record

    # -- receitas customizadas -------------------------------------------

    @app.get("/api/recipes", response_model=list[IngestRecipe])
    async def list_recipes_endpoint() -> list[IngestRecipe]:
        return list_all_recipes(resolved_repo.list_custom_recipes())

    @app.post("/api/recipes", status_code=201, response_model=IngestRecipe)
    async def create_recipe_endpoint(body: RecipeCreateRequest) -> IngestRecipe:
        slug_clean = str(body.slug or "").strip()
        if slug_clean in BUILTIN_RECIPES:
            raise HTTPException(
                status_code=400,
                detail=(
                    "receita built-in não pode ser sobrescrita: "
                    f"{slug_clean!r}"
                ),
            )
        try:
            record = resolved_repo.save_recipe(
                slug_clean,
                body.name,
                description=body.description,
                target_kind=body.target_kind,
                config=body.config,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return IngestRecipe(
            slug=record.slug,
            name=record.name,
            description=record.description,
            target_kind=record.target_kind,
            config=dict(record.config),
        )

    @app.delete("/api/recipes/{slug}")
    async def delete_recipe_endpoint(slug: str) -> dict[str, object]:
        if slug in BUILTIN_RECIPES:
            raise HTTPException(
                status_code=400,
                detail=f"receita built-in não pode ser deletada: {slug!r}",
            )
        deleted = resolved_repo.delete_recipe(slug)
        if not deleted:
            raise HTTPException(
                status_code=404, detail=f"receita não encontrada: {slug!r}"
            )
        return {"deleted": True, "slug": slug}

    @app.get("/media/{asset_id}", include_in_schema=False)
    async def asset_media(asset_id: int, web_preview: bool = False) -> FileResponse:
        record = _get_asset_or_404(asset_id)
        media_path = Path(record.file_path)
        if not media_path.exists():
            raise HTTPException(status_code=404, detail="arquivo de mídia ausente")
        if record.media_type == "image":
            return FileResponse(
                str(media_path),
                media_type=_image_media_type(media_path),
                filename=media_path.name,
            )
        if (
            web_preview
            and record.media_type == "video"
            and media_path.suffix.lower() not in WEB_NATIVE_VIDEO_SUFFIXES
        ):
            try:
                proxy_path = await asyncio.to_thread(
                    _ensure_preview_proxy, resolved_settings, record, media_path
                )
            except (OSError, RuntimeError, ValueError) as exc:
                raise HTTPException(
                    status_code=500,
                    detail=str(exc),
                    headers={"Cache-Control": "no-store"},
                ) from exc
            return FileResponse(str(proxy_path), media_type="video/mp4")
        return FileResponse(
            str(media_path),
            media_type=_media_type(media_path),
            filename=media_path.name,
        )

    @app.get("/wallpapers/{name:path}", include_in_schema=False)
    async def serve_wallpaper(name: str) -> FileResponse:
        if (
            "/" in name
            or "\\" in name
            or ".." in name
            or Path(name).name != name
        ):
            raise HTTPException(
                status_code=400, detail=f"nome de wallpaper inválido: {name!r}"
            )
        directory = _wallpapers_dir()
        candidate = directory / name
        try:
            resolved_candidate = candidate.resolve()
            resolved_root = directory.resolve()
            resolved_candidate.relative_to(resolved_root)
        except (OSError, ValueError) as exc:
            raise HTTPException(
                status_code=400, detail=f"nome de wallpaper inválido: {name!r}"
            ) from exc
        if not resolved_candidate.exists() or not resolved_candidate.is_file():
            raise HTTPException(
                status_code=404, detail=f"wallpaper não encontrado: {name!r}"
            )
        return FileResponse(
            str(resolved_candidate),
            media_type=_media_type(resolved_candidate),
            filename=resolved_candidate.name,
        )

    @app.get("/thumbs/{asset_id}", include_in_schema=False)
    async def asset_thumb(asset_id: int) -> FileResponse:
        record = _get_asset_or_404(asset_id)
        if record.thumb_path is None:
            raise HTTPException(status_code=404, detail="asset sem thumbnail")
        thumb_path = Path(record.thumb_path)
        if not thumb_path.exists():
            raise HTTPException(status_code=404, detail="arquivo de thumbnail ausente")
        thumb_media_type = (
            _image_media_type(thumb_path)
            if record.media_type == "image"
            else _media_type(thumb_path)
        )
        return FileResponse(
            str(thumb_path),
            media_type=thumb_media_type,
            filename=thumb_path.name,
        )

    return app


__all__ = [
    "ApplyWallpaperRequest",
    "AssetLabelsUpdate",
    "AssetMetadataUpdate",
    "AssetStatusUpdate",
    "BatchLabelsRequest",
    "BatchStatusRequest",
    "BatchStatusResult",
    "BatchTagsRequest",
    "BatchTagsResult",
    "CopyTagsRequest",
    "ExportKdenlivePlanRequest",
    "ExtractImagesRequest",
    "ExtractNewsMetaRequest",
    "GenerateBrollRequest",
    "HtmlTemplateCreateRequest",
    "HtmlTemplatePreviewRequest",
    "HtmlTemplateRenderRequest",
    "HtmlTemplateUpdateRequest",
    "IngestRequest",
    "JobSliceRequest",
    "JobsIngestRequest",
    "LabelCreateRequest",
    "LabelUpdateRequest",
    "MusicFolderRequest",
    "MusicSearchRequest",
    "MusicUrlRequest",
    "PreviewUrlsResponse",
    "RecipeCreateRequest",
    "StatsResponse",
    "MaintenanceGcRequest",
    "MaintenanceReindexRequest",
    "ManualHeadlineRequest",
    "ManualQuoteRequest",
    "CardGenerateRequest",
    "CardPresetCreateRequest",
    "CardPreviewRequest",
    "ManualTweetRequest",
    "MatchScriptRequest",
    "ScriptSuggestRequest",
    "SearchRequest",
    "SfxFolderRequest",
    "SfxSearchRequest",
    "SfxUrlRequest",
    "TagCount",
    "TagRenameRequest",
    "TagsUpdate",
    "create_app",
]
