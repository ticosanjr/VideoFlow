"""Kdenlive 26.08.2-native ASS writer and SRT sidecar."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Literal

from vf_core.workspace import write_text_atomic

from . import __version__
from .models import CaptionChunk, CaptionWordTiming
from .presets import resolve_installed_font

HighlightMode = Literal["active_word", "karaoke_fill"]


def escape_ass_text(text: str) -> str:
    """Escape ASS control characters and literal line breaks."""
    escaped = (
        text.replace("\\", "\\\\")
        .replace("{", "\\{")
        .replace("}", "\\}")
    )
    return (
        escaped.replace("\r\n", " ")
        .replace("\r", " ")
        .replace("\n", " ")
    )


def format_ass_time(seconds: float) -> str:
    total_cs = int(round(max(0.0, seconds) * 100.0))
    hours, remainder = divmod(total_cs, 360_000)
    minutes, remainder = divmod(remainder, 6_000)
    secs, centis = divmod(remainder, 100)
    return f"{hours}:{minutes:02d}:{secs:02d}.{centis:02d}"


def format_srt_time(seconds: float) -> str:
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
    """Snap event edges to whole centiseconds, strictly monotonic.

    Guarantees ``start_cs >= prev_end_cs`` and
    ``end_cs >= start_cs + 1`` for every consecutive pair, so no
    zero-length or overlapping Dialogue survives float rounding.
    """
    quantized: list[tuple[float, float, str, str]] = []
    prev_end_cs = 0
    for start, end, style, text in events:
        start_cs = max(int(round(start * 100)), prev_end_cs)
        end_cs = max(int(round(end * 100)), start_cs + 1)
        quantized.append((start_cs / 100, end_cs / 100, style, text))
        prev_end_cs = end_cs
    return quantized

def _bridge_chunk_ranges(
    events_cs: list[list],
    ranges: list[tuple[int, int]],
    bridge_gap_cs: int,
) -> None:
    """Extend previous chunk tails across small gaps (zero blink)."""
    for (_, prev_last), (next_first, _) in zip(
        ranges, ranges[1:], strict=False
    ):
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
            raw_start = (
                float(chunk.start_sec)
                if index == 0
                else float(active.start_sec)
            )
            cs = max(int(round(raw_start * 100)), last_end_cs)
            if index > 0:
                cs = max(cs, starts_cs[-1] + 1)
            starts_cs.append(cs)
        gap_before = (
            starts_cs[0] - prev_chunk_end_cs if chunk_index > 0 else None
        )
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
                end_cs = max(
                    int(round(raw_end * 100)), start_cs + 1
                )
            rendered_lines: list[str] = []
            for line in lines:
                parts: list[str] = []
                for word in line:
                    text = _rendered_word(word, chunk)
                    if word is active:
                        color = chunk.preset.active_ass_color
                        scale = chunk.preset.active_scale_pct
                        if chunk.preset.border_style == 3:
                            parts.append(
                                f"{{\\c{color}&\\fscx100\\fscy100\\b1}}{text}"
                            )
                        elif animate and chunk.preset.animate_pop:
                            pop = min(scale + 2, 108)
                            parts.append(
                                f"{{\\c{color}&\\fscx100\\fscy100"
                                f"\\t(0,70,\\fscx{pop}\\fscy{pop})"
                                f"\\t(70,170,\\fscx{scale}\\fscy{scale})}}"
                                f"{text}"
                            )
                        else:
                            parts.append(
                                f"{{\\c{color}&\\fscx{scale}\\fscy{scale}}}"
                                f"{text}"
                            )
                    else:
                        color = chunk.preset.primary_ass_color
                        parts.append(
                            f"{{\\c{color}&\\fscx100\\fscy100}}{text}"
                        )
                rendered_lines.append(" ".join(parts))
            event_text = "\\N".join(rendered_lines)
            if (
                index == 0
                and isolated
                and animate
                and chunk.preset.animate_pop
            ):
                event_text = "{\\fad(50,30)}" + event_text
            if chunk.avoid_bottom_overlap:
                event_text = "{\\an8}" + event_text
            events_cs.append(
                [start_cs, end_cs, chunk.preset.name, event_text]
            )
            last_end_cs = end_cs
        ranges.append((first_event, len(events_cs) - 1))
        prev_chunk_end_cs = events_cs[-1][1]
    _bridge_chunk_ranges(events_cs, ranges, bridge_gap_cs)
    events = [
        (item[0] / 100, item[1] / 100, item[2], item[3])
        for item in events_cs
    ]
    return _quantize_events(events)


def _karaoke_events(
    chunks: Sequence[CaptionChunk],
    animate: bool = True,
    *,
    bridge_gap_sec: float = 0.40,
) -> list[tuple[float, float, str, str]]:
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
                    int(
                        round(
                            (word.end_sec - word.start_sec) * 100
                        )
                    ),
                )
                parts.append(
                    f"{{\\kf{centis}}}{_rendered_word(word, chunk)}"
                )
            lines.append(" ".join(parts))
        event_text = "\\N".join(lines)
        start_cs = max(
            int(round(float(chunk.start_sec) * 100)), last_end_cs
        )
        gap_before = (
            start_cs - prev_chunk_end_cs if chunk_index > 0 else None
        )
        isolated = gap_before is None or gap_before > bridge_gap_cs
        if isolated and animate and chunk.preset.animate_pop:
            event_text = "{\\fad(50,30)}" + event_text
        if chunk.avoid_bottom_overlap:
            event_text = "{\\an8}" + event_text
        raw_end = max(
            float(chunk.end_sec), float(chunk.start_sec) + 0.01
        )
        end_cs = max(int(round(raw_end * 100)), start_cs + 1)
        index = len(events_cs)
        events_cs.append(
            [start_cs, end_cs, chunk.preset.name, event_text]
        )
        ranges.append((index, index))
        last_end_cs = end_cs
        prev_chunk_end_cs = end_cs
    _bridge_chunk_ranges(events_cs, ranges, bridge_gap_cs)
    events = [
        (item[0] / 100, item[1] / 100, item[2], item[3])
        for item in events_cs
    ]
    return _quantize_events(events)


def dialogue_count(
    chunks: Sequence[CaptionChunk],
    highlight_mode: HighlightMode = "active_word",
) -> int:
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
    if highlight_mode == "karaoke_fill":
        primary = preset.active_ass_color
        secondary = preset.primary_ass_color
    else:
        primary = preset.primary_ass_color
        secondary = preset.primary_ass_color
    bold = "-1" if preset.bold else "0"
    font_name = resolve_installed_font(preset)
    return (
        f"Style: {style_name or preset.name},{font_name},"
        f"{preset.font_size},"

        f"{primary},{secondary},{preset.outline_ass_color},"
        f"{preset.back_ass_color},"
        f"{bold},0,0,0,100,100,0,0,{preset.border_style},"
        f"{preset.outline},{preset.shadow},{preset.alignment},"
        f"{preset.margin_l},{preset.margin_r},{preset.margin_v},1"
    )


def render_ass(
    chunks: Sequence[CaptionChunk],
    highlight_mode: HighlightMode = "active_word",
    animate: bool = True,
    *,
    bridge_gap_sec: float = 0.40,
) -> str:
    if not chunks:
        raise ValueError("empty_ass_events")
    if highlight_mode == "karaoke_fill":
        events = _karaoke_events(
            chunks, animate=animate, bridge_gap_sec=bridge_gap_sec
        )
    else:
        events = _active_word_events(
            chunks, animate=animate, bridge_gap_sec=bridge_gap_sec
        )
    if not events:
        raise ValueError("empty_ass_events")
    presets: list[CaptionChunk] = []
    seen: set[str] = set()
    for chunk in chunks:
        if chunk.preset.name not in seen:
            seen.add(chunk.preset.name)
            presets.append(chunk)
    canvas = chunks[0].preset
    style_lines = [
        _style_line(chunk, highlight_mode) for chunk in presets
    ]
    # Kdenlive 26.08.2 SubtitleModel requires a native ``Default``
    # style; clone the first preset when none is named Default.
    if "Default" not in seen:
        style_lines.insert(
            0,
            _style_line(
                presets[0], highlight_mode, style_name="Default"
            ),
        )
    styles = "\n".join(style_lines)
    default_styles = ",".join(chunk.preset.name for chunk in presets)
    dialogues = "\n".join(
        f"Dialogue: 0,{format_ass_time(start)},{format_ass_time(end)},"
        f"{style},,0,0,0,,{text}"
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
            (
                "Format: Layer, Start, End, Style, Name, MarginL, "
                "MarginR, MarginV, Effect, Text"
            ),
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
            " ".join(
                word.text.upper() if chunk.preset.uppercase else word.text
                for word in line
            )
            for line in _line_groups(chunk)
        ]
        blocks.append(
            "\n".join(
                [
                    str(index),
                    (
                        f"{format_srt_time(chunk.start_sec)} --> "
                        f"{format_srt_time(chunk.end_sec)}"
                    ),
                    "\n".join(lines),
                    "",
                ]
            )
        )
    return "\n".join(blocks)


def _atomic_write(path: Path, text: str) -> None:
    write_text_atomic(Path(path), text)


def write_captions_files(
    chunks: Sequence[CaptionChunk],
    ass_path: Path,
    srt_path: Path,
    *,
    highlight_mode: HighlightMode = "active_word",
    animate: bool = True,
) -> tuple[Path, Path]:
    if not chunks:
        raise ValueError("empty_ass_events")
    ass_text = render_ass(chunks, highlight_mode, animate=animate)
    srt_text = render_srt(chunks)
    _atomic_write(Path(ass_path), ass_text)
    _atomic_write(Path(srt_path), srt_text)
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
    if not any(
        line.startswith("Dialogue:")
        for line in text.splitlines()
    ):
        raise ValueError("empty_ass_events")
    return True
