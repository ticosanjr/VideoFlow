"""Project workspace helpers: search cache, dashboard and cache cleanup."""

from __future__ import annotations

import hashlib
import html
import json
import math
import os
import re
import shutil
import subprocess
import threading
import time
import unicodedata
import xml.etree.ElementTree as ET
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import uuid4

from .contracts import JobState, MediaInputSpec, read_json_model, write_json_atomic
from .kdenlive import validate_kdenlive_file


def write_text_atomic(
    path: Path,
    content: str,
    *,
    encoding: str = "utf-8",
) -> Path:
    """Write text atomically via a UUID temp file + ``os.replace``."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(f".{target.name}.{uuid4().hex}.tmp")
    delays = (0.02, 0.05, 0.10, 0.20, 0.40)
    try:
        temporary.write_text(content, encoding=encoding)
        for attempt in range(len(delays) + 1):
            try:
                os.replace(temporary, target)
                break
            except PermissionError:
                if attempt >= len(delays):
                    raise
                time.sleep(delays[attempt])
    finally:
        temporary.unlink(missing_ok=True)
    return target


_write_text_atomic = write_text_atomic


def _write_bytes_atomic(path: Path, content: bytes) -> Path:
    """Write raw bytes atomically via a UUID temp file + ``os.replace``."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(f".{target.name}.{uuid4().hex}.tmp")
    try:
        temporary.write_bytes(content)
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)
    return target


@contextmanager
def transactional_stage(
    job_path: Path | str,
    manifest_path: Path | str | None = None,
) -> Iterator[None]:
    """Restore job/manifest bytes if a stage block raises any exception."""
    paths = [Path(job_path)]
    if manifest_path is not None:
        paths.append(Path(manifest_path))
    snapshots: dict[Path, bytes | None] = {}
    for path in paths:
        snapshots[path] = path.read_bytes() if path.is_file() else None
    try:
        yield
    except BaseException:
        for path, previous in snapshots.items():
            if previous is None:
                path.unlink(missing_ok=True)
            else:
                _write_bytes_atomic(path, previous)
        raise


def resolve_shared_cache_dir(
    output_dir: Path,
    shared_cache_dir: str | Path | None = None,
) -> Path:
    """Explicit arg > ``VF_STUDIO_CACHE_DIR`` > ``output/cache``."""
    if shared_cache_dir:
        return Path(shared_cache_dir).expanduser()
    env_value = os.environ.get("VF_STUDIO_CACHE_DIR", "").strip()
    if env_value:
        return Path(env_value).expanduser()
    return Path(output_dir) / "cache"


def resolve_project_root(
    source: Path | str | JobState,
) -> Path:
    """Project root for a job file, project path or ``JobState``.

    Walks up from ``source`` to the parent of any ``_dados/``
    ancestor (layout-v2 paths such as ``_dados/state/<job>.json``
    or ``_dados/legendas/<stem>.ass``); legacy root-level files
    resolve to their own parent directory, and a directory resolves
    to itself.
    """
    if isinstance(source, JobState):
        return Path(source.project_dir).expanduser().resolve()
    path = Path(source).expanduser().resolve()
    if path.is_dir() or path.suffix == "":
        for ancestor in (path, *path.parents):
            if ancestor.name == "_dados":
                return ancestor.parent
        return path
    for ancestor in path.parents:
        if ancestor.name == "_dados":
            return ancestor.parent
    return path.parent


def uses_dados_layout(
    output_dir: Path | str,
    job: JobState | dict[str, Any] | None = None,
) -> bool:
    """True when the project uses the clean ``_dados/`` layout.

    A ``layout_version >= 2`` job always qualifies; otherwise the
    presence of ``_dados/`` under the resolved project root (or
    directly under ``output_dir``) decides. Layout-v1 projects
    without ``_dados/`` keep root-level behavior.
    """
    if job is not None:
        version: Any = None
        if isinstance(job, dict):
            version = job.get("layout_version")
        else:
            version = getattr(job, "layout_version", None)
        if isinstance(version, (int, float)) and version >= 2:
            return True
    root = Path(output_dir).expanduser()
    if (root / "_dados").is_dir():
        return True
    return (resolve_project_root(root) / "_dados").is_dir()


def _rewrite_sidecar_ref(
    value: str,
    old_sidecar: Path,
    new_sidecar: Path,
) -> str:
    if not value or old_sidecar.name not in value:
        return value
    old_resolved = old_sidecar.expanduser().resolve()
    old_variants = {
        str(old_resolved),
        old_resolved.as_posix(),
        old_resolved.as_posix().replace("/", "\\"),
        str(old_sidecar.expanduser()),
        old_sidecar.expanduser().as_posix(),
        old_sidecar.expanduser().as_posix().replace("/", "\\"),
    }
    new_abs = new_sidecar.expanduser().resolve().as_posix()
    updated = value
    for token in sorted(
        (item for item in old_variants if item),
        key=len,
        reverse=True,
    ):
        if token in updated:
            updated = updated.replace(token, new_abs)
    if old_sidecar.name in updated:
        stripped = updated.strip()
        if stripped == old_sidecar.name:
            updated = updated.replace(old_sidecar.name, new_sidecar.name)
        else:
            updated = new_abs
    return updated


def _rewrite_subtitles_list(
    text: str,
    old_sidecar: Path,
    new_sidecar: Path,
) -> str:
    try:
        payload = json.loads(text)
    except (ValueError, json.JSONDecodeError):
        return _rewrite_sidecar_ref(text, old_sidecar, new_sidecar)
    old_name = old_sidecar.name
    new_abs = new_sidecar.expanduser().resolve().as_posix()
    new_name = new_sidecar.name

    def rewrite_value(value: Any) -> Any:
        if isinstance(value, dict):
            updated = {key: rewrite_value(item) for key, item in value.items()}
            file_value = updated.get("file")
            if isinstance(file_value, str) and old_name in file_value:
                updated["file"] = (
                    new_abs
                    if "/" in file_value.replace("\\", "/")
                    else new_name
                )
            return updated
        if isinstance(value, list):
            return [rewrite_value(item) for item in value]
        if isinstance(value, str) and old_name in value:
            return new_abs if "/" in value.replace("\\", "/") else new_name
        return value

    rewritten = rewrite_value(payload)
    if rewritten == payload and old_name in text:
        return _rewrite_sidecar_ref(text, old_sidecar, new_sidecar)
    return json.dumps(rewritten, ensure_ascii=False)


def _rewrite_kdenlive_xml(
    source: Path,
    *,
    dest_root: Path,
    old_sidecar: Path | None,
    new_sidecar: Path | None,
) -> bytes:
    tree = ET.parse(source)
    root = tree.getroot()
    root.set("root", dest_root.expanduser().resolve().as_posix())
    if old_sidecar is not None and new_sidecar is not None:
        old_name = old_sidecar.name
        new_abs = new_sidecar.expanduser().resolve().as_posix()
        for element in root.iter():
            if element.tag != "property" or not isinstance(element.text, str):
                continue
            name = element.get("name") or ""
            text = element.text
            if name == "kdenlive:sequenceproperties.subtitlesList":
                element.text = _rewrite_subtitles_list(
                    text,
                    old_sidecar,
                    new_sidecar,
                )
                continue
            if old_name not in text:
                continue
            if name == "av.filename":
                element.text = new_abs
            else:
                element.text = _rewrite_sidecar_ref(
                    text,
                    old_sidecar,
                    new_sidecar,
                )
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def copy_kdenlive_with_sidecar(src: Path, dst: Path) -> None:
    """Copy a ``.kdenlive`` project with sidecar and rewritten root/paths."""
    source = Path(src).expanduser()
    dest = Path(dst).expanduser()
    if source.resolve() == dest.resolve():
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    source_sidecar = source.with_name(f"{source.name}.ass")
    dest_sidecar = dest.with_name(f"{dest.name}.ass")
    has_sidecar = source_sidecar.is_file()
    project_root = resolve_project_root(source)
    try:
        relative_dest = dest.resolve().relative_to(project_root.resolve())
    except ValueError:
        relative_dest = None
    if relative_dest is not None and "stages" in relative_dest.parts:
        # Stage snapshots remain byte-identical to the final project.
        xml_bytes = source.read_bytes()
        sidecar_bytes = (
            source_sidecar.read_bytes() if has_sidecar else None
        )
        if sidecar_bytes is not None:
            _write_bytes_atomic(dest_sidecar, sidecar_bytes)
            alias = dest.parent / source_sidecar.name
            if (
                alias.resolve() != dest_sidecar.resolve()
                and alias.resolve() != source_sidecar.resolve()
            ):
                _write_bytes_atomic(alias, sidecar_bytes)
        _write_bytes_atomic(dest, xml_bytes)
        return
    xml_bytes = _rewrite_kdenlive_xml(
        source,
        dest_root=dest.parent,
        old_sidecar=source_sidecar if has_sidecar else None,
        new_sidecar=dest_sidecar if has_sidecar else None,
    )
    sidecar_bytes = source_sidecar.read_bytes() if has_sidecar else None
    if sidecar_bytes is not None:
        _write_bytes_atomic(dest_sidecar, sidecar_bytes)
    _write_bytes_atomic(dest, xml_bytes)


_KDENLIVE_SPECIAL_RESOURCE_PREFIXES = (
    "color:",
    "colour:",
    "pango:",
    "qtext:",
    "noise:",
    "tone:",
    "crop:",
    "xml:",
    "avformat-novalidate:",
    "frei0r.",
    "movit.",
    "opencv.",
    "sox.",
    "ladspa.",
    "lv2.",
    "kdenlive:",
)


def _is_special_kdenlive_resource(raw: str) -> bool:
    cleaned = raw.strip()
    if not cleaned:
        return True
    lowered = cleaned.casefold()
    if lowered in {"black", "white", "none"}:
        return True
    return lowered.startswith(_KDENLIVE_SPECIAL_RESOURCE_PREFIXES)


def _resolve_kdenlive_reference(
    raw: str,
    source_project: Path,
) -> Path:
    cleaned = raw.strip()
    if cleaned.casefold().startswith("file://"):
        cleaned = cleaned[len("file://") :]
    cleaned = cleaned.replace("\\", "/")
    candidate = Path(cleaned).expanduser()
    if candidate.is_absolute():
        return candidate.resolve()
    root = resolve_project_root(source_project)
    for base in (source_project.parent, root):
        resolved = (base / candidate).resolve()
        if resolved.is_file():
            return resolved
    return (source_project.parent / candidate).resolve()


def _copy_export_file(
    source: Path,
    destination: Path,
    *,
    hardlink: bool = False,
) -> Path:
    if source.resolve() == destination.resolve():
        return destination
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(
        f".{destination.name}.{uuid4().hex}.tmp"
    )
    try:
        if hardlink:
            try:
                os.link(source, temporary)
            except OSError:
                shutil.copy2(source, temporary)
        else:
            shutil.copy2(source, temporary)
        os.replace(temporary, destination)
    finally:
        temporary.unlink(missing_ok=True)
    return destination


