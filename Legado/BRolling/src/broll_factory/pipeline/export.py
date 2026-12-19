"""Exportação determinística de MatchPlan para FCPXML 1.9."""

from __future__ import annotations

from pathlib import Path
from typing import NamedTuple
from xml.etree.ElementTree import Element, SubElement, tostring

from broll_factory.pipeline.matcher import (
    GapSlot,
    MatchedSlot,
    MatchPlan,
    MusicTrackPlan,
    SfxSuggestion,
)

_ALLOWED_FPS = (24, 25, 30, 50, 60)


class _SpineEntry(NamedTuple):
    element: Element
    start_frames: int
    end_frames: int


def to_fcpxml_time(seconds: float, fps: int = 30) -> str:
    """Converte segundos em fração racional alinhada ao frame (`n/fps s`)."""
    if int(fps) <= 0:
        raise ValueError("fps deve ser > 0")
    if float(seconds) < 0:
        raise ValueError("seconds não pode ser negativo")
    frames = int(round(float(seconds) * int(fps)))
    if frames == 0:
        return "0s"
    return f"{frames}/{int(fps)}s"


def _frames_to_time(frames: int, fps: int) -> str:
    if int(frames) <= 0:
        return "0s"
    return f"{int(frames)}/{int(fps)}s"


def path_to_file_uri(path: Path) -> str:
    """URI ``file:///`` válida (Windows inclusive) via ``Path.as_uri``."""
    return Path(path).resolve().as_uri()


def _build_resources(
    root: Element,
    sorted_matched: list[MatchedSlot],
    sorted_suggestions: list[SfxSuggestion],
    sorted_music_tracks: list[MusicTrackPlan],
    fps_value: int,
    width: int,
    height: int,
) -> dict[tuple[bool, str], str]:
    """Cria ``<resources>`` com format + assets (com `<media-rep>`), deduplicados."""
    resources = SubElement(root, "resources")
    SubElement(
        resources,
        "format",
        {
            "id": "r1",
            "frameDuration": f"1/{fps_value}s",
            "width": str(int(width)),
            "height": str(int(height)),
        },
    )
    asset_refs: dict[tuple[bool, str], str] = {}
    next_ref = 2

    def ref_for(file_path: str, *, is_sfx: bool, duration_sec: float) -> str:
        nonlocal next_ref
        key = (is_sfx, file_path)
        existing = asset_refs.get(key)
        if existing is not None:
            return existing
        ref = f"r{next_ref}"
        next_ref += 1
        asset_refs[key] = ref
        attrs = {
            "id": ref,
            "name": Path(file_path).name,
            "start": "0s",
            "duration": to_fcpxml_time(float(duration_sec), fps_value),
        }
        if is_sfx:
            attrs.update(
                {
                    "hasVideo": "0",
                    "hasAudio": "1",
                    "audioSources": "1",
                    "audioChannels": "2",
                    "audioRate": "48000",
                }
            )
        else:
            attrs.update({"hasVideo": "1", "hasAudio": "0", "format": "r1"})
        asset_el = SubElement(resources, "asset", attrs)
        SubElement(
            asset_el,
            "media-rep",
            {"kind": "original-media", "src": path_to_file_uri(Path(file_path))},
        )
        return ref

    for resource_slot in sorted_matched:
        ref_for(
            resource_slot.file_path,
            is_sfx=False,
            duration_sec=float(resource_slot.duration_sec),
        )
    for suggestion in sorted_suggestions:
        ref_for(
            suggestion.file_path,
            is_sfx=True,
            duration_sec=float(suggestion.duration_sec),
        )
    for track in sorted_music_tracks:
        ref_for(
            track.file_path,
            is_sfx=True,
            duration_sec=float(track.duration_sec),
        )
    return asset_refs


