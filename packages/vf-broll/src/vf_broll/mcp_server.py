# ruff: noqa: E402
"""FastMCP server for free B-roll search and Kdenlive projects."""

from __future__ import annotations

from vf_core.mcp_protocol import (
    configure_mcp_stdio_guard,
    configure_mcp_stdio_guard_if_server,
)

configure_mcp_stdio_guard_if_server(("vf-broll-mcp",), module_name=__name__)

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any, Literal

from fastmcp import FastMCP
from vf_core import __version__ as vf_core_version
from vf_core.approved_media import (
    list_approved_media,
    resolve_approved_dir,
)
from vf_core.contracts import (
    EditedTranscript,
    JobState,
    read_json_model,
)
from vf_core.env import configure_clean_cli, load_workspace_env
from vf_core.mcp_common import (
    base_media_health,
    build_tool_guard,
    load_job_transcript,
    resolve_job_profile,
)
from vf_core.mcp_protocol import install_mcp_error_middleware
from vf_core.scene_map import load_scene_map
from vf_core.timeline_occupancy import load_timeline_occupancy
from vf_core.transcript import locate_phrase, resolve_transcript

from . import __version__
from .models import FitMode
from .pipeline import (
    apply_broll_project,
    apply_broll_review_overrides,
    cleanup_unused_broll_pool,
    render_broll_kdenlive,
)
from .providers import (
    load_filter_stats,
    providers_status,
    search_broll,
    search_broll_batch,
)
from .slot_selector import suggest_broll_slots

mcp = FastMCP("vf-broll", version=__version__, strict_input_validation=True)
install_mcp_error_middleware(mcp)

_FIX_HINTS = {
    "missing_broll_input": ("Informe job_state_path (modo 2b) ou video_path (mp4 avulso)."),
    "empty_broll_placements": ("Envie ao menos um placement em items."),
    "invalid_pip_mode": ("Use pip_mode='auto', 'none' ou 'always'."),
    "broll_asset_missing": ("Confira local_path: o arquivo precisa existir antes do apply."),
    "broll_video_too_short": ("Use um vídeo B-roll com pelo menos 0,2 s."),
    "broll_duplicate_source_detected": (
        "Reutilize a mesma mídia só com allow_duplicates ou remova "
        "o placement duplicado; com reject_duplicates=True o apply falha."
    ),
    "broll_manifest_missing": (
        "Rode broll_apply antes de limpar o pool: falta manifests/broll.json no output_dir."
    ),
    "missing_broll_query": "Informe uma query curta para a busca.",
    "vault_empty_no_fallback": (
        "O vf-vault está vazio ou indisponível e o fallback externo não "
        "foi autorizado; popule o Vault (vf-vault ingest-json) ou use "
        "source_mode='online_only' / allow_external_fallback=True."
    ),
    "vault_unavailable": (
        "Verifique se packages/vf-vault está disponível e se o data-dir do Vault foi inicializado."
    ),
    "dark_broll_insufficient_real_media": (
        "Aprove B-rolls no vf-vault ou configure as chaves de API "
        "com videoflow.bat apis."
    ),
    "invalid_enum_tag": (
        "Use apenas tags presentes no Enum fechado retornado por vf-vault catalog-enum."
    ),
    "broll_anchor_phrase_not_found": (
        "A anchor_phrase não foi encontrada no transcript; "
        "use broll_locate_phrase ou informe start_sec/end_sec."
    ),
    "invalid_orientation": "Use landscape, portrait ou any.",
    "invalid_kind": "Use any, video ou image.",
    "invalid_coverage_mode": (
        "Use coverage_mode='off', 'sparse', 'dense' ou 'full_cover'."
    ),
    "invalid_slot_duration_bounds": (
        "Use 0 <= min_slot_duration_sec <= max_slot_duration_sec e "
        "max_slot_duration_sec > 0."
    ),
    "invalid_limit": "Use limit >= 0.",
    "transcript_not_found": (
        "Rode cut_plan (2b) ou forneça edited_transcript.json/transcript_path."
    ),
    "invalid_transcript_schema": ("Regere o edited_transcript.json ou confira schema_version."),
    "melt_not_found": ("Instale Kdenlive ou defina VF_MELT_PATH para render opt-in."),
    "output_file_locked": ("Feche o arquivo no player/editor e tente novamente."),
    "validation_error": "Revise os parâmetros da tool e os caminhos.",
    "media_error": "Confira FFmpeg/ffprobe, mídia e caminhos informados.",
}


