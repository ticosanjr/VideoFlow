"""Deterministic audit of VideoFlow Studio execution artifacts.

The auditor walks a showcase output or project directory, parses every
relevant JSON/Markdown/Kdenlive artifact without crashing on corrupt files,
performs the mandatory cross-checks and renders a structured JSON payload
plus a detailed Markdown report (``RESULTADOS_AUDITORIA.md``).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
import unicodedata
import xml.etree.ElementTree as ET
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

from .workspace import write_text_atomic

MCP_NAMES: tuple[str, ...] = (
    "vf-cut",
    "vf-decup",
    "vf-broll",
    "vf-mograph",
    "vf-captions",
    "vf-audio",
    "vf-shorts",
    "vf-vault",
    "vf-planner",
    "vf-orchestrator",
)

_SKIP_DIRS = frozenset(
    {
        ".git",
        ".venv",
        "__pycache__",
        ".pytest_cache",
        ".ruff_cache",
        ".mypy_cache",
        "releases",
        "Legado",
        "_cache",
        "_vf_cache",
        "_decup_cache",
        "probe_cache",
    }
)
_MOJIBAKE_RE = re.compile(r"\ufffd|Ã£|Ã§|Ã³")
_REPORT_NAME = "RESULTADOS_AUDITORIA.md"
_BOTTLENECK_SEC = 30.0
_AGGREGATE_STAGE_BUDGET_SEC: dict[str, float] = {
    "engine_vf_cut": 120.0,
    "engine_vf_decup": 120.0,
    "style_projects": 60.0,
    "shorts": 60.0,
}
_DRIFT_LIMIT_SEC = 1.0
_GOLDEN_STRICT_SILENCE_MS = 600
_AGGREGATE_TIMING_KEYS = frozenset(
    {"total", "total_sec", "elapsed_sec", "wall_sec"}
)
_PROPAGATED_WARNING_DOCUMENTS = frozenset(
    {
        "run_summary.json",
        "showcase_report.json",
        "final_validation_report.json",
    }
)
_WARNING_STAGE_PREFIXES: tuple[str, ...] = (
    "decup",
    "broll",
    "mograph",
    "motion",
    "audio",
    "captions",
    "shorts",
    "validation",
    "finalize",
    "pipeline",
    "vault",
    "plan",
)

_MCP_BY_PREFIX = {
    "vf-cut": "vf-cut",
    "vf_cut": "vf-cut",
    "vf-decup": "vf-decup",
    "vf_decup": "vf-decup",
    "vf-broll": "vf-broll",
    "vf_broll": "vf-broll",
    "vf-mograph": "vf-mograph",
    "vf_mograph": "vf-mograph",
    "vf-captions": "vf-captions",
    "vf_captions": "vf-captions",
    "vf-audio": "vf-audio",
    "vf_audio": "vf-audio",
    "vf-shorts": "vf-shorts",
    "vf_shorts": "vf-shorts",
    "vf-vault": "vf-vault",
    "vf_vault": "vf-vault",
    "vf-planner": "vf-planner",
    "vf_planner": "vf-planner",
    "vf-orchestrator": "vf-orchestrator",
    "vf_orchestrator": "vf-orchestrator",
}


def _fmt_value(value: Any) -> str:
    if isinstance(value, bool):
        return "True" if value else "False"
    if isinstance(value, (dict, list, tuple)):
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    if value is None:
        return "None"
    return str(value)


def _join_path(prefix: str, key: str) -> str:
    return f"{prefix}.{key}" if prefix else key


def _infer_mcp(relative_path: str, default: str = "vf-orchestrator") -> str:
    lower = relative_path.replace("\\", "/").lower()
    parts = lower.split("/")
    if "vf_decup" in lower or "vf-decup" in lower:
        return "vf-decup"
    if "vf_cut" in lower or "vf-cut" in lower:
        return "vf-cut"
    if "shorts" in parts or "short_" in lower:
        return "vf-shorts"
    if "vf_broll" in lower or "broll" in lower:
        return "vf-broll"
    if "captions" in lower or "legendas" in lower:
        return "vf-captions"
    if "audio" in lower:
        return "vf-audio"
    if "motion" in lower or "mograph" in lower:
        return "vf-mograph"
    if "planner" in lower or "edit_plan" in lower:
        return "vf-planner"
    if "vault" in lower:
        return "vf-vault"
    file_name = parts[-1] if parts else lower
    if file_name in {"cut_plan.json", "verify_report.json", "review_checklist.md"}:
        return "vf-cut"
    if file_name == "scene_map.json":
        return "vf-orchestrator"
    return default


def _infer_mcp_from_text(
    text: str,
    default: str = "vf-orchestrator",
) -> str:
    lower = str(text or "").casefold()
    for prefix, mcp in _MCP_BY_PREFIX.items():
        if lower.startswith(prefix) or f"{prefix}:" in lower:
            return mcp
    if any(token in lower for token in ("short_", "shorts", "face_track", "tracking")):
        return "vf-shorts"
    if any(token in lower for token in ("broll", "b_roll", "b-roll")):
        return "vf-broll"
    if any(token in lower for token in ("mograph", "motion", "camera_fx", "webm")):
        return "vf-mograph"
    if any(token in lower for token in ("audio", "lufs", "music", "sfx", "ducking")):
        return "vf-audio"
    if any(token in lower for token in ("caption", "subtitle", "ass_sidecar")):
        return "vf-captions"
    if any(token in lower for token in ("planner", "edit_plan")):
        return "vf-planner"
    if "vault" in lower:
        return "vf-vault"
    if any(token in lower for token in ("decup", "cut_plan", "verify")):
        return "vf-decup" if "decup" in lower else "vf-cut"
    return default


def _mcp_for_engine(engine: str) -> str:
    key = str(engine or "").strip().lower().replace("_", "-")
    return _MCP_BY_PREFIX.get(key, "vf-orchestrator")


def _engine_mcp_from_relative(relative_path: str) -> str:
    lower = str(relative_path or "").replace("\\", "/").casefold()
    for part in lower.split("/"):
        normalized = part.replace("-", "_")
        if normalized == "vf_cut" or normalized.startswith("vf_cut_"):
            return "vf-cut"
        if normalized == "vf_decup" or normalized.startswith("vf_decup_"):
            return "vf-decup"
    return ""


def _infer_mcp_for_artifact(
    relative_path: str,
    text: str,
    default: str = "vf-orchestrator",
) -> str:
    path_mcp = _engine_mcp_from_relative(relative_path)
    if not path_mcp:
        return _infer_mcp_from_text(text, default=default)
    text_mcp = _infer_mcp_from_text(text, default="")
    if text_mcp in {"", "vf-cut", "vf-decup", "vf-orchestrator"}:
        return path_mcp
    return text_mcp


_DECUP_BEST_EFFORT_MARKERS: tuple[str, ...] = (
    "decup_exported_best_effort",
    "decup_best_effort_continued",
)


def _is_decup_best_effort_text(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    folded = value.casefold()
    return any(marker in folded for marker in _DECUP_BEST_EFFORT_MARKERS)


def _has_decup_best_effort_marker(value: Any) -> bool:
    if isinstance(value, Mapping):
        if value.get("best_effort_export") is True:
            return True
        return any(
            _has_decup_best_effort_marker(item)
            for item in value.values()
        )
    if isinstance(value, (list, tuple, set)):
        return any(
            _has_decup_best_effort_marker(item)
            for item in value
        )
    return _is_decup_best_effort_text(value)


def _warning_code_for_text(text: str, default: str) -> str:
    if _is_decup_best_effort_text(text):
        return "decup_exported_best_effort"
    return default


def _iter_artifact_files(target: Path) -> list[tuple[Path, str]]:
    selected: list[tuple[Path, str]] = []
    for path in sorted(target.rglob("*")):
        if not path.is_file() or path.is_symlink():
            continue
        relative = path.relative_to(target)
        if any(part in _SKIP_DIRS for part in relative.parts):
            continue
        if path.name == _REPORT_NAME:
            continue
        suffix = path.suffix.lower()
        if suffix in {".json", ".md", ".kdenlive"}:
            selected.append((path, relative.as_posix()))
    return selected


def _is_progress_json_name(name: str) -> bool:
    lowered = str(name or "").casefold()
    return lowered.startswith("progress") and lowered.endswith(".json")


def _progress_status(payload: Mapping[str, Any]) -> str:
    return str(payload.get("status") or "").strip().casefold()


def _is_failed_progress(payload: Mapping[str, Any]) -> bool:
    return _progress_status(payload) in {"error", "failed"}


def _is_completed_progress(payload: Mapping[str, Any]) -> bool:
    if _progress_status(payload) in {"done", "ok", "completed"}:
        return True
    percent = _numeric(payload.get("percent"))
    return percent is not None and percent >= 100.0


_MLT_ROOT_ATTR_RE = re.compile(
    r"""(<mlt\b[^>]*?)\s+root\s*=\s*(?:"[^"]*"|'[^']*')""",
    re.IGNORECASE | re.DOTALL,
)


def _kdenlive_canonical_digest(path: Path) -> str:
    """Hash Kdenlive XML ignoring only the ``<mlt root=...>`` attribute."""
    try:
        text = path.read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        return ""
    normalized = _MLT_ROOT_ATTR_RE.sub(r"\1", text, count=1)
    return hashlib.sha256(
        normalized.encode("utf-8", errors="replace")
    ).hexdigest()


def _dedupe_identical_artifacts_with_refs(
    artifact_files: Sequence[tuple[Path, str]],
) -> tuple[list[tuple[Path, str]], dict[str, list[str]]]:
    """Drop duplicate artifacts and map kept paths to SHA-256 twin refs."""
    grouped: dict[
        tuple[str, ...],
        list[tuple[tuple[int, int, str], Path, str, bool, str]],
    ] = {}
    for path, relative in artifact_files:
        suffix = path.suffix.lower()
        is_kdenlive = (
            suffix == ".kdenlive"
            and not _is_intermediate_kdenlive_path(relative)
        )
        is_final_validation = path.name == "final_validation_report.json"
        if not is_kdenlive and not is_final_validation:
            continue
        try:
            digest = _sha256_file(path)
        except OSError:
            continue
        kind = "kdenlive" if is_kdenlive else "final_validation"
        short_slug = ""
        if is_kdenlive and _kdenlive_looks_short(path):
            short_slug = (
                _short_identity_from_text(relative)
                or _short_canonical_identity(path)
            )
        if is_kdenlive and short_slug:
            key: tuple[str, ...] = (
                kind,
                f"short:{short_slug}",
                "",
            )
        elif is_kdenlive:
            canonical_digest = _kdenlive_canonical_digest(path)
            key = (
                (kind, "long_canonical", canonical_digest)
                if canonical_digest
                else (kind, digest, "")
            )
        else:
            key = (kind, digest, "")
        parent_parts = {
            part.casefold() for part in Path(relative).parts[:-1]
        }
        if is_kdenlive:
            if "kdenlive" in parent_parts:
                tier = 0
            elif "shorts" in parent_parts and "_projects" not in parent_parts:
                tier = 1
            elif "_projects" in parent_parts:
                tier = 3
            else:
                tier = 2
            rank = (tier, len(relative), relative)
        else:
            rank = (0, len(relative), relative)
        grouped.setdefault(key, []).append(
            (rank, path, relative, is_kdenlive, digest)
        )
    chosen: set[tuple[str, str]] = set()
    duplicate_refs: dict[str, list[str]] = {}
    for entries in grouped.values():
        entries.sort(key=lambda item: item[0])
        _rank, rep_path, rep_relative, rep_is_kdenlive, rep_digest = (
            entries[0]
        )
        chosen.add((str(rep_path), rep_relative))
        if not rep_is_kdenlive:
            continue
        for _dup_rank, _dup_path, dup_relative, _is_kdenlive, dup_digest in (
            entries[1:]
        ):
            if dup_digest != rep_digest:
                continue
            duplicate_refs.setdefault(rep_relative, []).append(
                dup_relative
            )
    output: list[tuple[Path, str]] = []
    for path, relative in artifact_files:
        suffix = path.suffix.lower()
        tracked = (
            suffix == ".kdenlive"
            and not _is_intermediate_kdenlive_path(relative)
        ) or path.name == "final_validation_report.json"
        if tracked and (str(path), relative) not in chosen:
            continue
        output.append((path, relative))
    return output, duplicate_refs


def _dedupe_identical_artifacts(
    artifact_files: Sequence[tuple[Path, str]],
) -> list[tuple[Path, str]]:
    """Drop byte-identical duplicate .kdenlive/final_validation_report files."""
    output, _duplicate_refs = _dedupe_identical_artifacts_with_refs(
        artifact_files
    )
    return output


def _read_json(path: Path) -> tuple[dict[str, Any] | list[Any] | None, str]:
    try:
        text = path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError) as exc:
        return None, str(exc)
    try:
        payload = json.loads(text)
    except (json.JSONDecodeError, ValueError) as exc:
        return None, str(exc)
    if not isinstance(payload, (dict, list)):
        return None, "JSON root must be an object or array"
    return payload, ""


