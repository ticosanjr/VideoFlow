"""Embeddings locais (SigLIP) e busca semântica anti-repetição."""

from __future__ import annotations

import math
import re
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal, Protocol, runtime_checkable

import numpy as np
from pydantic import BaseModel, Field, model_validator

from broll_factory.config import Settings
from broll_factory.db import (
    AssetNotFoundError,
    AssetRecord,
    AssetRepository,
    AssetStatus,
    EmbeddingRow,
    MediaType,
    OrientationFilter,
    normalize_tag,
)

_DEFAULT_MODEL_ID = "google/siglip-base-patch16-256-multilingual"
EmbedDeviceChoice = Literal["auto", "cuda", "cpu"]


@runtime_checkable
class Embedder(Protocol):
    """Contrato de um embedder multimodal (vetores 1D float32 normalizados)."""

    model_id: str

    def embed_image(self, image_path: Path) -> np.ndarray:
        """Gera o vetor L2-normalizado de uma imagem."""
        ...

    def embed_text(self, text: str) -> np.ndarray:
        """Gera o vetor L2-normalizado de um texto."""
        ...


def _normalize_vector(vector: np.ndarray) -> np.ndarray:
    arr = np.asarray(vector, dtype=np.float32).reshape(-1)
    norm = float(np.linalg.norm(arr))
    if norm > 0:
        arr = (arr / norm).astype(np.float32)
    return arr


class SiglipEmbedder:
    """Embedder SigLIP local com carregamento preguiçoso (lazy) do modelo."""

    def __init__(
        self,
        model_id_or_settings: str | Settings = _DEFAULT_MODEL_ID,
        device: EmbedDeviceChoice = "auto",
        *,
        settings: Settings | None = None,
        model_id: str | None = None,
        embed_device: EmbedDeviceChoice | None = None,
    ) -> None:
        resolved_settings = settings
        positional_model: str | None = None
        if isinstance(model_id_or_settings, Settings):
            resolved_settings = model_id_or_settings
        elif isinstance(model_id_or_settings, str):
            positional_model = model_id_or_settings

        final_model = model_id
        if final_model is None and positional_model is not None:
            if (
                resolved_settings is not None
                and positional_model == _DEFAULT_MODEL_ID
                and model_id_or_settings is not positional_model
            ):
                final_model = resolved_settings.embed_model_id
            else:
                final_model = positional_model
        if final_model is None and resolved_settings is not None:
            final_model = resolved_settings.embed_model_id
        self.model_id: str = final_model or _DEFAULT_MODEL_ID

        requested: EmbedDeviceChoice = device
        if embed_device is not None:
            requested = embed_device
        elif requested == "auto" and resolved_settings is not None:
            requested = resolved_settings.embed_device
        self._requested_device: EmbedDeviceChoice = requested
        self._processor: Any = None
        self._model: Any = None
        self._torch: Any = None
        self._device: str | None = None

    @property
    def device(self) -> str:
        """Dispositivo resolvido (sem carregar o modelo)."""
        if self._device is not None:
            return self._device
        if self._requested_device == "cpu":
            return "cpu"
        if self._requested_device == "cuda":
            return "cuda"
        try:
            import torch
        except ImportError:
            return "cpu"
        return "cuda" if bool(torch.cuda.is_available()) else "cpu"

    def _ensure_loaded(self) -> tuple[Any, Any, Any, str]:
        if (
            self._processor is not None
            and self._model is not None
            and self._torch is not None
            and self._device is not None
        ):
            return self._processor, self._model, self._torch, self._device
        try:
            import torch
            from transformers import AutoModel, AutoProcessor
        except ImportError as exc:
            raise RuntimeError(
                "transformers/torch não instalados para embeddings SigLIP; "
                "instale o extra de IA com: pip install \"broll-factory[ai]\""
            ) from exc
        if self._requested_device == "cuda":
            if not bool(torch.cuda.is_available()):
                raise RuntimeError(
                    "embed_device='cuda' solicitado, mas CUDA/GPU indisponível"
                )
            resolved_device = "cuda"
        elif self._requested_device == "cpu":
            resolved_device = "cpu"
        else:
            resolved_device = "cuda" if bool(torch.cuda.is_available()) else "cpu"
        processor = AutoProcessor.from_pretrained(self.model_id)
        model = AutoModel.from_pretrained(self.model_id)
        model.to(resolved_device)
        model.eval()
        self._processor = processor
        self._model = model
        self._torch = torch
        self._device = resolved_device
        return processor, model, torch, resolved_device

    def embed_image(self, image_path: Path) -> np.ndarray:
        from PIL import Image

        processor, model, torch, device = self._ensure_loaded()
        with Image.open(Path(image_path)) as image:
            rgb = image.convert("RGB")
            inputs = processor(images=rgb, return_tensors="pt")
            pixel_values = inputs["pixel_values"].to(device)
            with torch.no_grad():
                features = model.get_image_features(pixel_values=pixel_values)
        vector: np.ndarray = np.asarray(
            features[0].detach().cpu().numpy(), dtype=np.float32
        )
        return _normalize_vector(vector)

    def embed_text(self, text: str) -> np.ndarray:
        processor, model, torch, device = self._ensure_loaded()
        inputs = processor(text=[text], return_tensors="pt", padding=True)
        input_ids = inputs["input_ids"].to(device)
        attention_mask = inputs.get("attention_mask")
        with torch.no_grad():
            if attention_mask is not None:
                features = model.get_text_features(
                    input_ids=input_ids, attention_mask=attention_mask.to(device)
                )
            else:
                features = model.get_text_features(input_ids=input_ids)
        vector: np.ndarray = np.asarray(
            features[0].detach().cpu().numpy(), dtype=np.float32
        )
        return _normalize_vector(vector)