tool_guard = build_tool_guard(_FIX_HINTS)


def _approved_media_health() -> dict[str, Any]:
    directory = resolve_approved_dir("broll")
    return {
        "dir": str(directory),
        "video_count": len(list_approved_media("broll", media_filter="video")),
        "image_count": len(list_approved_media("broll", media_filter="image")),
    }


def _health_payload(work_dir: str = "") -> dict[str, Any]:
    base = base_media_health(work_dir)
    provider_status = providers_status()
    video_keyed = [
        name for name in ("pexels", "pixabay", "coverr") if provider_status[name]["configured"]
    ]
    image_keyed = [
        name for name in ("pexels", "pixabay", "unsplash") if provider_status[name]["configured"]
    ]
    video_degraded = not video_keyed
    capability_summary = {
        "video_keyed_providers": video_keyed,
        "image_keyed_providers": image_keyed,
        "video_degraded_keyless": video_degraded,
        "hint": (
            "Nenhuma chave de vídeo (PEXELS/PIXABAY/COVERR): a busca de "
            "vídeo usa os provedores keyless (wikimedia/archive) e a "
            "qualidade pode degradar até configurar uma chave."
            if video_degraded
            else "Provedores de vídeo com chave configurados."
        ),
    }
    return {
        **base,
        "version": __version__,
        "vf_core_version": vf_core_version,
        "providers": provider_status,
        "capability_summary": capability_summary,
        "approved_media": _approved_media_health(),
    }


def run_self_check() -> dict[str, Any]:
    """Return the health payload used by installers and setup_local."""
    return _health_payload()


def _warn_optional_load_failure(
    warning: str,
    path: Path,
    exc: Exception,
) -> None:
    print(
        json.dumps(
            {
                "warning": warning,
                "path": str(path),
                "error": f"{type(exc).__name__}: {exc}",
            },
            ensure_ascii=False,
        ),
        file=sys.stderr,
    )


def _load_transcript_and_job(
    job_state_path: str,
    video_path: str,
    transcript_path: str,
) -> tuple[EditedTranscript, JobState | None, Path | None]:
    if not job_state_path and not video_path:
        raise ValueError("missing_broll_input")
    if job_state_path:
        job_path = Path(job_state_path).expanduser()
        job = read_json_model(job_path, JobState)
        raw = transcript_path or job.edited_transcript_path
        if not raw:
            raise FileNotFoundError("transcript_not_found")
        path = Path(raw).expanduser()
        if not path.is_absolute():
            candidate = job_path.parent / path
            if (
                not candidate.is_file()
                and str(job.project_dir).strip()
            ):
                fallback = Path(job.project_dir).expanduser() / path
                if fallback.is_file():
                    candidate = fallback
            path = candidate
        if not path.is_file():
            raise FileNotFoundError("transcript_not_found")
        try:
            transcript = read_json_model(path, EditedTranscript)
        except ValueError as exc:
            raise ValueError("invalid_transcript_schema") from exc
        return transcript, job, job_path
    video = Path(video_path).expanduser().resolve()
    transcript, _ = resolve_transcript(
        video,
        transcript_path=(Path(transcript_path) if transcript_path else None),
        work_dir=video.parent,
    )
    return transcript, None, None


def _load_transcript(
    job_state_path: str,
    video_path: str,
    transcript_path: str,
) -> EditedTranscript:
    transcript, _job, _job_path = _load_transcript_and_job(
        job_state_path,
        video_path,
        transcript_path,
    )
    return transcript


def _validate_search_bounds(
    *,
    min_score: float,
    cooldown_window: int,
    limit: int,
) -> None:
    if (
        not math.isfinite(float(min_score))
        or not (0.0 <= float(min_score) <= 1.0)
    ):
        raise ValueError("validation_error")
    if int(cooldown_window) < 0:
        raise ValueError("validation_error")
    if int(limit) < 0:
        raise ValueError("validation_error")