def _path_exists(raw: str, *, target: Path, artifact_path: Path) -> bool:
    candidate = Path(raw).expanduser()
    if candidate.is_absolute():
        return candidate.is_file()
    bases = [
        target,
        artifact_path.parent,
        Path.cwd(),
    ]
    for base in bases:
        if (base / candidate).is_file():
            return True
    return False


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _numeric(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    return None


def _transcript_duration(doc: Mapping[str, Any]) -> float | None:
    direct = _numeric(doc.get("edited_duration_sec"))
    if direct is not None:
        return direct
    direct = _numeric(doc.get("duration_sec"))
    if direct is not None:
        return direct
    ends: list[float] = []
    sentences = doc.get("sentences")
    if isinstance(sentences, list):
        for sentence in sentences:
            if not isinstance(sentence, Mapping):
                continue
            for key in ("edited_end_sec", "source_end_sec"):
                value = _numeric(sentence.get(key))
                if value is not None:
                    ends.append(value)
                    break
            words = sentence.get("words")
            if isinstance(words, list):
                for word in words:
                    if not isinstance(word, Mapping):
                        continue
                    for key in ("edited_end_sec", "source_end_sec"):
                        value = _numeric(word.get(key))
                        if value is not None:
                            ends.append(value)
                            break
    return max(ends) if ends else None


def _project_root_for(cut_plan_path: Path, target: Path) -> Path:
    current = cut_plan_path.parent
    while True:
        if (current / "_dados").is_dir():
            return current
        if current == target or current.parent == current:
            break
        current = current.parent
    return target


def _normalize_warning_detail(value: Any) -> str:
    """Normalize propagated stage-prefixed warnings.

    ``audio_some_warning`` and ``audio:some_warning`` map to the same
    canonical ``audio:some_warning`` string, matching the runtime
    warning convention without altering non-stage warning messages.
    """
    cleaned = str(value or "").strip()
    if not cleaned:
        return ""
    if cleaned.startswith("decup_convergence_warning:"):
        return cleaned
    if _is_decup_best_effort_text(cleaned):
        return cleaned
    if cleaned.startswith("pipeline:"):
        remainder = cleaned[len("pipeline:") :].strip()
        if ":" in remainder:
            cleaned = remainder
    first, separator, rest = cleaned.partition(":")
    for stage in _WARNING_STAGE_PREFIXES:
        prefix = f"{stage}_"
        if first.startswith(prefix) and len(first) > len(prefix):
            cleaned = (
                f"{stage}:{first[len(prefix) :]}"
                f"{separator}{rest}"
            )
            break
    for _ in range(4):
        head, separator, tail = cleaned.partition(":")
        if not separator or not head or not tail:
            break
        if tail.startswith(f"{head}_"):
            cleaned = f"{head}:{tail[len(head) + 1 :]}"
            continue
        if tail.startswith(f"{head}:"):
            cleaned = f"{head}:{tail[len(head) + 1 :]}"
            continue
        break
    return cleaned


def _is_self_healing_event_text(value: Any) -> bool:
    normalized = _normalize_warning_detail(value).casefold()
    compact = normalized.replace(":", "_").replace("-", "_")
    return "repositioned_screen_recording" in compact


def _warning_severity_for_text(value: Any, default: str = "warn") -> str:
    if str(default) == "info" or _is_self_healing_event_text(value):
        return "info"
    return "warn"


def _reference_relative_path(reference: str) -> str:
    raw = str(reference or "").strip()
    marker = ":warnings["
    if marker in raw:
        raw = raw.split(marker, 1)[0]
    else:
        raw = raw.split(":", 1)[0]
    return raw.replace("\\", "/")


def _engine_context_from_relative(relative: str) -> str:
    lower = str(relative or "").replace("\\", "/").casefold()
    parts = [part for part in lower.split("/") if part]
    if (
        "vf_decup" in lower
        or "vf-decoup" in lower
        or any(part.startswith("vf_decup") for part in parts)
    ):
        return "vf-decoup"
    if "vf_cut" in lower or "vf-cut" in lower:
        return "vf-cut"
    return ""


def _warning_source_rank(reference: str) -> int:
    relative = _reference_relative_path(reference)
    name = Path(relative).name.casefold()
    if name == "run_summary.json":
        return 0
    if name == "showcase_report.json":
        return 1
    if name == "final_validation_report.json":
        return 2
    return 3


def _is_propagated_warning_entry(item: Mapping[str, Any]) -> bool:
    reference = str(item.get("reference") or "")
    if ":warnings[" not in reference:
        return False
    relative = _reference_relative_path(reference)
    return Path(relative).name.casefold() in _PROPAGATED_WARNING_DOCUMENTS


def _consolidate_propagated_warnings(builder: _AuditBuilder) -> None:
    """Keep one clean entry per root warning and engine/project.

    Identical warnings propagated through ``run_summary.json``,
    ``showcase_report.json`` and ``final_validation_report.json`` are
    collapsed to a single entry with the primary reference, while the
    same warning from distinct engines (``vf_cut`` and ``vf_decup``)
    remains separate.
    """
    regular: list[dict[str, Any]] = []
    groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for item in builder.problems_and_warnings:
        if not _is_propagated_warning_entry(item):
            regular.append(item)
            continue
        raw_detail = str(item.get("detail") or "")
        normalized_detail = _normalize_warning_detail(raw_detail)
        if normalized_detail and normalized_detail != raw_detail:
            item = {**item, "detail": normalized_detail}
        detail = str(item.get("detail") or "")
        key = (
            str(item.get("mcp") or "vf-orchestrator"),
            detail.casefold(),
        )
        groups.setdefault(key, []).append(item)

    def _choose_primary(candidates: Sequence[dict[str, Any]]) -> dict[str, Any]:
        return min(
            candidates,
            key=lambda entry: (
                _warning_source_rank(str(entry.get("reference") or "")),
                len(str(entry.get("reference") or "")),
                str(entry.get("reference") or ""),
                str(entry.get("code") or ""),
            ),
        )

    consolidated = list(regular)
    for _key, entries in groups.items():
        engine_groups: dict[str, list[dict[str, Any]]] = {}
        top_level: list[dict[str, Any]] = []
        for entry in entries:
            relative = _reference_relative_path(
                str(entry.get("reference") or "")
            )
            engine = _engine_context_from_relative(relative)
            if engine:
                engine_groups.setdefault(engine, []).append(entry)
            else:
                top_level.append(entry)
        if engine_groups:
            for engine in sorted(engine_groups):
                consolidated.append(
                    _choose_primary(engine_groups[engine])
                )
        elif top_level:
            consolidated.append(_choose_primary(top_level))
    builder.problems_and_warnings = consolidated


class _AuditBuilder:
    def __init__(self, target: Path) -> None:
        self.target = target
        self.artifacts_scanned: list[str] = []
        self.blocking_errors: list[dict[str, Any]] = []
        self.problems_and_warnings: list[dict[str, Any]] = []
        self.inconsistencies: list[dict[str, Any]] = []
        self.improvements: list[dict[str, Any]] = []
        self._blocking_seen: set[tuple[str, str, str, str]] = set()
        self._warning_seen: set[tuple[str, str, str, str, str]] = set()
        self._inconsistency_seen: set[tuple[str, str, tuple[str, ...]]] = set()
        self._improvement_seen: set[tuple[str, str, str, str]] = set()

    def add_blocking(
        self,
        *,
        mcp: str,
        code: str,
        detail: str,
        reference: str,
    ) -> None:
        key = (mcp, code, detail, reference)
        if key in self._blocking_seen:
            return
        self._blocking_seen.add(key)
        self.blocking_errors.append(
            {
                "mcp": mcp,
                "code": code,
                "detail": detail,
                "reference": reference,
            }
        )

    def add_warning(
        self,
        *,
        mcp: str,
        code: str,
        detail: str,
        reference: str,
        severity: str = "warn",
    ) -> None:
        sev = _warning_severity_for_text(detail, default=severity)
        if str(severity) == "info" or _is_self_healing_event_text(code):
            sev = "info"
        key = (mcp, sev, code, detail, reference)
        if key in self._warning_seen:
            return
        self._warning_seen.add(key)
        self.problems_and_warnings.append(
            {
                "mcp": mcp,
                "severity": sev,
                "code": code,
                "detail": detail,
                "reference": reference,
            }
        )

    def add_inconsistency(
        self,
        *,
        category: str,
        detail: str,
        references: Iterable[str],
    ) -> None:
        refs = tuple(str(item) for item in references if str(item))
        if not refs:
            refs = (category,)
        key = (category, detail, refs)
        if key in self._inconsistency_seen:
            return
        self._inconsistency_seen.add(key)
        self.inconsistencies.append(
            {
                "category": category,
                "detail": detail,
                "references": list(refs),
            }
        )

    def add_improvement(
        self,
        *,
        priority: str,
        mcp: str,
        recommendation: str,
        evidence: str,
    ) -> None:
        pr = str(priority).upper()
        if pr not in {"P0", "P1", "P2"}:
            pr = "P2"
        key = (pr, mcp, recommendation, evidence)
        if key in self._improvement_seen:
            return
        self._improvement_seen.add(key)
        self.improvements.append(
            {
                "priority": pr,
                "mcp": mcp,
                "recommendation": recommendation,
                "evidence": evidence,
            }
        )


def _scan_mojibake(
    builder: _AuditBuilder,
    target: Path,
    path: Path,
    relative: str,
) -> None:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return
    matches: list[tuple[int, str]] = []
    for line_number, line in enumerate(text.splitlines(), start=1):
        found = _MOJIBAKE_RE.search(line)
        if found is None:
            continue
        matches.append((line_number, found.group(0)))
    if not matches:
        return
    tokens = sorted({token for _line, token in matches})
    line_refs = [
        f"{relative}:line={line_number}:token={token}"
        for line_number, token in matches[:20]
    ]
    builder.add_inconsistency(
        category="mojibake_utf8",
        detail=(
            f"Mojibake UTF-8 detectado em {relative}: "
            + ", ".join(f"linha {line}: '{token}'" for line, token in matches[:10])
        ),
        references=line_refs,
    )
    builder.add_improvement(
        priority="P1",
        mcp=_infer_mcp(relative, default="vf-orchestrator"),
        recommendation=(
            "Garantir escrita UTF-8 estrita em checklists/relatórios e "
            "limpar os textos com mojibake."
        ),
        evidence=f"{relative}:tokens={','.join(tokens)}",
    )
    _ = target


def _short_identity_from_text(text: str) -> str:
    folded = str(text or "").casefold()
    for canonical, pattern in _SHORT_IDENTITY_PATTERNS:
        if pattern.search(folded):
            return canonical
    return ""


def _short_slug_from_key(key: str) -> str:
    cleaned = str(key or "").strip().casefold()
    aliases = {
        "derived": "short_derived_9x16",
        "short_derived": "short_derived_9x16",
        "short_derived_9x16": "short_derived_9x16",
        "standalone": "short_standalone_9x16",
        "short_standalone": "short_standalone_9x16",
        "short_standalone_9x16": "short_standalone_9x16",
        "short_01": "short_01",
        "short_1": "short_01",
        "short_02": "short_02",
        "short_2": "short_02",
        "short_03": "short_03",
        "short_3": "short_03",
    }
    if cleaned in aliases:
        return aliases[cleaned]
    return _short_identity_from_text(cleaned)


def _short_slug_for_tracking(relative: str, path: str) -> str:
    slug = _short_identity_from_text(relative)
    if slug:
        return slug
    tokens = [
        token
        for token in re.split(r"[.\[\]]+", str(path or "").casefold())
        if token
    ]
    for anchor in ("shorts_tracking_summary", "effects", "shorts", "jobs"):
        for index, token in enumerate(tokens):
            if token != anchor or index + 1 >= len(tokens):
                continue
            mapped = _short_slug_from_key(tokens[index + 1])
            if mapped:
                return mapped
    for token in reversed(tokens):
        mapped = _short_slug_from_key(token)
        if mapped:
            return mapped
    return ""


def _tracking_segment_index(obj: Mapping[str, Any], path: str) -> int | None:
    raw = obj.get("segment_index")
    numeric = _numeric(raw)
    if numeric is not None and numeric >= 0 and numeric.is_integer():
        return int(numeric)
    matches = re.findall(r"\[(\d+)\]", path)
    if matches:
        return int(matches[-1])
    return None


def _format_segment_ranges(indices: Iterable[int]) -> str:
    values = sorted({int(item) for item in indices})
    if not values:
        return ""
    parts: list[str] = []
    start = previous = values[0]
    for value in values[1:]:
        if value == previous + 1:
            previous = value
            continue
        parts.append(str(start) if start == previous else f"{start}..{previous}")
        start = previous = value
    parts.append(str(start) if start == previous else f"{start}..{previous}")
    return ",".join(parts)


def _record_tracking_event(
    collector: dict[tuple[str, str], dict[str, Any]],
    *,
    slug: str,
    code: str,
    relative: str,
    field_path: str,
    value: Any,
    segment_index: int | None,
) -> None:
    key = (slug, code)
    event = collector.setdefault(
        key,
        {
            "slug": slug,
            "code": code,
            "occurrences": 0,
            "segments": set(),
            "refs_by_doc": {},
        },
    )
    event["occurrences"] += 1
    if segment_index is not None:
        event["segments"].add(segment_index)
    reference = f"{relative}:{field_path}={_fmt_value(value)}"
    refs = event["refs_by_doc"].setdefault(relative, [])
    if reference not in refs:
        refs.append(reference)


def _walk_tracking(
    builder: _AuditBuilder,
    obj: Any,
    *,
    relative: str,
    path: str,
    file_short_context: bool,
    tracking_events: dict[tuple[str, str], dict[str, Any]] | None = None,
) -> None:
    _ = builder
    collector = tracking_events if tracking_events is not None else {}
    if isinstance(obj, dict):
        lower_path = path.lower()
        short_context = (
            file_short_context
            or "short" in relative.lower()
            or "shorts_tracking_summary" in lower_path
            or "segment_tracking" in lower_path
        )
        tracking_context = short_context or "tracking" in lower_path
        slug = _short_slug_for_tracking(relative, path)
        if "frames_decoded" in obj and tracking_context:
            value = obj.get("frames_decoded")
            numeric = _numeric(value)
            if numeric is not None and numeric == 0 and slug:
                _record_tracking_event(
                    collector,
                    slug=slug,
                    code="shorts_frames_decoded_zero",
                    relative=relative,
                    field_path=_join_path(path, "frames_decoded"),
                    value=value,
                    segment_index=_tracking_segment_index(obj, path),
                )
        if "tracking_mode" in obj and tracking_context:
            mode = str(obj.get("tracking_mode") or "").strip()
            if mode == "center" and slug:
                _record_tracking_event(
                    collector,
                    slug=slug,
                    code="shorts_tracking_mode_center",
                    relative=relative,
                    field_path=_join_path(path, "tracking_mode"),
                    value=mode,
                    segment_index=_tracking_segment_index(obj, path),
                )
        for key, value in obj.items():
            _walk_tracking(
                builder,
                value,
                relative=relative,
                path=_join_path(path, str(key)),
                file_short_context=file_short_context,
                tracking_events=collector,
            )
    elif isinstance(obj, list):
        for index, item in enumerate(obj):
            _walk_tracking(
                builder,
                item,
                relative=relative,
                path=f"{path}[{index}]",
                file_short_context=file_short_context,
                tracking_events=collector,
            )
    if tracking_events is None and collector:
        _emit_tracking_findings(builder, collector)


def _emit_tracking_findings(
    builder: _AuditBuilder,
    tracking_events: Mapping[tuple[str, str], dict[str, Any]],
) -> None:
    for (slug, code), event in sorted(tracking_events.items()):
        occurrences = int(event.get("occurrences") or 0)
        segments = sorted(int(item) for item in event.get("segments", set()))
        segments_text = _format_segment_ranges(segments)
        if segments:
            count = len(segments)
            affected = (
                f"{count} segmento(s) afetado(s) "
                f"(segments=[{segments_text}])"
            )
        else:
            count = occurrences
            affected = f"{occurrences} ocorrência(s)"
        refs_by_doc: dict[str, list[str]] = event.get("refs_by_doc", {})
        primary_relative = ""
        for relative in sorted(refs_by_doc):
            lower_parts = [part.casefold() for part in Path(relative).parts]
            if (
                lower_parts
                and lower_parts[-1] == "shorts.json"
                and "manifests" in lower_parts
                and _short_identity_from_text(relative) == slug
            ):
                primary_relative = relative
                break
        if not primary_relative:
            if "showcase_report.json" in refs_by_doc:
                primary_relative = "showcase_report.json"
            elif refs_by_doc:
                primary_relative = min(
                    refs_by_doc,
                    key=lambda item: (len(item), item),
                )
        ordered_docs = [
            primary_relative,
            *sorted(
                relative
                for relative in refs_by_doc
                if relative != primary_relative
            ),
        ]
        references: list[str] = []
        for relative in ordered_docs:
            refs = refs_by_doc.get(relative) or []
            if refs and refs[0] not in references:
                references.append(refs[0])
        primary_reference = (
            references[0]
            if references
            else f"{primary_relative or slug}:{code}"
        )
        if code == "shorts_frames_decoded_zero":
            code_label = "frames_decoded=0"
            recommendation = (
                "Corrigir o fallback de decodificação do face_tracker "
                "(OpenCV -> FFmpeg) para garantir frames_decoded > 0."
            )
        else:
            code_label = "tracking_mode=center"
            recommendation = (
                "Herdar SceneMap.dominant_speaker_x e priorizar "
                "saliency/scene_map_hint antes do fallback central."
            )
        builder.add_inconsistency(
            category=code,
            detail=(
                f"{code_label} em {slug}: {affected}; "
                f"referências={len(refs_by_doc)} documento(s)"
            ),
            references=references,
        )
        builder.add_improvement(
            priority="P0",
            mcp="vf-shorts",
            recommendation=recommendation,
            evidence=primary_reference,
        )


def _has_key_fragment(value: Any, fragment: str) -> bool:
    if isinstance(value, Mapping):
        for key, item in value.items():
            if fragment in str(key).casefold():
                return True
            if _has_key_fragment(item, fragment):
                return True
    elif isinstance(value, list):
        return any(_has_key_fragment(item, fragment) for item in value)
    return False


def _collect_manual_decision_entries(
    docs: Sequence[tuple[str, Any]],
) -> list[tuple[str, str, Mapping[str, Any]]]:
    entries: list[tuple[str, str, Mapping[str, Any]]] = []
    for relative, payload in docs:
        if not isinstance(payload, Mapping):
            continue
        containers: list[tuple[str, Any]] = [
            ("", payload),
        ]
        nested = payload.get("decup_needs_review")
        if isinstance(nested, Mapping):
            containers.append(("decup_needs_review.", nested))
        for prefix, container in containers:
            manual = container.get("manual_decisions")
            if isinstance(manual, Mapping):
                for engine, decision in manual.items():
                    if isinstance(decision, Mapping):
                        entries.append(
                            (
                                relative,
                                f"{prefix}manual_decisions.{engine}",
                                decision,
                            )
                        )
            if (
                "review_patch_path" in container
                and isinstance(container.get("review_patch_path"), str)
            ):
                entries.append((relative, prefix.rstrip("."), container))
    return entries


def _check_review_patch_paths(
    builder: _AuditBuilder,
    target: Path,
    docs: Sequence[tuple[str, Any]],
) -> None:
    checked_paths: set[str] = set()
    for relative, prefix, decision in _collect_manual_decision_entries(docs):
        raw = decision.get("review_patch_path")
        if not isinstance(raw, str) or not raw.strip():
            continue
        raw_path = raw.strip()
        key_path = _join_path(prefix, "review_patch_path")
        reference = f"{relative}:{key_path}={raw_path}"
        exists = _path_exists(
            raw_path,
            target=target,
            artifact_path=target / relative,
        )
        if not exists:
            if reference in checked_paths:
                continue
            checked_paths.add(reference)
            builder.add_inconsistency(
                category="review_patch_path_missing",
                detail=(
                    f"review_patch_path inexistente: {raw_path} "
                    f"(referenciado em {relative}:{key_path})"
                ),
                references=[reference],
            )
            builder.add_improvement(
                priority="P1",
                mcp=_infer_mcp(relative, default="vf-orchestrator"),
                recommendation=(
                    "Garantir que review_patch_path aponte para um arquivo "
                    "imutável existente em review_patches/ e reaplicar o patch."
                ),
                evidence=reference,
            )
            continue
        raw_sha = decision.get("review_patch_sha256")
        if isinstance(raw_sha, str) and raw_sha.strip():
            patch_path = Path(raw_path).expanduser()
            if not patch_path.is_absolute():
                for base in (target, (target / relative).parent, Path.cwd()):
                    candidate = base / patch_path
                    if candidate.is_file():
                        patch_path = candidate
                        break
            try:
                actual = _sha256_file(patch_path)
            except OSError:
                actual = ""
            if actual and actual != raw_sha.strip():
                builder.add_inconsistency(
                    category="review_patch_sha256_mismatch",
                    detail=(
                        f"review_patch_sha256 divergente para {raw_path}: "
                        f"metadata={raw_sha.strip()} atual={actual}"
                    ),
                    references=[
                        f"{relative}:{_join_path(prefix, 'review_patch_sha256')}="
                        f"{raw_sha.strip()}",
                        f"{relative}:{key_path}={raw_path}",
                    ],
                )


def _is_showcase_aggregate_validation(
    payload: Mapping[str, Any],
) -> bool:
    return "pipeline_ok" in payload and "all_gates_passed" in payload


def _relative_artifact_dir(relative: str) -> str:
    normalized = str(relative or "").replace("\\", "/")
    parent = Path(normalized).parent.as_posix()
    return "" if parent in {"", "."} else parent


def _normalize_artifact_relative(relative: str) -> str:
    return str(relative or "").replace("\\", "/").lstrip("./")


def _check_validation_consistency(
    builder: _AuditBuilder,
    run_summaries: Sequence[tuple[str, Any]],
    final_validations: Sequence[tuple[str, Any]],
    showcase_reports: Sequence[tuple[str, Any]],
) -> None:
    final_by_relative: dict[str, tuple[str, bool]] = {}
    final_oks: list[tuple[str, bool]] = []
    for relative, payload in final_validations:
        if not isinstance(payload, Mapping):
            continue
        ok_value = payload.get("ok")
        if not isinstance(ok_value, bool):
            continue
        final_oks.append((relative, ok_value))
        final_by_relative[_normalize_artifact_relative(relative)] = (
            relative,
            ok_value,
        )
    showcase_entries: list[tuple[str, str, str, bool]] = []
    showcase_oks: list[tuple[str, str, bool]] = []
    for relative, payload in showcase_reports:
        if not isinstance(payload, Mapping):
            continue
        report_dir = _relative_artifact_dir(relative)
        for container_key in ("validation", "long_validation"):
            container = payload.get(container_key)
            if not isinstance(container, Mapping):
                continue
            for engine, item in container.items():
                if isinstance(item, Mapping):
                    ok_value = item.get("ok")
                    if isinstance(ok_value, bool):
                        field = f"{container_key}.{engine}.ok"
                        showcase_entries.append(
                            (relative, report_dir, field, ok_value)
                        )
                        showcase_oks.append((relative, field, ok_value))
                elif isinstance(item, bool):
                    field = f"{container_key}.{engine}"
                    showcase_entries.append(
                        (relative, report_dir, field, item)
                    )
                    showcase_oks.append((relative, field, item))
    for relative, payload in run_summaries:
        if not isinstance(payload, Mapping):
            continue
        validation_ok = payload.get("validation_ok")
        if not isinstance(validation_ok, bool):
            continue
        run_mcp = _infer_mcp_for_artifact(relative, "", default="vf-orchestrator")
        run_dir = _relative_artifact_dir(relative)
        prefix = f"{run_dir}/" if run_dir else ""
        final_candidates = (
            f"{prefix}_dados/relatorios/final_validation_report.json",
            f"{prefix}final_validation_report.json",
        )
        paired_final: tuple[str, bool] | None = None
        for candidate in final_candidates:
            normalized_candidate = _normalize_artifact_relative(candidate)
            if normalized_candidate in final_by_relative:
                paired_final = final_by_relative[normalized_candidate]
                break
        mismatch_refs = [f"{relative}:validation_ok={_fmt_value(validation_ok)}"]
        mismatch_labels: list[str] = []
        if paired_final is not None:
            final_rel, final_ok = paired_final
            if final_ok != validation_ok:
                mismatch_labels.append(
                    f"final_validation_report.ok={_fmt_value(final_ok)}"
                )
                mismatch_refs.append(
                    f"{final_rel}:ok={_fmt_value(final_ok)}"
                )
        for showcase_rel, report_dir, field, showcase_ok in showcase_entries:
            if report_dir != run_dir:
                continue
            if showcase_ok != validation_ok:
                mismatch_labels.append(
                    f"{field}={_fmt_value(showcase_ok)}"
                )
                mismatch_refs.append(
                    f"{showcase_rel}:{field}={_fmt_value(showcase_ok)}"
                )
        if mismatch_labels:
            validation_errors = payload.get("validation_errors")
            errors_text = ""
            if isinstance(validation_errors, list) and validation_errors:
                errors_text = (
                    f" (validation_errors={validation_errors})"
                )
            builder.add_inconsistency(
                category="validation_status_mismatch",
                detail=(
                    f"run_summary.validation_ok={_fmt_value(validation_ok)} "
                    "diverge de "
                    + ", ".join(mismatch_labels)
                    + errors_text
                ),
                references=mismatch_refs,
            )
            builder.add_improvement(
                priority="P1",
                mcp=run_mcp,
                recommendation=(
                    "Atualizar run_summary.json após a validação final "
                    "(refresh_run_summary) para refletir validation_ok real."
                ),
                evidence=mismatch_refs[0],
            )
        validation_errors = payload.get("validation_errors")
        if (
            validation_ok is True
            and isinstance(validation_errors, list)
            and validation_errors
        ):
            builder.add_inconsistency(
                category="validation_errors_with_ok_true",
                detail=(
                    f"run_summary.validation_ok=True com "
                    f"validation_errors={validation_errors}"
                ),
                references=[
                    f"{relative}:validation_ok=True",
                    f"{relative}:validation_errors={validation_errors}",
                ],
            )
        if validation_ok is False:
            raw_errors = payload.get("validation_errors")
            error_list = (
                [str(item).strip() for item in raw_errors if str(item).strip()]
                if isinstance(raw_errors, list)
                else []
            )
            stage_failed_only = bool(error_list) and all(
                item.startswith("stage_failed_before_finalize:")
                for item in error_list
            )
            non_blocking_only = bool(error_list) and all(
                item.startswith("stage_failed_before_finalize:")
                or _is_decup_best_effort_text(item)
                for item in error_list
            )
            if stage_failed_only:
                builder.add_warning(
                    mcp=run_mcp,
                    code="validation_skipped_after_stage_failure",
                    detail=(
                        "Validação final não executada após falha de estágio: "
                        + "; ".join(error_list)
                    ),
                    reference=f"{relative}:validation_errors={raw_errors}",
                    severity="info",
                )
            elif non_blocking_only:
                for index, item in enumerate(error_list):
                    if not _is_decup_best_effort_text(item):
                        continue
                    builder.add_warning(
                        mcp=_infer_mcp_for_artifact(
                            relative,
                            item,
                            default="vf-orchestrator",
                        ),
                        code="decup_exported_best_effort",
                        detail=item,
                        reference=(
                            f"{relative}:validation_errors[{index}]={item}"
                        ),
                    )
            elif not final_oks and not showcase_oks:
                builder.add_blocking(
                    mcp=run_mcp,
                    code="validation_failed",
                    detail=(
                        "run_summary.validation_ok=False sem relatório de "
                        f"validação positivo disponível: validation_errors={raw_errors}"
                    ),
                    reference=f"{relative}:validation_ok=False",
                )


def _check_duration_drift(
    builder: _AuditBuilder,
    target: Path,
    cut_plans: Sequence[tuple[str, Any]],
    edited_transcripts: Sequence[tuple[str, Any]],
) -> None:
    for cut_rel, cut_doc in cut_plans:
        if not isinstance(cut_doc, Mapping):
            continue
        cut_duration = _transcript_duration(cut_doc)
        if cut_duration is None:
            continue
        cut_path = target / cut_rel
        project_root = _project_root_for(cut_path, target)
        for transcript_rel, transcript_doc in edited_transcripts:
            if not isinstance(transcript_doc, Mapping):
                continue
            transcript_path = target / transcript_rel
            try:
                transcript_path.relative_to(project_root)
            except ValueError:
                continue
            transcript_duration = _transcript_duration(transcript_doc)
            if transcript_duration is None:
                continue
            drift = abs(cut_duration - transcript_duration)
            if drift <= _DRIFT_LIMIT_SEC:
                continue
            refs = [
                f"{cut_rel}:edited_duration_sec={_fmt_value(cut_duration)}",
                (
                    f"{transcript_rel}:edited_duration_sec="
                    f"{_fmt_value(transcript_duration)}"
                ),
            ]
            builder.add_inconsistency(
                category="duration_drift_cut_plan_vs_edited_transcript",
                detail=(
                    "Drift de duração > 1.0s entre cut_plan e "
                    f"edited_transcript: {cut_duration}s vs "
                    f"{transcript_duration}s (diferença={drift:.3f}s)"
                ),
                references=refs,
            )
            builder.add_improvement(
                priority="P1",
                mcp=_infer_mcp(cut_rel, default="vf-orchestrator"),
                recommendation=(
                    "Recompilar edited_transcript a partir do cut_plan "
                    "efetivo e eliminar o drift de duração."
                ),
                evidence=refs[0],
            )


def _check_golden_metrics(
    builder: _AuditBuilder,
    relative: str,
    payload: Mapping[str, Any],
    *,
    container_key: str,
    metrics_by_engine: Mapping[str, Any],
) -> None:
    for engine, raw_metrics in metrics_by_engine.items():
        if not isinstance(raw_metrics, Mapping):
            continue
        engine_name = str(engine)
        mcp = _mcp_for_engine(engine_name)
        base_path = f"{container_key}.{engine_name}"
        lost_value: Any = None
        lost_key = ""
        for candidate in (
            "lost_words",
            "words_lost_count",
            "words_lost",
            "lost_words_count",
        ):
            if candidate in raw_metrics:
                lost_value = raw_metrics.get(candidate)
                lost_key = candidate
                break
        lost_numeric = _numeric(lost_value)
        if lost_numeric is not None and lost_numeric > 0:
            ref = (
                f"{relative}:{base_path}.{lost_key}="
                f"{_fmt_value(lost_value)}"
            )
            builder.add_warning(
                mcp=mcp,
                code="golden_lost_words",
                detail=(
                    f"Golden alert em {engine_name}: "
                    f"{lost_key}={_fmt_value(lost_value)}"
                ),
                reference=ref,
            )
            builder.add_improvement(
                priority="P1",
                mcp=mcp,
                recommendation=(
                    f"Reduzir perda de palavras no Golden ({engine_name})."
                ),
                evidence=ref,
            )
        residual_value = raw_metrics.get("residual_silences_gt_600ms")
        residual_numeric = _numeric(residual_value)
        if residual_numeric is not None and residual_numeric > 0:
            ref = (
                f"{relative}:{base_path}.residual_silences_gt_600ms="
                f"{_fmt_value(residual_value)}"
            )
            builder.add_warning(
                mcp=mcp,
                code="golden_residual_silences",
                detail=(
                    f"Golden alert em {engine_name}: "
                    f"residual_silences_gt_600ms={_fmt_value(residual_value)}"
                ),
                reference=ref,
            )
            builder.add_improvement(
                priority="P1",
                mcp=mcp,
                recommendation=(
                    f"Eliminar silêncios residuais >600ms no {engine_name}."
                ),
                evidence=ref,
            )
        max_residual = raw_metrics.get("max_residual_silence_ms")
        max_residual_numeric = _numeric(max_residual)
        gate_value = raw_metrics.get(
            "effective_silence_gate_ms",
            payload.get("effective_silence_gate_ms", _GOLDEN_STRICT_SILENCE_MS),
        )
        gate_numeric = _numeric(gate_value) or _GOLDEN_STRICT_SILENCE_MS
        threshold = max(float(_GOLDEN_STRICT_SILENCE_MS), gate_numeric)
        if (
            max_residual_numeric is not None
            and max_residual_numeric > threshold
        ):
            ref = (
                f"{relative}:{base_path}.max_residual_silence_ms="
                f"{_fmt_value(max_residual)}"
            )
            builder.add_warning(
                mcp=mcp,
                code="golden_max_residual_silence",
                detail=(
                    f"Golden alert em {engine_name}: "
                    f"max_residual_silence_ms={_fmt_value(max_residual)} "
                    f"(limite={threshold:.0f}ms)"
                ),
                reference=ref,
            )
            builder.add_improvement(
                priority="P1",
                mcp=mcp,
                recommendation=(
                    f"Reduzir max_residual_silence_ms do {engine_name} "
                    "para dentro do gate."
                ),
                evidence=ref,
            )
        if raw_metrics.get("ok_with_golden_alert") is True:
            ref = f"{relative}:{base_path}.ok_with_golden_alert=True"
            builder.add_warning(
                mcp=mcp,
                code="golden_alert",
                detail=f"Golden alert ativo em {engine_name}",
                reference=ref,
            )
        passed = raw_metrics.get("passed")
        if passed is False:
            reasons = raw_metrics.get("failure_reasons")
            ref = f"{relative}:{base_path}.passed=False"
            builder.add_warning(
                mcp=mcp,
                code="golden_engine_failed",
                detail=(
                    f"Golden falhou em {engine_name}: "
                    f"failure_reasons={_fmt_value(reasons)}"
                ),
                reference=ref,
            )
            builder.add_improvement(
                priority="P1",
                mcp=mcp,
                recommendation=(
                    f"Corrigir falhas Golden do {engine_name}: "
                    f"{_fmt_value(reasons)}"
                ),
                evidence=ref,
            )


def _check_golden_reports(
    builder: _AuditBuilder,
    showcase_reports: Sequence[tuple[str, Any]],
    decup_comparisons: Sequence[tuple[str, Any]],
) -> None:
    for relative, payload in showcase_reports:
        if not isinstance(payload, Mapping):
            continue
        if payload.get("ok_with_golden_alert") is True:
            ref = f"{relative}:ok_with_golden_alert=True"
            builder.add_warning(
                mcp="vf-orchestrator",
                code="golden_alert",
                detail="showcase_report.ok_with_golden_alert=True",
                reference=ref,
            )
            builder.add_improvement(
                priority="P1",
                mcp="vf-orchestrator",
                recommendation=(
                    "Resolver os alerts Golden registrados no showcase "
                    "antes de considerar os gates 100% aprovados."
                ),
                evidence=ref,
            )
        composite = payload.get("composite_status")
        if isinstance(composite, str) and (
            "GOLDEN" in composite.upper() or "ALERTA" in composite.upper()
        ):
            ref = f"{relative}:composite_status={composite}"
            builder.add_warning(
                mcp="vf-orchestrator",
                code="golden_alert",
                detail=f"composite_status={composite}",
                reference=ref,
            )
            builder.add_improvement(
                priority="P1",
                mcp="vf-orchestrator",
                recommendation=(
                    "Eliminar o alerta Golden para que all_gates_passed "
                    "e ok_with_golden_alert reflitam aprovação plena."
                ),
                evidence=ref,
            )
        golden_passed = payload.get("golden_passed")
        if isinstance(golden_passed, Mapping):
            failure_reasons = payload.get("golden_failure_reasons")
            for engine, passed in golden_passed.items():
                if passed is not False:
                    continue
                reasons = (
                    failure_reasons.get(engine)
                    if isinstance(failure_reasons, Mapping)
                    else None
                )
                ref = f"{relative}:golden_passed.{engine}=False"
                builder.add_warning(
                    mcp=_mcp_for_engine(str(engine)),
                    code="golden_engine_failed",
                    detail=(
                        f"Golden falhou em {engine}: "
                        f"failure_reasons={_fmt_value(reasons)}"
                    ),
                    reference=ref,
                )
                builder.add_improvement(
                    priority="P1",
                    mcp=_mcp_for_engine(str(engine)),
                    recommendation=(
                        f"Corrigir falhas Golden do {engine}: "
                        f"{_fmt_value(reasons)}"
                    ),
                    evidence=ref,
                )
        golden_metrics = payload.get("golden_metrics")
        if isinstance(golden_metrics, Mapping):
            _check_golden_metrics(
                builder,
                relative,
                payload,
                container_key="golden_metrics",
                metrics_by_engine=golden_metrics,
            )
    for relative, payload in decup_comparisons:
        if not isinstance(payload, Mapping):
            continue
        if payload.get("ok_with_golden_alert") is True:
            ref = f"{relative}:ok_with_golden_alert=True"
            builder.add_warning(
                mcp="vf-decup",
                code="golden_alert",
                detail="decup_comparison.ok_with_golden_alert=True",
                reference=ref,
            )
        engines = payload.get("engines")
        if isinstance(engines, Mapping):
            _check_golden_metrics(
                builder,
                relative,
                payload,
                container_key="engines",
                metrics_by_engine=engines,
            )


def _effect_mcp_for_key(key: str, default: str) -> str:
    lower = key.casefold()
    if "camera_fx" in lower or "mograph" in lower or "webm" in lower or "matte" in lower:
        return "vf-mograph"
    if "broll" in lower or "b_roll" in lower or "narrator_pip" in lower:
        return "vf-broll"
    if "captions" in lower or "ass" in lower or "subtitle" in lower:
        return "vf-captions"
    if "audio" in lower or "lufs" in lower or "sfx" in lower or "music" in lower:
        return "vf-audio"
    if "short" in lower:
        return "vf-shorts"
    return default


def _check_effect_coverage(
    builder: _AuditBuilder,
    relative: str,
    payload: Mapping[str, Any],
) -> None:
    missing_effects = payload.get("missing_effects")
    if isinstance(missing_effects, list) and missing_effects:
        missing = [str(item) for item in missing_effects if str(item).strip()]
        builder.add_blocking(
            mcp="vf-orchestrator",
            code="missing_effects",
            detail="Efeitos obrigatórios ausentes: " + ", ".join(missing),
            reference=f"{relative}:missing_effects={missing}",
        )
        for item in missing:
            builder.add_warning(
                mcp=_infer_mcp_from_text(item, default="vf-orchestrator"),
                code="effect_missing",
                detail=f"Efeito ausente: {item}",
                reference=f"{relative}:missing_effects={item}",
            )
        builder.add_improvement(
            priority="P0",
            mcp="vf-orchestrator",
            recommendation=(
                "Restaurar a cobertura completa dos efeitos reportados em "
                f"missing_effects: {', '.join(missing)}."
            ),
            evidence=f"{relative}:missing_effects={missing}",
        )
    effects = payload.get("effects")
    if isinstance(effects, Mapping):
        category_prefixes = {
            "camera_fx": "vf-mograph",
            "mograph": "vf-mograph",
            "broll": "vf-broll",
            "captions": "vf-captions",
            "audio": "vf-audio",
        }
        for engine, raw_detail in effects.items():
            if not isinstance(raw_detail, Mapping):
                continue
            engine_name = str(engine)
            checks = raw_detail.get("checks")
            if not isinstance(checks, Mapping):
                continue
            for key, value in checks.items():
                if value is True or value == "not_applicable" or value is None:
                    continue
                key_text = str(key)
                builder.add_warning(
                    mcp=_effect_mcp_for_key(
                        key_text,
                        _mcp_for_engine(engine_name),
                    ),
                    code="effect_coverage_gap",
                    detail=(
                        f"Cobertura de efeito não confirmada em "
                        f"{engine_name}: {key_text}={_fmt_value(value)}"
                    ),
                    reference=(
                        f"{relative}:effects.{engine_name}.checks."
                        f"{key_text}={_fmt_value(value)}"
                    ),
                )
            for category, mcp in category_prefixes.items():
                if category == "broll":
                    present = any(
                        "broll" in str(key).casefold()
                        or "b_roll" in str(key).casefold()
                        for key in checks
                    )
                else:
                    present = any(
                        str(key).casefold().startswith(category)
                        for key in checks
                    )
                if present:
                    continue
                builder.add_warning(
                    mcp=mcp,
                    code="effect_coverage_missing",
                    detail=(
                        f"Categoria {category} ausente em effects."
                        f"{engine_name}.checks"
                    ),
                    reference=f"{relative}:effects.{engine_name}.checks",
                )
                builder.add_improvement(
                    priority="P1",
                    mcp=mcp,
                    recommendation=(
                        f"Garantir cobertura de {category} no engine "
                        f"{engine_name}."
                    ),
                    evidence=f"{relative}:effects.{engine_name}.checks",
                )
    if not _has_key_fragment(payload, "retention_pacing"):
        ref = f"{relative}:retention_pacing=<missing>"
        builder.add_warning(
            mcp="vf-orchestrator",
            code="retention_pacing_missing",
            detail="retention_pacing não encontrado no showcase_report.json",
            reference=ref,
            severity="info",
        )
        builder.add_improvement(
            priority="P2",
            mcp="vf-orchestrator",
            recommendation=(
                "Adicionar retention_pacing ao relatório/recipe para medir "
                "ritmo e retenção do corte."
            ),
            evidence=ref,
        )
    elif isinstance(payload.get("retention_pacing"), (list, dict)):
        retention = payload.get("retention_pacing")
        if not retention:
            ref = f"{relative}:retention_pacing={_fmt_value(retention)}"
            builder.add_warning(
                mcp="vf-orchestrator",
                code="retention_pacing_empty",
                detail="retention_pacing presente porém vazio",
                reference=ref,
            )


def _collect_timings_from_dict(
    relative: str,
    timings: Mapping[str, Any],
    *,
    container: str,
    builder: _AuditBuilder,
    aggregate_stage_budgets: bool = False,
) -> None:
    for stage, raw_value in timings.items():
        stage_key = str(stage or "").strip()
        folded_stage = stage_key.casefold()
        if folded_stage in _AGGREGATE_TIMING_KEYS:
            continue
        elapsed = _numeric(raw_value)
        if elapsed is None and isinstance(raw_value, Mapping):
            elapsed = _numeric(
                raw_value.get("elapsed_sec")
                or raw_value.get("seconds")
                or raw_value.get("duration_sec")
            )
        budget = _BOTTLENECK_SEC
        if aggregate_stage_budgets:
            budget = _AGGREGATE_STAGE_BUDGET_SEC.get(
                folded_stage,
                _BOTTLENECK_SEC,
            )
        if elapsed is None or elapsed <= budget:
            continue
        ref = f"{relative}:{container}.{stage}={_fmt_value(elapsed)}"
        budget_label = f"{budget:.0f}"
        builder.add_warning(
            mcp=_infer_mcp(relative, default="vf-orchestrator"),
            code="slow_stage_bottleneck",
            detail=(
                f"Gargalo >{budget_label}s: estágio {stage} levou "
                f"{elapsed:.3f}s"
            ),
            reference=ref,
        )
        builder.add_improvement(
            priority="P2",
            mcp=_infer_mcp(relative, default="vf-orchestrator"),
            recommendation=(
                f"Otimizar o estágio {stage} ({elapsed:.1f}s > "
                f"{budget_label}s) ou avaliar cache/reuso."
            ),
            evidence=ref,
        )


def _qa_metrics_is_outside_shorts_projects(
    target: Path,
    path: Path,
) -> bool:
    try:
        resolved = path.resolve()
    except OSError:
        resolved = path
    parts = [part.casefold() for part in resolved.parts]
    for index in range(len(parts) - 1):
        if parts[index] == "shorts" and parts[index + 1] == "_projects":
            return False
    try:
        target_parts = [part.casefold() for part in target.resolve().parts]
    except OSError:
        target_parts = [part.casefold() for part in target.parts]
    for index in range(len(target_parts) - 1):
        if target_parts[index] == "shorts" and target_parts[index + 1] == "_projects":
            return False
    return True


def _check_orphan_qa_metrics(
    builder: _AuditBuilder,
    target: Path,
    artifact_files: Sequence[tuple[Path, str]],
) -> None:
    orphans: list[str] = []
    for path, relative in artifact_files:
        if path.name.casefold() != "qa_metrics.json":
            continue
        if not _qa_metrics_is_outside_shorts_projects(target, path):
            continue
        orphans.append(relative)
    for relative in sorted(set(orphans)):
        detail = (
            "qa_metrics.json órfão fora de shorts/_projects/: "
            f"{relative} (esperado em "
            "<short_project_dir>/_dados/relatorios/qa_metrics.json)"
        )
        builder.add_warning(
            mcp="vf-shorts",
            code="orphan_qa_metrics",
            detail=detail,
            reference=f"{relative}:orphan_qa_metrics",
        )
        builder.add_inconsistency(
            category="orphan_qa_metrics",
            detail=detail,
            references=[f"{relative}:orphan_qa_metrics"],
        )


def _check_timings(
    builder: _AuditBuilder,
    run_metrics: Sequence[tuple[str, Any]],
    showcase_reports: Sequence[tuple[str, Any]],
    run_summaries: Sequence[tuple[str, Any]],
) -> None:
    for relative, payload in run_metrics:
        if not isinstance(payload, Mapping):
            continue
        entries: dict[str, tuple[float, str]] = {}
        stages = payload.get("stages")
        if isinstance(stages, Mapping):
            for stage, raw_info in stages.items():
                if str(stage or "").strip().casefold() in _AGGREGATE_TIMING_KEYS:
                    continue
                elapsed = _numeric(raw_info)
                field = "elapsed_sec"
                if elapsed is None and isinstance(raw_info, Mapping):
                    elapsed = _numeric(
                        raw_info.get("elapsed_sec")
                        or raw_info.get("total_sec")
                        or raw_info.get("seconds")
                    )
                    if "total_sec" in raw_info and elapsed is not None:
                        field = "total_sec"
                    elif "seconds" in raw_info and elapsed is not None:
                        field = "seconds"
                if elapsed is None:
                    continue
                ref = (
                    f"{relative}:stages.{stage}.{field}="
                    f"{_fmt_value(elapsed)}"
                )
                entries[str(stage)] = (elapsed, ref)
        runs = payload.get("runs")
        if isinstance(runs, list):
            for index, run in enumerate(runs):
                if not isinstance(run, Mapping):
                    continue
                elapsed = _numeric(run.get("elapsed_sec"))
                if elapsed is None:
                    continue
                stage = str(run.get("stage") or f"run_{index}")
                if stage.strip().casefold() in _AGGREGATE_TIMING_KEYS:
                    continue
                ref = (
                    f"{relative}:runs[{index}].elapsed_sec="
                    f"{_fmt_value(elapsed)}"
                )
                previous = entries.get(stage)
                if previous is None or elapsed > previous[0]:
                    entries[stage] = (elapsed, ref)
        for _stage, (elapsed, ref) in sorted(entries.items()):
            if elapsed <= _BOTTLENECK_SEC:
                continue
            stage_name = _stage
            builder.add_warning(
                mcp=_infer_mcp(relative, default="vf-orchestrator"),
                code="slow_stage_bottleneck",
                detail=(
                    f"Gargalo >30s: estágio {stage_name} levou {elapsed:.3f}s"
                ),
                reference=ref,
            )
            builder.add_improvement(
                priority="P2",
                mcp=_infer_mcp(relative, default="vf-orchestrator"),
                recommendation=(
                    f"Otimizar o estágio {stage_name} ({elapsed:.1f}s > 30s) "
                    "ou avaliar cache/reuso."
                ),
                evidence=ref,
            )
    for relative, payload in showcase_reports:
        if not isinstance(payload, Mapping):
            continue
        for container in ("timings", "timings_sec"):
            timings = payload.get(container)
            if isinstance(timings, Mapping):
                _collect_timings_from_dict(
                    relative,
                    timings,
                    container=container,
                    builder=builder,
                    aggregate_stage_budgets=True,
                )
    for relative, payload in run_summaries:
        if not isinstance(payload, Mapping):
            continue
        timings = payload.get("timings_sec")
        if isinstance(timings, Mapping):
            _collect_timings_from_dict(
                relative,
                timings,
                container="timings_sec",
                builder=builder,
            )


def _is_stagnant_decup_warning(text: str) -> bool:
    folded = str(text or "").casefold()
    return "verify_not_converged" in folded and "stagnated" in folded


def _check_showcase_reports(
    builder: _AuditBuilder,
    showcase_reports: Sequence[tuple[str, Any]],
) -> None:
    for relative, payload in showcase_reports:
        if not isinstance(payload, Mapping):
            continue
        error_details = payload.get("error_details")
        if isinstance(error_details, list) and error_details:
            for index, raw_error in enumerate(error_details):
                if not isinstance(raw_error, Mapping):
                    builder.add_blocking(
                        mcp="vf-orchestrator",
                        code="showcase_error",
                        detail=str(raw_error),
                        reference=(
                            f"{relative}:error_details[{index}]={raw_error}"
                        ),
                    )
                    continue
                code = str(
                    raw_error.get("error_code")
                    or raw_error.get("code")
                    or "showcase_error"
                )
                message = str(
                    raw_error.get("message")
                    or raw_error.get("detail")
                    or raw_error.get("error")
                    or ""
                )
                stage = str(raw_error.get("stage") or "")
                mcp = _infer_mcp_for_artifact(
                    relative,
                    f"{stage} {code} {message}",
                    default="vf-orchestrator",
                )
                if (
                    _is_decup_best_effort_text(code)
                    or _is_decup_best_effort_text(message)
                ):
                    builder.add_warning(
                        mcp=mcp,
                        code="decup_exported_best_effort",
                        detail=message or f"stage={stage} code={code}",
                        reference=(
                            f"{relative}:error_details[{index}].code={code}"
                        ),
                    )
                    continue
                builder.add_blocking(
                    mcp=mcp,
                    code=code,
                    detail=message or f"stage={stage} code={code}",
                    reference=(
                        f"{relative}:error_details[{index}].code={code}"
                    ),
                )
        else:
            errors = payload.get("errors")
            if isinstance(errors, list):
                for index, raw_error in enumerate(errors):
                    text = str(raw_error)
                    mcp = _infer_mcp_for_artifact(
                        relative,
                        text,
                        default="vf-orchestrator",
                    )
                    if _is_decup_best_effort_text(text):
                        builder.add_warning(
                            mcp=mcp,
                            code="decup_exported_best_effort",
                            detail=text,
                            reference=f"{relative}:errors[{index}]={text}",
                        )
                        continue
                    builder.add_blocking(
                        mcp=mcp,
                        code="showcase_error",
                        detail=text,
                        reference=f"{relative}:errors[{index}]={text}",
                    )
        warnings = payload.get("warnings")
        if isinstance(warnings, list):
            for index, raw_warning in enumerate(warnings):
                text = str(raw_warning)
                code = (
                    text.split(":", 1)[-1].split()[0]
                    if text.split(":", 1)[-1].split()
                    else "showcase_warning"
                )
                mcp = _infer_mcp_for_artifact(
                    relative,
                    text,
                    default="vf-orchestrator",
                )
                builder.add_warning(
                    mcp=mcp,
                    code=_warning_code_for_text(
                        text,
                        code or "showcase_warning",
                    ),
                    detail=text,
                    reference=f"{relative}:warnings[{index}]={text}",
                )
                if _is_stagnant_decup_warning(text):
                    builder.add_warning(
                        mcp=mcp,
                        code="decup_stagnant_convergence",
                        detail=f"Convergência de decup estagnada: {text}",
                        reference=f"{relative}:warnings[{index}]={text}",
                    )
        stage_aborted = str(payload.get("stage_aborted") or "").strip()
        if stage_aborted:
            builder.add_blocking(
                mcp=_infer_mcp_for_artifact(
                    relative,
                    stage_aborted,
                    default="vf-orchestrator",
                ),
                code="stage_aborted",
                detail=f"Estágio abortado: {stage_aborted}",
                reference=f"{relative}:stage_aborted={stage_aborted}",
            )
        if payload.get("ok") is False:
            has_errors = bool(
                (isinstance(error_details, list) and error_details)
                or (
                    isinstance(payload.get("errors"), list)
                    and payload.get("errors")
                )
            )
            if not has_errors:
                builder.add_blocking(
                    mcp="vf-orchestrator",
                    code="showcase_failed",
                    detail=(
                        f"showcase_report.ok=False "
                        f"composite_status={payload.get('composite_status')}"
                    ),
                    reference=f"{relative}:ok=False",
                )
        _check_effect_coverage(builder, relative, payload)
        _check_golden_reports(builder, [(relative, payload)], [])


def _check_final_validations(
    builder: _AuditBuilder,
    final_validations: Sequence[tuple[str, Any]],
) -> None:
    for relative, payload in final_validations:
        if not isinstance(payload, Mapping):
            continue
        mcp = _infer_mcp(relative, default="vf-orchestrator")
        errors = payload.get("errors")
        if payload.get("ok") is False:
            error_list = (
                [str(item).strip() for item in errors if str(item).strip()]
                if isinstance(errors, list)
                else []
            )
            if error_list and all(
                _is_decup_best_effort_text(item) for item in error_list
            ):
                for index, item in enumerate(error_list):
                    builder.add_warning(
                        mcp=_infer_mcp_for_artifact(
                            relative,
                            item,
                            default=mcp,
                        ),
                        code="decup_exported_best_effort",
                        detail=item,
                        reference=f"{relative}:errors[{index}]={item}",
                    )
            else:
                detail = "; ".join(error_list)
                if not detail.strip():
                    detail = (
                        "ok=False sem errors explícitos "
                        "(ver warnings/editorial_checks)"
                    )
                builder.add_blocking(
                    mcp=mcp,
                    code="final_validation_failed",
                    detail=detail,
                    reference=f"{relative}:ok=False",
                )
        elif isinstance(errors, list) and errors:
            builder.add_inconsistency(
                category="validation_errors_with_ok_true",
                detail=(
                    f"{relative}:ok=True com errors={errors}"
                ),
                references=[
                    f"{relative}:ok=True",
                    f"{relative}:errors={errors}",
                ],
            )
        missing_files = payload.get("missing_files")
        if isinstance(missing_files, list) and missing_files:
            builder.add_blocking(
                mcp=mcp,
                code="missing_referenced_files",
                detail="Arquivos ausentes: " + ", ".join(
                    str(item) for item in missing_files
                ),
                reference=f"{relative}:missing_files={missing_files}",
            )
        warnings = payload.get("warnings")
        if isinstance(warnings, list):
            for index, raw_warning in enumerate(warnings):
                text = str(raw_warning)
                builder.add_warning(
                    mcp=_infer_mcp_for_artifact(
                        relative,
                        text,
                        default=mcp,
                    ),
                    code=_warning_code_for_text(
                        text,
                        "final_validation_warning",
                    ),
                    detail=text,
                    reference=f"{relative}:warnings[{index}]={text}",
                )
        editorial = payload.get("editorial_checks")
        if isinstance(editorial, Mapping):
            for key, value in editorial.items():
                if not isinstance(value, bool):
                    continue
                key_text = str(key)
                key_lower = key_text.casefold()
                is_defect_key = (
                    key_lower.endswith("_detected")
                    or key_lower.startswith("has_")
                )
                failed = value is True if is_defect_key else value is False
                if not failed:
                    continue
                value_text = _fmt_value(value)
                builder.add_warning(
                    mcp=_infer_mcp_for_artifact(
                        relative,
                        key_text,
                        default=mcp,
                    ),
                    code="editorial_check_failed",
                    detail=(
                        f"Editorial check falhou: "
                        f"{key_text}={value_text}"
                    ),
                    reference=(
                        f"{relative}:editorial_checks.{key_text}="
                        f"{value_text}"
                    ),
                )
        if payload.get("attributions_complete") is False:
            builder.add_warning(
                mcp="vf-broll",
                code="attributions_incomplete",
                detail="attributions_complete=False no relatório final",
                reference=f"{relative}:attributions_complete=False",
            )
        audio = payload.get("audio")
        if isinstance(audio, Mapping) and audio.get("target_reached") is False:
            builder.add_warning(
                mcp="vf-audio",
                code="audio_loudness_target_missed",
                detail=(
                    "target_reached=False no áudio: "
                    f"measured_lufs={audio.get('measured_lufs')} "
                    f"effective_lufs={audio.get('effective_lufs')}"
                ),
                reference=f"{relative}:audio.target_reached=False",
            )
        mp4_count = _numeric(payload.get("mp4_count"))
        if mp4_count is not None and mp4_count > 0:
            builder.add_warning(
                mcp="vf-orchestrator",
                code="unexpected_mp4_files",
                detail=f"mp4_count={_fmt_value(payload.get('mp4_count'))} (2b)",
                reference=f"{relative}:mp4_count={_fmt_value(mp4_count)}",
            )


def _check_run_summaries(
    builder: _AuditBuilder,
    run_summaries: Sequence[tuple[str, Any]],
) -> None:
    for relative, payload in run_summaries:
        if not isinstance(payload, Mapping):
            continue
        path_mcp = (
            _infer_mcp_for_artifact(relative, "", default="vf-orchestrator")
        )
        if payload.get("ok") is False:
            failed_stage = str(payload.get("failed_stage") or "")
            error_code = str(payload.get("error_code") or "")
            if (
                _is_decup_best_effort_text(error_code)
                or _is_decup_best_effort_text(failed_stage)
            ):
                builder.add_warning(
                    mcp=_infer_mcp_for_artifact(
                        relative,
                        f"{failed_stage} {error_code}",
                        default="vf-orchestrator",
                    ),
                    code="decup_exported_best_effort",
                    detail=(
                        f"run_summary.ok=False failed_stage={failed_stage} "
                        f"error_code={error_code}"
                    ),
                    reference=(
                        f"{relative}:error_code={error_code}"
                        if error_code
                        else f"{relative}:ok=False"
                    ),
                )
            else:
                builder.add_blocking(
                    mcp=path_mcp,
                    code="run_summary_not_ok",
                    detail=(
                        f"run_summary.ok=False failed_stage={failed_stage} "
                        f"error_code={error_code}"
                    ),
                    reference=f"{relative}:ok=False",
                )
        warnings = payload.get("warnings")
        if isinstance(warnings, list):
            for index, raw_warning in enumerate(warnings):
                text = str(raw_warning)
                mcp = _infer_mcp_for_artifact(
                    relative,
                    text,
                    default="vf-orchestrator",
                )
                builder.add_warning(
                    mcp=mcp,
                    code=_warning_code_for_text(
                        text,
                        "run_summary_warning",
                    ),
                    detail=text,
                    reference=f"{relative}:warnings[{index}]={text}",
                )
                if _is_stagnant_decup_warning(text):
                    builder.add_warning(
                        mcp=mcp,
                        code="decup_stagnant_convergence",
                        detail=f"Convergência de decup estagnada: {text}",
                        reference=f"{relative}:warnings[{index}]={text}",
                    )


def _is_resolved_long_silent_gap(item: Any) -> bool:
    if not isinstance(item, Mapping):
        return False
    reason = str(item.get("reason") or "").strip().casefold()
    visual_kind = str(item.get("visual_kind") or "").strip().casefold()
    return reason == "discard" and visual_kind != "unchecked"


def _add_decup_gate_finding(
    builder: _AuditBuilder,
    *,
    mcp: str,
    code: str,
    detail: str,
    reference: str,
    best_effort: bool,
) -> None:
    if best_effort:
        builder.add_warning(
            mcp=mcp,
            code="decup_exported_best_effort",
            detail=f"{detail} (decup_exported_best_effort=True)",
            reference=reference,
            severity="warn",
        )
        return
    builder.add_blocking(
        mcp=mcp,
        code=code,
        detail=detail,
        reference=reference,
    )


def _check_decup_artifacts(
    builder: _AuditBuilder,
    verify_reports: Sequence[tuple[str, Any]],
    cut_plans: Sequence[tuple[str, Any]],
) -> None:
    for relative, payload in verify_reports:
        if not isinstance(payload, Mapping):
            continue
        mcp = _infer_mcp(relative, default="vf-cut")
        dead = payload.get("dead_silences_count")
        dead_list = payload.get("dead_silences")
        dead_count = _numeric(dead)
        if dead_count is None and isinstance(dead_list, list):
            dead_count = float(len(dead_list))
        if dead_count is not None and dead_count > 0:
            builder.add_warning(
                mcp=mcp,
                code="dead_silences_remaining",
                detail=f"dead_silences_count={_fmt_value(dead)}",
                reference=(
                    f"{relative}:dead_silences_count={_fmt_value(dead)}"
                ),
            )
        heard = payload.get("heard_repetitions_count")
        heard_list = payload.get("heard_repetitions")
        heard_count = _numeric(heard)
        if heard_count is None and isinstance(heard_list, list):
            heard_count = float(len(heard_list))
        if heard_count is not None and heard_count > 0:
            builder.add_warning(
                mcp=mcp,
                code="heard_repetitions_remaining",
                detail=f"heard_repetitions_count={_fmt_value(heard)}",
                reference=(
                    f"{relative}:heard_repetitions_count={_fmt_value(heard)}"
                ),
            )
    for relative, payload in cut_plans:
        if not isinstance(payload, Mapping):
            continue
        mcp = _infer_mcp(relative, default="vf-cut")
        best_effort = _has_decup_best_effort_marker(payload)
        verify_summary = payload.get("verify_summary")
        if isinstance(verify_summary, Mapping):
            if verify_summary.get("export_blocked") is True:
                _add_decup_gate_finding(
                    builder,
                    mcp=mcp,
                    code="export_blocked",
                    detail="verify_summary.export_blocked=True",
                    reference=(
                        f"{relative}:verify_summary.export_blocked=True"
                    ),
                    best_effort=best_effort,
                )
            if verify_summary.get("verify_passed") is False:
                _add_decup_gate_finding(
                    builder,
                    mcp=mcp,
                    code="verify_passed_false",
                    detail="verify_summary.verify_passed=False",
                    reference=(
                        f"{relative}:verify_summary.verify_passed=False"
                    ),
                    best_effort=best_effort,
                )
            for key in ("dead_silences_count", "heard_repetitions_count"):
                value = verify_summary.get(key)
                numeric = _numeric(value)
                if numeric is not None and numeric > 0:
                    builder.add_warning(
                        mcp=mcp,
                        code=f"{key}_remaining",
                        detail=(
                            f"verify_summary.{key}={_fmt_value(value)}"
                        ),
                        reference=(
                            f"{relative}:verify_summary.{key}="
                            f"{_fmt_value(value)}"
                        ),
                    )
        if payload.get("verify_passed") is False:
            _add_decup_gate_finding(
                builder,
                mcp=mcp,
                code="verify_passed_false",
                detail="cut_plan.verify_passed=False",
                reference=f"{relative}:verify_passed=False",
                best_effort=best_effort,
            )
        if payload.get("repetition_gate_passed") is False:
            _add_decup_gate_finding(
                builder,
                mcp=mcp,
                code="repetition_gate_failed",
                detail="cut_plan.repetition_gate_passed=False",
                reference=f"{relative}:repetition_gate_passed=False",
                best_effort=best_effort,
            )
        for key in (
            "review_flags",
            "destructive_drop_warnings",
            "long_silent_gaps",
        ):
            value = payload.get(key)
            if key == "long_silent_gaps" and isinstance(value, list):
                value = [
                    item
                    for item in value
                    if not _is_resolved_long_silent_gap(item)
                ]
            if isinstance(value, list) and value:
                builder.add_warning(
                    mcp=mcp,
                    code=f"{key}_present",
                    detail=f"{key} com {len(value)} item(ns)",
                    reference=f"{relative}:{key}={value}",
                    severity="info" if key == "review_flags" else "warn",
                )


def _check_motion_results(
    builder: _AuditBuilder,
    motion_results: Sequence[tuple[str, Any]],
) -> None:
    for relative, payload in motion_results:
        if not isinstance(payload, Mapping):
            continue
        status = str(payload.get("status") or "").strip()
        if status and status.casefold() not in {
            "completed",
            "complete",
            "ok",
            "success",
        }:
            mcp = "vf-mograph"
            if status.casefold() in {"failed", "error", "blocked"}:
                builder.add_blocking(
                    mcp=mcp,
                    code="motion_apply_failed",
                    detail=f"motion_apply_result.status={status}",
                    reference=f"{relative}:status={status}",
                )
            else:
                builder.add_warning(
                    mcp=mcp,
                    code="motion_apply_status",
                    detail=f"motion_apply_result.status={status}",
                    reference=f"{relative}:status={status}",
                )
        warnings = payload.get("warnings")
        if isinstance(warnings, list):
            for index, raw_warning in enumerate(warnings):
                text = str(raw_warning)
                builder.add_warning(
                    mcp="vf-mograph",
                    code="motion_apply_warning",
                    detail=text,
                    reference=f"{relative}:warnings[{index}]={text}",
                )
        items_total = _numeric(payload.get("items_total"))
        items_completed = _numeric(payload.get("items_completed"))
        if (
            items_total is not None
            and items_completed is not None
            and items_completed < items_total
        ):
            builder.add_warning(
                mcp="vf-mograph",
                code="motion_items_incomplete",
                detail=(
                    f"items_completed={_fmt_value(items_completed)}/"
                    f"{_fmt_value(items_total)}"
                ),
                reference=(
                    f"{relative}:items_completed="
                    f"{_fmt_value(items_completed)}"
                ),
            )
        items_status = payload.get("items_status")
        if isinstance(items_status, list):
            for index, item in enumerate(items_status):
                if not isinstance(item, Mapping):
                    continue
                item_status = str(item.get("status") or "").strip()
                if item_status.casefold() in {
                    "",
                    "ok",
                    "completed",
                    "success",
                    "applied",
                    "skipped",
                }:
                    continue
                builder.add_warning(
                    mcp="vf-mograph",
                    code="motion_item_not_ok",
                    detail=(
                        f"Item {item.get('asset_id')} ({item.get('kind')}) "
                        f"status={item_status}"
                    ),
                    reference=(
                        f"{relative}:items_status[{index}].status="
                        f"{item_status}"
                    ),
                )
                if (
                    item.get("kind") in {"mograph", "card", "site_3d"}
                    and item.get("has_alpha") is False
                ):
                    builder.add_warning(
                        mcp="vf-mograph",
                        code="mograph_alpha_missing",
                        detail=(
                            f"Item {item.get('asset_id')} sem alpha "
                            f"(has_alpha=False)"
                        ),
                        reference=(
                            f"{relative}:items_status[{index}].has_alpha=False"
                        ),
                    )


def _caption_mode(payload: Mapping[str, Any]) -> str:
    for key in ("caption_mode", "mode", "caption_mode_used"):
        if key not in payload:
            continue
        value = str(payload.get(key) or "").strip()
        if value:
            return value
    return ""


def _caption_manifests_present(payload: Mapping[str, Any]) -> bool:
    manifests = payload.get("manifests")
    if not isinstance(manifests, Mapping):
        return False
    raw = manifests.get("captions")
    if isinstance(raw, Mapping):
        return bool(raw)
    if isinstance(raw, (list, tuple)):
        return bool(raw)
    return bool(str(raw or "").strip())


def _job_states_for_kdenlive(
    kdenlive_path: Path,
    target: Path,
    job_states: Sequence[tuple[Path, str, Mapping[str, Any]]],
) -> list[tuple[str, Mapping[str, Any]]]:
    if not job_states:
        return []
    target_resolved = target.resolve()
    current = kdenlive_path.parent
    while True:
        matched: list[tuple[str, Mapping[str, Any]]] = []
        for job_path, relative, payload in job_states:
            parent = job_path.parent
            if parent == current:
                matched.append((relative, payload))
                continue
            try:
                rel_parts = [
                    part.casefold()
                    for part in parent.relative_to(current).parts
                ]
            except ValueError:
                continue
            if rel_parts and rel_parts[0] in {"_dados", "state"}:
                matched.append((relative, payload))
        if matched:
            return matched
        if current == target or current == target_resolved:
            break
        if current.parent == current:
            break
        current = current.parent
    return []


def _check_captions_artifacts(
    builder: _AuditBuilder,
    captions_plans: Sequence[tuple[str, Any]],
    kdenlive_entries: Sequence[tuple[Path, str]],
    job_states: Sequence[tuple[Path, str, Mapping[str, Any]]],
    target: Path,
) -> None:
    for relative, payload in captions_plans:
        if not isinstance(payload, Mapping):
            continue
        mode = _caption_mode(payload)
        dialogue_count = _numeric(payload.get("dialogue_count"))
        if dialogue_count is None and isinstance(payload.get("dialogues"), list):
            dialogue_count = float(len(payload.get("dialogues") or []))
        if (
            dialogue_count is not None
            and dialogue_count == 0.0
            and mode.casefold() != "off"
        ):
            builder.add_warning(
                mcp="vf-captions",
                code="captions_empty_dialogues",
                detail=(
                    f"captions_plan sem diálogos (dialogue_count=0) com "
                    f"caption_mode={mode or '<unset>'}"
                ),
                reference=f"{relative}:dialogue_count=0",
            )
    for path, relative in kdenlive_entries:
        candidates = _job_states_for_kdenlive(path, target, job_states)
        if not candidates:
            continue
        caption_job = next(
            (
                (job_relative, job_payload)
                for job_relative, job_payload in candidates
                if _caption_manifests_present(job_payload)
            ),
            None,
        )
        if caption_job is None:
            continue
        sidecar = Path(f"{path}.ass")
        try:
            has_sidecar = sidecar.is_file() and sidecar.stat().st_size > 0
        except OSError:
            has_sidecar = False
        if has_sidecar:
            continue
        job_relative, _job_payload = caption_job
        builder.add_warning(
            mcp="vf-captions",
            code="captions_sidecar_missing",
            detail=(
                f"Sidecar {sidecar.name} ausente ou vazio ao lado de "
                f"{relative}, apesar de {job_relative}:manifests.captions"
            ),
            reference=(
                f"{relative}:captions_sidecar_missing={sidecar.name}"
            ),
        )


def _edit_plan_has_content(payload: Mapping[str, Any]) -> bool:
    containers: list[Mapping[str, Any]] = [payload]
    for key in ("plan", "result", "edit_plan"):
        nested = payload.get(key)
        if isinstance(nested, Mapping):
            containers.append(nested)
    content_keys = (
        "brolls",
        "mographs",
        "camera_fx",
        "captions",
        "music",
        "sfx",
        "shorts",
        "segments",
        "blocks",
        "actions",
    )
    for container in containers:
        for key in content_keys:
            value = container.get(key)
            if isinstance(value, Mapping) and value:
                return True
            if isinstance(value, (list, tuple)) and len(value) > 0:
                return True
            if isinstance(value, str) and value.strip():
                return True
    return False


def _check_planner_artifacts(
    builder: _AuditBuilder,
    edit_plans: Sequence[tuple[str, Any]],
) -> None:
    for relative, payload in edit_plans:
        if not isinstance(payload, Mapping):
            continue
        if not _edit_plan_has_content(payload):
            builder.add_warning(
                mcp="vf-planner",
                code="planner_empty_edit_plan",
                detail=(
                    "edit_plan sem brolls/mographs/camera_fx/captions/music/"
                    "sfx/shorts nem segmentos/blocos/ações "
                    "(campos do contrato e legados vazios)"
                ),
                reference=(
                    f"{relative}:brolls,mographs,camera_fx,captions,music,"
                    "sfx,shorts,segments,blocks,actions=<empty>"
                ),
            )
        fallback_flag = payload.get("fallback_used") is True
        source = str(payload.get("source") or "").strip()
        source_seed = source.casefold() == "deterministic_seed"
        if fallback_flag or source_seed:
            reasons: list[str] = []
            references: list[str] = []
            if fallback_flag:
                reasons.append("fallback_used=True")
                references.append(f"{relative}:fallback_used=True")
            if source_seed:
                reasons.append(f"source={source}")
                references.append(f"{relative}:source={source}")
            builder.add_warning(
                mcp="vf-planner",
                code="planner_fallback_used",
                detail=(
                    "Planner recorreu ao fallback determinístico: "
                    + ", ".join(reasons)
                ),
                reference=references[0],
                severity="info",
            )


def _catalog_collection_empty(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, Mapping):
        return all(_catalog_collection_empty(item) for item in value.values())
    if isinstance(value, (list, tuple, set)):
        return len(value) == 0
    if isinstance(value, str):
        return not value.strip()
    return False


def _check_vault_artifacts(
    builder: _AuditBuilder,
    vault_enums: Sequence[tuple[str, Any]],
) -> None:
    for relative, payload in vault_enums:
        if not isinstance(payload, Mapping):
            continue
        tags = payload.get("tags_by_type")
        audio = payload.get("audio_ids")
        if not (
            _catalog_collection_empty(tags)
            and _catalog_collection_empty(audio)
        ):
            continue
        builder.add_warning(
            mcp="vf-vault",
            code="vault_catalog_empty",
            detail=(
                "Catálogo Vault vazio (tags_by_type e audio_ids sem "
                "entradas); o pipeline pode usar fallback externo."
            ),
            reference=(
                f"{relative}:tags_by_type={_fmt_value(tags)};"
                f"audio_ids={_fmt_value(audio)}"
            ),
            severity="info",
        )


def _check_manifests(
    builder: _AuditBuilder,
    manifests: Sequence[tuple[str, Any]],
) -> None:
    for relative, payload in manifests:
        if not isinstance(payload, Mapping):
            continue
        stage = str(payload.get("stage") or "")
        mcp = _infer_mcp(relative, default="vf-orchestrator")
        if "motion" in stage.casefold() or "mograph" in stage.casefold():
            mcp = "vf-mograph"
        elif stage == "broll":
            mcp = "vf-broll"
        elif stage == "audio":
            mcp = "vf-audio"
        elif stage == "captions":
            mcp = "vf-captions"
        elif stage == "shorts":
            mcp = "vf-shorts"
        elif stage in {"cut", "decup"}:
            mcp = _infer_mcp(relative, default="vf-cut")
        warnings = payload.get("warnings")
        if isinstance(warnings, list):
            for index, raw_warning in enumerate(warnings):
                text = str(raw_warning)
                builder.add_warning(
                    mcp=mcp,
                    code="manifest_warning",
                    detail=text,
                    reference=f"{relative}:warnings[{index}]={text}",
                )
        meta = payload.get("meta")
        if isinstance(meta, Mapping):
            if meta.get("has_alpha") is False:
                builder.add_warning(
                    mcp=mcp,
                    code="mograph_alpha_missing",
                    detail=f"{relative}:meta.has_alpha=False",
                    reference=f"{relative}:meta.has_alpha=False",
                )
            for key in (
                "warnings",
                "error_code",
                "blocking_reasons",
            ):
                value = meta.get(key)
                if isinstance(value, list):
                    for index, raw_item in enumerate(value):
                        text = str(raw_item)
                        if key == "warnings":
                            builder.add_warning(
                                mcp=mcp,
                                code="manifest_warning",
                                detail=text,
                                reference=(
                                    f"{relative}:meta.{key}[{index}]={text}"
                                ),
                            )
                        elif text:
                            builder.add_warning(
                                mcp=mcp,
                                code=str(raw_item),
                                detail=text,
                                reference=(
                                    f"{relative}:meta.{key}[{index}]={text}"
                                ),
                            )
                elif isinstance(value, str) and value.strip():
                    builder.add_warning(
                        mcp=mcp,
                        code=key,
                        detail=value,
                        reference=f"{relative}:meta.{key}={value}",
                    )


def _check_decup_comparisons(
    builder: _AuditBuilder,
    decup_comparisons: Sequence[tuple[str, Any]],
) -> None:
    for relative, payload in decup_comparisons:
        if not isinstance(payload, Mapping):
            continue
        if payload.get("ok") is False:
            builder.add_blocking(
                mcp="vf-orchestrator",
                code="decup_comparison_failed",
                detail=(
                    f"decup_comparison.ok=False "
                    f"winner={payload.get('winner')}"
                ),
                reference=f"{relative}:ok=False",
            )
        warnings = payload.get("warnings")
        if isinstance(warnings, list):
            for index, raw_warning in enumerate(warnings):
                text = str(raw_warning)
                builder.add_warning(
                    mcp=_infer_mcp_from_text(text, default="vf-decup"),
                    code="decup_comparison_warning",
                    detail=text,
                    reference=f"{relative}:warnings[{index}]={text}",
                )


_XML_TIME_RE = re.compile(
    r"^(?P<h>\d+):(?P<m>\d{2}):(?P<s>\d{2})(?:[.,](?P<frac>\d{1,6}))?$"
)
_XML_SHORT_TIME_RE = re.compile(
    r"^(?P<m>\d+):(?P<s>\d{2})(?:[.,](?P<frac>\d{1,6}))?$"
)
_XML_CHAPTER_STAMP_RE = re.compile(r"^\s*\d{1,2}:\d{2}(?::\d{2})?\s*")
_XML_WORD_RE = re.compile(r"[A-Za-zÀ-ÿ0-9]+")
_XML_CAMERA_FLASH_SEC = 2.0
_XML_VISUAL_DROUGHT_SEC = 20.0
_XML_LONG_VIDEO_SEC = 60.0
_XML_FINDING_CODES = frozenset(
    {
        "track_name_mismatch",
        "long_visual_drought",
        "camera_fx_flash_gap",
        "camera_fx_noop_filter",
        "duplicate_bin_file_hash",
        "mograph_timeline_clustered",
        "short_duplicate_source_window",
        "split_screen_missing_crop",
        "truncated_chapter_guide",
        "invalid_kdenlive_xml",
        "orientation_mismatch",
        "entry_exceeds_producer_out",
        "v2_broll_repeated_resource",
        "camera_fx_micro_gap",
        "pip_fade_before_drawbox",
        "suspicious_low_bitrate_asset",
        "v2_broll_noop_qtblend",
        "v2_broll_micro_flash_gap",
        "v2_broll_desert_or_late_start",
        "camera_fx_collapsed_styles",
        "camera_fx_micro_sliver",
        "music_loop_micro_fade_dip",
        "chapter_dangling_or_late",
    }
)
_XML_LOW_BITRATE_MIN_DURATION_SEC = 3.0
_XML_LOW_BITRATE_MIN_BYTES_PER_SEC = 15_000.0
_XML_MOTION_OVERLAY_MIN_BYTES_PER_SEC = 2_500.0
_XML_V2_MICRO_FLASH_MIN_SEC = 0.05
_XML_V2_MICRO_FLASH_MAX_SEC = 1.50
_XML_V2_LONG_VIDEO_SEC = 120.0
_XML_V2_DESERT_VIDEO_SEC = 180.0
_XML_V2_LATE_START_SEC = 35.0
_XML_V2_INTERNAL_BLANK_SEC = 50.0
_XML_CAMERA_FX_MIN_LABELS = 6
_XML_CAMERA_FX_SLIVER_SEC = 0.50
_XML_MUSIC_MICRO_FADE_SEC = 0.05
_XML_CHAPTER_LATE_MARGIN_SEC = 15.0
_XML_PT_TRAILING_STOPWORDS = frozenset(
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
        "segundo",
    }
)