def export_portable_kdenlive(
    kdenlive_path: Path | str,
    out_dir: Path | str,
    *,
    hardlink: bool = False,
) -> dict[str, Any]:
    """Export a self-contained portable Kdenlive bundle with relative paths."""
    source_project = Path(kdenlive_path).expanduser().resolve()
    if not source_project.is_file():
        raise FileNotFoundError(f"project_not_found: {source_project}")
    output_root = Path(out_dir).expanduser().resolve()
    try:
        tree = ET.parse(source_project)
    except (ET.ParseError, OSError) as exc:
        raise ValueError(f"invalid_kdenlive_file: {exc}") from exc
    root = tree.getroot()
    if root.tag != "mlt":
        raise ValueError("invalid_kdenlive_file: mlt root missing")

    resource_elements: list[tuple[ET.Element, str, Path]] = []
    for element in root.iter():
        if element.tag != "property" or not isinstance(element.text, str):
            continue
        if element.get("name") != "resource":
            continue
        raw = element.text.strip()
        if _is_special_kdenlive_resource(raw):
            continue
        resolved = _resolve_kdenlive_reference(raw, source_project)
        if not resolved.is_file():
            raise FileNotFoundError(f"missing_resource:{raw}")
        resource_elements.append((element, raw, resolved))

    sidecar_references: list[tuple[str, Path]] = []
    for element in root.iter():
        if element.tag != "property" or not isinstance(element.text, str):
            continue
        name = element.get("name") or ""
        raw = element.text.strip()
        if not raw:
            continue
        if name == "av.filename":
            resolved = _resolve_kdenlive_reference(raw, source_project)
            if not resolved.is_file():
                raise FileNotFoundError(f"missing_resource:{raw}")
            sidecar_references.append((raw, resolved))
        elif name == "kdenlive:sequenceproperties.subtitlesList":
            try:
                payload = json.loads(raw)
            except (ValueError, json.JSONDecodeError):
                payload = None
            entries = payload if isinstance(payload, list) else []
            for entry in entries:
                if not isinstance(entry, dict):
                    continue
                file_value = entry.get("file")
                if not isinstance(file_value, str) or not file_value.strip():
                    continue
                resolved = _resolve_kdenlive_reference(
                    file_value,
                    source_project,
                )
                if not resolved.is_file():
                    raise FileNotFoundError(
                        f"missing_resource:{file_value}"
                    )
                sidecar_references.append((file_value, resolved))

    default_sidecar = source_project.with_name(
        f"{source_project.name}.ass"
    )
    sidecar_source: Path | None = None
    if default_sidecar.is_file():
        sidecar_source = default_sidecar
    elif sidecar_references:
        sidecar_source = sidecar_references[0][1]

    distinct_sources = {
        str(resolved): resolved
        for _element, _raw, resolved in resource_elements
    }
    basename_counts: dict[str, set[str]] = {}
    for key, resolved in distinct_sources.items():
        basename_counts.setdefault(resolved.name, set()).add(key)
    export_names: dict[str, str] = {}
    used_names: set[str] = set()
    for key, resolved in distinct_sources.items():
        basename = resolved.name
        digest = hashlib.sha1(key.encode("utf-8")).hexdigest()[:6]
        if len(basename_counts.get(basename, set())) > 1:
            candidate = f"{digest}_{basename}"
        else:
            candidate = basename
        counter = 2
        while candidate.casefold() in used_names:
            stem = Path(basename).stem
            suffix = Path(basename).suffix
            candidate = f"{digest}_{stem}_{counter}{suffix}"
            counter += 1
        used_names.add(candidate.casefold())
        export_names[key] = candidate

    media_dir = output_root / "media"
    media_dir.mkdir(parents=True, exist_ok=True)
    copied_resources: list[str] = []
    for key, resolved in distinct_sources.items():
        destination = media_dir / export_names[key]
        _copy_export_file(
            resolved,
            destination,
            hardlink=hardlink,
        )
        copied_resources.append(str(destination.resolve()))

    exported_project = output_root / source_project.name
    sidecar_target_name = f"{source_project.name}.ass"
    sidecar_destination = output_root / sidecar_target_name
    if sidecar_source is not None:
        _copy_export_file(
            sidecar_source,
            sidecar_destination,
            hardlink=hardlink,
        )

    root.set("root", ".")
    for element, _raw, resolved in resource_elements:
        key = str(resolved)
        element.text = f"media/{export_names[key]}"
    for element in root.iter():
        if element.tag != "property" or not isinstance(element.text, str):
            continue
        name = element.get("name") or ""
        if name == "av.filename" and sidecar_source is not None:
            element.text = sidecar_target_name
        elif (
            name == "kdenlive:sequenceproperties.subtitlesList"
            and sidecar_source is not None
        ):
            raw = element.text.strip()
            try:
                payload = json.loads(raw)
            except (ValueError, json.JSONDecodeError):
                element.text = sidecar_target_name
                continue

            def _rewrite_subtitle_entry(value: Any) -> Any:
                if isinstance(value, dict):
                    updated = {
                        key: _rewrite_subtitle_entry(item)
                        for key, item in value.items()
                    }
                    if isinstance(updated.get("file"), str):
                        updated["file"] = sidecar_target_name
                    return updated
                if isinstance(value, list):
                    return [_rewrite_subtitle_entry(item) for item in value]
                return value

            rewritten = _rewrite_subtitle_entry(payload)
            element.text = json.dumps(rewritten, ensure_ascii=False)

    xml_bytes = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    temporary_project = exported_project.with_name(
        f".{exported_project.name}.{uuid4().hex}.tmp"
    )
    try:
        temporary_project.write_bytes(xml_bytes)
        validation = validate_kdenlive_file(temporary_project)
        os.replace(temporary_project, exported_project)
    finally:
        temporary_project.unlink(missing_ok=True)
    return {
        "ok": True,
        "kdenlive_path": str(exported_project.resolve()),
        "project_path": str(exported_project.resolve()),
        "out_dir": str(output_root),
        "output_dir": str(output_root),
        "media_dir": str(media_dir.resolve()),
        "sidecar_path": (
            str(sidecar_destination.resolve())
            if sidecar_source is not None
            else ""
        ),
        "copied_resources": copied_resources,
        "copied_files": copied_resources,
        "validation": validation,
    }


def catalog_search_dirs(bases: Sequence[Path]) -> list[Path]:
    """Search dirs for catalogs, pre- and post-``organize-output``.

    For each base: the base itself, its project root, then the
    ``_dados/`` subdirs where tidy archives catalogs — deduped,
    order preserved.
    """
    result: list[Path] = []
    seen: set[str] = set()
    for base in bases:
        base_path = Path(base).expanduser()
        root = resolve_project_root(base_path)
        for candidate in (
            base_path,
            root,
            root / "_dados" / "state",
            root / "_dados" / "revisao",
            root / "_dados" / "intermediarios",
        ):
            key = str(candidate.resolve())
            if key in seen:
                continue
            seen.add(key)
            result.append(candidate)
    return result


_JOB_PATH_FIELDS = (
    "source_video",
    "base_video",
    "base_timeline_path",
    "edited_transcript_path",
    "source_transcript_path",
    "audio_envelope_path",
    "scene_map_path",
    "cut_aligned_words_path",
    "kdenlive_path",
)


def _validated_input_specs(value: Any) -> list[MediaInputSpec]:
    if isinstance(value, (MediaInputSpec,)):
        return [value]
    if isinstance(value, Mapping):
        try:
            return [MediaInputSpec.model_validate(value)]
        except (TypeError, ValueError):
            return []
    if not isinstance(value, (list, tuple)):
        return []
    specs: list[MediaInputSpec] = []
    for item in value:
        if isinstance(item, MediaInputSpec):
            specs.append(item)
            continue
        if not isinstance(item, Mapping):
            continue
        try:
            specs.append(MediaInputSpec.model_validate(item))
        except (TypeError, ValueError):
            continue
    return specs


def _merge_input_specs(
    primary: Sequence[MediaInputSpec | Mapping[str, Any]] | None,
    fallback: Sequence[MediaInputSpec | Mapping[str, Any]] | None,
) -> list[MediaInputSpec]:
    from .multi_source import merge_media_inputs

    first = _validated_input_specs(primary)
    second = _validated_input_specs(fallback)
    return merge_media_inputs(first, second)


def prepare_job_state(
    job: JobState | Mapping[str, Any] | Path | str,
    updates: Mapping[str, Any] | None = None,
    *,
    preserve_inputs: Sequence[MediaInputSpec | Mapping[str, Any]] | None = None,
) -> JobState:
    """Return an updated ``JobState`` without dropping preserved inputs.

    ``inputs`` (including ``b_roll_source``) are merged with the original
    job and optional ``preserve_inputs``; an empty or partial update list
    never erases the decup ``a_roll`` or the B-roll pool.
    """
    if isinstance(job, (str, Path)):
        base_job = read_json_model(Path(job), JobState)
    elif isinstance(job, JobState):
        base_job = job
    else:
        base_job = JobState.model_validate(dict(job))
    preserved = list(base_job.inputs)
    if preserve_inputs is not None:
        preserved = _merge_input_specs(preserved, list(preserve_inputs))
    merged_updates = dict(updates or {})
    if "inputs" in merged_updates:
        candidate = _validated_input_specs(merged_updates.get("inputs"))
        merged_updates["inputs"] = _merge_input_specs(candidate, preserved)
    elif preserved and not base_job.inputs:
        merged_updates["inputs"] = preserved
    if not merged_updates:
        return base_job
    return base_job.model_copy(update=merged_updates)


def _absolutize_job_paths(job: JobState, job_path: Path) -> JobState:
    """Resolve every path field of ``job`` against the project bases."""
    bases = [resolve_project_root(job_path), job_path.parent]

    def _abs(raw: str) -> str:
        if not raw:
            return ""
        candidate = Path(raw).expanduser()
        if candidate.is_absolute():
            return str(candidate.resolve())
        for base in bases:
            if (base / candidate).exists():
                return str((base / candidate).resolve())
        return str((bases[0] / candidate).resolve())

    updates: dict[str, Any] = {}
    for field in _JOB_PATH_FIELDS:
        raw_value = str(getattr(job, field) or "")
        resolved_value = _abs(raw_value)
        if resolved_value != raw_value:
            updates[field] = resolved_value
    manifests = {key: _abs(value) for key, value in (job.manifests or {}).items()}
    if manifests != (job.manifests or {}):
        updates["manifests"] = manifests
    resolved_inputs: list[MediaInputSpec] = []
    inputs_changed = False
    for spec in job.inputs:
        resolved_path = _abs(spec.path)
        if resolved_path != spec.path:
            spec = spec.model_copy(update={"path": resolved_path})
            inputs_changed = True
        resolved_inputs.append(spec)
    if inputs_changed:
        updates["inputs"] = resolved_inputs
    if not updates:
        return job
    return job.model_copy(update=updates)


def resolve_or_copy_job_state(
    job_path: Path,
    output_dir: Path,
) -> Path:
    """Return the job state for ``output_dir`` without root copies.

    When the job already belongs to ``output_dir`` it is returned
    in place (never copied to a second ``job_state.json`` at the
    root). Otherwise it is copied into the `_dados/` state dir
    (layout-v2 projects) or the output root (legacy), with every
    path field absolutized against the source project.
    """
    source_path = Path(job_path).expanduser().resolve()
    output = Path(output_dir).expanduser().resolve()
    if resolve_project_root(source_path) == output:
        return source_path
    job = read_json_model(source_path, JobState)
    updated = _absolutize_job_paths(job, source_path)
    if uses_dados_layout(output, job):
        dest_dir = ensure_project_layout(output).state_dir
    else:
        output.mkdir(parents=True, exist_ok=True)
        dest_dir = output
    dest = dest_dir / source_path.name
    if dest.resolve() == source_path:
        return source_path
    if dest.is_file():
        try:
            existing = read_json_model(dest, JobState)
        except (OSError, ValueError):
            existing = None
        if existing is not None:
            merged_inputs = _merge_input_specs(
                updated.inputs,
                existing.inputs,
            )
            if merged_inputs != updated.inputs:
                updated = updated.model_copy(update={"inputs": merged_inputs})
    write_json_atomic(dest, updated)
    return dest.resolve()


