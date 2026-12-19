"""Matcher de roteiro/SRT: plano determinístico de B-rolls + lacunas."""

from __future__ import annotations

import hashlib
import re
import unicodedata
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from vf_vault.db import AssetRecord, AssetRepository, MediaType
from vf_vault.search.embedder import (
    SearchHit,
    SemanticSearchEngine,
    _latest_datetime,
    _normalized_iso,
    search_music_lexical,
    search_sfx_lexical,
)

_TIMESTAMP_RE = re.compile(
    r"(\d+):(\d{2}):(\d{2})[,.](\d{1,3})\s+-->\s+(\d+):(\d{2}):(\d{2})[,.](\d{1,3})"
)
_TAG_RE = re.compile(r"<[^>]+>")
_WHITESPACE_RE = re.compile(r"\s+")

min_cooldown_uses = 3
MIN_COOLDOWN_USES = min_cooldown_uses
GAIN_JITTER_MIN_DB = -2.0
GAIN_JITTER_MAX_DB = 2.0


def gain_jitter_db(
    asset_id: int,
    occurrence: int = 0,
    *,
    seed: str = "",
) -> float:
    """Deterministic micro-variation in dB within [-2.0, +2.0]."""
    material = f"{seed}|{int(asset_id)}|{int(occurrence)}".encode()
    digest = hashlib.sha256(material).digest()
    unit = int.from_bytes(digest[:8], "big") / float((1 << 64) - 1)
    value = GAIN_JITTER_MIN_DB + unit * (
        GAIN_JITTER_MAX_DB - GAIN_JITTER_MIN_DB
    )
    return round(value, 4)


def apply_cooldown_policy(
    asset_ids: Sequence[int],
    recent_used_ids: Sequence[int] = (),
    *,
    cooldown_window: int = min_cooldown_uses,
    pool_total: int | None = None,
) -> tuple[list[int], bool]:
    """Block recent IDs unless the total pool is no larger than the window."""
    if int(cooldown_window) < 0:
        raise ValueError("cooldown_window deve ser >= 0")
    ids = [int(item) for item in asset_ids]
    window = int(cooldown_window)
    if window == 0 or not recent_used_ids:
        return ids, False
    blocked = {int(item) for item in list(recent_used_ids)[-window:]}
    allowed = [item for item in ids if item not in blocked]
    if allowed:
        return allowed, False
    total = len(ids) if pool_total is None else int(pool_total)
    if ids and total <= window:
        return ids, True
    return [], False


class ScriptCue(BaseModel):
    """Uma fala/cena do roteiro com seu intervalo e tags desejadas."""

    index: int
    start_sec: float
    end_sec: float
    text: str
    required_tags: list[str] = Field(default_factory=list)
    prefer_tags: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _validate_cue(self) -> ScriptCue:
        if not (0.0 <= float(self.start_sec) < float(self.end_sec)):
            raise ValueError("ScriptCue exige 0.0 <= start_sec < end_sec")
        if not self.text.strip():
            raise ValueError("ScriptCue exige texto não vazio")
        return self


class MatchedSlot(BaseModel):
    """Cue casado com um asset aprovado do banco local."""

    cue_index: int
    start_sec: float
    end_sec: float
    query: str
    asset_id: int
    file_path: str
    duration_sec: float
    has_alpha: bool
    tags: list[str]
    score: float
    base_similarity: float


class GapSlot(BaseModel):
    """Cue sem match local acima do limiar (fallback é do orquestrador externo)."""

    cue_index: int
    start_sec: float
    end_sec: float
    query: str
    reason: Literal["no_match_above_threshold", "no_candidates"]
    best_similarity: float | None = None


class SfxSuggestion(BaseModel):
    """SFX sugerido para o início de um slot casado."""

    cue_index: int
    start_sec: float
    trigger_reason: str
    asset_id: int
    file_path: str
    duration_sec: float
    tags: list[str]
    score: float
    gain_jitter_db: float = 0.0
    cooldown_relaxed: bool = False


class MusicTrackPlan(BaseModel):
    """Segmento de música de fundo posicionado na timeline do plano."""

    asset_id: int
    file_path: str
    title: str
    start_sec: float
    end_sec: float
    duration_sec: float
    bpm: float | None = None
    tags: list[str] = Field(default_factory=list)
    score: float = 0.0
    gain_jitter_db: float = 0.0
    cooldown_relaxed: bool = False