class _KdenliveFindings(list):
    """List of XML findings with compatibility mapping accessors."""

    def __init__(self, items: Iterable[dict[str, Any]] = (), *, path: str = "") -> None:
        super().__init__(items)
        self.path = path

    def __getitem__(self, key: Any) -> Any:
        if isinstance(key, str):
            if key in {"findings", "inconsistencies"}:
                return list(self)
            if key == "ok":
                return not any(
                    str(item.get("severity") or "") == "error"
                    for item in self
                )
            if key == "path":
                return self.path
            if key == "errors":
                return [
                    item for item in self if item.get("severity") == "error"
                ]
            if key == "count":
                return len(self)
            if key == "error_code":
                for item in self:
                    if str(item.get("severity") or "") == "error":
                        return str(item.get("code") or "")
                return ""
            if key == "improvements":
                return [
                    {
                        "priority": item.get("priority", "P1"),
                        "mcp": item.get("mcp", "vf-orchestrator"),
                        "recommendation": item.get("recommendation", ""),
                        "evidence": (
                            (item.get("references") or [""])[0]
                            if item.get("references")
                            else item.get("reference", "")
                        ),
                    }
                    for item in self
                ]
            raise KeyError(key)
        return super().__getitem__(key)

    def get(self, key: str, default: Any = None) -> Any:
        try:
            return self[key]
        except KeyError:
            return default