def _strip_final_suffix_local(stem: str) -> str:
    result = str(stem)
    while result.endswith("_final"):
        result = result[: -len("_final")]
    return result


def resolve_target_kdenlive_path(
    output_dir: Path,
    job: JobState,
    *,
    project_name: str = "",
    stage: str = "",
) -> tuple[Path, Path | None]:
    """Return ``(final_path, stage_path)`` for a cumulative compile.

    Preserves an existing ``job.kdenlive_path`` basename (e.g.
    ``short_01.kdenlive``) inside ``output_dir`` when no explicit
    ``project_name`` is given; otherwise derives the canonical
    ``<stem>_final.kdenlive`` name. The stage snapshot goes to
    ``_dados/intermediarios/stages/`` for `_dados/` projects
    (or ``stages/`` legacy); without ``stage`` it equals final.
    """
    output = Path(output_dir).expanduser().resolve()
    if project_name:
        clean_name = str(project_name).removesuffix(".kdenlive")
        return output / f"{clean_name}.kdenlive", None
    elif job.kdenlive_path:
        final_path = output / Path(job.kdenlive_path).name
        stem = _strip_final_suffix_local(final_path.name.removesuffix(".kdenlive"))
    elif str(job.job_id or "").startswith("short_"):
        stem = str(job.job_id)
        final_path = output / f"{stem}.kdenlive"
    elif Path(job.project_dir).name.startswith("short_"):
        stem = Path(job.project_dir).name
        final_path = output / f"{stem}.kdenlive"
    else:
        stem_source = Path(job.source_video).stem or Path(job.project_dir).name or "video"
        stem = _strip_final_suffix_local(stem_source)
        final_path = output / f"{stem}_final.kdenlive"
    if not stage:
        return final_path, final_path
    if (output / "_dados").is_dir():
        stage_path = output / "_dados" / "intermediarios" / "stages" / f"{stem}_{stage}.kdenlive"
    else:
        stage_path = output / "stages" / f"{stem}_{stage}.kdenlive"
    return final_path, stage_path


class SearchCache:
    """Tiny JSON cache with per-entry TTL (default 24 h)."""

    def __init__(
        self,
        cache_dir: Path,
        *,
        ttl_sec: float = 86400.0,
        filename: str = "search_cache.json",
    ) -> None:
        self.cache_dir = Path(cache_dir)
        self.cache_path = self.cache_dir / filename
        self.ttl_sec = float(ttl_sec)
        self._snapshot_key: tuple[int, int] | None = None
        self._snapshot: dict[str, Any] = {}
        self._lock = threading.Lock()

    def _load(self) -> dict[str, Any]:
        with self._lock:
            return self._load_locked()

    def _load_locked(self, *, force_reload: bool = False) -> dict[str, Any]:
        try:
            stat = self.cache_path.stat()
        except OSError:
            self._snapshot = {}
            self._snapshot_key = None
            return {}
        snapshot_key = (stat.st_mtime_ns, stat.st_size)
        if not force_reload and snapshot_key == self._snapshot_key:
            return self._snapshot
        try:
            payload = json.loads(self.cache_path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError, json.JSONDecodeError):
            payload = {}
        if not isinstance(payload, dict):
            payload = {}
        self._snapshot = payload
        self._snapshot_key = snapshot_key
        return payload

    def get(
        self,
        namespace: str,
        key: str,
    ) -> list[dict[str, Any]] | None:
        with self._lock:
            return self._get_locked(namespace, key)

    def _get_locked(
        self,
        namespace: str,
        key: str,
    ) -> list[dict[str, Any]] | None:
        entries = self._load_locked().get("entries")
        if not isinstance(entries, dict):
            return None
        entry = entries.get(f"{namespace}:{key}")
        if not isinstance(entry, dict):
            return None
        try:
            saved_at = float(entry.get("saved_at", 0.0))
        except (TypeError, ValueError):
            return None
        if time.time() - saved_at > self.ttl_sec:
            return None
        items = entry.get("items")
        if not isinstance(items, list):
            return None
        return [item for item in items if isinstance(item, dict)]

    def set(
        self,
        namespace: str,
        key: str,
        items: list[dict[str, Any]],
    ) -> None:
        with self._lock:
            self._set_locked(namespace, key, items)

    def _set_locked(
        self,
        namespace: str,
        key: str,
        items: list[dict[str, Any]],
    ) -> None:
        # Always re-read from disk so entries written by another
        # instance/process sharing this cache file are preserved.
        payload = self._load_locked(force_reload=True)
        entries = payload.get("entries")
        if not isinstance(entries, dict):
            entries = {}
        now = time.time()
        pruned: dict[str, Any] = {}
        for entry_key, entry in entries.items():
            if not isinstance(entry, dict):
                continue
            try:
                saved_at = float(entry.get("saved_at", 0.0))
            except (TypeError, ValueError):
                continue
            if now - saved_at <= self.ttl_sec:
                pruned[entry_key] = entry
        pruned[f"{namespace}:{key}"] = {
            "saved_at": now,
            "items": list(items),
        }
        payload["entries"] = pruned
        _write_text_atomic(
            self.cache_path,
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        )
        try:
            stat = self.cache_path.stat()
            self._snapshot_key = (stat.st_mtime_ns, stat.st_size)
            self._snapshot = payload
        except OSError:
            self._snapshot_key = None
            self._snapshot = {}


def _relative_link(output_dir: Path, path: Path) -> str:
    base = Path(output_dir).expanduser().resolve()
    target = Path(path).expanduser().resolve()
    try:
        return target.relative_to(base).as_posix()
    except ValueError:
        return os.path.relpath(target, base).replace(os.sep, "/")


_CHAPTER_WORD_RE = re.compile(r"[A-Za-zÀ-ÿ0-9]+")
_CHAPTER_TRAILING_PUNCTUATION = " .,;:!?…"
_CHAPTER_BAD_START_WORDS = frozenset(
    {
        "que",
        "com",
        "e",
        "mas",
        "ou",
        "porque",
        "entao",
        "enquanto",
        "pronto",
        "ta",
        "ne",
        "so",
    }
)

_PT_TRAILING_STOPWORDS = {
    "a",
    "o",
    "as",
    "os",
    "e",
    "ou",
    "mas",
    "que",
    "de",
    "do",
    "da",
    "dos",
    "das",
    "em",
    "no",
    "na",
    "nos",
    "nas",
    "para",
    "pra",
    "por",
    "com",
    "sem",
    "se",
    "te",
    "me",
    "lhe",
    "um",
    "uma",
    "uns",
    "umas",
    "ao",
    "aos",
    "à",
    "às",
    "mais",
    "segundo",
}
_PT_TRAILING_STOPWORDS_FOLDED = frozenset(
    {
        "a",
        "o",
        "as",
        "os",
        "e",
        "ou",
        "mas",
        "que",
        "de",
        "do",
        "da",
        "dos",
        "das",
        "em",
        "no",
        "na",
        "nos",
        "nas",
        "para",
        "pra",
        "por",
        "com",
        "sem",
        "se",
        "te",
        "me",
        "lhe",
        "um",
        "uma",
        "uns",
        "umas",
        "ao",
        "aos",
        "mais",
        "segundo",
    }
)
_CHAPTER_FRAGMENT_INTERJECTIONS = frozenset(
    {
        "tudo",
        "bem",
        "ok",
        "okay",
        "certo",
        "beleza",
        "olha",
        "veja",
        "oi",
        "ola",
    }
)


def _chapter_words(text: str) -> list[str]:
    return _CHAPTER_WORD_RE.findall(str(text or ""))


def _fold_chapter_token(token: str) -> str:
    decomposed = unicodedata.normalize("NFKD", str(token or ""))
    stripped = "".join(
        character
        for character in decomposed
        if not unicodedata.combining(character)
    )
    return stripped.casefold().strip(_CHAPTER_TRAILING_PUNCTUATION)


_CHAPTER_FILLER_TOKENS_FOLDED = frozenset(
    {
        "hum",
        "hmm",
        "hm",
        "uhum",
        "aham",
        "ahem",
        "ehem",
        "hem",
        "ahn",
        "ha",
        "eh",
        "uh",
        "ah",
        "ne",
        "gente",
        "ta",
        "entao",
        "tipo",
        "sabe",
        "cara",
        "ok",
        "okay",
        "cof",
        "tosse",
        "shh",
        "m",
        "mmm",
        "humm",
        "ahm",
        "uhm",
    }
)
_CHAPTER_FILLER_RE = re.compile(r"(?:h+u*m*|h+m+|m+|u+m{2,}|e+|a+|n+)")


def _chapter_is_filler_token(token: str) -> bool:
    folded = _fold_chapter_token(token)
    if not folded:
        return True
    if folded in _CHAPTER_FILLER_TOKENS_FOLDED:
        return True
    return len(folded) >= 2 and bool(_CHAPTER_FILLER_RE.fullmatch(folded))


def _chapter_content_words(text: str) -> list[str]:
    return [
        word
        for word in _chapter_words(text)
        if not _chapter_is_filler_token(word)
        and _fold_chapter_token(word)
        not in _PT_TRAILING_STOPWORDS_FOLDED
    ]


def _strip_trailing_stopwords(
    text: str,
    *,
    min_words: int = 3,
) -> str:
    normalized = " ".join(str(text or "").split()).strip(
        _CHAPTER_TRAILING_PUNCTUATION
    )
    while normalized:
        normalized = normalized.rstrip(_CHAPTER_TRAILING_PUNCTUATION).strip()
        words = _chapter_words(normalized)
        if not words:
            return ""
        last = words[-1]
        if _fold_chapter_token(last) not in _PT_TRAILING_STOPWORDS_FOLDED:
            break
        match = re.search(rf"{re.escape(last)}\s*$", normalized)
        if match is None:
            break
        cut = normalized[: match.start()].rstrip(
            _CHAPTER_TRAILING_PUNCTUATION
        ).strip()
        if not cut or cut == normalized:
            return ""
        normalized = cut
    if len(_chapter_words(normalized)) < min_words:
        return ""
    return normalized.strip(_CHAPTER_TRAILING_PUNCTUATION).strip()


def _chapter_is_fragmentary(text: str) -> bool:
    normalized = " ".join(str(text or "").split()).strip()
    words = _chapter_words(normalized)
    if not words or not _chapter_content_words(normalized):
        return True
    first = _fold_chapter_token(words[0])
    if _chapter_is_filler_token(words[0]):
        return True
    if first in {
        "e",
        "mas",
        "que",
        "ou",
        "so",
        "entao",
    }:
        return True
    if first in _CHAPTER_FRAGMENT_INTERJECTIONS and len(words) <= 4:
        return True
    return False


def _chapter_title(text: str) -> str:
    """Chapter title cut at a word boundary (<= 60 chars).

    Never ends mid-word or on a dangling connector/preposition/stopword.
    """
    normalized = " ".join(str(text or "").split()).rstrip(
        _CHAPTER_TRAILING_PUNCTUATION
    )
    if len(normalized) <= 60:
        cut = normalized
    else:
        cut = normalized[:60]
        boundary = cut.rfind(" ")
        if boundary > 0:
            cut = cut[:boundary]
        cut = cut.rstrip(_CHAPTER_TRAILING_PUNCTUATION)
    trimmed = _strip_trailing_stopwords(cut, min_words=1)
    return trimmed or "Capítulo"


_CHAPTER_CTA_PHRASES = (
    "se inscreve",
    "se inscreva",
    "inscreve no canal",
    "inscreva no canal",
    "membro do canal",
    "comenta aqui",
    "deixa o like",
    "deixa seu like",
    "curte o video",
    "ativa o sininho",
)