class MatchPlan(BaseModel):
    """Plano completo de casamento roteiro→B-rolls."""

    total_cues: int
    matched_count: int
    gap_count: int
    coverage_ratio: float
    matched: list[MatchedSlot] = Field(default_factory=list)
    sfx_suggestions: list[SfxSuggestion] = Field(default_factory=list)
    music_tracks: list[MusicTrackPlan] = Field(default_factory=list)
    gaps: list[GapSlot] = Field(default_factory=list)


class ScriptAssetSuggestion(BaseModel):
    """Um candidato de asset sugerido para um cue de roteiro."""

    asset_id: int
    media_type: MediaType
    title: str = ""
    file_path: str = ""
    duration_sec: float = 0.0
    source_url: str | None = None
    tags: list[str] = Field(default_factory=list)
    labels: list[str] = Field(default_factory=list)
    score: float = 0.0
    reason: str = ""


class CueSuggestions(BaseModel):
    """Sugestões de um cue, estritamente separadas por classe de mídia."""

    cue_index: int
    start_sec: float
    end_sec: float
    query: str
    videos: list[ScriptAssetSuggestion] = Field(default_factory=list)
    images: list[ScriptAssetSuggestion] = Field(default_factory=list)
    sfx: list[ScriptAssetSuggestion] = Field(default_factory=list)
    music: list[ScriptAssetSuggestion] = Field(default_factory=list)


class ScriptSuggestionReport(BaseModel):
    """Relatório de sugestões multi-classe para roteiro texto livre ou SRT."""

    total_cues: int
    cues: list[CueSuggestions] = Field(default_factory=list)


def _timestamp_to_sec(hours: str, minutes: str, seconds: str, millis: str) -> float:
    return (
        int(hours) * 3600.0
        + int(minutes) * 60.0
        + int(seconds)
        + int(millis.ljust(3, "0")) / 1000.0
    )


def _clean_cue_text(raw_text: str) -> str:
    without_tags = _TAG_RE.sub("", raw_text)
    return _WHITESPACE_RE.sub(" ", without_tags).strip()


def parse_srt(content: str) -> list[ScriptCue]:
    """Parseia conteúdo SRT (BOM/CRLF, `,` ou `.` nos ms) em cues."""
    if not isinstance(content, str):
        raise ValueError("conteúdo SRT deve ser str")
    text = content.lstrip("\ufeff")
    if not text.strip():
        raise ValueError("conteúdo SRT vazio: nenhum bloco válido encontrado")
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    blocks = re.split(r"\n\s*\n", normalized)
    cues: list[ScriptCue] = []
    for block in blocks:
        lines = [line.strip() for line in block.split("\n") if line.strip()]
        if not lines:
            continue
        cue_index: int | None = None
        timing_line: str | None = None
        cue_text_lines: list[str] = []
        if lines[0].isdigit():
            cue_index = int(lines[0])
            if len(lines) >= 2:
                timing_line = lines[1]
                cue_text_lines = lines[2:]
        else:
            timing_line = lines[0]
            cue_text_lines = lines[1:]
        if timing_line is None:
            continue
        match = _TIMESTAMP_RE.search(timing_line)
        if match is None:
            continue
        start_sec = _timestamp_to_sec(*match.group(1, 2, 3, 4))
        end_sec = _timestamp_to_sec(*match.group(5, 6, 7, 8))
        clean_text = _clean_cue_text(" ".join(cue_text_lines))
        if not clean_text:
            continue
        index = cue_index if cue_index is not None else len(cues) + 1
        try:
            cues.append(
                ScriptCue(
                    index=index,
                    start_sec=float(start_sec),
                    end_sec=float(end_sec),
                    text=clean_text,
                )
            )
        except ValueError:
            continue
    if not cues:
        raise ValueError("nenhum bloco SRT válido encontrado")
    return cues


def build_cues_from_srt(content_or_path: str | Path) -> list[ScriptCue]:
    """Monta cues a partir de conteúdo SRT ou de um caminho `.srt` existente."""
    if isinstance(content_or_path, Path):
        content = content_or_path.read_text(encoding="utf-8-sig")
        return parse_srt(content)
    text = str(content_or_path)
    if "\n" not in text and "-->" not in text:
        candidate = Path(text)
        if candidate.exists():
            return parse_srt(candidate.read_text(encoding="utf-8-sig"))
    return parse_srt(text)