def _xml_prop_text(element: ET.Element | None, name: str) -> str:
    if element is None:
        return ""
    for prop in element.findall("property"):
        if prop.get("name") == name:
            return str(prop.text or "").strip()
    return ""


def _xml_time_seconds(raw: Any, fps: float) -> float | None:
    text = str(raw or "").strip()
    if not text:
        return None
    numeric = _numeric(text)
    if numeric is not None:
        return max(0.0, numeric)
    match = _XML_TIME_RE.match(text)
    if match:
        frac = str(match.group("frac") or "0").ljust(3, "0")[:3]
        return (
            int(match.group("h")) * 3600.0
            + int(match.group("m")) * 60.0
            + int(match.group("s"))
            + int(frac) / 1000.0
        )
    match = _XML_SHORT_TIME_RE.match(text)
    if match:
        frac = str(match.group("frac") or "0").ljust(3, "0")[:3]
        return (
            int(match.group("m")) * 60.0
            + int(match.group("s"))
            + int(frac) / 1000.0
        )
    return None


def _xml_parse_rect(raw: str) -> tuple[float, float, float, float] | None:
    text = str(raw or "").strip()
    if not text:
        return None
    first = text.split(";", 1)[0]
    payload = first.split("=", 1)[1] if "=" in first else first
    numbers = re.findall(r"-?\d+(?:\.\d+)?", payload)
    if len(numbers) < 4:
        return None
    try:
        x, y, width, height = (float(value) for value in numbers[:4])
    except ValueError:
        return None
    return x, y, width, height


def _xml_entry_filters(
    entry: ET.Element,
) -> tuple[bool, bool, tuple[float, float, float, float] | None]:
    has_qtblend = False
    has_crop = False
    rect: tuple[float, float, float, float] | None = None
    for filter_element in entry.findall("filter"):
        service = _xml_prop_text(filter_element, "mlt_service").casefold()
        kdenlive_id = _xml_prop_text(filter_element, "kdenlive_id").casefold()
        if service == "qtblend" or kdenlive_id == "qtblend":
            has_qtblend = True
            if rect is None:
                rect = _xml_parse_rect(
                    _xml_prop_text(filter_element, "rect")
                )
        if (
            "avfilter.crop" in service
            or service == "crop"
            or kdenlive_id == "avfilter.crop"
        ):
            has_crop = True
    return has_qtblend, has_crop, rect


