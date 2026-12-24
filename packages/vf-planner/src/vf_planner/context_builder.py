"""Deterministic PlannerBrief builder with closed Vault shortlists."""

from __future__ import annotations

import inspect
import json
import math
import os
import tempfile
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from vf_core import cli_bridge as _cli_bridge
from vf_core.cli_bridge import WorkerBridgeError
from vf_core.contracts import EditedTranscript, JobState, VaultEnumCatalog
from vf_core.edit_plan import EditPlanViolation
from vf_core.env import load_workspace_env
from vf_core.recipe_spec import RecipeSpec, load_recipe_spec
from vf_core.scene_map import SceneMap, load_scene_map

WorkerRunner = Callable[..., dict[str, Any]]
run_worker_json = _cli_bridge.run_worker_json
_DEFAULT_RUN_WORKER_JSON = run_worker_json
_MAX_CANDIDATES = 3
_MAX_SFX_AUDIO_IDS = 20
_MAX_MUSIC_AUDIO_IDS = 10
_MAX_TAGS_PER_TYPE = 24
_MAX_WINDOW_TEXT_CHARS = 240
_MAX_SLICE_WINDOW_TEXT_CHARS = 4000


class PlannerError(RuntimeError):
    """Structured fail-closed planner error."""

    def __init__(
        self,
        code: str,
        message: str = "",
        *,
        violations: Sequence[EditPlanViolation | Mapping[str, Any]] | None = None,
        details: Mapping[str, Any] | None = None,
    ) -> None:
        self.code = str(code)
        self.message = str(message or code)
        self.violations: list[EditPlanViolation] = []
        for item in violations or []:
            if isinstance(item, EditPlanViolation):
                self.violations.append(item)
            elif isinstance(item, Mapping):
                self.violations.append(
                    EditPlanViolation.model_validate(dict(item))
                )
            else:
                self.violations.append(
                    EditPlanViolation(
                        code="invalid_violation",
                        field_path="$",
                        message=str(item),
                        fix_hint="Corrija o plano conforme o schema.",
                    )
                )
        self.details = dict(details or {})
        full = f"{self.code}: {self.message}" if self.message != self.code else self.code
        super().__init__(full)

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "ok": False,
            "error_code": self.code,
            "error": self.message,
            "violations": [
                violation.model_dump(mode="json") for violation in self.violations
            ],
        }
        if self.details:
            payload["details"] = dict(self.details)
        return payload


class PlannerCandidate(BaseModel):
    """Compact candidate menu entry exposed to the LLM."""

    model_config = ConfigDict(extra="forbid")

    asset_id: int
    media_type: Literal["video", "image"] = "video"
    title: str = ""
    tags: list[str] = Field(default_factory=list)
    duration_ms: int = Field(default=0, ge=0)


class PlannerWindow(BaseModel):
    """One candidate timeline window with summarized speech and shortlist."""

    model_config = ConfigDict(extra="forbid")

    window_id: str
    start_sec: float
    end_sec: float
    text: str = ""
    candidates: list[PlannerCandidate] = Field(default_factory=list)
    screen_recording_windows: list[list[float]] = Field(default_factory=list)
    forbidden_broll_windows: list[list[float]] = Field(default_factory=list)

    @property
    def id(self) -> str:
        return self.window_id

    @property
    def summary(self) -> str:
        return self.text

    @property
    def broll_candidates(self) -> list[PlannerCandidate]:
        return self.candidates


