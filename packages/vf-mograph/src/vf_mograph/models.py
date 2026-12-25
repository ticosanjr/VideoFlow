"""Pydantic contracts for vf-mograph."""

from __future__ import annotations

import math
from typing import Any, Literal, get_args

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    model_validator,
)
from vf_core.contracts import (
    AspectPreset,
    AssetTimingMeta,
    SafeAreaSpec,
    safe_area_for,
)
from vf_core.kdenlive import KdenliveCornersSpec


class MotionRenderError(RuntimeError):
    """Render failure with a stable machine-readable code."""

    def __init__(self, code: str, message: str = "") -> None:
        super().__init__(message or code)
        self.code = code


MotionAlphaFormat = Literal["webm", "mov"]
MotionTemplateKind = Literal[
    "kpi_counter",
    "bar_chart",
    "lower_third",
    "news_card",
    "kinetic_title",
    "callout_box",
    "line_chart",
    "donut_chart",
    "comparison_table",
    "timeline_steps",
    "quote_card",
    "bullet_checklist",
    "code_block",
    "terminal_command",
    "architecture_flow",
    "prompt_card",
]
TemplateKind = MotionTemplateKind
_TEMPLATE_KIND_NAMES: frozenset[str] = frozenset(
    get_args(MotionTemplateKind)
)
MotionDockKind = Literal[
    "auto",
    "right",
    "left",
    "bottom",
    "top_right",
    "top_left",
    "center",
]
ScreenZone = Literal[
    "bottom",
    "top",
    "left",
    "right",
    "center",
    "fullscreen",
]
MotionPlacementKind = Literal[
    "graphic",
    "perspective_25d",
    "text_behind",
    "web_scroll",
    "camera_fx",
]
CameraFxKind = Literal[
    "zoom_in",
    "zoom_out",
    "pan_left",
    "pan_right",
    "punch_in",
    "punch_out",
    "drift_pan",
    "jump_punch_in",
    "snap_zoom_in",
    "snap_zoom_out",
    "micro_drift",
    "drop_in",
    "drop_out",
    "drop_in_slow_zoom_out",
    "slow_zoom_in_drop_out",
]

CameraFxMode = Literal["semantic", "hybrid", "cadence"]

HYBRID_CAMERA_FX_STYLES: tuple[CameraFxKind, ...] = (
    "zoom_in",
    "zoom_out",
    "drop_in",
    "drop_out",
    "drop_in_slow_zoom_out",
    "slow_zoom_in_drop_out",
)
PerspectivePreset = Literal["tilt_left", "tilt_right", "custom"]


def _require_param(params: dict[str, Any], key: str, template: str) -> Any:
    value = params.get(key)
    if value is None or (isinstance(value, str) and not value.strip()):
        raise ValueError(f"missing_template_param:{template}:{key}")
    return value


def _finite_number(value: Any) -> bool:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return math.isfinite(float(value))
    except (OverflowError, TypeError, ValueError):
        return False