def _xml_playlist_entries(
    playlist: ET.Element | None,
    producers: Mapping[str, ET.Element],
    fps: float,
) -> list[dict[str, Any]]:
    if playlist is None:
        return []
    entries: list[dict[str, Any]] = []
    cursor = 0.0
    for child in list(playlist):
        if child.tag == "blank":
            length = _xml_time_seconds(child.get("length"), fps)
            if length and length > 0:
                cursor += length
            continue
        if child.tag != "entry":
            continue
        in_raw = str(child.get("in") or "").strip()
        out_raw = str(child.get("out") or "").strip()
        in_sec = _xml_time_seconds(in_raw, fps)
        out_sec = _xml_time_seconds(out_raw, fps)
        if in_sec is not None and out_sec is not None and out_sec >= in_sec:
            duration = out_sec - in_sec + 1.0 / max(1.0, fps)
        else:
            raw_length = _xml_prop_text(child, "length")
            duration = _xml_time_seconds(raw_length, fps) or 0.0
            if in_sec is None:
                in_sec = 0.0
            if out_sec is None:
                out_sec = in_sec + max(0.0, duration)
        start = cursor
        end = start + max(0.0, duration)
        producer_id = str(child.get("producer") or "")
        producer_element = producers.get(producer_id)
        resource = _xml_prop_text(producer_element, "resource")
        clipname = _xml_prop_text(producer_element, "kdenlive:clipname")
        has_qtblend, has_crop, rect = _xml_entry_filters(child)
        entries.append(
            {
                "producer_id": producer_id,
                "resource": resource,
                "clipname": clipname,
                "in_raw": in_raw,
                "out_raw": out_raw,
                "source_in": float(in_sec or 0.0),
                "source_out": float(out_sec or 0.0),
                "timeline_start": start,
                "timeline_end": end,
                "duration": max(0.0, duration),
                "has_qtblend": has_qtblend,
                "has_crop": has_crop,
                "rect": rect,
            }
        )
        cursor = end
    return entries


def _xml_document_model(
    root: ET.Element,
) -> dict[str, Any]:
    profile = root.find("profile")
    fps_num = 30.0
    fps_den = 1.0
    width = 1920
    height = 1080
    if profile is not None:
        try:
            fps_num = max(1.0, float(profile.get("frame_rate_num") or 30))
            fps_den = max(1.0, float(profile.get("frame_rate_den") or 1))
            width = int(float(profile.get("width") or 1920))
            height = int(float(profile.get("height") or 1080))
        except (TypeError, ValueError):
            pass
    fps = fps_num / fps_den
    producers: dict[str, ET.Element] = {}
    for element in root.iter():
        if element.tag in {"chain", "producer"}:
            element_id = str(element.get("id") or "")
            if element_id:
                producers.setdefault(element_id, element)
    playlists = {
        str(playlist.get("id")): playlist
        for playlist in root.findall("playlist")
        if playlist.get("id")
    }
    main_bin = root.find("playlist[@id='main_bin']")
    tractors = {
        str(tractor.get("id")): tractor
        for tractor in root.findall("tractor")
        if tractor.get("id")
    }
    sequence: ET.Element | None = None
    for tractor in root.findall("tractor"):
        if _xml_prop_text(tractor, "kdenlive:producer_type") == "17":
            sequence = tractor
            break
    if sequence is None and main_bin is not None:
        active = _xml_prop_text(
            main_bin,
            "kdenlive:docproperties.activetimeline",
        )
        sequence = tractors.get(active)
    if sequence is None:
        for tractor in root.findall("tractor"):
            if _xml_prop_text(
                tractor,
                "kdenlive:sequenceproperties.guides",
            ):
                sequence = tractor
                break
    if sequence is None:
        candidates = [
            tractor
            for tractor in root.findall("tractor")
            if _xml_prop_text(tractor, "kdenlive:projectTractor") != "1"
            and not _xml_prop_text(tractor, "kdenlive:track_name")
            and any(
                str(track.get("producer") or "") in tractors
                for track in tractor.findall("track")
            )
        ]
        if candidates:
            sequence = candidates[-1]
    track_elements: list[ET.Element] = []
    if sequence is not None:
        for track_element in sequence.findall("track"):
            producer_id = str(track_element.get("producer") or "")
            candidate = tractors.get(producer_id)
            if candidate is not None and _xml_prop_text(
                candidate,
                "kdenlive:track_name",
            ):
                track_elements.append(candidate)
    if not track_elements:
        track_elements = [
            tractor
            for tractor in root.findall("tractor")
            if tractor is not sequence
            and _xml_prop_text(tractor, "kdenlive:projectTractor") != "1"
            and _xml_prop_text(tractor, "kdenlive:track_name")
        ]
    tracks: list[dict[str, Any]] = []
    for tractor in track_elements:
        tractor_id = str(tractor.get("id") or "")
        track_name = _xml_prop_text(tractor, "kdenlive:track_name") or tractor_id
        is_audio = (
            _xml_prop_text(tractor, "kdenlive:audio_track") == "1"
            or track_name.strip().upper().startswith("A")
        )
        entries: list[dict[str, Any]] = []
        for track_element in tractor.findall("track"):
            playlist = playlists.get(str(track_element.get("producer") or ""))
            entries.extend(
                _xml_playlist_entries(playlist, producers, fps)
            )
        entries.sort(key=lambda item: float(item["timeline_start"]))
        tracks.append(
            {
                "id": tractor_id,
                "name": track_name,
                "kind": "audio" if is_audio else "video",
                "entries": entries,
                "element": tractor,
            }
        )
    return {
        "fps": fps,
        "width": width,
        "height": height,
        "producers": producers,
        "playlists": playlists,
        "main_bin": main_bin,
        "tractors": tractors,
        "sequence": sequence,
        "tracks": tracks,
    }


def _xml_duration_seconds(model: Mapping[str, Any]) -> float:
    sequence = model.get("sequence")
    fps = float(model.get("fps") or 30.0)
    if isinstance(sequence, ET.Element):
        raw_max = _xml_prop_text(sequence, "kdenlive:maxduration")
        try:
            numeric = float(raw_max)
        except (TypeError, ValueError):
            numeric = None
        if numeric is not None and numeric > 0:
            return numeric / fps
        duration_sec = _xml_time_seconds(
            _xml_prop_text(sequence, "kdenlive:duration"),
            fps,
        )
        if duration_sec is not None and duration_sec > 0:
            return duration_sec
        out_sec = _xml_time_seconds(sequence.get("out"), fps)
        if out_sec is not None:
            return out_sec + 1.0 / max(1.0, fps)
    return max(
        (
            float(entry["timeline_end"])
            for track in model.get("tracks") or []
            for entry in track.get("entries") or []
        ),
        default=0.0,
    )


def _xml_v1_track(tracks: Sequence[Mapping[str, Any]]) -> Mapping[str, Any] | None:
    video_tracks = [
        track for track in tracks if track.get("kind") == "video"
    ]
    if not video_tracks:
        return None
    for track in video_tracks:
        name = str(track.get("name") or "").casefold()
        if re.match(r"^v1(?:\b|\s|$)", name) or "principal" in name:
            return track
    return video_tracks[0]


def _xml_source_window(
    v1: Mapping[str, Any] | None,
) -> tuple[tuple[str, str], ...]:
    if v1 is None:
        return ()
    pairs: list[tuple[str, str]] = []
    for entry in v1.get("entries") or []:
        in_raw = str(entry.get("in_raw") or "").strip()
        out_raw = str(entry.get("out_raw") or "").strip()
        if in_raw or out_raw:
            pairs.append((in_raw, out_raw))
    return tuple(sorted(set(pairs)))


def _xml_visual_gaps(
    intervals: Sequence[tuple[float, float]],
    duration: float,
) -> tuple[float, float, float]:
    if duration <= 0.0:
        return 0.0, 0.0, 0.0
    clipped = sorted(
        (max(0.0, start), min(duration, end))
        for start, end in intervals
        if end > start and end > 0.0 and start < duration
    )
    merged: list[tuple[float, float]] = []
    for start, end in clipped:
        if merged and start <= merged[-1][1] + 1e-6:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    if not merged:
        return duration, 0.0, duration
    gaps: list[tuple[float, float, float]] = []
    cursor = 0.0
    for start, end in merged:
        if start - cursor > 1e-6:
            gaps.append((start - cursor, cursor, start))
        cursor = max(cursor, end)
    if duration - cursor > 1e-6:
        gaps.append((duration - cursor, cursor, duration))
    if not gaps:
        return 0.0, 0.0, 0.0
    gap, start, end = max(gaps, key=lambda item: (item[0], -item[1]))
    return gap, start, end



def _xml_qtblend_filter_is_identity(
    filter_element: ET.Element,
    *,
    width: float,
    height: float,
) -> bool:
    service = _xml_prop_text(filter_element, "mlt_service").casefold()
    kdenlive_id = _xml_prop_text(filter_element, "kdenlive_id").casefold()
    if service != "qtblend" and kdenlive_id != "qtblend":
        return False
    rect_text = _xml_prop_text(filter_element, "rect").strip()
    if not rect_text:
        return False
    segments = [
        segment.strip()
        for segment in re.split(r"[;\n]+", rect_text)
        if segment.strip()
    ]
    if not segments:
        return False
    for segment in segments:
        payload = segment.split("=", 1)[1] if "=" in segment else segment
        numbers = re.findall(r"-?\d+(?:\.\d+)?", payload)
        if len(numbers) < 4:
            return False
        try:
            x, y, rect_w, rect_h = (float(value) for value in numbers[:4])
        except ValueError:
            return False
        if (
            abs(x) > 1e-6
            or abs(y) > 1e-6
            or abs(rect_w - width) > 1e-6
            or abs(rect_h - height) > 1e-6
        ):
            return False
    rotation_text = _xml_prop_text(filter_element, "rotation").strip()
    if rotation_text:
        for segment in re.split(r"[;\n]+", rotation_text):
            payload = (
                segment.split("=", 1)[1] if "=" in segment else segment
            )
            numbers = re.findall(r"-?\d+(?:\.\d+)?", payload)
            if not numbers:
                continue
            try:
                rotation = float(numbers[0])
            except ValueError:
                return False
            if abs(rotation) > 1e-6:
                return False
    return True


def _xml_v1_identity_qtblend_filters(
    v1: Mapping[str, Any],
    playlists: Mapping[str, ET.Element],
    *,
    width: float,
    height: float,
) -> list[tuple[int, ET.Element, ET.Element]]:
    tractor = v1.get("element")
    if not isinstance(tractor, ET.Element):
        return []
    results: list[tuple[int, ET.Element, ET.Element]] = []
    for track_element in tractor.findall("track"):
        playlist = playlists.get(
            str(track_element.get("producer") or "")
        )
        if playlist is None:
            continue
        for entry_index, entry in enumerate(playlist.findall("entry")):
            for filter_element in entry.findall("filter"):
                if _xml_qtblend_filter_is_identity(
                    filter_element,
                    width=width,
                    height=height,
                ):
                    results.append(
                        (entry_index, entry, filter_element)
                    )
    return results

def _xml_raw_playlist_entries(
    playlist: ET.Element | None,
    fps: float,
) -> list[dict[str, Any]]:
    if playlist is None:
        return []
    entries: list[dict[str, Any]] = []
    cursor = 0.0
    for child in list(playlist):
        if child.tag == "blank":
            length = _xml_time_seconds(child.get("length"), fps)
            if length and length > 0:
                cursor += length
            continue
        if child.tag != "entry":
            continue
        in_raw = str(child.get("in") or "").strip()
        out_raw = str(child.get("out") or "").strip()
        in_sec = _xml_time_seconds(in_raw, fps)
        out_sec = _xml_time_seconds(out_raw, fps)
        if in_sec is not None and out_sec is not None and out_sec >= in_sec:
            duration = out_sec - in_sec + 1.0 / max(1.0, fps)
        else:
            duration = (
                _xml_time_seconds(
                    _xml_prop_text(child, "length"),
                    fps,
                )
                or 0.0
            )
        start = cursor
        end = start + max(0.0, duration)
        entries.append(
            {
                "element": child,
                "timeline_start": start,
                "timeline_end": end,
                "duration": max(0.0, duration),
                "in_raw": in_raw,
                "out_raw": out_raw,
            }
        )
        cursor = end
    return entries


def _xml_track_raw_entries(
    track: Mapping[str, Any],
    playlists: Mapping[str, ET.Element],
    fps: float,
) -> list[dict[str, Any]]:
    tractor = track.get("element")
    if not isinstance(tractor, ET.Element):
        return []
    entries: list[dict[str, Any]] = []
    for track_element in tractor.findall("track"):
        playlist = playlists.get(
            str(track_element.get("producer") or "")
        )
        if playlist is not None:
            entries.extend(_xml_raw_playlist_entries(playlist, fps))
    entries.sort(key=lambda item: float(item["timeline_start"]))
    return entries


def _xml_guides(
    root: ET.Element,
    sequence: ET.Element | None,
) -> list[Mapping[str, Any]]:
    owner = sequence
    guide_text = ""
    if isinstance(owner, ET.Element):
        guide_text = _xml_prop_text(
            owner,
            "kdenlive:sequenceproperties.guides",
        )
    if not guide_text:
        for element in root.iter():
            candidate = _xml_prop_text(
                element,
                "kdenlive:sequenceproperties.guides",
            )
            if candidate:
                guide_text = candidate
                break
    if not guide_text:
        return []
    try:
        guides = json.loads(guide_text)
    except (ValueError, TypeError):
        return []
    if not isinstance(guides, list):
        return []
    return [item for item in guides if isinstance(item, Mapping)]


def _xml_fold_token(token: str) -> str:
    decomposed = unicodedata.normalize("NFKD", str(token or ""))
    stripped = "".join(
        character
        for character in decomposed
        if not unicodedata.combining(character)
    )
    return stripped.casefold().strip(" .,;:!?…")


def _xml_is_v2_broll_track(track: Mapping[str, Any]) -> bool:
    if track.get("kind") != "video":
        return False
    name = str(track.get("name") or "").casefold()
    return bool(
        re.match(r"^v2(?:\b|\s|$)", name)
        or any(token in name for token in ("b-roll", "broll", "b_roll"))
    )


def _xml_is_v4_pip_track(track: Mapping[str, Any]) -> bool:
    if track.get("kind") != "video":
        return False
    name = str(track.get("name") or "").casefold()
    return "pip" in name and ("v4" in name or name.startswith("pip"))


def _xml_is_a3_music_track(track: Mapping[str, Any]) -> bool:
    if track.get("kind") != "audio":
        return False
    name = str(track.get("name") or "").casefold()
    return bool(
        re.match(r"^a3(?:\b|\s|$)", name)
        or "música" in name
        or "musica" in name
        or "music" in name
    )


def _xml_is_motion_track(track: Mapping[str, Any]) -> bool:
    if track.get("kind") != "video":
        return False
    name = str(track.get("name") or "").casefold()
    return bool(
        re.match(r"^v3(?:b)?(?:\b|\s|$)", name)
        or "motion" in name
        or "mograph" in name
    )


def _xml_motion_resources(
    tracks: Sequence[Mapping[str, Any]],
) -> set[str]:
    resources: set[str] = set()
    for track in tracks:
        if not _xml_is_motion_track(track):
            continue
        for entry in track.get("entries") or []:
            raw = str(entry.get("resource") or "").strip()
            if raw:
                resources.add(raw.replace("\\", "/").casefold())
    return resources


def _xml_video_asset_classification(
    *,
    resource: str,
    folder_id: str,
    motion_resources: set[str],
) -> tuple[str, bool]:
    normalized = str(resource or "").replace("\\", "/").strip()
    lowered = normalized.casefold()
    parts = {part.casefold() for part in Path(lowered).parts}
    filename = Path(lowered).name
    is_motion = (
        str(folder_id or "").strip() == "13"
        or lowered in motion_resources
        or "motion" in parts
        or "mograph" in parts
        or "motion" in filename
        or "mograph" in filename
    )
    if is_motion:
        return "vf-mograph", True
    if (
        str(folder_id or "").strip() == "12"
        or "broll" in parts
        or "b-roll" in parts
        or "b_roll" in parts
        or any(
            marker in filename
            for marker in ("broll", "b-roll", "b_roll")
        )
    ):
        return "vf-broll", False
    if (
        "facepip" in filename
        or "face_pip" in filename
        or "bottom" in filename
        or "pip" in parts
        or "pip" in filename
    ):
        return "vf-shorts", False
    if (
        str(folder_id or "").strip() == "10"
        or "a_roll" in lowered
        or "a-roll" in lowered
        or "aroll" in lowered
        or filename == "source"
        or filename.startswith("source.")
    ):
        return "vf-cut", False
    return "vf-orchestrator", False


def _xml_filter_identity(filter_element: ET.Element) -> str:
    return (
        _xml_prop_text(filter_element, "kdenlive_id")
        or _xml_prop_text(filter_element, "mlt_service")
    ).casefold()


def _xml_qtblend_rect_sequence(
    entry_element: ET.Element,
    *,
    width: float,
    height: float,
) -> tuple[tuple[float, float, float, float], ...]:
    if width <= 0 or height <= 0:
        return ()
    for filter_element in entry_element.findall("filter"):
        if _xml_filter_identity(filter_element) != "qtblend":
            continue
        rect_text = _xml_prop_text(filter_element, "rect").strip()
        if not rect_text:
            continue
        sequence: list[tuple[float, float, float, float]] = []
        for segment in re.split(r"[;\n]+", rect_text):
            segment = segment.strip()
            if not segment:
                continue
            payload = (
                segment.split("=", 1)[1] if "=" in segment else segment
            )
            numbers = re.findall(r"-?\d+(?:\.\d+)?", payload)
            if len(numbers) < 4:
                continue
            try:
                x, y, rect_w, rect_h = (
                    float(value) for value in numbers[:4]
                )
            except ValueError:
                continue
            sequence.append(
                (
                    round(x / width, 5),
                    round(y / height, 5),
                    round(rect_w / width, 5),
                    round(rect_h / height, 5),
                )
            )
        if sequence:
            return tuple(sequence)
    return ()


def _xml_audio_fade_span_seconds(
    filter_element: ET.Element,
    fps: float,
) -> float | None:
    level = _xml_prop_text(filter_element, "level").strip()
    if level:
        moments: list[float] = []
        for segment in re.split(r"[;\n]+", level):
            segment = segment.strip()
            if not segment:
                continue
            raw_time = (
                segment.split("=", 1)[0] if "=" in segment else segment
            )
            parsed = _xml_time_seconds(raw_time, fps)
            if parsed is not None:
                moments.append(parsed)
        if len(moments) >= 2:
            return max(moments) - min(moments)
    in_sec = _xml_time_seconds(filter_element.get("in"), fps)
    out_sec = _xml_time_seconds(filter_element.get("out"), fps)
    if in_sec is not None and out_sec is not None and out_sec >= in_sec:
        return out_sec - in_sec + 1.0 / max(1.0, fps)
    return None


def _kdenlive_finding(
    *,
    code: str,
    mcp: str,
    detail: str,
    references: Sequence[str],
    recommendation: str,
    priority: str = "P1",
    severity: str = "warn",
    tractor: str = "",
    guide: str = "",
) -> dict[str, Any]:
    refs = [str(item) for item in references if str(item)]
    return {
        "code": code,
        "category": code,
        "mcp": mcp,
        "severity": severity,
        "detail": detail,
        "description": detail,
        "reference": refs[0] if refs else "",
        "references": refs,
        "recommendation": recommendation,
        "fix_hint": recommendation,
        "priority": priority,
        "tractor": tractor,
        "guide": guide,
    }


def _xml_safe_area_guide_comments(
    root: ET.Element,
    sequence: ET.Element | None,
) -> list[str]:
    owner = sequence
    guide_text = ""
    if isinstance(owner, ET.Element):
        guide_text = _xml_prop_text(
            owner,
            "kdenlive:sequenceproperties.guides",
        )
    if not guide_text:
        for element in root.iter():
            candidate = _xml_prop_text(
                element,
                "kdenlive:sequenceproperties.guides",
            )
            if candidate:
                guide_text = candidate
                owner = element
                break
    if not guide_text:
        return []
    try:
        guides = json.loads(guide_text)
    except (ValueError, TypeError):
        return []
    if not isinstance(guides, list):
        return []
    comments: list[str] = []
    for raw_guide in guides:
        if not isinstance(raw_guide, Mapping):
            continue
        comment = str(raw_guide.get("comment") or "").strip()
        if "safe_area" in comment:
            comments.append(comment)
    return comments


def _audit_payload_declares_full_broll(payload: object) -> bool:
    if not isinstance(payload, Mapping):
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


def _xml_audit_json_declares_full_broll(path: Path) -> bool:
    try:
        if not path.is_file() or path.stat().st_size > 2_000_000:
            return False
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return False
    if _audit_payload_declares_full_broll(payload):
        return True
    if not isinstance(payload, Mapping):
        return False
    for key in ("meta", "recipe", "plan", "broll", "config", "settings"):
        if _audit_payload_declares_full_broll(payload.get(key)):
            return True
    if str(payload.get("channel_profile") or "") == "dark_channel":
        return True
    return False


def _kdenlive_audit_is_full_broll(
    *,
    model: Mapping[str, Any],
    tracks: Sequence[Mapping[str, Any]],
    source_path: Path | None,
    display_path: str,
    file_hint: str,
    duration: float,
) -> bool:
    hint_parts = [file_hint]
    for raw in (display_path, str(source_path) if source_path is not None else ""):
        if not raw:
            continue
        candidate_path = Path(raw)
        hint_parts.append(candidate_path.name)
        hint_parts.append(candidate_path.parent.name)
    hint = " ".join(hint_parts).casefold().replace("-", "_")
    if any(
        token in hint
        for token in (
            "full_broll",
            "100_broll",
            "full_cover",
            "long_dark",
            "dark_channel",
            "narrator_overlay",
        )
    ):
        return True
    if source_path is not None:
        bases: list[Path] = []
        for parent in (
            source_path.parent,
            source_path.parent.parent,
            source_path.parent.parent.parent,
        ):
            if parent not in bases:
                bases.append(parent)
        for base in bases:
            for candidate in (
                base / "job_state.json",
                base / "recipe.json",
                base / "recipe.md",
                base / "channel_profile.json",
                base / "edit_plan.json",
                base / "_dados" / "state" / "job_state.json",
                base / "_dados" / "manifests" / "broll.json",
                base / "manifests" / "broll.json",
            ):
                if candidate.suffix.lower() == ".md":
                    try:
                        if (
                            candidate.is_file()
                            and candidate.stat().st_size <= 500_000
                        ):
                            text = candidate.read_text(encoding="utf-8-sig")
                            if re.search(
                                r'"?(?:broll_)?coverage_mode"?\s*[:=]\s*'
                                r'"?(?:full|full_cover|full_coverage|100_broll)"?',
                                text,
                                re.IGNORECASE,
                            ) or re.search(
                                r'"allow_v2_at_zero"\s*:\s*true',
                                text,
                                re.IGNORECASE,
                            ):
                                return True
                    except (OSError, UnicodeError):
                        pass
                elif _xml_audit_json_declares_full_broll(candidate):
                    return True
            for pattern_dir in (base, base / "_dados" / "state"):
                if not pattern_dir.is_dir():
                    continue
                for candidate in sorted(
                    pattern_dir.glob("*job_state*.json")
                )[:4]:
                    if _xml_audit_json_declares_full_broll(candidate):
                        return True
    if duration <= 0.0:
        return False
    intervals: list[tuple[float, float]] = []
    for track in tracks:
        if not _xml_is_v2_broll_track(dict(track)):
            continue
        for entry in track.get("entries") or []:
            start = float(entry.get("timeline_start") or 0.0)
            end = float(entry.get("timeline_end") or 0.0)
            if end > start:
                intervals.append((max(0.0, start), min(duration, end)))
    if not intervals:
        return False
    intervals.sort()
    merged: list[tuple[float, float]] = []
    for start, end in intervals:
        if merged and start <= merged[-1][1] + 1e-6:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    covered = sum(max(0.0, end - start) for start, end in merged)
    return covered >= duration * 0.99 - 1e-6 and (
        merged[0][0] <= 1.0 + 1e-6
        and merged[-1][1] >= duration - 1.0 - 1e-6
    )