def parse_script_or_srt(
    content: str, *, default_cue_sec: float = 6.0
) -> list[ScriptCue]:
    """Parseia SRT (se houver ``-->``) ou roteiro livre em cues sequenciais."""
    if not isinstance(content, str):
        raise ValueError("roteiro deve ser str")
    if float(default_cue_sec) <= 0:
        raise ValueError("default_cue_sec deve ser > 0")
    if "-->" in content:
        return parse_srt(content)
    cleaned = content.lstrip("\ufeff")
    if not cleaned.strip():
        raise ValueError("roteiro vazio: nenhum cue encontrado")
    normalized = cleaned.replace("\r\n", "\n").replace("\r", "\n")
    texts = [
        text
        for line in normalized.split("\n")
        if (text := _clean_cue_text(line))
    ]
    if not texts:
        raise ValueError("roteiro vazio: nenhum cue encontrado")
    cue_duration = float(default_cue_sec)
    cues: list[ScriptCue] = []
    for position, text in enumerate(texts):
        start_sec = position * cue_duration
        cues.append(
            ScriptCue(
                index=position + 1,
                start_sec=start_sec,
                end_sec=start_sec + cue_duration,
                text=text,
            )
        )
    return cues


def _merged_tag_lists(first: list[str], second: list[str]) -> list[str]:
    return list(dict.fromkeys([*first, *second]))


def group_cues_into_windows(
    cues: Sequence[ScriptCue],
    min_window_sec: float = 2.0,
    max_window_sec: float = 8.0,
) -> list[ScriptCue]:
    """Agrupa cues curtos consecutivos em janelas de ``min..max`` segundos."""
    if float(min_window_sec) <= 0:
        raise ValueError("min_window_sec deve ser > 0")
    if float(min_window_sec) > float(max_window_sec):
        raise ValueError("min_window_sec deve ser <= max_window_sec")
    windows: list[ScriptCue] = []
    current: ScriptCue | None = None
    for cue in cues:
        if current is None:
            current = cue.model_copy(deep=True)
        else:
            merged_duration = float(cue.end_sec) - float(current.start_sec)
            if merged_duration <= float(max_window_sec):
                current = current.model_copy(
                    update={
                        "end_sec": float(cue.end_sec),
                        "text": f"{current.text} {cue.text}",
                        "required_tags": _merged_tag_lists(
                            current.required_tags, cue.required_tags
                        ),
                        "prefer_tags": _merged_tag_lists(
                            current.prefer_tags, cue.prefer_tags
                        ),
                    },
                    deep=True,
                )
            else:
                windows.append(current)
                current = cue.model_copy(deep=True)
        if current is not None and (
            float(current.end_sec) - float(current.start_sec) >= float(min_window_sec)
        ):
            windows.append(current)
            current = None
    if current is not None:
        windows.append(current)
    return windows


def _slot_from_hit(cue: ScriptCue, hit: SearchHit) -> MatchedSlot:
    asset = hit.asset
    file_path = str(asset.file_path) if asset is not None else ""
    duration = float(asset.duration_sec) if asset is not None else 0.0
    has_alpha = bool(asset.has_alpha) if asset is not None else False
    tags = list(asset.tags) if asset is not None else []
    return MatchedSlot(
        cue_index=int(cue.index),
        start_sec=float(cue.start_sec),
        end_sec=float(cue.end_sec),
        query=cue.text,
        asset_id=int(hit.asset_id),
        file_path=file_path,
        duration_sec=duration,
        has_alpha=has_alpha,
        tags=tags,
        score=float(hit.score),
        base_similarity=float(hit.base_similarity),
    )