class SearchHit(BaseModel):
    """Um resultado da busca semântica com seus scores."""

    asset_id: int
    score: float = 0.0
    cosine_similarity: float = 0.0
    base_similarity: float = 0.0
    final_score: float | None = None
    penalty: float = 0.0
    asset: AssetRecord | None = None

    @model_validator(mode="after")
    def _sync_scores(self) -> SearchHit:
        fields_set = self.model_fields_set
        if self.final_score is None:
            self.final_score = self.score
        elif "score" not in fields_set and "final_score" in fields_set:
            self.score = float(self.final_score)
        if "cosine_similarity" not in fields_set and "score" in fields_set:
            self.cosine_similarity = self.score
        if "base_similarity" not in fields_set:
            if "cosine_similarity" in fields_set:
                self.base_similarity = self.cosine_similarity
            elif "score" in fields_set:
                self.base_similarity = self.score
        return self

    @property
    def id(self) -> int:
        return self.asset_id


class BatchSearchQuery(BaseModel):
    """Uma consulta do ``search_batch`` (contrato de busca em lote)."""

    query: str
    media_type: MediaType = "video"
    tags: list[str] | None = None
    prefer_tags: list[str] | None = None
    orientation: OrientationFilter = "any"
    min_duration_sec: float | None = None
    max_duration_sec: float | None = None
    min_bpm: float | None = None
    max_bpm: float | None = None
    min_score: float | None = None
    limit: int = 2


class BatchSearchItemResult(BaseModel):
    """Resultado de um slot do ``search_batch``."""

    query: str
    media_type: MediaType
    hits: list[SearchHit] = Field(default_factory=list)
    count: int = 0


class BatchSearchResponse(BaseModel):
    """Resposta completa do ``search_batch``."""

    results: list[BatchSearchItemResult] = Field(default_factory=list)
    query_count: int = 0
    claimed_ids: list[int] = Field(default_factory=list)


