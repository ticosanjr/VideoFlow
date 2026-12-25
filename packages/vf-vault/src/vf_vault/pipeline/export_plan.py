"""Exportação determinística de planos do Vault para rascunho JSON Kdenlive."""

from __future__ import annotations

import json
import math
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from vf_vault.io_utils import write_text_atomic
from vf_vault.pipeline.matcher import (
    CueSuggestions,
    MatchPlan,
    ScriptAssetSuggestion,
    ScriptSuggestionReport,
)

_ALLOWED_FPS = (24, 25, 30, 50, 60)
_ALLOWED_ASPECTS = ("landscape_16_9", "portrait_9_16", "square_1_1")
_DRAFT_KIND = "kdenlive_plan_draft"


def _seconds(value: object) -> float:
    number = float(value or 0.0)
    if not math.isfinite(number):
        raise ValueError("valor de tempo não finito no plano")
    return round(number, 6)


def _unique_strings(values: object) -> list[str]:
    if not isinstance(values, (list, tuple)):
        return []
    return [str(value) for value in values if str(value).strip()]


def _coerce_plan(
    plan: MatchPlan | ScriptSuggestionReport | Mapping[str, Any],
) -> tuple[str, MatchPlan | ScriptSuggestionReport]:
    if isinstance(plan, MatchPlan):
        return "match_plan", plan
    if isinstance(plan, ScriptSuggestionReport):
        return "script_suggestion_report", plan
    if isinstance(plan, Mapping):
        if "matched" in plan or "gaps" in plan or "sfx_suggestions" in plan:
            return "match_plan", MatchPlan.model_validate(dict(plan))
        if "cues" in plan:
            return "script_suggestion_report", ScriptSuggestionReport.model_validate(
                dict(plan)
            )
        raise ValueError("plano não reconhecido: esperado MatchPlan ou ScriptSuggestionReport")
    raise ValueError(
        "plano inválido: esperado MatchPlan ou ScriptSuggestionReport"
    )


def _suggestion_broll(
    cue: CueSuggestions,
    suggestion: ScriptAssetSuggestion,
    position: int,
) -> dict[str, Any]:
    return {
        "slot_id": f"broll_{int(cue.cue_index):03d}_{position:02d}",
        "source": "vault_id",
        "vault_asset_id": int(suggestion.asset_id),
        "required_tags": _unique_strings(suggestion.tags),
        "query": str(cue.query),
        "motion": "zoom_in",
        "pip_narrator": False,
        "pip_corner": "bottom_right",
        "reason": str(suggestion.reason or "script_suggestion"),
        "start_sec": _seconds(cue.start_sec),
        "end_sec": _seconds(cue.end_sec),
        "asset_id": int(suggestion.asset_id),
        "media_type": str(suggestion.media_type),
        "title": str(suggestion.title),
        "file_path": str(suggestion.file_path),
        "duration_sec": _seconds(suggestion.duration_sec),
        "source_url": suggestion.source_url,
        "tags": _unique_strings(suggestion.tags),
        "labels": _unique_strings(suggestion.labels),
        "score": round(float(suggestion.score), 6),
        "cue_index": int(cue.cue_index),
    }


def _suggestion_sfx(
    cue: CueSuggestions,
    suggestion: ScriptAssetSuggestion,
    position: int,
) -> dict[str, Any]:
    return {
        "slot_id": f"sfx_{int(cue.cue_index):03d}_{position:02d}",
        "at_sec": _seconds(cue.start_sec),
        "vault_asset_id": int(suggestion.asset_id),
        "required_tags": _unique_strings(suggestion.tags),
        "linked_slot_id": "",
        "gain_db": -18.0,
        "reason": str(suggestion.reason or "script_suggestion"),
        "asset_id": int(suggestion.asset_id),
        "file_path": str(suggestion.file_path),
        "duration_sec": _seconds(suggestion.duration_sec),
        "trigger_reason": str(suggestion.reason or "script_suggestion"),
        "gain_jitter_db": 0.0,
        "cooldown_relaxed": False,
        "score": round(float(suggestion.score), 6),
        "tags": _unique_strings(suggestion.tags),
        "cue_index": int(cue.cue_index),
    }


def _suggestion_music(
    cue: CueSuggestions,
    suggestion: ScriptAssetSuggestion,
    position: int,
) -> dict[str, Any]:
    return {
        "slot_id": f"music_{position:02d}",
        "start_sec": _seconds(cue.start_sec),
        "end_sec": _seconds(cue.end_sec),
        "vault_asset_id": int(suggestion.asset_id),
        "required_tags": _unique_strings(suggestion.tags),
        "base_gain_db": -18.0,
        "duck_gain_db": -28.0,
        "loop": True,
        "asset_id": int(suggestion.asset_id),
        "file_path": str(suggestion.file_path),
        "title": str(suggestion.title),
        "duration_sec": _seconds(suggestion.duration_sec),
        "bpm": None,
        "score": round(float(suggestion.score), 6),
        "gain_jitter_db": 0.0,
        "cooldown_relaxed": False,
        "tags": _unique_strings(suggestion.tags),
        "cue_index": int(cue.cue_index),
    }