class PlannerBrief(BaseModel):
    """Compact, deterministic input contract for the editorial LLM."""

    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[1] = 1
    recipe_slug: str
    recipe_name: str
    recipe: RecipeSpec
    edited_duration_sec: float = Field(ge=0.0)
    windows: list[PlannerWindow] = Field(default_factory=list)
    vault_empty: bool = False
    vault_enum: VaultEnumCatalog
    audio_ids: dict[str, list[str]] = Field(default_factory=dict)
    allowed_tags_by_type: dict[str, list[str]] = Field(default_factory=dict)
    available_b_roll_sources: list[str] = Field(default_factory=list)
    broll_external_fallback_available: bool = False
    screen_recording_windows: list[list[float]] = Field(default_factory=list)
    recent_assets: list[dict[str, Any]] = Field(default_factory=list)

    @property
    def window_candidates(self) -> list[PlannerWindow]:
        return self.windows

    def compact_dict(self) -> dict[str, Any]:
        """LLM-facing payload: closed menus + summarized windows only."""
        return {
            "schema_version": self.schema_version,
            "recipe_slug": self.recipe_slug,
            "recipe_name": self.recipe_name,
            "aspect_preset": self.recipe.aspect_preset,
            "edited_duration_sec": self.edited_duration_sec,
            "allowed_mograph_templates": list(
                self.recipe.allowed_mograph_templates
            ),
            "allowed_camera_fx": list(self.recipe.allowed_camera_fx),
            "allowed_tags_by_type": self.allowed_tags_by_type,
            "audio_ids": self.audio_ids,
            "vault_empty": self.vault_empty,
            "available_b_roll_sources": self.available_b_roll_sources,
            "broll_external_fallback_available": (
                self.broll_external_fallback_available
            ),
            "screen_recording_windows": self.screen_recording_windows,
            "recent_assets": self.recent_assets,
            "windows": [
                window.model_dump(mode="json") for window in self.windows
            ],
        }


def default_workspace_root() -> Path:
    override = os.environ.get("VF_WORKSPACE_ROOT", "").strip()
    if override:
        return Path(override).expanduser().resolve()
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "packages" / "vf-core").is_dir():
            return parent
    return here.parents[4]


def load_recipe(value: RecipeSpec | Mapping[str, Any] | str | Path) -> RecipeSpec:
    if isinstance(value, RecipeSpec):
        return value
    if isinstance(value, Mapping):
        return RecipeSpec.model_validate(dict(value))
    path = Path(value).expanduser()
    if path.is_file():
        return load_recipe_spec(path)
    try:
        return RecipeSpec.model_validate_json(str(value))
    except ValidationError as exc:
        raise PlannerError("invalid_recipe", str(exc)) from exc


def load_transcript(
    value: EditedTranscript | Mapping[str, Any] | str | Path,
) -> EditedTranscript:
    if isinstance(value, EditedTranscript):
        return value
    if isinstance(value, Mapping):
        return EditedTranscript.model_validate(dict(value))
    path = Path(value).expanduser()
    try:
        text = path.read_text(encoding="utf-8-sig") if path.is_file() else str(value)
        return EditedTranscript.model_validate_json(text)
    except OSError as exc:
        raise PlannerError("transcript_not_found", str(path)) from exc
    except ValidationError as exc:
        raise PlannerError("invalid_transcript", str(exc)) from exc


def load_job_state(
    value: JobState | Mapping[str, Any] | str | Path,
) -> JobState:
    if isinstance(value, JobState):
        return value
    if isinstance(value, Mapping):
        return JobState.model_validate(dict(value))
    path = Path(value).expanduser()
    if not path.is_file():
        raise PlannerError("job_state_not_found", str(path))
    try:
        return JobState.model_validate_json(
            path.read_text(encoding="utf-8-sig")
        )
    except (OSError, ValidationError) as exc:
        raise PlannerError("invalid_job_state", str(exc)) from exc


def load_vault_enum(value: VaultEnumCatalog | Mapping[str, Any]) -> VaultEnumCatalog:
    if isinstance(value, VaultEnumCatalog):
        return value
    try:
        return VaultEnumCatalog.model_validate(dict(value))
    except ValidationError as exc:
        raise PlannerError("invalid_vault_catalog", str(exc)) from exc


def _vault_command(
    workspace: Path,
    *args: str,
    runner: WorkerRunner | None = None,
) -> list[str]:
    package_dir = workspace / "packages" / "vf-vault"
    if runner is None and run_worker_json is _DEFAULT_RUN_WORKER_JSON:
        return _cli_bridge.build_worker_command(
            package_dir,
            "vf-vault",
            "vf_vault.cli",
            args,
        )
    return [
        "uv",
        "run",
        "--project",
        str(package_dir),
        "vf-vault",
        *args,
    ]


