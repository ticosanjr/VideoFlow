"""Final-project validation and attribution (CREDITS) generation.

Offline, read-only checks over a compiled ``.kdenlive`` plus its
JobState/manifests: structure (via ``validate_kdenlive_file``), zero
user filters carrying ``internal_added="237"``, every referenced file
present on disk, zero stray ``.mp4`` (mode ``2b``), the A1 loudness
summary from the audio manifest, and complete creator/license
attributions collected from the stage manifests.
"""

from __future__ import annotations

import json
import math
import os
import re
import xml.etree.ElementTree as ET
from collections.abc import Sequence
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

from .contracts import safe_area_for, write_json_atomic
from .ffmpeg import probe_webm_has_alpha
from .kdenlive import load_kdenlive_asset_metadata, validate_kdenlive_file
from .scene_map import load_scene_map
from .workspace import resolve_project_root, uses_dados_layout, write_text_atomic

USER_FILTER_SERVICES = {
    "brightness",
    "crop",
    "fadein",
    "fadeout",
    "frei0r.c0rners",
    "qtblend",
    "volume",
}

_MEDIA_EXTENSIONS = {
    ".ass",
    ".flac",
    ".jpeg",
    ".jpg",
    ".m4a",
    ".mkv",
    ".mov",
    ".mp3",
    ".mp4",
    ".ogg",
    ".png",
    ".srt",
    ".wav",
    ".webm",
    ".webp",
}


def _resolve(raw: str, bases: list[Path]) -> Path:
    path = Path(raw).expanduser()
    if path.is_absolute():
        return path
    candidates = [Path(base) / path for base in bases]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return candidates[0] if candidates else path


def _property_text(parent: ET.Element, name: str) -> str:
    prop = parent.find(f"property[@name='{name}']")
    return prop.text if prop is not None and prop.text is not None else ""


def _count_bad_user_filters(root: ET.Element | None) -> int:
    if root is None:
        return -1
    count = 0
    for element in root.iter("filter"):
        service = _property_text(element, "mlt_service")
        if service not in USER_FILTER_SERVICES:
            continue
        # Disabled auto-generated filters (e.g. the default volume
        # placeholder on every audio chain) legitimately carry
        # internal_added in native Kdenlive XML; only enabled,
        # user-editable filters must not.
        if _property_text(element, "disable") == "1":
            continue
        if _property_text(element, "internal_added") == "237":
            count += 1
    return count


def _looks_like_file(raw: str) -> bool:
    if not raw:
        return False
    if raw.startswith("file://"):
        return True
    suffix = Path(raw).suffix.lower()
    return suffix in _MEDIA_EXTENSIONS or "/" in raw or "\\" in raw


def _resource_local_path(raw: str, base_dir: Path) -> Path | None:
    if raw.startswith("file://"):
        parsed = urlparse(raw)
        local = unquote(parsed.path)
        if parsed.netloc and parsed.netloc not in {"", "localhost"}:
            local = f"//{parsed.netloc}{local}"
        return Path(local)
    path = Path(raw).expanduser()
    return path if path.is_absolute() else base_dir / path


def _xml_referenced_paths(
    root: ET.Element | None,
    kdenlive_dir: Path,
    subtitle_file: str,
) -> list[Path]:
    seen: dict[str, Path] = {}
    if root is not None:
        for element in root.iter("property"):
            if element.get("name") != "resource":
                continue
            raw = (element.text or "").strip()
            if not _looks_like_file(raw):
                continue
            local = _resource_local_path(raw, kdenlive_dir)
            if local is not None:
                seen.setdefault(str(local), local)
    if subtitle_file:
        local = _resource_local_path(subtitle_file.strip(), kdenlive_dir)
        if local is not None:
            seen.setdefault(str(local), local)
    return list(seen.values())