def _draft_from_script_report(
    report: ScriptSuggestionReport,
) -> dict[str, Any]:
    brolls: list[dict[str, Any]] = []
    sfx: list[dict[str, Any]] = []
    music: list[dict[str, Any]] = []
    gaps: list[dict[str, Any]] = []
    for cue in sorted(report.cues, key=lambda item: (float(item.start_sec), int(item.cue_index))):
        cue_broll_count = 0
        for suggestion in [*cue.videos, *cue.images]:
            cue_broll_count += 1
            brolls.append(
                _suggestion_broll(cue, suggestion, cue_broll_count)
            )
        for position, suggestion in enumerate(cue.sfx, start=1):
            sfx.append(_suggestion_sfx(cue, suggestion, position))
        for position, suggestion in enumerate(cue.music, start=1):
            music.append(_suggestion_music(cue, suggestion, position))
        if cue_broll_count == 0:
            gaps.append(
                {
                    "cue_index": int(cue.cue_index),
                    "start_sec": _seconds(cue.start_sec),
                    "end_sec": _seconds(cue.end_sec),
                    "query": str(cue.query),
                    "reason": "no_script_asset_suggestion",
                    "best_similarity": None,
                }
            )
    return {
        "brolls": brolls,
        "sfx": sfx,
        "music": music,
        "gaps": gaps,
        "summary": {
            "total_cues": int(report.total_cues),
            "broll_count": len(brolls),
            "sfx_count": len(sfx),
            "music_count": len(music),
            "gap_count": len(gaps),
        },
    }


def _draft_from_match_plan(plan: MatchPlan) -> dict[str, Any]:
    sorted_matched = sorted(
        plan.matched,
        key=lambda item: (float(item.start_sec), int(item.cue_index), int(item.asset_id)),
    )
    brolls: list[dict[str, Any]] = []
    slot_by_cue: dict[int, str] = {}
    for position, slot in enumerate(sorted_matched, start=1):
        slot_id = f"broll_{int(slot.cue_index):03d}_{position:02d}"
        slot_by_cue.setdefault(int(slot.cue_index), slot_id)
        brolls.append(
            {
                "slot_id": slot_id,
                "source": "vault_id",
                "vault_asset_id": int(slot.asset_id),
                "required_tags": _unique_strings(slot.tags),
                "query": str(slot.query),
                "motion": "zoom_in",
                "pip_narrator": False,
                "pip_corner": "bottom_right",
                "reason": "matched_plan",
                "start_sec": _seconds(slot.start_sec),
                "end_sec": _seconds(slot.end_sec),
                "asset_id": int(slot.asset_id),
                "file_path": str(slot.file_path),
                "duration_sec": _seconds(slot.duration_sec),
                "has_alpha": bool(slot.has_alpha),
                "tags": _unique_strings(slot.tags),
                "score": round(float(slot.score), 6),
                "base_similarity": round(float(slot.base_similarity), 6),
                "cue_index": int(slot.cue_index),
            }
        )
    sfx: list[dict[str, Any]] = []
    sorted_sfx = sorted(
        plan.sfx_suggestions,
        key=lambda item: (
            float(item.start_sec),
            int(item.cue_index),
            int(item.asset_id),
        ),
    )
    for position, suggestion in enumerate(sorted_sfx, start=1):
        sfx.append(
            {
                "slot_id": f"sfx_{int(suggestion.cue_index):03d}_{position:02d}",
                "at_sec": _seconds(suggestion.start_sec),
                "vault_asset_id": int(suggestion.asset_id),
                "required_tags": _unique_strings(suggestion.tags),
                "linked_slot_id": slot_by_cue.get(int(suggestion.cue_index), ""),
                "gain_db": -18.0,
                "reason": str(suggestion.trigger_reason),
                "asset_id": int(suggestion.asset_id),
                "file_path": str(suggestion.file_path),
                "duration_sec": _seconds(suggestion.duration_sec),
                "trigger_reason": str(suggestion.trigger_reason),
                "gain_jitter_db": round(float(suggestion.gain_jitter_db), 6),
                "cooldown_relaxed": bool(suggestion.cooldown_relaxed),
                "score": round(float(suggestion.score), 6),
                "tags": _unique_strings(suggestion.tags),
                "cue_index": int(suggestion.cue_index),
            }
        )
    music: list[dict[str, Any]] = []
    sorted_music = sorted(
        plan.music_tracks,
        key=lambda item: (float(item.start_sec), int(item.asset_id)),
    )
    for position, track in enumerate(sorted_music, start=1):
        music.append(
            {
                "slot_id": f"music_{position:02d}",
                "start_sec": _seconds(track.start_sec),
                "end_sec": _seconds(track.end_sec),
                "vault_asset_id": int(track.asset_id),
                "required_tags": _unique_strings(track.tags),
                "base_gain_db": -18.0,
                "duck_gain_db": -28.0,
                "loop": True,
                "asset_id": int(track.asset_id),
                "file_path": str(track.file_path),
                "title": str(track.title),
                "duration_sec": _seconds(track.duration_sec),
                "bpm": track.bpm,
                "score": round(float(track.score), 6),
                "gain_jitter_db": round(float(track.gain_jitter_db), 6),
                "cooldown_relaxed": bool(track.cooldown_relaxed),
                "tags": _unique_strings(track.tags),
            }
        )
    gaps = [
        {
            "cue_index": int(gap.cue_index),
            "start_sec": _seconds(gap.start_sec),
            "end_sec": _seconds(gap.end_sec),
            "query": str(gap.query),
            "reason": str(gap.reason),
            "best_similarity": (
                round(float(gap.best_similarity), 6)
                if gap.best_similarity is not None
                else None
            ),
        }
        for gap in sorted(
            plan.gaps,
            key=lambda item: (
                float(item.start_sec),
                int(item.cue_index),
                str(item.reason),
            ),
        )
    ]
    return {
        "brolls": brolls,
        "sfx": sfx,
        "music": music,
        "gaps": gaps,
        "summary": {
            "total_cues": int(plan.total_cues),
            "matched_count": len(brolls),
            "gap_count": len(gaps),
            "coverage_ratio": round(float(plan.coverage_ratio), 6),
            "broll_count": len(brolls),
            "sfx_count": len(sfx),
            "music_count": len(music),
        },
    }


