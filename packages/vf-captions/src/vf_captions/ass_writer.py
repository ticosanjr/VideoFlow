"""Kdenlive 26.08.2-native ASS writer and SRT sidecar."""

from __future__ import annotations

import math
from collections.abc import Sequence
from pathlib import Path
from typing import Literal

from vf_core.workspace import write_text_atomic

from . import __version__
from .models import CaptionChunk, CaptionWordTiming
from .presets import (
    _sanitize_ass_field,
    apply_safe_area,
    resolve_installed_font,
)

HighlightMode = Literal["active_word", "karaoke_fill"]


def _validate_highlight_mode(highlight_mode: str) -> None:
    if highlight_mode not in ("active_word", "karaoke_fill"):
        raise ValueError("invalid_highlight_mode")


def _validate_bridge_gap(bridge_gap_sec: float) -> None:
    value = float(bridge_gap_sec)
    if not math.isfinite(value) or value < 0.0:
        raise ValueError("invalid_bridge_gap")


def escape_ass_text(text: str) -> str:
    """Escape ASS control characters and literal line breaks."""
    escaped = text.replace("\\", "\\\\").replace("{", "\\{").replace("}", "\\}")
    return escaped.replace("\r\n", " ").replace("\r", " ").replace("\n", " ")


def format_ass_time(seconds: float) -> str:
    if not math.isfinite(float(seconds)):
        raise ValueError("invalid_timestamp")
    total_cs = int(round(max(0.0, seconds) * 100.0))
    hours, remainder = divmod(total_cs, 360_000)
    minutes, remainder = divmod(remainder, 6_000)
    secs, centis = divmod(remainder, 100)
    return f"{hours}:{minutes:02d}:{secs:02d}.{centis:02d}"


