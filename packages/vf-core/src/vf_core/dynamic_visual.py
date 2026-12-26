"""Deterministic dynamic visual rhythm planner for long-form 16:9 videos.

The planner partitions a timeline into contiguous 4.0..8.0 second blocks,
assigns non-uniform base modalities (A-roll camera FX, B-roll video, B-roll
photo), chooses non-repeating visual styles and schedules MoGraph overlays and
narrator PiPs without fixed cycles.
"""

from __future__ import annotations

import math
import random
import statistics
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

DYNAMIC_FORMAT_ID = "long_dynamic_ready_16x9"
DYNAMIC_PUBLISHED_NAME = "10_longo_dinamico_pronto_16x9"

DYNAMIC_BASE_MODALITIES: tuple[str, ...] = (
    "a_roll_fx",
    "broll_video",
    "broll_image",
)
DYNAMIC_A_ROLL_EFFECTS: tuple[str, ...] = (
    "zoom_in",
    "zoom_out",
    "pan_left",
    "pan_right",
    "punch_in",
    "snap_zoom_in",
    "drift_pan",
    "micro_drift",
    "drop_in_slow_zoom_out",
)
DYNAMIC_TRANSITIONS: tuple[str, ...] = (
    "cut",
    "fade",
    "slide_right",
    "slide_up",
)
DYNAMIC_KEN_BURNS: tuple[str, ...] = (
    "ken_burns_in",
    "ken_burns_out",
    "pan_lr",
    "pan_rl",
    "pan_tb",
    "pan_bt",
    "diag_zoom",
)
DYNAMIC_BROLL_PIPELINE_MOTION: dict[str, str] = {
    "ken_burns_in": "zoom_in",
    "ken_burns_out": "zoom_out",
    "pan_lr": "pan_right",
    "pan_rl": "pan_left",
    "pan_tb": "tilt_down",
    "pan_bt": "tilt_up",
    "diag_zoom": "diagonal_kb",
}
DYNAMIC_MOGRAPH_TEMPLATES: tuple[str, ...] = (
    "lower_third",
    "stat_card",
    "headline_card",
    "chart_card",
)

DYNAMIC_MIN_DURATION_SEC = 4.0
DYNAMIC_MIN_BLOCK_SEC = 4.0
DYNAMIC_MAX_BLOCK_SEC = 8.0
DYNAMIC_MIN_NEIGHBOR_DELTA_SEC = 0.6
DYNAMIC_MIN_STDEV_SEC = 0.85
DYNAMIC_MOGRAPH_MIN_SPACING_SEC = 18.0
DYNAMIC_MOGRAPH_MAX_SPACING_SEC = 42.0
DYNAMIC_MOGRAPH_MIN_DURATION_SEC = 4.0
DYNAMIC_MOGRAPH_MAX_DURATION_SEC = 6.5
DYNAMIC_PIP_MIN_FRACTION = 0.25
DYNAMIC_PIP_MAX_FRACTION = 0.40

_EPS = 1e-6


@dataclass(frozen=True)
class DynamicVisualBlock:
    """One contiguous visual block in the dynamic long-form format."""

    index: int
    block_id: str
    start_sec: float
    end_sec: float
    modality: str
    camera_fx: str | None = None
    transition_in: str = "cut"
    transition_out: str = "cut"
    ken_burns: str | None = None
    pip_narrator: bool = False
    pip_corner: str | None = None
    mograph_template: str | None = None
    mograph_start_sec: float | None = None
    mograph_end_sec: float | None = None
    mograph_dock: str = "bottom"
    mograph_safe_area: bool = True
    speech_text: str = ""

    @property
    def duration_sec(self) -> float:
        return max(0.0, float(self.end_sec) - float(self.start_sec))

    @property
    def duration(self) -> float:
        return self.duration_sec

    @property
    def effect(self) -> str | None:
        return self.camera_fx

    @property
    def fx(self) -> str | None:
        return self.camera_fx

    @property
    def motion(self) -> str | None:
        return self.ken_burns

    @property
    def kind(self) -> str:
        return self.modality

    @property
    def has_mograph(self) -> bool:
        return self.mograph_template is not None

    @property
    def mograph_duration_sec(self) -> float:
        if self.mograph_start_sec is None or self.mograph_end_sec is None:
            return 0.0
        return max(0.0, float(self.mograph_end_sec) - float(self.mograph_start_sec))