def match_cues(
    cues: Sequence[ScriptCue],
    search_engine: SemanticSearchEngine,
    min_score: float = 0.22,
    allow_intra_video_reuse: bool = False,
    now: datetime | None = None,
    *,
    recent_used_ids: Sequence[int] = (),
    cooldown_window: int = min_cooldown_uses,
) -> MatchPlan:
    """Casa cues em sequência sem repetir asset no mesmo vídeo (anti-repetição)."""
    if int(cooldown_window) < 0:
        raise ValueError("cooldown_window deve ser >= 0")
    cue_list = list(cues)
    if not cue_list:
        return MatchPlan(
            total_cues=0,
            matched_count=0,
            gap_count=0,
            coverage_ratio=0.0,
            matched=[],
            gaps=[],
        )
    ref_now = now or datetime.now(UTC)
    used_in_video: dict[int, datetime] = {}
    used_ids: set[int] = set()
    window = int(cooldown_window)
    blocked_ids = (
        {int(item) for item in list(recent_used_ids)[-window:]}
        if window > 0 and recent_used_ids
        else set()
    )
    pool_total: int | None = None
    repo_obj = getattr(search_engine, "repo", None)
    count_fn = getattr(repo_obj, "count_assets", None)
    if callable(count_fn):
        try:
            pool_total = int(count_fn(status="approved", media_type="video"))
        except (TypeError, ValueError):
            pool_total = None
    relax_blocked = bool(
        blocked_ids
        and pool_total is not None
        and pool_total <= window
    )
    matched: list[MatchedSlot] = []
    gaps: list[GapSlot] = []

    for cue in cue_list:
        hits = search_engine.search(
            cue.text,
            tags=list(cue.required_tags) or None,
            prefer_tags=list(cue.prefer_tags) or None,
            min_score=float(min_score),
            limit=max(10, len(used_ids) + 5),
            virtual_used_at=dict(used_in_video),
            now=ref_now,
        )
        chosen: SearchHit | None = None
        if allow_intra_video_reuse:
            eligible = [
                hit
                for hit in hits
                if relax_blocked or int(hit.asset_id) not in blocked_ids
            ]
            chosen = eligible[0] if eligible else None
        else:
            for hit in hits:
                hit_id = int(hit.asset_id)
                if hit_id in used_ids:
                    continue
                if hit_id in blocked_ids and not relax_blocked:
                    continue
                chosen = hit
                break
        if chosen is None:
            best_similarity = float(hits[0].base_similarity) if hits else None
            gaps.append(
                GapSlot(
                    cue_index=int(cue.index),
                    start_sec=float(cue.start_sec),
                    end_sec=float(cue.end_sec),
                    query=cue.text,
                    reason="no_match_above_threshold",
                    best_similarity=best_similarity,
                )
            )
            continue
        asset_id = int(chosen.asset_id)
        slot = _slot_from_hit(cue, chosen)
        if not slot.file_path:
            repo = getattr(search_engine, "repo", None)
            get_asset = getattr(repo, "get_asset", None)
            if callable(get_asset):
                asset = get_asset(asset_id)
                if asset is not None:
                    slot.file_path = str(asset.file_path)
                    slot.duration_sec = float(asset.duration_sec)
                    slot.has_alpha = bool(asset.has_alpha)
                    slot.tags = list(asset.tags)
        matched.append(slot)
        used_in_video[asset_id] = ref_now
        used_ids.add(asset_id)

    total = len(cue_list)
    return MatchPlan(
        total_cues=total,
        matched_count=len(matched),
        gap_count=len(gaps),
        coverage_ratio=(len(matched) / total) if total else 0.0,
        matched=matched,
        gaps=gaps,
    )


_SFX_TAGS_BY_BROLL_TAG: dict[str, tuple[str, ...]] = {
    "tipo:tweet": ("sfx:pop", "sfx:notification"),
    "tipo:tweet-video": ("sfx:pop", "sfx:notification"),
    "tipo:site3d": ("sfx:whoosh",),
    "tipo:headline": ("sfx:impact", "sfx:whoosh"),
    "tipo:quote": ("sfx:click", "sfx:pop"),
    "tipo:kenburns": ("sfx:whoosh",),
    "tipo:stat": ("sfx:pop", "sfx:click"),
    "tipo:comparison": ("sfx:whoosh", "sfx:pop"),
    "tipo:chart": ("sfx:whoosh", "sfx:pop"),
    "tipo:code": ("sfx:typing", "sfx:click"),
    "tipo:list": ("sfx:click", "sfx:pop"),
    "tipo:comment": ("sfx:pop", "sfx:notification"),
    "tipo:news": ("sfx:impact", "sfx:whoosh"),
    "tipo:lower-third": ("sfx:whoosh", "sfx:pop"),
    "tipo:chapter": ("sfx:impact", "sfx:riser"),
    "tipo:metrics": ("sfx:pop", "sfx:click"),
}


def _desired_sfx_tags(slot: MatchedSlot) -> tuple[list[str], str]:
    desired: list[str] = []
    trigger_tag = ""
    for tag in slot.tags:
        mapped = _SFX_TAGS_BY_BROLL_TAG.get(tag)
        if not mapped:
            continue
        if not trigger_tag:
            trigger_tag = tag
        for sfx_tag in mapped:
            if sfx_tag not in desired:
                desired.append(sfx_tag)
    return desired, trigger_tag


def _approved_sfx_pool(repo: AssetRepository) -> list[AssetRecord]:
    try:
        return list(
            repo.list_assets(status="approved", media_type="sfx", limit=100000)
        )
    except TypeError:
        return [
            asset
            for asset in repo.list_assets(status="approved", limit=100000)
            if getattr(asset, "media_type", "video") == "sfx"
        ]