@tool_guard
def broll_health_impl(work_dir: str = "") -> dict[str, Any]:
    """Report FFmpeg, melt, NVENC, providers and package versions."""
    return _health_payload(work_dir)


@mcp.tool
def broll_health(work_dir: str = "") -> dict[str, Any]:
    """Report FFmpeg, melt, NVENC, providers and package versions."""
    return broll_health_impl(work_dir)


@tool_guard
def broll_suggest_slots_impl(
    job_state_path: str = "",
    video_path: str = "",
    transcript_path: str = "",
    max_slots: int = 0,
    min_gap_sec: float = 10.0,
    slot_duration_sec: float = 4.0,
    density_sec: float = 45.0,
    pair_video_and_image: bool = True,
    pre_roll_sec: float = 0.5,
    variable_pacing: bool = True,
    min_slot_duration_sec: float | None = None,
    max_slot_duration_sec: float | None = None,
    avoid_screen_recording: bool = True,
    coverage_mode: str = "",
    slots_per_45s: int = 0,
) -> dict[str, Any]:
    """Suggest B-roll slots from the edited transcript."""
    transcript, job, job_path = _load_transcript_and_job(
        job_state_path,
        video_path,
        transcript_path,
    )
    profile = resolve_job_profile(
        job if job is not None else (job_state_path or None)
    )
    effective_min = (
        min_slot_duration_sec
        if min_slot_duration_sec is not None
        else profile.broll_min_duration_sec
    )
    effective_max = (
        max_slot_duration_sec
        if max_slot_duration_sec is not None
        else profile.broll_max_duration_sec
    )
    scene_map = None
    occupancy = None
    if job is not None:
        scene_map = load_scene_map(job)
        if job_path is not None:
            try:
                occupancy = load_timeline_occupancy(job_path)
            except (OSError, ValueError) as exc:
                _warn_optional_load_failure(
                    "timeline_occupancy_load_failed",
                    job_path,
                    exc,
                )
                occupancy = None
    _slot_warnings: list[str] = []
    slots = suggest_broll_slots(
        transcript,
        max_slots=max_slots,
        min_gap_sec=min_gap_sec,
        slot_duration_sec=slot_duration_sec,
        density_sec=density_sec,
        pair_video_and_image=pair_video_and_image,
        pre_roll_sec=pre_roll_sec,
        variable_pacing=variable_pacing,
        min_slot_duration_sec=effective_min,
        max_slot_duration_sec=effective_max,
        scene_map=scene_map,
        avoid_screen_recording=avoid_screen_recording,
        occupancy=occupancy,
        coverage_mode=coverage_mode or profile.broll_coverage_mode,
        slots_per_45s=(
            int(slots_per_45s) if slots_per_45s > 0 else int(profile.broll_slots_per_45s)
        ),
        warnings_out=_slot_warnings,
    )
    warnings: list[str] = list(_slot_warnings)
    if (
        scene_map is not None
        and scene_map.segments
        and all(seg.is_screen_recording for seg in scene_map.segments)
        and not slots
    ):
        warnings.append("broll_all_segments_screen_recording")
    return {
        "ok": True,
        "warnings": warnings,
        "slots": [slot.model_dump(mode="json") for slot in slots],
        "slot_count": len(slots),
        "video_count": sum(1 for slot in slots if slot.recommended_kind == "video"),
        "image_count": sum(1 for slot in slots if slot.recommended_kind == "image"),
        "total_suggested_sec": sum(slot.end_sec - slot.start_sec for slot in slots),
    }