def _validate_duration_range(
    min_duration_sec: float | None, max_duration_sec: float | None
) -> None:
    if (
        min_duration_sec is not None
        and max_duration_sec is not None
        and float(min_duration_sec) > float(max_duration_sec)
    ):
        raise ValueError("min_duration_sec deve ser <= max_duration_sec")


def _orientation_matches(asset: AssetRecord, orientation: OrientationFilter) -> bool:
    if orientation == "landscape":
        return int(asset.width) >= int(asset.height) and int(asset.width) > 0
    if orientation == "portrait":
        return int(asset.height) > int(asset.width) and int(asset.height) > 0
    return True


def _asset_passes_filters(
    asset: AssetRecord | None,
    *,
    orientation: OrientationFilter,
    min_duration_sec: float | None,
    max_duration_sec: float | None,
    min_bpm: float | None = None,
    max_bpm: float | None = None,
) -> bool:
    if (
        orientation == "any"
        and min_duration_sec is None
        and max_duration_sec is None
        and min_bpm is None
        and max_bpm is None
    ):
        return True
    if asset is None:
        return False
    if not _orientation_matches(asset, orientation):
        return False
    if min_duration_sec is not None and float(asset.duration_sec) < float(
        min_duration_sec
    ):
        return False
    if max_duration_sec is not None and float(asset.duration_sec) > float(
        max_duration_sec
    ):
        return False
    if min_bpm is not None or max_bpm is not None:
        if asset.bpm is None:
            return False
        if min_bpm is not None and float(asset.bpm) < float(min_bpm):
            return False
        if max_bpm is not None and float(asset.bpm) > float(max_bpm):
            return False
    return True


def _normalized_iso(value: datetime | None) -> str:
    if value is None:
        return datetime.min.replace(tzinfo=UTC).isoformat()
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).isoformat()


def _align_timezone(value: datetime, reference: datetime) -> datetime:
    if (value.tzinfo is None) != (reference.tzinfo is None):
        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value.astimezone(UTC)
    return value


def _latest_datetime(first: datetime | None, second: datetime | None) -> datetime | None:
    if first is None:
        return second
    if second is None:
        return first
    return max(first, _align_timezone(second, first))