def _build_spine(
    spine: Element,
    plan: MatchPlan,
    sorted_matched: list[MatchedSlot],
    sorted_suggestions: list[SfxSuggestion],
    asset_refs: dict[tuple[bool, str], str],
    fps_value: int,
) -> list[_SpineEntry]:
    """Monta a sequência principal do spine e retorna as entradas cronológicas."""
    suggestions_by_cue: dict[int, list[SfxSuggestion]] = {}
    for suggestion in sorted_suggestions:
        suggestions_by_cue.setdefault(int(suggestion.cue_index), []).append(suggestion)

    entries: list[_SpineEntry] = []

    def add_gap(
        start_frames: int,
        duration_frames: int,
        *,
        name: str = "Gap",
        marker_value: str | None = None,
    ) -> _SpineEntry:
        gap_el = SubElement(
            spine,
            "gap",
            {
                "offset": _frames_to_time(start_frames, fps_value),
                "duration": _frames_to_time(duration_frames, fps_value),
                "name": name,
                "start": "0s",
            },
        )
        if marker_value is not None:
            SubElement(
                gap_el,
                "marker",
                {
                    "start": "0s",
                    "duration": f"1/{fps_value}s",
                    "value": marker_value,
                },
            )
        entry = _SpineEntry(
            element=gap_el,
            start_frames=int(start_frames),
            end_frames=int(start_frames) + int(duration_frames),
        )
        entries.append(entry)
        return entry

    def add_sfx_children(clip_el: Element, slot: MatchedSlot) -> None:
        for suggestion in suggestions_by_cue.get(int(slot.cue_index), []):
            relative = max(0.0, float(suggestion.start_sec) - float(slot.start_sec))
            duration_frames = max(
                1, int(round(float(suggestion.duration_sec) * fps_value))
            )
            SubElement(
                clip_el,
                "asset-clip",
                {
                    "ref": asset_refs[(True, suggestion.file_path)],
                    "lane": "-1",
                    "offset": to_fcpxml_time(relative, fps_value),
                    "name": Path(suggestion.file_path).name,
                    "duration": _frames_to_time(duration_frames, fps_value),
                    "start": "0s",
                    "role": "effects",
                },
            )

    events: list[tuple[float, int, MatchedSlot | None, GapSlot | None]] = []
    for build_slot in sorted_matched:
        events.append((float(build_slot.start_sec), 0, build_slot, None))
    for build_gap in plan.gaps:
        events.append((float(build_gap.start_sec), 1, None, build_gap))
    events.sort(key=lambda item: (item[0], item[1]))

    cursor_frames = 0
    for _start_value, _order, slot, gap in events:
        if slot is not None:
            start_frames = max(
                cursor_frames, int(round(float(slot.start_sec) * fps_value))
            )
            if start_frames > cursor_frames:
                add_gap(cursor_frames, start_frames - cursor_frames)
                cursor_frames = start_frames
            slot_duration_frames = max(
                1, int(round((float(slot.end_sec) - float(slot.start_sec)) * fps_value))
            )
            asset_frames = int(round(float(slot.duration_sec) * fps_value))
            clip_frames = (
                min(slot_duration_frames, asset_frames)
                if asset_frames > 0
                else slot_duration_frames
            )
            if clip_frames <= 0:
                clip_frames = slot_duration_frames
            clip_el = SubElement(
                spine,
                "asset-clip",
                {
                    "ref": asset_refs[(False, slot.file_path)],
                    "offset": _frames_to_time(start_frames, fps_value),
                    "name": Path(slot.file_path).name,
                    "duration": _frames_to_time(clip_frames, fps_value),
                    "start": "0s",
                },
            )
            entries.append(
                _SpineEntry(
                    element=clip_el,
                    start_frames=int(start_frames),
                    end_frames=int(start_frames) + int(clip_frames),
                )
            )
            add_sfx_children(clip_el, slot)
            cursor_frames = start_frames + clip_frames
            remainder = slot_duration_frames - clip_frames
            if remainder > 0:
                add_gap(cursor_frames, remainder)
                cursor_frames += remainder
        else:
            gap_slot = gap
            assert gap_slot is not None
            start_frames = max(
                cursor_frames, int(round(float(gap_slot.start_sec) * fps_value))
            )
            if start_frames > cursor_frames:
                add_gap(cursor_frames, start_frames - cursor_frames)
                cursor_frames = start_frames
            gap_duration = max(
                1,
                int(
                    round(
                        (float(gap_slot.end_sec) - float(gap_slot.start_sec))
                        * fps_value
                    )
                ),
            )
            add_gap(
                cursor_frames,
                gap_duration,
                name=f"GAP: {gap_slot.query}",
                marker_value=f"GAP: {gap_slot.query}",
            )
            cursor_frames += gap_duration
    return entries


def _find_spine_entry(
    entries: list[_SpineEntry], start_frames: int
) -> _SpineEntry | None:
    for entry in entries:
        if entry.start_frames <= start_frames < entry.end_frames:
            return entry
    return entries[-1] if entries else None


def _attach_orphan_sfx(
    entries: list[_SpineEntry],
    orphan_suggestions: list[SfxSuggestion],
    asset_refs: dict[tuple[bool, str], str],
    fps_value: int,
) -> None:
    """Anexa SFX órfãos à entrada do spine que contém seu início exato."""
    if not entries:
        return
    for suggestion in orphan_suggestions:
        sfx_start_frames = int(round(float(suggestion.start_sec) * fps_value))
        target = _find_spine_entry(entries, sfx_start_frames)
        assert target is not None
        duration_frames = max(
            1, int(round(float(suggestion.duration_sec) * fps_value))
        )
        offset_frames = max(0, sfx_start_frames - target.start_frames)
        SubElement(
            target.element,
            "asset-clip",
            {
                "ref": asset_refs[(True, suggestion.file_path)],
                "lane": "-1",
                "offset": _frames_to_time(offset_frames, fps_value),
                "name": Path(suggestion.file_path).name,
                "duration": _frames_to_time(duration_frames, fps_value),
                "start": "0s",
                "role": "effects",
            },
        )