@mcp.tool
def broll_suggest_slots(
    job_state_path: str = "",
    video_path: str = "",
    transcript_path: str = "",
    max_slots: int = 0,
    min_gap_sec: float = 10.0,
    slot_duration_sec: float = 4.0,
    density_sec: float = 45.0,
    pair_video_and_image: bool = True,
    pre_roll_sec: float = 0.5,
    variable_pacing: bool = True,
    min_slot_duration_sec: float | None = None,
    max_slot_duration_sec: float | None = None,
    avoid_screen_recording: bool = True,
    coverage_mode: str = "",
    slots_per_45s: int = 0,
) -> dict[str, Any]:
    """Suggest B-roll slots from the edited transcript."""
    return broll_suggest_slots_impl(
        job_state_path=job_state_path,
        video_path=video_path,
        transcript_path=transcript_path,
        max_slots=max_slots,
        min_gap_sec=min_gap_sec,
        slot_duration_sec=slot_duration_sec,
        density_sec=density_sec,
        pair_video_and_image=pair_video_and_image,
        pre_roll_sec=pre_roll_sec,
        variable_pacing=variable_pacing,
        min_slot_duration_sec=min_slot_duration_sec,
        max_slot_duration_sec=max_slot_duration_sec,
        avoid_screen_recording=avoid_screen_recording,
        coverage_mode=coverage_mode,
        slots_per_45s=slots_per_45s,
    )


@tool_guard
def broll_locate_phrase_impl(
    job_state_path: str,
    query: str,
    near_sec: float | None = None,
    max_matches: int = 5,
) -> dict[str, Any]:
    """Locate a word/phrase in the job transcript exactly."""
    if int(max_matches) < 1:
        raise ValueError("validation_error")
    if near_sec is not None and (
        not math.isfinite(float(near_sec)) or float(near_sec) < 0.0
    ):
        raise ValueError("validation_error")
    transcript = load_job_transcript(job_state_path)
    if transcript is None:
        raise FileNotFoundError("transcript_not_found")
    matches = locate_phrase(
        transcript,
        query,
        near_sec=near_sec,
        max_matches=max_matches,
    )
    return {
        "ok": True,
        "matches": [m.model_dump(mode="json") for m in matches],
        "count": len(matches),
    }


@mcp.tool
def broll_locate_phrase(
    job_state_path: str,
    query: str,
    near_sec: float | None = None,
    max_matches: int = 5,
) -> dict[str, Any]:
    """Locate a word/phrase in the job transcript exactly."""
    return broll_locate_phrase_impl(
        job_state_path=job_state_path,
        query=query,
        near_sec=near_sec,
        max_matches=max_matches,
    )


@tool_guard
def broll_search_impl(
    query: str,
    output_dir: str,
    kind: Literal["any", "video", "image"] = "any",
    orientation: Literal[
        "landscape",
        "portrait",
        "any",
    ] = "landscape",
    limit: int = 5,
    local_media_dir: str = "",
    providers: list[str] | None = None,
    allow_ai_generated: bool = False,
    reject_synthetic_media: bool = False,
    use_cache: bool = True,
    shared_cache_dir: str = "",
    source_mode: Literal[
        "vault_first",
        "vault_only",
        "online_only",
        "auto",
        "approved_only",
    ] = "vault_first",
    approved_dir: str = "",
    job_state_path: str = "",
    context_text: str = "",
    exclude_candidate_ids: list[str] | None = None,
    allow_external_fallback: bool | None = None,
    min_score: float = 0.22,
    required_tags: list[str] | None = None,
    prefer_tags: list[str] | None = None,
    asset_ids: list[int] | None = None,
    recent_used_ids: list[int] | None = None,
    cooldown_window: int = 3,
    vault_data_dir: str = "",
    use_vault_broll: bool = False,
    shared_broll_catalog_path: str = "",
    offline: bool = False,
) -> dict[str, Any]:
    """Search Vault-first (or online) and download valid media."""
    _validate_search_bounds(
        min_score=min_score,
        cooldown_window=cooldown_window,
        limit=limit,
    )
    load_workspace_env()
    effective_approved = approved_dir
    if not effective_approved and job_state_path:
        effective_approved = resolve_job_profile(job_state_path).local_broll_dir
    candidates, warnings = search_broll(
        query,
        Path(output_dir),
        kind=kind,
        orientation=orientation,
        limit=limit,
        local_media_dir=local_media_dir or None,
        providers=providers,
        allow_ai_generated=allow_ai_generated,
        reject_synthetic_media=reject_synthetic_media,
        use_cache=use_cache,
        shared_cache_dir=shared_cache_dir or None,
        source_mode=source_mode,
        approved_dir=effective_approved or None,
        context_text=context_text,
        exclude_candidate_ids=exclude_candidate_ids,
        allow_external_fallback=allow_external_fallback,
        min_score=min_score,
        required_tags=required_tags or (),
        prefer_tags=prefer_tags or (),
        asset_ids=asset_ids,
        recent_used_ids=recent_used_ids,
        cooldown_window=cooldown_window,
        vault_data_dir=vault_data_dir or None,
        use_vault_broll=use_vault_broll,
        shared_broll_catalog_path=shared_broll_catalog_path or None,
        offline=offline,
    )
    return {
        "ok": True,
        "query": query,
        "kind": kind,
        "orientation": orientation,
        "candidates": [candidate.model_dump(mode="json") for candidate in candidates],
        "count": len(candidates),
        "warnings": warnings,
        "filter_stats": load_filter_stats(output_dir),
    }