class SemanticSearchEngine:
    """Busca cosseno (NumPy) com penalidade anti-repetição por ``last_used_at``."""

    def __init__(self, repo: AssetRepository, embedder: Embedder) -> None:
        self.repo = repo
        self.embedder = embedder

    def index_asset(self, asset_id: int) -> None:
        """Indexa o asset: imagem p/ vídeo, texto (título/descrição/tags) p/ SFX."""
        record = self.repo.get_asset(int(asset_id))
        if record is None:
            raise AssetNotFoundError(f"asset não encontrado: {asset_id}")
        if record.media_type in ("sfx", "music"):
            text = (
                f"{record.title} {record.description} {record.musical_key} "
                f"{' '.join(record.tags)}"
            ).strip()
            if not text:
                raise ValueError(f"asset {record.media_type} {asset_id} sem texto para indexação")
            sfx_vector = _normalize_vector(
                np.asarray(self.embedder.embed_text(text), dtype=np.float32)
            )
            self.repo.upsert_embedding(
                int(asset_id),
                str(self.embedder.model_id),
                sfx_vector.astype(np.float32).tobytes(),
                dim=int(sfx_vector.size),
            )
            return
        if record.thumb_path is None:
            raise FileNotFoundError(
                f"asset {asset_id} sem thumb_path para indexação"
            )
        thumb_path = Path(record.thumb_path)
        if not thumb_path.exists():
            raise FileNotFoundError(
                f"thumbnail não encontrado para indexação: {thumb_path}"
            )
        vector = _normalize_vector(
            np.asarray(self.embedder.embed_image(thumb_path), dtype=np.float32)
        )
        self.repo.upsert_embedding(
            int(asset_id),
            str(self.embedder.model_id),
            vector.astype(np.float32).tobytes(),
            dim=int(vector.size),
        )

    def search(
        self,
        query: str,
        tags: Sequence[str] | None = None,
        limit: int = 10,
        status: AssetStatus = "approved",
        recency_weight: float = 0.25,
        cooldown_hours: float = 168.0,
        now: datetime | None = None,
        prefer_tags: Sequence[str] | None = None,
        tag_boost: float = 0.12,
        min_score: float = 0.0,
        virtual_used_at: Mapping[int, datetime] | None = None,
        media_type: MediaType = "video",
        exclude_ids: Sequence[int] | None = None,
        orientation: OrientationFilter = "any",
        min_duration_sec: float | None = None,
        max_duration_sec: float | None = None,
        min_bpm: float | None = None,
        max_bpm: float | None = None,
    ) -> list[SearchHit]:
        _validate_duration_range(min_duration_sec, max_duration_sec)
        if min_bpm is not None and max_bpm is not None and float(min_bpm) > float(max_bpm):
            raise ValueError("min_bpm deve ser <= max_bpm")
        if orientation not in ("landscape", "portrait", "any"):
            raise ValueError(f"orientation inválida: {orientation!r}")
        excluded: set[int] = {int(item) for item in exclude_ids} if exclude_ids else set()
        if not isinstance(query, str) or not query.strip():
            raise ValueError("query de busca não pode ser vazia")
        if limit < 0:
            raise ValueError("limit deve ser >= 0")
        if cooldown_hours <= 0:
            raise ValueError("cooldown_hours deve ser > 0")
        if recency_weight < 0:
            raise ValueError("recency_weight deve ser >= 0")
        if not (0.0 <= float(tag_boost) <= 0.5):
            raise ValueError("tag_boost deve estar entre 0.0 e 0.5")
        if not (-1.0 <= float(min_score) <= 1.0):
            raise ValueError("min_score deve estar entre -1.0 e 1.0")
        preferred_set: set[str] = set()
        if prefer_tags:
            preferred_set = {normalize_tag(tag) for tag in prefer_tags}
        if limit == 0:
            return []
        moment = now or datetime.now(UTC)
        tag_list = list(tags) if tags is not None else None
        if media_type not in ("video", "sfx", "music"):
            raise ValueError(f"media_type inválido: {media_type!r}")
        rows = self.repo.load_embeddings(
            status=status, tags=tag_list, media_type=media_type
        )
        if not rows:
            return []
        query_vector = _normalize_vector(
            np.asarray(self.embedder.embed_text(query), dtype=np.float32)
        )
        if query_vector.size == 0:
            return []

        # Etapa 1 (zero SQL extra): pré-filtra semântica/excluídos/dimensão.
        passed: list[tuple[EmbeddingRow, float]] = []
        for row in rows:
            if int(row.asset_id) in excluded:
                continue
            if row.model_id != self.embedder.model_id:
                continue
            asset_vector_raw = np.frombuffer(row.vector, dtype=np.float32)
            if asset_vector_raw.size != query_vector.size:
                continue
            if int(row.dim) != int(asset_vector_raw.size):
                continue
            asset_vector = _normalize_vector(asset_vector_raw)
            base_sim = float(np.dot(query_vector, asset_vector))
            if base_sim < float(min_score):
                continue
            passed.append((row, base_sim))

        # Etapa 2 (1 consulta em lote): carrega todos os assets sobreviventes.
        assets_by_id: dict[int, AssetRecord] = {}
        if passed:
            get_batch = getattr(self.repo, "get_assets_by_ids", None)
            passed_ids = [int(row.asset_id) for row, _sim in passed]
            if callable(get_batch):
                assets_by_id = get_batch(passed_ids)
            else:  # mock de repositório sem o método em lote
                for passed_id in passed_ids:
                    record = self.repo.get_asset(passed_id)
                    if record is not None:
                        assets_by_id[passed_id] = record

        # Etapa 3: filtros de asset (orientation/duração/BPM) antes do limit.
        scored: list[
            tuple[float, bool, str, int, float, float, AssetRecord | None]
        ] = []
        for row, base_sim in passed:
            asset = assets_by_id.get(int(row.asset_id))
            if not _asset_passes_filters(
                asset,
                orientation=orientation,
                min_duration_sec=min_duration_sec,
                max_duration_sec=max_duration_sec,
                min_bpm=min_bpm,
                max_bpm=max_bpm,
            ):
                continue
            db_last_used = (
                asset.last_used_at
                if asset is not None and asset.last_used_at is not None
                else row.last_used_at
            )
            virtual_last = (
                virtual_used_at.get(int(row.asset_id))
                if virtual_used_at is not None
                else None
            )
            effective_last_used = _latest_datetime(db_last_used, virtual_last)
            if effective_last_used is None:
                penalty = 0.0
            else:
                aligned_last = _align_timezone(effective_last_used, moment)
                aligned_now = _align_timezone(moment, aligned_last)
                hours = max(
                    0.0, (aligned_now - aligned_last).total_seconds() / 3600.0
                )
                penalty = float(
                    recency_weight * math.exp(-hours / float(cooldown_hours))
                )
            boost = 0.0
            if preferred_set:
                asset_tags = set(asset.tags) if asset is not None else set()
                matched_ratio = len(preferred_set & asset_tags) / len(preferred_set)
                boost = float(tag_boost) * matched_ratio
            final_score = base_sim + boost - penalty
            scored.append(
                (
                    -final_score,
                    effective_last_used is not None,
                    _normalized_iso(effective_last_used),
                    int(row.asset_id),
                    base_sim,
                    penalty,
                    asset,
                )
            )
        scored.sort(key=lambda item: (item[0], item[1], item[2], item[3]))

        hits: list[SearchHit] = []
        for neg_final, _unused, _iso, asset_id, base_sim, penalty, asset in scored[
            : int(limit)
        ]:
            final_score = -neg_final
            hits.append(
                SearchHit(
                    asset_id=asset_id,
                    score=float(final_score),
                    cosine_similarity=float(base_sim),
                    base_similarity=float(base_sim),
                    final_score=float(final_score),
                    penalty=float(penalty),
                    asset=asset,
                )
            )
        return hits


    def search_sfx(
        self,
        query: str,
        tags: Sequence[str] | None = None,
        prefer_tags: Sequence[str] | None = None,
        limit: int = 5,
        status: AssetStatus = "approved",
        min_score: float = 0.0,
        recency_weight: float = 0.25,
        cooldown_hours: float = 168.0,
        virtual_used_at: Mapping[int, datetime] | None = None,
        now: datetime | None = None,
        exclude_ids: Sequence[int] | None = None,
        min_duration_sec: float | None = None,
        max_duration_sec: float | None = None,
    ) -> list[SearchHit]:
        """Busca SFX: semântica se houver embeddings compatíveis, senão lexical."""
        _validate_duration_range(min_duration_sec, max_duration_sec)
        if not isinstance(query, str) or not query.strip():
            raise ValueError("query de busca SFX não pode ser vazia")
        sfx_rows = self.repo.load_embeddings(status=status, media_type="sfx")
        has_compatible = any(
            row.model_id == self.embedder.model_id for row in sfx_rows
        )
        if has_compatible:
            return self.search(
                query,
                tags=tags,
                prefer_tags=prefer_tags,
                min_score=float(min_score),
                limit=limit,
                status=status,
                recency_weight=float(recency_weight),
                cooldown_hours=float(cooldown_hours),
                virtual_used_at=virtual_used_at,
                now=now,
                media_type="sfx",
                exclude_ids=exclude_ids,
                min_duration_sec=min_duration_sec,
                max_duration_sec=max_duration_sec,
            )
        return search_sfx_lexical(
            self.repo,
            query,
            tags=tags,
            prefer_tags=prefer_tags,
            limit=limit,
            status=status,
            virtual_used_at=virtual_used_at,
            now=now,
            exclude_ids=exclude_ids,
            min_duration_sec=min_duration_sec,
            max_duration_sec=max_duration_sec,
        )


    def search_music(
        self,
        query: str,
        tags: Sequence[str] | None = None,
        prefer_tags: Sequence[str] | None = None,
        min_bpm: float | None = None,
        max_bpm: float | None = None,
        limit: int = 5,
        status: AssetStatus = "approved",
        min_score: float = 0.0,
        recency_weight: float = 0.25,
        cooldown_hours: float = 168.0,
        virtual_used_at: Mapping[int, datetime] | None = None,
        now: datetime | None = None,
        exclude_ids: Sequence[int] | None = None,
        min_duration_sec: float | None = None,
        max_duration_sec: float | None = None,
    ) -> list[SearchHit]:
        """Busca música aprovada: semântica com filtro de BPM ou fallback lexical."""
        _validate_duration_range(min_duration_sec, max_duration_sec)
        if not isinstance(query, str) or not query.strip():
            raise ValueError("query de busca de música não pode ser vazia")
        if min_bpm is not None and max_bpm is not None and float(min_bpm) > float(max_bpm):
            raise ValueError("min_bpm deve ser <= max_bpm")
        music_rows = self.repo.load_embeddings(status=status, media_type="music")
        has_compatible = any(
            row.model_id == self.embedder.model_id for row in music_rows
        )
        if not has_compatible:
            return search_music_lexical(
                self.repo,
                query,
                tags=tags,
                prefer_tags=prefer_tags,
                min_bpm=min_bpm,
                max_bpm=max_bpm,
                limit=limit,
                status=status,
                virtual_used_at=virtual_used_at,
                now=now,
                exclude_ids=exclude_ids,
                min_duration_sec=min_duration_sec,
                max_duration_sec=max_duration_sec,
            )
        return self.search(
            query,
            tags=tags,
            prefer_tags=prefer_tags,
            min_score=float(min_score),
            limit=limit,
            status=status,
            recency_weight=float(recency_weight),
            cooldown_hours=float(cooldown_hours),
            virtual_used_at=virtual_used_at,
            now=now,
            media_type="music",
            exclude_ids=exclude_ids,
            min_duration_sec=min_duration_sec,
            max_duration_sec=max_duration_sec,
            min_bpm=min_bpm,
            max_bpm=max_bpm,
        )

    def search_batch(
        self,
        queries: Sequence[BatchSearchQuery],
        *,
        exclude_ids: Sequence[int] = (),
        deduplicate_across_batch: bool = True,
        default_min_score: float = 0.0,
        status: AssetStatus = "approved",
        now: datetime | None = None,
    ) -> BatchSearchResponse:
        """Busca em lote garantindo zero repetição entre slots (se deduplicar)."""
        query_list = list(queries)
        if not (1 <= len(query_list) <= 200):
            raise ValueError("search_batch requer entre 1 e 200 queries")
        initial_excluded: set[int] = {int(item) for item in exclude_ids}
        claimed: set[int] = set(initial_excluded)
        newly_claimed: list[int] = []
        results: list[BatchSearchItemResult] = []
        for item in query_list:
            _validate_duration_range(item.min_duration_sec, item.max_duration_sec)
            effective_exclude: set[int] = (
                set(claimed) if deduplicate_across_batch else set(initial_excluded)
            )
            resolved_min_score = (
                float(item.min_score)
                if item.min_score is not None
                else float(default_min_score)
            )
            if item.media_type == "video":
                hits = self.search(
                    item.query,
                    tags=item.tags,
                    prefer_tags=item.prefer_tags,
                    limit=int(item.limit),
                    status=status,
                    now=now,
                    min_score=resolved_min_score,
                    media_type="video",
                    exclude_ids=sorted(effective_exclude),
                    orientation=item.orientation,
                    min_duration_sec=item.min_duration_sec,
                    max_duration_sec=item.max_duration_sec,
                )
            elif item.media_type == "sfx":
                hits = self.search_sfx(
                    item.query,
                    tags=item.tags,
                    prefer_tags=item.prefer_tags,
                    limit=int(item.limit),
                    status=status,
                    min_score=resolved_min_score,
                    now=now,
                    exclude_ids=sorted(effective_exclude),
                    min_duration_sec=item.min_duration_sec,
                    max_duration_sec=item.max_duration_sec,
                )
            else:
                hits = self.search_music(
                    item.query,
                    tags=item.tags,
                    prefer_tags=item.prefer_tags,
                    min_bpm=item.min_bpm,
                    max_bpm=item.max_bpm,
                    limit=int(item.limit),
                    status=status,
                    min_score=resolved_min_score,
                    now=now,
                    exclude_ids=sorted(effective_exclude),
                    min_duration_sec=item.min_duration_sec,
                    max_duration_sec=item.max_duration_sec,
                )
            results.append(
                BatchSearchItemResult(
                    query=str(item.query),
                    media_type=item.media_type,
                    hits=list(hits),
                    count=len(list(hits)),
                )
            )
            if deduplicate_across_batch:
                for hit in hits:
                    hit_id = int(hit.asset_id)
                    if hit_id not in claimed:
                        claimed.add(hit_id)
                        newly_claimed.append(hit_id)
        return BatchSearchResponse(
            results=results,
            query_count=len(results),
            claimed_ids=newly_claimed,
        )


