# ruff: noqa: E402
"""FastMCP server for free music/SFX and Kdenlive audio projects."""

from __future__ import annotations

from vf_core.mcp_protocol import (
    configure_mcp_stdio_guard,
    configure_mcp_stdio_guard_if_server,
)

configure_mcp_stdio_guard_if_server(("vf-audio-mcp",), module_name=__name__)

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
    StageManifest,
    read_json_model,
)
from vf_core.env import configure_clean_cli, load_workspace_env
from vf_core.envelope import BaseTimeline, base_timeline_from_video
from vf_core.ffmpeg import CoreMediaError
from vf_core.mcp_common import (
    base_media_health,
    build_tool_guard,
    resolve_job_profile,
)
from vf_core.mcp_protocol import install_mcp_error_middleware
from vf_core.timeline_occupancy import load_timeline_occupancy
from vf_core.transcript import resolve_transcript
from vf_core.workspace import resolve_project_root

from . import __version__
from .cues import suggest_audio_cues
from .models import (
    DuckingMode,
    MusicPlacement,
    SfxPlacement,
    VoicePolishPreset,
)
from .pipeline import apply_audio_project, render_audio_kdenlive
from .providers import (
    cleanup_unused_audio_pool,
    providers_status,
    search_audio,
    search_audio_batch,
)

mcp = FastMCP("vf-audio", version=__version__, strict_input_validation=True)
install_mcp_error_middleware(mcp)