def _attach_music_tracks(
    entries: list[_SpineEntry],
    music_tracks: list[MusicTrackPlan],
    asset_refs: dict[tuple[bool, str], str],
    fps_value: int,
) -> None:
    """Anexa segmentos de música (lane -2) à entrada do spine que os contém."""
    if not entries:
        return
    for track in music_tracks:
        start_frames = int(round(float(track.start_sec) * fps_value))
        target = _find_spine_entry(entries, start_frames)
        assert target is not None
        duration_frames = max(
            1, int(round(float(track.duration_sec) * fps_value))
        )
        offset_frames = max(0, start_frames - target.start_frames)
        SubElement(
            target.element,
            "asset-clip",
            {
                "ref": asset_refs[(True, track.file_path)],
                "lane": "-2",
                "offset": _frames_to_time(offset_frames, fps_value),
                "name": Path(track.file_path).name,
                "duration": _frames_to_time(duration_frames, fps_value),
                "start": "0s",
                "role": "music",
            },
        )


def export_match_plan_fcpxml(
    plan: MatchPlan,
    output_path: Path,
    project_name: str = "broll_plan",
    fps: int = 30,
    width: int = 1920,
    height: int = 1080,
) -> Path:
    """Escreve o plano como projeto FCPXML 1.9 (B-rolls + lane de SFX)."""
    if not str(project_name).strip():
        raise ValueError("project_name não pode ser vazio")
    if int(fps) not in _ALLOWED_FPS:
        raise ValueError(f"fps inválido: {fps}; esperado um de {_ALLOWED_FPS}")
    if int(width) <= 0 or int(height) <= 0:
        raise ValueError("width e height devem ser > 0")
    if int(plan.total_cues) <= 0:
        raise ValueError("plan.total_cues deve ser > 0 para exportar")

    fps_value = int(fps)
    destination = Path(output_path)
    destination.parent.mkdir(parents=True, exist_ok=True)

    sorted_matched = sorted(plan.matched, key=lambda slot: float(slot.start_sec))
    sorted_suggestions = sorted(
        plan.sfx_suggestions, key=lambda item: float(item.start_sec)
    )
    sorted_music_tracks = sorted(
        plan.music_tracks, key=lambda item: float(item.start_sec)
    )

    root = Element("fcpxml", {"version": "1.9"})
    asset_refs = _build_resources(
        root,
        sorted_matched,
        sorted_suggestions,
        sorted_music_tracks,
        fps_value,
        int(width),
        int(height),
    )

    total_frames = 0
    for slot in sorted_matched:
        total_frames = max(
            total_frames, int(round(float(slot.end_sec) * fps_value))
        )
    for gap in plan.gaps:
        total_frames = max(
            total_frames, int(round(float(gap.end_sec) * fps_value))
        )
    for suggestion in sorted_suggestions:
        end_frames = int(
            round(
                (float(suggestion.start_sec) + float(suggestion.duration_sec))
                * fps_value
            )
        )
        total_frames = max(total_frames, end_frames)
    if total_frames <= 0:
        total_frames = fps_value

    library = SubElement(root, "library")
    event_el = SubElement(library, "event", {"name": str(project_name).strip()})
    project_el = SubElement(event_el, "project", {"name": str(project_name).strip()})
    sequence_el = SubElement(
        project_el,
        "sequence",
        {"format": "r1", "duration": _frames_to_time(total_frames, fps_value)},
    )
    spine = SubElement(sequence_el, "spine")
    entries = _build_spine(
        spine, plan, sorted_matched, sorted_suggestions, asset_refs, fps_value
    )

    known_cue_indexes = {int(slot.cue_index) for slot in sorted_matched}
    orphan_suggestions = [
        suggestion
        for suggestion in sorted_suggestions
        if int(suggestion.cue_index) not in known_cue_indexes
    ]
    _attach_orphan_sfx(entries, orphan_suggestions, asset_refs, fps_value)
    _attach_music_tracks(entries, sorted_music_tracks, asset_refs, fps_value)

    body = tostring(root, encoding="utf-8")
    header = b'<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE fcpxml>\n'
    destination.write_bytes(header + body)
    return destination


__all__ = [
    "export_match_plan_fcpxml",
    "path_to_file_uri",
    "to_fcpxml_time",
]