def attach_sfx_suggestions(
    plan: MatchPlan,
    repo: AssetRepository,
    search_engine: SemanticSearchEngine | None = None,
    min_gap_sec: float = 3.0,
    now: datetime | None = None,
    *,
    recent_used_ids: Sequence[int] = (),
    cooldown_window: int = min_cooldown_uses,
) -> MatchPlan:
    """Anexa sugestões de SFX aos slots casados, com cooldown anti-repetição."""
    if float(min_gap_sec) < 0:
        raise ValueError("min_gap_sec deve ser >= 0")
    if int(cooldown_window) < 0:
        raise ValueError("cooldown_window deve ser >= 0")
    pool = _approved_sfx_pool(repo)
    if not pool:
        return plan
    pool_by_id = {int(asset.id): asset for asset in pool}
    pool_total = len(pool)
    ref_now = now or datetime.now(UTC)
    virtual_used: dict[int, datetime] = {}
    cooldown_history = [int(item) for item in recent_used_ids]
    suggestions: list[SfxSuggestion] = []
    last_sfx_start: float | None = None

    def effective_used(asset: AssetRecord) -> datetime | None:
        return _latest_datetime(asset.last_used_at, virtual_used.get(int(asset.id)))

    def window_ids() -> set[int]:
        if int(cooldown_window) <= 0:
            return set()
        return {
            int(item)
            for item in cooldown_history[-int(cooldown_window):]
        }

    def fallback_pick(
        candidates: list[AssetRecord],
        desired_tags: list[str],
    ) -> AssetRecord | None:
        best_key: tuple[bool, str, int, int] | None = None
        chosen: AssetRecord | None = None
        for candidate in candidates:
            matched_count = sum(
                1 for tag in desired_tags if tag in candidate.tags
            )
            candidate_effective = effective_used(candidate)
            candidate_key = (
                candidate_effective is not None,
                _normalized_iso(candidate_effective),
                -matched_count,
                int(candidate.id),
            )
            if best_key is None or candidate_key < best_key:
                best_key = candidate_key
                chosen = candidate
        return chosen

    for slot in sorted(plan.matched, key=lambda item: float(item.start_sec)):
        if (
            last_sfx_start is not None
            and float(slot.start_sec) - float(last_sfx_start)
            < float(min_gap_sec)
        ):
            continue
        desired, trigger_tag = _desired_sfx_tags(slot)
        if not desired:
            continue
        blocked = window_ids()
        primary_options: list[tuple[AssetRecord, float]] = []
        if search_engine is not None:
            try:
                hits = search_engine.search_sfx(
                    slot.query,
                    prefer_tags=desired,
                    limit=10,
                    status="approved",
                    virtual_used_at=dict(virtual_used),
                    now=ref_now,
                )
            except AttributeError:
                hits = []
            for hit in hits:
                candidate = pool_by_id.get(int(hit.asset_id))
                if candidate is not None and any(
                    tag in candidate.tags for tag in desired
                ):
                    primary_options.append((candidate, float(hit.score)))
        else:
            try:
                lexical_hits = search_sfx_lexical(
                    repo,
                    slot.query,
                    prefer_tags=desired,
                    limit=10,
                    status="approved",
                    virtual_used_at=dict(virtual_used),
                    now=ref_now,
                )
            except ValueError:
                lexical_hits = []
            for hit in lexical_hits:
                candidate = pool_by_id.get(int(hit.asset_id))
                if candidate is not None and any(
                    tag in candidate.tags for tag in desired
                ):
                    primary_options.append((candidate, float(hit.score)))
        chosen_asset: AssetRecord | None = None
        chosen_score: float | None = None
        cooldown_relaxed = False
        for candidate, score in primary_options:
            if int(candidate.id) not in blocked:
                chosen_asset = candidate
                chosen_score = score
                break
        fallback_candidates = [
            asset
            for asset in pool
            if any(tag in asset.tags for tag in desired)
        ]
        if chosen_asset is None:
            unblocked = [
                asset
                for asset in fallback_candidates
                if int(asset.id) not in blocked
            ]
            chosen_asset = fallback_pick(unblocked, desired)
        if chosen_asset is None and pool_total <= int(cooldown_window):
            blocked_options = [
                (candidate, score)
                for candidate, score in primary_options
                if int(candidate.id) in blocked
            ]
            if blocked_options:
                chosen_asset, chosen_score = blocked_options[0]
                cooldown_relaxed = True
            else:
                blocked_fallback = [
                    asset
                    for asset in fallback_candidates
                    if int(asset.id) in blocked
                ]
                chosen_asset = fallback_pick(blocked_fallback, desired)
                if chosen_asset is not None:
                    cooldown_relaxed = True
        if chosen_asset is None:
            continue
        matched_tags = [tag for tag in desired if tag in chosen_asset.tags]
        score = (
            float(chosen_score)
            if chosen_score is not None
            else (len(matched_tags) / len(desired) if desired else 0.0)
        )
        suggestions.append(
            SfxSuggestion(
                cue_index=int(slot.cue_index),
                start_sec=float(slot.start_sec),
                trigger_reason=(
                    f"{matched_tags[0] if matched_tags else 'sfx'}"
                    f" para {trigger_tag}"
                ),
                asset_id=int(chosen_asset.id),
                file_path=str(chosen_asset.file_path),
                duration_sec=float(chosen_asset.duration_sec),
                tags=list(chosen_asset.tags),
                score=float(score),
                gain_jitter_db=gain_jitter_db(
                    int(chosen_asset.id),
                    occurrence=len(suggestions),
                    seed=str(slot.cue_index),
                ),
                cooldown_relaxed=cooldown_relaxed,
            )
        )
        virtual_used[int(chosen_asset.id)] = ref_now
        cooldown_history.append(int(chosen_asset.id))
        last_sfx_start = float(slot.start_sec)
    plan.sfx_suggestions = suggestions
    return plan