_FIX_HINTS = {
    "missing_audio_input": ("Informe job_state_path (modo 2b) ou video_path (mp4 avulso)."),
    "empty_audio_plan": ("Envie music/sfx ou mantenha normalize_dialogue=True."),
    "audio_asset_missing": ("Confira local_path: o arquivo precisa existir antes do apply."),
    "audio_manifest_missing": (
        "Rode audio_apply antes de limpar o pool: falta manifests/audio.json no output_dir."
    ),
    "audio_candidate_not_found": (
        "Busque com audio_search antes e envie um candidate_id "
        "presente em audio_catalog.json, ou informe local_path."
    ),
    "sfx_out_of_bounds": "Use at_sec menor que a duração editada do vídeo.",
    "music_out_of_bounds": ("Use start_sec menor que a duração editada do vídeo."),
    "audio_track_too_short": "Use uma faixa de áudio com mais de 0,2 s.",
    "missing_audio_query": "Informe uma query curta para a busca.",
    "vault_empty_no_fallback": (
        "O vf-vault está vazio ou indisponível: popule o Vault com "
        "vf-vault ingest-json/ingest ou autorize fallback externo "
        "explicitamente com allow_external_fallback=True."
    ),
    "vault_unavailable": (
        "Verifique se packages/vf-vault está disponível e se o data-dir do Vault foi inicializado."
    ),
    "invalid_enum_tag": (
        "Use apenas tags presentes no Enum fechado retornado por vf-vault catalog-enum."
    ),
    "invalid_kind": "Use kind music ou sfx.",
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
    return {
        "sfx_dir": str(resolve_approved_dir("sfx")),
        "sfx_count": len(list_approved_media("sfx")),
        "music_dir": str(resolve_approved_dir("music")),
        "music_count": len(list_approved_media("music")),
    }


def _health_payload(work_dir: str = "") -> dict[str, Any]:
    base = base_media_health(work_dir)
    provider_status = providers_status()
    keyed = [
        name for name in ("freesound", "jamendo", "coverr") if provider_status[name]["configured"]
    ]
    keyless = [
        name
        for name in ("openverse", "wikimedia", "archive", "local")
        if provider_status[name]["configured"]
    ]
    capability_summary = {
        "keyed_providers": keyed,
        "keyless_providers": keyless,
        "degraded_keyless": not keyed,
        "hint": (
            "Sem FREESOUND/JAMENDO/COVERR configurados: a busca usa "
            "apenas provedores keyless/locais (openverse/wikimedia/"
            "archive), com menor cobertura de SFX/música curada."
            if not keyed
            else "Provedores com chave configurados."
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


def _resolve_from(
    base: Path,
    raw: str,
    *,
    project_dir: str | Path | None = None,
) -> Path:
    path = Path(raw).expanduser()
    if path.is_absolute():
        return path
    primary = base / path
    if primary.exists() or not project_dir or not str(project_dir).strip():
        return primary
    fallback = Path(project_dir).expanduser() / path
    return fallback if fallback.exists() else primary


def _load_transcript(
    job_state_path: str,
    video_path: str,
    transcript_path: str,
) -> tuple[EditedTranscript, JobState | None, Path | None]:
    if not job_state_path and not video_path:
        raise ValueError("missing_audio_input")
    if job_state_path:
        job_path = Path(job_state_path).expanduser()
        job = read_json_model(job_path, JobState)
        raw = transcript_path or job.edited_transcript_path
        if not raw:
            raise FileNotFoundError("transcript_not_found")
        path = _resolve_from(
            job_path.parent,
            raw,
            project_dir=job.project_dir,
        )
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


def _warn_optional_json_failure(
    warning: str,
    path: Path,
    exc: Exception,
    **extra: Any,
) -> None:
    print(
        json.dumps(
            {
                "warning": warning,
                "path": str(path),
                "error": f"{type(exc).__name__}: {exc}",
                **extra,
            },
            ensure_ascii=False,
        ),
        file=sys.stderr,
    )


def _load_base_timeline(
    job: JobState | None,
    job_path: Path | None,
    video_path: str,
) -> BaseTimeline | None:
    if job is not None and job_path is not None:
        if job.base_timeline_path:
            path = _resolve_from(
                job_path.parent,
                job.base_timeline_path,
                project_dir=job.project_dir,
            )
            try:
                return read_json_model(path, BaseTimeline)
            except (OSError, ValueError, CoreMediaError) as exc:
                if path.exists():
                    _warn_optional_json_failure(
                        "base_timeline_load_failed",
                        path,
                        exc,
                    )
                return None
        source = _resolve_from(
            job_path.parent,
            job.base_video or job.source_video,
            project_dir=job.project_dir,
        )
        try:
            return base_timeline_from_video(source)
        except (OSError, ValueError, CoreMediaError) as exc:
            if source.exists():
                _warn_optional_json_failure(
                    "base_timeline_load_failed",
                    source,
                    exc,
                )
            return None
    if video_path:
        source = Path(video_path).expanduser().resolve()
        try:
            return base_timeline_from_video(source)
        except (OSError, ValueError, CoreMediaError) as exc:
            if source.exists():
                _warn_optional_json_failure(
                    "base_timeline_load_failed",
                    source,
                    exc,
                )
            return None
    return None


def _load_manifest(
    job: JobState | None,
    job_path: Path | None,
    stage: str,
) -> StageManifest | None:
    if job is None or job_path is None:
        return None
    raw = job.manifests.get(stage)
    if not raw:
        return None
    path = _resolve_from(
        job_path.parent,
        raw,
        project_dir=job.project_dir,
    )
    try:
        return read_json_model(path, StageManifest)
    except (OSError, ValueError, CoreMediaError) as exc:
        if path.exists():
            _warn_optional_json_failure(
                "manifest_load_failed",
                path,
                exc,
                stage=stage,
            )
        return None


def _validate_search_numeric_params(
    *,
    limit: int,
    min_score: float,
    cooldown_window: int,
    min_duration_sec: float | None,
    max_duration_sec: float | None,
    max_workers: int | None = None,
) -> None:
    if int(limit) < 0:
        raise ValueError("validation_error")
    if not math.isfinite(float(min_score)) or not (0.0 <= float(min_score) <= 1.0):
        raise ValueError("validation_error")
    if int(cooldown_window) < 0:
        raise ValueError("validation_error")
    if max_workers is not None and int(max_workers) < 1:
        raise ValueError("validation_error")
    for value in (min_duration_sec, max_duration_sec):
        if value is not None and not math.isfinite(float(value)):
            raise ValueError("validation_error")


def _validate_batch_entry_numeric_params(
    queries: list[dict[str, Any]] | list[str],
) -> None:
    for entry in queries:
        if not isinstance(entry, dict):
            continue
        for key in ("min_duration_sec", "max_duration_sec"):
            value = entry.get(key)
            if value is not None and not math.isfinite(float(value)):
                raise ValueError("validation_error")
        raw_limit = entry.get("limit")
        if raw_limit is not None and int(raw_limit) < 0:
            raise ValueError("validation_error")


def _find_captions_plan(
    job: JobState | None,
    job_path: Path | None,
) -> Path | None:
    if job is None or job_path is None:
        return None
    project_root = resolve_project_root(job_path)
    search_dirs = [
        project_root / "_dados" / "legendas",
        job_path.parent / "_dados" / "legendas",
        job_path.parent / "assets" / "captions",
        job_path.parent,
        project_root,
    ]
    captions_raw = job.manifests.get("captions")
    if captions_raw:
        manifest_path = _resolve_from(
            job_path.parent,
            captions_raw,
            project_dir=job.project_dir,
        )
        search_dirs.append(manifest_path.parent.parent / "assets" / "captions")
        search_dirs.append(manifest_path.parent)
    candidates: list[Path] = []
    _seen: set[str] = set()
    for _dir in search_dirs:
        for _name in ("captions_plan.json", "caption_plan.json"):
            _candidate = _dir / _name
            _key = str(_candidate)
            if _key in _seen:
                continue
            _seen.add(_key)
            candidates.append(_candidate)
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


@tool_guard
def audio_health_impl(work_dir: str = "") -> dict[str, Any]:
    """Report FFmpeg, melt, NVENC, providers and package versions."""
    return _health_payload(work_dir)


@mcp.tool
def audio_health(work_dir: str = "") -> dict[str, Any]:
    """Report FFmpeg, melt, NVENC, providers and package versions."""
    return audio_health_impl(work_dir)


@tool_guard
def audio_suggest_cues_impl(
    job_state_path: str = "",
    video_path: str = "",
    transcript_path: str = "",
    max_sfx: int = 10,
    min_sfx_gap_sec: float = 6.0,
    basic_only: bool = True,
) -> dict[str, Any]:
    """Suggest one music bed plus spaced SFX cues from the timeline."""
    transcript, job, job_path = _load_transcript(
        job_state_path,
        video_path,
        transcript_path,
    )
    _profile = resolve_job_profile(Path(job_state_path) if job_state_path else None)
    occupancy = load_timeline_occupancy(job_path) if job_path else None
    cues = suggest_audio_cues(
        transcript,
        base_timeline=_load_base_timeline(job, job_path, video_path),
        broll_manifest=_load_manifest(job, job_path, "broll"),
        motion_manifest=_load_manifest(job, job_path, "motion"),
        captions_plan_path=_find_captions_plan(job, job_path),
        max_sfx=max_sfx,
        min_sfx_gap_sec=min_sfx_gap_sec,
        basic_only=basic_only,
        occupancy=occupancy,
        hide_v1=bool(getattr(_profile, "hide_v1", False)),
    )
    if not _profile.music_enabled:
        cues = [cue for cue in cues if cue.kind != "music"]
    if not _profile.sfx_enabled:
        cues = [cue for cue in cues if cue.kind != "sfx"]
    return {
        "ok": True,
        "cues": [cue.model_dump(mode="json") for cue in cues],
        "cue_count": len(cues),
        "music_count": sum(1 for cue in cues if cue.kind == "music"),
        "sfx_count": sum(1 for cue in cues if cue.kind == "sfx"),
    }


@mcp.tool
def audio_suggest_cues(
    job_state_path: str = "",
    video_path: str = "",
    transcript_path: str = "",
    max_sfx: int = 10,
    min_sfx_gap_sec: float = 6.0,
    basic_only: bool = True,
) -> dict[str, Any]:
    """Suggest one music bed plus spaced SFX cues from the timeline."""
    return audio_suggest_cues_impl(
        job_state_path=job_state_path,
        video_path=video_path,
        transcript_path=transcript_path,
        max_sfx=max_sfx,
        min_sfx_gap_sec=min_sfx_gap_sec,
        basic_only=basic_only,
    )


@tool_guard
def audio_search_impl(
    query: str,
    output_dir: str,
    kind: Literal["music", "sfx"] = "music",
    limit: int = 5,
    local_audio_dir: str = "",
    prefer_local: bool = True,
    allow_attribution: bool = False,
    providers: list[str] | None = None,
    allow_vocals: bool = False,
    use_cache: bool = True,
    min_duration_sec: float | None = None,
    max_duration_sec: float | None = None,
    shared_cache_dir: str = "",
    source_mode: Literal[
        "vault_only",
        "vault_first",
        "online_only",
        "auto",
        "approved_only",
    ] = "vault_only",
    approved_dir: str = "",
    job_state_path: str = "",
    allow_external_fallback: bool = False,
    min_score: float = 0.22,
    required_tags: list[str] | None = None,
    prefer_tags: list[str] | None = None,
    asset_ids: list[int] | None = None,
    exclude_ids: list[int] | None = None,
    recent_used_ids: list[int] | None = None,
    cooldown_window: int = 3,
    vault_data_dir: str = "",
) -> dict[str, Any]:
    """Search Vault-only (or explicitly opted-in online) audio."""
    _validate_search_numeric_params(
        limit=limit,
        min_score=min_score,
        cooldown_window=cooldown_window,
        min_duration_sec=min_duration_sec,
        max_duration_sec=max_duration_sec,
    )
    load_workspace_env()
    effective_min = min_duration_sec
    effective_local = local_audio_dir
    if job_state_path:
        _profile = resolve_job_profile(job_state_path)
        if effective_min is None and kind == "music":
            effective_min = _profile.music_min_duration_sec
        if not effective_local:
            effective_local = (
                _profile.local_music_dir if kind == "music" else _profile.local_sfx_dir
            )
    candidates, warnings = search_audio(
        query,
        Path(output_dir),
        kind=kind,
        limit=limit,
        local_audio_dir=effective_local or None,
        prefer_local=prefer_local,
        allow_attribution=allow_attribution,
        providers=providers,
        allow_vocals=allow_vocals,
        min_duration_sec=effective_min,
        max_duration_sec=max_duration_sec,
        shared_cache_dir=shared_cache_dir or None,
        source_mode=source_mode,
        approved_dir=approved_dir or None,
        allow_external_fallback=allow_external_fallback,
        min_score=min_score,
        required_tags=required_tags or (),
        prefer_tags=prefer_tags or (),
        asset_ids=asset_ids,
        exclude_ids=exclude_ids,
        recent_used_ids=recent_used_ids,
        cooldown_window=cooldown_window,
        vault_data_dir=vault_data_dir or None,
        use_cache=use_cache,
    )
    return {
        "ok": True,
        "query": query,
        "kind": kind,
        "candidates": [candidate.model_dump(mode="json") for candidate in candidates],
        "count": len(candidates),
        "warnings": warnings,
    }


@mcp.tool
def audio_search(
    query: str,
    output_dir: str,
    kind: Literal["music", "sfx"] = "music",
    limit: int = 5,
    local_audio_dir: str = "",
    prefer_local: bool = True,
    allow_attribution: bool = False,
    providers: list[str] | None = None,
    allow_vocals: bool = False,
    use_cache: bool = True,
    min_duration_sec: float | None = None,
    max_duration_sec: float | None = None,
    shared_cache_dir: str = "",
    source_mode: Literal[
        "vault_only",
        "vault_first",
        "online_only",
        "auto",
        "approved_only",
    ] = "vault_only",
    approved_dir: str = "",
    job_state_path: str = "",
    allow_external_fallback: bool = False,
    min_score: float = 0.22,
    required_tags: list[str] | None = None,
    prefer_tags: list[str] | None = None,
    asset_ids: list[int] | None = None,
    exclude_ids: list[int] | None = None,
    recent_used_ids: list[int] | None = None,
    cooldown_window: int = 3,
    vault_data_dir: str = "",
) -> dict[str, Any]:
    """Search Vault-only (or explicitly opted-in online) audio."""
    return audio_search_impl(
        query=query,
        output_dir=output_dir,
        kind=kind,
        limit=limit,
        local_audio_dir=local_audio_dir,
        prefer_local=prefer_local,
        allow_attribution=allow_attribution,
        providers=providers,
        allow_vocals=allow_vocals,
        use_cache=use_cache,
        min_duration_sec=min_duration_sec,
        max_duration_sec=max_duration_sec,
        shared_cache_dir=shared_cache_dir,
        source_mode=source_mode,
        approved_dir=approved_dir,
        job_state_path=job_state_path,
        allow_external_fallback=allow_external_fallback,
        min_score=min_score,
        required_tags=required_tags,
        prefer_tags=prefer_tags,
        asset_ids=asset_ids,
        exclude_ids=exclude_ids,
        recent_used_ids=recent_used_ids,
        cooldown_window=cooldown_window,
        vault_data_dir=vault_data_dir,
    )


def _batch_queries_with_profile(
    queries: list[dict[str, Any]] | list[str],
    *,
    default_kind: str,
    profile: Any,
    min_duration_sec: float | None,
) -> list[dict[str, Any]]:
    music_min = (
        float(min_duration_sec)
        if min_duration_sec is not None
        else float(profile.music_min_duration_sec)
    )
    normalized: list[dict[str, Any]] = []
    for raw in queries:
        if isinstance(raw, dict):
            entry = dict(raw)
            if "kind" in entry and entry.get("kind"):
                item_kind = str(entry["kind"])
            elif "kind" not in entry and entry.get("category"):
                item_kind = "sfx"
            else:
                item_kind = str(default_kind)
            if not entry.get("local_audio_dir"):
                entry["local_audio_dir"] = (
                    profile.local_music_dir
                    if item_kind == "music"
                    else profile.local_sfx_dir
                )
            if item_kind == "music":
                if entry.get("min_duration_sec") is None:
                    entry["min_duration_sec"] = music_min
            elif "min_duration_sec" not in entry:
                entry["min_duration_sec"] = None
            normalized.append(entry)
            continue
        item_kind = str(default_kind)
        entry = {
            "query": str(raw),
            "local_audio_dir": (
                profile.local_music_dir
                if item_kind == "music"
                else profile.local_sfx_dir
            ),
            "min_duration_sec": music_min if item_kind == "music" else None,
        }
        normalized.append(entry)
    return normalized


@tool_guard
def audio_search_batch_impl(
    queries: list[dict[str, Any]] | list[str],
    output_dir: str,
    kind: Literal["music", "sfx"] = "music",
    limit: int = 2,
    local_audio_dir: str = "",
    prefer_local: bool = True,
    allow_attribution: bool = False,
    providers: list[str] | None = None,
    allow_vocals: bool = False,
    use_cache: bool = True,
    min_duration_sec: float | None = None,
    max_duration_sec: float | None = None,
    shared_cache_dir: str = "",
    source_mode: Literal[
        "vault_only",
        "vault_first",
        "online_only",
        "auto",
        "approved_only",
    ] = "vault_only",
    approved_dir: str = "",
    job_state_path: str = "",
    max_workers: int = 4,
    allow_external_fallback: bool = False,
    min_score: float = 0.22,
    required_tags: list[str] | None = None,
    prefer_tags: list[str] | None = None,
    asset_ids: list[int] | None = None,
    exclude_ids: list[int] | None = None,
    recent_used_ids: list[int] | None = None,
    cooldown_window: int = 3,
    vault_data_dir: str = "",
) -> dict[str, Any]:
    """Search several music/SFX queries in parallel sharing one catalog."""
    _validate_search_numeric_params(
        limit=limit,
        min_score=min_score,
        cooldown_window=cooldown_window,
        min_duration_sec=min_duration_sec,
        max_duration_sec=max_duration_sec,
        max_workers=max_workers,
    )
    _validate_batch_entry_numeric_params(queries)
    load_workspace_env()
    effective_min = min_duration_sec
    effective_local = local_audio_dir
    effective_queries: list[dict[str, Any]] | list[str] = queries
    if job_state_path:
        _profile = resolve_job_profile(job_state_path)
        if local_audio_dir:
            if effective_min is None and kind == "music":
                effective_min = _profile.music_min_duration_sec
        else:
            effective_queries = _batch_queries_with_profile(
                queries,
                default_kind=kind,
                profile=_profile,
                min_duration_sec=min_duration_sec,
            )
    _validate_batch_entry_numeric_params(effective_queries)
    results, warnings = search_audio_batch(
        effective_queries,
        Path(output_dir),
        kind=kind,
        limit=limit,
        local_audio_dir=effective_local or None,
        prefer_local=prefer_local,
        allow_attribution=allow_attribution,
        providers=providers,
        allow_vocals=allow_vocals,
        use_cache=use_cache,
        min_duration_sec=effective_min,
        max_duration_sec=max_duration_sec,
        shared_cache_dir=shared_cache_dir or None,
        source_mode=source_mode,
        approved_dir=approved_dir or None,
        allow_external_fallback=allow_external_fallback,
        min_score=min_score,
        required_tags=required_tags or (),
        prefer_tags=prefer_tags or (),
        asset_ids=asset_ids,
        exclude_ids=exclude_ids,
        recent_used_ids=recent_used_ids,
        cooldown_window=cooldown_window,
        vault_data_dir=vault_data_dir or None,
        max_workers=max_workers,
    )
    catalog_path = Path(output_dir) / "audio_catalog.json"
    serialized_results: list[dict[str, Any]] = []
    for entry in results:
        serialized_candidates = [candidate.model_dump(mode="json") for candidate in entry["items"]]
        serialized_results.append(
            {
                "query": entry["query"],
                "kind": entry["kind"],
                "candidates": serialized_candidates,
                "items": serialized_candidates,
                "count": len(serialized_candidates),
                "warnings": entry["warnings"],
            }
        )
    return {
        "ok": True,
        "results": serialized_results,
        "query_count": len(results),
        "warnings": warnings,
        "catalog_path": (str(catalog_path.resolve()) if catalog_path.is_file() else None),
    }


@mcp.tool
def audio_search_batch(
    queries: list[dict[str, Any]] | list[str],
    output_dir: str,
    kind: Literal["music", "sfx"] = "music",
    limit: int = 2,
    local_audio_dir: str = "",
    prefer_local: bool = True,
    allow_attribution: bool = False,
    providers: list[str] | None = None,
    allow_vocals: bool = False,
    use_cache: bool = True,
    min_duration_sec: float | None = None,
    max_duration_sec: float | None = None,
    shared_cache_dir: str = "",
    source_mode: Literal[
        "vault_only",
        "vault_first",
        "online_only",
        "auto",
        "approved_only",
    ] = "vault_only",
    approved_dir: str = "",
    job_state_path: str = "",
    max_workers: int = 4,
    allow_external_fallback: bool = False,
    min_score: float = 0.22,
    required_tags: list[str] | None = None,
    prefer_tags: list[str] | None = None,
    asset_ids: list[int] | None = None,
    exclude_ids: list[int] | None = None,
    recent_used_ids: list[int] | None = None,
    cooldown_window: int = 3,
    vault_data_dir: str = "",
) -> dict[str, Any]:
    """Search several music/SFX queries in parallel sharing one catalog."""
    return audio_search_batch_impl(
        queries=queries,
        output_dir=output_dir,
        kind=kind,
        limit=limit,
        local_audio_dir=local_audio_dir,
        prefer_local=prefer_local,
        allow_attribution=allow_attribution,
        providers=providers,
        allow_vocals=allow_vocals,
        use_cache=use_cache,
        min_duration_sec=min_duration_sec,
        max_duration_sec=max_duration_sec,
        shared_cache_dir=shared_cache_dir,
        source_mode=source_mode,
        approved_dir=approved_dir,
        job_state_path=job_state_path,
        max_workers=max_workers,
        allow_external_fallback=allow_external_fallback,
        min_score=min_score,
        required_tags=required_tags,
        prefer_tags=prefer_tags,
        asset_ids=asset_ids,
        exclude_ids=exclude_ids,
        recent_used_ids=recent_used_ids,
        cooldown_window=cooldown_window,
        vault_data_dir=vault_data_dir,
    )


@tool_guard
def audio_apply_impl(
    output_dir: str,
    job_state_path: str = "",
    video_path: str = "",
    transcript_path: str = "",
    music: list[dict[str, Any]] | None = None,
    music_tracks: list[dict[str, Any]] | None = None,
    crossfade_sec: float = 2.0,
    sfx: list[dict[str, Any]] | None = None,
    voice_polish: VoicePolishPreset | None = None,
    ducking_mode: DuckingMode | None = None,
    normalize_dialogue: bool = True,
    dialogue_target_lufs: float = -16.0,
    dialogue_mode: Literal["auto", "track_gain", "normalized_wav"] = "auto",
    dialogue_gain_db_override: float | None = None,
    generate_review_html: bool = True,
    project_name: str = "",
    vault_data_dir: str = "",
    shared_cache_dir: str = "",
) -> dict[str, Any]:
    """Apply dialogue gain, ducked music and SFX without generating MP4."""
    if voice_polish is not None and voice_polish not in {
        "off",
        "clean",
        "broadcast",
    }:
        raise ValueError("validation_error")
    if ducking_mode is not None and ducking_mode not in {
        "standard",
        "tight_adaptive",
    }:
        raise ValueError("validation_error")
    result = apply_audio_project(
        output_dir=Path(output_dir),
        job_state_path=(Path(job_state_path) if job_state_path else None),
        video_path=(Path(video_path) if video_path else None),
        transcript_path=(Path(transcript_path) if transcript_path else None),
        music=music or (),
        music_tracks=music_tracks,
        crossfade_sec=crossfade_sec,
        sfx=sfx or (),
        voice_polish=voice_polish,
        ducking_mode=ducking_mode,
        normalize_dialogue=normalize_dialogue,
        dialogue_target_lufs=dialogue_target_lufs,
        dialogue_mode=dialogue_mode,
        dialogue_gain_db_override=dialogue_gain_db_override,
        generate_review_html=generate_review_html,
        project_name=project_name,
        vault_data_dir=vault_data_dir or None,
        shared_cache_dir=shared_cache_dir or None,
    )
    return {"ok": True, **result.model_dump()}


@mcp.tool
def audio_apply(
    output_dir: str,
    job_state_path: str = "",
    video_path: str = "",
    transcript_path: str = "",
    music: list[MusicPlacement] | None = None,
    music_tracks: list[MusicPlacement] | None = None,
    crossfade_sec: float = 2.0,
    sfx: list[SfxPlacement] | None = None,
    voice_polish: VoicePolishPreset | None = None,
    ducking_mode: DuckingMode | None = None,
    normalize_dialogue: bool = True,
    dialogue_target_lufs: float = -16.0,
    dialogue_mode: Literal["auto", "track_gain", "normalized_wav"] = "auto",
    dialogue_gain_db_override: float | None = None,
    generate_review_html: bool = True,
    project_name: str = "",
    vault_data_dir: str = "",
    shared_cache_dir: str = "",
) -> dict[str, Any]:
    """Apply dialogue gain, ducked music and SFX without generating MP4.

    ``music``/``music_tracks`` são ``MusicPlacement`` (``asset_id``
    opcional: derivado de ``candidate_id``, do stem de ``local_path``
    ou ``music_XX``) e ``sfx`` são ``SfxPlacement``
    (``at_sec``/``max_duration_sec``/``category``); ``candidate_id``
    puro resolve ``local_path`` e créditos via ``audio_catalog.json``.
    """
    return audio_apply_impl(
        output_dir=output_dir,
        job_state_path=job_state_path,
        video_path=video_path,
        transcript_path=transcript_path,
        music=music,
        music_tracks=music_tracks,
        crossfade_sec=crossfade_sec,
        sfx=sfx,
        voice_polish=voice_polish,
        ducking_mode=ducking_mode,
        normalize_dialogue=normalize_dialogue,
        dialogue_target_lufs=dialogue_target_lufs,
        dialogue_mode=dialogue_mode,
        dialogue_gain_db_override=dialogue_gain_db_override,
        generate_review_html=generate_review_html,
        project_name=project_name,
        vault_data_dir=vault_data_dir,
        shared_cache_dir=shared_cache_dir,
    )


@tool_guard
def audio_cleanup_unused_impl(output_dir: str) -> dict[str, Any]:
    """Remove unreferenced downloads from ``audio_pool/``."""
    return cleanup_unused_audio_pool(Path(output_dir))


@mcp.tool
def audio_cleanup_unused(output_dir: str) -> dict[str, Any]:
    """Remove unreferenced downloads from ``audio_pool/``."""
    return audio_cleanup_unused_impl(output_dir)


@tool_guard
def audio_render_impl(
    kdenlive_path: str,
    output_mp4_path: str = "",
    mode: Literal["preview", "final"] = "final",
    use_nvenc: bool = True,
    auto_suffix_if_locked: bool = True,
) -> dict[str, Any]:
    """Render an audio .kdenlive to MP4 explicitly via melt."""
    result = render_audio_kdenlive(
        Path(kdenlive_path),
        Path(output_mp4_path) if output_mp4_path else None,
        mode=mode,
        use_nvenc=use_nvenc,
        auto_suffix_if_locked=auto_suffix_if_locked,
    )
    return {"ok": True, **result.model_dump()}


@mcp.tool
def audio_render(
    kdenlive_path: str,
    output_mp4_path: str = "",
    mode: Literal["preview", "final"] = "final",
    use_nvenc: bool = True,
    auto_suffix_if_locked: bool = True,
) -> dict[str, Any]:
    """Render an audio .kdenlive to MP4 explicitly via melt."""
    return audio_render_impl(
        kdenlive_path=kdenlive_path,
        output_mp4_path=output_mp4_path,
        mode=mode,
        use_nvenc=use_nvenc,
        auto_suffix_if_locked=auto_suffix_if_locked,
    )


def main(argv: list[str] | None = None) -> int:
    configure_clean_cli()
    load_workspace_env()
    parser = argparse.ArgumentParser(prog="vf-audio-mcp")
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
