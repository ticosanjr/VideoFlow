"""Orquestrador de ingestão: URL → B-roll normalizado no inbox (+indexação)."""

from __future__ import annotations

import contextlib
import hashlib
import io
import math
import re
import shutil
import tempfile
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, cast
from urllib.parse import urlparse

import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError
from PIL.PngImagePlugin import PngInfo
from pydantic import BaseModel, Field

from vf_vault.cancellation import OperationCancelledError, check_cancelled
from vf_vault.config import Settings
from vf_vault.db import (
    AssetCreate,
    AssetRecord,
    AssetRepository,
    MediaType,
    RecipeRecord,
    format_dhash,
    normalize_tag,
)
from vf_vault.extractors.tweet import (
    TweetData,
    download_image_as_data_uri,
    resolve_tweet_provider,
)
from vf_vault.extractors.video import (
    download_video_section,
    slice_video_into_brolls,
)
from vf_vault.extractors.web import (
    WebCaptureResult,
    WebSessionConfig,
    capture_website,
    capture_website_passages,
)
from vf_vault.extractors.web_utils import (
    canonicalize_url,
    decode_data_uri_to_file,
    is_svg_url,
    normalize_anchor_key,
    parse_text_fragment,
)
from vf_vault.http_utils import build_http_client, clean_source_url, download_with_limit
from vf_vault.io_utils import move_atomic, write_bytes_atomic
from vf_vault.logging_utils import log_event
from vf_vault.media.ffmpeg import (
    FitMode,
    KenBurnsMotion,
    VideoEncoder,
    VideoLookEffect,
    VideoTransitionEffect,
    compute_sha256,
    extract_frames_from_video,
    extract_middle_frame,
    image_to_ken_burns,
    normalize_video,
    probe_media,
)
from vf_vault.media.quality import compute_dhash, hamming_distance
from vf_vault.pipeline.recipes import (
    IngestRecipe,
    apply_recipe_to_ingest_kwargs,
    suggest_recipe_for_url,
)
from vf_vault.pipeline.tagging import infer_smart_tags
from vf_vault.render.renderer import (
    ELEGANT_SITE_PRESETS,
    RenderOptions,
    Site3DPayload,
    SiteCameraPreset,
    SiteRenderConfig,
    TweetCardPayload,
    render_site_3d,
    render_tweet_card,
    resolve_site_wallpaper_payload,
)
from vf_vault.render.styles_config import (
    EasingCurve,
    resolve_aspect_dimensions,
)
from vf_vault.render.wallpapers import WallpaperConfig
from vf_vault.search.embedder import Embedder, SemanticSearchEngine

UrlKind = Literal[
    "tweet",
    "video",
    "social",
    "image",
    "website",
    "data_video",
    "data_image",
]

_IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".webp", ".gif")
_IMAGE_SUFFIX_BY_FORMAT: dict[str, str] = {
    "PNG": ".png",
    "JPEG": ".jpg",
    "WEBP": ".webp",
    "GIF": ".gif",
}

_KEN_BURNS_ROTATION: tuple[KenBurnsMotion, ...] = (
    "zoom_in",
    "pan_left",
    "zoom_out",
    "pan_right",
    "diagonal_kb",
)


class BatchIngestReport(BaseModel):
    """Relatório de ingestão em lote: criados e erros por URL (nunca silenciados)."""

    created: list[AssetRecord] = Field(default_factory=list)
    errors: list[tuple[str, str, str]] = Field(default_factory=list)


def classify_url(url: str) -> UrlKind:
    """Classifica uma URL/data URI em tweet, video, image, website ou data_*."""
    candidate = str(url).strip()
    if not candidate:
        raise ValueError("url vazia")
    if candidate.startswith("data:"):
        mime = candidate[len("data:") :].split(";", 1)[0].strip().lower()
        if mime.startswith("video/"):
            return "data_video"
        if mime.startswith("image/"):
            return "data_image"
        raise ValueError(f"data URI não suportada (MIME: {mime or '<vazio>'})")
    parsed = urlparse(candidate)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError(f"URL inválida (esperado http/https): {url!r}")
    host = parsed.hostname.lower()
    for prefix in ("www.", "m.", "mobile."):
        if host.startswith(prefix):
            host = host[len(prefix) :]
            break
    path = parsed.path or ""
    if host in ("x.com", "twitter.com") and "/status/" in path:
        return "tweet"
    if host in ("instagram.com", "instagr.am"):
        return "social"
    if host in ("youtube.com", "youtu.be", "facebook.com", "fb.watch"):
        return "video"
    if path.lower().endswith(_IMAGE_EXTENSIONS):
        return "image"
    return "website"


UrlPlanAction = Literal["create", "reuse_db", "dedup_batch", "invalid"]

_GROUP_ORDER: tuple[tuple[str, str], ...] = (
    ("video", "Vídeos (YouTube / Facebook)"),
    ("social", "Redes Sociais (Instagram)"),
    ("website", "Sites & Artigos"),
    ("tweet", "Tweets (X)"),
    ("image", "Imagens Diretas"),
    ("data_video", "Vídeos Embutidos"),
    ("data_image", "Imagens Embutidas"),
    ("invalid", "Links Inválidos"),
)


class UrlGroupItem(BaseModel):
    """Decisão planejada para uma URL dentro de um lote."""

    index: int
    raw_url: str
    kind: str
    canonical_url: str = ""
    highlight_text: str | None = None
    anchor_key: str = ""
    host: str = ""
    action: UrlPlanAction
    existing_asset_id: int | None = None
    reason: str = ""
    suggested_recipe: str = ""


class UrlGroupBucket(BaseModel):
    """Grupo de URLs do mesmo tipo com contagens do plano."""

    kind: str
    label: str
    total: int = 0
    to_create: int = 0
    to_reuse: int = 0
    dedup_in_batch: int = 0
    items: list[UrlGroupItem] = Field(default_factory=list)


class UrlGroupingPlan(BaseModel):
    """Plano completo de agrupamento/deduplicação de um lote de URLs."""

    total_urls: int
    to_create: int = 0
    to_reuse_db: int = 0
    dedup_in_batch: int = 0
    invalid_count: int = 0
    unique_web_pages: int = 0
    is_static_anchored_mode: bool = False
    groups: list[UrlGroupBucket] = Field(default_factory=list)


def is_static_site_mode(site_config: SiteRenderConfig) -> bool:
    """True quando o site é gerado estático (sem animação ou preset estático/plano)."""
    return not site_config.animated or site_config.camera_preset in ("static", "flat")


def should_dedup_by_anchor(site_config: SiteRenderConfig) -> bool:
    """Decide se âncoras ``#:~:text=`` distintas geram B-rolls separados."""
    mode = site_config.dedup_mode
    if mode == "per_anchor":
        return True
    if mode == "static_anchors_only":
        return is_static_site_mode(site_config)
    if mode == "per_page":
        return False
    raise ValueError(f"dedup_mode inválido: {mode!r}")


def _safe_canonical(raw_url: str) -> str:
    try:
        return canonicalize_url(raw_url)
    except ValueError:
        return str(raw_url).strip()


def _resolve_auto_rotate_preset(canonical_url: str) -> SiteCameraPreset:
    digest = hashlib.sha256(str(canonical_url).encode("utf-8")).digest()
    index = int.from_bytes(digest[:4], "big") % len(ELEGANT_SITE_PRESETS)
    return ELEGANT_SITE_PRESETS[index]


def _plan_dedup_key(
    kind: str, canonical_url: str, anchor_key: str, *, anchored: bool
) -> tuple[str, str, str]:
    return (kind, canonical_url, anchor_key if anchored else "")


def group_urls_for_ingest(
    urls: Sequence[str],
    repo: AssetRepository | None = None,
    site_config: SiteRenderConfig | None = None,
) -> UrlGroupingPlan:
    """Agrupa URLs por tipo e prevê criação/reúso/dedupe conforme a regra v0.9."""
    config = site_config if site_config is not None else SiteRenderConfig()
    static_mode = is_static_site_mode(config)
    dedup_by_anchor = should_dedup_by_anchor(config)
    buckets: dict[str, UrlGroupBucket] = {
        kind: UrlGroupBucket(kind=kind, label=label) for kind, label in _GROUP_ORDER
    }
    seen_keys: dict[tuple[str, str, str], int | None] = {}
    web_pages: set[str] = set()
    url_list = [str(url) for url in urls]
    for index, raw_url in enumerate(url_list):
        try:
            kind: str = classify_url(raw_url)
        except ValueError:
            item = UrlGroupItem(
                index=index,
                raw_url=raw_url,
                kind="invalid",
                host=urlparse(raw_url).hostname or "",
                action="invalid",
                reason="URL/data URI inválida",
            )
            bucket = buckets["invalid"]
            bucket.total += 1
            bucket.items.append(item)
            continue
        canonical_url = _safe_canonical(raw_url)
        highlight_text: str | None = None
        anchor_key = ""
        if kind == "website":
            _base_url, highlight_text = parse_text_fragment(raw_url)
            if config.enable_highlight:
                anchor_key = normalize_anchor_key(highlight_text)
            if canonical_url:
                web_pages.add(canonical_url)
        anchored = bool(kind == "website" and dedup_by_anchor and anchor_key)
        existing_id: int | None = None
        if repo is not None and canonical_url:
            existing = None
            if anchored:
                existing = repo.find_by_canonical_url(
                    canonical_url, anchor_key=anchor_key
                )
            elif kind in ("website", "video", "tweet"):
                existing = repo.find_by_canonical_url(
                    canonical_url, anchor_key=None
                )
            if existing is not None:
                existing_id = int(existing.id)
        dedup_key = _plan_dedup_key(
            kind, canonical_url, anchor_key, anchored=anchored
        )
        if existing_id is not None:
            action: UrlPlanAction = "reuse_db"
            reason = "página já gerada (canônica no banco)"
        elif dedup_key in seen_keys:
            action = "dedup_batch"
            existing_id = seen_keys[dedup_key]
            reason = "duplicada no lote (mesma página/âncora)"
        else:
            action = "create"
            reason = "nova ingestão"
            seen_keys[dedup_key] = None
        item = UrlGroupItem(
            index=index,
            raw_url=raw_url,
            kind=kind,
            canonical_url=canonical_url,
            highlight_text=highlight_text,
            anchor_key=anchor_key,
            host=urlparse(raw_url).hostname or "",
            action=action,
            existing_asset_id=existing_id,
            reason=reason,
            suggested_recipe=suggest_recipe_for_url(raw_url),
        )
        bucket = buckets[kind]
        bucket.total += 1
        if action == "create":
            bucket.to_create += 1
        elif action == "reuse_db":
            bucket.to_reuse += 1
        elif action == "dedup_batch":
            bucket.dedup_in_batch += 1
        bucket.items.append(item)
    groups = [buckets[kind] for kind, _label in _GROUP_ORDER]
    return UrlGroupingPlan(
        total_urls=len(url_list),
        to_create=sum(bucket.to_create for bucket in groups),
        to_reuse_db=sum(bucket.to_reuse for bucket in groups),
        dedup_in_batch=sum(bucket.dedup_in_batch for bucket in groups),
        invalid_count=buckets["invalid"].total,
        unique_web_pages=len(web_pages),
        is_static_anchored_mode=static_mode,
        groups=groups,
    )