def _clean_seconds(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _normalize_speech_segments(
    speech_segments: Sequence[Any] | None,
) -> list[tuple[float, float, str]]:
    result: list[tuple[float, float, str]] = []
    for raw in speech_segments or ():
        if isinstance(raw, Mapping):
            start = _clean_seconds(
                raw.get("start_sec", raw.get("edited_start_sec", raw.get("start", 0.0)))
            )
            end = _clean_seconds(
                raw.get("end_sec", raw.get("edited_end_sec", raw.get("end", start)))
            )
            text = str(raw.get("text") or raw.get("covered_text") or "")
        else:
            start = _clean_seconds(
                getattr(raw, "start_sec", getattr(raw, "edited_start_sec", 0.0))
            )
            end = _clean_seconds(
                getattr(raw, "end_sec", getattr(raw, "edited_end_sec", start))
            )
            text = str(getattr(raw, "text", "") or "")
        if end > start:
            result.append((start, end, " ".join(text.split())))
    result.sort(key=lambda item: item[0])
    return result


def _speech_text_for_window(
    segments: Sequence[tuple[float, float, str]],
    start_sec: float,
    end_sec: float,
) -> str:
    if not segments or end_sec <= start_sec:
        return ""
    midpoint = (float(start_sec) + float(end_sec)) / 2.0
    overlapping: list[tuple[float, str]] = []
    for seg_start, seg_end, text in segments:
        overlap = min(seg_end, end_sec) - max(seg_start, start_sec)
        if overlap > 0.0:
            overlapping.append((overlap, text))
    if overlapping:
        overlapping.sort(key=lambda item: item[0], reverse=True)
        return overlapping[0][1]
    containing = next(
        (text for seg_start, seg_end, text in segments if seg_start <= midpoint <= seg_end),
        "",
    )
    if containing:
        return containing
    nearest = min(
        segments,
        key=lambda item: min(
            abs(item[0] - midpoint),
            abs(item[1] - midpoint),
        ),
    )
    return nearest[2]


def _select_block_count(total: float, low: float, high: float) -> int:
    if total <= high + _EPS:
        return 1
    min_blocks = int(math.ceil(total / high - 1e-9))
    preferred = int(round(total / max(low + 0.5, (low + high) / 2.0)))
    max_blocks = int(math.floor(total / low + 1e-9))
    count = max(min_blocks, preferred, 2)
    return max(2, min(count, max(2, max_blocks)))


def _plan_durations(
    total: float,
    low: float,
    high: float,
    rng: random.Random,
) -> list[float]:
    count = _select_block_count(total, low, high)
    if count == 1:
        if total < low - _EPS or total > high + _EPS:
            raise ValueError(
                "invalid_dynamic_partition_bounds: "
                f"total_duration={total:.3f}s outside [{low}, {high}]s"
            )
        return [round(total, 6)]
    mean = total / count
    margin = min(mean - low, high - mean)
    if margin < 0.3 - 1e-6:
        raise ValueError(
            "infeasible_dynamic_partition: "
            f"total_duration={total:.3f}s cannot satisfy adjacent delta >= 0.6s"
        )
    min_magnitude = min(0.4, margin)
    for _attempt in range(400):
        signs = [1.0 if idx % 2 == 0 else -1.0 for idx in range(count)]
        magnitudes = [
            rng.uniform(min_magnitude, margin)
            if margin > min_magnitude + 1e-9
            else margin
            for _ in range(count)
        ]
        raw = [sign * magnitude for sign, magnitude in zip(signs, magnitudes, strict=True)]
        raw_mean = sum(raw) / count
        centered = [value - raw_mean for value in raw]
        max_abs = max(abs(value) for value in centered)
        scale = 1.0
        if max_abs > margin and max_abs > 0.0:
            scale = (margin / max_abs) * 0.999999
            centered = [value * scale for value in centered]
        values = [mean + value for value in centered]
        if any(value < low - _EPS or value > high + _EPS for value in values):
            continue
        if any(
            abs(values[index] - values[index - 1]) < DYNAMIC_MIN_NEIGHBOR_DELTA_SEC - _EPS
            for index in range(1, len(values))
        ):
            continue
        starts = [0.0]
        for value in values[:-1]:
            starts.append(round(starts[-1] + value, 6))
        durations = [
            round(starts[index + 1] - starts[index], 6)
            for index in range(len(starts) - 1)
        ]
        durations.append(round(total - starts[-1], 6))
        if any(value < low - _EPS or value > high + _EPS for value in durations):
            continue
        if any(
            abs(durations[index] - durations[index - 1])
            < DYNAMIC_MIN_NEIGHBOR_DELTA_SEC - 1e-4
            for index in range(1, len(durations))
        ):
            continue
        if _has_rigid_periodic_repetition(durations):
            continue
        if total >= 60.0:
            if len(durations) < 2:
                continue
            if statistics.pstdev(durations) < DYNAMIC_MIN_STDEV_SEC:
                continue
        return durations
    raise ValueError(
        "failed_to_generate_non_uniform_dynamic_durations: "
        f"total_duration={total:.3f}s count={count}"
    )


def _has_rigid_periodic_repetition(values: Sequence[float]) -> bool:
    count = len(values)
    if count < 4:
        return False
    for period in range(2, 7):
        if count <= period:
            continue
        matches = sum(
            1
            for index in range(period, count)
            if abs(values[index] - values[index - period]) <= 1e-6
        )
        if matches / float(count - period) > 0.60:
            return True
    return False


def _modality_counts(count: int) -> dict[str, int]:
    if count <= 0:
        return {}
    if count == 1:
        return {"a_roll_fx": 1, "broll_video": 0, "broll_image": 0}
    if count == 2:
        return {"a_roll_fx": 1, "broll_video": 1, "broll_image": 0}
    if count < 6:
        return {
            "a_roll_fx": max(1, count - 2),
            "broll_video": 1,
            "broll_image": 1,
        }
    a_roll = max(2, int(round(count * 0.40)))
    video = max(2, int(round(count * 0.32)))
    image = max(2, count - a_roll - video)
    total = a_roll + video + image
    while total > count:
        if a_roll > video and a_roll > image and a_roll > 2:
            a_roll -= 1
        elif video > image and video > 2:
            video -= 1
        elif image > 2:
            image -= 1
        else:
            a_roll -= 1
        total -= 1
    while total < count:
        a_roll += 1
        total += 1
    return {"a_roll_fx": a_roll, "broll_video": video, "broll_image": image}


def _is_periodic_sequence(sequence: Sequence[str]) -> bool:
    count = len(sequence)
    if count < 6:
        return False
    for period in range(2, 7):
        if count <= period:
            continue
        if all(sequence[index] == sequence[index % period] for index in range(count)):
            return True
    return False


def _plan_modalities(
    count: int,
    rng: random.Random,
) -> list[str]:
    counts = _modality_counts(count)
    modalities = list(DYNAMIC_BASE_MODALITIES)
    for _attempt in range(300):
        remaining = dict(counts)
        sequence: list[str] = []
        previous: str | None = None
        run_length = 0
        while len(sequence) < count:
            candidates = [
                modality
                for modality in modalities
                if remaining.get(modality, 0) > 0
                and not (
                    modality == previous
                    and (run_length >= 2 or modality == "broll_image")
                )
            ]
            if not candidates:
                candidates = [
                    modality
                    for modality in modalities
                    if remaining.get(modality, 0) > 0 and modality != previous
                ]
            if not candidates:
                candidates = [
                    modality
                    for modality in modalities
                    if remaining.get(modality, 0) > 0
                ]
            if not sequence:
                candidates = [
                    modality
                    for modality in candidates
                    if modality == "a_roll_fx"
                ] or candidates
            weights = [
                max(0.05, float(remaining[modality]))
                * (0.55 + rng.random())
                for modality in candidates
            ]
            choice = rng.choices(candidates, weights=weights, k=1)[0]
            sequence.append(choice)
            remaining[choice] -= 1
            if choice == previous:
                run_length += 1
            else:
                previous = choice
                run_length = 1
        if _is_periodic_sequence(sequence):
            continue
        if any(
            sequence[index]
            == sequence[index - 1]
            == sequence[index - 2]
            == "broll_image"
            for index in range(2, len(sequence))
        ):
            continue
        if any(
            sequence[index] == sequence[index - 1] == "broll_image"
            for index in range(1, len(sequence))
        ):
            continue
        if any(
            sequence[index] == sequence[index - 1] == sequence[index - 2]
            for index in range(2, len(sequence))
        ):
            continue
        return sequence
    # Deterministic fallback that always satisfies run constraints.
    ordered: list[str] = []
    pool = [
        modality
        for modality in modalities
        for _ in range(int(counts.get(modality, 0)))
    ]
    while pool:
        if not ordered and "a_roll_fx" in pool:
            choice = "a_roll_fx"
        else:
            choice = next(
                (
                    modality
                    for modality in pool
                    if not ordered
                    or (
                        modality != ordered[-1]
                        and (
                            modality != "broll_image"
                            or len(ordered) < 2
                            or ordered[-2] != "broll_image"
                        )
                    )
                ),
                pool[0],
            )
        ordered.append(choice)
        pool.remove(choice)
    return ordered


def _cycled_sequence(
    rng: random.Random,
    pool: Sequence[str],
    count: int,
    *,
    avoid_first: str | None = None,
) -> list[str]:
    items = [str(item) for item in pool if str(item).strip()]
    if not items or count <= 0:
        return []
    result: list[str] = []
    previous = avoid_first
    guard = 0
    while len(result) < count and guard < count + 64:
        guard += 1
        deck = list(dict.fromkeys(items))
        rng.shuffle(deck)
        if previous is not None and deck and deck[0] == previous:
            swap_index = next(
                (index for index in range(1, len(deck)) if deck[index] != previous),
                None,
            )
            if swap_index is not None:
                deck[0], deck[swap_index] = deck[swap_index], deck[0]
        for item in deck:
            if item == previous and len(deck) > 1:
                continue
            result.append(item)
            previous = item
            if len(result) >= count:
                break
    if len(result) < count:
        while len(result) < count:
            choice = next((item for item in items if item != previous), items[0])
            result.append(choice)
            previous = choice
    return result[:count]


def _shuffle_template_cycle(
    rng: random.Random,
    count: int,
) -> list[str]:
    templates = list(DYNAMIC_MOGRAPH_TEMPLATES)
    rng.shuffle(templates)
    result = _cycled_sequence(rng, templates, count)
    if count >= 2 and len(set(result)) < 2:
        result[1] = next(
            template for template in templates if template != result[0]
        )
    return result


def _place_mographs(
    blocks: list[dict[str, Any]],
    rng: random.Random,
) -> None:
    if not blocks:
        return
    template_sequence = _shuffle_template_cycle(rng, max(1, len(blocks)))
    template_index = 0
    first = blocks[0]
    total_duration = float(blocks[-1]["end_sec"])
    first_duration = min(
        DYNAMIC_MOGRAPH_MAX_DURATION_SEC,
        first["duration_sec"],
    )
    if first_duration >= DYNAMIC_MOGRAPH_MIN_DURATION_SEC - _EPS:
        chosen_duration = (
            DYNAMIC_MOGRAPH_MIN_DURATION_SEC
            if (
                total_duration < 20.0
                or first_duration <= DYNAMIC_MOGRAPH_MIN_DURATION_SEC + _EPS
            )
            else round(
                rng.uniform(DYNAMIC_MOGRAPH_MIN_DURATION_SEC, first_duration),
                3,
            )
        )
        template = template_sequence[template_index]
        template_index += 1
        first.update(
            {
                "mograph_template": template,
                "mograph_start_sec": round(first["start_sec"], 6),
                "mograph_end_sec": round(first["start_sec"] + chosen_duration, 6),
                "mograph_dock": "bottom" if template == "lower_third" else "top_right",
                "mograph_safe_area": True,
            }
        )
    previous_start = first["start_sec"] if first.get("mograph_template") else None
    previous_template = first.get("mograph_template")
    used_last_index = 0 if previous_start is not None else -1
    while previous_start is not None:
        window_low = previous_start + DYNAMIC_MOGRAPH_MIN_SPACING_SEC - _EPS
        window_high = previous_start + DYNAMIC_MOGRAPH_MAX_SPACING_SEC + _EPS
        candidates = [
            index
            for index in range(used_last_index + 1, len(blocks))
            if window_low <= blocks[index]["start_sec"] <= window_high
            and blocks[index]["duration_sec"]
            >= DYNAMIC_MOGRAPH_MIN_DURATION_SEC - _EPS
        ]
        if not candidates:
            break
        chosen_index = rng.choice(candidates)
        block = blocks[chosen_index]
        max_duration = min(
            DYNAMIC_MOGRAPH_MAX_DURATION_SEC,
            block["duration_sec"],
        )
        chosen_duration = (
            DYNAMIC_MOGRAPH_MIN_DURATION_SEC
            if max_duration <= DYNAMIC_MOGRAPH_MIN_DURATION_SEC + _EPS
            else round(
                rng.uniform(DYNAMIC_MOGRAPH_MIN_DURATION_SEC, max_duration),
                3,
            )
        )
        template = template_sequence[template_index % len(template_sequence)]
        if template == previous_template:
            template = next(
                (
                    candidate
                    for candidate in DYNAMIC_MOGRAPH_TEMPLATES
                    if candidate != previous_template
                ),
                template,
            )
        template_index += 1
        block.update(
            {
                "mograph_template": template,
                "mograph_start_sec": round(block["start_sec"], 6),
                "mograph_end_sec": round(block["start_sec"] + chosen_duration, 6),
                "mograph_dock": "bottom" if template == "lower_third" else "top_right",
                "mograph_safe_area": True,
            }
        )
        previous_start = block["start_sec"]
        previous_template = template
        used_last_index = chosen_index


def _pip_target_count(broll_count: int) -> int:
    if broll_count <= 0:
        return 0
    if broll_count < 4:
        return 1 if broll_count == 2 else 0
    lower = max(1, int(math.ceil(DYNAMIC_PIP_MIN_FRACTION * broll_count)))
    upper = max(lower, int(math.floor(DYNAMIC_PIP_MAX_FRACTION * broll_count)))
    target = int(round(0.30 * broll_count))
    return max(lower, min(upper, target))


def _assign_pip(
    blocks: list[dict[str, Any]],
    rng: random.Random,
) -> None:
    broll_indexes = [
        index
        for index, block in enumerate(blocks)
        if block["modality"] in {"broll_video", "broll_image"}
    ]
    target = _pip_target_count(len(broll_indexes))
    if target <= 0:
        return
    candidates = [
        index
        for index in broll_indexes
        if blocks[index].get("mograph_template") is None
        and blocks[index]["duration_sec"] >= DYNAMIC_MIN_BLOCK_SEC - _EPS
    ]
    if not candidates:
        return
    target = min(target, len(candidates))
    selected = sorted(rng.sample(candidates, target))
    corners = ["top_right", "top_left"]
    rng.shuffle(corners)
    for position, index in enumerate(selected):
        blocks[index]["pip_narrator"] = True
        blocks[index]["pip_corner"] = corners[position % len(corners)]


def _align_short_dynamic_durations(
    durations: list[float],
    *,
    total: float,
    speech: Sequence[tuple[float, float, str]],
    low: float,
    high: float,
) -> list[float]:
    """Keep a captionable speech window in tiny 2-block dynamic plans."""
    if len(durations) != 2 or total >= 20.0 or not speech:
        return durations
    boundaries = sorted(
        {
            round(float(value), 6)
            for _start, end, _text in speech
            for value in (_start, end)
            if low - 1e-4 <= float(value) <= high + 1e-4
        }
    )
    for boundary in boundaries:
        first = round(boundary, 6)
        second = round(total - boundary, 6)
        if (
            first < low - 1e-4
            or first > high + 1e-4
            or second < low - 1e-4
            or second > high + 1e-4
            or abs(first - second) < 0.6 - 1e-4
        ):
            continue
        if not any(
            float(start) >= DYNAMIC_MOGRAPH_MIN_DURATION_SEC + 0.05
            and float(end) <= boundary - 0.05
            and float(end) - float(start) >= 2.2
            for start, end, _text in speech
        ):
            continue
        return [first, second]
    return durations


def plan_dynamic_visual_blocks(
    total_duration: float,
    speech_segments: Sequence[Any] = (),
    seed: int = 42,
    min_period_s: float = 4.0,
    max_period_s: float = 8.0,
) -> list[DynamicVisualBlock]:
    """Plan deterministic 4s..8s non-uniform blocks for the dynamic format."""
    total = _clean_seconds(total_duration)
    low = _clean_seconds(min_period_s)
    high = _clean_seconds(max_period_s)
    if not math.isfinite(total) or total < DYNAMIC_MIN_DURATION_SEC - _EPS:
        raise ValueError(
            "long_dynamic_ready_16x9 requires total_duration >= 4.0s "
            f"(got {total:.3f}s)"
        )
    if not math.isfinite(low) or not math.isfinite(high) or low <= 0.0 or high < low:
        raise ValueError(
            f"invalid dynamic period bounds: min={min_period_s} max={max_period_s}"
        )
    if total < low - _EPS:
        raise ValueError(
            "long_dynamic_ready_16x9 requires total_duration >= 4.0s "
            f"(got {total:.3f}s)"
        )
    rng = random.Random(int(seed))
    speech = _normalize_speech_segments(speech_segments)
    durations = _plan_durations(total, low, high, rng)
    durations = _align_short_dynamic_durations(
        durations,
        total=total,
        speech=speech,
        low=low,
        high=high,
    )
    modalities = _plan_modalities(len(durations), rng)

    blocks: list[dict[str, Any]] = []
    cursor = 0.0
    for index, duration in enumerate(durations):
        start = round(cursor, 6)
        end = round(total if index == len(durations) - 1 else start + duration, 6)
        cursor = end
        blocks.append(
            {
                "index": index,
                "block_id": f"dyn_{index + 1:03d}",
                "start_sec": start,
                "end_sec": end,
                "duration_sec": round(end - start, 6),
                "modality": modalities[index],
                "camera_fx": None,
                "transition_in": "cut",
                "transition_out": "cut",
                "ken_burns": None,
                "pip_narrator": False,
                "pip_corner": None,
                "mograph_template": None,
                "mograph_start_sec": None,
                "mograph_end_sec": None,
                "mograph_dock": "bottom",
                "mograph_safe_area": True,
                "speech_text": _speech_text_for_window(speech, start, end),
            }
        )

    a_roll_indexes = [
        index
        for index, block in enumerate(blocks)
        if block["modality"] == "a_roll_fx"
    ]
    fx_values = _cycled_sequence(rng, DYNAMIC_A_ROLL_EFFECTS, len(a_roll_indexes))
    for index, effect in zip(a_roll_indexes, fx_values, strict=False):
        blocks[index]["camera_fx"] = effect

    broll_indexes = [
        index
        for index, block in enumerate(blocks)
        if block["modality"] in {"broll_video", "broll_image"}
    ]
    transition_in = _cycled_sequence(rng, DYNAMIC_TRANSITIONS, len(broll_indexes))
    transition_out = _cycled_sequence(rng, DYNAMIC_TRANSITIONS, len(broll_indexes))
    ken_burns = _cycled_sequence(rng, DYNAMIC_KEN_BURNS, len(broll_indexes))
    for position, index in enumerate(broll_indexes):
        blocks[index]["transition_in"] = transition_in[position]
        blocks[index]["transition_out"] = transition_out[position]
        blocks[index]["ken_burns"] = ken_burns[position]

    _place_mographs(blocks, rng)
    _assign_pip(blocks, rng)

    return [
        DynamicVisualBlock(
            index=int(block["index"]),
            block_id=str(block["block_id"]),
            start_sec=float(block["start_sec"]),
            end_sec=float(block["end_sec"]),
            modality=str(block["modality"]),
            camera_fx=block["camera_fx"],
            transition_in=str(block["transition_in"]),
            transition_out=str(block["transition_out"]),
            ken_burns=block["ken_burns"],
            pip_narrator=bool(block["pip_narrator"]),
            pip_corner=block["pip_corner"],
            mograph_template=block["mograph_template"],
            mograph_start_sec=(
                float(block["mograph_start_sec"])
                if block["mograph_start_sec"] is not None
                else None
            ),
            mograph_end_sec=(
                float(block["mograph_end_sec"])
                if block["mograph_end_sec"] is not None
                else None
            ),
            mograph_dock=str(block["mograph_dock"]),
            mograph_safe_area=bool(block["mograph_safe_area"]),
            speech_text=str(block["speech_text"]),
        )
        for block in blocks
    ]


def dynamic_visual_metrics(
    blocks: Sequence[DynamicVisualBlock],
    total_duration: float,
) -> dict[str, Any]:
    """Compute validation metrics for a dynamic visual block plan."""
    total = float(total_duration)
    durations = [block.duration_sec for block in blocks]
    broll_blocks = [
        block
        for block in blocks
        if block.modality in {"broll_video", "broll_image"}
    ]
    mograph_blocks = [block for block in blocks if block.has_mograph]
    mograph_starts = sorted(
        float(block.mograph_start_sec)
        for block in mograph_blocks
        if block.mograph_start_sec is not None
    )
    mograph_spacings = [
        round(mograph_starts[index] - mograph_starts[index - 1], 6)
        for index in range(1, len(mograph_starts))
    ]
    pip_blocks = [block for block in broll_blocks if block.pip_narrator]
    fx_values = [
        str(block.camera_fx)
        for block in blocks
        if block.modality == "a_roll_fx" and block.camera_fx
    ]
    transitions = [
        transition
        for block in broll_blocks
        for transition in (block.transition_in, block.transition_out)
    ]
    ken_burns = [
        str(block.ken_burns)
        for block in broll_blocks
        if block.ken_burns
    ]
    modality_counts = {
        modality: sum(1 for block in blocks if block.modality == modality)
        for modality in DYNAMIC_BASE_MODALITIES
    }
    return {
        "format_id": DYNAMIC_FORMAT_ID,
        "total_duration_sec": round(total, 6),
        "block_count": len(blocks),
        "durations": [round(value, 6) for value in durations],
        "duration_min_sec": round(min(durations), 6) if durations else 0.0,
        "duration_max_sec": round(max(durations), 6) if durations else 0.0,
        "duration_stdev_sec": (
            round(statistics.pstdev(durations), 6) if len(durations) >= 2 else 0.0
        ),
        "modality_counts": modality_counts,
        "modalidades": sorted(
            modality for modality, count in modality_counts.items() if count > 0
        ),
        "a_roll_fx_sequence": fx_values,
        "transitions": transitions,
        "transition_unique": sorted(set(transitions)),
        "ken_burns_sequence": ken_burns,
        "ken_burns_unique": sorted(set(ken_burns)),
        "broll_count": len(broll_blocks),
        "pip_count": len(pip_blocks),
        "pip_fraction": (
            round(len(pip_blocks) / len(broll_blocks), 6)
            if broll_blocks
            else 0.0
        ),
        "mograph_count": len(mograph_blocks),
        "mograph_templates": [block.mograph_template for block in mograph_blocks],
        "mograph_durations": [
            round(block.mograph_duration_sec, 6) for block in mograph_blocks
        ],
        "mograph_spacings": mograph_spacings,
        "mograph_spacing_stdev_sec": (
            round(statistics.pstdev(mograph_spacings), 6)
            if len(mograph_spacings) >= 2
            else 0.0
        ),
        "has_all_modalities": all(count > 0 for count in modality_counts.values()),
        "has_mograph": bool(mograph_blocks),
        "has_subtitles": True,
    }


def validate_dynamic_visual_blocks(
    blocks: Sequence[DynamicVisualBlock],
    total_duration: float,
    *,
    min_period_s: float = DYNAMIC_MIN_BLOCK_SEC,
    max_period_s: float = DYNAMIC_MAX_BLOCK_SEC,
) -> list[str]:
    """Return fail-closed invariant issues for a dynamic visual plan."""
    issues: list[str] = []
    total = float(total_duration)
    if total < DYNAMIC_MIN_DURATION_SEC - _EPS:
        issues.append("total_duration_below_4s")
    if not blocks:
        issues.append("blocks_empty")
        return issues
    if abs(float(blocks[0].start_sec)) > _EPS:
        issues.append("first_block_not_zero")
    if str(blocks[0].modality) != "a_roll_fx":
        issues.append("first_block_not_a_roll_fx")
    if abs(float(blocks[-1].end_sec) - total) > 1e-4:
        issues.append("last_block_end_mismatch")
    previous_end = 0.0
    for index, block in enumerate(blocks):
        if block.index != index:
            issues.append(f"block_index_mismatch:{index}")
        if abs(float(block.start_sec) - previous_end) > 1e-4:
            issues.append(f"timeline_gap_or_overlap:{index}")
        previous_end = float(block.end_sec)
        duration = block.duration_sec
        if duration < min_period_s - 1e-4 or duration > max_period_s + 1e-4:
            issues.append(f"block_duration_out_of_range:{index}:{duration:.3f}")
        if block.modality not in DYNAMIC_BASE_MODALITIES:
            issues.append(f"invalid_modality:{index}")
        if block.modality == "a_roll_fx":
            if block.camera_fx not in DYNAMIC_A_ROLL_EFFECTS:
                issues.append(f"invalid_camera_fx:{index}:{block.camera_fx}")
        if block.modality in {"broll_video", "broll_image"}:
            if block.transition_in not in DYNAMIC_TRANSITIONS:
                issues.append(f"invalid_transition_in:{index}")
            if block.transition_out not in DYNAMIC_TRANSITIONS:
                issues.append(f"invalid_transition_out:{index}")
            if block.ken_burns not in DYNAMIC_KEN_BURNS:
                issues.append(f"invalid_ken_burns:{index}:{block.ken_burns}")
        if block.pip_narrator:
            if block.modality not in {"broll_video", "broll_image"}:
                issues.append(f"pip_on_non_broll:{index}")
            if duration < DYNAMIC_MIN_BLOCK_SEC - 1e-4:
                issues.append(f"pip_dwell_too_short:{index}")
            if block.has_mograph:
                issues.append(f"pip_overlaps_mograph:{index}")
        if block.has_mograph:
            if block.mograph_template not in DYNAMIC_MOGRAPH_TEMPLATES:
                issues.append(f"invalid_mograph_template:{index}")
            if block.mograph_start_sec is None or block.mograph_end_sec is None:
                issues.append(f"mograph_window_missing:{index}")
            else:
                mograph_duration = block.mograph_duration_sec
                if (
                    mograph_duration < DYNAMIC_MOGRAPH_MIN_DURATION_SEC - 1e-4
                    or mograph_duration > DYNAMIC_MOGRAPH_MAX_DURATION_SEC + 1e-4
                ):
                    issues.append(f"mograph_duration_out_of_range:{index}")
                if (
                    block.mograph_start_sec < block.start_sec - 1e-4
                    or block.mograph_end_sec > block.end_sec + 1e-4
                ):
                    issues.append(f"mograph_outside_block:{index}")
            if not block.mograph_safe_area:
                issues.append(f"mograph_safe_area_missing:{index}")

    durations = [block.duration_sec for block in blocks]
    if len(durations) >= 2 and any(
        abs(durations[index] - durations[index - 1])
        < DYNAMIC_MIN_NEIGHBOR_DELTA_SEC - 1e-3
        for index in range(1, len(durations))
    ):
        issues.append("adjacent_duration_delta_below_0_6s")
    if total >= 60.0 and len(durations) >= 2:
        if statistics.pstdev(durations) < DYNAMIC_MIN_STDEV_SEC - 1e-3:
            issues.append("duration_stdev_below_0_85s")
    if _has_rigid_periodic_repetition(durations):
        issues.append("rigid_periodic_durations")

    modality_sequence = [block.modality for block in blocks]
    if len(modality_sequence) >= 3:
        if any(
            modality_sequence[index]
            == modality_sequence[index - 1]
            == modality_sequence[index - 2]
            for index in range(2, len(modality_sequence))
        ):
            issues.append("modality_run_exceeds_2")
        for index in range(1, len(modality_sequence)):
            if (
                modality_sequence[index]
                == modality_sequence[index - 1]
                == "broll_image"
            ):
                issues.append("broll_image_repeated_consecutively")
                break
        if _is_periodic_sequence(modality_sequence):
            issues.append("modality_fixed_cycle")
        if len(blocks) >= 6 and not all(
            modality in modality_sequence for modality in DYNAMIC_BASE_MODALITIES
        ):
            issues.append("missing_base_modality")

    fx_values = [
        block.camera_fx
        for block in blocks
        if block.modality == "a_roll_fx"
    ]
    if any(
        fx_values[index] == fx_values[index - 1]
        for index in range(1, len(fx_values))
    ):
        issues.append("camera_fx_consecutive_repeat")

    broll_blocks = [
        block
        for block in blocks
        if block.modality in {"broll_video", "broll_image"}
    ]
    if len(broll_blocks) >= 2:
        if len({block.ken_burns for block in broll_blocks}) < 2:
            issues.append("ken_burns_not_varied")
        if any(
            broll_blocks[index].ken_burns == broll_blocks[index - 1].ken_burns
            for index in range(1, len(broll_blocks))
        ):
            issues.append("ken_burns_consecutive_repeat")
        if len({block.transition_in for block in broll_blocks}) < 2:
            issues.append("transition_in_not_varied")
        if len({block.transition_out for block in broll_blocks}) < 2:
            issues.append("transition_out_not_varied")
    if len(broll_blocks) >= 4:
        pip_count = sum(1 for block in broll_blocks if block.pip_narrator)
        fraction = pip_count / float(len(broll_blocks))
        if (
            fraction < DYNAMIC_PIP_MIN_FRACTION - 1e-3
            or fraction > DYNAMIC_PIP_MAX_FRACTION + 1e-3
        ):
            issues.append(f"pip_fraction_out_of_range:{fraction:.3f}")

    mograph_blocks = [block for block in blocks if block.has_mograph]
    if len(mograph_blocks) >= 2:
        starts = [
            float(block.mograph_start_sec)
            for block in mograph_blocks
            if block.mograph_start_sec is not None
        ]
        spacings = [
            starts[index] - starts[index - 1]
            for index in range(1, len(starts))
        ]
        if any(
            spacing < DYNAMIC_MOGRAPH_MIN_SPACING_SEC - 1e-3
            or spacing > DYNAMIC_MOGRAPH_MAX_SPACING_SEC + 1e-3
            for spacing in spacings
        ):
            issues.append("mograph_spacing_out_of_range")
        if len(spacings) >= 2 and len(
            {round(spacing, 3) for spacing in spacings}
        ) < 2:
            issues.append("mograph_spacing_constant")
        if len(spacings) >= 3 and statistics.pstdev(spacings) < 3.0 - 1e-3:
            issues.append("mograph_spacing_not_varied")
        if any(
            mograph_blocks[index].mograph_template
            == mograph_blocks[index - 1].mograph_template
            for index in range(1, len(mograph_blocks))
        ):
            issues.append("mograph_template_consecutive_repeat")
    return issues


__all__ = [
    "DYNAMIC_A_ROLL_EFFECTS",
    "DYNAMIC_BASE_MODALITIES",
    "DYNAMIC_BROLL_PIPELINE_MOTION",
    "DYNAMIC_FORMAT_ID",
    "DYNAMIC_KEN_BURNS",
    "DYNAMIC_MAX_BLOCK_SEC",
    "DYNAMIC_MIN_BLOCK_SEC",
    "DYNAMIC_MOGRAPH_MAX_DURATION_SEC",
    "DYNAMIC_MOGRAPH_MAX_SPACING_SEC",
    "DYNAMIC_MOGRAPH_MIN_DURATION_SEC",
    "DYNAMIC_MOGRAPH_MIN_SPACING_SEC",
    "DYNAMIC_MOGRAPH_TEMPLATES",
    "DYNAMIC_PUBLISHED_NAME",
    "DYNAMIC_TRANSITIONS",
    "DynamicVisualBlock",
    "dynamic_visual_metrics",
    "plan_dynamic_visual_blocks",
    "validate_dynamic_visual_blocks",
]