def _load_json_object(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(payload, dict):
        raise ValueError(f"expected JSON object: {path}")
    return payload


def _float_or_none(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _bool_or_none(value: Any) -> bool | None:
    return value if isinstance(value, bool) else None


def _manifest_asset_paths(
    stage: str,
    manifest: dict[str, Any],
    manifest_dir: Path,
    bases: list[Path],
) -> list[tuple[str, list[Path]]]:
    references: list[tuple[str, list[Path]]] = []
    assets = manifest.get("assets")
    if isinstance(assets, list):
        for asset in assets:
            if not isinstance(asset, dict):
                continue
            raw = asset.get("path")
            if not isinstance(raw, str) or not raw:
                continue
            references.append((raw, [_resolve(raw, [manifest_dir, *bases])]))
    if stage == "audio":
        meta = manifest.get("meta")
        if isinstance(meta, dict):
            raw_wav = meta.get("dialogue_wav_path")
            if isinstance(raw_wav, str) and raw_wav:
                references.append((raw_wav, [_resolve(raw_wav, [manifest_dir, *bases])]))
    return references


def _audio_summary(
    manifests: list[tuple[str, Path, dict[str, Any]]],
) -> tuple[str, dict[str, Any]]:
    empty: dict[str, Any] = {
        "measured_lufs": None,
        "effective_lufs": None,
        "true_peak_dbtp": None,
        "target_reached": None,
        "dialogue_mode_used": None,
    }
    for stage, _path, manifest in manifests:
        if stage != "audio":
            continue
        meta = manifest.get("meta")
        merged: dict[str, Any] = dict(manifest)
        if isinstance(meta, dict):
            merged.update(meta)
        raw_mode = merged.get("dialogue_mode_used")
        if raw_mode is None:
            raw_mode = merged.get("dialogue_mode")
        dialogue_mode = str(raw_mode) if isinstance(raw_mode, str) and raw_mode else None
        return "present", {
            "measured_lufs": _float_or_none(merged.get("measured_lufs")),
            "effective_lufs": _float_or_none(merged.get("effective_lufs")),
            "true_peak_dbtp": _float_or_none(merged.get("true_peak_dbtp")),
            "target_reached": _bool_or_none(merged.get("target_reached")),
            "dialogue_mode_used": dialogue_mode,
        }
    return "not_applicable", empty


def _license_requires_attribution(label: str) -> bool:
    normalized = " ".join(str(label or "").upper().split()).replace(" ", "-")
    return normalized.startswith("CC-BY") or normalized.startswith("BY-") or normalized == "BY"


def _load_catalogs(
    bases: list[Path],
) -> dict[str, dict[str, Any]]:
    """Index broll/audio catalogs by resolved path and by basename."""
    catalogs: dict[str, dict[str, Any]] = {}
    seen_dirs: set[str] = set()
    for base in bases:
        catalog_dirs = [
            Path(base),
            Path(base) / "_dados" / "manifests",
            Path(base) / "_dados" / "assets" / "broll",
            Path(base) / "_dados" / "assets" / "audio",
        ]
        for catalog_dir in catalog_dirs:
            dir_key = str(Path(catalog_dir).expanduser())
            if dir_key in seen_dirs:
                continue
            seen_dirs.add(dir_key)
            for name in ("broll_catalog.json", "audio_catalog.json"):
                path = catalog_dir / name
                if not path.is_file():
                    continue
                try:
                    payload = _load_json_object(path.resolve())
                except (OSError, ValueError, json.JSONDecodeError):
                    continue
                for key, entry in payload.items():
                    if not isinstance(entry, dict):
                        continue
                    candidate_id = str(
                        entry.get("candidate_id") or key or ""
                    ).strip()
                    if candidate_id:
                        catalogs.setdefault(
                            f"id:{candidate_id}",
                            entry,
                        )
                    local = str(entry.get("local_path") or "")
                    if not local:
                        continue
                    resolved = os.path.normcase(str(_resolve(local, [Path(base)]).resolve()))
                    catalogs.setdefault(resolved, entry)
                    catalogs.setdefault(
                        f"name:{os.path.normcase(Path(local).name)}",
                        entry,
                    )
    return catalogs


def _catalog_lookup(
    entry_path: str,
    catalogs: dict[str, dict[str, Any]],
    bases: list[Path],
) -> dict[str, Any] | None:
    if not entry_path or not catalogs:
        return None
    resolved = os.path.normcase(str(_resolve(entry_path, bases).resolve()))
    hit = catalogs.get(resolved)
    if hit is not None:
        return hit
    return catalogs.get(f"name:{os.path.normcase(Path(entry_path).name)}")


def _collect_attributions(
    manifests: list[tuple[str, Path, dict[str, Any]]],
    catalogs: dict[str, dict[str, Any]] | None = None,
    catalog_bases: list[Path] | None = None,
) -> tuple[list[dict[str, Any]], list[str]]:
    attributions: list[dict[str, Any]] = []
    incomplete: list[str] = []
    for stage, manifest_path, manifest in manifests:
        assets = manifest.get("assets")
        if not isinstance(assets, list):
            continue
        for asset in assets:
            if not isinstance(asset, dict):
                continue
            meta = asset.get("meta")
            meta_map = meta if isinstance(meta, dict) else {}
            entry: dict[str, Any] = {
                "asset_id": str(asset.get("asset_id") or ""),
                "kind": str(asset.get("kind") or ""),
                "stage": stage,
                "path": str(asset.get("path") or ""),
                "title": str(
                    asset.get("title")
                    or meta_map.get("title")
                    or ""
                ),
                "creator": str(asset.get("creator") or ""),
                "license": str(asset.get("license") or ""),
                "license_version": str(asset.get("license_version") or ""),
                "provider": str(asset.get("provider") or ""),
                "source_url": str(asset.get("source_url") or ""),
            }
            explicit_required: bool | None = None
            if isinstance(asset.get("attribution_required"), bool):
                explicit_required = bool(asset["attribution_required"])
            elif isinstance(meta_map.get("attribution_required"), bool):
                explicit_required = bool(meta_map["attribution_required"])
            catalog_entry: dict[str, Any] | None = None
            if catalogs:
                catalog_entry = _catalog_lookup(
                    entry["path"],
                    catalogs,
                    catalog_bases or [manifest_path.parent],
                )
                if catalog_entry is None:
                    candidate_id = str(
                        meta_map.get("candidate_id")
                        or asset.get("candidate_id")
                        or ""
                    ).strip()
                    if candidate_id:
                        catalog_entry = catalogs.get(
                            f"id:{candidate_id}"
                        )
            if isinstance(catalog_entry, dict):
                entry["title"] = entry["title"] or str(
                    catalog_entry.get("title") or ""
                )
                entry["creator"] = entry["creator"] or str(
                    catalog_entry.get("creator") or ""
                )
                if entry["license"] in {"", "unknown"}:
                    entry["license"] = str(
                        catalog_entry.get("license") or entry["license"]
                    )
                entry["license_version"] = entry["license_version"] or str(
                    catalog_entry.get("license_version") or ""
                )
                entry["provider"] = entry["provider"] or str(
                    catalog_entry.get("provider") or ""
                )
                entry["source_url"] = entry["source_url"] or str(
                    catalog_entry.get("source_url") or ""
                )
                if explicit_required is None and isinstance(
                    catalog_entry.get("attribution_required"),
                    bool,
                ):
                    explicit_required = bool(
                        catalog_entry["attribution_required"]
                    )
            if not entry["title"] and entry["path"]:
                entry["title"] = Path(entry["path"]).stem
            license_requires = _license_requires_attribution(
                entry["license"]
            )
            entry["attribution_required"] = bool(
                license_requires
                if explicit_required is None
                else explicit_required
            )
            attributions.append(entry)
            generated_exempt = (
                stage in {"captions", "motion"}
                and entry["license"].strip().casefold() == "generated"
            ) or (
                entry["kind"].strip().casefold()
                in {"captions", "subtitle", "subtitles"}
                or entry["asset_id"] == "captions_ass"
                or entry["provider"].strip().casefold()
                in {"generated", "vf-captions", "vf-motion"}
                or entry["license"].strip().casefold()
                in {"generated", "local_curated"}
            )
            provider_exempt = entry["provider"].strip().casefold() in {
                "local",
                "generated",
                "vf-captions",
                "vf-motion",
            }
            unknown_license = entry["license"].strip().casefold() in {
                "",
                "unknown",
            }
            explicit_missing = bool(
                explicit_required is True
                and (
                    not entry["title"]
                    or not entry["creator"]
                    or unknown_license
                    or not entry["source_url"]
                )
            )
            if (
                explicit_missing
                or (not generated_exempt and not provider_exempt and unknown_license)
                or (
                    license_requires
                    and not entry["creator"]
                    and not provider_exempt
                    and not generated_exempt
                )
            ):
                incomplete.append(entry["asset_id"] or entry["path"])
    return attributions, incomplete


def _md_cell(value: Any) -> str:
    text = (
        str(value or "")
        .replace("\r", " ")
        .replace("\n", " ")
        .replace("|", "/")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .strip()
    )
    return text or "—"


def _credits_markdown(
    attributions: list[dict[str, str]],
    kdenlive_name: str,
) -> str:
    lines = [
        f"# Créditos — {kdenlive_name}",
        "",
        "Gerado por `vf-core validate-project` a partir dos manifestos",
        "do job (creator/license/license_version/source_url por asset).",
        "",
    ]
    if not attributions:
        lines.append("_Nenhum asset registrado nos manifestos._")
        lines.append("")
        return "\n".join(lines)
    lines.extend(
        [
            "| Arquivo | Título | Asset | Criador | Licença | Versão | Provedor | Fonte |",
            "|---|---|---|---|---|---|---|---|",
        ]
    )
    seen_credits: set[tuple[str, ...]] = set()
    for entry in attributions:
        resolved_key = str(Path(entry["path"]).expanduser().resolve()) if entry["path"] else ""
        title_value = str(entry.get("title") or "")
        credit_key = (
            resolved_key,
            str(entry["license"]),
            str(entry["creator"]),
            title_value,
            str(entry["asset_id"]) if entry.get("attribution_required") is True else "",
        )
        if credit_key in seen_credits:
            continue
        seen_credits.add(credit_key)
        filename = Path(entry["path"]).name or entry["path"]
        source = str(entry["source_url"] or "")
        safe_source_text = _md_cell(source)
        safe_source_href = (
            source.replace(" ", "%20")
            .replace(")", "%29")
            .replace("<", "%3C")
            .replace(">", "%3E")
        )
        source_cell = (
            f"[{safe_source_text}]({safe_source_href})"
            if source
            else "—"
        )
        lines.append(
            "| "
            + " | ".join(
                [
                    f"`{_md_cell(filename)}`",
                    _md_cell(title_value),
                    _md_cell(entry["asset_id"]),
                    _md_cell(entry["creator"]),
                    _md_cell(entry["license"]),
                    _md_cell(entry["license_version"]),
                    _md_cell(entry["provider"]),
                    source_cell,
                ]
            )
            + " |"
        )
    lines.append("")
    return "\n".join(lines)


def _xml_filter_property(element: ET.Element, name: str) -> str:
    for prop in element.findall("property"):
        if prop.get("name") == name:
            return prop.text or ""
    return ""


def _rect_values(rect_text: str) -> tuple[float, float, float, float] | None:
    first = rect_text.split(";")[0]
    values = first.split("=", 1)[-1].split()
    if len(values) < 4:
        return None
    try:
        return (
            float(values[0]),
            float(values[1]),
            float(values[2]),
            float(values[3]),
        )
    except ValueError:
        return None


def _v1_entries(root: ET.Element) -> list[ET.Element]:
    """Entries of the first (V1) video tractor, as before."""
    playlists_by_id = {playlist.get("id"): playlist for playlist in root.findall("playlist")}
    v1_playlists: list[ET.Element] = []
    for tractor in root.findall("tractor"):
        track_elems = tractor.findall("track")
        if not track_elems:
            continue
        if any(track.get("hide") == "video" for track in track_elems):
            continue
        v1_playlists = [
            playlists_by_id[track.get("producer")]
            for track in track_elems
            if track.get("producer") in playlists_by_id
        ]
        break
    entries: list[ET.Element] = []
    if v1_playlists:
        for playlist in v1_playlists:
            entries.extend(playlist.findall("entry"))
    else:
        entries = root.findall(".//playlist/entry")
    return entries


def _producer_resources(root: ET.Element) -> dict[str, str]:
    resources: dict[str, str] = {}
    for tag in ("chain", "producer"):
        for element in root.findall(f".//{tag}"):
            element_id = element.get("id") or ""
            if not element_id or element_id in resources:
                continue
            for prop in element.findall("property"):
                if prop.get("name") == "resource" and prop.text:
                    resources[element_id] = prop.text.strip()
                    break
    return resources


def _profile_fps(root: ET.Element | None) -> float:
    if root is None:
        return 30.0
    profile = root.find("profile")
    if profile is None:
        return 30.0
    try:
        fps_num = float(profile.get("frame_rate_num") or 30.0)
        fps_den = float(profile.get("frame_rate_den") or 1.0)
    except (TypeError, ValueError):
        return 30.0
    if not math.isfinite(fps_num) or not math.isfinite(fps_den):
        return 30.0
    if fps_num <= 0.0 or fps_den <= 0.0:
        return 30.0
    return fps_num / fps_den


def _parse_mlt_timecode_frames(raw: str, fps: float) -> int | None:
    text = str(raw or "").strip()
    if not text:
        return None
    sign = 1
    if text[0] in "+-":
        sign = -1 if text[0] == "-" else 1
        text = text[1:].strip()
    parts = text.replace(",", ".").split(":")
    try:
        if len(parts) == 3:
            hours = int(parts[0])
            minutes = int(parts[1])
            seconds = float(parts[2])
        elif len(parts) == 2:
            hours = 0
            minutes = int(parts[0])
            seconds = float(parts[1])
        else:
            return None
    except (TypeError, ValueError):
        return None
    if (
        hours < 0
        or minutes < 0
        or not math.isfinite(seconds)
        or seconds < 0.0
    ):
        return None
    total = hours * 3600.0 + minutes * 60.0 + seconds
    return int(round(sign * total * fps))


def _producer_length_frames(
    element: ET.Element,
    fps: float,
) -> int | None:
    length_raw = ""
    duration_raw = ""
    for prop in element.findall("property"):
        name = str(prop.get("name") or "")
        if name == "length":
            length_raw = str(prop.text or "").strip()
        elif name == "kdenlive:duration":
            duration_raw = str(prop.text or "").strip()
    if length_raw:
        if length_raw.lstrip("+-").isdigit():
            value = int(length_raw)
            return value if value > 0 else None
        parsed = _parse_mlt_timecode_frames(length_raw, fps)
        return parsed if parsed is not None and parsed > 0 else None
    if duration_raw:
        parsed = _parse_mlt_timecode_frames(duration_raw, fps)
        if parsed is not None and parsed > 0:
            return parsed
    out_frames = _parse_mlt_timecode_frames(
        str(element.get("out") or ""),
        fps,
    )
    if out_frames is not None and out_frames >= 0:
        in_raw = str(element.get("in") or "").strip()
        in_frames = (
            _parse_mlt_timecode_frames(in_raw, fps)
            if in_raw
            else 0
        )
        if in_frames is not None and in_frames >= 0:
            return out_frames + 1
    return None


def _xml_resource_integrity_errors(
    root: ET.Element | None,
    kdenlive_dir: Path,
) -> list[str]:
    if root is None:
        return []
    fps = _profile_fps(root)
    producer_map: dict[str, ET.Element] = {}
    for tag in ("chain", "producer"):
        for element in root.findall(f".//{tag}"):
            element_id = str(element.get("id") or "")
            if element_id and element_id not in producer_map:
                producer_map[element_id] = element
    if not producer_map:
        return []
    virtual_services = {
        "color",
        "colour",
        "tone",
        "noise",
        "blipflash",
        "pango",
        "qtext",
        "kdenlivetitle",
        "placeholder",
        "count",
        "countdown",
    }
    errors: set[str] = set()
    referenced_ids: set[str] = set()
    entries_by_playlist: list[tuple[str, ET.Element]] = []
    for playlist in root.findall(".//playlist"):
        playlist_id = str(playlist.get("id") or "")
        for child in list(playlist):
            if child.tag != "entry":
                continue
            producer_id = str(child.get("producer") or "")
            if not producer_id:
                continue
            entries_by_playlist.append((playlist_id, child))
            if producer_id in producer_map:
                referenced_ids.add(producer_id)
    checked_paths: set[str] = set()
    for producer_id in sorted(referenced_ids):
        element = producer_map[producer_id]
        service = _property_text(element, "mlt_service").strip().casefold()
        raw_resource = _property_text(element, "resource").strip()
        if not raw_resource or service in virtual_services:
            continue
        if raw_resource.casefold().startswith("color:"):
            continue
        if raw_resource.casefold() in {
            "black",
            "white",
            "transparent",
            "blank",
        }:
            continue
        if not _looks_like_file(raw_resource):
            continue
        local = _resource_local_path(raw_resource, kdenlive_dir)
        if local is None:
            continue
        try:
            resolved_key = os.path.normcase(str(local.resolve()))
        except OSError:
            resolved_key = os.path.normcase(str(local))
        if resolved_key in checked_paths:
            continue
        checked_paths.add(resolved_key)
        try:
            valid = local.is_file() and local.stat().st_size > 0
        except OSError:
            valid = False
        if not valid:
            errors.add(f"missing_or_empty_resource:{local}")
    lengths = {
        producer_id: _producer_length_frames(element, fps)
        for producer_id, element in producer_map.items()
    }
    for playlist_id, entry in entries_by_playlist:
        producer_id = str(entry.get("producer") or "")
        length = lengths.get(producer_id)
        if length is None:
            continue
        in_raw = str(entry.get("in") or "").strip()
        out_raw = str(entry.get("out") or "").strip()
        if not out_raw:
            continue
        in_frames = (
            _parse_mlt_timecode_frames(in_raw, fps)
            if in_raw
            else 0
        )
        out_frames = _parse_mlt_timecode_frames(out_raw, fps)
        if in_frames is None or out_frames is None:
            continue
        if in_frames < 0 or out_frames < in_frames or out_frames >= length:
            errors.add(
                "entry_out_of_producer_bounds:"
                f"{playlist_id}:{producer_id}:"
                f"in={in_frames}:out={out_frames}:length={length}"
            )
    return sorted(errors)


def _playlist_duration_frames(
    playlist: ET.Element,
    fps: float,
) -> int:
    total = 0
    for child in list(playlist):
        if child.tag == "blank":
            length = _parse_mlt_timecode_frames(
                str(child.get("length") or ""),
                fps,
            )
            if length is not None and length > 0:
                total += length
            continue
        if child.tag != "entry":
            continue
        in_raw = str(child.get("in") or "").strip()
        out_raw = str(child.get("out") or "").strip()
        if not in_raw or not out_raw:
            continue
        in_frames = _parse_mlt_timecode_frames(in_raw, fps)
        out_frames = _parse_mlt_timecode_frames(out_raw, fps)
        if in_frames is None or out_frames is None:
            continue
        if out_frames >= in_frames:
            total += out_frames - in_frames + 1
    return total


def _timeline_track_durations_frames(
    root: ET.Element | None,
) -> tuple[int | None, int | None]:
    if root is None:
        return None, None
    fps = _profile_fps(root)
    playlists = {
        str(playlist.get("id") or ""): playlist
        for playlist in root.findall("playlist")
    }
    a1_frames: int | None = None
    v1_frames: int | None = None
    fallback_audio: int | None = None
    fallback_video: int | None = None
    for tractor in root.findall("tractor"):
        if _property_text(tractor, "kdenlive:projectTractor") == "1":
            continue
        if _property_text(tractor, "kdenlive:uuid").strip():
            continue
        track_elems = tractor.findall("track")
        if not track_elems:
            continue
        playlist: ET.Element | None = None
        for track in track_elems:
            candidate = playlists.get(str(track.get("producer") or ""))
            if candidate is not None:
                playlist = candidate
                break
        if playlist is None:
            continue
        frames = _playlist_duration_frames(playlist, fps)
        if frames <= 0:
            continue
        name = _property_text(tractor, "kdenlive:track_name").strip().casefold()
        is_audio = _property_text(tractor, "kdenlive:audio_track") == "1"
        if name.startswith("a1"):
            if a1_frames is None:
                a1_frames = frames
        elif is_audio:
            if fallback_audio is None:
                fallback_audio = frames
        if name.startswith("v1"):
            if v1_frames is None:
                v1_frames = frames
        elif not is_audio:
            if fallback_video is None:
                fallback_video = frames
    return (
        v1_frames if v1_frames is not None else fallback_video,
        a1_frames if a1_frames is not None else fallback_audio,
    )


def _av_duration_drift_errors(root: ET.Element | None) -> list[str]:
    v1_frames, a1_frames = _timeline_track_durations_frames(root)
    if v1_frames is None or a1_frames is None:
        return []
    if v1_frames <= 0 or a1_frames <= 0:
        return []
    if abs(v1_frames - a1_frames) <= 1:
        return []
    return [
        f"av_duration_drift:v1_frames={v1_frames}:"
        f"a1_frames={a1_frames}"
    ]


def _video_track_clip_counts(root: ET.Element | None) -> list[int]:
    """Per-video-track clip counts in the order tracks appear in XML."""
    if root is None:
        return []
    playlists = {playlist.get("id"): playlist for playlist in root.findall("playlist")}
    counts: list[int] = []
    for tractor in root.findall("tractor"):
        track_elems = tractor.findall("track")
        if not track_elems:
            continue
        if _property_text(tractor, "kdenlive:audio_track") == "1":
            continue
        if _property_text(tractor, "kdenlive:projectTractor") == "1":
            continue
        if not any(track.get("hide") for track in track_elems):
            continue
        total = 0
        for track in track_elems:
            playlist = playlists.get(track.get("producer", ""))
            if playlist is not None:
                total += len(playlist.findall("entry"))
        counts.append(total)
    return counts


def _load_scene_segments(
    job: dict[str, Any],
    job_path: Path,
    bases: list[Path],
) -> list[Any]:
    """Resolve ``scene_map.json`` segments from job metadata or sibling paths."""
    candidates: list[Path] = []
    raw = str(job.get("scene_map_path") or "") if isinstance(job, dict) else ""
    resolve_bases = [job_path.parent, *bases]
    if raw:
        raw_path = Path(raw).expanduser()
        if raw_path.is_absolute():
            candidates.append(raw_path)
        else:
            candidates.extend(base / raw_path for base in resolve_bases)
    for base in resolve_bases:
        candidates.append(base / "scene_map.json")
        candidates.append(base / "_dados" / "state" / "scene_map.json")
    seen: set[str] = set()
    for candidate in candidates:
        try:
            key = os.path.normcase(str(candidate.resolve()))
        except OSError:
            key = os.path.normcase(str(candidate))
        if key in seen:
            continue
        seen.add(key)
        if not candidate.is_file():
            continue
        try:
            scene_map = load_scene_map(candidate)
        except (OSError, ValueError):
            continue
        if scene_map is not None:
            return list(scene_map.segments)
    return []


_SPATIAL_ZONE_RECTS: dict[str, tuple[float, float, float, float]] = {
    "top_left": (0.06, 0.06, 0.44, 0.34),
    "top_right": (0.56, 0.06, 0.94, 0.34),
    "left": (0.04, 0.36, 0.36, 0.78),
    "right": (0.64, 0.36, 0.96, 0.78),
    "bottom": (0.10, 0.72, 0.90, 0.94),
    "top": (0.06, 0.06, 0.94, 0.34),
    "center": (0.30, 0.32, 0.70, 0.68),
    "fullscreen": (0.0, 0.0, 1.0, 1.0),
}
_SPATIAL_PIP_RECTS: dict[str, tuple[float, float, float, float]] = {
    "top_left": (0.06, 0.08, 0.32, 0.34),
    "top_right": (0.68, 0.08, 0.94, 0.34),
}
_SPATIAL_CAPTION_BANDS: dict[str, tuple[float, float, float, float]] = {
    "bottom": (0.05, 0.80, 0.95, 0.98),
    "lower_third": (0.05, 0.72, 0.95, 0.88),
    "center": (0.05, 0.42, 0.95, 0.58),
}


def _normalized_spatial_rect(
    x0: float,
    y0: float,
    x1: float,
    y1: float,
) -> tuple[float, float, float, float]:
    left = min(1.0, max(0.0, min(float(x0), float(x1))))
    right = min(1.0, max(0.0, max(float(x0), float(x1))))
    top = min(1.0, max(0.0, min(float(y0), float(y1))))
    bottom = min(1.0, max(0.0, max(float(y0), float(y1))))
    return (left, top, right, bottom)


def _rect_areas(rect: tuple[float, float, float, float]) -> float:
    x0, y0, x1, y1 = rect
    return max(0.0, x1 - x0) * max(0.0, y1 - y0)


def _spatial_rects_collide(
    left: tuple[float, float, float, float],
    right: tuple[float, float, float, float],
    *,
    threshold: float = 0.15,
) -> bool:
    left_x0, left_y0, left_x1, left_y1 = left
    right_x0, right_y0, right_x1, right_y1 = right
    ix0 = max(left_x0, right_x0)
    iy0 = max(left_y0, right_y0)
    ix1 = min(left_x1, right_x1)
    iy1 = min(left_y1, right_y1)
    if ix1 <= ix0 or iy1 <= iy0:
        return False
    intersection = (ix1 - ix0) * (iy1 - iy0)
    left_area = _rect_areas(left)
    right_area = _rect_areas(right)
    if left_area <= 0.0 or right_area <= 0.0:
        return False
    union = left_area + right_area - intersection
    iou = intersection / union if union > 0.0 else 0.0
    overlap_ratio = intersection / min(left_area, right_area)
    return max(iou, overlap_ratio) > threshold


def _finite_window(
    raw_start: Any,
    raw_end: Any,
) -> tuple[float, float] | None:
    if isinstance(raw_start, bool) or isinstance(raw_end, bool):
        return None
    try:
        start = float(raw_start)
        end = float(raw_end)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(start) or not math.isfinite(end) or end <= start:
        return None
    return max(0.0, start), max(0.0, end)


def _spatial_job_payload(
    job_state: Any,
) -> tuple[dict[str, Any], Path | None]:
    if hasattr(job_state, "model_dump"):
        try:
            payload = job_state.model_dump(mode="json")
        except TypeError:
            payload = job_state.model_dump()
        if isinstance(payload, dict):
            return payload, None
    if isinstance(job_state, dict):
        return dict(job_state), None
    if isinstance(job_state, (str, Path)):
        candidate = Path(job_state).expanduser()
        if candidate.is_file():
            try:
                payload = _load_json_object(candidate)
            except (OSError, ValueError, json.JSONDecodeError):
                payload = {}
            return payload, candidate.resolve()
    return {}, None


def _spatial_root(
    kdenlive_root: Any,
) -> tuple[ET.Element | None, Path | None]:
    if isinstance(kdenlive_root, ET.Element):
        return kdenlive_root, None
    if isinstance(kdenlive_root, (str, Path)):
        candidate = Path(kdenlive_root).expanduser()
        if candidate.is_file():
            try:
                return ET.parse(candidate).getroot(), candidate.resolve()
            except (ET.ParseError, OSError):
                return None, candidate.resolve()
    return None, None


def _spatial_resolve_bases(
    job: dict[str, Any],
    job_path: Path | None,
    kdenlive_path: Path | None,
) -> list[Path]:
    bases: list[Path] = []
    if job_path is not None:
        bases.extend([resolve_project_root(job_path), job_path.parent])
    raw_project_dir = str(job.get("project_dir") or "").strip()
    if raw_project_dir:
        candidate = Path(raw_project_dir).expanduser()
        if not candidate.is_absolute() and job_path is not None:
            candidate = job_path.parent / candidate
        bases.append(candidate.resolve())
    if kdenlive_path is not None:
        bases.append(kdenlive_path.parent)
    if not bases:
        bases.append(Path.cwd())
    unique: list[Path] = []
    seen: set[str] = set()
    for base in bases:
        try:
            key = os.path.normcase(str(base.resolve()))
        except OSError:
            key = os.path.normcase(str(base))
        if key in seen:
            continue
        seen.add(key)
        unique.append(base)
    return unique


def _spatial_manifests_payload(
    job: dict[str, Any],
    job_path: Path | None,
    bases: list[Path],
    manifests: Sequence[tuple[str, Path, dict[str, Any]]] | None,
) -> list[tuple[str, Path, dict[str, Any]]]:
    if manifests is not None:
        return [
            (
                str(stage),
                Path(manifest_path),
                dict(payload),
            )
            for stage, manifest_path, payload in manifests
            if isinstance(payload, dict)
        ]
    raw_map = job.get("manifests")
    if not isinstance(raw_map, dict):
        return []
    loaded: list[tuple[str, Path, dict[str, Any]]] = []
    fallback_base = job_path.parent if job_path is not None else bases[0]
    for stage, raw_value in raw_map.items():
        if isinstance(raw_value, dict):
            loaded.append(
                (
                    str(stage),
                    fallback_base / f"{stage}.json",
                    dict(raw_value),
                )
            )
            continue
        if not isinstance(raw_value, (str, Path)):
            continue
        text = str(raw_value).strip()
        if not text:
            continue
        manifest_path = _resolve(text, bases)
        if not manifest_path.is_file():
            continue
        try:
            payload = _load_json_object(manifest_path)
        except (OSError, ValueError, json.JSONDecodeError):
            continue
        loaded.append((str(stage), manifest_path, payload))
    return loaded


def _spatial_caption_position(
    job: dict[str, Any],
    manifests: Sequence[tuple[str, Path, dict[str, Any]]],
    bases: list[Path],
    explicit: str | None,
) -> tuple[str, list[tuple[float, float]]]:
    position = str(explicit or "").strip().casefold()
    if not position:
        for key in ("caption_position", "captions_position"):
            raw = job.get(key)
            if isinstance(raw, str) and raw.strip():
                position = raw.strip().casefold()
                break
    windows: list[tuple[float, float]] = []
    search_dirs: list[Path] = []
    for base in bases:
        search_dirs.extend(
            [
                base / "_dados" / "legendas",
                base / "legendas",
                base / "_dados",
                base,
            ]
        )
    for stage, manifest_path, _payload in manifests:
        if stage == "captions":
            search_dirs.append(manifest_path.parent)
    seen_dirs: set[str] = set()
    for directory in search_dirs:
        try:
            key = os.path.normcase(str(directory.resolve()))
        except OSError:
            key = os.path.normcase(str(directory))
        if key in seen_dirs:
            continue
        seen_dirs.add(key)
        for name in ("captions_plan.json", "caption_plan.json"):
            candidate = directory / name
            if not candidate.is_file():
                continue
            try:
                payload = _load_json_object(candidate)
            except (OSError, ValueError, json.JSONDecodeError):
                continue
            if not position:
                raw_position = payload.get("caption_position")
                if isinstance(raw_position, str) and raw_position.strip():
                    position = raw_position.strip().casefold()
            if not windows:
                for key_name in ("chunks", "selected_moments"):
                    items = payload.get(key_name)
                    if not isinstance(items, list):
                        continue
                    for item in items:
                        if not isinstance(item, dict):
                            continue
                        if item.get("avoid_bottom_overlap") is True:
                            continue
                        window = _finite_window(
                            item.get("start_sec"),
                            item.get("end_sec"),
                        )
                        if window is not None:
                            windows.append(window)
            if windows and position:
                break
        if windows and position:
            break
    if not position:
        for stage, _manifest_path, payload in manifests:
            if stage != "captions":
                continue
            meta = payload.get("meta")
            if not isinstance(meta, dict):
                continue
            replay = meta.get("replay_spec")
            if isinstance(replay, dict):
                raw_position = replay.get("caption_position")
                if isinstance(raw_position, str) and raw_position.strip():
                    position = raw_position.strip().casefold()
                    break
    if not windows:
        for stage, _manifest_path, payload in manifests:
            if stage != "captions":
                continue
            assets = payload.get("assets")
            if not isinstance(assets, list):
                continue
            for asset in assets:
                if not isinstance(asset, dict):
                    continue
                if asset.get("approved") is False:
                    continue
                window = _finite_window(
                    asset.get("start_sec"),
                    asset.get("end_sec"),
                )
                if window is not None:
                    windows.append(window)
    if position in {"lower-third", "lowerthird", "lower_third"}:
        position = "lower_third"
    elif position in {"middle", "center", "centre"}:
        position = "center"
    elif position != "bottom":
        position = "bottom"
    return position, sorted(set(windows))


def _spatial_zone_for_mograph(
    asset: dict[str, Any],
) -> str:
    meta = asset.get("meta")
    meta_dict = meta if isinstance(meta, dict) else {}
    # Prefer the concrete resolved dock/position over coarse screen_zone
    # bands (e.g. screen_zone="top" + dock="top_right" must not be treated
    # as the full top strip and collide with a top_left PiP).
    candidates = (
        meta_dict.get("dock"),
        meta_dict.get("position"),
        asset.get("screen_zone"),
        meta_dict.get("screen_zone"),
    )
    for raw in candidates:
        zone = str(raw or "").strip().casefold().replace("-", "_")
        if zone in _SPATIAL_ZONE_RECTS:
            return zone
    template = str(meta_dict.get("template") or "").strip().casefold()
    if template in {
        "lower_third",
        "timeline_steps",
        "architecture_flow",
        "comparison_table",
        "lower_third_card",
    }:
        return "bottom"
    if template in {"callout_box", "headline_card", "chapter_title"}:
        return "top"
    if template in {"bullet_checklist"}:
        return "right"
    return "center"


def _spatial_subtract_windows(
    window: tuple[float, float],
    blocked: Sequence[tuple[float, float]],
) -> list[tuple[float, float]]:
    remaining = [window]
    for block_start, block_end in blocked:
        next_remaining: list[tuple[float, float]] = []
        for start, end in remaining:
            if block_end <= start or block_start >= end:
                next_remaining.append((start, end))
                continue
            if start < block_start:
                next_remaining.append((start, min(end, block_start)))
            if end > block_end:
                next_remaining.append((max(start, block_end), end))
        remaining = next_remaining
    return [
        (start, end)
        for start, end in remaining
        if end - start > 1e-6
    ]


def _spatial_broll_coverage_windows(
    manifests: Sequence[tuple[str, Path, dict[str, Any]]],
) -> list[tuple[float, float]]:
    windows: list[tuple[float, float]] = []
    for stage, _manifest_path, payload in manifests:
        if stage != "broll":
            continue
        assets = payload.get("assets")
        if not isinstance(assets, list):
            continue
        for asset in assets:
            if not isinstance(asset, dict):
                continue
            if asset.get("approved") is False:
                continue
            window = _finite_window(
                asset.get("start_sec"),
                asset.get("end_sec"),
            )
            if window is None:
                continue
            meta = asset.get("meta")
            meta_dict = meta if isinstance(meta, dict) else {}
            screen_zone = str(
                asset.get("screen_zone")
                or meta_dict.get("screen_zone")
                or ""
            ).strip().casefold()
            covers_v1 = bool(
                screen_zone == "fullscreen"
                or meta_dict.get("pip_narrator")
                or meta_dict.get("fullscreen")
            )
            if covers_v1:
                windows.append(window)
    return windows


def _spatial_items(
    manifests: Sequence[tuple[str, Path, dict[str, Any]]],
    segments: Sequence[Any],
    caption_position: str,
    caption_windows: Sequence[tuple[float, float]],
    *,
    hide_v1: bool = False,
) -> list[tuple[str, float, float, tuple[float, float, float, float]]]:
    items: list[tuple[str, float, float, tuple[float, float, float, float]]] = []
    caption_rect = _SPATIAL_CAPTION_BANDS.get(
        caption_position,
        _SPATIAL_CAPTION_BANDS["bottom"],
    )
    for start, end in caption_windows:
        items.append(("caption", start, end, caption_rect))
    coverage_windows = _spatial_broll_coverage_windows(manifests)
    for stage, _manifest_path, payload in manifests:
        if stage not in {"broll", "shorts", "motion"}:
            continue
        assets = payload.get("assets")
        if not isinstance(assets, list):
            continue
        for asset in assets:
            if not isinstance(asset, dict):
                continue
            if asset.get("approved") is False:
                continue
            window = _finite_window(
                asset.get("start_sec"),
                asset.get("end_sec"),
            )
            if window is None:
                continue
            meta = asset.get("meta")
            meta_dict = meta if isinstance(meta, dict) else {}
            role = str(meta_dict.get("role") or "").strip().casefold()
            asset_id = str(asset.get("asset_id") or "").casefold()
            is_pip = bool(
                meta_dict.get("pip_narrator")
                or meta_dict.get("face_pip")
                or meta_dict.get("pip")
                or role in {"face_pip", "narrator_pip", "pip_narrator"}
                or "facepip" in asset_id
                or "face_pip" in asset_id
            )
            if is_pip:
                corner = str(
                    meta_dict.get("pip_corner")
                    or meta_dict.get("corner")
                    or asset.get("screen_zone")
                    or "top_right"
                ).strip().casefold().replace("-", "_")
                if corner == "top":
                    corner = "top_right"
                if corner not in _SPATIAL_PIP_RECTS:
                    corner = "top_right"
                items.append(
                    (
                        "pip",
                        window[0],
                        window[1],
                        _SPATIAL_PIP_RECTS[corner],
                    )
                )
                continue
            if stage != "motion":
                continue
            zone = _spatial_zone_for_mograph(asset)
            if zone not in _SPATIAL_ZONE_RECTS:
                zone = "center"
            items.append(
                (
                    "mograph",
                    window[0],
                    window[1],
                    _SPATIAL_ZONE_RECTS[zone],
                )
            )
    for segment in segments:
        if isinstance(segment, dict):
            has_face = bool(segment.get("has_face"))
            is_screen = bool(segment.get("is_screen_recording"))
            in_corner = bool(segment.get("in_corner"))
            raw_start = segment.get("start_sec")
            raw_end = segment.get("end_sec")
            cx = segment.get("cx", 0.5)
            cy = segment.get("cy", 0.5)
            bw = segment.get("bw", 0.22)
            bh = segment.get("bh", 0.30)
        else:
            has_face = bool(getattr(segment, "has_face", False))
            is_screen = bool(
                getattr(segment, "is_screen_recording", False)
            )
            in_corner = bool(getattr(segment, "in_corner", False))
            raw_start = getattr(segment, "start_sec", None)
            raw_end = getattr(segment, "end_sec", None)
            cx = getattr(segment, "cx", 0.5)
            cy = getattr(segment, "cy", 0.5)
            bw = getattr(segment, "bw", 0.22)
            bh = getattr(segment, "bh", 0.30)
        if not has_face or is_screen or in_corner or hide_v1:
            continue
        window = _finite_window(raw_start, raw_end)
        if window is None:
            continue
        face_windows = _spatial_subtract_windows(
            window,
            coverage_windows,
        )
        if not face_windows:
            continue
        try:
            center_x = float(cx)
            center_y = float(cy)
            box_w = float(bw)
            box_h = float(bh)
        except (TypeError, ValueError):
            continue
        if not all(
            math.isfinite(value)
            for value in (center_x, center_y, box_w, box_h)
        ):
            continue
        if box_w <= 0.0:
            box_w = 0.22
        if box_h <= 0.0:
            box_h = 0.30
        face_rect = _normalized_spatial_rect(
            center_x - box_w / 2.0,
            center_y - box_h / 2.0,
            center_x + box_w / 2.0,
            center_y + box_h / 2.0,
        )
        for face_start, face_end in face_windows:
            items.append(("face", face_start, face_end, face_rect))
    return items


def check_spatial_collisions(
    job_state: Any,
    kdenlive_root: Any,
    *,
    manifests: Sequence[tuple[str, Path, dict[str, Any]]] | None = None,
    bases: Sequence[Path] | None = None,
    caption_position: str | None = None,
) -> list[str]:
    """Return deterministic ``spatial_collision:*`` codes for a project."""
    root, kdenlive_path = _spatial_root(kdenlive_root)
    if root is None:
        return []
    job, job_path = _spatial_job_payload(job_state)
    resolved_bases = (
        [Path(base).expanduser().resolve() for base in bases]
        if bases is not None
        else _spatial_resolve_bases(job, job_path, kdenlive_path)
    )
    loaded_manifests = _spatial_manifests_payload(
        job,
        job_path,
        resolved_bases,
        manifests,
    )
    scene_job_path = (
        job_path
        if job_path is not None
        else resolved_bases[0] / "job_state.json"
    )
    segments = _load_scene_segments(job, scene_job_path, resolved_bases)
    resolved_position, caption_windows = _spatial_caption_position(
        job,
        loaded_manifests,
        resolved_bases,
        caption_position,
    )
    items = _spatial_items(
        loaded_manifests,
        segments,
        resolved_position,
        caption_windows,
        hide_v1=bool(job.get("hide_v1")),
    )
    collisions: set[str] = set()
    for index, left in enumerate(items):
        left_kind, left_start, left_end, left_rect = left
        for right in items[index + 1 :]:
            right_kind, right_start, right_end, right_rect = right
            if left_kind == right_kind:
                continue
            overlap_start = max(left_start, right_start)
            overlap_end = min(left_end, right_end)
            if overlap_end - overlap_start <= 1e-6:
                continue
            if not _spatial_rects_collide(left_rect, right_rect):
                continue
            collisions.add(
                f"spatial_collision:{left_kind}:{right_kind}:"
                f"{overlap_start:.3f}"
            )
    return sorted(collisions)


def _short_framing_checks(
    root: ET.Element | None,
    *,
    kdenlive_dir: Path | None = None,
    asset_dims: dict[str, tuple[int, int]] | None = None,
) -> tuple[bool, bool]:
    """Return ``(letterbox_detected, double_crop_detected)``.

    Portrait projects only, V1 clips only. Letterbox: a
    landscape V1 clip with ``avfilter.crop`` but no full-height
    cover qtblend wide enough (``rect_w >= canvas_h * src_w /
    src_h * 0.90``) -- partial-height cover rects (legitimate
    split-screen presenter) never trigger it. Double crop:
    ``>= 2`` simultaneous qtblends or an oversized cover combined
    with ``avfilter.crop`` (``rect_w > 4 * canvas_w``).
    """
    if root is None:
        return False, False
    profile = root.find("profile")
    if profile is None:
        return False, False
    try:
        canvas_w = int(profile.get("width") or 0)
        canvas_h = int(profile.get("height") or 0)
    except (TypeError, ValueError):
        return False, False
    if canvas_w <= 0 or canvas_h <= canvas_w:
        return False, False
    dims_by_key = dict(asset_dims or {})
    resources = _producer_resources(root)
    probed: dict[str, tuple[int, int] | None] = {}

    def _dims_for(entry: ET.Element) -> tuple[int, int] | None:
        producer_id = entry.get("producer") or ""
        raw = resources.get(producer_id, "")
        if not raw:
            return None
        local = _resource_local_path(raw, kdenlive_dir or Path("."))
        if local is None:
            return None
        key = os.path.normcase(str(local.resolve()))
        if key in dims_by_key:
            return dims_by_key[key]
        name_key = f"name:{os.path.normcase(local.name)}"
        if name_key in dims_by_key:
            return dims_by_key[name_key]
        if key not in probed:
            probed[key] = None
            if kdenlive_dir is not None and local.is_file():
                try:
                    _size, _hash, probe = load_kdenlive_asset_metadata(local)
                    if probe is not None:
                        probed[key] = (int(probe.width), int(probe.height))
                except Exception:  # noqa: BLE001 - dims are best-effort
                    probed[key] = None
        return probed[key]

    letterbox = False
    double_crop = False
    for entry in _v1_entries(root):
        has_crop = False
        rects: list[tuple[float, float, float, float]] = []
        for item in entry.findall("filter"):
            service = _xml_filter_property(item, "mlt_service")
            if service == "avfilter.crop":
                has_crop = True
            elif service == "qtblend":
                parsed = _rect_values(_xml_filter_property(item, "rect"))
                if parsed is not None:
                    rects.append(parsed)
        if len(rects) >= 2 or (
            has_crop
            and any(
                rect_w > 4.0 * canvas_w
                for _x, _y, rect_w, _h in rects
            )
        ):
            double_crop = True
        if not has_crop:
            continue
        dims = _dims_for(entry)
        if dims is None or dims[0] <= dims[1]:
            continue
        required_w = canvas_h * dims[0] / dims[1] * 0.90
        full_height_rects = [rect for rect in rects if rect[3] >= 0.9 * canvas_h]
        if not rects:
            letterbox = True
        elif full_height_rects and all(rect[2] < required_w for rect in full_height_rects):
            letterbox = True
    return letterbox, double_crop


def _short_double_crop_detected(root: ET.Element | None) -> bool:
    """True when a portrait V1 clip stacks multiple cover transforms."""
    return _short_framing_checks(root)[1]


def _base_asset_dims(
    job: dict[str, Any],
    bases: list[Path],
) -> dict[str, tuple[int, int]]:
    raw = str(job.get("base_timeline_path") or "")
    if not raw:
        return {}
    base_path = _resolve(raw, bases)
    if not base_path.is_file():
        return {}
    try:
        payload = _load_json_object(base_path)
    except (OSError, ValueError, json.JSONDecodeError):
        return {}
    dims: dict[str, tuple[int, int]] = {}
    for asset in payload.get("assets") or []:
        if not isinstance(asset, dict):
            continue
        asset_path = str(asset.get("path") or "")
        try:
            width = int(asset.get("width") or 0)
            height = int(asset.get("height") or 0)
        except (TypeError, ValueError):
            continue
        if width <= 0 or height <= 0:
            continue
        resolved = _resolve(asset_path, [base_path.parent, *bases])
        dims[os.path.normcase(str(resolved.resolve()))] = (width, height)
        dims[f"name:{os.path.normcase(Path(asset_path).name)}"] = (
            width,
            height,
        )
    return dims


def _dark_channel_stats(
    manifests: list[tuple[str, Path, dict[str, Any]]],
    job: dict[str, Any],
    job_path: Path,
) -> tuple[float, int]:
    """Return (broll coverage %, uncovered-gap count) for hide_v1 jobs."""
    intervals: list[tuple[float, float]] = []
    max_end = 0.0
    for stage, _path, payload in manifests:
        if stage != "broll":
            continue
        assets = payload.get("assets")
        if not isinstance(assets, list):
            continue
        for asset in assets:
            if not isinstance(asset, dict) or asset.get("approved") is False:
                continue
            try:
                start = float(asset.get("start_sec") or 0.0)
                end = float(asset.get("end_sec") or 0.0)
            except (TypeError, ValueError):
                continue
            if end > start:
                intervals.append((start, end))
                max_end = max(max_end, end)
    span = max_end
    base_raw = str(job.get("base_timeline_path") or "")
    if base_raw:
        base_path = _resolve(
            base_raw,
            [resolve_project_root(job_path), job_path.parent],
        )
        if base_path.is_file():
            try:
                base_payload = _load_json_object(base_path)
                span = max(
                    span,
                    float(base_payload.get("edited_duration_sec") or 0.0),
                )
            except (OSError, ValueError, json.JSONDecodeError):
                pass
    if span <= 0:
        return 0.0, 0
    merged: list[tuple[float, float]] = []
    for start, end in sorted(intervals):
        start = max(0.0, start)
        end = min(span, end)
        if end <= start:
            continue
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    covered = sum(end - start for start, end in merged)
    gaps = 0
    cursor = 0.0
    gap_tolerance = 1e-4
    for start, end in merged:
        if start > cursor + gap_tolerance:
            gaps += 1
        cursor = max(cursor, end)
    if cursor < span - gap_tolerance:
        gaps += 1
    return covered / span * 100.0, gaps


def _same_text_behind_v3_v4(
    v3_entry: dict[str, Any],
    v4_entry: dict[str, Any],
) -> bool:
    v4_meta = v4_entry.get("meta")
    if not isinstance(v4_meta, dict) or not bool(v4_meta.get("text_behind_presenter")):
        return False
    v3_id = str(v3_entry.get("asset_id") or "")
    v4_id = str(v4_entry.get("asset_id") or "")
    if v4_id == f"{v3_id}_fg":
        return True
    if str(v4_meta.get("parent_asset_id") or "") == v3_id:
        return True
    v3_meta = v3_entry.get("meta")
    if not isinstance(v3_meta, dict):
        return False
    aligned_times = (
        abs(float(v3_entry["start_sec"]) - float(v4_entry["start_sec"])) <= 0.15
        and abs(float(v3_entry["end_sec"]) - float(v4_entry["end_sec"])) <= 0.15
    )
    return aligned_times and (
        str(v3_meta.get("kind") or "") == "text_behind" or bool(v3_meta.get("text_behind"))
    )


def _editorial_checks(
    manifests: list[tuple[str, Path, dict[str, Any]]],
    bases: list[Path],
    *,
    scene_segments: list[Any] | None = None,
) -> dict[str, Any]:
    """Editorial sanity checks over motion/broll manifests.

    Verifies real alpha on motion WebMs, duplicated B-roll
    sources, 45 s window coverage (video/image) and V3/V4
    graphic overlaps.
    """
    motion_missing_alpha: list[str] = []
    source_counts: dict[str, int] = {}
    broll_source_keys: set[str] = set()
    motion_source_keys: set[str] = set()
    broll_assets: list[dict[str, Any]] = []
    broll_anchor_lead_warnings: list[str] = []
    v3_assets: list[dict[str, Any]] = []
    v4_assets: list[dict[str, Any]] = []
    max_end = 0.0
    for stage, manifest_path, payload in manifests:
        assets = payload.get("assets")
        if not isinstance(assets, list):
            continue
        for asset in assets:
            if not isinstance(asset, dict):
                continue
            if asset.get("approved") is False:
                continue
            try:
                start = float(asset.get("start_sec") or 0.0)
                end = float(asset.get("end_sec") or 0.0)
            except (TypeError, ValueError):
                continue
            max_end = max(max_end, end)
            asset_id = str(asset.get("asset_id") or "")
            raw_path = str(asset.get("path") or "")
            if stage == "motion":
                if raw_path:
                    _resolved_motion = _resolve(raw_path, [manifest_path.parent, *bases])
                    motion_source_keys.add(os.path.normcase(str(_resolved_motion.resolve())))
                if raw_path.casefold().endswith(".webm"):
                    resolved = _resolve(raw_path, [manifest_path.parent, *bases])
                    if resolved.is_file() and not probe_webm_has_alpha(resolved):
                        motion_missing_alpha.append(asset_id or resolved.name)
                try:
                    z_hint = int(asset.get("z_hint", 20))
                except (TypeError, ValueError):
                    z_hint = 20
                meta = asset.get("meta")
                entry = {
                    "asset_id": asset_id,
                    "start_sec": start,
                    "end_sec": end,
                    "meta": meta if isinstance(meta, dict) else {},
                }
                if 15 <= z_hint <= 25:
                    v3_assets.append(entry)
                elif z_hint >= 26:
                    v4_assets.append(entry)
            elif stage == "broll":
                broll_assets.append(asset)
                if raw_path:
                    resolved = _resolve(raw_path, [manifest_path.parent, *bases])
                    key = os.path.normcase(str(resolved.resolve()))
                    source_counts[key] = source_counts.get(key, 0) + 1
                    broll_source_keys.add(key)
                _meta = asset.get("meta")
                if isinstance(_meta, dict):
                    _lead = _float_or_none(_meta.get("anchor_lead_sec"))
                    if _lead is not None and _lead > 1.0:
                        broll_anchor_lead_warnings.append(asset_id or raw_path)
    windows_total = int(math.ceil(max_end / 45.0)) if max_end > 0 else 0
    windows_with_video = 0
    windows_with_image = 0
    screen_intervals: list[tuple[float, float]] = []
    for segment in scene_segments or ():
        if isinstance(segment, dict):
            is_screen = bool(segment.get("is_screen_recording"))
            raw_start = segment.get("start_sec")
            raw_end = segment.get("end_sec")
        else:
            is_screen = bool(getattr(segment, "is_screen_recording", False))
            raw_start = getattr(segment, "start_sec", 0.0)
            raw_end = getattr(segment, "end_sec", 0.0)
        if not is_screen or isinstance(raw_start, bool):
            continue
        if isinstance(raw_end, bool):
            continue
        try:
            seg_start = float(raw_start)
            seg_end = float(raw_end)
        except (TypeError, ValueError):
            continue
        if seg_end > seg_start:
            screen_intervals.append((seg_start, seg_end))
    screen_intervals.sort()
    screen_skipped = 0
    for window_index in range(windows_total):
        win_start = window_index * 45.0
        win_end = win_start + 45.0
        kinds = {
            str(asset.get("kind") or "")
            for asset in broll_assets
            if float(asset.get("start_sec") or 0.0) < win_end
            and float(asset.get("end_sec") or 0.0) > win_start
        }
        if "video" in kinds:
            windows_with_video += 1
        if "image" in kinds:
            windows_with_image += 1
        if not screen_intervals:
            continue
        cover_end = min(win_end, max_end) if max_end > win_start else win_end
        if cover_end <= win_start + 1e-9:
            continue
        clipped = sorted(
            (max(seg_start, win_start), min(seg_end, cover_end))
            for seg_start, seg_end in screen_intervals
            if min(seg_end, cover_end) > max(seg_start, win_start)
        )
        covered = 0.0
        cur_start: float | None = None
        cur_end = 0.0
        for seg_start, seg_end in clipped:
            if cur_start is None:
                cur_start, cur_end = seg_start, seg_end
            elif seg_start <= cur_end + 1e-9:
                cur_end = max(cur_end, seg_end)
            else:
                covered += cur_end - cur_start
                cur_start, cur_end = seg_start, seg_end
        if cur_start is not None:
            covered += cur_end - cur_start
        if covered >= (cover_end - win_start) - 1e-6:
            screen_skipped += 1
    overlaps: list[dict[str, Any]] = []
    for v3_entry in v3_assets:
        for v4_entry in v4_assets:
            if _same_text_behind_v3_v4(v3_entry, v4_entry):
                continue
            v3_start = float(v3_entry["start_sec"])
            v3_end = float(v3_entry["end_sec"])
            v4_start = float(v4_entry["start_sec"])
            v4_end = float(v4_entry["end_sec"])
            overlap_start = max(v3_start, v4_start)
            overlap_end = min(v3_end, v4_end)
            if overlap_end > overlap_start:
                overlaps.append(
                    {
                        "v3_asset_id": v3_entry["asset_id"],
                        "v4_asset_id": v4_entry["asset_id"],
                        "start_sec": round(overlap_start, 6),
                        "end_sec": round(overlap_end, 6),
                    }
                )
    return {
        "motion_alpha_ok": not motion_missing_alpha,
        "motion_missing_alpha": motion_missing_alpha,
        "broll_duplicate_sources": sorted(
            path for path, count in source_counts.items() if count > 1
        ),
        "cross_stage_duplicate_sources": sorted(broll_source_keys & motion_source_keys),
        "broll_windows_total": windows_total,
        "broll_windows_with_video": windows_with_video,
        "broll_windows_with_image": windows_with_image,
        "broll_windows_screen_skipped": screen_skipped,
        "broll_windows_eligible": max(0, windows_total - screen_skipped),
        "broll_anchor_lead_warnings": sorted(set(broll_anchor_lead_warnings)),
        "v3_v4_graphic_overlaps": overlaps,
    }


_MUSIC_COVERAGE_MIN_RATIO = 0.85
_TRANSCRIPT_MIN_TOLERANCE_SEC = 1.5
_TRANSCRIPT_TOLERANCE_RATIO = 0.02
_DIALOGUE_DURATION_TOLERANCE_SEC = 2.0


def _kdenlive_duration_seconds(
    kdenlive_report: dict[str, Any] | None,
    job: dict[str, Any],
    job_path: Path,
    bases: list[Path],
) -> float | None:
    if not isinstance(kdenlive_report, dict):
        return None
    direct = _float_or_none(
        kdenlive_report.get("kdenlive_duration_sec")
        if "kdenlive_duration_sec" in kdenlive_report
        else kdenlive_report.get("duration_sec")
    )
    if direct is not None and direct >= 0:
        return direct
    frames_raw = kdenlive_report.get("total_frames")
    if isinstance(frames_raw, bool) or not isinstance(frames_raw, (int, float)):
        return None
    total_frames = float(frames_raw)
    if not math.isfinite(total_frames) or total_frames <= 0:
        return None
    fps_num: float | None = None
    fps_den: float | None = None

    def _fps_from_mapping(payload: Any) -> tuple[float | None, float | None]:
        if not isinstance(payload, dict):
            return None, None
        raw_num = payload.get("fps_num")
        raw_den = payload.get("fps_den")
        if isinstance(raw_num, bool) or isinstance(raw_den, bool):
            return None, None
        try:
            num = float(raw_num)
            den = float(raw_den or 1)
        except (TypeError, ValueError):
            return None, None
        if not math.isfinite(num) or not math.isfinite(den):
            return None, None
        if num <= 0 or den <= 0:
            return None, None
        return num, den

    report_fps = _fps_from_mapping(kdenlive_report)
    if report_fps[0] is not None:
        fps_num, fps_den = report_fps
    if fps_num is None:
        report_profile = kdenlive_report.get("profile")
        profile_fps = _fps_from_mapping(report_profile)
        if profile_fps[0] is not None:
            fps_num, fps_den = profile_fps
    if fps_num is None:
        raw_base = str(job.get("base_timeline_path") or "")
        if raw_base:
            base_path = _resolve(raw_base, bases)
            if base_path.is_file():
                try:
                    base_payload = _load_json_object(base_path)
                except (OSError, ValueError, json.JSONDecodeError):
                    base_payload = {}
                base_fps = _fps_from_mapping(base_payload.get("profile"))
                if base_fps[0] is not None:
                    fps_num, fps_den = base_fps
    if fps_num is None:
        raw_transcript = str(job.get("edited_transcript_path") or "")
        if raw_transcript:
            transcript_path = _resolve(raw_transcript, bases)
            if transcript_path.is_file():
                try:
                    transcript_payload = _load_json_object(transcript_path)
                except (OSError, ValueError, json.JSONDecodeError):
                    transcript_payload = {}
                transcript_fps = _fps_from_mapping(transcript_payload)
                if transcript_fps[0] is not None:
                    fps_num, fps_den = transcript_fps
    if fps_num is None or fps_den is None:
        fps_num, fps_den = 30.0, 1.0
    return total_frames * fps_den / fps_num


def _timeline_transcript_duration(
    job: dict[str, Any],
    bases: list[Path],
) -> float | None:
    raw = str(job.get("edited_transcript_path") or "").strip()
    if not raw:
        return None
    transcript_path = _resolve(raw, bases)
    if not transcript_path.is_file():
        return None
    try:
        payload = _load_json_object(transcript_path)
    except (OSError, ValueError, json.JSONDecodeError):
        return None
    return _float_or_none(payload.get("edited_duration_sec"))


def _dialogue_a1_duration_seconds(
    manifests: list[tuple[str, Path, dict[str, Any]]],
    bases: list[Path],
) -> float | None:
    for stage, manifest_path, payload in manifests:
        if stage != "audio" or not isinstance(payload, dict):
            continue
        candidates: list[str] = []
        meta = payload.get("meta")
        if isinstance(meta, dict):
            for key in (
                "dialogue_wav_path",
                "dialogue_a1_norm_path",
                "dialogue_a1_norm_wav_path",
            ):
                raw_value = meta.get(key)
                if isinstance(raw_value, str) and raw_value.strip():
                    candidates.append(raw_value.strip())
        assets = payload.get("assets")
        if isinstance(assets, list):
            for asset in assets:
                if not isinstance(asset, dict):
                    continue
                raw_path = asset.get("path")
                if not isinstance(raw_path, str) or not raw_path.strip():
                    continue
                if Path(raw_path).name.casefold() == "dialogue_a1_norm.wav":
                    candidates.append(raw_path.strip())
        for raw in candidates:
            candidate = _resolve(raw, [manifest_path.parent, *bases])
            if not candidate.is_file():
                continue
            try:
                _size, _file_hash, cached_probe = (
                    load_kdenlive_asset_metadata(candidate)
                )
                duration = (
                    _float_or_none(cached_probe.duration_sec)
                    if cached_probe is not None
                    else None
                )
            except Exception:  # noqa: BLE001 - unreadable wav is a clean skip
                duration = None
            if duration is not None and duration > 0:
                return duration
    return None


def _ass_time_to_centiseconds(raw: str) -> int | None:
    text = str(raw or "").strip().replace(",", ".")
    match = re.fullmatch(
        r"(\d+):(\d{1,2}):(\d{1,2})(?:\.(\d{1,3}))?",
        text,
    )
    if match is None:
        return None
    hours = int(match.group(1))
    minutes = int(match.group(2))
    seconds = int(match.group(3))
    fraction = match.group(4) or ""
    fraction_seconds = (
        int(fraction) / (10 ** len(fraction)) if fraction else 0.0
    )
    total_seconds = hours * 3600 + minutes * 60 + seconds + fraction_seconds
    return int(round(total_seconds * 100))


def _parse_ass_dialogues(text: str) -> list[tuple[int, int, int]]:
    events: list[tuple[int, int, int]] = []
    in_events = False
    fields: list[str] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith(";"):
            continue
        if line.startswith("[") and line.endswith("]"):
            in_events = line.casefold() == "[events]"
            fields = []
            continue
        if not in_events:
            continue
        lower = line.casefold()
        if lower.startswith("format:"):
            fields = [
                item.strip().casefold()
                for item in line.split(":", 1)[1].split(",")
            ]
            continue
        if not lower.startswith("dialogue:"):
            continue
        payload = line.split(":", 1)[1].lstrip()
        if fields:
            parts = payload.split(",", len(fields) - 1)
            if len(parts) < len(fields):
                continue
            mapping = dict(zip(fields, parts, strict=False))
            layer_raw = mapping.get("layer", "0")
            start_raw = mapping.get("start", "")
            end_raw = mapping.get("end", "")
        else:
            parts = payload.split(",", 9)
            if len(parts) < 3:
                continue
            layer_raw, start_raw, end_raw = parts[0], parts[1], parts[2]
        try:
            layer = int(str(layer_raw).strip() or "0")
        except ValueError:
            layer = 0
        start_cs = _ass_time_to_centiseconds(start_raw)
        end_cs = _ass_time_to_centiseconds(end_raw)
        if start_cs is None or end_cs is None:
            continue
        events.append((layer, start_cs, end_cs))
    return events


def _check_subtitle_ass(
    subtitle_path: Path | str | None,
    kdenlive_duration_sec: float | None = None,
    transcript_has_words: bool = False,
) -> dict[str, Any]:
    """Check dialogue overlap and out-of-bounds events in an .ass file."""
    errors: list[str] = []
    warnings: list[str] = []
    result: dict[str, Any] = {
        "checked": False,
        "subtitle_path": "",
        "dialogue_count": 0,
        "overlapping_dialogues_count": 0,
        "out_of_bounds_dialogues_count": 0,
        "ok": True,
        "errors": errors,
        "warnings": warnings,
    }
    if subtitle_path is None or not str(subtitle_path).strip():
        return result
    path = Path(subtitle_path)
    result["subtitle_path"] = str(path)
    if not path.is_file():
        return result
    try:
        raw_text = path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as exc:
        result["checked"] = True
        result["ok"] = False
        result["read_error"] = str(exc)
        errors.append("subtitle_unreadable")
        return result
    events = _parse_ass_dialogues(raw_text)
    result["checked"] = True
    result["dialogue_count"] = len(events)
    by_layer: dict[int, list[tuple[int, int]]] = {}
    for layer, start_cs, end_cs in events:
        by_layer.setdefault(layer, []).append((start_cs, end_cs))
    overlap_count = 0
    for layer_events in by_layer.values():
        ordered = sorted(layer_events, key=lambda item: (item[0], item[1]))
        prev_end_cs: int | None = None
        for start_cs, end_cs in ordered:
            if prev_end_cs is not None and start_cs < prev_end_cs:
                overlap_count += 1
            if prev_end_cs is None or end_cs > prev_end_cs:
                prev_end_cs = end_cs
    result["overlapping_dialogues_count"] = overlap_count
    if overlap_count:
        errors.append("subtitle_overlap_detected")
    bounds_count = 0
    if kdenlive_duration_sec is not None:
        limit_cs = (float(kdenlive_duration_sec) + 0.5) * 100.0
        bounds_count = sum(
            1 for _layer, _start_cs, end_cs in events if end_cs > limit_cs + 1e-9
        )
    result["out_of_bounds_dialogues_count"] = bounds_count
    if bounds_count:
        warnings.append("subtitle_exceeds_timeline")
    if not events and transcript_has_words:
        warnings.append("subtitle_empty_with_speech")
    result["ok"] = not errors
    return result


def _transcript_has_words(
    job: dict[str, Any],
    bases: list[Path],
) -> bool:
    raw = str(job.get("edited_transcript_path") or "").strip()
    if not raw:
        return False
    transcript_path = _resolve(raw, bases)
    if not transcript_path.is_file():
        return False
    try:
        payload = _load_json_object(transcript_path)
    except (OSError, ValueError, json.JSONDecodeError):
        return False
    raw_words = payload.get("words")
    if isinstance(raw_words, list):
        for word in raw_words:
            if isinstance(word, dict):
                text = word.get("word") or word.get("text")
            else:
                text = word
            if str(text or "").strip():
                return True
    sentences = payload.get("sentences")
    if isinstance(sentences, list):
        for sentence in sentences:
            if not isinstance(sentence, dict):
                continue
            sentence_words = sentence.get("words")
            if isinstance(sentence_words, list) and sentence_words:
                return True
            if str(sentence.get("text") or "").strip():
                return True
    text = payload.get("text")
    return isinstance(text, str) and bool(text.strip())


def _music_coverage_ratio(
    manifests: list[tuple[str, Path, dict[str, Any]]],
    kdenlive_duration_sec: float | None,
) -> float | None:
    if kdenlive_duration_sec is None or kdenlive_duration_sec <= 0:
        return None
    intervals: list[tuple[float, float]] = []
    for stage, _manifest_path, payload in manifests:
        if stage != "audio" or not isinstance(payload, dict):
            continue
        assets = payload.get("assets")
        if not isinstance(assets, list):
            continue
        for asset in assets:
            if not isinstance(asset, dict):
                continue
            if str(asset.get("kind") or "") != "music":
                continue
            if asset.get("approved") is False:
                continue
            try:
                start = float(asset.get("start_sec") or 0.0)
                end = float(asset.get("end_sec") or 0.0)
            except (TypeError, ValueError):
                continue
            if not math.isfinite(start) or not math.isfinite(end):
                continue
            start = max(0.0, start)
            end = min(kdenlive_duration_sec, end)
            if end > start:
                intervals.append((start, end))
    if not intervals:
        return None
    intervals.sort()
    merged: list[tuple[float, float]] = []
    for start, end in intervals:
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    covered = sum(end - start for start, end in merged)
    return max(0.0, min(1.0, covered / kdenlive_duration_sec))


def _path_identity(raw: str, bases: list[Path]) -> str:
    cleaned = str(raw or "").strip()
    if not cleaned:
        return ""
    if cleaned.startswith("file://"):
        local = _resource_local_path(cleaned, bases[0] if bases else Path("."))
        if local is None:
            return ""
    elif cleaned.startswith(("/", "\\")):
        local = Path(cleaned).expanduser()
    else:
        relative = Path(cleaned).expanduser()
        if relative.is_absolute():
            local = relative
        else:
            candidates = [
                Path(base) / relative
                for base in bases
                if str(base).strip()
            ]
            local = next(
                (candidate for candidate in candidates if candidate.is_file()),
                candidates[0] if candidates else relative,
            )
    try:
        resolved = local.resolve()
    except OSError:
        resolved = local
    return os.path.normcase(str(resolved))


def _playlist_entry_at_zero(playlist: ET.Element) -> ET.Element | None:
    for child in list(playlist):
        if child.tag == "property":
            continue
        if child.tag == "blank":
            length = str(child.get("length") or "").strip()
            if length and length not in {
                "00:00:00.000",
                "00:00:00.00",
                "00:00:00",
                "0",
            }:
                return None
            continue
        if child.tag == "entry":
            return child
    return None


def _payload_declares_full_broll(payload: object) -> bool:
    if not isinstance(payload, dict):
        return False
    if payload.get("allow_v2_at_zero") is True:
        return True
    if payload.get("full_cover") is True or payload.get("hide_v1") is True:
        return True
    for key in ("coverage_mode", "broll_coverage_mode", "coverage"):
        raw = payload.get(key)
        if not isinstance(raw, str):
            continue
        normalized = raw.strip().lower().replace("-", "_")
        if normalized in {
            "full",
            "full_cover",
            "fullcover",
            "full_coverage",
            "100_broll",
            "100broll",
        }:
            return True
    return False


def _json_declares_full_broll(path: Path) -> bool:
    try:
        if not path.is_file() or path.stat().st_size > 2_000_000:
            return False
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return False
    if _payload_declares_full_broll(payload):
        return True
    if not isinstance(payload, dict):
        return False
    for key in ("meta", "recipe", "plan", "broll", "config", "settings"):
        nested = payload.get(key)
        if _payload_declares_full_broll(nested):
            return True
    return False


def _text_declares_full_broll(path: Path) -> bool:
    try:
        if not path.is_file() or path.stat().st_size > 500_000:
            return False
        text = path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError):
        return False
    if re.search(
        r'"?(?:broll_)?coverage_mode"?\s*[:=]\s*"?(?:full|full_cover|'
        r'full_coverage|100_broll)"?',
        text,
        re.IGNORECASE,
    ):
        return True
    if re.search(
        r'"?coverage_mode"?\s*[:=]\s*"?(?:full|full_cover|full_coverage|'
        r'100_broll)"?',
        text,
        re.IGNORECASE,
    ):
        return True
    return bool(
        re.search(
            r'"allow_v2_at_zero"\s*:\s*true',
            text,
            re.IGNORECASE,
        )
    )


def _declares_full_broll_coverage(
    job: dict[str, Any],
    manifests: list[tuple[str, Path, dict[str, Any]]],
    bases: list[Path],
) -> bool:
    for payload in (job, job.get("meta")):
        if _payload_declares_full_broll(payload):
            return True
    profile_name = job.get("channel_profile")
    if isinstance(profile_name, str) and profile_name.strip():
        try:
            from .profiles import load_channel_profile

            search_from = next((base for base in bases if base.is_dir()), None)
            profile = load_channel_profile(
                profile_name.strip(),
                search_from=search_from,
            )
            if (
                str(profile.broll_coverage_mode) == "full_cover"
                or bool(profile.hide_v1)
            ):
                return True
        except Exception:  # noqa: BLE001 - unknown profile is non-blocking
            pass
    for _stage, _manifest_path, payload in manifests:
        if _payload_declares_full_broll(payload):
            return True
        if isinstance(payload, dict):
            for key in ("meta", "recipe", "plan", "broll", "config"):
                if _payload_declares_full_broll(payload.get(key)):
                    return True
    candidate_names = (
        "recipe.json",
        "recipe_spec.json",
        "recipe.md",
        "channel_profile.json",
        "project.json",
        "edit_plan.json",
        "plan.json",
        "studio_state.json",
        "showcase_report.json",
        "run_summary.json",
    )
    seen: set[Path] = set()
    for base in bases[:2]:
        for name in candidate_names:
            candidate = base / name
            if candidate in seen:
                continue
            seen.add(candidate)
            if candidate.suffix.lower() == ".md":
                if _text_declares_full_broll(candidate):
                    return True
            elif _json_declares_full_broll(candidate):
                return True
        if base.is_dir():
            for candidate in sorted(base.glob("recipe*.md"))[:4]:
                if candidate in seen:
                    continue
                seen.add(candidate)
                if _text_declares_full_broll(candidate):
                    return True
    return False


def _unplanned_v2_overlay_at_zero(
    *,
    root: ET.Element | None,
    job: dict[str, Any],
    manifests: list[tuple[str, Path, dict[str, Any]]],
    bases: list[Path],
) -> bool:
    if _declares_full_broll_coverage(job, manifests, bases):
        return False
    allowed_paths: set[str] = set()
    shorts_stage_has_assets = False
    for stage, manifest_path, payload in manifests:
        if (
            stage not in {"broll", "shorts", "motion"}
            or not isinstance(payload, dict)
        ):
            continue
        assets = payload.get("assets")
        if not isinstance(assets, list):
            continue
        if stage == "shorts" and assets:
            shorts_stage_has_assets = True
        for asset in assets:
            if not isinstance(asset, dict):
                continue
            raw_path = asset.get("path")
            if isinstance(raw_path, str) and raw_path.strip():
                identity = _path_identity(
                    raw_path,
                    [manifest_path.parent, *bases],
                )
                if identity:
                    allowed_paths.add(identity)
    raw_inputs = job.get("inputs")
    if isinstance(raw_inputs, list):
        for item in raw_inputs:
            if not isinstance(item, dict):
                continue
            if str(item.get("role") or "") != "screen":
                continue
            raw_path = item.get("path")
            if isinstance(raw_path, str) and raw_path.strip():
                identity = _path_identity(raw_path, bases)
                if identity:
                    allowed_paths.add(identity)

    raw_base = str(job.get("base_timeline_path") or "")
    base_path: Path | None = None
    base_payload: dict[str, Any] = {}
    if raw_base:
        candidate_base = _resolve(raw_base, bases)
        if candidate_base.is_file():
            base_path = candidate_base
            try:
                loaded_base = _load_json_object(candidate_base)
            except (OSError, ValueError, json.JSONDecodeError):
                loaded_base = {}
            if isinstance(loaded_base, dict):
                base_payload = loaded_base
    base_assets = base_payload.get("assets")
    asset_paths: dict[str, str] = {}
    if isinstance(base_assets, list):
        for asset in base_assets:
            if not isinstance(asset, dict):
                continue
            asset_id = str(asset.get("asset_id") or "")
            raw_path = str(asset.get("path") or "")
            if asset_id and raw_path:
                asset_paths[asset_id] = raw_path
    completed_stages = job.get("completed_stages")
    shorts_completed = isinstance(completed_stages, list) and any(
        str(stage) == "shorts" for stage in completed_stages
    )
    shorts_portrait_job = (
        str(job.get("aspect_preset") or "") == "portrait_9_16"
    )
    if (
        base_path is not None
        and shorts_completed
        and shorts_portrait_job
        and not shorts_stage_has_assets
    ):
        tracks = base_payload.get("tracks")
        if isinstance(tracks, list):
            for track in tracks:
                if not isinstance(track, dict):
                    continue
                if str(track.get("kind") or "") != "video":
                    continue
                if str(track.get("name") or "") == "V1":
                    continue
                clips = track.get("clips")
                if not isinstance(clips, list):
                    continue
                for clip in clips:
                    if not isinstance(clip, dict):
                        continue
                    raw_path = asset_paths.get(
                        str(clip.get("asset_id") or ""),
                        "",
                    )
                    if not raw_path:
                        continue
                    identity = _path_identity(
                        raw_path,
                        [base_path.parent, *bases],
                    )
                    if identity:
                        allowed_paths.add(identity)

    def _allowed(raw: str, extra_bases: list[Path]) -> bool:
        if not raw.strip():
            return True
        identity = _path_identity(raw, [*extra_bases, *bases])
        return identity in allowed_paths

    if root is not None:
        resources = _producer_resources(root)
        playlists = {
            str(playlist.get("id") or ""): playlist
            for playlist in root.findall("playlist")
        }
        video_track_tracks: list[list[ET.Element]] = []
        for tractor in root.findall("tractor"):
            track_elements = tractor.findall("track")
            if not track_elements:
                continue
            if _property_text(tractor, "kdenlive:audio_track") == "1":
                continue
            if _property_text(tractor, "kdenlive:projectTractor") == "1":
                continue
            if not any(track.get("hide") for track in track_elements):
                continue
            video_track_tracks.append(track_elements)
        for track_elements in video_track_tracks[1:]:
            for track_element in track_elements:
                playlist = playlists.get(track_element.get("producer") or "")
                if playlist is None:
                    continue
                entry = _playlist_entry_at_zero(playlist)
                if entry is None:
                    continue
                producer_id = entry.get("producer") or ""
                resource = resources.get(producer_id) or ""
                if not resource.strip():
                    continue
                if not _allowed(resource, []):
                    return True

    if base_path is not None:
        tracks = base_payload.get("tracks")
        if isinstance(tracks, list):
            for track in tracks:
                if not isinstance(track, dict):
                    continue
                if str(track.get("kind") or "") != "video":
                    continue
                if str(track.get("name") or "") == "V1":
                    continue
                clips = track.get("clips")
                if not isinstance(clips, list):
                    continue
                for clip in clips:
                    if not isinstance(clip, dict):
                        continue
                    try:
                        timeline_in = int(
                            clip.get("timeline_in_frame") or 0
                        )
                    except (TypeError, ValueError):
                        continue
                    if timeline_in != 0:
                        continue
                    raw_path = asset_paths.get(
                        str(clip.get("asset_id") or ""),
                        "",
                    )
                    if not raw_path:
                        continue
                    if not _allowed(raw_path, [base_path.parent]):
                        return True
    return False


def _check_timeline_sync(
    kdenlive_report: dict[str, Any] | None,
    job: dict[str, Any],
    job_path: Path,
    manifests: list[tuple[str, Path, dict[str, Any]]],
    *,
    root: ET.Element | None = None,
    kdenlive_path: Path | None = None,
    bases: list[Path] | None = None,
) -> dict[str, Any]:
    """Deterministic sync gates for V1/A1, dialogue WAV and music beds."""
    job_path = Path(job_path)
    project_root = resolve_project_root(job_path)
    resolved_bases = (
        list(bases)
        if bases is not None
        else [
            project_root,
            job_path.parent,
            *([kdenlive_path.parent] if kdenlive_path is not None else []),
        ]
    )
    if kdenlive_path is not None and kdenlive_path.parent not in resolved_bases:
        resolved_bases.append(kdenlive_path.parent)
    job_dict = job if isinstance(job, dict) else {}
    sync_errors: list[str] = []
    sync_warnings: list[str] = []

    kdenlive_duration_sec = _kdenlive_duration_seconds(
        kdenlive_report,
        job_dict,
        job_path,
        resolved_bases,
    )
    transcript_duration_sec = _timeline_transcript_duration(
        job_dict,
        resolved_bases,
    )
    timeline_transcript_sync_ok = True
    if (
        kdenlive_duration_sec is not None
        and transcript_duration_sec is not None
        and transcript_duration_sec > 0
    ):
        tolerance = max(
            _TRANSCRIPT_MIN_TOLERANCE_SEC,
            _TRANSCRIPT_TOLERANCE_RATIO * transcript_duration_sec,
        )
        if abs(kdenlive_duration_sec - transcript_duration_sec) > tolerance:
            timeline_transcript_sync_ok = False
            sync_errors.append("v1_transcript_duration_mismatch")

    dialogue_duration_sec = _dialogue_a1_duration_seconds(
        manifests,
        resolved_bases,
    )
    dialogue_duration_sync_ok = True
    if (
        kdenlive_duration_sec is not None
        and dialogue_duration_sec is not None
        and abs(kdenlive_duration_sec - dialogue_duration_sec)
        > _DIALOGUE_DURATION_TOLERANCE_SEC
    ):
        dialogue_duration_sync_ok = False
        sync_errors.append("dialogue_duration_mismatch")

    music_coverage_ratio = _music_coverage_ratio(
        manifests,
        kdenlive_duration_sec,
    )
    music_coverage_ok = True
    if music_coverage_ratio is not None and (
        music_coverage_ratio < _MUSIC_COVERAGE_MIN_RATIO
    ):
        music_coverage_ok = False
        sync_warnings.append(
            "music_coverage_incomplete:"
            f"{music_coverage_ratio * 100:.1f}%"
        )

    unplanned_v2_at_zero = _unplanned_v2_overlay_at_zero(
        root=root,
        job=job_dict,
        manifests=manifests,
        bases=resolved_bases,
    )
    if unplanned_v2_at_zero:
        sync_warnings.append("unplanned_v2_overlay_at_zero")

    return {
        "kdenlive_duration_sec": (
            round(kdenlive_duration_sec, 6)
            if kdenlive_duration_sec is not None
            else None
        ),
        "transcript_duration_sec": transcript_duration_sec,
        "dialogue_duration_sec": (
            round(dialogue_duration_sec, 6)
            if dialogue_duration_sec is not None
            else None
        ),
        "music_coverage_ratio": music_coverage_ratio,
        "timeline_transcript_sync_ok": timeline_transcript_sync_ok,
        "dialogue_duration_sync_ok": dialogue_duration_sync_ok,
        "music_coverage_ok": music_coverage_ok,
        "unplanned_v2_overlay_at_zero": unplanned_v2_at_zero,
        "unplanned_v2_at_zero": unplanned_v2_at_zero,
        "sync_errors": sync_errors,
        "sync_warnings": sync_warnings,
    }


def _pre_finalize_time_seconds(raw: Any, fps: float) -> float | None:
    text = str(raw or "").strip()
    if not text:
        return None
    if re.fullmatch(r"[+-]?\d+(?:\.\d+)?", text):
        try:
            number = float(text)
        except ValueError:
            return None
        return number if math.isfinite(number) else None
    frames = _parse_mlt_timecode_frames(text, fps)
    if frames is None:
        return None
    return frames / fps if fps > 0.0 else None


def _pre_finalize_safe_area_comments(root: ET.Element) -> list[str]:
    comments: list[str] = []
    seen: set[str] = set()
    for element in root.iter():
        for prop in element.findall("property"):
            if prop.get("name") != "kdenlive:sequenceproperties.guides":
                continue
            raw = (prop.text or "").strip()
            if not raw:
                continue
            try:
                guides = json.loads(raw)
            except (TypeError, ValueError):
                continue
            if not isinstance(guides, list):
                continue
            for guide in guides:
                if not isinstance(guide, dict):
                    continue
                comment = str(guide.get("comment") or "").strip()
                if "safe_area" not in comment or comment in seen:
                    continue
                seen.add(comment)
                comments.append(comment)
    return comments


def _pre_finalize_orientation_errors(
    root: ET.Element,
    kdenlive: Path,
) -> list[str]:
    profile = root.find("profile")
    if profile is None:
        return []
    try:
        width = int(profile.get("width") or 0)
        height = int(profile.get("height") or 0)
    except (TypeError, ValueError):
        return []
    if width <= 0 or height <= 0:
        return []
    lowered_hint = f"{kdenlive} {kdenlive.name}".casefold()
    reasons: list[str] = []
    if "16x9" in lowered_hint and width < height:
        reasons.append(
            f"nome indica 16x9 mas profile é {width}x{height}"
        )
    if "9x16" in lowered_hint and width > height:
        reasons.append(
            f"nome indica 9x16 mas profile é {width}x{height}"
        )
    expected_aspect = (
        "landscape_16_9"
        if width > height
        else "portrait_9_16"
        if height > width
        else "square_1_1"
    )
    expected_margins: tuple[int, int, int, int] | None = None
    try:
        safe_spec = safe_area_for(expected_aspect)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        safe_spec = None
    if safe_spec is not None:
        expected_margins = (
            int(safe_spec.top_px),
            int(safe_spec.bottom_px),
            int(safe_spec.left_px),
            int(safe_spec.right_px),
        )
    for comment in _pre_finalize_safe_area_comments(root):
        match = re.search(
            r"safe_area\s+(\S+)(?:\s+(\d+)\s*/\s*(\d+)\s*/\s*(\d+)\s*/\s*(\d+))?",
            comment,
        )
        if match is None:
            continue
        guide_aspect = match.group(1)
        if guide_aspect != expected_aspect:
            reasons.append(
                f"safe_area {guide_aspect} diverge do profile "
                f"{width}x{height} ({expected_aspect})"
            )
        if match.group(2) is not None and expected_margins is not None:
            actual_margins = tuple(
                int(match.group(index)) for index in range(2, 6)
            )
            if actual_margins != expected_margins:
                reasons.append(
                    f"safe_area {actual_margins} diverge de "
                    f"{expected_margins} para {expected_aspect}"
                )
    if not reasons:
        return []
    return ["orientation_mismatch: " + "; ".join(reasons)]


def _pre_finalize_entry_exceeds_errors(
    root: ET.Element,
    fps: float,
) -> list[str]:
    producer_map: dict[str, ET.Element] = {}
    for tag in ("chain", "producer"):
        for element in root.iter(tag):
            element_id = str(element.get("id") or "")
            if element_id and element_id not in producer_map:
                producer_map[element_id] = element
    if not producer_map:
        return []
    errors: set[str] = set()
    for entry in root.iter("entry"):
        producer_id = str(entry.get("producer") or "")
        producer = producer_map.get(producer_id)
        if producer is None:
            continue
        entry_out_raw = str(entry.get("out") or "").strip()
        if not entry_out_raw:
            continue
        producer_out_raw = str(producer.get("out") or "").strip()
        if producer_out_raw:
            entry_out = _pre_finalize_time_seconds(entry_out_raw, fps)
            producer_out = _pre_finalize_time_seconds(producer_out_raw, fps)
            if (
                entry_out is not None
                and producer_out is not None
                and entry_out > producer_out + 1e-6
            ):
                errors.add(
                    "entry_exceeds_producer_out:"
                    f"producer={producer_id}:"
                    f"entry_out={entry_out_raw}:"
                    f"producer_out={producer_out_raw}"
                )
            continue
        length_frames = _producer_length_frames(producer, fps)
        entry_out_frames = _parse_mlt_timecode_frames(entry_out_raw, fps)
        if (
            length_frames is not None
            and entry_out_frames is not None
            and entry_out_frames >= length_frames
        ):
            errors.add(
                "entry_exceeds_producer_out:"
                f"producer={producer_id}:"
                f"entry_out={entry_out_raw}:"
                f"length_frames={length_frames}"
            )
    return sorted(errors)


def _pre_finalize_v4_pip_errors(
    root: ET.Element,
) -> tuple[list[str], list[str]]:
    elements_by_id: dict[str, ET.Element] = {}
    for tag in ("tractor", "playlist", "chain", "producer"):
        for element in root.iter(tag):
            element_id = str(element.get("id") or "")
            if element_id and element_id not in elements_by_id:
                elements_by_id[element_id] = element
    pip_tractors: list[ET.Element] = []
    for tractor in root.iter("tractor"):
        name = _property_text(tractor, "kdenlive:track_name").strip().casefold()
        if not name:
            continue
        is_pip_name = (
            ("pip" in name and ("v4" in name or name.startswith("pip")))
            or (name.startswith("v4") and "motion" not in name and "mograph" not in name)
        )
        if is_pip_name:
            pip_tractors.append(tractor)
    fade_errors: set[str] = set()
    crop_errors: set[str] = set()
    for tractor in pip_tractors:
        track_id = str(tractor.get("id") or "v4_pip")
        playlists: list[ET.Element] = []
        for track in tractor.findall("track"):
            target_id = str(track.get("producer") or "")
            target = elements_by_id.get(target_id)
            if target is None:
                continue
            if target.tag == "playlist":
                playlists.append(target)
            elif target.tag == "tractor":
                for nested_track in target.findall("track"):
                    nested = elements_by_id.get(str(nested_track.get("producer") or ""))
                    if nested is not None and nested.tag == "playlist":
                        playlists.append(nested)
        entries: list[ET.Element] = []
        for playlist in playlists:
            entries.extend(playlist.findall("entry"))
        if not entries:
            continue
        missing_crop_entries = 0
        for entry in entries:
            filters = entry.findall("filter")
            identities: list[tuple[str, str]] = []
            for filter_element in filters:
                service = _xml_filter_property(filter_element, "mlt_service").strip().casefold()
                kdenlive_id = _xml_filter_property(filter_element, "kdenlive_id").strip().casefold()
                identity = kdenlive_id or service
                identities.append((identity, service))
            fade_index: int | None = None
            fade_id = ""
            drawbox_index: int | None = None
            drawbox_id = ""
            has_crop = False
            for index, (identity, service) in enumerate(identities):
                if identity in {"fade_from_black", "fade_to_black"} and fade_index is None:
                    fade_index = index
                    fade_id = identity
                if (
                    identity == "avfilter.drawbox" or service == "avfilter.drawbox"
                ) and drawbox_index is None:
                    drawbox_index = index
                    drawbox_id = identity or service
                if identity in {"avfilter.crop", "crop"} or "avfilter.crop" in service:
                    has_crop = True
            if (
                fade_index is not None
                and drawbox_index is not None
                and fade_index < drawbox_index
            ):
                fade_errors.add(
                    "pip_fade_before_drawbox:"
                    f"track={track_id}:filter={fade_id}:before={drawbox_id}"
                )
            if not has_crop:
                missing_crop_entries += 1
        if missing_crop_entries > 0:
            crop_errors.add(
                f"v4_crop_missing:track={track_id}:entries={missing_crop_entries}"
            )
    return sorted(fade_errors), sorted(crop_errors)


def validate_pre_finalize(
    kdenlive_path: Path | str,
    job_state: Path | str | dict[str, Any] | Any | None = None,
    *,
    output_dir: Path | str | None = None,
    parsed_root: ET.Element | None = None,
) -> dict[str, Any]:
    """Fast pure XML/JSON structural validation before QA sheet/thumbnails.

    Checks ``orientation_mismatch``, ``entry_exceeds_producer_out``,
    ``pip_fade_before_drawbox``, ``v4_crop_missing`` and spatial
    collisions without invoking FFmpeg or melt. Never raises for
    validation failures; returns ``ok=False`` and ``errors`` instead.
    """
    kdenlive = Path(kdenlive_path).expanduser()
    try:
        kdenlive = kdenlive.resolve()
    except OSError:
        pass
    errors: list[str] = []
    warnings: list[str] = []
    checks: dict[str, list[str]] = {
        "orientation_mismatch": [],
        "entry_exceeds_producer_out": [],
        "pip_fade_before_drawbox": [],
        "v4_crop_missing": [],
        "spatial_collisions": [],
    }
    job: dict[str, Any] = {}
    job_path: Path | None = None
    if hasattr(job_state, "model_dump"):
        try:
            dumped = job_state.model_dump(mode="json")
        except TypeError:
            dumped = job_state.model_dump()
        if isinstance(dumped, dict):
            job = dumped
    elif isinstance(job_state, dict):
        job = dict(job_state)
    elif job_state is not None and str(job_state).strip():
        candidate = Path(job_state).expanduser()
        try:
            candidate = candidate.resolve()
        except OSError:
            pass
        job_path = candidate
        try:
            job = _load_json_object(candidate)
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            errors.append(f"job_state_unreadable: {exc}")
    root = parsed_root
    if root is None:
        if not kdenlive.is_file():
            errors.append(f"kdenlive_missing: {kdenlive}")
        else:
            try:
                root = ET.parse(kdenlive).getroot()
            except (ET.ParseError, OSError) as exc:
                errors.append(f"invalid_kdenlive_xml: {exc}")
                root = None
    if root is not None:
        checks["orientation_mismatch"] = _pre_finalize_orientation_errors(
            root,
            kdenlive,
        )
        fps = _profile_fps(root)
        checks["entry_exceeds_producer_out"] = _pre_finalize_entry_exceeds_errors(
            root,
            fps,
        )
        (
            checks["pip_fade_before_drawbox"],
            checks["v4_crop_missing"],
        ) = _pre_finalize_v4_pip_errors(root)
        bases: list[Path] = []
        if job_path is not None:
            bases.extend([resolve_project_root(job_path), job_path.parent])
        bases.append(kdenlive.parent)
        if output_dir is not None and str(output_dir).strip():
            bases.append(Path(output_dir).expanduser().resolve())
        bases = list(dict.fromkeys(bases))
        try:
            collisions = check_spatial_collisions(
                job if job else job_state,
                root,
                bases=bases,
            )
        except Exception as exc:  # noqa: BLE001 - structural check stays fail-closed
            collisions = [f"spatial_collision_check_failed:{type(exc).__name__}"]
        checks["spatial_collisions"] = list(collisions)
        if collisions:
            warnings.extend(collisions)
    for key in (
        "orientation_mismatch",
        "entry_exceeds_producer_out",
        "pip_fade_before_drawbox",
        "v4_crop_missing",
    ):
        errors.extend(checks[key])
    errors.extend(checks["spatial_collisions"])
    return {
        "ok": not errors,
        "kdenlive_path": str(kdenlive),
        "job_state_path": str(job_path) if job_path is not None else "",
        "errors": errors,
        "warnings": warnings,
        "checks": checks,
        "orientation_mismatch": list(checks["orientation_mismatch"]),
        "entry_exceeds_producer_out": list(checks["entry_exceeds_producer_out"]),
        "pip_fade_before_drawbox": list(checks["pip_fade_before_drawbox"]),
        "v4_crop_missing": list(checks["v4_crop_missing"]),
        "spatial_collisions": list(checks["spatial_collisions"]),
    }

def validate_final_project(
    kdenlive_path: Path,
    job_state_path: Path,
    *,
    output_dir: Path | None = None,
    require_zero_mp4: bool = True,
    write_reports: bool = True,
    strict_editorial: bool = False,
    parsed_root: ET.Element | None = None,
    precomputed_kdenlive_report: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Validate a final cumulative project and (optionally) write reports.

    Never raises for validation failures: every failed check is
    reported in the returned dict with ``ok=False`` plus ``errors``.
    ``parsed_root`` and ``precomputed_kdenlive_report`` allow callers
    that already validated the same ``.kdenlive`` to reuse the parse
    and the validation report without re-reading the XML.
    """
    kdenlive = Path(kdenlive_path).expanduser().resolve()
    job_path = Path(job_state_path).expanduser().resolve()
    out_dir = Path(output_dir).expanduser().resolve() if output_dir is not None else kdenlive.parent
    errors: list[str] = []
    warnings: list[str] = []

    job: dict[str, Any] = {}
    job_ok = True
    try:
        job = _load_json_object(job_path)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        job_ok = False
        errors.append(f"job_state_unreadable: {exc}")

    project_root = resolve_project_root(job_path)

    root: ET.Element | None = parsed_root
    if root is None and kdenlive.is_file():
        try:
            root = ET.parse(kdenlive).getroot()
        except (ET.ParseError, OSError) as exc:
            errors.append(f"invalid_kdenlive_xml: {exc}")
            root = None

    kdenlive_report: dict[str, Any] | None = None
    kdenlive_ok = True
    if isinstance(precomputed_kdenlive_report, dict):
        kdenlive_report = dict(precomputed_kdenlive_report)
        if kdenlive_report.get("ok") is not True:
            kdenlive_ok = False
            errors.append("kdenlive_validation_failed")
    else:
        try:
            kdenlive_report = validate_kdenlive_file(kdenlive, parsed_root=root)
            if kdenlive_report.get("ok") is not True:
                kdenlive_ok = False
                errors.append("kdenlive_validation_failed")
        except (OSError, ValueError) as exc:
            kdenlive_ok = False
            errors.append(f"invalid_kdenlive_file: {exc}")

    bad_filters = _count_bad_user_filters(root)
    internal_added_ok = bad_filters == 0
    if not internal_added_ok:
        errors.append(
            "user_filters_with_internal_added_237: "
            f"{bad_filters if bad_filters >= 0 else 'unparseable'}"
        )
    producer_integrity_errors = _xml_resource_integrity_errors(
        root,
        kdenlive.parent,
    )
    resource_integrity_ok = not producer_integrity_errors
    errors.extend(producer_integrity_errors)
    av_duration_errors = _av_duration_drift_errors(root)
    av_sync_ok = not av_duration_errors
    errors.extend(av_duration_errors)

    subtitle_file = ""
    if kdenlive_report is not None:
        subtitle_file = str(kdenlive_report.get("subtitle_file") or "")

    missing: list[str] = []
    checked = 0
    for local in _xml_referenced_paths(root, kdenlive.parent, subtitle_file):
        checked += 1
        if not local.is_file():
            missing.append(str(local))

    manifests: list[tuple[str, Path, dict[str, Any]]] = []
    raw_manifests = job.get("manifests")
    manifest_map: dict[str, str] = (
        {str(k): str(v) for k, v in raw_manifests.items()}
        if isinstance(raw_manifests, dict)
        else {}
    )
    audio_manifest_declared = "audio" in manifest_map
    referenced_mp4: set[Path] = set()
    motion_mp4_names: set[str] = set()
    for stage, raw_path in manifest_map.items():
        manifest_path = _resolve(raw_path, [project_root, job_path.parent])
        checked += 1
        if not manifest_path.is_file():
            missing.append(str(manifest_path))
            errors.append(f"manifest_missing: {stage}: {manifest_path}")
            continue
        try:
            payload = _load_json_object(manifest_path)
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            errors.append(f"manifest_unreadable: {stage}: {exc}")
            continue
        manifests.append((stage, manifest_path, payload))
        if stage == "motion":
            for _asset in payload.get("assets") or []:
                if isinstance(_asset, dict):
                    _raw = str(_asset.get("path") or "")
                    if _raw.casefold().endswith(".mp4"):
                        motion_mp4_names.add(os.path.normcase(Path(_raw).name))
        for raw_ref, candidates in _manifest_asset_paths(
            stage,
            payload,
            manifest_path.parent,
            [
                project_root,
                job_path.parent,
                kdenlive.parent,
                out_dir,
            ],
        ):
            checked += 1
            for candidate in candidates:
                if candidate.suffix.lower() == ".mp4":
                    referenced_mp4.add(candidate.resolve())
            if not any(candidate.is_file() for candidate in candidates):
                missing.append(raw_ref)
    files_ok = not missing
    if missing:
        errors.append(f"missing_referenced_files: {len(missing)}")

    source_video = str(job.get("source_video") or "")
    declared_input_identities: set[str] = set()
    input_bases = [project_root, job_path.parent, kdenlive.parent, out_dir]
    if source_video:
        identity = _path_identity(source_video, input_bases)
        if identity:
            declared_input_identities.add(identity)
    raw_job_inputs = job.get("inputs")
    if isinstance(raw_job_inputs, list):
        for item in raw_job_inputs:
            if not isinstance(item, dict):
                continue
            raw_input_path = str(item.get("path") or "").strip()
            if not raw_input_path:
                continue
            identity = _path_identity(raw_input_path, input_bases)
            if identity:
                declared_input_identities.add(identity)
    input_mp4_copies: list[str] = []
    unexpected_render_mp4s: list[str] = []
    if out_dir.is_dir():
        for candidate in sorted(out_dir.rglob("*")):
            if candidate.suffix.lower() != ".mp4" or not candidate.is_file():
                continue
            try:
                rel_parts = candidate.relative_to(out_dir).parts
            except ValueError:
                rel_parts = ()
            candidate_identity = _path_identity(str(candidate), [out_dir])
            if candidate_identity and candidate_identity in declared_input_identities:
                try:
                    input_mp4_copies.append(
                        candidate.relative_to(out_dir).as_posix()
                    )
                except ValueError:
                    input_mp4_copies.append(str(candidate))
                continue
            if candidate.resolve() in referenced_mp4:
                continue
            if os.path.normcase(candidate.name) in motion_mp4_names:
                continue
            if rel_parts[:1] in {
                ("broll_pool",),
                ("broll_source_slices",),
                ("audio_pool",),
                ("cache",),
            } or rel_parts[:2] in {
                ("assets", "broll"),
                ("assets", "motion"),
            }:
                continue
            try:
                unexpected_render_mp4s.append(
                    candidate.relative_to(out_dir).as_posix()
                )
            except ValueError:
                unexpected_render_mp4s.append(str(candidate))
    mp4_files = list(unexpected_render_mp4s)
    mp4_ok = not require_zero_mp4 or not unexpected_render_mp4s
    if not mp4_ok:
        errors.append(
            f"unexpected_mp4_files: {len(unexpected_render_mp4s)}"
        )

    if audio_manifest_declared and not any(
        stage == "audio" for stage, _path, _payload in manifests
    ):
        audio_check = "missing"
        _ignored_check, audio = _audio_summary(manifests)
    else:
        audio_check, audio = _audio_summary(manifests)
    if audio_check == "missing":
        warnings.append("audio manifest declared but missing/unreadable")

    catalogs = _load_catalogs([project_root, job_path.parent, kdenlive.parent, out_dir])
    attributions, incomplete = _collect_attributions(
        manifests,
        catalogs,
        [project_root, job_path.parent, kdenlive.parent, out_dir],
    )
    video_track_roles: dict[str, str] = {}
    video_track_count = (
        int(kdenlive_report.get("video_tracks") or 0) if kdenlive_report is not None else 0
    )
    _video_track_clips = _video_track_clip_counts(root)
    if video_track_count <= 0 and _video_track_clips:
        video_track_count = len(_video_track_clips)
    _z_by_band: dict[str, bool] = {}
    for _stage, _mpath, _payload in manifests:
        _assets = _payload.get("assets")
        if not isinstance(_assets, list):
            continue
        for _asset in _assets:
            if not isinstance(_asset, dict):
                continue
            try:
                _z = int(_asset.get("z_hint", 10))
            except (TypeError, ValueError):
                continue
            if 1 <= _z <= 14:
                _z_by_band["V2"] = True
            elif 15 <= _z <= 25:
                _z_by_band["V3"] = True
            if _z >= 30 and str(_asset.get("kind") or "") in {
                "video",
                "image",
                "card",
            }:
                _z_by_band["V4"] = True
    if video_track_count > 0:
        video_track_roles["V1"] = "source"
    for _track_number in range(2, video_track_count + 1):
        _track_key = f"V{_track_number}"
        if _track_key == "V2":
            video_track_roles[_track_key] = "broll" if _z_by_band.get("V2") else "unused"
        elif _track_key == "V3":
            video_track_roles[_track_key] = "graphics" if _z_by_band.get("V3") else "unused"
        elif _track_key == "V4":
            _has_v4_clips = len(_video_track_clips) >= 4 and _video_track_clips[3] > 0
            video_track_roles[_track_key] = (
                "presenter_matte" if (_z_by_band.get("V4") or _has_v4_clips) else "unused"
            )
        else:
            video_track_roles[_track_key] = "unused"
    if _z_by_band.get("V2"):
        video_track_roles["V2"] = "broll"
    if _z_by_band.get("V3"):
        video_track_roles["V3"] = "graphics"
    _v4_has_clips = len(_video_track_clips) >= 4 and _video_track_clips[3] > 0
    video_track_roles["V4"] = (
        "presenter_matte" if (_z_by_band.get("V4") or _v4_has_clips) else "unused"
    )
    if incomplete:
        warnings.append("incomplete_attributions: " + ", ".join(incomplete))
    _editorial_bases = [
        project_root,
        job_path.parent,
        kdenlive.parent,
        out_dir,
    ]
    timeline_sync = _check_timeline_sync(
        kdenlive_report,
        job,
        job_path,
        manifests,
        root=root,
        kdenlive_path=kdenlive,
        bases=_editorial_bases,
    )
    errors.extend(timeline_sync["sync_errors"])
    warnings.extend(timeline_sync["sync_warnings"])
    subtitle_path = (
        _resource_local_path(subtitle_file.strip(), kdenlive.parent)
        if subtitle_file.strip()
        else None
    )
    subtitle_checks = _check_subtitle_ass(
        subtitle_path,
        timeline_sync.get("kdenlive_duration_sec"),
        _transcript_has_words(job, _editorial_bases),
    )
    errors.extend(subtitle_checks["errors"])
    warnings.extend(subtitle_checks["warnings"])
    scene_segments = _load_scene_segments(job, job_path, _editorial_bases)
    editorial_checks = _editorial_checks(
        manifests,
        _editorial_bases,
        scene_segments=scene_segments,
    )
    spatial_collisions = check_spatial_collisions(
        job,
        root,
        manifests=manifests,
        bases=_editorial_bases,
    )
    editorial_checks["spatial_collisions"] = list(spatial_collisions)
    if spatial_collisions:
        warnings.extend(spatial_collisions)
        errors.extend(spatial_collisions)
    if editorial_checks["motion_missing_alpha"]:
        warnings.append("motion_webm_missing_alpha")
    if editorial_checks.get("cross_stage_duplicate_sources"):
        warnings.append("cross_stage_duplicate_source")
    _letterbox, _double_crop = _short_framing_checks(
        root,
        kdenlive_dir=kdenlive.parent,
        asset_dims=_base_asset_dims(
            job,
            [project_root, job_path.parent, kdenlive.parent, out_dir],
        ),
    )
    editorial_checks["short_letterbox_crop_detected"] = _letterbox
    editorial_checks["short_double_crop_detected"] = _double_crop
    _hide_v1_job = bool(job.get("hide_v1")) if isinstance(job, dict) else False
    _coverage_pct, _black_gaps = (
        _dark_channel_stats(manifests, job, job_path) if _hide_v1_job else (100.0, 0)
    )
    editorial_checks["dark_channel_coverage_pct"] = round(_coverage_pct, 2)
    editorial_checks["dark_channel_black_gaps"] = _black_gaps
    _dark_blocked = bool(_hide_v1_job and (_coverage_pct < 99.0 or _black_gaps > 0))
    if _dark_blocked:
        warnings.append("dark_channel_black_gaps")
        errors.append("dark_channel_incomplete_coverage")
    if editorial_checks["short_double_crop_detected"]:
        errors.append("short_double_crop_detected")
    if editorial_checks["short_letterbox_crop_detected"]:
        errors.append("short_letterbox_crop_detected")

    ok = bool(
        job_ok
        and kdenlive_ok
        and internal_added_ok
        and resource_integrity_ok
        and av_sync_ok
        and files_ok
        and mp4_ok
        and not editorial_checks["short_double_crop_detected"]
        and not editorial_checks["short_letterbox_crop_detected"]
        and not _dark_blocked
        and not spatial_collisions
        and not timeline_sync["sync_errors"]
        and not subtitle_checks["errors"]
        and not (strict_editorial and editorial_checks["motion_missing_alpha"])
    )

    report_path: Path | None = None
    credits_path: Path | None = None
    if write_reports:
        reports_dir = (
            out_dir / "_dados" / "relatorios" if uses_dados_layout(out_dir, job) else out_dir
        )
        report_path = reports_dir / "final_validation_report.json"
        credits_path = reports_dir / "CREDITS.md"

    result: dict[str, Any] = {
        "ok": ok,
        "kdenlive_path": str(kdenlive),
        "job_state_path": str(job_path),
        "output_dir": str(out_dir),
        "kdenlive_ok": kdenlive_ok,
        "kdenlive_validation": kdenlive_report,
        "internal_added_user_filters": bad_filters,
        "internal_added_ok": internal_added_ok,
        "producer_integrity_errors": producer_integrity_errors,
        "resource_integrity_ok": resource_integrity_ok,
        "av_duration_errors": av_duration_errors,
        "av_sync_ok": av_sync_ok,
        "spatial_collisions": spatial_collisions,
        "spatial_collisions_count": len(spatial_collisions),
        "referenced_files_checked": checked,
        "missing_files": missing,
        "missing_files_count": len(missing),
        "files_ok": files_ok,
        "mp4_count": len(unexpected_render_mp4s),
        "mp4_files": mp4_files,
        "unexpected_render_mp4s": unexpected_render_mp4s,
        "unexpected_render_mp4s_count": len(unexpected_render_mp4s),
        "input_mp4_copies": input_mp4_copies,
        "input_mp4_copies_count": len(input_mp4_copies),
        "mp4_ok": mp4_ok,
        "video_track_roles": video_track_roles,
        "audio_check": audio_check,
        "audio": audio,
        "audio_loudness": dict(audio),
        "attributions": attributions,
        "incomplete_attributions": incomplete,
        "attributions_complete": not incomplete,
        "timeline_sync": timeline_sync,
        "subtitle_checks": subtitle_checks,
        "editorial_checks": editorial_checks,
        "v3_v4_graphic_overlaps": editorial_checks.get(
            "v3_v4_graphic_overlaps", []
        ),
        "cross_stage_duplicate_sources": editorial_checks.get(
            "cross_stage_duplicate_sources", []
        ),
        "errors": errors,
        "warnings": warnings,
        "report_path": str(report_path) if report_path else None,
        "credits_path": str(credits_path) if credits_path else None,
    }

    if write_reports and report_path is not None and credits_path is not None:
        report_path.parent.mkdir(parents=True, exist_ok=True)
        write_text_atomic(
            credits_path,
            _credits_markdown(attributions, kdenlive.name),
        )
        write_json_atomic(report_path, result)
    return result


FinalValidationReport = dict[str, Any]


def build_validation_summary(result: dict[str, Any]) -> dict[str, Any]:
    """Compact summary payload with unified counters and audio loudness."""
    editorial = result.get("editorial_checks")
    checks = editorial if isinstance(editorial, dict) else {}
    missing_files = result.get("missing_files")
    missing_count = result.get("missing_files_count")
    if not isinstance(missing_count, int) or isinstance(missing_count, bool):
        missing_count = len(missing_files) if isinstance(missing_files, list) else 0
    audio_loudness = result.get("audio_loudness")
    if not isinstance(audio_loudness, dict):
        audio_loudness = result.get("audio")
    if not isinstance(audio_loudness, dict):
        audio_loudness = {
            "measured_lufs": None,
            "effective_lufs": None,
            "true_peak_dbtp": None,
            "target_reached": None,
            "dialogue_mode_used": None,
        }
    return {
        "ok": result.get("ok"),
        "mp4_count": result.get("mp4_count"),
        "unexpected_render_mp4s": result.get("unexpected_render_mp4s", []),
        "unexpected_render_mp4s_count": result.get(
            "unexpected_render_mp4s_count",
            result.get("mp4_count", 0),
        ),
        "input_mp4_copies": result.get("input_mp4_copies", []),
        "input_mp4_copies_count": result.get("input_mp4_copies_count", 0),
        "missing_files_count": missing_count,
        "attributions_complete": result.get("attributions_complete"),
        "incomplete_attributions": result.get("incomplete_attributions"),
        "audio_loudness": audio_loudness,
        "timeline_sync": result.get("timeline_sync"),
        "subtitle_checks": result.get("subtitle_checks"),
        "editorial_checks": editorial,
        "motion_alpha_ok": checks.get("motion_alpha_ok"),
        "v3_v4_graphic_overlaps": checks.get("v3_v4_graphic_overlaps"),
        "broll_duplicate_sources": checks.get("broll_duplicate_sources"),
        "cross_stage_duplicate_sources": checks.get("cross_stage_duplicate_sources"),
        "dark_channel_coverage_pct": checks.get("dark_channel_coverage_pct"),
        "dark_channel_black_gaps": checks.get("dark_channel_black_gaps"),
        "short_double_crop_detected": checks.get("short_double_crop_detected"),
        "spatial_collisions": result.get("spatial_collisions", []),
        "spatial_collisions_count": result.get(
            "spatial_collisions_count",
            len(result.get("spatial_collisions") or []),
        ),
        "report_path": result.get("report_path"),
        "credits_path": result.get("credits_path"),
    }