def _audit_kdenlive_document(
    root: ET.Element,
    *,
    display_path: str,
    file_hint: str,
    source_path: Path | None = None,
) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    model = _xml_document_model(root)
    tracks = list(model["tracks"])
    v1 = _xml_v1_track(tracks)
    sequence = model.get("sequence")
    sequence_id = (
        str(sequence.get("id") or "sequence")
        if isinstance(sequence, ET.Element)
        else "sequence"
    )
    profile_height = float(model.get("height") or 1080)
    profile_width = float(model.get("width") or 1920)
    fps = float(model.get("fps") or 30.0)
    duration = _xml_duration_seconds(model)

    orientation_reasons: list[str] = []
    lowered_hint = f"{display_path} {file_hint}".casefold()
    if "16x9" in lowered_hint and profile_width < profile_height:
        orientation_reasons.append(
            f"nome indica 16x9 mas profile é {int(profile_width)}x{int(profile_height)}"
        )
    if "9x16" in lowered_hint and profile_width > profile_height:
        orientation_reasons.append(
            f"nome indica 9x16 mas profile é {int(profile_width)}x{int(profile_height)}"
        )
    expected_aspect = (
        "landscape_16_9"
        if profile_width > profile_height
        else "portrait_9_16"
        if profile_height > profile_width
        else "square_1_1"
    )
    safe_guides = _xml_safe_area_guide_comments(root, sequence)
    safe_references: list[str] = []
    if profile_width > 0 and profile_height > 0:
        try:
            from .contracts import safe_area_for

            safe_spec = safe_area_for(expected_aspect)  # type: ignore[arg-type]
        except Exception:  # noqa: BLE001 - invalid profile aspect
            safe_spec = None
        if safe_spec is not None:
            expected_margins = (
                int(safe_spec.top_px),
                int(safe_spec.bottom_px),
                int(safe_spec.left_px),
                int(safe_spec.right_px),
            )
            for comment in safe_guides:
                match = re.search(
                    r"safe_area\s+(\S+)(?:\s+(\d+)\s*/\s*(\d+)\s*/\s*(\d+)\s*/\s*(\d+))?",
                    comment,
                )
                if match is None:
                    continue
                guide_aspect = match.group(1)
                guide_ref = (
                    f"{display_path}:tractor={sequence_id}:guide={comment}"
                )
                if guide_aspect != expected_aspect:
                    orientation_reasons.append(
                        f"safe_area {guide_aspect} diverge do profile "
                        f"{int(profile_width)}x{int(profile_height)} ({expected_aspect})"
                    )
                    safe_references.append(guide_ref)
                if match.group(2) is not None:
                    actual_margins = tuple(
                        int(match.group(index))
                        for index in range(2, 6)
                    )
                    if actual_margins != expected_margins:
                        orientation_reasons.append(
                            f"safe_area {actual_margins} diverge de "
                            f"{expected_margins} para {expected_aspect}"
                        )
                        safe_references.append(guide_ref)
    if orientation_reasons:
        findings.append(
            _kdenlive_finding(
                code="orientation_mismatch",
                mcp="vf-core",
                detail=(
                    f"{display_path}: orientação/safe_area incompatível "
                    f"({'; '.join(orientation_reasons)})"
                ),
                references=[
                    (
                        f"{display_path}:profile="
                        f"{int(profile_width)}x{int(profile_height)}"
                    ),
                    f"{display_path}:file_hint={file_hint}",
                    *safe_references,
                ],
                recommendation=(
                    "Regenerar o .kdenlive com o profile/aspect_preset "
                    "coerente com o nome e com a guia safe_area do canvas."
                ),
                priority="P0",
                severity="error",
                tractor=sequence_id,
            )
        )

    for track in tracks:
        if track.get("kind") != "video":
            continue
        track_name = str(track.get("name") or "")
        track_id = str(track.get("id") or "")
        resources = [
            str(entry.get("resource") or entry.get("clipname") or "")
            for entry in track.get("entries") or []
            if str(entry.get("resource") or entry.get("clipname") or "")
        ]
        looks_broll = False
        looks_motion = False
        looks_pip = False
        for resource in resources:
            lowered = str(resource).split("?", 1)[0].casefold()
            if "facepip" in lowered or "face_pip" in lowered:
                # facepip resources live under assets/broll in some
                # projects but are semantically V4 PiP, never B-roll.
                looks_pip = True
                continue
            if any(token in lowered for token in ("broll", "b_roll", "b-roll")):
                looks_broll = True
            if (
                any(token in lowered for token in ("motion", "mograph"))
                or lowered.endswith(".webm")
            ):
                looks_motion = True
            if any(token in lowered for token in ("pip", "narrator_pip")):
                looks_pip = True
        lowered_name = track_name.casefold()
        name_says_motion = (
            "motion" in lowered_name or "mograph" in lowered_name
        )
        name_says_pip = "pip" in lowered_name
        name_says_broll = any(
            token in lowered_name for token in ("b-roll", "broll", "b_roll")
        )
        reasons: list[str] = []
        generic_match = re.fullmatch(r"v(\d+)", lowered_name.strip())
        if generic_match and int(generic_match.group(1)) > 4:
            reasons.append(f"nome genérico de trilha '{track_name}'")
        if name_says_motion and looks_broll and not looks_motion:
            reasons.append(
                f"trilha '{track_name}' contém B-roll em vez de Motion"
            )
        if name_says_motion and looks_pip and not looks_motion:
            reasons.append(
                f"trilha '{track_name}' contém PiP em vez de Motion"
            )
        if name_says_pip and looks_motion and not looks_pip:
            reasons.append(
                f"trilha '{track_name}' contém Motion em vez de PiP"
            )
        if name_says_broll and looks_motion and not looks_broll:
            reasons.append(
                f"trilha '{track_name}' contém Motion em vez de B-Roll"
            )
        if not reasons:
            continue
        sample_resources = ", ".join(resources[:3]) or "sem recursos"
        findings.append(
            _kdenlive_finding(
                code="track_name_mismatch",
                mcp="vf-orchestrator",
                detail=(
                    f"{display_path}: trilha {track_id} '{track_name}' "
                    f"incompatível com a playlist ({'; '.join(reasons)}; "
                    f"recursos: {sample_resources})"
                ),
                references=[
                    f"{display_path}:tractor={track_id}:track_name={track_name}",
                    f"{display_path}:tractor={track_id}:resources={sample_resources}",
                ],
                recommendation=(
                    "Renomear a trilha conforme a banda semântica "
                    "(V2 B-Roll, V3 Motion, V4 PiP) e mover os clipes "
                    "para a trilha correta."
                ),
                tractor=track_id,
            )
        )

    main_bin = model.get("main_bin")
    producers = model.get("producers") or {}
    if isinstance(main_bin, ET.Element):
        hash_groups: dict[str, list[tuple[str, str, str]]] = {}
        for entry in main_bin.findall("entry"):
            producer_id = str(entry.get("producer") or "")
            producer_element = producers.get(producer_id)
            if producer_element is None or producer_element.tag not in {
                "chain",
                "producer",
            }:
                continue
            if (
                producer_id.casefold() == "black_track"
                or _xml_prop_text(
                    producer_element,
                    "kdenlive:producer_type",
                )
                == "17"
                or _xml_prop_text(producer_element, "mlt_service") == "color"
            ):
                continue
            file_hash = _xml_prop_text(
                producer_element,
                "kdenlive:file_hash",
            ) or _xml_prop_text(producer_element, "file_hash")
            if not file_hash:
                continue
            resource = _xml_prop_text(producer_element, "resource")
            hash_groups.setdefault(file_hash, []).append(
                (producer_id, resource, producer_element.tag)
            )
        for file_hash, items in sorted(hash_groups.items()):
            distinct_ids = sorted({item[0] for item in items})
            if len(distinct_ids) <= 1:
                continue
            resources = sorted(
                {
                    Path(str(resource)).name or str(resource)
                    for _pid, resource, _tag in items
                    if str(resource).strip()
                }
            )
            resources_text = ", ".join(resources) or "sem recurso"
            media_lower = " ".join(resources).casefold()
            tags_by_id = {
                producer_id: tag
                for producer_id, _resource, tag in items
            }
            is_audio = any(
                media_lower.endswith(ext)
                for ext in (
                    ".wav",
                    ".mp3",
                    ".ogg",
                    ".flac",
                    ".m4a",
                    ".opus",
                )
            )
            is_image = any(
                media_lower.endswith(ext)
                for ext in (
                    ".png",
                    ".jpg",
                    ".jpeg",
                    ".webp",
                    ".bmp",
                    ".gif",
                )
            ) or any(
                tags_by_id.get(producer_id) == "producer"
                and _xml_prop_text(
                    producers.get(producer_id),
                    "mlt_service",
                )
                == "qimage"
                for producer_id in distinct_ids
            )
            mcp = (
                "vf-audio"
                if is_audio
                else "vf-broll"
                if is_image
                else "vf-orchestrator"
            )
            findings.append(
                _kdenlive_finding(
                    code="duplicate_bin_file_hash",
                    mcp=mcp,
                    detail=(
                        f"{display_path}: main_bin contém {len(distinct_ids)} "
                        f"itens (<chain>/<producer>) com o mesmo "
                        f"file_hash={file_hash} "
                        f"(itens: {', '.join(distinct_ids)}; "
                        f"recursos: {resources_text})"
                    ),
                    references=[
                        (
                            f"{display_path}:main_bin:file_hash={file_hash}:"
                            f"items={','.join(distinct_ids)}"
                        ),
                        *[
                            f"{display_path}:{tags_by_id.get(producer_id, 'chain')}="
                            f"{producer_id}"
                            for producer_id in distinct_ids
                        ],
                    ],
                    recommendation=(
                        "Reutilizar um único arquivo preparado no Project "
                        "Bin por origem (deduplicar AssetEntry/chain/qimage) "
                        "em vez de criar cópias com o mesmo hash."
                    ),
                    tractor="main_bin",
                )
            )

    if duration >= _XML_LONG_VIDEO_SEC:
        intervals: list[tuple[float, float]] = []
        for track in tracks:
            if track.get("kind") != "video":
                continue
            is_v1 = v1 is not None and track.get("id") == v1.get("id")
            for entry in track.get("entries") or []:
                if is_v1 and not entry.get("has_qtblend"):
                    continue
                intervals.append(
                    (
                        float(entry["timeline_start"]),
                        float(entry["timeline_end"]),
                    )
                )
        gap, gap_start, gap_end = _xml_visual_gaps(intervals, duration)
        if gap > _XML_VISUAL_DROUGHT_SEC:
            findings.append(
                _kdenlive_finding(
                    code="long_visual_drought",
                    mcp="vf-mograph",
                    detail=(
                        f"{display_path}: lacuna de {gap:.2f}s sem estímulo "
                        f"visual (B-roll/MoGraph/camera_fx) entre "
                        f"{gap_start:.2f}s e {gap_end:.2f}s em vídeo de "
                        f"{duration:.2f}s"
                    ),
                    references=[
                        (
                            f"{display_path}:tractor={sequence_id}:"
                            f"gap={gap_start:.3f}-{gap_end:.3f}s"
                        ),
                    ],
                    recommendation=(
                        "Preencher a lacuna com B-roll, MoGraph ou "
                        "camera_fx mantendo cadência contínua <= 12 s."
                    ),
                    tractor=sequence_id,
                )
            )

    seen_exceeds: set[tuple[str, str, str]] = set()
    for entry_element in root.iter("entry"):
        producer_id = str(entry_element.get("producer") or "")
        producer_element = producers.get(producer_id)
        if producer_element is None:
            continue
        entry_out_raw = str(entry_element.get("out") or "").strip()
        producer_out_raw = str(producer_element.get("out") or "").strip()
        if not entry_out_raw or not producer_out_raw:
            continue
        entry_out = _xml_time_seconds(entry_out_raw, fps)
        producer_out = _xml_time_seconds(producer_out_raw, fps)
        if entry_out is None or producer_out is None:
            continue
        if entry_out <= producer_out + 1e-6:
            continue
        key = (producer_id, entry_out_raw, producer_out_raw)
        if key in seen_exceeds:
            continue
        seen_exceeds.add(key)
        findings.append(
            _kdenlive_finding(
                code="entry_exceeds_producer_out",
                mcp="vf-core",
                detail=(
                    f"{display_path}: entry producer={producer_id} "
                    f"out={entry_out_raw} excede producer "
                    f"out={producer_out_raw} "
                    f"({entry_out:.3f}s > {producer_out:.3f}s)"
                ),
                references=[
                    (
                        f"{display_path}:producer={producer_id}:"
                        f"entry_out={entry_out_raw}:"
                        f"producer_out={producer_out_raw}"
                    )
                ],
                recommendation=(
                    "Recalcular o out/length do producer para cobrir o "
                    "maior placement do mesmo resource (mínimo 300 frames "
                    "em qimage)."
                ),
                priority="P0",
                severity="error",
                tractor=producer_id,
            )
        )

    if v1 is not None:
        v1_id = str(v1.get("id") or "")
        v1_name = str(v1.get("name") or "")
        v1_entries = list(v1.get("entries") or [])
        for index in range(1, len(v1_entries) - 1):
            previous = v1_entries[index - 1]
            current = v1_entries[index]
            following = v1_entries[index + 1]
            if current.get("has_qtblend"):
                continue
            if not (
                previous.get("has_qtblend")
                and following.get("has_qtblend")
            ):
                continue
            span = max(
                0.0,
                float(following["timeline_start"])
                - float(previous["timeline_end"]),
            )
            current_duration = float(current.get("duration") or 0.0)
            if current_duration >= _XML_CAMERA_FLASH_SEC and span >= _XML_CAMERA_FLASH_SEC:
                continue
            findings.append(
                _kdenlive_finding(
                    code="camera_fx_flash_gap",
                    mcp="vf-mograph",
                    detail=(
                        f"{display_path}: clipe V1[{index}] sem qtblend "
                        f"({current_duration:.3f}s) ladeado por clipes com "
                        f"qtblend em intervalo {span:.3f}s "
                        f"(< {_XML_CAMERA_FLASH_SEC:.1f}s)"
                    ),
                    references=[
                        (
                            f"{display_path}:tractor={v1_id}:clip={index}:"
                            f"time={float(current['timeline_start']):.3f}-"
                            f"{float(current['timeline_end']):.3f}s"
                        ),
                    ],
                    recommendation=(
                        "Estender ou remover o micro-clipe sem qtblend para "
                        "eliminar o flash de camera_fx (< 2 s)."
                    ),
                    tractor=v1_id,
                )
            )
            if current_duration < 0.50 - 1e-9:
                findings.append(
                    _kdenlive_finding(
                        code="camera_fx_micro_gap",
                        mcp="vf-mograph",
                        detail=(
                            f"{display_path}: micro-clipe V1[{index}] sem "
                            f"qtblend com {current_duration:.3f}s entre "
                            f"clipes com camera_fx em "
                            f"{float(current['timeline_start']):.3f}-"
                            f"{float(current['timeline_end']):.3f}s"
                        ),
                        references=[
                            (
                                f"{display_path}:tractor={v1_id}:clip={index}:"
                                f"duration={current_duration:.3f}s:"
                                f"time={float(current['timeline_start']):.3f}-"
                                f"{float(current['timeline_end']):.3f}s"
                            ),
                        ],
                        recommendation=(
                            "Remover ou estender o micro-clipe V1 sem FX "
                            "para >= 0.50 s, evitando micro-gap de camera_fx."
                        ),
                        priority="P1",
                        tractor=v1_id,
                    )
                )

        lowered_hint = f"{display_path} {file_hint}".casefold()
        name_implies_split = any(
            token in lowered_hint
            for token in (
                "short_03",
                "split_screen",
                "screen_speaker_split",
                "split-screen",
            )
        )
        has_half_rect = False
        for entry in v1_entries:
            rect = entry.get("rect")
            if not rect:
                continue
            _x, _y, _width, rect_height = rect
            if (
                profile_height > 0
                and 0.2 * profile_height
                <= rect_height
                <= 0.75 * profile_height
            ):
                has_half_rect = True
                break
        has_any_crop = any(
            bool(entry.get("has_crop")) for entry in v1_entries
        )
        full_frame_video = any(
            bool(entry.get("rect"))
            and profile_height > 0
            and profile_width > 0
            and float(entry["rect"][3]) >= 0.95 * profile_height
            and float(entry["rect"][2]) >= 0.95 * profile_width
            for track in tracks
            if track.get("kind") == "video"
            for entry in track.get("entries") or []
        )
        if (
            (name_implies_split or has_half_rect)
            and not has_any_crop
            and not (full_frame_video and not has_half_rect)
        ):
            findings.append(
                _kdenlive_finding(
                    code="split_screen_missing_crop",
                    mcp="vf-shorts",
                    detail=(
                        f"{display_path}: split-screen/short_03 sem filtro "
                        f"avfilter.crop na metade superior da trilha V1 "
                        f"({v1_id} '{v1_name}')"
                    ),
                    references=[
                        (
                            f"{display_path}:tractor={v1_id}:"
                            f"track_name={v1_name}:missing=avfilter.crop"
                        ),
                    ],
                    recommendation=(
                        "Aplicar avfilter.crop 1080:960 (1215x1080 na fonte "
                        "1920x1080) na V1 superior com qtblend 0 0 1080 960."
                    ),
                    tractor=v1_id,
                )
            )


    if profile_width > profile_height and duration >= 120.0:
        for track in tracks:
            if track.get("kind") != "video":
                continue
            track_name = str(track.get("name") or "")
            folded_name = track_name.casefold()
            if not (
                re.match(r"^v2(?:\b|\s|$)", folded_name)
                or any(
                    token in folded_name
                    for token in ("b-roll", "broll", "b_roll")
                )
            ):
                continue
            full_broll_mode = _kdenlive_audit_is_full_broll(
                model=model,
                tracks=tracks,
                source_path=source_path,
                display_path=display_path,
                file_hint=file_hint,
                duration=duration,
            )
            occurrences: dict[str, list[tuple[float, float, str]]] = {}
            sequence: list[tuple[float, str]] = []
            for entry in track.get("entries") or []:
                producer_id = str(entry.get("producer_id") or "")
                producer_element = producers.get(producer_id)
                file_hash = _xml_prop_text(
                    producer_element,
                    "kdenlive:file_hash",
                ) or _xml_prop_text(producer_element, "file_hash")
                resource = str(
                    entry.get("resource") or entry.get("clipname") or ""
                )
                key = file_hash or resource or producer_id
                if not key:
                    continue
                start_sec = float(entry.get("timeline_start") or 0.0)
                occurrences.setdefault(key, []).append(
                    (
                        start_sec,
                        float(entry.get("timeline_end") or 0.0),
                        resource or producer_id,
                    )
                )
                sequence.append((start_sec, key))
            sequence.sort(key=lambda item: item[0])
            consecutive_keys = {
                sequence[index][1]
                for index in range(1, len(sequence))
                if sequence[index][1] == sequence[index - 1][1]
            }
            total_v2_clips = len(sequence)
            unique_v2_resources = len(occurrences)
            full_balance_threshold = max(
                2,
                (
                    math.ceil(total_v2_clips / unique_v2_resources)
                    if unique_v2_resources > 0
                    else 2
                )
                + 1,
            )
            for key, uses in sorted(occurrences.items()):
                if full_broll_mode:
                    if (
                        len(uses) <= full_balance_threshold
                        and key not in consecutive_keys
                    ):
                        continue
                elif len(uses) < 2:
                    continue
                resource_name = (
                    Path(uses[0][2]).name or uses[0][2] or key
                )
                times = ", ".join(
                    f"{start:.2f}-{end:.2f}s" for start, end, _res in uses
                )
                track_id = str(track.get("id") or "")
                findings.append(
                    _kdenlive_finding(
                        code="v2_broll_repeated_resource",
                        mcp="vf-broll",
                        detail=(
                            f"{display_path}: mídia '{resource_name}' usada "
                            f"{len(uses)} vezes em {track_id} '{track_name}' "
                            f"em vídeo longo ({duration:.1f}s; {times})"
                        ),
                        references=[
                            (
                                f"{display_path}:tractor={track_id}:"
                                f"track_name={track_name}:"
                                f"resource={resource_name}:uses={len(uses)}"
                            ),
                            (
                                f"{display_path}:tractor={track_id}:"
                                f"times={times}"
                            ),
                        ],
                        recommendation=(
                            "Usar mídia única por slot de B-roll em vídeos "
                            "longos (pool único sem repetição)."
                        ),
                        priority="P1",
                        tractor=track_id,
                    )
                )

    if v1 is not None:
        v1_id = str(v1.get("id") or "")
        v1_name = str(v1.get("name") or "")
        playlists = model.get("playlists") or {}
        if isinstance(playlists, Mapping):
            identity_filters = _xml_v1_identity_qtblend_filters(
                v1,
                playlists,
                width=profile_width,
                height=profile_height,
            )
            for entry_index, entry, filter_element in identity_filters:
                filter_id = str(filter_element.get("id") or "qtblend")
                producer_id = str(entry.get("producer") or "")
                rect_text = _xml_prop_text(filter_element, "rect")
                findings.append(
                    _kdenlive_finding(
                        code="camera_fx_noop_filter",
                        mcp="vf-mograph",
                        detail=(
                            f"{display_path}: filtro qtblend identidade "
                            f"(no-op, 0 0 {int(profile_width)} "
                            f"{int(profile_height)}, rotation=0) em V1 "
                            f"({v1_id} '{v1_name}', entry {entry_index}, "
                            f"producer {producer_id}, filter {filter_id})"
                        ),
                        references=[
                            (
                                f"{display_path}:tractor={v1_id}:"
                                f"entry={producer_id}:filter={filter_id}:"
                                f"rect={rect_text}"
                            ),
                        ],
                        recommendation=(
                            "Remover filtros qtblend cujos keyframes sejam "
                            "todos identidade e corrigir as curvas de "
                            "camera_fx para não deixar rampa morta."
                        ),
                        priority="P1",
                        tractor=v1_id,
                    )
                )
    if duration >= 180.0:
        for track in tracks:
            if track.get("kind") != "video":
                continue
            track_name = str(track.get("name") or "")
            folded_name = track_name.casefold()
            if not (
                re.match(r"^v3(?:b)?(?:\b|\s|$)", folded_name)
                or "motion" in folded_name
                or "mograph" in folded_name
            ):
                continue
            entries = list(track.get("entries") or [])
            if len(entries) < 4:
                continue
            before_count = sum(
                1
                for entry in entries
                if float(entry.get("timeline_start") or 0.0)
                < duration * 0.30 - 1e-9
            )
            last_count = sum(
                1
                for entry in entries
                if float(entry.get("timeline_start") or 0.0)
                >= duration * 0.60 - 1e-9
            )
            clustered = (
                before_count >= 0.75 * len(entries) - 1e-9
                or last_count == 0
            )
            if not clustered:
                continue
            track_id = str(track.get("id") or "")
            findings.append(
                _kdenlive_finding(
                    code="mograph_timeline_clustered",
                    mcp="vf-mograph",
                    detail=(
                        f"{display_path}: {len(entries)} MoGraphs em "
                        f"{track_id} '{track_name}' concentrados no início "
                        f"({before_count} antes de 30% e {last_count} nos "
                        f"últimos 40% de {duration:.1f}s)"
                    ),
                    references=[
                        (
                            f"{display_path}:tractor={track_id}:"
                            f"track_name={track_name}:"
                            f"mographs={len(entries)}:"
                            f"before_30pct={before_count}:"
                            f"last_40pct={last_count}"
                        ),
                    ],
                    recommendation=(
                        "Distribuir os MoGraphs uniformemente em buckets ao "
                        "longo de 100% da timeline, cobrindo os 4 quartis."
                    ),
                    priority="P1",
                    tractor=track_id,
                )
            )

    guide_property_owner = sequence
    guide_text = ""
    if isinstance(guide_property_owner, ET.Element):
        guide_text = _xml_prop_text(
            guide_property_owner,
            "kdenlive:sequenceproperties.guides",
        )
    if not guide_text:
        for element in root.iter():
            candidate = _xml_prop_text(
                element,
                "kdenlive:sequenceproperties.guides",
            )
            if candidate:
                guide_text = candidate
                guide_property_owner = element
                break
    if guide_text:
        try:
            guides = json.loads(guide_text)
        except (ValueError, TypeError):
            guides = []
        if isinstance(guides, list):
            for index, raw_guide in enumerate(guides):
                if not isinstance(raw_guide, Mapping):
                    continue
                comment = str(raw_guide.get("comment") or "").strip()
                if not comment or not _XML_CHAPTER_STAMP_RE.match(comment):
                    continue
                title = _XML_CHAPTER_STAMP_RE.sub("", comment).strip()
                if not title:
                    continue
                if title.casefold() in {"início", "inicio"}:
                    continue
                words = _XML_WORD_RE.findall(title)
                truncated = (
                    len(words) < 3
                    or title.endswith("...")
                    or title.endswith("…")
                )
                if not truncated:
                    continue
                owner_id = (
                    str(guide_property_owner.get("id") or sequence_id)
                    if isinstance(guide_property_owner, ET.Element)
                    else sequence_id
                )
                findings.append(
                    _kdenlive_finding(
                        code="truncated_chapter_guide",
                        mcp="vf-orchestrator",
                        detail=(
                            f"{display_path}: guia de capítulo truncado "
                            f"'{comment}' ({len(words)} palavra(s))"
                        ),
                        references=[
                            (
                                f"{display_path}:tractor={owner_id}:"
                                f"guide[{index}]={comment}"
                            ),
                        ],
                        recommendation=(
                            "Regenerar o capítulo com ao menos 3 palavras "
                            "e sem reticências no final (ex.: usar sentença "
                            "completa ou fallback 'Parte N')."
                        ),
                        tractor=owner_id,
                        guide=comment,
                    )
                )
    playlists = model.get("playlists") or {}
    if not isinstance(playlists, Mapping):
        playlists = {}
    guides = _xml_guides(root, sequence)

    # (1) V4 PiP: fade_from_black/fade_to_black before avfilter.drawbox.
    for track in tracks:
        if not _xml_is_v4_pip_track(track):
            continue
        track_id = str(track.get("id") or "")
        track_name = str(track.get("name") or "")
        for raw in _xml_track_raw_entries(track, playlists, fps):
            filters = raw["element"].findall("filter")
            fade_index: int | None = None
            drawbox_index: int | None = None
            fade_id = ""
            drawbox_id = ""
            for index, filter_element in enumerate(filters):
                identity = _xml_filter_identity(filter_element)
                if (
                    identity in {"fade_from_black", "fade_to_black"}
                    and fade_index is None
                ):
                    fade_index = index
                    fade_id = str(filter_element.get("id") or identity)
                if (
                    identity == "avfilter.drawbox"
                    and drawbox_index is None
                ):
                    drawbox_index = index
                    drawbox_id = str(
                        filter_element.get("id") or identity
                    )
            if (
                fade_index is not None
                and drawbox_index is not None
                and fade_index < drawbox_index
            ):
                findings.append(
                    _kdenlive_finding(
                        code="pip_fade_before_drawbox",
                        mcp="vf-core",
                        detail=(
                            f"{display_path}: V4 PiP ({track_id} "
                            f"'{track_name}') aplica fade "
                            f"({fade_id}) antes de avfilter.drawbox "
                            f"({drawbox_id})"
                        ),
                        references=[
                            (
                                f"{display_path}:tractor={track_id}:"
                                f"filter={fade_id}:before={drawbox_id}"
                            ),
                        ],
                        recommendation=(
                            "Reordenar os filtros do V4 PiP para "
                            "avfilter.crop -> avfilter.drawbox -> "
                            "fade_from_black/fade_to_black -> qtblend."
                        ),
                        priority="P0",
                        severity="error",
                        tractor=track_id,
                    )
                )

    # (2) Video chains in main_bin with suspiciously low bitrate.
    if isinstance(main_bin, ET.Element):
        motion_resources = _xml_motion_resources(tracks)
        for entry in main_bin.findall("entry"):
            producer_id = str(entry.get("producer") or "")
            producer_element = producers.get(producer_id)
            if (
                producer_element is None
                or producer_element.tag != "chain"
            ):
                continue
            clip_type = _xml_prop_text(
                producer_element,
                "kdenlive:clip_type",
            )
            if clip_type not in {"", "0"}:
                continue
            video_index = _xml_prop_text(
                producer_element,
                "video_index",
            )
            if not video_index or video_index == "-1":
                continue
            duration_sec = _xml_time_seconds(
                _xml_prop_text(
                    producer_element,
                    "kdenlive:duration",
                ),
                fps,
            )
            if duration_sec is None or duration_sec <= 0.0:
                out_sec = _xml_time_seconds(
                    producer_element.get("out"),
                    fps,
                )
                if out_sec is not None:
                    duration_sec = out_sec + 1.0 / max(1.0, fps)
            if (
                duration_sec is None
                or duration_sec
                < _XML_LOW_BITRATE_MIN_DURATION_SEC - 1e-9
            ):
                continue
            size_raw = _xml_prop_text(
                producer_element,
                "kdenlive:file_size",
            )
            if not size_raw:
                continue
            try:
                size_bytes = float(size_raw)
            except ValueError:
                continue
            if size_bytes < 0.0:
                continue
            bytes_per_sec = size_bytes / duration_sec
            resource = _xml_prop_text(producer_element, "resource")
            folder_id = _xml_prop_text(
                producer_element,
                "kdenlive:folderid",
            )
            owner_mcp, is_motion_overlay = _xml_video_asset_classification(
                resource=resource,
                folder_id=folder_id,
                motion_resources=motion_resources,
            )
            minimum_bytes_per_sec = (
                _XML_MOTION_OVERLAY_MIN_BYTES_PER_SEC
                if is_motion_overlay
                else _XML_LOW_BITRATE_MIN_BYTES_PER_SEC
            )
            if bytes_per_sec >= minimum_bytes_per_sec - 1e-9:
                continue
            asset_label = (
                "overlay alpha VP9 Motion"
                if is_motion_overlay
                else "chain de vídeo"
            )
            findings.append(
                _kdenlive_finding(
                    code="suspicious_low_bitrate_asset",
                    mcp=owner_mcp,
                    detail=(
                        f"{display_path}: {asset_label} {producer_id} "
                        f"({Path(resource).name or resource}) com "
                        f"{size_bytes:.0f} bytes em {duration_sec:.2f}s "
                        f"({bytes_per_sec:.0f} B/s < "
                        f"{int(minimum_bytes_per_sec)} B/s)"
                    ),
                    references=[
                        (
                            f"{display_path}:main_bin:chain={producer_id}:"
                            f"file_size={int(size_bytes)}:"
                            f"duration={duration_sec:.3f}s:"
                            f"bytes_per_sec={bytes_per_sec:.0f}:"
                            f"threshold={int(minimum_bytes_per_sec)}"
                        ),
                    ],
                    recommendation=(
                        (
                            "Re-renderizar o overlay MoGraph com VP9 alpha "
                            "válido e qualidade estável (-crf 24 -b:v 0) "
                            "antes de entrar na timeline."
                        )
                        if is_motion_overlay
                        else (
                            "Re-preparar o clipe com seek preciso e validar "
                            "duração/bitrate/frame antes de entrar na "
                            "timeline."
                        )
                    ),
                    priority="P0",
                    severity="error",
                    tractor=producer_id,
                )
            )

    # (3) V2 B-Roll identity qtblend no-op filters.
    for track in tracks:
        if not _xml_is_v2_broll_track(track):
            continue
        track_id = str(track.get("id") or "")
        track_name = str(track.get("name") or "")
        for raw in _xml_track_raw_entries(track, playlists, fps):
            for filter_element in raw["element"].findall("filter"):
                if not _xml_qtblend_filter_is_identity(
                    filter_element,
                    width=profile_width,
                    height=profile_height,
                ):
                    continue
                filter_id = str(
                    filter_element.get("id") or "qtblend"
                )
                rect_text = _xml_prop_text(filter_element, "rect")
                findings.append(
                    _kdenlive_finding(
                        code="v2_broll_noop_qtblend",
                        mcp="vf-broll",
                        detail=(
                            f"{display_path}: qtblend identidade "
                            f"(no-op) em V2 B-Roll ({track_id} "
                            f"'{track_name}', filter {filter_id})"
                        ),
                        references=[
                            (
                                f"{display_path}:tractor={track_id}:"
                                f"filter={filter_id}:rect={rect_text}"
                            ),
                        ],
                        recommendation=(
                            "Remover filtros qtblend identidade da V2 "
                            "B-Roll para evitar no-op na timeline."
                        ),
                        priority="P1",
                        tractor=track_id,
                    )
                )

    # (4)/(5) V2 B-Roll rhythm: micro flash gaps and deserts/late start.
    for track in tracks:
        if not _xml_is_v2_broll_track(track):
            continue
        entries = list(track.get("entries") or [])
        if not entries:
            continue
        track_id = str(track.get("id") or "")
        track_name = str(track.get("name") or "")
        if duration >= _XML_V2_LONG_VIDEO_SEC - 1e-9:
            for previous, current in zip(
                entries,
                entries[1:],
                strict=False,
            ):
                gap = (
                    float(current["timeline_start"])
                    - float(previous["timeline_end"])
                )
                if (
                    _XML_V2_MICRO_FLASH_MIN_SEC - 1e-9
                    <= gap
                    <= _XML_V2_MICRO_FLASH_MAX_SEC + 1e-9
                ):
                    findings.append(
                        _kdenlive_finding(
                            code="v2_broll_micro_flash_gap",
                            mcp="vf-broll",
                            detail=(
                                f"{display_path}: V2 B-Roll ({track_id} "
                                f"'{track_name}') tem blank de "
                                f"{gap:.3f}s entre clipes em vídeo longo "
                                f"({duration:.1f}s)"
                            ),
                            references=[
                                (
                                    f"{display_path}:tractor={track_id}:"
                                    f"gap={float(previous['timeline_end']):.3f}-"
                                    f"{float(current['timeline_start']):.3f}s:"
                                    f"duration={gap:.3f}s"
                                ),
                            ],
                            recommendation=(
                                "Manter gaps entre B-rolls >= 3.0 s ou "
                                "preencher continuamente sem flash < 1.5 s."
                            ),
                            priority="P1",
                            tractor=track_id,
                        )
                    )
        if duration >= _XML_V2_DESERT_VIDEO_SEC - 1e-9:
            first_start = float(entries[0]["timeline_start"])
            if first_start > _XML_V2_LATE_START_SEC + 1e-9:
                findings.append(
                    _kdenlive_finding(
                        code="v2_broll_desert_or_late_start",
                        mcp="vf-broll",
                        detail=(
                            f"{display_path}: V2 B-Roll ({track_id} "
                            f"'{track_name}') inicia tarde em "
                            f"{first_start:.2f}s (> "
                            f"{_XML_V2_LATE_START_SEC:.1f}s) em vídeo "
                            f"de {duration:.1f}s"
                        ),
                        references=[
                            (
                                f"{display_path}:tractor={track_id}:"
                                f"first_start={first_start:.3f}s"
                            ),
                        ],
                        recommendation=(
                            "Antecipar o 1º B-roll para <= 25 s e "
                            "distribuir slots em grade estratificada."
                        ),
                        priority="P1",
                        tractor=track_id,
                    )
                )
            for previous, current in zip(
                entries,
                entries[1:],
                strict=False,
            ):
                gap = (
                    float(current["timeline_start"])
                    - float(previous["timeline_end"])
                )
                if gap > _XML_V2_INTERNAL_BLANK_SEC + 1e-9:
                    findings.append(
                        _kdenlive_finding(
                            code="v2_broll_desert_or_late_start",
                            mcp="vf-broll",
                            detail=(
                                f"{display_path}: V2 B-Roll ({track_id} "
                                f"'{track_name}') tem deserto interno de "
                                f"{gap:.2f}s (> "
                                f"{_XML_V2_INTERNAL_BLANK_SEC:.1f}s) em "
                                f"vídeo de {duration:.1f}s"
                            ),
                            references=[
                                (
                                    f"{display_path}:tractor={track_id}:"
                                    f"gap={float(previous['timeline_end']):.3f}-"
                                    f"{float(current['timeline_start']):.3f}s:"
                                    f"duration={gap:.3f}s"
                                ),
                            ],
                            recommendation=(
                                "Distribuir B-rolls ao longo de toda a "
                                "timeline mantendo lacunas <= 35 s."
                            ),
                            priority="P1",
                            tractor=track_id,
                        )
                    )

    # (6) camera_fx collapsed styles (>= 6 labels, >= 50% same curve).
    camera_guides: list[tuple[float, str]] = []
    for guide in guides:
        comment = str(guide.get("comment") or "").strip()
        match = re.match(r"^camera_fx\s+(.+)$", comment, re.IGNORECASE)
        if match is None:
            continue
        label = match.group(1).strip().casefold()
        try:
            pos_frames = float(guide.get("pos") or 0.0)
        except (TypeError, ValueError):
            pos_frames = 0.0
        camera_guides.append((pos_frames / max(1.0, fps), label))
    camera_labels = {label for _time, label in camera_guides}
    if (
        len(camera_labels) >= _XML_CAMERA_FX_MIN_LABELS
        and v1 is not None
    ):
        v1_raw_entries = _xml_track_raw_entries(v1, playlists, fps)
        style_sequences: dict[
            str,
            tuple[tuple[float, float, float, float], ...],
        ] = {}
        for guide_time, label in sorted(camera_guides):
            if label in style_sequences or "pan" in label:
                continue
            matched: dict[str, Any] | None = None
            for raw in v1_raw_entries:
                if (
                    float(raw["timeline_start"]) - 0.05
                    <= guide_time
                    < float(raw["timeline_end"]) + 0.05
                ):
                    matched = raw
                    break
            if matched is None and v1_raw_entries:
                matched = min(
                    v1_raw_entries,
                    key=lambda item: abs(
                        float(item["timeline_start"]) - guide_time
                    ),
                )
            if matched is None:
                continue
            sequence = _xml_qtblend_rect_sequence(
                matched["element"],
                width=profile_width,
                height=profile_height,
            )
            if sequence:
                style_sequences[label] = sequence
        non_pan_labels = [
            label for label in camera_labels if "pan" not in label
        ]
        if len(non_pan_labels) >= 2 and style_sequences:
            groups: dict[
                tuple[tuple[float, float, float, float], ...],
                list[str],
            ] = {}
            for label, sequence in style_sequences.items():
                groups.setdefault(sequence, []).append(label)
            largest = max(groups.values(), key=len)
            if (
                len(largest) / len(non_pan_labels)
                >= 0.5 - 1e-9
            ):
                findings.append(
                    _kdenlive_finding(
                        code="camera_fx_collapsed_styles",
                        mcp="vf-mograph",
                        detail=(
                            f"{display_path}: {len(largest)} de "
                            f"{len(non_pan_labels)} estilos camera_fx "
                            f"não-pan compartilham a mesma sequência de "
                            f"retângulos ({', '.join(sorted(largest))})"
                        ),
                        references=[
                            (
                                f"{display_path}:camera_fx_styles="
                                f"{','.join(sorted(camera_labels))}"
                            ),
                            (
                                f"{display_path}:collapsed_styles="
                                f"{','.join(sorted(largest))}"
                            ),
                        ],
                        recommendation=(
                            "Gerar curvas distintas por estilo de "
                            "camera_fx (sem colapsar em uma única curva)."
                        ),
                        priority="P1",
                        tractor=str(v1.get("id") or "v1"),
                    )
                )

    # (7) V1 micro slivers carrying camera_fx.
    if v1 is not None:
        v1_id = str(v1.get("id") or "")
        camera_guide_times = [time for time, _label in camera_guides]
        for raw in _xml_track_raw_entries(v1, playlists, fps):
            duration_sec = float(raw["duration"])
            if duration_sec > _XML_CAMERA_FX_SLIVER_SEC + 1e-9:
                continue
            entry_element = raw["element"]
            has_camera_fx = False
            for filter_element in entry_element.findall("filter"):
                if _xml_filter_identity(filter_element) != "qtblend":
                    continue
                rect_text = _xml_prop_text(filter_element, "rect")
                segments = [
                    segment
                    for segment in re.split(r"[;\n]+", rect_text)
                    if segment.strip()
                ]
                if not _xml_qtblend_filter_is_identity(
                    filter_element,
                    width=profile_width,
                    height=profile_height,
                ):
                    has_camera_fx = True
                    break
                if len(segments) >= 2:
                    has_camera_fx = True
                    break
            if not has_camera_fx and any(
                abs(float(raw["timeline_start"]) - guide_time) <= 0.05
                for guide_time in camera_guide_times
            ):
                has_camera_fx = any(
                    _xml_filter_identity(filter_element) == "qtblend"
                    for filter_element in entry_element.findall("filter")
                )
            if not has_camera_fx:
                continue
            findings.append(
                _kdenlive_finding(
                    code="camera_fx_micro_sliver",
                    mcp="vf-mograph",
                    detail=(
                        f"{display_path}: clipe V1 ({v1_id}) com "
                        f"{duration_sec:.3f}s (< "
                        f"{_XML_CAMERA_FX_SLIVER_SEC:.2f}s) carregando "
                        f"filtro camera_fx em "
                        f"{float(raw['timeline_start']):.3f}-"
                        f"{float(raw['timeline_end']):.3f}s"
                    ),
                    references=[
                        (
                            f"{display_path}:tractor={v1_id}:"
                            f"time={float(raw['timeline_start']):.3f}-"
                            f"{float(raw['timeline_end']):.3f}s:"
                            f"duration={duration_sec:.3f}s"
                        ),
                    ],
                    recommendation=(
                        "Absorver ou estender o sliver V1 para estritamente "
                        "> 0.50 s antes de aplicar camera_fx, encerrando em "
                        "neutro no clipe adjacente."
                    ),
                    priority="P1",
                    tractor=v1_id,
                )
            )

    # (8) A3 Música internal loop micro-fades <= 50 ms.
    for track in tracks:
        if not _xml_is_a3_music_track(track):
            continue
        track_id = str(track.get("id") or "")
        track_name = str(track.get("name") or "")
        for raw in _xml_track_raw_entries(track, playlists, fps):
            for filter_element in raw["element"].findall("filter"):
                identity = _xml_filter_identity(filter_element)
                if identity not in {"fadein", "fadeout"}:
                    continue
                span = _xml_audio_fade_span_seconds(
                    filter_element,
                    fps,
                )
                if (
                    span is None
                    or span > _XML_MUSIC_MICRO_FADE_SEC + 1e-9
                ):
                    continue
                filter_id = str(
                    filter_element.get("id") or identity
                )
                findings.append(
                    _kdenlive_finding(
                        code="music_loop_micro_fade_dip",
                        mcp="vf-audio",
                        detail=(
                            f"{display_path}: A3 Música ({track_id} "
                            f"'{track_name}') contém {identity} "
                            f"({filter_id}) com {span:.3f}s <= "
                            f"{_XML_MUSIC_MICRO_FADE_SEC:.2f}s"
                        ),
                        references=[
                            (
                                f"{display_path}:tractor={track_id}:"
                                f"filter={filter_id}:span={span:.3f}s"
                            ),
                        ],
                        recommendation=(
                            "Pré-renderizar loops musicais contínuos com "
                            "crossfade real (1.5 s) e remover micro-fades "
                            "<= 0.05 s do A3 Música."
                        ),
                        priority="P1",
                        tractor=track_id,
                    )
                )

    # (9) Chapter guides ending in PT stopword or too close to the end.
    for index, guide in enumerate(guides):
        try:
            guide_type = int(guide.get("type"))
        except (TypeError, ValueError):
            continue
        if guide_type != 0:
            continue
        comment = str(guide.get("comment") or "").strip()
        match = _XML_CHAPTER_STAMP_RE.match(comment)
        if match is None:
            continue
        stamp = comment[: match.end()].strip()
        title = _XML_CHAPTER_STAMP_RE.sub("", comment).strip()
        if not title or title.casefold() in {"início", "inicio"}:
            continue
        words = _XML_WORD_RE.findall(title)
        last_fold = _xml_fold_token(words[-1]) if words else ""
        dangling = last_fold in _XML_PT_TRAILING_STOPWORDS
        chapter_time = _xml_time_seconds(stamp, fps)
        if chapter_time is None:
            try:
                chapter_time = float(guide.get("pos") or 0.0) / max(
                    1.0,
                    fps,
                )
            except (TypeError, ValueError):
                chapter_time = None
        late = bool(
            chapter_time is not None
            and chapter_time > 0.0
            and duration > 0.0
            and duration - chapter_time
            < _XML_CHAPTER_LATE_MARGIN_SEC - 1e-9
        )
        if not dangling and not late:
            continue
        reasons: list[str] = []
        if dangling:
            reasons.append(f"termina em stopword '{last_fold}'")
        if late and chapter_time is not None:
            reasons.append(
                f"a {duration - chapter_time:.1f}s do fim "
                f"(< {_XML_CHAPTER_LATE_MARGIN_SEC:.1f}s)"
            )
        owner_id = (
            str(sequence.get("id") or sequence_id)
            if isinstance(sequence, ET.Element)
            else sequence_id
        )
        findings.append(
            _kdenlive_finding(
                code="chapter_dangling_or_late",
                mcp="vf-orchestrator",
                detail=(
                    f"{display_path}: capítulo '{comment}' "
                    f"{'; '.join(reasons)}"
                ),
                references=[
                    (
                        f"{display_path}:tractor={owner_id}:"
                        f"guide[{index}]={comment}"
                    ),
                ],
                recommendation=(
                    "Regenerar capítulos sem stopword final e com "
                    ">= 20 s de margem antes do fim do vídeo."
                ),
                priority="P1",
                tractor=owner_id,
                guide=comment,
            )
        )

    _ = fps
    return findings