def _validate_template_params(
    template: str,
    params: dict[str, Any],
) -> None:
    if template == "kpi_counter":
        value_to = _require_param(params, "value_to", template)
        if not _finite_number(value_to):
            raise ValueError("invalid_template_param:kpi_counter:value_to")
        value_from = params.get("value_from")
        if value_from is not None and not _finite_number(value_from):
            raise ValueError("invalid_template_param:kpi_counter:value_from")
    elif template == "bar_chart":
        bars = _require_param(params, "bars", template)
        if not isinstance(bars, list) or not bars:
            raise ValueError("invalid_template_param:bar_chart:bars")
        for bar in bars:
            if not isinstance(bar, dict) or "label" not in bar or (
                "value" not in bar
            ):
                raise ValueError("invalid_template_param:bar_chart:bars")
            value = bar.get("value")
            if not _finite_number(value):
                raise ValueError("invalid_template_param:bar_chart:bars")
    elif template == "lower_third":
        _require_param(params, "name", template)
    elif template == "news_card":
        _require_param(params, "headline", template)
    elif template == "kinetic_title":
        _require_param(params, "title", template)
    elif template == "callout_box":
        _require_param(params, "text", template)
    elif template == "line_chart":
        _require_param(params, "title", template)
        points = params.get("points")
        if not isinstance(points, list) or len(points) < 2:
            raise ValueError("line_chart_requires_two_points")
        for point in points:
            if not isinstance(point, dict) or "value" not in point:
                raise ValueError("invalid_template_param:line_chart:points")
            if not _finite_number(point.get("value")):
                raise ValueError("invalid_template_param:line_chart:points")
    elif template == "donut_chart":
        _require_param(params, "title", template)
        slices = params.get("slices")
        if not isinstance(slices, list) or len(slices) < 2:
            raise ValueError("invalid_template_param:donut_chart:slices")
        total = 0.0
        for item in slices:
            if not isinstance(item, dict):
                raise ValueError("donut_chart_positive_values_required")
            raw_value = item.get("value")
            if not _finite_number(raw_value) or float(raw_value) < 0:
                raise ValueError("donut_chart_positive_values_required")
            total += float(raw_value)
        if total <= 0:
            raise ValueError("donut_chart_positive_values_required")
    elif template == "comparison_table":
        _require_param(params, "title", template)
        _require_param(params, "left_header", template)
        _require_param(params, "right_header", template)
        rows = _require_param(params, "rows", template)
        if not isinstance(rows, list) or any(
            not isinstance(row, dict) for row in rows
        ):
            raise ValueError(
                "invalid_template_param:comparison_table:rows"
            )
    elif template == "timeline_steps":
        _require_param(params, "heading", template)
        steps = params.get("steps")
        if not isinstance(steps, list) or not (2 <= len(steps) <= 5):
            raise ValueError(
                "invalid_template_param:timeline_steps:steps"
            )
    elif template == "quote_card":
        _require_param(params, "quote", template)
        _require_param(params, "author", template)
    elif template == "bullet_checklist":
        _require_param(params, "title", template)
        items = _require_param(params, "items", template)
        if not isinstance(items, list) or not items:
            raise ValueError(
                "invalid_template_param:bullet_checklist:items"
            )
    elif template == "code_block":
        lines = params.get("lines")
        code = params.get("code")
        has_lines = (
            isinstance(lines, list)
            and bool(lines)
            and all(isinstance(line, str) for line in lines)
        )
        has_code = isinstance(code, str) and bool(code.strip())
        if not (has_lines or has_code):
            raise ValueError("invalid_template_param:code_block:lines")
    elif template == "terminal_command":
        _require_param(params, "command", template)
    elif template == "architecture_flow":
        nodes = params.get("nodes")
        if (
            not isinstance(nodes, list)
            or not (2 <= len(nodes) <= 5)
            or any(
                not isinstance(node, dict) or "label" not in node
                for node in nodes
            )
        ):
            raise ValueError(
                "invalid_template_param:architecture_flow:nodes"
            )
    elif template == "prompt_card":
        if not (
            str(params.get("prompt") or "").strip()
            or str(params.get("text") or "").strip()
        ):
            raise ValueError("missing_template_param:prompt_card:prompt")