def attach_music_tracks(
    plan: MatchPlan,
    repo: AssetRepository,
    search_engine: SemanticSearchEngine | None = None,
    music_query: str = "ambient tech background",
    prefer_tags: Sequence[str] | None = None,
    min_bpm: float | None = None,
    max_bpm: float | None = None,
    loop_to_fit: bool = True,
    now: datetime | None = None,
    *,
    recent_used_ids: Sequence[int] = (),
    cooldown_window: int = min_cooldown_uses,
) -> MatchPlan:
    """Anexa uma trilha BGM contínua (com loop) cobrindo todo o plano."""
    if min_bpm is not None and max_bpm is not None and float(min_bpm) > float(max_bpm):
        raise ValueError("min_bpm deve ser <= max_bpm")
    if int(cooldown_window) < 0:
        raise ValueError("cooldown_window deve ser >= 0")
    end_values = [float(slot.end_sec) for slot in plan.matched] + [
        float(gap.end_sec) for gap in plan.gaps
    ]
    total_end_sec = max(end_values, default=0.0)
    if total_end_sec <= 0:
        plan.music_tracks = []
        return plan
    effective_query = str(music_query or "").strip() or "ambient tech background"

    def bpm_ok(asset: AssetRecord) -> bool:
        if float(asset.duration_sec) <= 0:
            return False
        if min_bpm is None and max_bpm is None:
            return True
        if asset.bpm is None:
            return False
        if min_bpm is not None and float(asset.bpm) < float(min_bpm):
            return False
        return not (max_bpm is not None and float(asset.bpm) > float(max_bpm))

    semantic_options: list[tuple[AssetRecord, float]] = []
    lexical_options: list[tuple[AssetRecord, float]] = []
    fallback_options: list[tuple[AssetRecord, float]] = []
    if search_engine is not None:
        try:
            semantic_hits = search_engine.search_music(
                effective_query,
                prefer_tags=list(prefer_tags) if prefer_tags else None,
                min_bpm=min_bpm,
                max_bpm=max_bpm,
                limit=10,
                status="approved",
                now=now,
            )
        except AttributeError:
            semantic_hits = []
        for hit in semantic_hits:
            candidate = hit.asset or repo.get_asset(int(hit.asset_id))
            if (
                candidate is not None
                and candidate.media_type == "music"
                and bpm_ok(candidate)
            ):
                semantic_options.append((candidate, float(hit.score)))
    lexical_hits = search_music_lexical(
        repo,
        effective_query,
        prefer_tags=list(prefer_tags) if prefer_tags else None,
        min_bpm=min_bpm,
        max_bpm=max_bpm,
        limit=10,
        status="approved",
        now=now,
    )
    for hit in lexical_hits:
        candidate = hit.asset or repo.get_asset(int(hit.asset_id))
        if (
            candidate is not None
            and candidate.media_type == "music"
            and bpm_ok(candidate)
        ):
            lexical_options.append((candidate, float(hit.score)))
    for candidate in repo.list_assets(
        status="approved",
        media_type="music",
        sort_by="least_used",
        limit=100,
    ):
        if bpm_ok(candidate):
            fallback_options.append((candidate, 0.0))
    pool_total = repo.count_assets(status="approved", media_type="music")
    blocked = (
        {int(item) for item in list(recent_used_ids)[-int(cooldown_window):]}
        if int(cooldown_window) > 0 and recent_used_ids
        else set()
    )
    chosen: AssetRecord | None = None
    chosen_score = 0.0
    cooldown_relaxed = False
    for options in (semantic_options, lexical_options, fallback_options):
        for candidate, score in options:
            if int(candidate.id) not in blocked:
                chosen = candidate
                chosen_score = score
                break
        if chosen is not None:
            break
    if chosen is None and pool_total <= int(cooldown_window):
        candidates = semantic_options or lexical_options or fallback_options
        if candidates:
            chosen, chosen_score = candidates[0]
            cooldown_relaxed = True
    if chosen is None:
        plan.music_tracks = []
        return plan

    jitter = gain_jitter_db(
        int(chosen.id),
        occurrence=0,
        seed=effective_query,
    )
    track_duration = float(chosen.duration_sec)
    segments: list[MusicTrackPlan] = []
    if loop_to_fit and track_duration < total_end_sec:
        start = 0.0
        while start < total_end_sec - 1e-9:
            end = min(start + track_duration, total_end_sec)
            segments.append(
                MusicTrackPlan(
                    asset_id=int(chosen.id),
                    file_path=str(chosen.file_path),
                    title=str(chosen.title),
                    start_sec=float(start),
                    end_sec=float(end),
                    duration_sec=float(end - start),
                    bpm=float(chosen.bpm) if chosen.bpm is not None else None,
                    tags=list(chosen.tags),
                    score=float(chosen_score),
                    gain_jitter_db=jitter,
                    cooldown_relaxed=cooldown_relaxed,
                )
            )
            start = end
    else:
        end = min(track_duration, total_end_sec)
        segments.append(
            MusicTrackPlan(
                asset_id=int(chosen.id),
                file_path=str(chosen.file_path),
                title=str(chosen.title),
                start_sec=0.0,
                end_sec=float(end),
                duration_sec=float(end),
                bpm=float(chosen.bpm) if chosen.bpm is not None else None,
                tags=list(chosen.tags),
                score=float(chosen_score),
                gain_jitter_db=jitter,
                cooldown_relaxed=cooldown_relaxed,
            )
        )
    plan.music_tracks = segments
    return plan