def _kdenlive_looks_short(path: Path) -> bool:
    text = f"{path.name} {path.parent.name} {path.as_posix()}".casefold()
    return "short" in text


_SHORT_IDENTITY_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "short_derived_9x16",
        re.compile(r"short[_-]?(?:derived|derivado)"),
    ),
    ("short_standalone_9x16", re.compile(r"short[_-]?standalone")),
    ("short_01", re.compile(r"short[_-]?0?1(?![0-9])")),
    ("short_02", re.compile(r"short[_-]?0?2(?![0-9])")),
    ("short_03", re.compile(r"short[_-]?0?3(?![0-9])")),
)


def _is_intermediate_kdenlive_path(path: str | Path) -> bool:
    parts = [part.casefold() for part in Path(path).parts]
    return any(part == "stages" for part in parts[:-1])


def _short_canonical_identity(path: Path) -> str:
    candidates = [path.stem.casefold()]
    candidates.extend(
        part.casefold() for part in reversed(path.parent.parts)
    )
    for candidate in candidates:
        for canonical, pattern in _SHORT_IDENTITY_PATTERNS:
            if pattern.search(candidate):
                return canonical
    try:
        return f"path:{path.resolve()}"
    except OSError:
        return f"path:{path}"


def _short_representative_key(path: Path) -> tuple[int, str]:
    try:
        resolved = path.resolve()
    except OSError:
        resolved = path
    parent_parts = {part.casefold() for part in resolved.parts[:-1]}
    return (1 if "kdenlive" in parent_parts else 0, str(resolved))


def _xml_source_window_for_path(
    path: Path,
) -> tuple[tuple[tuple[str, str], ...], str]:
    try:
        root = ET.parse(path).getroot()
    except (ET.ParseError, OSError, UnicodeError):
        return (), ""
    model = _xml_document_model(root)
    v1 = _xml_v1_track(model["tracks"])
    if v1 is None:
        return (), ""
    return _xml_source_window(v1), str(v1.get("id") or "")