def _chapter_is_cta(text: str) -> bool:
    folded_tokens = [
        _fold_chapter_token(token) for token in _chapter_words(text)
    ]
    folded = " ".join(token for token in folded_tokens if token)
    return any(phrase in folded for phrase in _CHAPTER_CTA_PHRASES)


def _chapter_starts_lowercase(text: str) -> bool:
    for character in str(text or ""):
        if character.isalpha():
            return character.islower()
    return False


def _capitalize_chapter_text(text: str) -> str:
    normalized = " ".join(str(text or "").split()).strip()
    for index, character in enumerate(normalized):
        if character.isalpha():
            if character.islower():
                return normalized[:index] + character.upper() + normalized[index + 1 :]
            return normalized
    return normalized


def _is_clean_chapter_candidate(
    text: str,
    *,
    allow_lowercase: bool = False,
) -> bool:
    normalized = " ".join(str(text or "").split()).strip()
    if not normalized:
        return False
    if re.search(r"(?:\.{2,}|…)\s*$", normalized):
        return False
    if _chapter_is_cta(normalized):
        return False
    if not allow_lowercase and _chapter_starts_lowercase(normalized):
        return False
    if _chapter_is_fragmentary(normalized):
        return False
    words = _chapter_words(normalized)
    if len(words) < 3 or len(_chapter_content_words(normalized)) < 3:
        return False
    first = _fold_chapter_token(words[0])
    if first in _CHAPTER_BAD_START_WORDS or _chapter_is_filler_token(
        words[0]
    ):
        return False
    trimmed = _strip_trailing_stopwords(normalized, min_words=3)
    return bool(trimmed and len(_chapter_content_words(trimmed)) >= 3)


def _clean_chapter_title(
    text: str,
    *,
    allow_lowercase: bool = False,
) -> str:
    if not _is_clean_chapter_candidate(
        text,
        allow_lowercase=allow_lowercase,
    ):
        return ""
    title = _chapter_title(text)
    if not title or title.casefold() == "capítulo":
        return ""
    title = _capitalize_chapter_text(
        _strip_trailing_stopwords(title, min_words=3)
    )
    if not title or title.casefold() == "capítulo":
        return ""
    if _chapter_is_fragmentary(title):
        return ""
    if len(_chapter_content_words(title)) < 3:
        return ""
    return title


def _select_clean_chapter_sentence(
    sentences: Sequence[tuple[float, str]],
    *,
    target_start: float,
    after_sec: float,
    window_sec: float = 35.0,
    allow_lowercase: bool = False,
) -> tuple[float, str] | None:
    best: tuple[float, float, str] | None = None
    for start, text in sentences:
        if start <= after_sec + 1e-6:
            continue
        distance = abs(start - target_start)
        if distance > window_sec + 1e-9:
            continue
        title = _clean_chapter_title(
            text,
            allow_lowercase=allow_lowercase,
        )
        if not title:
            continue
        candidate = (distance, start, title)
        if best is None or candidate[:2] < best[:2]:
            best = candidate
    if best is None:
        return None
    return best[1], best[2]




def _fallback_chapter_title(
    text: str,
) -> str:
    """Capitalized informative clause fallback when no clean title exists."""
    normalized = " ".join(str(text or "").split()).strip()
    normalized = re.sub(r"(?:\.{2,}|…)+", " ", normalized)
    normalized = " ".join(normalized.split()).strip(_CHAPTER_TRAILING_PUNCTUATION)
    if not normalized:
        return ""
    words = _chapter_words(normalized)
    if len(words) < 3 or len(_chapter_content_words(normalized)) < 3:
        return ""
    while (
        len(words) >= 3
        and (
            _fold_chapter_token(words[0]) in _CHAPTER_BAD_START_WORDS
            or _chapter_is_filler_token(words[0])
        )
    ):
        normalized = re.sub(r"^\s*\S+\s*", "", normalized).lstrip(" ,;:-")
        words = _chapter_words(normalized)
        if len(words) < 3 or len(_chapter_content_words(normalized)) < 3:
            return ""
    title = _capitalize_chapter_text(
        _strip_trailing_stopwords(
            _chapter_title(normalized),
            min_words=3,
        )
    )
    if not title or title.casefold() == "capítulo":
        return ""
    if len(_chapter_content_words(title)) < 3:
        return ""
    return title


def _select_fallback_chapter_sentence(
    sentences: Sequence[tuple[float, str]],
    *,
    target_start: float,
    after_sec: float,
    window_sec: float = 45.0,
) -> tuple[float, str] | None:
    """Pick the most informative spoken clause within the +/- window."""
    candidates: list[tuple[bool, int, float, float, str]] = []
    for start, text in sentences:
        if start <= after_sec + 1e-6:
            continue
        distance = abs(start - target_start)
        if distance > window_sec + 1e-9:
            continue
        title = _fallback_chapter_title(text)
        if not title:
            continue
        words = _chapter_words(text)
        if len(words) < 3 or len(_chapter_content_words(text)) < 3:
            continue
        is_cta = _chapter_is_cta(text)
        is_fragment = _chapter_is_fragmentary(text)
        candidates.append(
            (
                not is_fragment,
                not is_cta,
                len(words),
                -distance,
                start,
                title,
            )
        )
    if not candidates:
        return None
    _non_fragment, _non_cta, _word_count, _neg_distance, start, title = max(
        candidates
    )
    return start, title


def _chapter_stamp(seconds: float) -> str:
    total = max(0, int(seconds))
    return f"{total // 60:02d}:{total % 60:02d}"