_SUGGESTION_TOKEN_RE = re.compile(r"[a-z0-9]+")
_SUGGESTION_MEDIA_TYPES: tuple[MediaType, ...] = (
    "video",
    "image",
    "sfx",
    "music",
)


def _suggestion_tokens(text: str) -> set[str]:
    decomposed = unicodedata.normalize("NFKD", text)
    ascii_only = "".join(
        char for char in decomposed if not unicodedata.combining(char)
    )
    return set(_SUGGESTION_TOKEN_RE.findall(ascii_only.lower()))


def _approved_suggestion_pool(
    repo: AssetRepository,
    media_type: MediaType,
    labels: Sequence[str] | None,
) -> dict[int, AssetRecord]:
    records = repo.list_assets(
        status="approved",
        media_type=media_type,
        labels=list(labels) if labels else None,
        limit=100000,
    )
    return {int(record.id): record for record in records}


def _semantic_hits_for_class(
    search_engine: SemanticSearchEngine | None,
    query: str,
    media_type: MediaType,
    limit: int = 1000,
) -> list[SearchHit]:
    if search_engine is None:
        return []
    dedicated = getattr(search_engine, f"search_{media_type}", None)
    if callable(dedicated):
        try:
            return list(dedicated(query, status="approved", limit=limit))
        except (AttributeError, TypeError, ValueError):
            pass
    fallback = getattr(search_engine, "search", None)
    if not callable(fallback):
        return []
    try:
        return list(
            fallback(
                query,
                media_type=media_type,
                status="approved",
                limit=limit,
            )
        )
    except (AttributeError, TypeError, ValueError):
        return []


def _suggestion_from_asset(
    asset: AssetRecord, score: float, reason: str
) -> ScriptAssetSuggestion:
    return ScriptAssetSuggestion(
        asset_id=int(asset.id),
        media_type=asset.media_type,
        title=str(asset.title),
        file_path=str(asset.file_path),
        duration_sec=float(asset.duration_sec),
        source_url=asset.source_url,
        tags=list(asset.tags),
        labels=list(asset.labels),
        score=float(score),
        reason=reason,
    )