def audit_kdenlive_xml(
    kdenlive_path: str | Path,
    *,
    peer_paths: Sequence[str | Path] | None = None,
    display_path: str = "",
    peer_display_map: Mapping[str | Path, str] | None = None,
) -> _KdenliveFindings:
    """Inspect one ``.kdenlive`` XML and return actionable findings."""
    path = Path(kdenlive_path).expanduser()
    display = str(display_path or kdenlive_path)
    try:
        root = ET.parse(path).getroot()
    except (ET.ParseError, OSError, UnicodeError) as exc:
        return _KdenliveFindings(
            [
                _kdenlive_finding(
                    code="invalid_kdenlive_xml",
                    mcp="vf-orchestrator",
                    detail=(
                        f"XML inválido/corrompido em {display}: {exc}"
                    ),
                    references=[f"{display}:xml"],
                    recommendation=(
                        "Regenerar o .kdenlive a partir do job_state com "
                        "compile_envelope_kdenlive e revalidar."
                    ),
                    priority="P1",
                    severity="error",
                    tractor="xml",
                )
            ],
            path=str(path),
        )
    findings = _audit_kdenlive_document(
        root,
        display_path=display,
        file_hint=path.name,
        source_path=path,
    )
    if _kdenlive_looks_short(path):
        current_window, current_v1_id = _xml_source_window_for_path(path)
        document_duration = _xml_duration_seconds(_xml_document_model(root))
        if current_window and document_duration >= 20.0:
            if peer_paths is None:
                discovered: set[Path] = set()
                for directory in (path.parent, path.parent.parent):
                    if not directory.is_dir():
                        continue
                    if directory == path.parent:
                        discovered.update(directory.glob("*.kdenlive"))
                    elif len(directory.parts) >= 2:
                        discovered.update(directory.rglob("*.kdenlive"))
                peers = [
                    candidate
                    for candidate in sorted(discovered)
                    if candidate.resolve() != path.resolve()
                ]
            else:
                peers = [
                    Path(candidate)
                    for candidate in peer_paths
                    if Path(candidate).expanduser().resolve() != path.resolve()
                    and Path(candidate).is_file()
                ]
            peers = [
                peer
                for peer in peers
                if not _is_intermediate_kdenlive_path(peer)
                and _kdenlive_looks_short(peer)
            ]
            current_identity = _short_canonical_identity(path)
            same_identity_paths = [
                path,
                *[
                    peer
                    for peer in peers
                    if _short_canonical_identity(peer) == current_identity
                ],
            ]
            representative_path = min(
                same_identity_paths,
                key=_short_representative_key,
            )
            try:
                is_representative = (
                    path.resolve() == representative_path.resolve()
                )
            except OSError:
                is_representative = path == representative_path
            duplicate_peers: list[tuple[str, str, str]] = []
            if is_representative:
                peers_by_identity: dict[
                    str,
                    tuple[tuple[int, str], str, str, str],
                ] = {}
                for peer in peers:
                    peer_identity = _short_canonical_identity(peer)
                    if peer_identity == current_identity:
                        continue
                    peer_window, peer_v1_id = _xml_source_window_for_path(peer)
                    if peer_window != current_window:
                        continue
                    peer_display = (
                        str(
                            peer_display_map.get(peer)
                            or peer_display_map.get(str(peer))
                            or peer
                        )
                        if peer_display_map is not None
                        else str(peer)
                    )
                    candidate = (
                        _short_representative_key(peer),
                        peer_display,
                        peer_v1_id,
                        str(peer),
                    )
                    previous = peers_by_identity.get(peer_identity)
                    if previous is None or candidate[0] < previous[0]:
                        peers_by_identity[peer_identity] = candidate
                duplicate_peers = [
                    (display, v1_id, raw_path)
                    for _key, display, v1_id, raw_path in sorted(
                        peers_by_identity.values(),
                        key=lambda item: (item[1], item[3]),
                    )
                ]
            if duplicate_peers:
                peer_items = sorted(
                    [*duplicate_peers, (display, current_v1_id, str(path))]
                )
                window_text = ", ".join(
                    f"in={in_raw or '-'} out={out_raw or '-'}"
                    for in_raw, out_raw in current_window
                )
                names = ", ".join(item[0] for item in peer_items)
                references = sorted(
                    {
                        (
                            f"{item[0]}:tractor={item[1] or 'v1'}:"
                            f"{window_text}"
                        )
                        for item in peer_items
                    }
                )
                findings.append(
                    _kdenlive_finding(
                        code="short_duplicate_source_window",
                        mcp="vf-shorts",
                        detail=(
                            f"Shorts derivados duplicam a mesma janela de "
                            f"origem ({window_text}): {names}"
                        ),
                        references=references,
                        recommendation=(
                            "Gerar janelas distintas por Short via "
                            "exclude_windows (overlap_ratio < 0.20) e "
                            "reexportar os projetos afetados."
                        ),
                        tractor=current_v1_id or "v1",
                    )
                )
    return _KdenliveFindings(findings, path=str(path))


def _apply_kdenlive_findings(
    builder: _AuditBuilder,
    findings: Sequence[Mapping[str, Any]],
) -> None:
    for raw in findings:
        if not isinstance(raw, Mapping):
            continue
        code = str(raw.get("code") or "").strip()
        if not code:
            continue
        mcp = str(raw.get("mcp") or "vf-orchestrator")
        detail = str(raw.get("detail") or code)
        references = [
            str(item)
            for item in (raw.get("references") or [raw.get("reference")])
            if str(item or "").strip()
        ]
        if not references:
            references = [code]
        recommendation = str(
            raw.get("recommendation") or "Corrigir o defeito no .kdenlive."
        )
        priority = str(raw.get("priority") or "P1")
        severity = str(raw.get("severity") or "warn")
        if code == "invalid_kdenlive_xml" or severity == "error":
            builder.add_blocking(
                mcp=mcp,
                code=code,
                detail=detail,
                reference=references[0],
            )
        else:
            builder.add_warning(
                mcp=mcp,
                code=code,
                detail=detail,
                reference=references[0],
            )
        builder.add_inconsistency(
            category=code,
            detail=detail,
            references=references,
        )
        builder.add_improvement(
            priority=priority,
            mcp=mcp,
            recommendation=recommendation,
            evidence=references[0],
        )


_DECUP_REVIEW_BLOCKING_CODES = frozenset(
    {
        "decup_needs_review",
        "export_blocked",
        "repetition_gate_failed",
        "verify_passed_false",
    }
)


def _is_decup_review_blocking_error(item: Mapping[str, Any]) -> bool:
    code = str(item.get("code") or "")
    if code in _DECUP_REVIEW_BLOCKING_CODES:
        return True
    if code == "run_summary_not_ok":
        detail = str(item.get("detail") or "").casefold()
        reference = str(item.get("reference") or "").casefold()
        return (
            "decup_needs_review" in detail
            or "decup_needs_review" in reference
        )
    return False


def _resolve_composite_status(
    showcase_reports: Sequence[tuple[str, Any]],
    run_summaries: Sequence[tuple[str, Any]],
    blocking_errors: Sequence[Mapping[str, Any]],
    *,
    has_artifacts: bool,
) -> str:
    if any(
        str(item.get("code") or "")
        in {"orientation_mismatch", "entry_exceeds_producer_out"}
        for item in blocking_errors
    ):
        return "FAILED"
    if blocking_errors:
        if all(
            _is_decup_review_blocking_error(item)
            for item in blocking_errors
        ):
            return "NEEDS_REVIEW"
        return "FAIL"
    for _relative, payload in showcase_reports:
        if not isinstance(payload, Mapping):
            continue
        status = payload.get("composite_status")
        if isinstance(status, str) and status.strip():
            return status.strip()
    for _relative, payload in showcase_reports:
        if not isinstance(payload, Mapping):
            continue
        if payload.get("ok_with_golden_alert") is True:
            return "PASS_COM_ALERTA_GOLDEN"
        if (
            payload.get("pipeline_ok") is True
            and payload.get("all_gates_passed") is False
        ):
            return "PASS_COM_ALERTA_GOLDEN"
        if payload.get("ok") is True:
            return "PASS"
        if payload.get("ok") is False:
            return "FAIL"
    for _relative, payload in run_summaries:
        if not isinstance(payload, Mapping):
            continue
        if payload.get("validation_ok") is False:
            return "FAIL"
        if payload.get("ok") is False:
            return "FAIL"
        if payload.get("ok") is True:
            return "PASS"
    if not has_artifacts:
        return "NO_ARTIFACTS"
    return "PASS"


def _sort_outputs(builder: _AuditBuilder) -> None:
    builder.blocking_errors.sort(
        key=lambda item: (
            item.get("mcp", ""),
            item.get("code", ""),
            item.get("detail", ""),
            item.get("reference", ""),
        )
    )
    builder.problems_and_warnings.sort(
        key=lambda item: (
            item.get("mcp", ""),
            item.get("severity", ""),
            item.get("code", ""),
            item.get("detail", ""),
            item.get("reference", ""),
        )
    )
    builder.inconsistencies.sort(
        key=lambda item: (
            item.get("category", ""),
            item.get("detail", ""),
            tuple(item.get("references") or []),
        )
    )
    priority_order = {"P0": 0, "P1": 1, "P2": 2}
    builder.improvements.sort(
        key=lambda item: (
            priority_order.get(str(item.get("priority")), 9),
            item.get("mcp", ""),
            item.get("recommendation", ""),
            item.get("evidence", ""),
        )
    )


def _render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines: list[str] = [
        "# RESULTADOS — Auditoria Detalhada",
        "",
        f"Diretório auditado: `{payload.get('target_dir', '')}`",
        "",
        "## 1. Resumo Executivo & Status",
        "",
        f"- Composite status: `{summary.get('composite_status', '')}`",
        f"- Erros bloqueantes: {summary.get('blocking_errors_count', 0)}",
        f"- Avisos/problemas: {summary.get('warnings_count', 0)}",
        f"- Inconsistências: {summary.get('inconsistencies_count', 0)}",
        f"- Melhorias priorizadas: {summary.get('improvements_count', 0)}",
    ]
    artifacts = payload.get("artifacts_scanned") or []
    lines.append(
        "- Artefatos analisados: "
        + (", ".join(f"`{item}`" for item in artifacts) if artifacts else "nenhum")
    )
    lines.extend(["", "## 2. Erros Bloqueantes", ""])
    blocking = payload.get("blocking_errors") or []
    if blocking:
        for item in blocking:
            lines.append(
                f"- **[{item.get('mcp')}] `{item.get('code')}`** — "
                f"{item.get('detail')} "
                f"(ref: `{item.get('reference')}`)"
            )
    else:
        lines.append("Nenhum erro bloqueante detectado.")
    lines.extend(["", "## 3. Problemas & Avisos por MCP", ""])
    warnings = payload.get("problems_and_warnings") or []
    by_mcp: dict[str, list[Mapping[str, Any]]] = {name: [] for name in MCP_NAMES}
    for item in warnings:
        if not isinstance(item, Mapping):
            continue
        mcp = str(item.get("mcp") or "vf-orchestrator")
        by_mcp.setdefault(mcp, []).append(item)
    for mcp in MCP_NAMES:
        lines.extend([f"### {mcp}", ""])
        entries = by_mcp.get(mcp) or []
        if not entries:
            lines.append("Nenhum problema ou aviso detectado.")
        else:
            for item in entries:
                lines.append(
                    f"- [{item.get('severity')}] `{item.get('code')}` — "
                    f"{item.get('detail')} "
                    f"(ref: `{item.get('reference')}`)"
                )
        lines.append("")
    for mcp, entries in sorted(by_mcp.items()):
        if mcp in MCP_NAMES or not entries:
            continue
        lines.extend([f"### {mcp}", ""])
        for item in entries:
            lines.append(
                f"- [{item.get('severity')}] `{item.get('code')}` — "
                f"{item.get('detail')} "
                f"(ref: `{item.get('reference')}`)"
            )
        lines.append("")
    lines.extend(["## 4. Inconsistências & Dificuldades Detectadas", ""])
    inconsistencies = payload.get("inconsistencies_and_frictions") or []
    if inconsistencies:
        for item in inconsistencies:
            refs = ", ".join(
                f"`{reference}`" for reference in (item.get("references") or [])
            )
            lines.append(
                f"- **{item.get('category')}** — {item.get('detail')} "
                f"(refs: {refs})"
            )
    else:
        lines.append("Nenhuma inconsistência detectada.")
    lines.extend(["", "## 5. Melhorias Priorizadas (P0/P1/P2)", ""])
    improvements = payload.get("improvements") or []
    if improvements:
        for item in improvements:
            lines.append(
                f"- **[{item.get('priority')}] {item.get('mcp')}** — "
                f"{item.get('recommendation')} "
                f"(evidência: `{item.get('evidence')}`)"
            )
    else:
        lines.append("Nenhuma melhoria adicional detectada.")
    lines.append("")
    return "\n".join(lines)


def audit_results(
    target_dir: str | Path,
    *,
    write_markdown: bool = True,
) -> dict[str, Any]:
    """Audit ``target_dir`` and return the structured results payload."""
    raw_target = Path(target_dir).expanduser()
    try:
        resolved_target = raw_target.resolve()
    except OSError:
        resolved_target = raw_target.absolute()
    if not resolved_target.is_dir():
        return {
            "ok": False,
            "error_code": "target_dir_not_found",
            "message": f"diretório não encontrado: {resolved_target}",
            "target_dir": str(resolved_target),
            "artifacts_scanned": [],
            "summary": {
                "composite_status": "FAIL",
                "blocking_errors_count": 0,
                "warnings_count": 0,
                "inconsistencies_count": 0,
                "improvements_count": 0,
            },
            "blocking_errors": [],
            "problems_and_warnings": [],
            "inconsistencies_and_frictions": [],
            "improvements": [],
            "markdown_path": "",
            "markdown": "",
        }
    builder = _AuditBuilder(resolved_target)
    json_docs: list[tuple[str, Any]] = []
    ignored_progress = False
    raw_artifact_files = _iter_artifact_files(resolved_target)
    artifact_files, duplicate_kdenlive_refs = (
        _dedupe_identical_artifacts_with_refs(raw_artifact_files)
    )
    kdenlive_entries = [
        (path, relative)
        for path, relative in artifact_files
        if path.suffix.lower() == ".kdenlive"
        and not _is_intermediate_kdenlive_path(relative)
    ]
    all_kdenlive_entries = list(kdenlive_entries)
    for path, relative in artifact_files:
        suffix = path.suffix.lower()
        if suffix == ".kdenlive" and _is_intermediate_kdenlive_path(relative):
            continue
        if suffix == ".json" and _is_progress_json_name(path.name):
            payload, error = _read_json(path)
            if payload is None:
                builder.artifacts_scanned.append(relative)
                builder.add_blocking(
                    mcp=_infer_mcp(relative),
                    code="corrupt_json_artifact",
                    detail=f"JSON inválido/corrompido em {relative}: {error}",
                    reference=f"{relative}:json",
                )
                continue
            if not isinstance(payload, Mapping):
                ignored_progress = True
                continue
            if not _is_failed_progress(payload):
                ignored_progress = True
                continue
            builder.artifacts_scanned.append(relative)
            json_docs.append((relative, payload))
            _scan_mojibake(builder, resolved_target, path, relative)
            status = _progress_status(payload)
            builder.add_warning(
                mcp=_infer_mcp(relative),
                code="progress_failed",
                detail=(
                    f"Progresso com status={status} em {relative}"
                    + (
                        f" (percent={_fmt_value(payload.get('percent'))})"
                        if payload.get("percent") is not None
                        else ""
                    )
                ),
                reference=f"{relative}:status={status}",
            )
            continue
        builder.artifacts_scanned.append(relative)
        if suffix == ".json":
            payload, error = _read_json(path)
            if payload is None:
                builder.add_blocking(
                    mcp=_infer_mcp(relative),
                    code="corrupt_json_artifact",
                    detail=f"JSON inválido/corrompido em {relative}: {error}",
                    reference=f"{relative}:json",
                )
                continue
            json_docs.append((relative, payload))
            _scan_mojibake(builder, resolved_target, path, relative)
        elif suffix == ".md":
            _scan_mojibake(builder, resolved_target, path, relative)
    kdenlive_peer_paths = [path for path, _relative in kdenlive_entries]
    kdenlive_peer_display = {
        path: relative for path, relative in kdenlive_entries
    }
    for path, relative in kdenlive_entries:
        xml_findings = audit_kdenlive_xml(
            path,
            peer_paths=kdenlive_peer_paths,
            display_path=relative,
            peer_display_map=kdenlive_peer_display,
        )
        duplicate_paths = duplicate_kdenlive_refs.get(relative) or []
        if duplicate_paths:
            adjusted_findings: list[Mapping[str, Any]] = []
            for finding in xml_findings:
                if not isinstance(finding, Mapping):
                    continue
                references = [
                    str(item)
                    for item in (finding.get("references") or [])
                    if str(item or "").strip()
                ]
                for duplicate_path in duplicate_paths:
                    if duplicate_path not in references:
                        references.append(duplicate_path)
                adjusted_findings.append(
                    {**finding, "references": references}
                )
            _apply_kdenlive_findings(builder, adjusted_findings)
        else:
            _apply_kdenlive_findings(builder, xml_findings)

    if not builder.artifacts_scanned and not ignored_progress:
        builder.add_warning(
            mcp="vf-orchestrator",
            code="no_studio_artifacts_found",
            detail=(
                "Nenhum artefato de execução encontrado. Gere uma execução "
                "com `videoflow.bat test-showcase` ou aponte /resultados "
                "para a pasta de saída do projeto."
            ),
            reference=str(resolved_target),
        )

    run_summaries = [
        item for item in json_docs if Path(item[0]).name == "run_summary.json"
    ]
    showcase_reports = [
        item for item in json_docs if Path(item[0]).name == "showcase_report.json"
    ]
    final_validations = [
        item
        for item in json_docs
        if Path(item[0]).name == "final_validation_report.json"
    ]
    cut_plans = [
        item for item in json_docs if Path(item[0]).name == "cut_plan.json"
    ]
    edited_transcripts = [
        item
        for item in json_docs
        if Path(item[0]).name == "edited_transcript.json"
        or Path(item[0]).name.endswith("_edited_transcript.json")
    ]
    verify_reports = [
        item for item in json_docs if Path(item[0]).name == "verify_report.json"
    ]
    motion_results = [
        item
        for item in json_docs
        if Path(item[0]).name == "motion_apply_result.json"
    ]
    run_metrics = [
        item for item in json_docs if Path(item[0]).name == "run_metrics.json"
    ]
    decup_comparisons = [
        item
        for item in json_docs
        if Path(item[0]).name == "decup_comparison.json"
    ]
    manifests = [
        item
        for item in json_docs
        if "manifests" in Path(item[0]).parts
    ]
    captions_plans = [
        item
        for item in json_docs
        if Path(item[0]).name == "captions_plan.json"
    ]
    edit_plans = [
        item for item in json_docs if Path(item[0]).name == "edit_plan.json"
    ]
    vault_enums = [
        item for item in json_docs if Path(item[0]).name == "vault_enum.json"
    ]
    job_states = [
        (resolved_target / relative, relative, payload)
        for relative, payload in json_docs
        if isinstance(payload, Mapping)
        and (
            Path(relative).name == "job_state.json"
            or Path(relative).name.endswith("_job_state.json")
        )
    ]

    _check_validation_consistency(
        builder,
        run_summaries,
        final_validations,
        showcase_reports,
    )
    _check_review_patch_paths(builder, resolved_target, json_docs)
    tracking_events: dict[tuple[str, str], dict[str, Any]] = {}
    for relative, payload in json_docs:
        _walk_tracking(
            builder,
            payload,
            relative=relative,
            path="",
            file_short_context="short" in relative.lower()
            or "shorts" in relative.lower(),
            tracking_events=tracking_events,
        )
    _emit_tracking_findings(builder, tracking_events)
    _check_duration_drift(
        builder,
        resolved_target,
        cut_plans,
        edited_transcripts,
    )
    _check_golden_reports(builder, showcase_reports, decup_comparisons)
    _check_showcase_reports(builder, showcase_reports)
    _check_final_validations(builder, final_validations)
    _check_run_summaries(builder, run_summaries)
    _check_decup_artifacts(builder, verify_reports, cut_plans)
    _check_motion_results(builder, motion_results)
    _check_manifests(builder, manifests)
    _check_captions_artifacts(
        builder,
        captions_plans,
        all_kdenlive_entries,
        job_states,
        resolved_target,
    )
    _check_planner_artifacts(builder, edit_plans)
    _check_vault_artifacts(builder, vault_enums)
    _check_decup_comparisons(builder, decup_comparisons)
    _check_timings(builder, run_metrics, showcase_reports, run_summaries)
    _check_orphan_qa_metrics(builder, resolved_target, artifact_files)
    _consolidate_propagated_warnings(builder)

    for item in builder.blocking_errors:
        builder.add_improvement(
            priority="P0",
            mcp=str(item.get("mcp") or "vf-orchestrator"),
            recommendation=(
                f"Corrigir erro bloqueante `{item.get('code')}` e "
                "revalidar o artefato."
            ),
            evidence=str(item.get("reference") or ""),
        )
    for item in builder.problems_and_warnings:
        if str(item.get("severity") or "") == "info":
            continue
        code = str(item.get("code") or "")
        if code in _XML_FINDING_CODES:
            continue
        if code in {
            "slow_stage_bottleneck",
            "retention_pacing_missing",
            "golden_lost_words",
            "golden_residual_silences",
            "golden_max_residual_silence",
            "golden_engine_failed",
            "golden_alert",
        } or code.startswith("golden_"):
            continue
        if code in {"mograph_alpha_missing", "motion_item_not_ok"}:
            priority = "P0"
        else:
            priority = "P2"
        builder.add_improvement(
            priority=priority,
            mcp=str(item.get("mcp") or "vf-orchestrator"),
            recommendation=(
                f"Tratar o problema `{code}` reportado pelos artefatos."
            ),
            evidence=str(item.get("reference") or ""),
        )
    _sort_outputs(builder)
    composite_status = _resolve_composite_status(
        showcase_reports,
        run_summaries,
        builder.blocking_errors,
        has_artifacts=bool(builder.artifacts_scanned),
    )
    report_path = resolved_target / _REPORT_NAME
    payload: dict[str, Any] = {
        "ok": True,
        "target_dir": str(resolved_target),
        "artifacts_scanned": sorted(builder.artifacts_scanned),
        "summary": {
            "composite_status": composite_status,
            "blocking_errors_count": len(builder.blocking_errors),
            "warnings_count": len(builder.problems_and_warnings),
            "inconsistencies_count": len(builder.inconsistencies),
            "improvements_count": len(builder.improvements),
        },
        "blocking_errors": builder.blocking_errors,
        "problems_and_warnings": builder.problems_and_warnings,
        "inconsistencies_and_frictions": builder.inconsistencies,
        "improvements": builder.improvements,
        "markdown_path": str(report_path.resolve()),
        "markdown": "",
    }
    markdown = _render_markdown(payload)
    payload["markdown"] = markdown
    if write_markdown:
        write_text_atomic(report_path, markdown, encoding="utf-8")
    return payload


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="audit_results.py",
        description="Auditoria detalhada de execuções/artefatos VideoFlow Studio",
    )
    parser.add_argument("target_dir", help="diretório de saída/projeto a auditar")
    parser.add_argument(
        "--format",
        choices=("json", "markdown", "md", "both"),
        default="json",
        help="formato da saída no stdout (default: json)",
    )
    parser.add_argument(
        "--no-write-markdown",
        "--no-write",
        dest="write_markdown",
        action="store_false",
        default=True,
        help="não grava RESULTADOS_AUDITORIA.md no diretório auditado",
    )
    return parser


def _configure_utf8_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if not callable(reconfigure):
            continue
        try:
            reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, OSError, ValueError):
            continue


def main(argv: Sequence[str] | None = None) -> int:
    _configure_utf8_stdio()
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    payload = audit_results(
        args.target_dir,
        write_markdown=bool(args.write_markdown),
    )
    output_format = str(args.format).lower()
    if not payload.get("ok"):
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 2 if payload.get("error_code") == "target_dir_not_found" else 1
    if output_format in {"markdown", "md"}:
        print(payload.get("markdown") or "")
    elif output_format == "both":
        print(payload.get("markdown") or "")
        print()
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


__all__ = [
    "MCP_NAMES",
    "audit_kdenlive_xml",
    "audit_results",
    "build_parser",
    "main",
]