def _load_edited_transcript(job_state_path: Path | None) -> dict[str, Any]:
    if job_state_path is None:
        return {}
    try:
        job_payload = json.loads(Path(job_state_path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}
    raw = (
        str(job_payload.get("edited_transcript_path") or "")
        if isinstance(job_payload, dict)
        else ""
    )
    if not raw:
        return {}
    candidate = Path(raw).expanduser()
    if not candidate.is_absolute():
        candidate = Path(job_state_path).parent / candidate
    if not candidate.is_file():
        return {}
    try:
        transcript = json.loads(candidate.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}
    return transcript if isinstance(transcript, dict) else {}


def _edited_transcript_duration(transcript: dict[str, Any]) -> float:
    try:
        return float(transcript.get("edited_duration_sec") or 0.0)
    except (TypeError, ValueError):
        return 0.0


def _job_chapter_options(
    job_state_path: Path | None,
) -> tuple[list[str], dict[str, str]]:
    if job_state_path is None:
        return [], {}
    try:
        payload = json.loads(
            Path(job_state_path).read_text(encoding="utf-8-sig")
        )
    except (OSError, ValueError):
        return [], {}
    if not isinstance(payload, dict):
        return [], {}
    raw_glossary = payload.get("glossary")
    glossary = [
        str(item).strip()
        for item in (raw_glossary if isinstance(raw_glossary, list) else [])
        if str(item).strip()
    ]
    raw_corrections = payload.get("text_corrections")
    corrections = {
        str(key): str(value)
        for key, value in (
            raw_corrections.items()
            if isinstance(raw_corrections, dict)
            else ()
        )
        if str(key).strip() and str(value).strip()
    }
    return glossary, corrections


def _sanitized_chapter_sentences(
    job_state_path: Path | None,
    transcript: dict[str, Any],
    duration: float,
) -> list[tuple[float, str]]:
    raw_sentences = transcript.get("sentences")
    if not (isinstance(raw_sentences, list) and duration > 0):
        return []
    from .contracts import EditedSentence, EditedTranscript
    from .transcript import sanitize_transcript_text

    parsed: list[tuple[float, str, EditedSentence]] = []
    for index, sentence in enumerate(raw_sentences):
        if not isinstance(sentence, dict):
            continue
        try:
            start = float(sentence.get("edited_start_sec") or 0.0)
        except (TypeError, ValueError):
            continue
        text = str(sentence.get("text") or "").strip()
        if not text:
            continue
        parsed.append(
            (
                start,
                text,
                EditedSentence(
                    id=index,
                    edited_start_sec=start,
                    edited_end_sec=start,
                    source_start_sec=start,
                    source_end_sec=start,
                    text=text,
                ),
            )
        )
    if not parsed:
        return []
    parsed.sort(key=lambda item: item[0])
    glossary, corrections = _job_chapter_options(job_state_path)
    source_video = str(transcript.get("source_video") or "source.mp4")
    try:
        fps_num = max(1, int(transcript.get("fps_num") or 30))
    except (TypeError, ValueError):
        fps_num = 30
    try:
        fps_den = max(1, int(transcript.get("fps_den") or 1))
    except (TypeError, ValueError):
        fps_den = 1
    try:
        width = max(1, int(transcript.get("width") or 1920))
    except (TypeError, ValueError):
        width = 1920
    try:
        height = max(1, int(transcript.get("height") or 1080))
    except (TypeError, ValueError):
        height = 1080
    model = EditedTranscript(
        source_video=source_video or "source.mp4",
        fps_num=fps_num,
        fps_den=fps_den,
        width=width,
        height=height,
        edited_duration_sec=duration,
        sentences=[sentence for _start, _original, sentence in parsed],
    )
    sanitized = sanitize_transcript_text(
        model,
        glossary=glossary,
        replacements=corrections,
    )
    result: list[tuple[float, str]] = []
    for (_start, original_text, _sentence), cleaned_sentence in zip(
        parsed,
        sanitized.sentences,
        strict=False,
    ):
        cleaned_text = str(cleaned_sentence.text or "").strip()
        if not cleaned_text:
            continue
        if (
            not _chapter_starts_lowercase(original_text)
            and _chapter_starts_lowercase(cleaned_text)
        ):
            cleaned_text = _capitalize_chapter_text(cleaned_text)
        result.append((float(cleaned_sentence.edited_start_sec), cleaned_text))
    return result


def _sanitize_chapter_title_value(title: str) -> str:
    text = " ".join(str(title or "").split())
    text = re.sub(r"<[^>]*>", " ", text)
    text = text.replace("<", " ").replace(">", " ")
    text = text.replace("...", " ").replace("…", " ")
    text = " ".join(text.split()).strip(_CHAPTER_TRAILING_PUNCTUATION)
    if len(text) > 64:
        text = text[:64]
        boundary = text.rfind(" ")
        if boundary > 0:
            text = text[:boundary]
        text = text.rstrip(_CHAPTER_TRAILING_PUNCTUATION).strip()
    return text or "Capítulo"


def _chapter_stamp_seconds(stamp: str) -> float | None:
    parts = str(stamp or "").strip().split(":")
    if len(parts) != 2:
        return None
    try:
        minutes = int(parts[0])
        seconds = int(parts[1])
    except ValueError:
        return None
    if minutes < 0 or seconds < 0 or seconds >= 60:
        return None
    return float(minutes * 60 + seconds)


def _finalize_chapters(
    chapters: Sequence[tuple[str, str]],
    duration_sec: float,
) -> list[tuple[str, str]]:
    """Enforce 00:00, strict ordering, 10s spacing and clean titles."""
    finalized: list[tuple[str, str]] = [("00:00", "Início")]
    last_time = 0.0
    seen_titles = {"início"}
    for stamp, raw_title in chapters:
        if stamp == "00:00" and str(raw_title).strip() == "Início":
            continue
        seconds = _chapter_stamp_seconds(stamp)
        if seconds is None or seconds <= 0.0:
            continue
        if duration_sec > 0.0 and seconds >= duration_sec - 1e-9:
            continue
        if seconds - last_time < 10.0 - 1e-9:
            continue
        title = _sanitize_chapter_title_value(raw_title)
        folded = title.casefold()
        if not title or folded in {"início", "inicio", "capítulo"}:
            continue
        if folded in seen_titles:
            continue
        finalized.append((_chapter_stamp(seconds), title))
        last_time = seconds
        seen_titles.add(folded)
    return finalized


def extract_chapters_from_job(
    job_state_path: Path | None,
) -> list[tuple[str, str]]:
    """Return ``(MM:SS, title)`` chapters spaced from the edited transcript."""
    transcript = _load_edited_transcript(job_state_path)
    duration = _edited_transcript_duration(transcript)
    sentences = _sanitized_chapter_sentences(
        job_state_path,
        transcript,
        duration,
    )
    if not sentences:
        return [("00:00", "Início")]
    allow_lowercase = not any(
        not _chapter_starts_lowercase(text) for _start, text in sentences
    )
    chapters: list[tuple[str, str]] = [("00:00", "Início")]
    last_chapter_at = 0.0
    spacing = max(60.0, duration / 8.0)
    max_chapter_at = max(0.0, duration - 20.0)
    eligible_sentences = [
        (start, text)
        for start, text in sentences
        if start <= max_chapter_at + 1e-9
    ]
    for start, _text in eligible_sentences:
        if start - last_chapter_at < spacing or start <= 0:
            continue
        selected = _select_clean_chapter_sentence(
            eligible_sentences,
            target_start=start,
            after_sec=last_chapter_at,
            allow_lowercase=allow_lowercase,
        )
        if selected is None:
            selected = _select_fallback_chapter_sentence(
                eligible_sentences,
                target_start=start,
                after_sec=last_chapter_at,
                window_sec=45.0,
            )
        if selected is None:
            continue
        chosen_start, title = selected
        if (
            not title
            or _chapter_is_fragmentary(title)
            or len(_chapter_content_words(title)) < 3
        ):
            continue
        if chosen_start > max_chapter_at + 1e-9:
            continue
        chapters.append((_chapter_stamp(chosen_start), title))
        last_chapter_at = chosen_start
    return _finalize_chapters(chapters, duration)


def build_youtube_upload_md(
    output_dir: Path,
    *,
    job_state_path: Path | None = None,
) -> Path:
    """Write ``YOUTUBE_UPLOAD.md`` (chapters + credits + summary)."""
    output = Path(output_dir).expanduser()
    output.mkdir(parents=True, exist_ok=True)
    duration = _edited_transcript_duration(_load_edited_transcript(job_state_path))
    chapters = _finalize_chapters(
        extract_chapters_from_job(job_state_path),
        duration,
    )
    lines = ["# Upload — YouTube", ""]
    lines.append("## Capítulos")
    lines.append("")
    for stamp, title in chapters:
        lines.append(
            f"- {stamp} {_sanitize_chapter_title_value(title)}"
        )
    lines.append("")
    credits_candidates = [
        output / "CREDITS.md",
        output / "_dados" / "relatorios" / "CREDITS.md",
    ]
    credits_path = next(
        (c for c in credits_candidates if c.is_file()),
        credits_candidates[0],
    )
    if credits_path.is_file():
        credits = credits_path.read_text(encoding="utf-8-sig", errors="replace").strip()
        credits = credits.replace("<", "&lt;").replace(">", "&gt;")
        lines.append("## Créditos")
        lines.append("")
        lines.append(credits)
        lines.append("")
    lines.append("## Resumo técnico")
    lines.append("")
    lines.append(f"- Duração editada: {duration:.1f} s" if duration else "- Duração editada: —")
    lines.append(f"- Projeto: `{output.name}`")
    lines.append("- Formato: Kdenlive (.kdenlive) — render via melt quando solicitado")
    job_payload: dict[str, Any] = {}
    if job_state_path is not None:
        try:
            _raw = json.loads(Path(job_state_path).read_text(encoding="utf-8-sig"))
            if isinstance(_raw, dict):
                job_payload = _raw
        except (OSError, ValueError):
            job_payload = {}
    if uses_dados_layout(output, job_payload):
        target = ensure_project_layout(output).relatorios_dir / "YOUTUBE_UPLOAD.md"
    else:
        target = output / "YOUTUBE_UPLOAD.md"
    write_text_atomic(target, "\n".join(lines) + "\n")
    return target


def _dashboard_stage_metrics_section(output: Path) -> str:
    candidates = [
        output / "_dados" / "state" / "run_metrics.json",
        resolve_project_root(output) / "_dados" / "state" / "run_metrics.json",
    ]
    metrics_path = next(
        (path for path in candidates if path.is_file()),
        None,
    )
    if metrics_path is None:
        return ""
    try:
        payload = json.loads(
            metrics_path.read_text(encoding="utf-8-sig")
        )
    except (OSError, ValueError, json.JSONDecodeError):
        return ""
    if not isinstance(payload, dict):
        return ""
    raw_stages = payload.get("stages")
    if not isinstance(raw_stages, dict):
        return ""
    rows: list[str] = []
    for stage in sorted(str(key) for key in raw_stages):
        entry = raw_stages.get(stage)
        if not isinstance(entry, dict):
            continue
        try:
            elapsed = float(entry.get("elapsed_sec") or 0.0)
            count = int(entry.get("count") or 0)
        except (TypeError, ValueError):
            continue
        rows.append(
            "<tr>"
            f"<td>{html.escape(stage)}</td>"
            f"<td>{elapsed:.3f}</td>"
            f"<td>{count}</td>"
            "</tr>"
        )
    if not rows:
        return ""
    return (
        "<section><h2>Tempo por Estágio</h2>"
        "<table><thead><tr><th>Estágio</th><th>Tempo (s)</th>"
        "<th>Execuções</th></tr></thead>"
        f"<tbody>{''.join(rows)}</tbody></table></section>\n"
    )


def _dashboard_json_payload(path: Path | None) -> dict[str, Any]:
    if path is None or not path.is_file():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _dashboard_manifest_payload(
    output: Path,
    job_info: Mapping[str, Any],
    job_state_path: Path | None,
    stage: str,
) -> dict[str, Any]:
    manifests = (
        job_info.get("manifests")
        if isinstance(job_info, Mapping)
        else None
    )
    raw = (
        manifests.get(stage)
        if isinstance(manifests, Mapping)
        else None
    )
    candidates: list[Path] = []
    if isinstance(raw, str) and raw.strip():
        candidate = Path(raw).expanduser()
        if candidate.is_absolute():
            candidates.append(candidate)
        else:
            if job_state_path is not None:
                candidates.append(
                    Path(job_state_path).expanduser().parent / candidate
                )
            candidates.append(output / candidate)
    candidates.extend(
        [
            output / "_dados" / "manifests" / f"{stage}.json",
            output / "manifests" / f"{stage}.json",
            resolve_project_root(output) / "_dados" / "manifests" / f"{stage}.json",
        ]
    )
    seen: set[str] = set()
    for candidate in candidates:
        try:
            key = str(candidate.resolve())
        except OSError:
            key = str(candidate)
        if key in seen:
            continue
        seen.add(key)
        if candidate.is_file():
            return _dashboard_json_payload(candidate)
    return {}


def _dashboard_manifest_asset_count(manifest: Mapping[str, Any]) -> int:
    raw_assets = manifest.get("assets")
    if not isinstance(raw_assets, list):
        return 0
    count = 0
    for asset in raw_assets:
        if not isinstance(asset, Mapping):
            continue
        if asset.get("approved") is False:
            continue
        if str(asset.get("asset_id") or "").endswith("_bg"):
            continue
        count += 1
    return count


def _dashboard_qa_section(
    output: Path,
    *,
    target: Path,
    job_info: Mapping[str, Any],
    job_state_path: Path | None,
    qa_sheets: Sequence[Path],
    shorts_dirs: Sequence[Path],
) -> str:
    reports_dir = output / "_dados" / "relatorios"
    validation = _dashboard_json_payload(
        next(
            (
                path
                for path in (
                    reports_dir / "final_validation_report.json",
                    output / "final_validation_report.json",
                )
                if path.is_file()
            ),
            None,
        )
    )
    qa_raw = _dashboard_json_payload(
        next(
            (
                path
                for path in (
                    reports_dir / "qa_metrics.json",
                    output / "qa_metrics.json",
                )
                if path.is_file()
            ),
            None,
        )
    )
    qa_metrics = (
        qa_raw.get("qa_metrics")
        if isinstance(qa_raw.get("qa_metrics"), Mapping)
        else qa_raw
    )
    if not qa_metrics and isinstance(validation.get("visual_qa"), Mapping):
        qa_metrics = validation["visual_qa"]
    if not qa_metrics and isinstance(validation.get("qa_metrics"), Mapping):
        qa_metrics = validation["qa_metrics"]
    if not isinstance(qa_metrics, Mapping):
        qa_metrics = {}

    validation_ok = (
        validation.get("ok")
        if isinstance(validation.get("ok"), bool)
        else None
    )
    qa_ok = (
        qa_metrics.get("ok")
        if isinstance(qa_metrics.get("ok"), bool)
        else None
    )
    status_value = "—"
    if validation_ok is not None or qa_ok is not None:
        status_value = (
            "PASS"
            if validation_ok is not False and qa_ok is not False
            else "FAIL"
        )
    elif validation.get("status") not in (None, ""):
        status_value = str(validation.get("status"))

    audio_metrics = validation.get("audio_loudness")
    if not isinstance(audio_metrics, Mapping):
        audio_metrics = validation.get("audio")
    lufs_value: Any = (
        audio_metrics.get("effective_lufs")
        if isinstance(audio_metrics, Mapping)
        else None
    )
    if lufs_value is None and isinstance(audio_metrics, Mapping):
        lufs_value = audio_metrics.get("measured_lufs")
    if lufs_value is None:
        lufs_value = validation.get("effective_lufs")
    if lufs_value is None:
        lufs_value = validation.get("lufs")
    if lufs_value is None:
        audio_manifest = _dashboard_manifest_payload(
            output,
            job_info,
            job_state_path,
            "audio",
        )
        audio_meta = audio_manifest.get("meta")
        if isinstance(audio_meta, Mapping):
            lufs_value = (
                audio_meta.get("effective_lufs")
                if audio_meta.get("effective_lufs") is not None
                else audio_meta.get("measured_lufs")
            )
    lufs_display = "—"
    if lufs_value is not None and not isinstance(lufs_value, bool):
        try:
            lufs_number = float(lufs_value)
        except (TypeError, ValueError):
            lufs_number = None
        if lufs_number is not None and math.isfinite(lufs_number):
            lufs_display = f"{lufs_number:.1f}"

    spatial_value: Any = validation.get("spatial_collisions_count")
    if spatial_value is None:
        raw_collisions = validation.get("spatial_collisions")
        if isinstance(raw_collisions, list):
            spatial_value = len(raw_collisions)
        elif isinstance(raw_collisions, int) and not isinstance(
            raw_collisions, bool
        ):
            spatial_value = raw_collisions
    spatial_display = "—" if spatial_value is None else str(spatial_value)

    def _metric_text(key: str) -> str:
        value = qa_metrics.get(key)
        return "—" if value is None else str(value)

    broll_manifest = _dashboard_manifest_payload(
        output,
        job_info,
        job_state_path,
        "broll",
    )
    motion_manifest = _dashboard_manifest_payload(
        output,
        job_info,
        job_state_path,
        "motion",
    )
    broll_count = _dashboard_manifest_asset_count(broll_manifest)
    motion_count = _dashboard_manifest_asset_count(motion_manifest)
    shorts_count = len(shorts_dirs)
    if shorts_count == 0 and output.is_dir():
        shorts_count = sum(
            1
            for path in output.rglob("SHORTS_UPLOAD.md")
            if path.is_file()
        )

    sheet_path = next(
        (
            path
            for path in qa_sheets
            if path.name == "qa_contact_sheet.png" and path.is_file()
        ),
        None,
    )
    if sheet_path is None:
        sheet_path = next(
            (
                path
                for path in (
                    reports_dir / "qa_contact_sheet.png",
                    output / "qa_contact_sheet.png",
                )
                if path.is_file()
            ),
            None,
        )
    if sheet_path is not None:
        sheet_href = html.escape(
            _relative_link(target.parent, sheet_path),
            quote=True,
        )
        sheet_cell = (
            f'<a href="{sheet_href}">qa_contact_sheet.png</a>'
        )
    else:
        sheet_cell = "—"

    rows = [
        ("status", html.escape(str(status_value), quote=True)),
        ("LUFS", html.escape(lufs_display, quote=True)),
        (
            "black_frames_count",
            html.escape(_metric_text("black_frames_count"), quote=True),
        ),
        (
            "letterbox_bars_count",
            html.escape(_metric_text("letterbox_bars_count"), quote=True),
        ),
        (
            "spatial_collisions",
            html.escape(spatial_display, quote=True),
        ),
        ("B-rolls", html.escape(str(broll_count), quote=True)),
        ("MoGraphs", html.escape(str(motion_count), quote=True)),
        ("Shorts", html.escape(str(shorts_count), quote=True)),
        ("qa_contact_sheet.png", sheet_cell),
    ]
    body = "".join(
        f"<tr><th>{html.escape(label, quote=True)}</th>"
        f"<td>{value}</td></tr>"
        for label, value in rows
    )
    return (
        '<section class="qa-summary"><h2>QA</h2>'
        f"<table><tbody>{body}</tbody></table></section>\n"
    )


def build_project_dashboard_html(
    output_dir: Path,
    *,
    job_state_path: Path | None = None,
) -> Path:
    """Write an offline ``dashboard.html`` linking the project artifacts."""
    output = Path(output_dir).expanduser()
    output.mkdir(parents=True, exist_ok=True)
    job_info: dict[str, Any] = {}
    if job_state_path is not None:
        try:
            payload = json.loads(Path(job_state_path).read_text(encoding="utf-8-sig"))
            if isinstance(payload, dict):
                job_info = payload
        except (OSError, ValueError, json.JSONDecodeError):
            job_info = {}
    if uses_dados_layout(output, job_info):
        target = ensure_project_layout(output).relatorios_dir / "dashboard.html"
    else:
        target = output / "dashboard.html"

    def links_for(patterns: list[str]) -> list[Path]:
        found: list[Path] = []
        for pattern in patterns:
            found.extend(sorted(output.glob(pattern)))
        seen: set[str] = set()
        unique: list[Path] = []
        for path in found:
            if path.is_file() and str(path) not in seen:
                seen.add(str(path))
                unique.append(path)
        return unique

    finals = links_for(["*_final.kdenlive"])
    kdenlives = links_for(["*.kdenlive"])
    ordered_kdenlives = finals + [path for path in kdenlives if path not in finals]
    qa_sheets = links_for(
        [
            "qa_contact_sheet.png",
            "*/qa_contact_sheet.png",
            "_dados/relatorios/qa_contact_sheet.png",
            "*/_dados/relatorios/qa_contact_sheet.png",
        ]
    )
    thumb_sheets = links_for(
        [
            "thumbnails/thumbnails_sheet.png",
            "_dados/relatorios/thumbnails/thumbnails_sheet.png",
        ]
    )
    qa_sheets = qa_sheets + [path for path in thumb_sheets if path not in qa_sheets]
    reviews = links_for(["review*.html", "_dados/revisao/review*.html"])
    shorts_dirs = (
        sorted(
            path for path in output.iterdir() if path.is_dir() and path.name.startswith("short_")
        )
        if output.is_dir()
        else []
    )

    def link_list(paths: list[Path]) -> str:
        if not paths:
            return "<li>—</li>"
        items = []
        for path in paths:
            href = html.escape(_relative_link(target.parent, path), quote=True)
            items.append(f'<li><a href="{href}">{html.escape(path.name)}</a></li>')
        return "\n".join(items)

    def shorts_list() -> str:
        if not shorts_dirs:
            return "<li>—</li>"
        items = []
        for directory in shorts_dirs:
            clips = sorted(directory.glob("*.kdenlive"))
            sheets = sorted(directory.glob("_dados/relatorios/qa_contact_sheet.png"))
            sheets += sorted(directory.glob("qa_contact_sheet.png"))
            label = html.escape(directory.name)
            if clips:
                href = html.escape(_relative_link(target.parent, clips[0]), quote=True)
                label = f'<a href="{href}">{label}</a>'
            suffix_parts: list[str] = []
            upload_md = next(
                (
                    candidate
                    for candidate in (
                        directory / "_dados" / "relatorios" / "SHORTS_UPLOAD.md",
                        directory / "SHORTS_UPLOAD.md",
                    )
                    if candidate.is_file()
                ),
                directory / "SHORTS_UPLOAD.md",
            )
            if upload_md.is_file():
                upload_href = html.escape(_relative_link(target.parent, upload_md), quote=True)
                suffix_parts.append(f'<a href="{upload_href}">SHORTS_UPLOAD.md</a>')
            if sheets:
                sheet_href = html.escape(_relative_link(target.parent, sheets[0]), quote=True)
                suffix_parts.append(f'<a href="{sheet_href}">qa_contact_sheet.png</a>')
            suffix = " — " + " — ".join(suffix_parts) if suffix_parts else ""
            items.append(f"<li>{label}{suffix}</li>")
        return "\n".join(items)

    def _first_existing(candidates: list[Path]) -> Path:
        return next((c for c in candidates if c.is_file()), candidates[0])

    optional_files = [
        (
            "CREDITS.md",
            _first_existing(
                [
                    output / "CREDITS.md",
                    output / "_dados" / "relatorios" / "CREDITS.md",
                ]
            ),
        ),
        (
            "YOUTUBE_UPLOAD.md",
            _first_existing(
                [
                    output / "_dados" / "relatorios" / "YOUTUBE_UPLOAD.md",
                    output / "YOUTUBE_UPLOAD.md",
                ]
            ),
        ),
        (
            "final_validation_report.json",
            _first_existing(
                [
                    output / "final_validation_report.json",
                    output / "_dados" / "relatorios" / "final_validation_report.json",
                ]
            ),
        ),
        (
            "motion_apply_result.json",
            output / "motion_apply_result.json",
        ),
    ]
    optional_items = []
    for label, path in optional_files:
        if path.is_file():
            href = html.escape(_relative_link(target.parent, path), quote=True)
            optional_items.append(f'<li><a href="{href}">{html.escape(label)}</a></li>')
        else:
            optional_items.append(f"<li>{html.escape(label)} —</li>")

    source_video = html.escape(str(job_info.get("source_video") or "—"))
    stages = html.escape(
        ", ".join(str(item) for item in job_info.get("completed_stages") or []) or "—"
    )
    stage_metrics_section = _dashboard_stage_metrics_section(output)
    qa_section = _dashboard_qa_section(
        output,
        target=target,
        job_info=job_info,
        job_state_path=job_state_path,
        qa_sheets=qa_sheets,
        shorts_dirs=shorts_dirs,
    )
    document = f"""<!doctype html>
<html lang="pt-BR"><head><meta charset="utf-8">
<title>VF Studio — Dashboard</title>
<style>
body {{ font-family: sans-serif; background: #0f172a; color: #f8fafc; margin: 2rem; }}
a {{ color: #38bdf8; }}
section {{ margin-bottom: 1.5rem; }}
table {{ border-collapse: collapse; min-width: 20rem; }}
th, td {{ border: 1px solid #334155; padding: 0.35rem 0.65rem; text-align: left; }}
</style></head><body>
<h1>VF Studio — Dashboard do projeto</h1>
<p>Fonte: {source_video}<br>Etapas concluídas: {stages}</p>
{stage_metrics_section}
{qa_section}
<section><h2>Projeto final (.kdenlive)</h2><ul>
{link_list(ordered_kdenlives)}
</ul></section>
<section><h2>Validação e motion</h2><ul>
{chr(10).join(optional_items)}
</ul></section>
<section><h2>Revisão</h2><ul>
{link_list(reviews)}
</ul></section>
<section><h2>QA visual</h2><ul>
{link_list(qa_sheets)}
</ul></section>
<section><h2>Shorts</h2><ul>
{shorts_list()}
</ul></section>
</body></html>
"""
    return _write_text_atomic(target, document)


_REFERENCE_KEYS = {
    "path",
    "local_path",
    "kdenlive_path",
    "edited_transcript_path",
    "base_timeline_path",
    "source_video",
    "base_video",
    "dialogue_wav_path",
    "cut_aligned_words_path",
    "source_transcript_path",
    "audio_envelope_path",
    "scene_map_path",
}


def _collect_refs_from_node(
    node: Any,
    base: Path,
    paths: set[str],
    names: set[str],
) -> None:
    if isinstance(node, dict):
        for key, value in node.items():
            if key in _REFERENCE_KEYS and isinstance(value, str) and value:
                resolved = Path(value.replace("\\", "/")).expanduser()
                if not resolved.is_absolute():
                    resolved = base / resolved
                try:
                    resolved_key = str(resolved.resolve())
                except OSError:
                    resolved_key = str(resolved)
                paths.add(os.path.normcase(resolved_key))
                names.add(os.path.normcase(Path(value.replace("\\", "/")).name))
            _collect_refs_from_node(value, base, paths, names)
    elif isinstance(node, list):
        for item in node:
            _collect_refs_from_node(item, base, paths, names)


def collect_referenced_media_paths(
    output_dir: Path,
) -> tuple[set[str], set[str]]:
    """Collect every media path referenced anywhere under a project.

    Recursively walks ``output_dir`` (including derived subfolders
    such as ``short_*``) reading manifests, job states, base
    timelines and ``<property name="resource">`` entries of every
    ``.kdenlive``. Corrupt auxiliary files are skipped safely.
    Returns ``(resolved_paths, basenames)`` norm-cased.
    """
    output = Path(output_dir).expanduser()
    paths: set[str] = set()
    names: set[str] = set()
    if not output.is_dir():
        return paths, names
    import re as _re

    for candidate in sorted(output.rglob("*")):
        if not candidate.is_file():
            continue
        suffix = candidate.suffix.casefold()
        try:
            if suffix == ".json":
                payload = json.loads(candidate.read_text(encoding="utf-8-sig"))
                _collect_refs_from_node(payload, candidate.parent, paths, names)
            elif suffix == ".kdenlive":
                text = candidate.read_text(encoding="utf-8-sig", errors="ignore")
                for raw in _re.findall(
                    r'<property name="resource">([^<]+)</property>',
                    text,
                ):
                    _collect_refs_from_node(
                        {"path": raw.strip()},
                        candidate.parent,
                        paths,
                        names,
                    )
        except (OSError, ValueError, json.JSONDecodeError):
            continue
    return paths, names


def clean_project_cache(
    output_dir: Path,
    *,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Remove unreferenced pool downloads and loose ``.tmp`` files."""
    output = Path(output_dir).expanduser()
    manifests_dirs = [
        candidate
        for candidate in (
            output / "_dados" / "manifests",
            output / "manifests",
        )
        if candidate.is_dir()
    ]
    if not manifests_dirs:
        raise FileNotFoundError("manifests_not_found")
    referenced_paths: set[str] = set()
    referenced_names: set[str] = set()
    manifest_paths = [
        path for manifests_dir in manifests_dirs for path in sorted(manifests_dir.glob("*.json"))
    ]
    for manifest_path in manifest_paths:
        try:
            payload = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            raise ValueError("invalid_manifest_json") from exc
        if not isinstance(payload, dict):
            raise ValueError("invalid_manifest_json")

        def add_reference(raw: object, _manifest_path: Path = manifest_path) -> None:
            if not isinstance(raw, str) or not raw:
                return
            resolved = Path(raw).expanduser()
            if not resolved.is_absolute():
                bases = [
                    output,
                    resolve_project_root(_manifest_path),
                    _manifest_path.parent,
                ]
                resolved = next(
                    (base / resolved for base in bases if (base / resolved).exists()),
                    output / resolved,
                )
            referenced_paths.add(os.path.normcase(str(resolved.resolve())))
            referenced_names.add(os.path.normcase(Path(raw).name))

        assets = payload.get("assets")
        if isinstance(assets, list):
            for asset in assets:
                if isinstance(asset, dict):
                    add_reference(asset.get("path"))
        meta = payload.get("meta")
        if isinstance(meta, dict):
            add_reference(meta.get("dialogue_wav_path"))
        add_reference(payload.get("kdenlive_path"))
    _extra_paths, _extra_names = collect_referenced_media_paths(output)
    referenced_paths |= _extra_paths
    referenced_names |= _extra_names

    preserved_names = {
        "broll_catalog.json",
        "audio_catalog.json",
        "search_cache.json",
    }
    candidates: list[Path] = []
    for pool_dir in (
        output / "broll_pool",
        output / "audio_pool",
        output / "_dados" / "assets" / "broll",
        output / "_dados" / "assets" / "audio",
    ):
        if pool_dir.is_dir():
            candidates.extend(path for path in pool_dir.iterdir() if path.is_file())
    if output.is_dir():
        candidates.extend(output.glob("*.tmp"))
        candidates.extend(output.glob(".*.tmp*"))
        for subdir_name in (
            "assets",
            "cache",
            "_dados/assets",
            "_dados/cache",
            "_dados/intermediarios",
        ):
            subdir = output / subdir_name
            if subdir.is_dir():
                candidates.extend(path for path in subdir.rglob("*.tmp") if path.is_file())
                candidates.extend(path for path in subdir.rglob(".*.tmp*") if path.is_file())
    removed: list[str] = []
    kept = 0
    kept_referenced_count = 0
    freed_bytes = 0
    remaining_bytes = 0

    def _size(path: Path) -> int:
        try:
            return int(path.stat().st_size)
        except OSError:
            return 0

    for candidate in sorted(set(candidates)):
        if candidate.name in preserved_names:
            kept += 1
            remaining_bytes += _size(candidate)
            continue
        if os.path.normcase(str(candidate.resolve())) in referenced_paths:
            kept += 1
            kept_referenced_count += 1
            remaining_bytes += _size(candidate)
            continue
        if os.path.normcase(candidate.name) in referenced_names:
            kept += 1
            kept_referenced_count += 1
            remaining_bytes += _size(candidate)
            continue
        try:
            relative = candidate.relative_to(output).as_posix()
        except ValueError:
            relative = candidate.name
        removed.append(relative)
        freed_bytes += _size(candidate)
        if not dry_run:
            candidate.unlink()
    return {
        "ok": True,
        "dry_run": bool(dry_run),
        "removed": removed,
        "removed_count": len(removed),
        "kept_count": kept,
        "kept_referenced_count": kept_referenced_count,
        "freed_bytes": int(freed_bytes),
        "remaining_bytes": int(remaining_bytes),
        "retention_reason": "retained_referenced_or_processed_assets",
        "pool_vs_assets_note": (
            "originais nao referenciados no pool sao removidos; "
            "copias processadas em assets/ sao mantidas"
        ),
    }


_REFRESH_ORDER = ("audio", "captions")
_REFRESH_CLI = {"audio": "vf-audio", "captions": "vf-captions"}


def _refresh_command(stage: str, job_path: Path) -> list[str] | None:
    """Resolve the sibling replay command without importing it."""
    command_name = _REFRESH_CLI[stage]
    executable = shutil.which(command_name)
    if executable:
        return [executable, "replay", str(job_path)]
    sibling_dir = Path(__file__).resolve().parents[2].parent / command_name
    if (sibling_dir / "pyproject.toml").is_file() and shutil.which("uv"):
        return [
            "uv",
            "run",
            "--project",
            str(sibling_dir),
            command_name,
            "replay",
            str(job_path),
        ]
    return None


def _replay_spec_for(job: JobState, job_path: Path, stage: str) -> Any:
    """Read ``meta["replay_spec"]`` from a stage manifest, if any."""
    raw = (job.manifests or {}).get(stage)
    if not raw:
        return None
    manifest_path = Path(raw).expanduser()
    if not manifest_path.is_absolute():
        manifest_path = job_path.parent / manifest_path
    try:
        payload = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, json.JSONDecodeError):
        return None
    if not isinstance(payload, dict):
        return None
    meta = payload.get("meta")
    if not isinstance(meta, dict):
        return None
    spec = meta.get("replay_spec")
    return spec if spec else None


def refresh_downstream_stages(
    job_state_path: Path | str,
    *,
    stages: Sequence[str] | None = None,
    runner: Callable[[list[str]], Any] | None = None,
) -> dict[str, Any]:
    """Replay stale downstream stages via sibling CLIs (decoupled).

    Reads ``JobState.stale_stages`` (or an explicit ``stages`` list),
    replays ``audio`` then ``captions`` through their ``replay``
    subcommands when the stage manifest carries a
    ``meta["replay_spec"]``, clears refreshed stages from
    ``stale_stages`` and reports the rest as ``skipped``. Never
    imports sibling packages; ``runner`` is injectable for tests.
    """
    job_path = Path(job_state_path).expanduser().resolve()
    try:
        job = read_json_model(job_path, JobState)
    except Exception:  # noqa: BLE001 - reported, never raised
        return {
            "ok": False,
            "refreshed": [],
            "skipped": [
                {
                    "stage": stage,
                    "reason": "job_state_unavailable",
                }
                for stage in _REFRESH_ORDER
            ],
            "remaining_stale": [],
        }
    stale = list(job.stale_stages or [])
    wanted = list(stale if stages is None else stages)
    triggers = {"broll", "motion"}
    skipped: list[dict[str, str]] = [
        {"stage": stage, "reason": "unknown_stage"}
        for stage in wanted
        if stage not in _REFRESH_ORDER and stage not in triggers
    ]
    ordered = [stage for stage in _REFRESH_ORDER if stage in wanted]
    if not ordered and any(stage in triggers for stage in wanted):
        # A broll/motion change refreshes whatever downstream
        # stages are currently marked stale.
        ordered = [stage for stage in _REFRESH_ORDER if stage in stale]
    if not ordered and not skipped:
        return {
            "ok": True,
            "refreshed": [],
            "skipped": [],
            "remaining_stale": list(stale),
        }
    run = runner if runner is not None else subprocess.run
    refreshed: list[str] = []
    for stage in ordered:
        if _replay_spec_for(job, job_path, stage) is None:
            skipped.append({"stage": stage, "reason": "replay_spec_missing"})
            continue
        command = _refresh_command(stage, job_path)
        if command is None:
            skipped.append({"stage": stage, "reason": "cli_unavailable"})
            continue
        try:
            result = run(command)
        except Exception as exc:  # noqa: BLE001 - reported per stage
            skipped.append(
                {
                    "stage": stage,
                    "reason": f"runner_failed:{type(exc).__name__}",
                }
            )
            continue
        returncode = result if isinstance(result, int) else getattr(result, "returncode", 0)
        if returncode:
            skipped.append(
                {
                    "stage": stage,
                    "reason": f"runner_exit_{returncode}",
                }
            )
            continue
        refreshed.append(stage)
    remaining = [stage for stage in stale if stage not in refreshed]
    if refreshed:
        write_json_atomic(
            job_path,
            job.model_copy(update={"stale_stages": remaining}),
        )
    return {
        "ok": True,
        "refreshed": refreshed,
        "skipped": skipped,
        "remaining_stale": remaining,
    }


@dataclass(frozen=True)
class ProjectLayout:
    """Clean-folder layout: finals at root, everything else in ``_dados/``."""

    root: Path
    dados_dir: Path
    state_dir: Path
    manifests_dir: Path
    broll_dir: Path
    motion_dir: Path
    audio_dir: Path
    legendas_dir: Path
    revisao_dir: Path
    relatorios_dir: Path
    intermediarios_dir: Path

    def as_dict(self) -> dict[str, str]:
        return {
            "root": str(self.root),
            "dados": str(self.dados_dir),
            "state": str(self.state_dir),
            "manifests": str(self.manifests_dir),
            "assets_broll": str(self.broll_dir),
            "assets_motion": str(self.motion_dir),
            "assets_audio": str(self.audio_dir),
            "legendas": str(self.legendas_dir),
            "revisao": str(self.revisao_dir),
            "relatorios": str(self.relatorios_dir),
            "intermediarios": str(self.intermediarios_dir),
        }


def ensure_project_layout(output_dir: Path | str) -> ProjectLayout:
    """Create the ``_dados/`` tree under ``output_dir`` (idempotent)."""
    root = Path(output_dir).expanduser().resolve()
    dados = root / "_dados"
    layout = ProjectLayout(
        root=root,
        dados_dir=dados,
        state_dir=dados / "state",
        manifests_dir=dados / "manifests",
        broll_dir=dados / "assets" / "broll",
        motion_dir=dados / "assets" / "motion",
        audio_dir=dados / "assets" / "audio",
        legendas_dir=dados / "legendas",
        revisao_dir=dados / "revisao",
        relatorios_dir=dados / "relatorios",
        intermediarios_dir=dados / "intermediarios",
    )
    for directory in (
        layout.state_dir,
        layout.manifests_dir,
        layout.broll_dir,
        layout.motion_dir,
        layout.audio_dir,
        layout.legendas_dir,
        layout.revisao_dir,
        layout.relatorios_dir,
        layout.intermediarios_dir,
    ):
        directory.mkdir(parents=True, exist_ok=True)
    return layout


def find_project_file(output_dir: Path | str, category: str, filename: str) -> Path:
    """Locate ``filename`` in ``_dados/<category>/`` (legacy root fallback)."""
    root = Path(output_dir).expanduser()
    clean_category = str(category).strip().strip("/")
    dados_candidate = root / "_dados" / clean_category / filename
    if dados_candidate.is_file():
        return dados_candidate
    legacy_candidate = root / filename
    if legacy_candidate.is_file():
        return legacy_candidate
    return dados_candidate


def _tidy_target_dir(layout: ProjectLayout, path: Path) -> Path:
    suffix = path.suffix.lower()
    if path.name.endswith("_catalog.json"):
        return layout.state_dir
    if suffix in {".ass", ".srt"} or path.name == "caption_plan.json":
        return layout.legendas_dir
    if suffix in {".html", ".htm", ".png", ".jpg", ".jpeg", ".webp"}:
        return layout.revisao_dir
    if suffix in {".md", ".txt"}:
        return layout.relatorios_dir
    if suffix == ".json":
        return layout.state_dir
    return layout.intermediarios_dir


def _unique_destination(target: Path) -> Path:
    if not target.exists():
        return target
    counter = 1
    candidate = target.with_name(f"{target.stem}_{counter}{target.suffix}")
    while candidate.exists():
        counter += 1
        candidate = target.with_name(f"{target.stem}_{counter}{target.suffix}")
    return candidate


def _job_state_score(payload: dict[str, Any]) -> int:
    return len(payload.get("completed_stages") or []) + len(payload.get("manifests") or {})


def _merge_job_state_into(dest: Path, incoming: Path) -> None:
    """Merge a root job state into the `_dados/state` one (no `_1`).

    The more advanced job (completed stages + manifests, then
    newest mtime) wins wholesale; completed/manifests are unioned
    and missing path fields are filled from the loser.
    """
    try:
        dest_payload = json.loads(dest.read_text(encoding="utf-8-sig"))
        incoming_payload = json.loads(incoming.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, json.JSONDecodeError):
        _shutil_move = shutil.move
        _shutil_move(
            str(incoming),
            str(_unique_destination(dest)),
        )
        return
    if not isinstance(dest_payload, dict) or not isinstance(incoming_payload, dict):
        shutil.move(str(incoming), str(_unique_destination(dest)))
        return
    dest_score = _job_state_score(dest_payload)
    incoming_score = _job_state_score(incoming_payload)
    if incoming_score > dest_score or (
        incoming_score == dest_score and incoming.stat().st_mtime >= dest.stat().st_mtime
    ):
        winner, loser = incoming_payload, dest_payload
    else:
        winner, loser = dest_payload, incoming_payload
    merged = dict(winner)
    completed = list(
        dict.fromkeys(
            [
                *(winner.get("completed_stages") or []),
                *(loser.get("completed_stages") or []),
            ]
        )
    )
    merged["completed_stages"] = completed
    merged["manifests"] = {
        **(loser.get("manifests") or {}),
        **(winner.get("manifests") or {}),
    }
    stale = [
        stage
        for stage in dict.fromkeys(
            [
                *(winner.get("stale_stages") or []),
                *(loser.get("stale_stages") or []),
            ]
        )
        if stage not in completed
    ]
    merged["stale_stages"] = stale
    for field in _JOB_PATH_FIELDS + ("project_dir", "channel_profile"):
        if not merged.get(field) and loser.get(field):
            merged[field] = loser[field]
    merged_inputs = _merge_input_specs(
        winner.get("inputs"),
        loser.get("inputs"),
    )
    if merged_inputs:
        merged["inputs"] = [
            spec.model_dump(mode="json") for spec in merged_inputs
        ]
    elif not isinstance(merged.get("inputs"), list):
        merged["inputs"] = []
    write_json_atomic(dest, merged)
    incoming.unlink(missing_ok=True)


_WORKSPACE_MARKERS = {
    "opencode.json",
    "AGENTS.md",
    "MCP_GUIDES",
    ".opencode",
}
_PROTECTED_ROOT_NAMES = {
    "opencode.json",
    "opencode.json.bak",
    "AGENTS.md",
    "LEIA-ME.txt",
    ".env",
    ".gitignore",
}
_PROTECTED_ROOT_NAMES_FOLDED = {name.casefold() for name in _PROTECTED_ROOT_NAMES}


def _root_job_state_files(root: Path) -> list[Path]:
    found: dict[str, Path] = {}
    for base in (root, root / "_dados" / "state"):
        if not base.is_dir():
            continue
        for candidate in sorted(base.iterdir()):
            if not candidate.is_file():
                continue
            name = candidate.name
            if name == "job_state.json" or name.endswith("_job_state.json"):
                found[str(candidate.resolve())] = candidate
    return [found[key] for key in sorted(found)]


def _protected_source_video_names(root: Path) -> set[str]:
    names: set[str] = set()
    for job_path in _root_job_state_files(root):
        try:
            payload = json.loads(job_path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError, json.JSONDecodeError):
            continue
        if not isinstance(payload, dict):
            continue
        raw = payload.get("source_video")
        if not isinstance(raw, str) or not raw.strip():
            continue
        name = Path(raw.replace("\\", "/")).expanduser().name
        if name:
            names.add(name.casefold())
    return names


def _is_protected_root_name(
    name: str,
    protected_source_names: set[str],
) -> bool:
    folded = name.casefold()
    return (
        folded in _PROTECTED_ROOT_NAMES_FOLDED
        or folded in protected_source_names
        or (folded.startswith("vf_") and folded.endswith("_guide.md"))
        or folded.endswith(".kdenlive.ass")
    )


def _validate_tidy_target(root: Path, *, force: bool) -> None:
    if force:
        return
    if root.is_dir() and any((root / marker).exists() for marker in _WORKSPACE_MARKERS):
        raise ValueError(
            "unsafe_organize_target_workspace: directory looks like an "
            "OpenCode workspace root, pass the project output "
            "subdirectory instead"
        )
    has_project = root.is_dir() and (
        (root / "_dados").is_dir()
        or any(root.glob("*.kdenlive"))
        or bool(_root_job_state_files(root))
    )
    if not has_project:
        raise ValueError(
            "unsafe_organize_target_not_project: directory has no vf-studio project outputs"
        )


def _tidy_keep_set(
    root: Path,
    final_kdenlive: Path | str | None,
    final_mp4: Path | str | None,
) -> set[Path]:
    keep: set[Path] = set()
    kdenlive_files = sorted(root.glob("*.kdenlive"))
    if final_kdenlive is not None:
        keep.add(Path(final_kdenlive).expanduser().resolve())
    elif kdenlive_files:
        finals = [path for path in kdenlive_files if path.name.endswith("final.kdenlive")]
        chosen = finals[0] if finals else max(kdenlive_files, key=lambda p: p.stat().st_mtime)
        keep.add(chosen.resolve())
    if final_mp4 is not None:
        keep.add(Path(final_mp4).expanduser().resolve())
    else:
        for candidate in sorted(root.glob("*final.mp4")):
            keep.add(candidate.resolve())
    for kept_path in list(keep):
        if kept_path.suffix.lower() == ".kdenlive":
            sidecar = kept_path.with_name(f"{kept_path.name}.ass")
            if sidecar.is_file():
                keep.add(sidecar.resolve())
    return keep


def _dry_run_tidy(
    root: Path,
    keep: set[Path],
    protected_source_names: set[str],
) -> dict[str, Any]:
    would_move: list[str] = []
    kept_root: list[str] = []
    protected_skipped: list[str] = []
    for candidate in sorted(root.iterdir(), key=lambda p: p.name):
        if candidate.name == "_dados" or candidate.name.startswith("short_"):
            kept_root.append(candidate.name)
            continue
        if candidate.is_file() and _is_protected_root_name(candidate.name, protected_source_names):
            protected_skipped.append(candidate.name)
            kept_root.append(candidate.name)
            continue
        if candidate.is_dir():
            if candidate.name == "manifests":
                for child in sorted(candidate.iterdir(), key=lambda p: p.name):
                    would_move.append(child.name)
            elif candidate.name == "assets":
                for child in sorted(candidate.iterdir(), key=lambda p: p.name):
                    if child.is_dir():
                        for grandchild in sorted(child.iterdir(), key=lambda p: p.name):
                            would_move.append(grandchild.name)
            elif candidate.name == "stages":
                would_move.append("stages/")
            else:
                kept_root.append(candidate.name)
            continue
        if not candidate.is_file():
            continue
        if candidate.resolve() in keep:
            kept_root.append(candidate.name)
            continue
        would_move.append(candidate.name)
    return {
        "ok": True,
        "dry_run": True,
        "would_move": sorted(would_move),
        "kept_root": sorted(kept_root),
        "protected_skipped": sorted(protected_skipped),
    }


def tidy_project_output(
    output_dir: Path | str,
    *,
    final_kdenlive: Path | str | None = None,
    final_mp4: Path | str | None = None,
    dry_run: bool = False,
    force: bool = False,
) -> dict[str, Any]:
    """Move loose non-final files at the project root into ``_dados/``.

    Refuses OpenCode workspace roots and non-project directories unless
    ``force=True``. Protected metadata, guide files, native subtitle
    sidecars and job ``source_video`` files never leave the root.
    """
    import shutil as _shutil

    root = Path(output_dir).expanduser().resolve()
    _validate_tidy_target(root, force=force)
    keep = _tidy_keep_set(root, final_kdenlive, final_mp4)
    protected_source_names = _protected_source_video_names(root)
    if dry_run:
        return _dry_run_tidy(root, keep, protected_source_names)
    layout = ensure_project_layout(root)
    moved: list[str] = []
    protected_skipped: list[str] = []
    for candidate in sorted(root.iterdir(), key=lambda p: p.name):
        if candidate.name == "_dados" or candidate.name.startswith("short_"):
            continue
        if candidate.is_file() and _is_protected_root_name(candidate.name, protected_source_names):
            protected_skipped.append(candidate.name)
            continue
        if candidate.is_dir():
            if candidate.name == "manifests":
                for child in sorted(candidate.iterdir(), key=lambda p: p.name):
                    target = _unique_destination(layout.manifests_dir / child.name)
                    _shutil.move(str(child), str(target))
                    moved.append(child.name)
                candidate.rmdir()
            elif candidate.name == "assets":
                for child in sorted(candidate.iterdir(), key=lambda p: p.name):
                    if child.is_dir():
                        dest_dir = layout.dados_dir / "assets" / child.name
                        dest_dir.mkdir(parents=True, exist_ok=True)
                        for grandchild in sorted(child.iterdir(), key=lambda p: p.name):
                            target = _unique_destination(dest_dir / grandchild.name)
                            _shutil.move(str(grandchild), str(target))
                            moved.append(grandchild.name)
                        child.rmdir()
                candidate.rmdir()
            elif candidate.name == "stages":
                target = _unique_destination(layout.intermediarios_dir / "stages")
                _shutil.move(str(candidate), str(target))
                moved.append("stages/")
            continue
        if not candidate.is_file():
            continue
        if candidate.resolve() in keep:
            continue
        if candidate.suffix == ".json" and (
            candidate.name == "job_state.json" or candidate.name.endswith("_job_state.json")
        ):
            dest = layout.state_dir / candidate.name
            if dest.is_file() and dest.resolve() != candidate.resolve():
                _merge_job_state_into(dest, candidate)
                moved.append(candidate.name)
                continue
        target_dir = _tidy_target_dir(layout, candidate)
        target = _unique_destination(target_dir / candidate.name)
        _shutil.move(str(candidate), str(target))
        moved.append(candidate.name)
    return {
        "ok": True,
        "output_dir": str(root),
        "dry_run": False,
        "kept": sorted(path.name for path in keep if path.is_file()),
        "kept_root": sorted(p.name for p in root.iterdir()),
        "protected_skipped": sorted(protected_skipped),
        "moved": moved,
        "layout": layout.as_dict(),
    }


def record_stage_metric(
    output_dir: Path | str,
    stage: str,
    elapsed_sec: float,
    meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Accumulate a stage timing in ``_dados/state/run_metrics.json``."""
    layout = ensure_project_layout(output_dir)
    path = layout.state_dir / "run_metrics.json"
    metrics: dict[str, Any] = {}
    if path.is_file():
        try:
            payload = json.loads(path.read_text(encoding="utf-8-sig"))
            if isinstance(payload, dict):
                metrics = payload
        except (OSError, ValueError, json.JSONDecodeError):
            metrics = {}
    stages = metrics.get("stages")
    if not isinstance(stages, dict):
        stages = {}
    entry = stages.get(stage)
    if not isinstance(entry, dict):
        entry = {}
    total = float(entry.get("elapsed_sec") or 0.0) + float(elapsed_sec)
    count = int(entry.get("count") or 0) + 1
    entry = {
        "elapsed_sec": round(total, 3),
        "count": count,
        "last_meta": dict(meta or {}),
    }
    stages[stage] = entry
    runs = metrics.get("runs")
    if not isinstance(runs, list):
        runs = []
    runs.append(
        {
            "stage": stage,
            "elapsed_sec": round(float(elapsed_sec), 3),
            "meta": dict(meta or {}),
        }
    )
    metrics = {"stages": stages, "runs": runs}
    write_text_atomic(path, json.dumps(metrics, ensure_ascii=False, indent=2) + "\n")
    return metrics