@mcp.tool
def broll_search(
    query: str,
    output_dir: str,
    kind: Literal["any", "video", "image"] = "any",
    orientation: Literal[
        "landscape",
        "portrait",
        "any",
    ] = "landscape",
    limit: int = 5,
    local_media_dir: str = "",
    providers: list[str] | None = None,
    allow_ai_generated: bool = False,
    reject_synthetic_media: bool = False,
    use_cache: bool = True,
    shared_cache_dir: str = "",
    source_mode: Literal[
        "vault_first",
        "vault_only",
        "online_only",
        "auto",
        "approved_only",
    ] = "vault_first",
    approved_dir: str = "",
    job_state_path: str = "",
    context_text: str = "",
    exclude_candidate_ids: list[str] | None = None,
    allow_external_fallback: bool | None = None,
    min_score: float = 0.22,
    required_tags: list[str] | None = None,
    prefer_tags: list[str] | None = None,
    asset_ids: list[int] | None = None,
    recent_used_ids: list[int] | None = None,
    cooldown_window: int = 3,
    vault_data_dir: str = "",
    use_vault_broll: bool = False,
    shared_broll_catalog_path: str = "",
    offline: bool = False,
) -> dict[str, Any]:
    """Search Vault-first (or online) and download valid media."""
    return broll_search_impl(
        query=query,
        output_dir=output_dir,
        kind=kind,
        orientation=orientation,
        limit=limit,
        local_media_dir=local_media_dir,
        providers=providers,
        allow_ai_generated=allow_ai_generated,
        reject_synthetic_media=reject_synthetic_media,
        use_cache=use_cache,
        shared_cache_dir=shared_cache_dir,
        source_mode=source_mode,
        approved_dir=approved_dir,
        job_state_path=job_state_path,
        context_text=context_text,
        exclude_candidate_ids=exclude_candidate_ids,
        allow_external_fallback=allow_external_fallback,
        min_score=min_score,
        required_tags=required_tags,
        prefer_tags=prefer_tags,
        asset_ids=asset_ids,
        recent_used_ids=recent_used_ids,
        cooldown_window=cooldown_window,
        vault_data_dir=vault_data_dir,
        use_vault_broll=use_vault_broll,
        shared_broll_catalog_path=shared_broll_catalog_path,
        offline=offline,
    )