def _slugify(value: str, fallback: str = "asset") -> str:
    slug = re.sub(r"[^A-Za-z0-9]+", "-", str(value)).strip("-").lower()
    return slug[:80] or fallback


def _merged_tags(mandatory: Sequence[str], extra_tags: Sequence[str]) -> list[str]:
    merged = [normalize_tag(tag) for tag in mandatory]
    merged.extend(normalize_tag(tag) for tag in extra_tags)
    return list(dict.fromkeys(merged))


def _custom_recipes(pipeline: IngestPipeline) -> list[RecipeRecord]:
    repo_obj = getattr(pipeline, "repo", None)
    lister = getattr(repo_obj, "list_custom_recipes", None)
    if not callable(lister):
        return []
    return list(lister())


def _validate_max_duplicate_sim(value: float | None) -> None:
    if value is None:
        return
    if isinstance(value, bool) or not (0.0 < float(value) <= 1.0):
        raise ValueError("max_duplicate_sim deve estar no intervalo (0.0, 1.0]")


def _validate_max_dhash_distance(value: int | None) -> None:
    if value is None:
        return
    if isinstance(value, bool) or int(value) < 0:
        raise ValueError("max_dhash_distance deve ser >= 0")


def _validate_positive_finite(value: float, name: str) -> None:
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} deve ser finito e > 0") from exc
    if not math.isfinite(number) or number <= 0.0:
        raise ValueError(f"{name} deve ser finito e > 0")


def _reject_image_content_type(content_type: str) -> bool:
    lowered = str(content_type or "").strip().casefold()
    return lowered.startswith("text/") or lowered.startswith("image/svg")


def _reject_video_content_type(content_type: str) -> bool:
    lowered = str(content_type or "").strip().casefold()
    return lowered.startswith("text/") or lowered.startswith("application/json")