def _accepts_cwd(runner: WorkerRunner) -> bool:
    try:
        signature = inspect.signature(runner)
    except (TypeError, ValueError):
        return False
    params = signature.parameters.values()
    if any(param.kind is inspect.Parameter.VAR_KEYWORD for param in params):
        return True
    return "cwd" in signature.parameters


def _call_worker(
    runner: WorkerRunner | None,
    command: Sequence[str],
    *,
    workspace: Path,
) -> dict[str, Any]:
    if runner is not None:
        active = runner
    elif run_worker_json is not _DEFAULT_RUN_WORKER_JSON:
        active = run_worker_json
    else:
        active = _cli_bridge.run_worker_json
    try:
        if _accepts_cwd(active):
            payload = active(list(command), cwd=workspace)
        else:
            payload = active(list(command))
    except (WorkerBridgeError, _cli_bridge.WorkerBridgeError) as exc:
        raise PlannerError(
            "vault_worker_failed",
            str(exc),
            details={"vault_error_code": exc.code},
        ) from exc
    if not isinstance(payload, Mapping):
        raise PlannerError("invalid_vault_response", "payload não é objeto JSON")
    if payload.get("ok") is False:
        raise PlannerError(
            str(payload.get("error_code") or "vault_error"),
            str(payload.get("error") or payload.get("message") or "vault query failed"),
        )
    return dict(payload)


def fetch_vault_enum(
    *,
    vault_data_dir: str = "",
    worker_runner: WorkerRunner | None = None,
    workspace_root: Path | str | None = None,
) -> VaultEnumCatalog:
    workspace = (
        Path(workspace_root).expanduser().resolve()
        if workspace_root is not None
        else default_workspace_root()
    )
    command = _vault_command(
        workspace,
        "catalog-enum",
        runner=worker_runner,
    )
    if str(vault_data_dir).strip():
        command.extend(["--data-dir", str(vault_data_dir)])
    payload = _call_worker(worker_runner, command, workspace=workspace)
    raw_catalog = (
        payload.get("catalog")
        if isinstance(payload.get("catalog"), Mapping)
        else payload
    )
    if isinstance(raw_catalog, Mapping) and "ok" in raw_catalog:
        raw_catalog = {
            key: value
            for key, value in raw_catalog.items()
            if key != "ok"
        }
    try:
        return VaultEnumCatalog.model_validate(raw_catalog)
    except ValidationError as exc:
        raise PlannerError("invalid_vault_catalog", str(exc)) from exc


def _is_vault_empty(catalog: VaultEnumCatalog) -> bool:
    return (
        not any(catalog.tags_by_type.values())
        and not any(catalog.audio_ids.values())
        and not catalog.labels
    )


def _cap_catalog(catalog: VaultEnumCatalog) -> VaultEnumCatalog:
    audio_ids = {
        str(key): list(values)
        for key, values in catalog.audio_ids.items()
    }
    audio_ids["sfx"] = list(audio_ids.get("sfx", []))[:_MAX_SFX_AUDIO_IDS]
    audio_ids["music"] = list(audio_ids.get("music", []))[:_MAX_MUSIC_AUDIO_IDS]
    tags_by_type = {
        str(media_type): list(tags)
        for media_type, tags in catalog.tags_by_type.items()
    }
    return catalog.model_copy(
        update={"audio_ids": audio_ids, "tags_by_type": tags_by_type}
    )


def available_b_roll_sources(job_state: JobState | None) -> list[str]:
    if job_state is None:
        return []
    result: list[str] = []
    for item in job_state.inputs:
        if item.role != "b_roll_source":
            continue
        path = str(Path(item.path).expanduser())
        if path and path not in result:
            result.append(path)
    return result


def _window_length_seconds(recipe: RecipeSpec) -> float:
    if recipe.broll_enabled:
        low, high = recipe.broll_cadence_sec
    elif recipe.mograph_enabled:
        low, high = recipe.mograph_cadence_sec
    else:
        low, high = recipe.broll_cadence_sec
    midpoint = (float(low) + float(high)) / 2.0
    if not math.isfinite(midpoint) or midpoint <= 0.0:
        return 1.0
    return max(0.5, midpoint)