@tool_guard
def broll_search_batch_impl(
    queries: list[dict[str, Any]] | list[str],
    output_dir: str,
    kind: Literal["any", "video", "image"] = "any",
    orientation: Literal[
        "landscape",
        "portrait",
        "any",
    ] = "landscape",
    limit: int = 2,
    local_media_dir: str = "",
    providers: list[str] | None = None,
    allow_ai_generated: bool = False,
    reject_synthetic_media: bool = False,
    use_cache: bool = True,
    shared_cache_dir: str = "",
    source_mode: Literal[
        "vault_first",
        "vault_only",
        "online_only",
        "auto",
        "approved_only",
    ] = "vault_first",
    approved_dir: str = "",
    job_state_path: str = "",
    context_text: str = "",
    exclude_candidate_ids: list[str] | None = None,
    allow_external_fallback: bool | None = None,
    min_score: float = 0.22,
    required_tags: list[str] | None = None,
    prefer_tags: list[str] | None = None,
    asset_ids: list[int] | None = None,
    recent_used_ids: list[int] | None = None,
    cooldown_window: int = 3,
    vault_data_dir: str = "",
    use_vault_broll: bool = False,
    shared_broll_catalog_path: str = "",
    offline: bool = False,
) -> dict[str, Any]:
    """Search several queries in batch sharing one HTTP client.

    ``queries`` aceita strings ou dicts
    ``{"query": str, "kind": "any"|"video"|"image",
    "limit": int, "orientation": str}``; circuit-breaker 429 por
    provedor e warnings do lote deduplicados (máx. 25).
    """
    _validate_search_bounds(
        min_score=min_score,
        cooldown_window=cooldown_window,
        limit=limit,
    )
    load_workspace_env()
    effective_approved = approved_dir
    if not effective_approved and job_state_path:
        effective_approved = resolve_job_profile(job_state_path).local_broll_dir
    results_by_query, warnings = search_broll_batch(
        queries,
        Path(output_dir),
        kind=kind,
        orientation=orientation,
        limit=limit,
        local_media_dir=local_media_dir or None,
        providers=providers,
        allow_ai_generated=allow_ai_generated,
        reject_synthetic_media=reject_synthetic_media,
        use_cache=use_cache,
        shared_cache_dir=shared_cache_dir or None,
        source_mode=source_mode,
        approved_dir=effective_approved or None,
        context_text=context_text,
        exclude_candidate_ids=exclude_candidate_ids,
        allow_external_fallback=allow_external_fallback,
        min_score=min_score,
        required_tags=required_tags or (),
        prefer_tags=prefer_tags or (),
        asset_ids=asset_ids,
        recent_used_ids=recent_used_ids,
        cooldown_window=cooldown_window,
        vault_data_dir=vault_data_dir or None,
        use_vault_broll=use_vault_broll,
        shared_broll_catalog_path=shared_broll_catalog_path or None,
        offline=offline,
    )
    _warnings_log = Path(output_dir) / "cache" / "broll_warnings.json"
    return {
        "ok": True,
        "results": [
            {
                "query": entry["query"],
                "kind": entry.get("kind", kind),
                "candidates": [
                    {
                        **candidate.model_dump(mode="json"),
                        "low_relevance": (candidate.relevance_score < 0.18),
                    }
                    for candidate in entry["items"]
                ],
                "count": len(entry["items"]),
                "warnings": entry["warnings"],
                "filter_stats": entry.get("filter_stats"),
            }
            for entry in results_by_query
        ],
        "filter_stats": load_filter_stats(output_dir),
        "query_count": len(results_by_query),
        "candidates_html_path": next(
            (
                str(candidate)
                for candidate in (
                    Path(output_dir) / "_dados" / "revisao" / "broll_candidates.html",
                    Path(output_dir) / "broll_candidates.html",
                )
                if candidate.is_file()
            ),
            None,
        ),
        "warnings": warnings,
        "warnings_log_path": (
            str(_warnings_log)
            if "warnings_truncated_count" in warnings and _warnings_log.is_file()
            else None
        ),
    }


@mcp.tool
def broll_search_batch(
    queries: list[dict[str, Any]] | list[str],
    output_dir: str,
    kind: Literal["any", "video", "image"] = "any",
    orientation: Literal[
        "landscape",
        "portrait",
        "any",
    ] = "landscape",
    limit: int = 2,
    local_media_dir: str = "",
    providers: list[str] | None = None,
    allow_ai_generated: bool = False,
    reject_synthetic_media: bool = False,
    use_cache: bool = True,
    shared_cache_dir: str = "",
    source_mode: Literal[
        "vault_first",
        "vault_only",
        "online_only",
        "auto",
        "approved_only",
    ] = "vault_first",
    approved_dir: str = "",
    job_state_path: str = "",
    context_text: str = "",
    exclude_candidate_ids: list[str] | None = None,
    allow_external_fallback: bool | None = None,
    min_score: float = 0.22,
    required_tags: list[str] | None = None,
    prefer_tags: list[str] | None = None,
    asset_ids: list[int] | None = None,
    recent_used_ids: list[int] | None = None,
    cooldown_window: int = 3,
    vault_data_dir: str = "",
    use_vault_broll: bool = False,
    shared_broll_catalog_path: str = "",
    offline: bool = False,
) -> dict[str, Any]:
    """Search several queries in batch sharing one HTTP client."""
    return broll_search_batch_impl(
        queries=queries,
        output_dir=output_dir,
        kind=kind,
        orientation=orientation,
        limit=limit,
        local_media_dir=local_media_dir,
        providers=providers,
        allow_ai_generated=allow_ai_generated,
        reject_synthetic_media=reject_synthetic_media,
        use_cache=use_cache,
        shared_cache_dir=shared_cache_dir,
        source_mode=source_mode,
        approved_dir=approved_dir,
        job_state_path=job_state_path,
        context_text=context_text,
        exclude_candidate_ids=exclude_candidate_ids,
        allow_external_fallback=allow_external_fallback,
        min_score=min_score,
        required_tags=required_tags,
        prefer_tags=prefer_tags,
        asset_ids=asset_ids,
        recent_used_ids=recent_used_ids,
        cooldown_window=cooldown_window,
        vault_data_dir=vault_data_dir,
        use_vault_broll=use_vault_broll,
        shared_broll_catalog_path=shared_broll_catalog_path,
        offline=offline,
    )