def format_srt_time(seconds: float) -> str:
    if not math.isfinite(float(seconds)):
        raise ValueError("invalid_timestamp")
    total_ms = int(round(max(0.0, seconds) * 1000.0))
    hours, remainder = divmod(total_ms, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    secs, millis = divmod(remainder, 1_000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"


def _rendered_word(
    word: CaptionWordTiming,
    chunk: CaptionChunk,
) -> str:
    text = word.text.upper() if chunk.preset.uppercase else word.text
    return escape_ass_text(text)


def _line_groups(
    chunk: CaptionChunk,
) -> list[list[CaptionWordTiming]]:
    groups: dict[int, list[CaptionWordTiming]] = {}
    for word in chunk.words:
        groups.setdefault(word.line_index, []).append(word)
    return [groups[index] for index in sorted(groups)]


def _quantize_events(
    events: list[tuple[float, float, str, str]],
) -> list[tuple[float, float, str, str]]:
    """Snap event edges to whole centiseconds with zero overlap.

    Events are sorted strictly by ``start_sec``. Every event keeps
    ``end_cs >= start_cs + 1`` and ``prev.end_cs <= next.start_cs``,
    clamping overlaps at the next start without creating zero-length
    Dialogue entries.
    """
    ordered = sorted(
        events,
        key=lambda item: (float(item[0]), float(item[1])),
    )
    quantized_cs: list[list[object]] = []
    for start, end, style, text in ordered:
        start_cs = max(0, int(round(float(start) * 100.0)))
        end_cs = max(int(round(float(end) * 100.0)), start_cs + 1)
        quantized_cs.append([start_cs, end_cs, style, text])
    for index in range(1, len(quantized_cs)):
        previous_start = int(quantized_cs[index - 1][0])
        start_cs = int(quantized_cs[index][0])
        if start_cs <= previous_start:
            start_cs = previous_start + 1
            quantized_cs[index][0] = start_cs
            quantized_cs[index][1] = max(int(quantized_cs[index][1]), start_cs + 1)
    for index in range(len(quantized_cs) - 1):
        current = quantized_cs[index]
        following_start = int(quantized_cs[index + 1][0])
        if int(current[1]) > following_start:
            current[1] = following_start
    return [
        (int(item[0]) / 100.0, int(item[1]) / 100.0, str(item[2]), str(item[3]))
        for item in quantized_cs
    ]


def _bridge_chunk_ranges(
    events_cs: list[list],
    ranges: list[tuple[int, int]],
    bridge_gap_cs: int,
) -> None:
    """Extend previous chunk tails across small gaps (zero blink)."""
    for (_, prev_last), (next_first, _) in zip(ranges, ranges[1:], strict=False):
        gap = events_cs[next_first][0] - events_cs[prev_last][1]
        if 0 < gap <= bridge_gap_cs:
            events_cs[prev_last][1] = events_cs[next_first][0]


def _active_word_events(
    chunks: Sequence[CaptionChunk],
    animate: bool = True,
    *,
    bridge_gap_sec: float = 0.40,
) -> list[tuple[float, float, str, str]]:
    """Word events with exact centisecond contiguity inside chunks.

    ``end_cs[i] == start_cs[i+1]`` for every intra-chunk pair, and
    ``\fad`` is emitted only on the first event of an isolated
    block (silence > bridge gap before it) — never on continuous
    transitions, which pulse opacity and made captions blink.
    """
    _validate_bridge_gap(bridge_gap_sec)
    bridge_gap_cs = max(0, int(round(float(bridge_gap_sec) * 100)))
    events_cs: list[list] = []
    ranges: list[tuple[int, int]] = []
    last_end_cs = 0
    prev_chunk_end_cs = 0
    for chunk_index, chunk in enumerate(chunks):
        if not chunk.words:
            continue
        lines = _line_groups(chunk)
        starts_cs: list[int] = []
        for index, active in enumerate(chunk.words):
            raw_start = float(chunk.start_sec) if index == 0 else float(active.start_sec)
            cs = max(int(round(raw_start * 100)), last_end_cs)
            if index > 0:
                cs = max(cs, starts_cs[-1] + 1)
            starts_cs.append(cs)
        gap_before = starts_cs[0] - prev_chunk_end_cs if chunk_index > 0 else None
        isolated = gap_before is None or gap_before > bridge_gap_cs
        first_event = len(events_cs)
        for index, active in enumerate(chunk.words):
            start_cs = starts_cs[index]
            if index + 1 < len(chunk.words):
                end_cs = starts_cs[index + 1]
            else:
                raw_end = min(
                    float(chunk.end_sec),
                    float(active.end_sec) + 0.12,
                )
                end_cs = max(int(round(raw_end * 100)), start_cs + 1)
            rendered_lines: list[str] = []
            for line in lines:
                parts: list[str] = []
                for word in line:
                    text = _rendered_word(word, chunk)
                    if word is active:
                        color = chunk.preset.active_ass_color
                        scale = chunk.preset.active_scale_pct
                        if chunk.preset.border_style == 3:
                            parts.append(f"{{\\c{color}&\\fscx100\\fscy100\\b1}}{text}")
                        elif animate and chunk.preset.animate_pop:
                            pop = min(scale + 2, 108)
                            parts.append(
                                f"{{\\c{color}&\\fscx100\\fscy100"
                                f"\\t(0,70,\\fscx{pop}\\fscy{pop})"
                                f"\\t(70,170,\\fscx{scale}\\fscy{scale})}}"
                                f"{text}"
                            )
                        else:
                            parts.append(f"{{\\c{color}&\\fscx{scale}\\fscy{scale}}}{text}")
                    else:
                        color = chunk.preset.primary_ass_color
                        parts.append(f"{{\\c{color}&\\fscx100\\fscy100}}{text}")
                rendered_lines.append(" ".join(parts))
            event_text = "\\N".join(rendered_lines)
            if index == 0 and isolated and animate and chunk.preset.animate_pop:
                event_text = "{\\fad(50,30)}" + event_text
            if chunk.avoid_bottom_overlap:
                event_text = "{\\an8}" + event_text
            events_cs.append([start_cs, end_cs, chunk.preset.name, event_text])
            last_end_cs = end_cs
        ranges.append((first_event, len(events_cs) - 1))
        prev_chunk_end_cs = events_cs[-1][1]
    _bridge_chunk_ranges(events_cs, ranges, bridge_gap_cs)
    events = [(item[0] / 100, item[1] / 100, item[2], item[3]) for item in events_cs]
    return _quantize_events(events)


def _karaoke_events(
    chunks: Sequence[CaptionChunk],
    animate: bool = True,
    *,
    bridge_gap_sec: float = 0.40,
) -> list[tuple[float, float, str, str]]:
    _validate_bridge_gap(bridge_gap_sec)
    bridge_gap_cs = max(0, int(round(float(bridge_gap_sec) * 100)))
    events_cs: list[list] = []
    ranges: list[tuple[int, int]] = []
    last_end_cs = 0
    prev_chunk_end_cs = 0
    for chunk_index, chunk in enumerate(chunks):
        lines: list[str] = []
        for line in _line_groups(chunk):
            parts: list[str] = []
            for word in line:
                centis = max(
                    1,
                    int(round((word.end_sec - word.start_sec) * 100)),
                )
                parts.append(f"{{\\kf{centis}}}{_rendered_word(word, chunk)}")
            lines.append(" ".join(parts))
        event_text = "\\N".join(lines)
        start_cs = max(int(round(float(chunk.start_sec) * 100)), last_end_cs)
        gap_before = start_cs - prev_chunk_end_cs if chunk_index > 0 else None
        isolated = gap_before is None or gap_before > bridge_gap_cs
        if isolated and animate and chunk.preset.animate_pop:
            event_text = "{\\fad(50,30)}" + event_text
        if chunk.avoid_bottom_overlap:
            event_text = "{\\an8}" + event_text
        raw_end = max(float(chunk.end_sec), float(chunk.start_sec) + 0.01)
        end_cs = max(int(round(raw_end * 100)), start_cs + 1)
        index = len(events_cs)
        events_cs.append([start_cs, end_cs, chunk.preset.name, event_text])
        ranges.append((index, index))
        last_end_cs = end_cs
        prev_chunk_end_cs = end_cs
    _bridge_chunk_ranges(events_cs, ranges, bridge_gap_cs)
    events = [(item[0] / 100, item[1] / 100, item[2], item[3]) for item in events_cs]
    return _quantize_events(events)


def dialogue_count(
    chunks: Sequence[CaptionChunk],
    highlight_mode: HighlightMode = "active_word",
) -> int:
    _validate_highlight_mode(highlight_mode)
    if not chunks:
        return 0
    if highlight_mode == "karaoke_fill":
        return len(chunks)
    return sum(len(chunk.words) for chunk in chunks)


def _style_line(
    chunk: CaptionChunk,
    highlight_mode: HighlightMode,
    *,
    style_name: str | None = None,
) -> str:
    preset = chunk.preset
    safe_preset = apply_safe_area(preset)
    if highlight_mode == "karaoke_fill":
        primary = preset.active_ass_color
        secondary = preset.primary_ass_color
    else:
        primary = preset.primary_ass_color
        secondary = preset.primary_ass_color
    bold = "-1" if preset.bold else "0"
    font_name = _sanitize_ass_field(
        resolve_installed_font(preset),
        fallback="Arial",
    )
    safe_style_name = _sanitize_ass_field(
        style_name or preset.name,
        fallback="Default",
    )
    return (
        f"Style: {safe_style_name},{font_name},"
        f"{preset.font_size},"
        f"{primary},{secondary},{preset.outline_ass_color},"
        f"{preset.back_ass_color},"
        f"{bold},0,0,0,100,100,0,0,{preset.border_style},"
        f"{preset.outline},{preset.shadow},{preset.alignment},"
        f"{safe_preset.margin_l},{safe_preset.margin_r},"
        f"{safe_preset.margin_v},1"
    )


def render_ass(
    chunks: Sequence[CaptionChunk],
    highlight_mode: HighlightMode = "active_word",
    animate: bool = True,
    *,
    bridge_gap_sec: float = 0.40,
) -> str:
    _validate_highlight_mode(highlight_mode)
    _validate_bridge_gap(bridge_gap_sec)
    if not chunks:
        raise ValueError("empty_ass_events")
    if highlight_mode == "karaoke_fill":
        events = _karaoke_events(chunks, animate=animate, bridge_gap_sec=bridge_gap_sec)
    else:
        events = _active_word_events(chunks, animate=animate, bridge_gap_sec=bridge_gap_sec)
    if not events:
        raise ValueError("empty_ass_events")
    presets: list[CaptionChunk] = []
    seen: set[str] = set()
    for chunk in chunks:
        if chunk.preset.name not in seen:
            seen.add(chunk.preset.name)
            presets.append(chunk)
    canvas = chunks[0].preset
    style_lines = [_style_line(chunk, highlight_mode) for chunk in presets]
    # Kdenlive 26.08.2 SubtitleModel requires a native ``Default``
    # style; clone the first preset when none is named Default.
    if "Default" not in seen:
        style_lines.insert(
            0,
            _style_line(presets[0], highlight_mode, style_name="Default"),
        )
    styles = "\n".join(style_lines)
    default_styles = ",".join(chunk.preset.name for chunk in presets)
    dialogues = "\n".join(
        f"Dialogue: 0,{format_ass_time(start)},{format_ass_time(end)},{style},,0,0,0,,{text}"
        for start, end, style, text in events
    )
    return "\n".join(
        [
            "[Script Info]",
            f"; Script generated by vf-captions {__version__}",
            f"LayoutResX: {canvas.width}",
            f"LayoutResY: {canvas.height}",
            f"PlayResX: {canvas.width}",
            f"PlayResY: {canvas.height}",
            "ScaledBorderAndShadow: yes",
            "ScriptType: v4.00+",
            "WrapStyle: 0",
            "YCbCr Matrix: None",
            "",
            "[Kdenlive Extradata]",
            "MaxLayer: 0",
            f"DefaultStyles: {default_styles}",
            "",
            "[V4+ Styles]",
            (
                "Format: Name, Fontname, Fontsize, PrimaryColour, "
                "SecondaryColour, OutlineColour, BackColour, Bold, "
                "Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, "
                "Angle, BorderStyle, Outline, Shadow, Alignment, "
                "MarginL, MarginR, MarginV, Encoding"
            ),
            styles,
            "",
            "[Events]",
            ("Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"),
            dialogues,
            "",
        ]
    )


def render_srt(chunks: Sequence[CaptionChunk]) -> str:
    if not chunks:
        raise ValueError("empty_ass_events")
    blocks: list[str] = []
    for index, chunk in enumerate(chunks, start=1):
        lines = [
            " ".join(word.text.upper() if chunk.preset.uppercase else word.text for word in line)
            for line in _line_groups(chunk)
        ]
        blocks.append(
            "\n".join(
                [
                    str(index),
                    (f"{format_srt_time(chunk.start_sec)} --> {format_srt_time(chunk.end_sec)}"),
                    "\n".join(lines),
                    "",
                ]
            )
        )
    return "\n".join(blocks)


def write_captions_files(
    chunks: Sequence[CaptionChunk],
    ass_path: Path,
    srt_path: Path,
    *,
    highlight_mode: HighlightMode = "active_word",
    animate: bool = True,
) -> tuple[Path, Path]:
    _validate_highlight_mode(highlight_mode)
    if not chunks:
        raise ValueError("empty_ass_events")
    ass_text = render_ass(chunks, highlight_mode, animate=animate)
    srt_text = render_srt(chunks)
    write_text_atomic(Path(ass_path), ass_text)
    write_text_atomic(Path(srt_path), srt_text)
    validate_ass_file(Path(ass_path))
    return Path(ass_path), Path(srt_path)


def validate_ass_file(path: Path) -> bool:
    try:
        text = Path(path).read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise ValueError("invalid_ass_file") from exc
    required = (
        "[Script Info]",
        "[Kdenlive Extradata]",
        "[V4+ Styles]",
        "[Events]",
        "PlayResX:",
        "PlayResY:",
    )
    for marker in required:
        if marker not in text:
            raise ValueError("invalid_ass_file")
    if not any(line.startswith("Dialogue:") for line in text.splitlines()):
        raise ValueError("empty_ass_events")
    return True