def _download_media_to_work_dir(
    url: str,
    destination: Path,
    *,
    max_bytes: int,
    timeout: float = 30.0,
    reject_content_type: Callable[[str], bool] | None = None,
) -> str:
    """Baixa mídia para o diretório temporário validando status/tipo/tamanho."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    try:
        with (
            build_http_client(timeout=timeout) as client,
            client.stream("GET", url, follow_redirects=True) as response,
        ):
            response.raise_for_status()
            length_header = response.headers.get("content-length")
            if length_header is not None:
                try:
                    declared_length = int(length_header)
                except (TypeError, ValueError):
                    declared_length = None
                if declared_length is not None and declared_length > int(max_bytes):
                    raise ValueError(
                        f"download excede {int(max_bytes)} bytes: {url}"
                    )
            content_type = str(
                response.headers.get("content-type", "") or ""
            )
            if reject_content_type is not None and reject_content_type(
                content_type
            ):
                raise ValueError(
                    f"Content-Type rejeitado para {url}: "
                    f"{content_type or '<vazio>'}"
                )
            total = 0
            with destination.open("wb") as handle:
                for chunk in response.iter_bytes():
                    if not chunk:
                        continue
                    total += len(chunk)
                    if total > int(max_bytes):
                        raise ValueError(
                            f"download excede {int(max_bytes)} bytes: {url}"
                        )
                    handle.write(chunk)
            if total <= 0:
                raise ValueError(f"download vazio: {url}")
            return content_type
    except Exception:
        with contextlib.suppress(OSError):
            destination.unlink(missing_ok=True)
        raise


def _validated_image_suffix(path: Path) -> str:
    try:
        with Image.open(path) as probe:
            image_format = str(probe.format or "").upper()
            probe.load()
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise ValueError(f"imagem inválida: {path}: {exc}") from exc
    suffix = _IMAGE_SUFFIX_BY_FORMAT.get(image_format)
    if suffix is None:
        raise ValueError(
            f"formato de imagem não suportado: {image_format or '<vazio>'}"
        )
    return suffix


def _download_primary_image_to_work_dir(
    primary_url: str, work_dir: Path
) -> Path:
    image_dir = work_dir / "primary_image"
    image_dir.mkdir(parents=True, exist_ok=True)
    raw_path = image_dir / "primary_image"
    _download_media_to_work_dir(
        primary_url,
        raw_path,
        max_bytes=15 * 1024 * 1024,
        reject_content_type=_reject_image_content_type,
    )
    try:
        suffix = _validated_image_suffix(raw_path)
    except Exception:
        with contextlib.suppress(OSError):
            raw_path.unlink(missing_ok=True)
        raise
    target = image_dir / f"primary_image{suffix}"
    move_atomic(raw_path, target)
    return target


def _download_embedded_video_to_work_dir(
    embedded_url: str,
    work_dir: Path,
    *,
    index: int,
    encoder: VideoEncoder,
) -> Path:
    raw_path = work_dir / "embedded_raw.mp4"
    normalized_path = work_dir / f"embedded_normalized_{index}.mp4"
    try:
        _download_media_to_work_dir(
            embedded_url,
            raw_path,
            max_bytes=40 * 1024 * 1024,
            reject_content_type=_reject_video_content_type,
        )
        probe_media(raw_path)
        normalize_video(raw_path, normalized_path, encoder=encoder)
        return normalized_path
    finally:
        with contextlib.suppress(OSError):
            raw_path.unlink(missing_ok=True)


@dataclass(frozen=True)
class _WebsiteIngestContext:
    resolved_site_config: SiteRenderConfig
    resolved_session: WebSessionConfig
    resolved_wallpaper_model: WallpaperConfig | None
    base_url: str
    effective_highlight: str | None
    canonical_url: str
    anchor_key: str
    anchored: bool


class IngestPipeline:
    """Converte URLs (X, YouTube/Facebook, sites) em assets no inbox."""

    def __init__(
        self,
        settings: Settings,
        repo: AssetRepository,
        embedder: Embedder | None = None,
    ) -> None:
        self.settings = settings
        self.repo = repo
        self.embedder = embedder
        self._local = threading.local()
        self.settings.ensure_dirs()

    # -- reúso (deduplicação por URL canônica) --------------------------------

    def _reset_reused_ids(self) -> None:
        self._local.reused_ids = []

    def _mark_reused(self, record: AssetRecord) -> None:
        current: list[int] = list(getattr(self._local, "reused_ids", []) or [])
        if int(record.id) not in current:
            current.append(int(record.id))
        self._local.reused_ids = current

    def last_reused_ids(self) -> list[int]:
        """IDs reutilizados (sem nova captura/render) na última ingestão desta thread."""
        return [int(item) for item in (getattr(self._local, "reused_ids", []) or [])]

    def _reuse_record(
        self, record: AssetRecord, canonical_url: str
    ) -> list[AssetRecord]:
        self._mark_reused(record)
        log_event(
            "INFO",
            "ingest",
            "ingest_reused",
            f"reúso do asset {int(record.id)} ({canonical_url})",
            url=record.source_url,
            canonical_url=canonical_url,
            stage="dedupe",
            details={"asset_id": int(record.id)},
        )
        return [record]

    def _existing_tags_for(self, media_type: MediaType) -> list[str]:
        lister = getattr(self.repo, "list_tags_by_media_type", None)
        if not callable(lister):
            return []
        rows = lister(media_type)
        tags: list[str] = []
        for row in rows:
            if isinstance(row, dict):
                tag = str(row.get("tag", "") or "").strip()
            else:
                tag = str(getattr(row, "tag", "") or "").strip()
            if tag and tag not in tags:
                tags.append(tag)
        return tags

    # -- registro ----------------------------------------------------------

    def _find_visual_duplicate(
        self, candidate: Path | np.ndarray, max_duplicate_sim: float = 0.95
    ) -> int | None:
        """Maior similaridade (mesmo modelo) em inbox/approved, se >= limiar."""
        _validate_max_duplicate_sim(float(max_duplicate_sim))
        if self.embedder is None:
            return None
        if isinstance(candidate, np.ndarray):
            vector = np.asarray(candidate, dtype=np.float32).reshape(-1)
        else:
            vector = np.asarray(
                self.embedder.embed_image(Path(candidate)), dtype=np.float32
            ).reshape(-1)
        norm = float(np.linalg.norm(vector))
        if norm > 0:
            vector = (vector / norm).astype(np.float32)
        asset_ids: list[int] = []
        buffers: list[bytes] = []
        model_id = self.embedder.model_id
        vector_size = vector.size
        expected_bytes = vector_size * 4
        for status in ("inbox", "approved"):
            for row in self.repo.load_embeddings(status=status, media_type="video"):
                if row.model_id != model_id:
                    continue
                if int(row.dim) != vector_size:
                    continue
                if len(row.vector) != expected_bytes:
                    continue
                asset_ids.append(int(row.asset_id))
                buffers.append(row.vector)
        if not asset_ids:
            return None
        matrix = np.frombuffer(
            b"".join(buffers), dtype=np.float32
        ).reshape(len(asset_ids), vector_size)
        norms = np.sqrt(np.einsum("ij,ij->i", matrix, matrix))
        sims = np.einsum("ij,j->i", matrix, vector)
        np.divide(sims, norms, out=sims, where=norms > 0.0)
        best_idx = int(np.argmax(sims))
        if float(sims[best_idx]) >= float(max_duplicate_sim):
            return asset_ids[best_idx]
        return None

    def _register_file(
        self,
        *,
        temp_file: Path,
        stem_hint: str,
        source_url: str | None,
        source_type: str,
        title: str,
        tags: Sequence[str],
        max_duplicate_sim: float | None = None,
        max_dhash_distance: int | None = None,
        creator: str = "",
        license: str = "local_curated",
        canonical_url: str = "",
        anchor_key: str = "",
        media_type: MediaType = "video",
        parent_asset_id: int | None = None,
        labels: Sequence[str] = (),
        description: str = "",
    ) -> AssetRecord:
        source_temp = Path(temp_file)
        if not source_temp.exists():
            raise FileNotFoundError(f"arquivo temporário não encontrado: {source_temp}")
        sha256 = compute_sha256(source_temp)
        existing = self.repo.get_by_sha256(sha256)
        if existing is not None:
            source_temp.unlink(missing_ok=True)
            self._mark_reused(existing)
            return existing

        self.settings.ensure_dirs()
        media_dir = Path(self.settings.media_dir or (self.settings.data_dir / "media"))
        thumb_dir = Path(self.settings.thumb_dir or (self.settings.data_dir / "thumbs"))
        suffix = source_temp.suffix.lower() or ".mp4"
        stem = f"{_slugify(stem_hint)}_{sha256[:12]}"
        final_path = media_dir / f"{stem}{suffix}"
        move_atomic(source_temp, final_path)

        info = probe_media(final_path)
        thumb_path = thumb_dir / f"{stem}.png"
        extract_middle_frame(
            final_path, thumb_path, duration_sec=float(info.duration_sec)
        )
        candidate_dhash = compute_dhash(thumb_path)
        candidate_dhash_hex = format_dhash(candidate_dhash)
        if max_dhash_distance is not None and media_type == "video":
            for existing_id, existing_hash in self.repo.list_dhashes(
                media_type="video", statuses=("inbox", "approved")
            ):
                if (
                    hamming_distance(candidate_dhash, existing_hash)
                    <= int(max_dhash_distance)
                ):
                    existing_record = self.repo.get_asset(existing_id)
                    if existing_record is not None:
                        with contextlib.suppress(OSError):
                            final_path.unlink(missing_ok=True)
                        with contextlib.suppress(OSError):
                            thumb_path.unlink(missing_ok=True)
                        self._mark_reused(existing_record)
                        return existing_record
        if (
            media_type == "video"
            and self.embedder is not None
            and max_duplicate_sim is not None
        ):
            duplicate_id = self._find_visual_duplicate(
                thumb_path, float(max_duplicate_sim)
            )
            if duplicate_id is not None:
                existing_record = self.repo.get_asset(duplicate_id)
                if existing_record is not None:
                    with contextlib.suppress(OSError):
                        final_path.unlink(missing_ok=True)
                    with contextlib.suppress(OSError):
                        thumb_path.unlink(missing_ok=True)
                    self._mark_reused(existing_record)
                    return existing_record
        inferred_tags = infer_smart_tags(
            media_type=media_type,
            title=title or "",
            description=description,
            source_url=source_url,
            source_type=source_type,
            file_path=final_path,
            width=int(info.width),
            height=int(info.height),
            has_alpha=bool(info.has_alpha),
            duration_sec=float(info.duration_sec),
            existing_tags=self._existing_tags_for(media_type),
        )
        merged_tags = _merged_tags([*list(tags), *inferred_tags], [])
        payload = AssetCreate(
            file_path=final_path,
            sha256=sha256,
            thumb_path=thumb_path,
            source_url=clean_source_url(source_url) or None,
            canonical_url=str(canonical_url or ""),
            anchor_key=str(anchor_key or ""),
            creator=creator,
            license=license,
            source_type=source_type,
            duration_sec=float(info.duration_sec),
            width=int(info.width),
            height=int(info.height),
            has_alpha=bool(info.has_alpha),
            status="inbox",
            title=title or "",
            media_type=media_type,
            parent_asset_id=parent_asset_id,
            labels=list(labels),
            description=description,
            dhash=candidate_dhash_hex,
        )
        record = self.repo.create_asset(payload, tags=list(merged_tags))
        log_event(
            "INFO",
            "ingest",
            "asset_created",
            f"asset criado #{record.id} ({record.media_type})",
            url=record.source_url,
            canonical_url=record.canonical_url or None,
            stage="register",
            details={
                "asset_id": int(record.id),
                "media_type": record.media_type,
                "title": record.title,
                "source_type": record.source_type,
                "source_url": record.source_url,
                "tags": list(record.tags),
                "labels": list(record.labels),
                "parent_asset_id": record.parent_asset_id,
                "duration_sec": float(record.duration_sec),
                "width": int(record.width),
                "height": int(record.height),
                "has_alpha": bool(record.has_alpha),
            },
        )
        if self.embedder is not None:
            SemanticSearchEngine(self.repo, self.embedder).index_asset(record.id)
        return record

    def ingest_image_file(
        self,
        image_path: Path,
        *,
        title: str = "",
        description: str = "",
        source_url: str | None = None,
        extra_tags: Sequence[str] = (),
        labels: Sequence[str] = (),
        auto_approve: bool = False,
        generate_broll: bool = False,
        motion: KenBurnsMotion = "zoom_in",
        duration_sec: float = 5.0,
        look_effect: VideoLookEffect = "none",
        transition_effect: VideoTransitionEffect = "none",
        parent_asset_id: int | None = None,
    ) -> list[AssetRecord]:
        """Registra imagem real como ``media_type='image'`` (opcionalmente gera B-roll)."""
        _validate_positive_finite(duration_sec, "duration_sec")
        source = Path(image_path)
        if not source.exists():
            raise FileNotFoundError(f"imagem não encontrada: {source}")
        validated_extra = _merged_tags([], list(extra_tags))
        try:
            with Image.open(source) as probe:
                probe.verify()
            with Image.open(source) as probe:
                probe.load()
                width, height = int(probe.size[0]), int(probe.size[1])
                image_format = str(probe.format or "PNG").upper()
                thumb_image = ImageOps.exif_transpose(probe).convert("RGB")
        except (UnidentifiedImageError, OSError, ValueError) as exc:
            raise ValueError(f"imagem inválida: {source}: {exc}") from exc
        source_suffix = source.suffix.lower()
        suffix = (
            source_suffix
            if source_suffix in _IMAGE_EXTENSIONS
            else _IMAGE_SUFFIX_BY_FORMAT.get(image_format, ".png")
        )
        sha256 = compute_sha256(source)
        existing = self.repo.get_by_sha256(sha256)
        if existing is not None:
            self._mark_reused(existing)
            return [existing]
        resolved_title = (title or "").strip() or source.stem or "image"
        stem = f"{_slugify(resolved_title, fallback='image')}_{sha256[:12]}"
        images_root = Path(
            self.settings.images_dir or (self.settings.data_dir / "images")
        )
        images_root.mkdir(parents=True, exist_ok=True)
        final_path = images_root / f"{stem}{suffix}"
        write_bytes_atomic(final_path, source.read_bytes())
        thumb_root = Path(
            self.settings.thumb_dir or (self.settings.data_dir / "thumbs")
        )
        thumb_root.mkdir(parents=True, exist_ok=True)
        thumb_path = thumb_root / f"{stem}.png"
        thumb_image.thumbnail((512, 512))
        thumb_buffer = io.BytesIO()
        thumb_image.save(thumb_buffer, format="PNG")
        write_bytes_atomic(thumb_path, thumb_buffer.getvalue())
        candidate_dhash_hex = format_dhash(compute_dhash(thumb_path))
        inferred_tags = infer_smart_tags(
            media_type="image",
            title=resolved_title,
            description=description,
            source_url=source_url,
            source_type="image",
            file_path=final_path,
            width=width,
            height=height,
            existing_tags=self._existing_tags_for("image"),
        )
        merged_tags = _merged_tags(inferred_tags, validated_extra)
        payload = AssetCreate(
            file_path=final_path,
            sha256=sha256,
            thumb_path=thumb_path,
            source_url=clean_source_url(source_url) or None,
            source_type="image",
            duration_sec=0.0,
            width=width,
            height=height,
            has_alpha=False,
            status="approved" if auto_approve else "inbox",
            title=resolved_title,
            media_type="image",
            description=description,
            labels=list(labels),
            parent_asset_id=parent_asset_id,
            dhash=candidate_dhash_hex,
        )
        try:
            record = self.repo.create_asset(payload, tags=merged_tags)
        except Exception:
            with contextlib.suppress(OSError):
                final_path.unlink(missing_ok=True)
            with contextlib.suppress(OSError):
                thumb_path.unlink(missing_ok=True)
            raise
        log_event(
            "INFO",
            "ingest",
            "asset_created",
            f"asset criado #{record.id} (image)",
            url=record.source_url,
            stage="register",
            details={
                "asset_id": int(record.id),
                "media_type": record.media_type,
                "title": record.title,
                "source_type": record.source_type,
                "source_url": record.source_url,
                "tags": list(record.tags),
                "labels": list(record.labels),
                "parent_asset_id": record.parent_asset_id,
                "width": int(record.width),
                "height": int(record.height),
                "duration_sec": float(record.duration_sec),
            },
        )
        if self.embedder is not None:
            SemanticSearchEngine(self.repo, self.embedder).index_asset(record.id)
        if not generate_broll:
            return [record]
        child = self.generate_broll_from_image(
            record.id,
            motion=motion,
            duration_sec=float(duration_sec),
            encoder=self.settings.video_encoder,
            look_effect=look_effect,
            transition_effect=transition_effect,
            extra_tags=list(extra_tags),
            auto_approve=auto_approve,
        )
        return [record, child]

    def generate_broll_from_image(
        self,
        image_asset_id: int,
        *,
        motion: KenBurnsMotion = "zoom_in",
        duration_sec: float = 5.0,
        encoder: VideoEncoder | None = None,
        look_effect: VideoLookEffect = "none",
        transition_effect: VideoTransitionEffect = "none",
        animation_mode: Literal[
            "ken_burns", "3d_orbit", "3d_tilt", "3d_zoom"
        ] = "ken_burns",
        wallpaper: WallpaperConfig | None = None,
        alpha: bool = False,
        easing: EasingCurve = "slow_fast_slow",
        extra_tags: Sequence[str] = (),
        auto_approve: bool = False,
    ) -> AssetRecord:
        """Gera B-roll ``video`` filho de um asset ``image`` sem destruir o original."""
        _validate_positive_finite(duration_sec, "duration_sec")
        if animation_mode not in ("ken_burns", "3d_orbit", "3d_tilt", "3d_zoom"):
            raise ValueError(f"animation_mode inválido: {animation_mode!r}")
        image_record = self.repo.get_asset(int(image_asset_id))
        if image_record is None:
            raise ValueError(f"asset não encontrado: {image_asset_id}")
        if image_record.media_type != "image":
            raise ValueError("asset não é imagem")
        image_path = Path(image_record.file_path)
        if not image_path.exists():
            raise FileNotFoundError(f"arquivo de imagem ausente: {image_path}")
        resolved_encoder: VideoEncoder = encoder or self.settings.video_encoder
        use_3d = animation_mode != "ken_burns"
        alpha_effective = bool(
            use_3d
            and (
                alpha
                or (
                    wallpaper is not None
                    and wallpaper.mode == "transparent"
                )
            )
        )
        uso_tag = "uso:alpha" if alpha_effective else "uso:fullscreen"
        work_dir = self._work_dir()
        try:
            if use_3d:
                resolved_wallpaper = resolve_site_wallpaper_payload(
                    wallpaper, self.settings.wallpapers_dir
                )
                resolved_wallpaper_model = wallpaper
                if (
                    wallpaper is not None
                    and isinstance(resolved_wallpaper, Mapping)
                ):
                    resolved_uri = resolved_wallpaper.get("image_data_uri")
                    if (
                        isinstance(resolved_uri, str)
                        and resolved_uri
                        and wallpaper.image_data_uri != resolved_uri
                    ):
                        resolved_wallpaper_model = wallpaper.model_copy(
                            update={"image_data_uri": resolved_uri}
                        )
                camera_presets: dict[str, SiteCameraPreset] = {
                    "3d_orbit": "gentle_orbit",
                    "3d_tilt": "tilt_left",
                    "3d_zoom": "zoom_in",
                }
                alpha_format = self.settings.default_alpha_format
                suffix = alpha_format if alpha_effective else "mp4"
                temp_output = work_dir / f"image_3d.{suffix}"
                site_payload = Site3DPayload(
                    screenshot_path=image_path,
                    title=image_record.title or image_path.stem,
                    url_label=image_record.source_url or image_path.name,
                    scroll_start_pct=0.0,
                    scroll_end_pct=0.0,
                    tilt_x_deg=3.5,
                    tilt_y_deg=-6.0,
                    camera_preset=camera_presets[animation_mode],
                    alpha=alpha_effective,
                    scroll_mode="none",
                    window_fit="fill",
                    animated=True,
                    enable_3d=True,
                    enable_scroll=False,
                    scroll_easing=easing,
                    camera_easing=easing,
                    zoom_easing=easing,
                    zoom_start=1.0,
                    zoom_end=1.06,
                    viewport_mode="desktop",
                    aspect_preset="landscape_16_9",
                    show_chrome=False,
                    wallpaper=resolved_wallpaper_model,
                    page_zoom=1.08,
                    window_distance="close",
                    window_scale=None,
                )
                render_w, render_h = resolve_aspect_dimensions(
                    site_payload.aspect_preset
                )
                render_options = RenderOptions(
                    width=render_w,
                    height=render_h,
                    duration_sec=float(duration_sec),
                    fps=30,
                    alpha=alpha_effective,
                    alpha_format=alpha_format,
                    encoder=resolved_encoder,
                )
                render_site_3d(site_payload, temp_output, render_options)
                base_tags = ["tipo:site3d", uso_tag]
            else:
                temp_output = work_dir / "image_broll.mp4"
                image_to_ken_burns(
                    image_path,
                    temp_output,
                    duration_sec=float(duration_sec),
                    encoder=resolved_encoder,
                    motion=motion,
                    look_effect=look_effect,
                    transition_effect=transition_effect,
                )
                base_tags = ["tipo:kenburns", uso_tag]
            tags = _merged_tags(base_tags, list(extra_tags))
            record = self._register_file(
                temp_file=temp_output,
                stem_hint=f"broll_{image_path.stem}",
                source_url=image_record.source_url,
                source_type="image",
                title=image_record.title or image_path.stem,
                tags=tags,
                max_duplicate_sim=None,
                max_dhash_distance=None,
                media_type="video",
                parent_asset_id=int(image_record.id),
            )
            if auto_approve and record.status != "approved":
                record = self.repo.set_status(record.id, "approved")
            log_event(
                "INFO",
                "ingest",
                "image_converted_to_broll",
                f"imagem #{int(image_record.id)} convertida em B-roll #{int(record.id)}",
                url=record.source_url,
                stage="convert",
                details={
                    "image_asset_id": int(image_record.id),
                    "video_asset_id": int(record.id),
                    "parent_asset_id": record.parent_asset_id,
                    "source_url": record.source_url,
                    "title": record.title,
                    "tags": list(record.tags),
                    "duration_sec": float(record.duration_sec),
                    "animation_mode": animation_mode,
                    "alpha": bool(alpha_effective),
                    "easing": str(easing),
                    "wallpaper_mode": (
                        str(wallpaper.mode) if wallpaper is not None else None
                    ),
                },
            )
            return record
        finally:
            self._cleanup_dir(work_dir)

    def extract_images_from_video(
        self,
        video_asset_id: int,
        *,
        count: int = 4,
        timestamps: Sequence[float] | None = None,
        extra_tags: Sequence[str] = (),
        labels: Sequence[str] = (),
        auto_approve: bool = False,
    ) -> list[AssetRecord]:
        """Extrai frames de um asset vídeo como novos assets ``image`` filhos."""
        video_record = self.repo.get_asset(int(video_asset_id))
        if video_record is None:
            raise ValueError(f"asset não encontrado: {video_asset_id}")
        if video_record.media_type != "video":
            raise ValueError("asset não é vídeo")
        video_path = Path(video_record.file_path)
        if not video_path.exists():
            raise FileNotFoundError(f"arquivo de vídeo ausente: {video_path}")
        work_dir = self._work_dir()
        try:
            frames = extract_frames_from_video(
                video_path,
                work_dir / "frames",
                count=count,
                timestamps=timestamps,
            )
            records: list[AssetRecord] = []
            for index, frame_path in enumerate(frames, start=1):
                with Image.open(frame_path) as frame_image:
                    frame_image.load()
                    pnginfo = PngInfo()
                    pnginfo.add_text(
                        "broll-frame", f"{int(video_record.id)}-{index}"
                    )
                    frame_image.save(frame_path, format="PNG", pnginfo=pnginfo)
                base_title = video_record.title or video_path.stem
                records.extend(
                    self.ingest_image_file(
                        frame_path,
                        title=f"{base_title} (frame {index})",
                        source_url=video_record.source_url,
                        extra_tags=extra_tags,
                        labels=labels,
                        auto_approve=auto_approve,
                        parent_asset_id=int(video_record.id),
                    )
                )
            log_event(
                "INFO",
                "ingest",
                "video_frames_extracted",
                f"{len(records)} frame(s) extraído(s) do vídeo #{int(video_record.id)}",
                url=video_record.source_url,
                stage="extract_images",
                details={
                    "video_asset_id": int(video_record.id),
                    "parent_asset_id": int(video_record.id),
                    "frame_asset_ids": [int(record.id) for record in records],
                    "count": len(records),
                    "labels": list(labels),
                    "extra_tags": list(extra_tags),
                    "source_url": video_record.source_url,
                    "auto_approve": bool(auto_approve),
                },
            )
            return records
        finally:
            self._cleanup_dir(work_dir)

    def _work_dir(self) -> Path:
        tmp_dir = Path(self.settings.tmp_dir or (self.settings.data_dir / "tmp"))
        tmp_dir.mkdir(parents=True, exist_ok=True)
        return Path(tempfile.mkdtemp(prefix="ingest-", dir=str(tmp_dir)))

    @staticmethod
    def _cleanup_dir(path: Path) -> None:
        shutil.rmtree(path, ignore_errors=True)

    def _resolved_site_config(
        self, site_config: SiteRenderConfig | None
    ) -> SiteRenderConfig:
        if site_config is not None:
            return site_config
        return SiteRenderConfig(
            duration_sec=float(self.settings.site_default_duration_sec)
        )

    def _resolved_web_session(
        self, web_session: WebSessionConfig | None
    ) -> WebSessionConfig:
        if web_session is not None:
            return web_session
        return WebSessionConfig.from_settings(self.settings)

    def pre_capture_websites(
        self,
        urls: Sequence[str],
        work_dir: Path,
        *,
        site_config: SiteRenderConfig,
        web_session: WebSessionConfig,
        cancel_event: threading.Event | None = None,
    ) -> dict[str, WebCaptureResult | Exception]:
        """Captura cada ``base_url`` uma vez (1 carregamento para N passagens)."""
        check_cancelled(cancel_event, "precapture_start")
        groups: dict[str, list[str]] = {}
        for raw_url in urls:
            original = str(raw_url)
            try:
                kind = classify_url(original)
            except ValueError:
                continue
            if kind != "website":
                continue
            base_url, _highlight = parse_text_fragment(original)
            groups.setdefault(base_url, []).append(original)
        results: dict[str, WebCaptureResult | Exception] = {}
        dedup_by_anchor = should_dedup_by_anchor(site_config)
        for group_index, (base_url, originals) in enumerate(groups.items(), start=1):
            check_cancelled(cancel_event, "precapture_group")
            selected: list[tuple[str, str | None]] = []
            if dedup_by_anchor and site_config.enable_highlight:
                seen_anchors: set[str] = set()
                for original in originals:
                    passage = parse_text_fragment(original)[1]
                    key = normalize_anchor_key(passage)
                    if key and key in seen_anchors:
                        continue
                    if key:
                        seen_anchors.add(key)
                    selected.append((original, passage))
            else:
                first_original = originals[0]
                selected.append(
                    (first_original, parse_text_fragment(first_original)[1])
                )
            passages = [passage for _original, passage in selected]
            capture_dir = Path(work_dir) / f"precapture-{group_index:02d}"
            try:
                captured = capture_website_passages(
                    base_url,
                    passages,
                    capture_dir,
                    session=web_session,
                    viewport_mode=site_config.viewport_mode,
                    cancel_event=cancel_event,
                )
            except OperationCancelledError:
                raise
            except Exception as exc:
                for original in originals:
                    results[original] = exc
                continue
            for (original, _passage), result in zip(
                selected, captured, strict=False
            ):
                results[original] = result
            captured_by_anchor = {
                normalize_anchor_key(result.highlight_text): result
                for result in captured
            }
            for original in originals:
                if original in results:
                    continue
                if dedup_by_anchor and site_config.enable_highlight:
                    key = normalize_anchor_key(
                        parse_text_fragment(original)[1]
                    )
                    matched = captured_by_anchor.get(key)
                    if matched is not None:
                        results[original] = matched
                        continue
                if captured:
                    results[original] = captured[0]
        return results

    # -- branches ----------------------------------------------------------

    def _ingest_tweet(
        self,
        url: str,
        work_dir: Path,
        extra_tags: Sequence[str],
        alpha: bool,
        prefer_tweet_video: bool = True,
        max_duplicate_sim: float | None = 0.95,
        max_dhash_distance: int | None = 6,
        fit_mode: FitMode = "auto",
        cancel_event: threading.Event | None = None,
        look_effect: VideoLookEffect = "none",
        transition_effect: VideoTransitionEffect = "none",
        extract_media: bool = True,
        labels: Sequence[str] = (),
    ) -> list[AssetRecord]:
        canonical_url = _safe_canonical(url)
        existing = self.repo.find_by_canonical_url(canonical_url, anchor_key=None)
        if existing is not None:
            return self._reuse_record(existing, canonical_url)
        check_cancelled(cancel_event, "tweet_fetch")
        started_at = time.monotonic()
        log_event(
            "INFO",
            "ingest",
            "tweet_ingest_start",
            f"processando tweet: {canonical_url}",
            url=url,
            canonical_url=canonical_url,
            stage="tweet",
        )
        try:
            provider = resolve_tweet_provider(self.settings)
            tweet: TweetData = provider.fetch(url)
        except OperationCancelledError:
            raise
        except Exception as exc:
            log_event(
                "ERROR",
                "ingest",
                "tweet_ingest_error",
                f"falha ao buscar tweet ({url}): {exc}",
                url=url,
                canonical_url=canonical_url,
                stage="tweet",
                duration_ms=(time.monotonic() - started_at) * 1000.0,
                details={"error_type": type(exc).__name__, "error": str(exc)},
            )
            raise
        records: list[AssetRecord] = []

        def _maybe_extract_tweet_image() -> None:
            if not extract_media or not tweet.media_urls:
                return
            media_url = str(tweet.media_urls[0] or "").strip()
            if not media_url:
                return
            try:
                data_uri = download_image_as_data_uri(media_url)
                if not data_uri:
                    return
                decoded_path, decoded_kind = decode_data_uri_to_file(
                    data_uri, work_dir / "tweet-media", "image"
                )
                if decoded_kind != "image":
                    return
                records.extend(
                    self.ingest_image_file(
                        decoded_path,
                        title=(tweet.text or "")[:80] or "tweet image",
                        source_url=url,
                        extra_tags=extra_tags,
                        labels=labels,
                        generate_broll=False,
                    )
                )
            except OperationCancelledError:
                raise
            except Exception as exc:
                log_event(
                    "WARNING",
                    "ingest",
                    "tweet_media_skipped",
                    f"mídia do tweet ignorada ({url}): {exc}",
                    url=url,
                    canonical_url=canonical_url,
                    stage="tweet",
                    details={
                        "error_type": type(exc).__name__,
                        "error": str(exc),
                    },
                )

        if tweet.has_video and prefer_tweet_video:
            download_target = tweet.video_url or url
            downloaded = download_video_section(
                download_target,
                work_dir / "tweet-video-download",
                cookies_file=self.settings.ytdlp_cookies_file,
                cookies_from_browser=self.settings.ytdlp_cookies_from_browser,
                js_runtime=self.settings.ytdlp_js_runtime,
                remote_components=self.settings.ytdlp_remote_components,
            )
            normalized_temp = work_dir / "tweet_video_normalized.mp4"
            normalize_video(
                Path(downloaded),
                normalized_temp,
                encoder=self.settings.video_encoder,
                fit_mode=fit_mode,
                look_effect=look_effect,
                transition_effect=transition_effect,
            )
            video_tags = _merged_tags(
                ["tipo:tweet-video", "uso:fullscreen"], extra_tags
            )
            records.append(
                self._register_file(
                    temp_file=normalized_temp,
                    stem_hint=f"tweetvideo_{tweet.tweet_id}",
                    source_url=url,
                    source_type="video",
                    title=(tweet.text or "")[:80],
                    tags=video_tags,
                    max_duplicate_sim=max_duplicate_sim,
                    max_dhash_distance=max_dhash_distance,
                    creator=f"@{tweet.author_handle}" if tweet.author_handle else "",
                    license="social_embed",
                    canonical_url=canonical_url,
                    labels=labels,
                )
            )
            if not alpha:
                _maybe_extract_tweet_image()
                log_event(
                    "INFO",
                    "ingest",
                    "tweet_ingest_ok",
                    f"tweet concluído: {canonical_url}",
                    url=url,
                    canonical_url=canonical_url,
                    stage="tweet",
                    duration_ms=(time.monotonic() - started_at) * 1000.0,
                    details={"records": len(records), "kind": "video"},
                )
                return records
        avatar_uri = (
            download_image_as_data_uri(tweet.avatar_url)
            if tweet.avatar_url
            else None
        )
        media_uri: str | None = None
        if tweet.media_urls:
            media_uri = download_image_as_data_uri(tweet.media_urls[0])
        payload = TweetCardPayload(
            author_name=tweet.author_name,
            author_handle=tweet.author_handle,
            text=tweet.text,
            created_at=tweet.created_at,
            verified=bool(tweet.verified),
            avatar_data_uri=avatar_uri,
            media_data_uri=media_uri,
            likes=tweet.likes,
            retweets=tweet.retweets,
            alpha=bool(alpha),
        )
        alpha_fmt = self.settings.default_alpha_format
        suffix = alpha_fmt if alpha else "mp4"
        temp_output = work_dir / f"tweet.{suffix}"
        render_tweet_card(
            payload,
            temp_output,
            RenderOptions(
                alpha=bool(alpha),
                alpha_format=alpha_fmt,
                encoder=self.settings.video_encoder,
            ),
        )
        uso_tag = "uso:alpha" if alpha else "uso:fullscreen"
        tags = _merged_tags(["tipo:tweet", uso_tag], extra_tags)
        record = self._register_file(
            temp_file=temp_output,
            stem_hint=f"tweet_{tweet.tweet_id}",
            source_url=url,
            source_type="tweet",
            title=(tweet.text or "")[:80],
            tags=tags,
            max_duplicate_sim=max_duplicate_sim,
            max_dhash_distance=max_dhash_distance,
            creator=f"@{tweet.author_handle}" if tweet.author_handle else "",
            license="social_embed",
            canonical_url=canonical_url,
            labels=labels,
        )
        records.append(record)
        _maybe_extract_tweet_image()
        log_event(
            "INFO",
            "ingest",
            "tweet_ingest_ok",
            f"tweet concluído: {canonical_url}",
            url=url,
            canonical_url=canonical_url,
            stage="tweet",
            duration_ms=(time.monotonic() - started_at) * 1000.0,
            details={"records": len(records), "kind": "card"},
        )
        return records

    def _prepare_website_ingest(
        self,
        url: str,
        site_config: SiteRenderConfig | None,
        web_session: WebSessionConfig | None,
    ) -> _WebsiteIngestContext:
        resolved_site_config = self._resolved_site_config(site_config)
        resolved_session = self._resolved_web_session(web_session)
        resolved_wallpaper = resolve_site_wallpaper_payload(
            resolved_site_config.wallpaper, self.settings.wallpapers_dir
        )
        resolved_wallpaper_model = resolved_site_config.wallpaper
        if resolved_wallpaper_model is not None and resolved_wallpaper is not None:
            resolved_uri = resolved_wallpaper.get("image_data_uri")
            if (
                isinstance(resolved_uri, str)
                and resolved_uri
                and resolved_wallpaper_model.image_data_uri != resolved_uri
            ):
                resolved_wallpaper_model = resolved_wallpaper_model.model_copy(
                    update={"image_data_uri": resolved_uri}
                )
        base_url, fragment_text = parse_text_fragment(url)
        effective_highlight = (
            fragment_text if resolved_site_config.enable_highlight else None
        )
        canonical_url = _safe_canonical(url)
        dedup_by_anchor = should_dedup_by_anchor(resolved_site_config)
        anchor_key = (
            normalize_anchor_key(fragment_text)
            if dedup_by_anchor and resolved_site_config.enable_highlight
            else ""
        )
        return _WebsiteIngestContext(
            resolved_site_config=resolved_site_config,
            resolved_session=resolved_session,
            resolved_wallpaper_model=resolved_wallpaper_model,
            base_url=base_url,
            effective_highlight=effective_highlight,
            canonical_url=canonical_url,
            anchor_key=anchor_key,
            anchored=bool(anchor_key),
        )

    def _find_existing_website(
        self,
        url: str,
        canonical_url: str,
        *,
        anchor_key: str,
        anchored: bool,
        result: WebCaptureResult | None = None,
    ) -> tuple[list[AssetRecord] | None, str]:
        if result is None:
            if anchored:
                existing_exact = self.repo.find_by_canonical_url(
                    canonical_url, anchor_key=anchor_key
                )
                if existing_exact is not None:
                    log_event(
                        "INFO",
                        "ingest",
                        "website_reused",
                        f"site reutilizado: {canonical_url}",
                        url=url,
                        canonical_url=canonical_url,
                        stage="dedupe",
                        details={
                            "asset_id": int(existing_exact.id),
                            "anchor_key": anchor_key,
                            "reason": "reuse_db",
                        },
                    )
                    return self._reuse_record(existing_exact, canonical_url), ""
                return None, ""
            existing_page = self.repo.find_by_canonical_url(
                canonical_url, anchor_key=None
            )
            if existing_page is not None:
                log_event(
                    "INFO",
                    "ingest",
                    "website_reused",
                    f"site reutilizado: {canonical_url}",
                    url=url,
                    canonical_url=canonical_url,
                    stage="dedupe",
                    details={
                        "asset_id": int(existing_page.id),
                        "anchor_key": "",
                        "reason": "reuse_db",
                    },
                )
                return self._reuse_record(existing_page, canonical_url), ""
            return None, ""
        if not anchored:
            return None, ""
        if result.highlight_found:
            return None, anchor_key
        existing_any = self.repo.find_by_canonical_url(
            canonical_url, anchor_key=None
        )
        if existing_any is None:
            return None, ""
        log_event(
            "INFO",
            "ingest",
            "website_reused",
            f"site reutilizado (âncora não encontrada): {canonical_url}",
            url=url,
            canonical_url=canonical_url,
            stage="dedupe",
            details={
                "asset_id": int(existing_any.id),
                "anchor_key": "",
                "reason": "page_reused_after_miss",
            },
        )
        return self._reuse_record(existing_any, canonical_url), ""

    def _capture_website_for_ingest(
        self,
        ctx: _WebsiteIngestContext,
        *,
        work_dir: Path,
        include_ken_burns: bool,
        cancel_event: threading.Event | None,
        precaptured: WebCaptureResult | Exception | None,
    ) -> WebCaptureResult:
        check_cancelled(cancel_event, "web_capture")
        if isinstance(precaptured, Exception):
            raise precaptured
        capture_dir = work_dir / "capture"
        capture_dir.mkdir(parents=True, exist_ok=True)
        if precaptured is not None:
            return precaptured
        if include_ken_burns:
            return capture_website(
                ctx.base_url,
                capture_dir,
                extract_images=True,
                highlight_text=ctx.effective_highlight,
                session=ctx.resolved_session,
                viewport_mode=ctx.resolved_site_config.viewport_mode,
                cancel_event=cancel_event,
            )
        return capture_website(
            ctx.base_url,
            capture_dir,
            highlight_text=ctx.effective_highlight,
            session=ctx.resolved_session,
            viewport_mode=ctx.resolved_site_config.viewport_mode,
            cancel_event=cancel_event,
        )

    def _build_website_site_payload(
        self,
        *,
        url: str,
        ctx: _WebsiteIngestContext,
        result: WebCaptureResult,
        alpha: bool,
        alpha_fmt: str,
    ) -> tuple[Site3DPayload, RenderOptions]:
        resolved_site_config = ctx.resolved_site_config
        screenshot_path = Path(result.screenshot_path)
        title = str(getattr(result, "title", "") or "")
        if resolved_site_config.scroll_start_pct is not None:
            scroll_start = float(resolved_site_config.scroll_start_pct)
        elif ctx.effective_highlight:
            scroll_start = float(result.recommended_scroll_start_pct)
        elif resolved_site_config.scroll_mode in ("down_up", "up_down"):
            scroll_start = 0.0
        else:
            scroll_start = float(result.recommended_scroll_start_pct)
        if resolved_site_config.scroll_end_pct is not None:
            scroll_end = float(resolved_site_config.scroll_end_pct)
        elif ctx.effective_highlight:
            scroll_end = float(result.recommended_scroll_end_pct)
        elif resolved_site_config.scroll_mode in ("down_up", "up_down"):
            scroll_end = 0.85
        else:
            scroll_end = float(result.recommended_scroll_end_pct)
        effective_preset: SiteCameraPreset = (
            _resolve_auto_rotate_preset(ctx.canonical_url)
            if resolved_site_config.camera_preset == "auto_rotate"
            else resolved_site_config.camera_preset
        )
        site_payload = Site3DPayload(
            screenshot_path=screenshot_path,
            title=title,
            url_label=url,
            scroll_start_pct=scroll_start,
            scroll_end_pct=scroll_end,
            tilt_x_deg=float(resolved_site_config.tilt_x_deg),
            tilt_y_deg=float(resolved_site_config.tilt_y_deg),
            camera_preset=effective_preset,
            alpha=bool(alpha),
            scroll_mode=resolved_site_config.scroll_mode,
            window_fit=resolved_site_config.window_fit,
            animated=bool(resolved_site_config.animated),
            enable_3d=bool(resolved_site_config.enable_3d),
            enable_scroll=bool(resolved_site_config.enable_scroll),
            scroll_easing=resolved_site_config.scroll_easing,
            camera_easing=resolved_site_config.camera_easing,
            zoom_easing=resolved_site_config.zoom_easing,
            zoom_start=float(resolved_site_config.zoom_start),
            zoom_end=float(resolved_site_config.zoom_end),
            viewport_mode=resolved_site_config.viewport_mode,
            aspect_preset=resolved_site_config.aspect_preset,
            show_chrome=bool(resolved_site_config.show_chrome),
            wallpaper=ctx.resolved_wallpaper_model,
            page_zoom=float(resolved_site_config.page_zoom),
            window_distance=resolved_site_config.window_distance,
            window_scale=resolved_site_config.window_scale,
        )
        render_w, render_h = resolve_aspect_dimensions(
            resolved_site_config.aspect_preset
        )
        render_options = RenderOptions(
            width=render_w,
            height=render_h,
            duration_sec=float(resolved_site_config.duration_sec),
            alpha=bool(alpha),
            alpha_format=alpha_fmt,
            encoder=self.settings.video_encoder,
        )
        return site_payload, render_options

    def _register_website_site(
        self,
        url: str,
        temp_output: Path,
        title: str,
        extra_tags: Sequence[str],
        labels: Sequence[str],
        *,
        alpha: bool,
        canonical_url: str,
        save_anchor_key: str,
        max_duplicate_sim: float | None,
        max_dhash_distance: int | None,
    ) -> list[AssetRecord]:
        uso_tag = "uso:alpha" if alpha else "uso:fullscreen"
        site_tags = _merged_tags(["tipo:site3d", uso_tag], extra_tags)
        return [
            self._register_file(
                temp_file=temp_output,
                stem_hint=f"site_{_slugify(url)}",
                source_url=url,
                source_type="website",
                title=title or url,
                tags=site_tags,
                max_duplicate_sim=max_duplicate_sim,
                max_dhash_distance=max_dhash_distance,
                canonical_url=canonical_url,
                anchor_key=save_anchor_key,
                labels=labels,
            )
        ]

    def _ingest_website_ken_burns(
        self,
        result: WebCaptureResult,
        url: str,
        work_dir: Path,
        extra_tags: Sequence[str],
        labels: Sequence[str],
        *,
        look_effect: VideoLookEffect,
        transition_effect: VideoTransitionEffect,
        max_duplicate_sim: float | None,
        max_dhash_distance: int | None,
    ) -> list[AssetRecord]:
        extracted = list(getattr(result, "extracted_images", []) or [])
        ken_tags = _merged_tags(["tipo:kenburns", "uso:fullscreen"], extra_tags)
        records: list[AssetRecord] = []
        for index, image_obj in enumerate(extracted, start=1):
            image_path = Path(str(image_obj))
            if not image_path.exists():
                continue
            temp_ken = work_dir / f"kenburns_{index}.mp4"
            motion = _KEN_BURNS_ROTATION[(index - 1) % len(_KEN_BURNS_ROTATION)]
            image_to_ken_burns(
                image_path,
                temp_ken,
                encoder=self.settings.video_encoder,
                motion=motion,
                look_effect=look_effect,
                transition_effect=transition_effect,
            )
            records.append(
                self._register_file(
                    temp_file=temp_ken,
                    stem_hint=f"kenburns_{image_path.stem}",
                    source_url=url,
                    source_type="image",
                    title=image_path.stem,
                    tags=ken_tags,
                    max_duplicate_sim=max_duplicate_sim,
                    max_dhash_distance=max_dhash_distance,
                    labels=labels,
                )
            )
        return records

    def _ingest_website_primary_image(
        self,
        result: WebCaptureResult,
        url: str,
        canonical_url: str,
        title: str,
        work_dir: Path,
        extra_tags: Sequence[str],
        labels: Sequence[str],
    ) -> list[AssetRecord]:
        primary_image_url = getattr(result, "primary_image_url", None)
        if not (
            isinstance(primary_image_url, str)
            and primary_image_url.strip()
        ):
            return []
        primary_image = primary_image_url.strip()
        if is_svg_url(primary_image):
            log_event(
                "DEBUG",
                "ingest",
                "primary_image_svg_skipped",
                f"imagem SVG ignorada ({url})",
                url=url,
                canonical_url=canonical_url,
                stage="website",
                details={"image_url": primary_image},
            )
            return []
        try:
            primary_path = _download_primary_image_to_work_dir(
                primary_image, work_dir
            )
            return self.ingest_image_file(
                primary_path,
                title=title or url,
                source_url=url,
                extra_tags=extra_tags,
                labels=labels,
                generate_broll=False,
            )
        except OperationCancelledError:
            raise
        except Exception as exc:
            log_event(
                "WARNING",
                "ingest",
                "primary_image_skipped",
                f"imagem principal ignorada ({url}): {exc}",
                url=url,
                canonical_url=canonical_url,
                stage="website",
                details={
                    "image_url": primary_image,
                    "error_type": type(exc).__name__,
                    "error": str(exc),
                },
            )
            return []

    def _ingest_website_embedded_videos(
        self,
        result: WebCaptureResult,
        url: str,
        canonical_url: str,
        work_dir: Path,
        title: str,
        extra_tags: Sequence[str],
        labels: Sequence[str],
        max_embedded_videos: int,
    ) -> list[AssetRecord]:
        embedded_urls = list(
            getattr(result, "embedded_video_urls", []) or []
        )
        embedded_limit = max(0, int(max_embedded_videos))
        seen_embedded_canonicals: set[str] = set()
        records: list[AssetRecord] = []
        if not embedded_urls or embedded_limit <= 0:
            return records
        for embedded_index, embedded_url_obj in enumerate(
            embedded_urls[:embedded_limit], start=1
        ):
            embedded_url = str(embedded_url_obj or "").strip()
            if not embedded_url:
                continue
            try:
                embedded_canonical = canonicalize_url(embedded_url)
            except ValueError as exc:
                log_event(
                    "WARNING",
                    "ingest",
                    "embedded_video_skipped",
                    f"vídeo embutido com URL inválida ({url}): {exc}",
                    url=url,
                    canonical_url=canonical_url,
                    stage="website",
                    details={
                        "embedded_url": embedded_url,
                        "error_type": type(exc).__name__,
                        "error": str(exc),
                    },
                )
                continue
            if not embedded_canonical.startswith(("http://", "https://")):
                continue
            if embedded_canonical in seen_embedded_canonicals:
                continue
            seen_embedded_canonicals.add(embedded_canonical)
            existing_embedded = self.repo.find_by_canonical_url(
                embedded_canonical, anchor_key=None
            )
            if existing_embedded is not None:
                self._mark_reused(existing_embedded)
                records.append(existing_embedded)
                continue
            try:
                embedded_dir = work_dir / f"embedded_{embedded_index}"
                embedded_dir.mkdir(parents=True, exist_ok=True)
                parsed_embedded = urlparse(embedded_canonical)
                embedded_host = (
                    parsed_embedded.hostname or ""
                ).lower()
                embedded_path = parsed_embedded.path.lower()
                embedded_kind: str
                try:
                    embedded_kind = classify_url(embedded_canonical)
                except ValueError:
                    embedded_kind = ""
                is_stream = (
                    embedded_kind == "video"
                    or embedded_path.endswith(".m3u8")
                    or embedded_host.endswith("vimeo.com")
                )
                if is_stream:
                    downloaded_embedded = download_video_section(
                        embedded_canonical,
                        embedded_dir,
                        cookies_file=self.settings.ytdlp_cookies_file,
                        cookies_from_browser=(
                            self.settings.ytdlp_cookies_from_browser
                        ),
                        js_runtime=self.settings.ytdlp_js_runtime,
                        remote_components=(
                            self.settings.ytdlp_remote_components
                        ),
                    )
                    embedded_path_obj = Path(downloaded_embedded)
                    probe_media(embedded_path_obj)
                else:
                    embedded_path_obj = (
                        _download_embedded_video_to_work_dir(
                            embedded_url,
                            work_dir,
                            index=embedded_index,
                            encoder=self.settings.video_encoder,
                        )
                    )
                embedded_tags = _merged_tags(
                    ["tipo:footage", "uso:fullscreen"], extra_tags
                )
                records.append(
                    self._register_file(
                        temp_file=embedded_path_obj,
                        stem_hint=f"embedded_video_{embedded_index}",
                        source_url=url,
                        source_type="video",
                        title=(
                            f"{title or url} (vídeo {embedded_index})"
                        ),
                        tags=embedded_tags,
                        max_duplicate_sim=None,
                        max_dhash_distance=None,
                        canonical_url=embedded_canonical,
                        labels=labels,
                    )
                )
            except OperationCancelledError:
                raise
            except Exception as exc:
                log_event(
                    "WARNING",
                    "ingest",
                    "embedded_video_skipped",
                    f"vídeo embutido ignorado ({url}): {exc}",
                    url=url,
                    canonical_url=canonical_url,
                    stage="website",
                    details={
                        "embedded_url": embedded_url,
                        "error_type": type(exc).__name__,
                        "error": str(exc),
                    },
                )
        return records

    def _ingest_website(
        self, url: str, work_dir: Path, extra_tags: Sequence[str], alpha: bool,
        include_ken_burns: bool, max_duplicate_sim: float | None = 0.95,
        max_dhash_distance: int | None = 6,
        site_config: SiteRenderConfig | None = None,
        web_session: WebSessionConfig | None = None,
        cancel_event: threading.Event | None = None,
        look_effect: VideoLookEffect = "none",
        transition_effect: VideoTransitionEffect = "none",
        extract_primary_image: bool = True,
        extract_embedded_videos: bool = True,
        max_embedded_videos: int = 3, labels: Sequence[str] = (),
        *, _precaptured: WebCaptureResult | Exception | None = None,
        _extracted_media_pages: set[str] | None = None,
    ) -> list[AssetRecord]:
        ctx = self._prepare_website_ingest(url, site_config, web_session)
        existing_records, save_anchor_key = self._find_existing_website(
            url, ctx.canonical_url, anchor_key=ctx.anchor_key,
            anchored=ctx.anchored,
        )
        if existing_records is not None:
            return existing_records
        result = self._capture_website_for_ingest(
            ctx, work_dir=work_dir, include_ken_burns=include_ken_burns,
            cancel_event=cancel_event, precaptured=_precaptured,
        )
        check_cancelled(cancel_event, "site_render")
        existing_records, save_anchor_key = self._find_existing_website(
            url, ctx.canonical_url, anchor_key=ctx.anchor_key,
            anchored=ctx.anchored, result=result,
        )
        if existing_records is not None:
            return existing_records
        title = str(getattr(result, "title", "") or "")
        alpha_fmt = self.settings.default_alpha_format
        temp_output = work_dir / f"site3d.{alpha_fmt if alpha else 'mp4'}"
        site_payload, render_options = self._build_website_site_payload(
            url=url, ctx=ctx, result=result, alpha=alpha, alpha_fmt=alpha_fmt
        )
        if cancel_event is None:
            render_site_3d(site_payload, temp_output, render_options)
        else:
            render_site_3d(site_payload, temp_output, render_options, cancel_event)
        use_dedup = not (ctx.effective_highlight or ctx.anchored)
        effective_max_sim = max_duplicate_sim if use_dedup else None
        effective_max_dhash = max_dhash_distance if use_dedup else None
        records = self._register_website_site(
            url, temp_output, title, extra_tags, labels, alpha=alpha,
            canonical_url=ctx.canonical_url, save_anchor_key=save_anchor_key,
            max_duplicate_sim=effective_max_sim, max_dhash_distance=effective_max_dhash,
        )
        if include_ken_burns:
            records.extend(
                self._ingest_website_ken_burns(
                    result, url, work_dir, extra_tags, labels,
                    look_effect=look_effect, transition_effect=transition_effect,
                    max_duplicate_sim=effective_max_sim, max_dhash_distance=effective_max_dhash,
                )
            )
        should_extract_secondary = not (
            _extracted_media_pages is not None and ctx.canonical_url in _extracted_media_pages
        )
        if should_extract_secondary:
            if extract_primary_image:
                records.extend(
                    self._ingest_website_primary_image(
                        result, url, ctx.canonical_url, title, work_dir,
                        extra_tags, labels,
                    )
                )
            if extract_embedded_videos:
                records.extend(
                    self._ingest_website_embedded_videos(
                        result, url, ctx.canonical_url, work_dir, title,
                        extra_tags, labels, max_embedded_videos,
                    )
                )
            if _extracted_media_pages is not None:
                _extracted_media_pages.add(ctx.canonical_url)
        return records

    def _social_photo_fallback(
        self,
        url: str,
        work_dir: Path,
        extra_tags: Sequence[str],
        labels: Sequence[str],
        cancel_event: threading.Event | None,
    ) -> list[AssetRecord]:
        """Fallback para post social de foto: captura ``og:image``/hero e salva image."""
        capture_dir = work_dir / "social-photo-capture"
        capture_dir.mkdir(parents=True, exist_ok=True)
        result = capture_website(
            url,
            capture_dir,
            session=self._resolved_web_session(None),
            cancel_event=cancel_event,
        )
        primary_url = getattr(result, "primary_image_url", None)
        if not isinstance(primary_url, str) or not primary_url.strip():
            raise ValueError(
                "imagem principal não encontrada no fallback social"
            )
        image_dir = work_dir / "social-photo-image"
        image_dir.mkdir(parents=True, exist_ok=True)
        suffix = Path(urlparse(primary_url).path).suffix.lower()
        if suffix not in _IMAGE_EXTENSIONS:
            suffix = ".jpg"
        target = image_dir / f"social_image{suffix}"
        with build_http_client(timeout=30.0) as client:
            download_with_limit(
                client,
                primary_url.strip(),
                target,
                max_bytes=15 * 1024 * 1024,
            )
        page_title = str(getattr(result, "title", "") or "").strip() or url
        return self.ingest_image_file(
            target,
            title=page_title,
            source_url=url,
            extra_tags=extra_tags,
            labels=labels,
            generate_broll=False,
        )

    def _ingest_video(
        self,
        url: str,
        work_dir: Path,
        extra_tags: Sequence[str],
        alpha: bool,
        start_sec: float | None,
        end_sec: float | None,
        max_duplicate_sim: float | None = 0.95,
        max_dhash_distance: int | None = 6,
        fit_mode: FitMode = "auto",
        slice_long_videos: bool = False,
        long_video_threshold_sec: float = 20.0,
        clips_per_video: int = 5,
        cancel_event: threading.Event | None = None,
        look_effect: VideoLookEffect = "none",
        transition_effect: VideoTransitionEffect = "none",
        labels: Sequence[str] = (),
    ) -> list[AssetRecord]:
        canonical_url = _safe_canonical(url)
        if start_sec is None and end_sec is None and not slice_long_videos:
            existing = self.repo.find_by_canonical_url(canonical_url, anchor_key=None)
            if existing is not None:
                return self._reuse_record(existing, canonical_url)
        check_cancelled(cancel_event, "video_download")
        started_at = time.monotonic()
        log_event(
            "INFO",
            "ingest",
            "video_download_start",
            f"baixando vídeo: {canonical_url}",
            url=url,
            canonical_url=canonical_url,
            stage="video_download",
            details={"start_sec": start_sec, "end_sec": end_sec},
        )
        try:
            download_dir = work_dir / "download"
            downloaded = download_video_section(
                url,
                download_dir,
                start_sec=start_sec,
                end_sec=end_sec,
                cookies_file=self.settings.ytdlp_cookies_file,
                cookies_from_browser=self.settings.ytdlp_cookies_from_browser,
                js_runtime=self.settings.ytdlp_js_runtime,
                remote_components=self.settings.ytdlp_remote_components,
            )
            uso_tag = "uso:alpha" if alpha else "uso:fullscreen"
            tags = _merged_tags(["tipo:footage", uso_tag], extra_tags)
            records: list[AssetRecord]
            sliced = False
            if (
                slice_long_videos
                and start_sec is None
                and end_sec is None
                and float(probe_media(Path(downloaded)).duration_sec)
                > float(long_video_threshold_sec)
            ):
                clips_dir = work_dir / "slices"
                clips = slice_video_into_brolls(
                    Path(downloaded),
                    clips_dir,
                    max_clips=int(clips_per_video),
                    encoder=self.settings.video_encoder,
                    fit_mode=fit_mode,
                )
                sliced_records: list[AssetRecord] = []
                for clip_index, clip_obj in enumerate(list(clips), start=1):
                    sliced_records.append(
                        self._register_file(
                            temp_file=Path(str(clip_obj)),
                            stem_hint=f"video_{Path(downloaded).stem}_{clip_index}",
                            source_url=url,
                            source_type="video",
                            title=Path(downloaded).stem,
                            tags=tags,
                            max_duplicate_sim=max_duplicate_sim,
                            max_dhash_distance=max_dhash_distance,
                            canonical_url=canonical_url,
                            labels=labels,
                        )
                    )
                sliced = True
                records = sliced_records
            else:
                check_cancelled(cancel_event, "video_normalize")
                normalized_temp = work_dir / "video_normalized.mp4"
                normalize_video(
                    Path(downloaded),
                    normalized_temp,
                    encoder=self.settings.video_encoder,
                    fit_mode=fit_mode,
                    look_effect=look_effect,
                    transition_effect=transition_effect,
                )
                uso_tag = "uso:alpha" if alpha else "uso:fullscreen"
                tags = _merged_tags(["tipo:footage", uso_tag], extra_tags)
                record = self._register_file(
                    temp_file=normalized_temp,
                    stem_hint=f"video_{Path(downloaded).stem}",
                    source_url=url,
                    source_type="video",
                    title=Path(downloaded).stem,
                    tags=tags,
                    max_duplicate_sim=max_duplicate_sim,
                    max_dhash_distance=max_dhash_distance,
                    canonical_url=canonical_url,
                    labels=labels,
                )
                records = [record]
        except OperationCancelledError:
            raise
        except Exception as exc:
            host = (urlparse(url).hostname or "").lower()
            bare_host = host[4:] if host.startswith("www.") else host
            is_social_post = (
                bare_host in {
                    "facebook.com",
                    "fb.watch",
                    "instagram.com",
                    "instagr.am",
                }
                or bare_host.endswith(".facebook.com")
                or bare_host.endswith(".instagram.com")
            )
            if is_social_post:
                try:
                    fallback_records = self._social_photo_fallback(
                        url,
                        work_dir,
                        extra_tags,
                        labels,
                        cancel_event,
                    )
                except OperationCancelledError:
                    raise
                except Exception as fallback_exc:
                    log_event(
                        "WARNING",
                        "ingest",
                        "social_photo_fallback_error",
                        f"fallback de foto falhou ({url}): {fallback_exc}",
                        url=url,
                        canonical_url=canonical_url,
                        stage="video_download",
                        details={
                            "error_type": type(fallback_exc).__name__,
                            "error": str(fallback_exc),
                            "original_error": str(exc),
                        },
                    )
                else:
                    log_event(
                        "WARNING",
                        "ingest",
                        "video_photo_fallback",
                        f"vídeo indisponível; imagem salva ({url})",
                        url=url,
                        canonical_url=canonical_url,
                        stage="video_download",
                        details={
                            "records": len(fallback_records),
                            "reason": str(exc),
                        },
                    )
                    return fallback_records
            log_event(
                "ERROR",
                "ingest",
                "video_download_error",
                f"falha no vídeo ({url}): {exc}",
                url=url,
                canonical_url=canonical_url,
                stage="video_download",
                duration_ms=(time.monotonic() - started_at) * 1000.0,
                details={"error_type": type(exc).__name__, "error": str(exc)},
            )
            raise
        elapsed_ms = (time.monotonic() - started_at) * 1000.0
        log_event(
            "INFO",
            "ingest",
            "video_download_ok",
            f"vídeo concluído: {canonical_url}",
            url=url,
            canonical_url=canonical_url,
            stage="video_download",
            duration_ms=elapsed_ms,
            details={
                "duration_ms": elapsed_ms,
                "sliced": bool(sliced),
                "clips_count": int(len(records)),
            },
        )
        return records

    def _ingest_image_url(
        self,
        url: str,
        work_dir: Path,
        extra_tags: Sequence[str],
        max_duplicate_sim: float | None = 0.95,
        max_dhash_distance: int | None = 6,
        cancel_event: threading.Event | None = None,
        look_effect: VideoLookEffect = "none",
        transition_effect: VideoTransitionEffect = "none",
        labels: Sequence[str] = (),
        generate_broll: bool = False,
    ) -> list[AssetRecord]:
        _ = (max_duplicate_sim, max_dhash_distance)
        check_cancelled(cancel_event, "image_download")
        image_path = work_dir / "downloaded_image"
        with build_http_client(timeout=30.0) as client:
            download_with_limit(
                client, url, image_path, max_bytes=15 * 1024 * 1024
            )
        stem = Path(urlparse(url).path).stem or "image"
        return self.ingest_image_file(
            image_path,
            title=stem,
            source_url=url,
            extra_tags=extra_tags,
            labels=labels,
            generate_broll=bool(generate_broll),
            look_effect=look_effect,
            transition_effect=transition_effect,
        )

    def _ingest_data_uri(
        self,
        url: str,
        work_dir: Path,
        extra_tags: Sequence[str],
        max_duplicate_sim: float | None = 0.95,
        max_dhash_distance: int | None = 6,
        fit_mode: FitMode = "auto",
        cancel_event: threading.Event | None = None,
        look_effect: VideoLookEffect = "none",
        transition_effect: VideoTransitionEffect = "none",
        labels: Sequence[str] = (),
        generate_broll: bool = False,
    ) -> list[AssetRecord]:
        check_cancelled(cancel_event, "data_uri_decode")
        canonical_url = _safe_canonical(url)
        decoded_path, decoded_kind = decode_data_uri_to_file(
            url, work_dir / "datauri", "asset"
        )
        if decoded_kind == "video":
            temp_output = work_dir / "data_video_normalized.mp4"
            normalize_video(
                decoded_path,
                temp_output,
                encoder=self.settings.video_encoder,
                fit_mode=fit_mode,
                look_effect=look_effect,
                transition_effect=transition_effect,
            )
            tags = _merged_tags(["tipo:footage", "uso:fullscreen"], extra_tags)
            record = self._register_file(
                temp_file=temp_output,
                stem_hint="data_video",
                source_url=None,
                source_type="video",
                title="data video",
                tags=tags,
                max_duplicate_sim=max_duplicate_sim,
                max_dhash_distance=max_dhash_distance,
                canonical_url=canonical_url,
                labels=labels,
            )
            return [record]
        return self.ingest_image_file(
            decoded_path,
            title="data image",
            source_url=None,
            extra_tags=extra_tags,
            labels=labels,
            generate_broll=bool(generate_broll),
            look_effect=look_effect,
            transition_effect=transition_effect,
        )

    # -- API pública ---------------------------------------------------------

    def ingest_url(
        self,
        url: str,
        extra_tags: Sequence[str] = (),
        alpha: bool = False,
        start_sec: float | None = None,
        end_sec: float | None = None,
        include_ken_burns: bool = False,
        prefer_tweet_video: bool = True,
        max_duplicate_sim: float | None = 0.95,
        max_dhash_distance: int | None = 6,
        fit_mode: FitMode = "auto",
        site_config: SiteRenderConfig | None = None,
        web_session: WebSessionConfig | None = None,
        slice_long_videos: bool = False,
        long_video_threshold_sec: float = 20.0,
        clips_per_video: int = 5,
        cancel_event: threading.Event | None = None,
        look_effect: VideoLookEffect = "none",
        transition_effect: VideoTransitionEffect = "none",
        labels: Sequence[str] = (),
        generate_broll: bool = False,
        extract_media: bool = True,
        extract_primary_image: bool = True,
        extract_embedded_videos: bool = True,
        max_embedded_videos: int = 3,
        recipe: str | IngestRecipe | None = None,
        *,
        _precaptured: WebCaptureResult | Exception | None = None,
        _extracted_media_pages: set[str] | None = None,
    ) -> list[AssetRecord]:
        _validate_positive_finite(
            long_video_threshold_sec, "long_video_threshold_sec"
        )
        if recipe is not None:
            applied = apply_recipe_to_ingest_kwargs(
                recipe,
                {
                    "extra_tags": extra_tags,
                    "alpha": alpha,
                    "start_sec": start_sec,
                    "end_sec": end_sec,
                    "include_ken_burns": include_ken_burns,
                    "prefer_tweet_video": prefer_tweet_video,
                    "max_duplicate_sim": max_duplicate_sim,
                    "max_dhash_distance": max_dhash_distance,
                    "fit_mode": fit_mode,
                    "site_config": site_config,
                    "web_session": web_session,
                    "slice_long_videos": slice_long_videos,
                    "long_video_threshold_sec": long_video_threshold_sec,
                    "clips_per_video": clips_per_video,
                    "cancel_event": cancel_event,
                    "look_effect": look_effect,
                    "transition_effect": transition_effect,
                    "labels": labels,
                    "generate_broll": generate_broll,
                    "extract_media": extract_media,
                    "extract_primary_image": extract_primary_image,
                    "extract_embedded_videos": extract_embedded_videos,
                    "max_embedded_videos": max_embedded_videos,
                    "_precaptured": _precaptured,
                },
                site_config,
                custom_recipes=_custom_recipes(self),
            )
            applied["_extracted_media_pages"] = _extracted_media_pages
            return cast(
                list[AssetRecord],
                cast(Any, self.ingest_url)(url, **applied),
            )
        self._reset_reused_ids()
        _validate_max_duplicate_sim(max_duplicate_sim)
        _validate_max_dhash_distance(max_dhash_distance)
        if int(clips_per_video) < 1:
            raise ValueError("clips_per_video deve ser >= 1")
        check_cancelled(cancel_event, "ingest_url")
        kind = classify_url(url)
        # Valida tags extras antes de qualquer trabalho custoso (fail-fast).
        _merged_tags([], list(extra_tags))
        work_dir = self._work_dir()
        try:
            if kind == "tweet":
                return self._ingest_tweet(
                    url,
                    work_dir,
                    list(extra_tags),
                    bool(alpha),
                    prefer_tweet_video=bool(prefer_tweet_video),
                    max_duplicate_sim=max_duplicate_sim,
                    max_dhash_distance=max_dhash_distance,
                    fit_mode=fit_mode,
                    cancel_event=cancel_event,
                    look_effect=look_effect,
                    transition_effect=transition_effect,
                    extract_media=bool(extract_media),
                    labels=labels,
                )
            if kind == "website":
                return self._ingest_website(
                    url,
                    work_dir,
                    list(extra_tags),
                    bool(alpha),
                    bool(include_ken_burns),
                    max_duplicate_sim=max_duplicate_sim,
                    max_dhash_distance=max_dhash_distance,
                    site_config=site_config,
                    web_session=web_session,
                    cancel_event=cancel_event,
                    look_effect=look_effect,
                    transition_effect=transition_effect,
                    extract_primary_image=bool(extract_primary_image),
                    extract_embedded_videos=bool(extract_embedded_videos),
                    max_embedded_videos=int(max_embedded_videos),
                    labels=labels,
                    _precaptured=_precaptured,
                    _extracted_media_pages=_extracted_media_pages,
                )
            if kind == "image":
                return self._ingest_image_url(
                    url,
                    work_dir,
                    list(extra_tags),
                    max_duplicate_sim=max_duplicate_sim,
                    max_dhash_distance=max_dhash_distance,
                    cancel_event=cancel_event,
                    look_effect=look_effect,
                    transition_effect=transition_effect,
                    labels=labels,
                    generate_broll=bool(generate_broll),
                )
            if kind in ("data_video", "data_image"):
                return self._ingest_data_uri(
                    url,
                    work_dir,
                    list(extra_tags),
                    max_duplicate_sim=max_duplicate_sim,
                    max_dhash_distance=max_dhash_distance,
                    fit_mode=fit_mode,
                    cancel_event=cancel_event,
                    look_effect=look_effect,
                    transition_effect=transition_effect,
                    labels=labels,
                    generate_broll=bool(generate_broll),
                )
            return self._ingest_video(
                url,
                work_dir,
                list(extra_tags),
                bool(alpha),
                start_sec,
                end_sec,
                max_duplicate_sim=max_duplicate_sim,
                max_dhash_distance=max_dhash_distance,
                fit_mode=fit_mode,
                slice_long_videos=bool(slice_long_videos),
                long_video_threshold_sec=float(long_video_threshold_sec),
                clips_per_video=int(clips_per_video),
                cancel_event=cancel_event,
                look_effect=look_effect,
                transition_effect=transition_effect,
                labels=labels,
            )
        finally:
            self._cleanup_dir(work_dir)

    def ingest_entity_video(
        self,
        url_or_path: str,
        entity_slug: str,
        max_clips: int = 30,
        auto_approve: bool = False,
        extra_tags: Sequence[str] = (),
        max_duplicate_sim: float | None = 0.95,
        max_dhash_distance: int | None = 6,
        fit_mode: FitMode = "auto",
        cancel_event: threading.Event | None = None,
    ) -> list[AssetRecord]:
        _validate_max_duplicate_sim(max_duplicate_sim)
        _validate_max_dhash_distance(max_dhash_distance)
        check_cancelled(cancel_event, "entity_video")
        entity_tag = normalize_tag(f"ent:{entity_slug}")
        mandatory = [entity_tag, "tipo:footage", "uso:fullscreen"]
        tags = _merged_tags(mandatory, list(extra_tags))
        work_dir = self._work_dir()
        try:
            local_candidate = Path(str(url_or_path))
            if local_candidate.exists():
                source_path = local_candidate
                source_url: str | None = str(local_candidate)
            else:
                download_dir = work_dir / "download"
                source_path = Path(
                    download_video_section(
                        str(url_or_path),
                        download_dir,
                        start_sec=None,
                        end_sec=None,
                        cookies_file=self.settings.ytdlp_cookies_file,
                        cookies_from_browser=self.settings.ytdlp_cookies_from_browser,
                        js_runtime=self.settings.ytdlp_js_runtime,
                        remote_components=self.settings.ytdlp_remote_components,
                    )
                )
                source_url = str(url_or_path)
            check_cancelled(cancel_event, "entity_slice")
            clips_dir = work_dir / "clips"
            clips = slice_video_into_brolls(
                source_path,
                clips_dir,
                max_clips=int(max_clips),
                encoder=self.settings.video_encoder,
                fit_mode=fit_mode,
            )
            records: list[AssetRecord] = []
            for index, clip_obj in enumerate(list(clips), start=1):
                clip_path = Path(str(clip_obj))
                record = self._register_file(
                    temp_file=clip_path,
                    stem_hint=f"entity_{entity_slug}_{index}",
                    source_url=source_url,
                    source_type="video",
                    title=f"{entity_slug} clip {index}",
                    tags=tags,
                    max_duplicate_sim=max_duplicate_sim,
                    max_dhash_distance=max_dhash_distance,
                )
                if auto_approve and record.status != "approved":
                    record = self.repo.set_status(record.id, "approved")
                records.append(record)
            return records
        finally:
            self._cleanup_dir(work_dir)

    def ingest_urls_batch(
        self,
        urls: Sequence[str],
        extra_tags: Sequence[str] = (),
        alpha: bool = False,
        start_sec: float | None = None,
        end_sec: float | None = None,
        include_ken_burns: bool = False,
        prefer_tweet_video: bool = True,
        max_duplicate_sim: float | None = 0.95,
        max_dhash_distance: int | None = 6,
        fit_mode: FitMode = "auto",
        site_config: SiteRenderConfig | None = None,
        web_session: WebSessionConfig | None = None,
        slice_long_videos: bool = False,
        long_video_threshold_sec: float = 20.0,
        clips_per_video: int = 5,
        cancel_event: threading.Event | None = None,
        look_effect: VideoLookEffect = "none",
        transition_effect: VideoTransitionEffect = "none",
        labels: Sequence[str] = (),
        generate_broll: bool = False,
        extract_media: bool = True,
        extract_primary_image: bool = True,
        extract_embedded_videos: bool = True,
        max_embedded_videos: int = 3,
        recipe: str | IngestRecipe | None = None,
    ) -> BatchIngestReport:
        report = BatchIngestReport()
        _validate_positive_finite(
            long_video_threshold_sec, "long_video_threshold_sec"
        )
        url_list = [str(url) for url in urls]
        check_cancelled(cancel_event, "batch_precapture")
        resolved_site_config = self._resolved_site_config(site_config)
        resolved_session = self._resolved_web_session(web_session)
        precapture_dir = self._work_dir()
        try:
            precaptured = self.pre_capture_websites(
                url_list,
                precapture_dir,
                site_config=resolved_site_config,
                web_session=resolved_session,
                cancel_event=cancel_event,
            )
            for url in url_list:
                try:
                    precaptured_for_url: WebCaptureResult | Exception | None = None
                    try:
                        if classify_url(url) == "website":
                            precaptured_for_url = precaptured.get(url)
                    except ValueError:
                        precaptured_for_url = None
                    records = self.ingest_url(
                        str(url),
                        extra_tags=list(extra_tags),
                        alpha=bool(alpha),
                        start_sec=start_sec,
                        end_sec=end_sec,
                        include_ken_burns=bool(include_ken_burns),
                        prefer_tweet_video=bool(prefer_tweet_video),
                        max_duplicate_sim=max_duplicate_sim,
                        max_dhash_distance=max_dhash_distance,
                        fit_mode=fit_mode,
                        site_config=resolved_site_config,
                        web_session=resolved_session,
                        slice_long_videos=bool(slice_long_videos),
                        long_video_threshold_sec=float(long_video_threshold_sec),
                        clips_per_video=int(clips_per_video),
                        cancel_event=cancel_event,
                        look_effect=look_effect,
                        transition_effect=transition_effect,
                        labels=labels,
                        generate_broll=bool(generate_broll),
                        extract_media=bool(extract_media),
                        extract_primary_image=bool(extract_primary_image),
                        extract_embedded_videos=bool(extract_embedded_videos),
                        max_embedded_videos=int(max_embedded_videos),
                        recipe=recipe,
                        _precaptured=precaptured_for_url,
                    )
                    report.created.extend(records)
                except OperationCancelledError:
                    raise
                except Exception as exc:
                    report.errors.append(
                        (str(url), type(exc).__name__, str(exc))
                    )
        finally:
            self._cleanup_dir(precapture_dir)
        return report


__all__ = [
    "BatchIngestReport",
    "IngestPipeline",
    "UrlGroupBucket",
    "UrlGroupItem",
    "UrlGroupingPlan",
    "UrlKind",
    "UrlPlanAction",
    "classify_url",
    "group_urls_for_ingest",
    "is_static_site_mode",
    "should_dedup_by_anchor",
]