@tool_guard
def broll_apply_impl(
    output_dir: str,
    items: list[dict[str, Any]],
    job_state_path: str = "",
    video_path: str = "",
    transcript_path: str = "",
    generate_review_html: bool = True,
    project_name: str = "",
    overrides_path: str = "",
    background_image_path: str = "",
    default_fit_mode: FitMode = "auto",
    avoid_screen_recording: bool = True,
    full_cover: bool = False,
    pip_mode: Literal["auto", "none", "always"] = "auto",
    allow_duplicates: bool = False,
    reject_duplicates: bool = False,
    shared_cache_dir: str = "",
    forbid_any_source_reuse: bool = False,
    ingest_external_to_vault: bool = False,
    defer_compile: bool = False,
    vault_data_dir: str = "",
    reject_synthetic_media: bool = False,
    shared_broll_catalog_path: str = "",
) -> dict[str, Any]:
    """Apply approved B-roll placements to a cumulative Kdenlive project."""
    if default_fit_mode not in {"auto", "cover", "blur_bg", "custom_bg"}:
        raise ValueError("validation_error")
    result = apply_broll_project(
        output_dir=Path(output_dir),
        placements=items,
        job_state_path=(Path(job_state_path) if job_state_path else None),
        video_path=(Path(video_path) if video_path else None),
        transcript_path=(Path(transcript_path) if transcript_path else None),
        generate_review_html=generate_review_html,
        project_name=project_name,
        overrides_path=Path(overrides_path) if overrides_path else None,
        background_image_path=background_image_path,
        default_fit_mode=default_fit_mode,
        avoid_screen_recording=avoid_screen_recording,
        full_cover=full_cover,
        pip_mode=pip_mode,
        allow_duplicates=allow_duplicates,
        reject_duplicates=reject_duplicates,
        shared_cache_dir=shared_cache_dir or None,
        forbid_any_source_reuse=forbid_any_source_reuse,
        ingest_external_to_vault=ingest_external_to_vault,
        defer_compile=defer_compile,
        vault_data_dir=vault_data_dir or None,
        reject_synthetic_media=reject_synthetic_media,
        shared_broll_catalog_path=shared_broll_catalog_path or None,
    )
    return {"ok": True, **result.model_dump()}