def _tokenize_text(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", str(text).lower()))


def _lexical_search(
    repo: AssetRepository,
    query: str,
    media_type: MediaType,
    tags: Sequence[str] | None = None,
    prefer_tags: Sequence[str] | None = None,
    limit: int = 5,
    status: AssetStatus = "approved",
    virtual_used_at: Mapping[int, datetime] | None = None,
    now: datetime | None = None,
    min_bpm: float | None = None,
    max_bpm: float | None = None,
    exclude_ids: Sequence[int] | None = None,
    orientation: OrientationFilter = "any",
    min_duration_sec: float | None = None,
    max_duration_sec: float | None = None,
) -> list[SearchHit]:
    _validate_duration_range(min_duration_sec, max_duration_sec)
    if orientation not in ("landscape", "portrait", "any"):
        raise ValueError(f"orientation inválida: {orientation!r}")
    excluded: set[int] = {int(item) for item in exclude_ids} if exclude_ids else set()
    if not isinstance(query, str) or not query.strip():
        raise ValueError("query de busca não pode ser vazia")
    if int(limit) < 0:
        raise ValueError("limit deve ser >= 0")
    if min_bpm is not None and max_bpm is not None and float(min_bpm) > float(max_bpm):
        raise ValueError("min_bpm deve ser <= max_bpm")
    if int(limit) == 0:
        return []
    preferred_set = (
        {normalize_tag(tag) for tag in prefer_tags} if prefer_tags else set()
    )
    moment = now or datetime.now(UTC)
    query_tokens = _tokenize_text(query)
    candidates = repo.search_assets_by_text(
        query, media_type=media_type, status=status, tags=tags, limit=100000
    )
    scored: list[tuple[float, bool, str, int, float, float, AssetRecord]] = []
    for asset in candidates:
        if int(asset.id) in excluded:
            continue
        if not _asset_passes_filters(
            asset,
            orientation=orientation,
            min_duration_sec=min_duration_sec,
            max_duration_sec=max_duration_sec,
        ):
            continue
        if min_bpm is not None or max_bpm is not None:
            if asset.bpm is None:
                continue
            if min_bpm is not None and float(asset.bpm) < float(min_bpm):
                continue
            if max_bpm is not None and float(asset.bpm) > float(max_bpm):
                continue
        field_tokens = _tokenize_text(asset.title) | _tokenize_text(asset.description)
        for tag in asset.tags:
            field_tokens |= _tokenize_text(tag)
        overlap = len(query_tokens & field_tokens)
        overlap_ratio = (overlap / len(query_tokens)) if query_tokens else 0.0
        boost = 0.0
        if preferred_set:
            matched_ratio = len(preferred_set & set(asset.tags)) / len(preferred_set)
            boost = 0.12 * matched_ratio
        virtual_last = (
            virtual_used_at.get(int(asset.id)) if virtual_used_at is not None else None
        )
        effective_last = _latest_datetime(asset.last_used_at, virtual_last)
        penalty = 0.0
        if effective_last is not None:
            aligned_last = _align_timezone(effective_last, moment)
            aligned_now = _align_timezone(moment, aligned_last)
            hours = max(0.0, (aligned_now - aligned_last).total_seconds() / 3600.0)
            penalty = float(0.25 * math.exp(-hours / 168.0))
        final_score = overlap_ratio + boost - penalty
        scored.append(
            (
                -final_score,
                effective_last is not None,
                _normalized_iso(effective_last),
                int(asset.id),
                float(overlap_ratio),
                float(penalty),
                asset,
            )
        )
    scored.sort(key=lambda item: (item[0], item[1], item[2], item[3]))
    return [
        SearchHit(
            asset_id=asset_id,
            score=float(-neg_final),
            cosine_similarity=float(base_sim),
            base_similarity=float(base_sim),
            final_score=float(-neg_final),
            penalty=float(penalty),
            asset=asset,
        )
        for neg_final, _unused, _iso, asset_id, base_sim, penalty, asset in scored[
            : int(limit)
        ]
    ]


def search_sfx_lexical(
    repo: AssetRepository,
    query: str,
    tags: Sequence[str] | None = None,
    prefer_tags: Sequence[str] | None = None,
    limit: int = 5,
    status: AssetStatus = "approved",
    virtual_used_at: Mapping[int, datetime] | None = None,
    now: datetime | None = None,
    exclude_ids: Sequence[int] | None = None,
    min_duration_sec: float | None = None,
    max_duration_sec: float | None = None,
) -> list[SearchHit]:
    """Fallback lexical determinístico de SFX (sem embedder/GPU)."""
    return _lexical_search(
        repo,
        query,
        "sfx",
        tags=tags,
        prefer_tags=prefer_tags,
        limit=limit,
        status=status,
        virtual_used_at=virtual_used_at,
        now=now,
        exclude_ids=exclude_ids,
        min_duration_sec=min_duration_sec,
        max_duration_sec=max_duration_sec,
    )


def search_music_lexical(
    repo: AssetRepository,
    query: str,
    tags: Sequence[str] | None = None,
    prefer_tags: Sequence[str] | None = None,
    min_bpm: float | None = None,
    max_bpm: float | None = None,
    limit: int = 5,
    status: AssetStatus = "approved",
    virtual_used_at: Mapping[int, datetime] | None = None,
    now: datetime | None = None,
    exclude_ids: Sequence[int] | None = None,
    min_duration_sec: float | None = None,
    max_duration_sec: float | None = None,
) -> list[SearchHit]:
    """Fallback lexical determinístico de música com filtro opcional de BPM."""
    return _lexical_search(
        repo,
        query,
        "music",
        tags=tags,
        prefer_tags=prefer_tags,
        limit=limit,
        status=status,
        virtual_used_at=virtual_used_at,
        now=now,
        min_bpm=min_bpm,
        max_bpm=max_bpm,
        exclude_ids=exclude_ids,
        min_duration_sec=min_duration_sec,
        max_duration_sec=max_duration_sec,
    )


__all__ = [
    "BatchSearchItemResult",
    "BatchSearchQuery",
    "BatchSearchResponse",
    "Embedder",
    "SiglipEmbedder",
    "SearchHit",
    "SemanticSearchEngine",
    "search_music_lexical",
    "search_sfx_lexical",
]