def _summarize_text(
    texts: Sequence[str],
    *,
    max_chars: int = _MAX_WINDOW_TEXT_CHARS,
) -> str:
    lines = [
        " ".join(str(text).split())
        for text in texts
        if str(text).strip()
    ]
    collapsed = "\n".join(lines)
    if len(collapsed) <= max_chars:
        return collapsed
    cut = collapsed[: max_chars - 1].rstrip()
    return f"{cut}…"


def _format_timestamp(seconds: float) -> str:
    total = max(0, int(float(seconds)))
    minutes, secs = divmod(total, 60)
    return f"{minutes:02d}:{secs:02d}"


def _sentence_lines(
    transcript: EditedTranscript,
    *,
    start: float,
    end: float,
) -> list[str]:
    lines: list[str] = []
    for sentence in transcript.sentences:
        if sentence.edited_end_sec <= start + 1e-9:
            continue
        if sentence.edited_start_sec >= end - 1e-9:
            continue
        text = " ".join(str(sentence.text).split())
        if not text:
            continue
        line_start = max(float(sentence.edited_start_sec), start)
        line_end = min(float(sentence.edited_end_sec), end)
        lines.append(
            f"[{_format_timestamp(line_start)}-{_format_timestamp(line_end)}] {text}"
        )
    return lines


def _screen_recording_windows(
    scene_map: SceneMap | None,
    duration: float,
) -> list[list[float]]:
    if scene_map is None:
        return []
    raw: list[list[float]] = []
    for segment in sorted(
        scene_map.segments,
        key=lambda item: (item.start_sec, item.end_sec),
    ):
        if not segment.is_screen_recording:
            continue
        start = max(0.0, float(segment.start_sec))
        end = min(max(0.0, float(duration)), float(segment.end_sec))
        if end <= start + 1e-9:
            continue
        if raw and start <= raw[-1][1] + 1e-6:
            raw[-1][1] = max(raw[-1][1], round(end, 6))
        else:
            raw.append([round(start, 6), round(end, 6)])
    return raw


def _clip_windows(
    windows: Sequence[Sequence[float]],
    start: float,
    end: float,
) -> list[list[float]]:
    clipped: list[list[float]] = []
    for window in windows:
        if len(window) < 2:
            continue
        win_start = max(float(start), float(window[0]))
        win_end = min(float(end), float(window[1]))
        if win_end <= win_start + 1e-9:
            continue
        clipped.append([round(win_start, 6), round(win_end, 6)])
    return clipped


def _compact_tags_by_type(
    tags_by_type: Mapping[str, Sequence[str]],
) -> dict[str, list[str]]:
    compact: dict[str, list[str]] = {}
    for media_type in sorted(str(key) for key in tags_by_type):
        tags = sorted(
            {
                str(tag).strip()
                for tag in tags_by_type.get(media_type, [])
                if str(tag).strip()
            }
        )
        compact[media_type] = tags[:_MAX_TAGS_PER_TYPE]
    return compact


def _normalize_recent_assets(
    recent_assets: Sequence[Mapping[str, Any]] | None,
) -> list[dict[str, Any]]:
    if not recent_assets:
        return []
    normalized: list[dict[str, Any]] = []
    for item in recent_assets:
        if not isinstance(item, Mapping):
            continue
        entry = {str(key): value for key, value in item.items()}
        if entry:
            normalized.append(entry)
    return normalized[-3:]


_BROLL_MEDIA_TYPES: tuple[Literal["video", "image"], ...] = (
    "video",
    "image",
)


def _candidate_score(item: Mapping[str, Any]) -> float:
    raw = item.get("score")
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        return float(raw)
    return 0.0