@mcp.tool
def broll_apply(
    output_dir: str,
    items: list[dict[str, Any]],
    job_state_path: str = "",
    video_path: str = "",
    transcript_path: str = "",
    generate_review_html: bool = True,
    project_name: str = "",
    overrides_path: str = "",
    background_image_path: str = "",
    default_fit_mode: FitMode = "auto",
    avoid_screen_recording: bool = True,
    full_cover: bool = False,
    pip_mode: Literal["auto", "none", "always"] = "auto",
    allow_duplicates: bool = False,
    reject_duplicates: bool = False,
    shared_cache_dir: str = "",
    forbid_any_source_reuse: bool = False,
    ingest_external_to_vault: bool = False,
    defer_compile: bool = False,
    vault_data_dir: str = "",
    reject_synthetic_media: bool = False,
    shared_broll_catalog_path: str = "",
) -> dict[str, Any]:
    """Apply approved B-roll placements to a cumulative Kdenlive project."""
    return broll_apply_impl(
        output_dir=output_dir,
        items=items,
        job_state_path=job_state_path,
        video_path=video_path,
        transcript_path=transcript_path,
        generate_review_html=generate_review_html,
        project_name=project_name,
        overrides_path=overrides_path,
        background_image_path=background_image_path,
        default_fit_mode=default_fit_mode,
        avoid_screen_recording=avoid_screen_recording,
        full_cover=full_cover,
        pip_mode=pip_mode,
        allow_duplicates=allow_duplicates,
        reject_duplicates=reject_duplicates,
        shared_cache_dir=shared_cache_dir,
        forbid_any_source_reuse=forbid_any_source_reuse,
        ingest_external_to_vault=ingest_external_to_vault,
        defer_compile=defer_compile,
        vault_data_dir=vault_data_dir,
        reject_synthetic_media=reject_synthetic_media,
        shared_broll_catalog_path=shared_broll_catalog_path,
    )


@tool_guard
def broll_apply_review_impl(
    job_state_path: str,
    overrides_path: str,
    output_dir: str,
    compile_kdenlive: bool = True,
    refresh_downstream: bool = True,
) -> dict[str, Any]:
    """Reapply review overrides, recompile, validate and dashboard."""
    return apply_broll_review_overrides(
        job_state_path,
        overrides_path,
        output_dir,
        compile_kdenlive=compile_kdenlive,
        refresh_downstream=refresh_downstream,
    )


@mcp.tool
def broll_apply_review(
    job_state_path: str,
    overrides_path: str,
    output_dir: str,
    compile_kdenlive: bool = True,
    refresh_downstream: bool = True,
) -> dict[str, Any]:
    """Reapply review overrides, recompile, validate and dashboard."""
    return broll_apply_review_impl(
        job_state_path=job_state_path,
        overrides_path=overrides_path,
        output_dir=output_dir,
        compile_kdenlive=compile_kdenlive,
        refresh_downstream=refresh_downstream,
    )


@tool_guard
def broll_render_impl(
    kdenlive_path: str,
    output_mp4_path: str = "",
    mode: Literal["preview", "final"] = "final",
    use_nvenc: bool = True,
    auto_suffix_if_locked: bool = True,
) -> dict[str, Any]:
    """Render a B-roll .kdenlive to MP4 explicitly via melt."""
    result = render_broll_kdenlive(
        Path(kdenlive_path),
        Path(output_mp4_path) if output_mp4_path else None,
        mode=mode,
        use_nvenc=use_nvenc,
        auto_suffix_if_locked=auto_suffix_if_locked,
    )
    return {"ok": True, **result.model_dump()}


@mcp.tool
def broll_render(
    kdenlive_path: str,
    output_mp4_path: str = "",
    mode: Literal["preview", "final"] = "final",
    use_nvenc: bool = True,
    auto_suffix_if_locked: bool = True,
) -> dict[str, Any]:
    """Render a B-roll .kdenlive to MP4 explicitly via melt."""
    return broll_render_impl(
        kdenlive_path=kdenlive_path,
        output_mp4_path=output_mp4_path,
        mode=mode,
        use_nvenc=use_nvenc,
        auto_suffix_if_locked=auto_suffix_if_locked,
    )


@tool_guard
def broll_cleanup_unused_impl(output_dir: str) -> dict[str, Any]:
    """Remove unreferenced downloads from ``broll_pool/``."""
    return cleanup_unused_broll_pool(Path(output_dir))


@mcp.tool
def broll_cleanup_unused(output_dir: str) -> dict[str, Any]:
    """Remove unreferenced downloads from ``broll_pool/``."""
    return broll_cleanup_unused_impl(output_dir)


def main(argv: list[str] | None = None) -> int:
    configure_clean_cli()
    load_workspace_env()
    parser = argparse.ArgumentParser(prog="vf-broll-mcp")
    parser.add_argument(
        "--check",
        action="store_true",
        help="print the health JSON and exit",
    )
    args = parser.parse_args(argv)
    if args.check:
        payload = run_self_check()
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0 if payload["ok"] else 1
    if "pytest" not in sys.modules:
        configure_mcp_stdio_guard()
    mcp.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