def _suggestions_for_class(
    query: str,
    media_type: MediaType,
    pool: dict[int, AssetRecord],
    search_engine: SemanticSearchEngine | None,
    max_per_class: int,
    min_score: float,
) -> list[ScriptAssetSuggestion]:
    if not pool or max_per_class <= 0:
        return []
    semantic: dict[int, ScriptAssetSuggestion] = {}
    for hit in _semantic_hits_for_class(search_engine, query, media_type):
        asset = pool.get(int(hit.asset_id))
        if asset is None:
            continue
        score = float(hit.score)
        if score < min_score or int(asset.id) in semantic:
            continue
        semantic[int(asset.id)] = _suggestion_from_asset(
            asset, score, f"busca semântica ({media_type})"
        )
    if semantic:
        ordered_semantic = sorted(
            semantic.values(), key=lambda item: (-item.score, item.asset_id)
        )
        return ordered_semantic[:max_per_class]
    collected: dict[int, ScriptAssetSuggestion] = {}
    query_tokens = _suggestion_tokens(query)
    if not query_tokens:
        return []
    for asset in pool.values():
        if int(asset.id) in collected:
            continue
        haystack = " ".join([asset.title, asset.description, *asset.tags])
        overlap = query_tokens & _suggestion_tokens(haystack)
        if not overlap:
            continue
        score = len(overlap) / len(query_tokens)
        if score < min_score:
            continue
        matched = ", ".join(sorted(overlap))
        collected[int(asset.id)] = _suggestion_from_asset(
            asset, score, f"match textual: {matched}"
        )
    ordered = sorted(
        collected.values(), key=lambda item: (-item.score, item.asset_id)
    )
    return ordered[:max_per_class]


def suggest_assets_for_script(
    script_or_srt: str,
    repo: AssetRepository,
    search_engine: SemanticSearchEngine | None = None,
    *,
    max_per_class: int = 3,
    min_score: float = 0.15,
    labels: Sequence[str] | None = None,
) -> ScriptSuggestionReport:
    """Sugere até ``max_per_class`` assets aprovados por classe para cada cue."""
    if not isinstance(script_or_srt, str) or not script_or_srt.strip():
        raise ValueError("roteiro vazio")
    if int(max_per_class) < 0:
        raise ValueError("max_per_class deve ser >= 0")
    if not (-1.0 <= float(min_score) <= 1.0):
        raise ValueError("min_score deve estar entre -1.0 e 1.0")
    cues = parse_script_or_srt(script_or_srt)
    raw_labels: Sequence[str] = (
        [labels] if isinstance(labels, str) else (labels or ())
    )
    label_list = [str(label).strip() for label in raw_labels if str(label).strip()]
    effective_labels = label_list or None
    pools = {
        media_type: _approved_suggestion_pool(repo, media_type, effective_labels)
        for media_type in _SUGGESTION_MEDIA_TYPES
    }
    cue_entries: list[CueSuggestions] = []
    for cue in cues:
        cue_entries.append(
            CueSuggestions(
                cue_index=int(cue.index),
                start_sec=float(cue.start_sec),
                end_sec=float(cue.end_sec),
                query=cue.text,
                videos=_suggestions_for_class(
                    cue.text,
                    "video",
                    pools["video"],
                    search_engine,
                    int(max_per_class),
                    float(min_score),
                ),
                images=_suggestions_for_class(
                    cue.text,
                    "image",
                    pools["image"],
                    search_engine,
                    int(max_per_class),
                    float(min_score),
                ),
                sfx=_suggestions_for_class(
                    cue.text,
                    "sfx",
                    pools["sfx"],
                    search_engine,
                    int(max_per_class),
                    float(min_score),
                ),
                music=_suggestions_for_class(
                    cue.text,
                    "music",
                    pools["music"],
                    search_engine,
                    int(max_per_class),
                    float(min_score),
                ),
            )
        )
    return ScriptSuggestionReport(total_cues=len(cue_entries), cues=cue_entries)


__all__ = [
    "CueSuggestions",
    "GapSlot",
    "MatchPlan",
    "MatchedSlot",
    "MusicTrackPlan",
    "ScriptAssetSuggestion",
    "ScriptCue",
    "ScriptSuggestionReport",
    "SfxSuggestion",
    "MIN_COOLDOWN_USES",
    "apply_cooldown_policy",
    "attach_music_tracks",
    "attach_sfx_suggestions",
    "build_cues_from_srt",
    "gain_jitter_db",
    "group_cues_into_windows",
    "min_cooldown_uses",
    "match_cues",
    "parse_script_or_srt",
    "parse_srt",
    "suggest_assets_for_script",
]