def _candidate_from_item(
    item: Mapping[str, Any],
    *,
    media_type: Literal["video", "image"] = "video",
) -> PlannerCandidate | None:
    raw_id = item.get("asset_id", item.get("id"))
    if isinstance(raw_id, bool) or raw_id is None:
        return None
    try:
        asset_id = int(raw_id)
    except (TypeError, ValueError):
        return None
    if asset_id <= 0:
        return None
    raw_media = str(item.get("media_type") or "").strip().lower()
    resolved_media: Literal["video", "image"] = (
        raw_media
        if raw_media in {"video", "image"}
        else media_type
    )  # type: ignore[assignment]
    raw_tags = item.get("tags")
    tags: list[str] = []
    if isinstance(raw_tags, Sequence) and not isinstance(raw_tags, (str, bytes)):
        tags = [str(tag) for tag in raw_tags if str(tag).strip()]
    duration_ms: int
    raw_ms = item.get("duration_ms")
    if isinstance(raw_ms, (int, float)) and not isinstance(raw_ms, bool):
        duration_ms = max(0, int(round(float(raw_ms))))
    else:
        raw_sec = item.get("duration_sec")
        if isinstance(raw_sec, (int, float)) and not isinstance(raw_sec, bool):
            duration_ms = max(0, int(round(float(raw_sec) * 1000.0)))
        else:
            duration_ms = 0
    return PlannerCandidate(
        asset_id=asset_id,
        media_type=resolved_media,
        title=str(item.get("title") or ""),
        tags=tags,
        duration_ms=duration_ms,
    )