class MotionGraphicSpec(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    dock: MotionDockKind = "auto"
    template: MotionTemplateKind
    params: dict[str, Any] = Field(default_factory=dict)
    duration_sec: float = Field(default=3.5, gt=0.0, le=60.0)
    width: int = Field(default=1920, gt=0)
    height: int = Field(default=1080, gt=0)
    fps: int = Field(default=30, gt=0)
    aspect_preset: AspectPreset = "landscape_16_9"
    safe_area: SafeAreaSpec | None = None
    alpha_format: MotionAlphaFormat = "webm"
    peak_frame_ratio: float = Field(default=0.16, gt=0.0, le=1.0)
    peak_frame_ms: int = Field(default=0, ge=0)

    @model_validator(mode="after")
    def _check_params(self) -> MotionGraphicSpec:
        _validate_template_params(self.template, self.params)
        safe = self.safe_area or safe_area_for(self.aspect_preset)
        object.__setattr__(self, "safe_area", safe)
        if (
            self.aspect_preset != "landscape_16_9"
            and "width" not in self.model_fields_set
            and "height" not in self.model_fields_set
        ):
            object.__setattr__(self, "width", safe.width)
            object.__setattr__(self, "height", safe.height)
        object.__setattr__(
            self,
            "peak_frame_ms",
            int(round(self.duration_sec * self.peak_frame_ratio * 1000.0)),
        )
        return self

    def timing_meta(self, *, content_hash: str = "") -> AssetTimingMeta:
        """Build the shared AssetTimingMeta for SFX synchronization."""
        return AssetTimingMeta(
            duration_ms=int(round(self.duration_sec * 1000.0)),
            peak_frame_ms=self.peak_frame_ms,
            aspect=self.aspect_preset,
            has_alpha=True,
            content_hash=content_hash,
        )


class WebScrollSpec(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    url: str = Field(min_length=1)
    width: int = Field(default=1280, gt=0)
    height: int = Field(default=720, gt=0)
    fps: int = Field(default=30, gt=0)
    duration_sec: float = Field(default=5.0, gt=0.0, le=120.0)
    scroll_speed_px_s: float = Field(default=120.0, ge=0.0)

    @model_validator(mode="after")
    def _check_url(self) -> WebScrollSpec:
        if not self.url.lower().startswith(("http://", "https://")):
            raise ValueError("invalid_web_scroll_url")
        return self


class TextBehindSpec(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    start_sec: float = Field(ge=0.0)
    end_sec: float = Field(gt=0.0)
    text: str = Field(min_length=1)
    subtitle: str = ""
    accent_color: str = "#FFD60A"

    @model_validator(mode="after")
    def _check_bounds(self) -> TextBehindSpec:
        if self.end_sec <= self.start_sec:
            raise ValueError("text_behind_invalid_bounds")
        if self.end_sec - self.start_sec > 8.0:
            raise ValueError("matte_window_too_long")
        return self


class Perspective25DSpec(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    preset: PerspectivePreset = "tilt_left"
    corners: KdenliveCornersSpec | None = None
    feather: float = Field(default=0.1, ge=0.0, le=1.0)

    @model_validator(mode="after")
    def _check_preset(self) -> Perspective25DSpec:
        if self.preset == "custom" and self.corners is None:
            raise ValueError("missing_custom_corners")
        return self


class CameraFxSuggestion(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    start_sec: float = Field(ge=0.0)
    end_sec: float = Field(gt=0.0)
    effect: CameraFxKind
    reason: str = ""
    score: float = 0.0
    signals: list[str] = Field(default_factory=list)
    spoken_text: str = ""
    trigger_reason: str = ""

    @model_validator(mode="after")
    def _check_bounds(self) -> CameraFxSuggestion:
        if self.end_sec <= self.start_sec:
            raise ValueError("camera_fx_invalid_bounds")
        return self


class MotionPlacement(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    asset_id: str = Field(
        default="", pattern=r"^[a-zA-Z0-9_-]{0,64}$"
    )
    kind: MotionPlacementKind
    start_sec: float = Field(default=0.0, ge=0.0)
    end_sec: float = Field(default=0.0, ge=0.0)
    local_path: str = ""
    anchor_text: str = ""
    enforce_reading_time: bool = True
    allow_broll_overlap: bool = False
    template: MotionTemplateKind | None = None
    params: dict[str, Any] = Field(default_factory=dict)
    duration_sec: float | None = Field(default=None, gt=0.0)
    preset: str = ""
    corners: KdenliveCornersSpec | None = None
    text: str = ""
    subtitle: str = ""
    accent_color: str = "#FFD60A"
    source_start_sec: float = Field(default=0.0, ge=0.0)
    url: str = ""
    scroll_speed_px_s: float = Field(default=120.0, ge=0.0)
    effect: CameraFxKind | None = None
    theme: str = "default"
    theme_path: str = ""
    fallback_on_matte_error: bool = False
    allow_matte_download: bool = False
    screen_zone: ScreenZone | None = None
    dock: MotionDockKind = "auto"
    polish: bool = True
    approved: bool = True
    title: str = ""
    provider: str = "local"
    creator: str = ""
    license: str = "local_curated"
    license_version: str = ""
    source_url: str = ""
    aspect_preset: AspectPreset = "landscape_16_9"
    safe_area: SafeAreaSpec | None = None
    alpha_format: MotionAlphaFormat = "webm"
    peak_frame_ms: int = Field(default=0, ge=0)

    @model_validator(mode="before")
    @classmethod
    def _coerce_template_kind(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        raw_kind = data.get("kind")
        if (
            not isinstance(raw_kind, str)
            or raw_kind not in _TEMPLATE_KIND_NAMES
        ):
            return data
        template = data.get("template")
        if template not in (None, ""):
            # Explicit template conflict: keep both fields untouched so
            # the strict kind literal rejects the payload fail-closed.
            return data
        coerced = dict(data)
        coerced["kind"] = "graphic"
        coerced["template"] = raw_kind
        return coerced

    @model_validator(mode="after")
    def _check_placement(self) -> MotionPlacement:
        if self.duration_sec is not None and not self.end_sec:
            object.__setattr__(
                self,
                "end_sec",
                round(
                    float(self.start_sec + self.duration_sec), 6
                ),
            )
        anchor_derived = (
            not self.end_sec
            and not self.start_sec
            and bool(self.anchor_text.strip())
        )
        if not anchor_derived and self.end_sec <= self.start_sec:
            raise ValueError(
                "placement_invalid_bounds: provide end_sec > "
                "start_sec or duration_sec > 0 "
                f"(got start_sec={self.start_sec}, "
                f"end_sec={self.end_sec}, "
                f"duration_sec={self.duration_sec})"
            )
        if self.kind == "graphic":
            is_webm = self.local_path.casefold().endswith(".webm")
            if self.template is None:
                if not is_webm:
                    raise ValueError("missing_motion_template")
            else:
                _validate_template_params(self.template, self.params)
        if self.kind == "perspective_25d":
            if not self.preset and self.corners is None:
                raise ValueError("missing_perspective_preset")
        if self.kind == "text_behind":
            if not self.text.strip():
                raise ValueError("missing_text_behind_text")
            if self.end_sec - self.start_sec > 8.0:
                raise ValueError("matte_window_too_long")
        if self.kind == "web_scroll":
            if not self.url.lower().startswith(("http://", "https://")):
                raise ValueError("invalid_web_scroll_url")
        if self.kind == "camera_fx" and self.effect is None:
            raise ValueError("missing_camera_fx_effect")
        if self.safe_area is None:
            object.__setattr__(
                self,
                "safe_area",
                safe_area_for(self.aspect_preset),
            )
        return self


class MotionRenderManifest(BaseModel):
    """Manifest entry recorded for rendered motion assets."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    path: str = ""
    template: str = ""
    aspect_preset: AspectPreset = "landscape_16_9"
    safe_area: SafeAreaSpec | None = None
    alpha_format: MotionAlphaFormat = "webm"
    has_alpha: bool = False
    cache_hit: bool = False
    cache_key: str = ""
    timing: AssetTimingMeta | None = None


class MotionApplyResult(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    output_dir: str = ""
    kdenlive_path: str = ""
    manifest_path: str = ""
    review_html_path: str = ""
    job_state_path: str = ""
    placement_count: int = Field(default=0, ge=0)
    approved_count: int = Field(default=0, ge=0)
    result_json_path: str = ""
    warnings: list[str] = Field(default_factory=list)
    status: Literal["running", "completed", "partial", "failed"] = (
        "completed"
    )
    items_status: list[dict[str, Any]] = Field(default_factory=list)
    items_total: int = Field(default=0, ge=0)
    items_completed: int = Field(default=0, ge=0)
    eta_sec: float | None = None
    caption_collisions_avoided: int = 0
    matte_progress: dict[str, Any] = Field(default_factory=dict)