def build_match_plan_draft(
    plan: MatchPlan | ScriptSuggestionReport | Mapping[str, Any],
    *,
    project_name: str = "broll_plan",
    aspect_preset: str = "landscape_16_9",
    fps: int = 30,
) -> dict[str, Any]:
    """Monta o rascunho JSON determinístico (sem escrever em disco)."""
    clean_project = str(project_name or "").strip()
    if not clean_project:
        raise ValueError("project_name não pode ser vazio")
    if str(aspect_preset) not in _ALLOWED_ASPECTS:
        raise ValueError(
            f"aspect_preset inválido: {aspect_preset!r}; "
            f"esperado um de {_ALLOWED_ASPECTS}"
        )
    if int(fps) not in _ALLOWED_FPS:
        raise ValueError(f"fps inválido: {fps}; esperado um de {_ALLOWED_FPS}")
    source_kind, normalized = _coerce_plan(plan)
    body = (
        _draft_from_match_plan(normalized)
        if isinstance(normalized, MatchPlan)
        else _draft_from_script_report(normalized)
    )
    end_times: list[float] = []
    for entry in body["brolls"]:
        end_times.append(float(entry["end_sec"]))
    for gap in body["gaps"]:
        end_times.append(float(gap["end_sec"]))
    for entry in body["sfx"]:
        end_times.append(
            float(entry["at_sec"]) + float(entry["duration_sec"])
        )
    for entry in body["music"]:
        end_times.append(float(entry["end_sec"]))
    edited_duration_sec = max(end_times, default=0.0)
    draft = {
        "schema_version": 1,
        "kind": _DRAFT_KIND,
        "source_kind": source_kind,
        "project_name": clean_project,
        "aspect_preset": str(aspect_preset),
        "fps": int(fps),
        "edited_duration_sec": _seconds(edited_duration_sec),
        "summary": body["summary"],
        "brolls": body["brolls"],
        "sfx": body["sfx"],
        "music": body["music"],
        "gaps": body["gaps"],
    }
    json.dumps(draft, ensure_ascii=False, allow_nan=False)
    return draft


def export_match_plan_json(
    plan: MatchPlan | ScriptSuggestionReport | Mapping[str, Any],
    output_path: Path | str | None = None,
    project_name: str | None = None,
    aspect_preset: str | None = None,
    *,
    fps: int = 30,
) -> Path | dict[str, Any]:
    """Exporta o rascunho JSON Kdenlive/edit_plan de forma atômica.

    Sem ``output_path`` retorna o dicionário; com caminho grava o arquivo e
    retorna o ``Path`` de destino.
    """
    resolved_project = "broll_plan" if project_name is None else project_name
    resolved_aspect = (
        "landscape_16_9" if aspect_preset is None else aspect_preset
    )
    # Compatibilidade posicional: export_match_plan_json(plan, project_name,
    # aspect_preset) sem caminho de saída.
    if (
        output_path is not None
        and aspect_preset is None
        and project_name is not None
        and str(project_name) in _ALLOWED_ASPECTS
        and not str(output_path).lower().endswith(".json")
    ):
        resolved_project = str(output_path)
        resolved_aspect = str(project_name)
        output_path = None
    draft = build_match_plan_draft(
        plan,
        project_name=str(resolved_project),
        aspect_preset=str(resolved_aspect),
        fps=fps,
    )
    if output_path is None:
        return draft
    destination = Path(output_path)
    write_text_atomic(
        destination,
        json.dumps(draft, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
    )
    return destination


__all__ = [
    "build_match_plan_draft",
    "export_match_plan_json",
]