def _query_candidates(
    *,
    workspace: Path,
    vault_data_dir: str,
    runner: WorkerRunner | None,
    media_type: Literal["video", "image"],
    query: str,
    orientation: str,
    limit: int,
    request_dir: Path,
    request_index: int,
) -> list[tuple[float, PlannerCandidate]]:
    request = {
        "media_type": media_type,
        "query": query,
        "limit": int(limit),
        "orientation": orientation,
        "min_score": 0.0,
        "strict_enum": True,
        "no_embed": True,
    }
    request_path = request_dir / f"query_{request_index:03d}.json"
    request_path.write_text(
        json.dumps(request, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    command = _vault_command(
        workspace,
        "query-json",
        "--request-json",
        str(request_path),
        "--no-embed",
        runner=runner,
    )
    if str(vault_data_dir).strip():
        command.extend(["--data-dir", str(vault_data_dir)])
    payload = _call_worker(runner, command, workspace=workspace)
    raw_items = (
        payload.get("results")
        or payload.get("items")
        or payload.get("assets")
        or []
    )
    if not isinstance(raw_items, Sequence) or isinstance(
        raw_items, (str, bytes)
    ):
        return []
    scored: list[tuple[float, PlannerCandidate]] = []
    seen: set[int] = set()
    for raw_item in raw_items:
        if not isinstance(raw_item, Mapping):
            continue
        candidate = _candidate_from_item(
            raw_item,
            media_type=media_type,
        )
        if candidate is None or candidate.asset_id in seen:
            continue
        seen.add(candidate.asset_id)
        scored.append((_candidate_score(raw_item), candidate))
    scored.sort(
        key=lambda pair: (
            -pair[0],
            pair[1].asset_id,
            0 if pair[1].media_type == "video" else 1,
        )
    )
    return scored[: max(0, int(limit))]


def _build_windows(
    transcript: EditedTranscript,
    recipe: RecipeSpec,
    edited_duration_sec: float,
    *,
    win_start: float | None = None,
    win_end: float | None = None,
) -> list[tuple[str, float, float, str]]:
    duration = max(0.0, float(edited_duration_sec))
    if not transcript.sentences:
        duration_end = round(duration, 6)
        if win_start is not None or win_end is not None:
            start = max(0.0, float(win_start or 0.0))
            end = duration_end if win_end is None else min(duration_end, float(win_end))
            if end <= start:
                return []
            return [("w01", round(start, 6), round(end, 6), "")]
        return [("w01", 0.0, duration_end, "")]
    if duration <= 0.0:
        duration = max(
            float(sentence.edited_end_sec)
            for sentence in transcript.sentences
        )
    if win_start is not None or win_end is not None:
        start = max(0.0, float(win_start or 0.0))
        end = duration if win_end is None else min(duration, float(win_end))
        if end <= start + 1e-9:
            return []
        lines = _sentence_lines(transcript, start=start, end=end)
        return [
            (
                "w01",
                round(start, 6),
                round(end, 6),
                _summarize_text(
                    lines,
                    max_chars=_MAX_SLICE_WINDOW_TEXT_CHARS,
                ),
            )
        ]
    target = _window_length_seconds(recipe)
    bounds: list[tuple[float, float]] = []
    cursor = 0.0
    while cursor < duration - 1e-9:
        end = min(duration, cursor + target)
        bounds.append((round(cursor, 6), round(end, 6)))
        cursor = end
    if not bounds:
        bounds.append((0.0, round(duration, 6)))
    windows: list[tuple[str, float, float, str]] = []
    for index, (start, end) in enumerate(bounds, start=1):
        lines = _sentence_lines(transcript, start=start, end=end)
        windows.append(
            (
                f"w{index:02d}",
                float(start),
                float(end),
                _summarize_text(lines),
            )
        )
    return windows


def _load_scene_map_input(
    scene_map: SceneMap | Mapping[str, Any] | str | Path | None,
    job: JobState | None,
) -> SceneMap | None:
    if scene_map is not None:
        if isinstance(scene_map, SceneMap):
            return scene_map
        if isinstance(scene_map, Mapping):
            try:
                return SceneMap.model_validate(dict(scene_map))
            except ValidationError as exc:
                raise PlannerError("invalid_scene_map", str(exc)) from exc
        path = Path(scene_map).expanduser()
        if not path.is_file():
            raise PlannerError("scene_map_not_found", str(path))
        try:
            return SceneMap.model_validate_json(
                path.read_text(encoding="utf-8-sig")
            )
        except (OSError, ValidationError) as exc:
            raise PlannerError("invalid_scene_map", str(exc)) from exc
    if job is None:
        return None
    try:
        return load_scene_map(job)
    except Exception:  # noqa: BLE001 - malformed scene map is non-fatal
        return None


def build_planner_brief(
    transcript: EditedTranscript | Mapping[str, Any] | str | Path | None = None,
    recipe: RecipeSpec | Mapping[str, Any] | str | Path | None = None,
    *,
    edited_duration_sec: float | None = None,
    job_state: JobState | Mapping[str, Any] | str | Path | None = None,
    vault_enum: VaultEnumCatalog | Mapping[str, Any] | None = None,
    vault_data_dir: str = "",
    worker_runner: WorkerRunner | None = None,
    vault_runner: WorkerRunner | None = None,
    workspace_root: Path | str | None = None,
    max_candidates_per_window: int = _MAX_CANDIDATES,
    scene_map: SceneMap | Mapping[str, Any] | str | Path | None = None,
    win_start: float | None = None,
    win_end: float | None = None,
    recent_assets: Sequence[Mapping[str, Any]] | None = None,
) -> PlannerBrief:
    """Build deterministic PlannerBrief (windows + closed Vault menus)."""
    load_workspace_env()
    if recipe is None:
        raise PlannerError("missing_recipe", "RecipeSpec é obrigatório")
    resolved_recipe = load_recipe(recipe)
    resolved_job = load_job_state(job_state) if job_state is not None else None
    if transcript is None:
        if resolved_job is not None and resolved_job.edited_transcript_path:
            transcript = resolved_job.edited_transcript_path
        else:
            raise PlannerError(
                "missing_transcript",
                "EditedTranscript ou JobState com transcript é obrigatório",
            )
    resolved_transcript = load_transcript(transcript)
    workspace = (
        Path(workspace_root).expanduser().resolve()
        if workspace_root is not None
        else default_workspace_root()
    )
    runner = worker_runner or vault_runner
    resolved_catalog = (
        load_vault_enum(vault_enum)
        if vault_enum is not None
        else fetch_vault_enum(
            vault_data_dir=vault_data_dir,
            worker_runner=runner,
            workspace_root=workspace,
        )
    )
    catalog = _cap_catalog(resolved_catalog)
    vault_empty = _is_vault_empty(catalog)
    duration = float(
        edited_duration_sec
        if edited_duration_sec is not None
        else resolved_transcript.edited_duration_sec
    )
    resolved_scene_map = _load_scene_map_input(scene_map, resolved_job)
    all_screen_windows = _screen_recording_windows(
        resolved_scene_map,
        duration,
    )
    if win_start is not None or win_end is not None:
        range_start = max(0.0, float(win_start or 0.0))
        range_end = (
            duration if win_end is None else min(duration, float(win_end))
        )
        brief_screen_windows = _clip_windows(
            all_screen_windows,
            range_start,
            range_end,
        )
    else:
        brief_screen_windows = all_screen_windows
    window_specs = _build_windows(
        resolved_transcript,
        resolved_recipe,
        duration,
        win_start=win_start,
        win_end=win_end,
    )
    limit = max(1, min(_MAX_CANDIDATES, int(max_candidates_per_window)))
    orientation = (
        "portrait"
        if resolved_recipe.aspect_preset == "portrait_9_16"
        else "square"
        if resolved_recipe.aspect_preset == "square_1_1"
        else "landscape"
    )
    if orientation == "square":
        orientation = "any"
    broll_external_fallback = bool(resolved_recipe.broll_enabled)
    windows: list[PlannerWindow] = []
    query_cache: dict[
        tuple[str, str],
        list[tuple[float, PlannerCandidate]],
    ] = {}
    with tempfile.TemporaryDirectory(prefix="vf_planner_query_") as temp_dir:
        request_dir = Path(temp_dir)
        request_counter = 0
        for window_id, start, end, text in window_specs:
            candidates: list[PlannerCandidate] = []
            if (
                resolved_recipe.broll_enabled
                and not vault_empty
                and limit > 0
            ):
                scored: list[tuple[float, PlannerCandidate]] = []
                for media_type in _BROLL_MEDIA_TYPES:
                    query_text = text or resolved_recipe.name
                    cache_key = (media_type, query_text)
                    cached_scored = query_cache.get(cache_key)
                    if cached_scored is None:
                        request_counter += 1
                        cached_scored = _query_candidates(
                            workspace=workspace,
                            vault_data_dir=vault_data_dir,
                            runner=runner,
                            media_type=media_type,
                            query=query_text,
                            orientation=orientation,
                            limit=limit,
                            request_dir=request_dir,
                            request_index=request_counter,
                        )
                        query_cache[cache_key] = cached_scored
                    scored.extend(cached_scored)
                scored.sort(
                    key=lambda pair: (
                        -pair[0],
                        pair[1].asset_id,
                        0 if pair[1].media_type == "video" else 1,
                    )
                )
                seen_assets: set[int] = set()
                for _score, candidate in scored:
                    if candidate.asset_id in seen_assets:
                        continue
                    seen_assets.add(candidate.asset_id)
                    candidates.append(candidate)
                    if len(candidates) >= limit:
                        break
            window_screen_windows = _clip_windows(
                all_screen_windows,
                start,
                end,
            )
            windows.append(
                PlannerWindow(
                    window_id=window_id,
                    start_sec=start,
                    end_sec=end,
                    text=text,
                    candidates=candidates,
                    screen_recording_windows=window_screen_windows,
                    forbidden_broll_windows=window_screen_windows,
                )
            )
    return PlannerBrief(
        recipe_slug=resolved_recipe.slug,
        recipe_name=resolved_recipe.name,
        recipe=resolved_recipe,
        edited_duration_sec=round(max(0.0, duration), 6),
        windows=windows,
        vault_empty=vault_empty,
        vault_enum=catalog,
        audio_ids={
            "sfx": list(catalog.audio_ids.get("sfx", [])),
            "music": list(catalog.audio_ids.get("music", [])),
        },
        allowed_tags_by_type=_compact_tags_by_type(catalog.tags_by_type),
        available_b_roll_sources=available_b_roll_sources(resolved_job),
        broll_external_fallback_available=broll_external_fallback,
        screen_recording_windows=brief_screen_windows,
        recent_assets=_normalize_recent_assets(recent_assets),
    )


# Backwards-friendly alias used by callers/tests.
build_brief = build_planner_brief


__all__ = [
    "PlannerBrief",
    "PlannerCandidate",
    "PlannerError",
    "PlannerWindow",
    "available_b_roll_sources",
    "build_brief",
    "build_planner_brief",
    "default_workspace_root",
    "fetch_vault_enum",
    "load_job_state",
    "load_recipe",
    "load_transcript",
    "load_vault_enum",
]
