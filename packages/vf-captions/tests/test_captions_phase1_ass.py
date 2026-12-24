from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest
from pydantic import ValidationError
from vf_core.contracts import EditedSentence, EditedTranscript, EditedWord

import vf_captions
from vf_captions.ass_writer import (
    dialogue_count,
    escape_ass_text,
    format_ass_time,
    format_srt_time,
    render_ass,
    render_srt,
    validate_ass_file,
    write_captions_files,
)
from vf_captions.chunker import _merge_hyphen_tokens, build_caption_chunks
from vf_captions.models import (
    CaptionRange,
    CaptionWordTiming,
)
from vf_captions.presets import (
    ASS_COLOR_PATTERN,
    PRESETS,
    list_presets,
    preset_fonts_status,
    resolve_preset,
)


def _transcript(
    words: list[tuple[str, float, float]],
    *,
    text: str = "",
    width: int = 1920,
    height: int = 1080,
    duration: float = 10.0,
) -> EditedTranscript:
    edited_words = [
        EditedWord(
            word=word_text,
            edited_start_sec=start,
            edited_end_sec=end,
            source_start_sec=start,
            source_end_sec=end,
        )
        for word_text, start, end in words
    ]
    sentence = EditedSentence(
        id=0,
        edited_start_sec=words[0][1] if words else 0.0,
        edited_end_sec=words[-1][2] if words else duration,
        source_start_sec=words[0][1] if words else 0.0,
        source_end_sec=words[-1][2] if words else duration,
        text=text or " ".join(word for word, _, _ in words),
        words=edited_words,
    )
    return EditedTranscript(
        source_video="/tmp/source.mp4",
        width=width,
        height=height,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=duration,
        sentences=[sentence],
    )


def test_caption_models_and_range_validation() -> None:
    from vf_captions.models import CaptionPlan

    plan = CaptionPlan(width=1920, height=1080)
    assert plan.caption_size == "media"
    assert plan.caption_position == "bottom"
    valid = CaptionRange(start_sec=1.0, end_sec=2.0)
    assert valid.end_sec == 2.0
    with pytest.raises(ValidationError, match="range_invalid_bounds"):
        CaptionRange(start_sec=5.0, end_sec=5.0)
    with pytest.raises(ValidationError, match="range_invalid_bounds"):
        CaptionRange(start_sec=2.0, end_sec=1.0)
    with pytest.raises(ValidationError):
        CaptionRange(start_sec=0.0, end_sec=1.0, unexpected=True)
    with pytest.raises(ValidationError):
        CaptionWordTiming(
            text="x",
            start_sec=-1.0,
            end_sec=0.0,
        )


def test_presets_exact_values_and_auto() -> None:
    assert len(PRESETS) == 6
    assert len(list_presets("16:9")) == 12
    assert len(list_presets("9:16")) == 12
    assert {preset.orientation for preset in list_presets("all")} == {
        "16:9",
        "9:16",
    }
    assert len(list_presets("all", include_legacy=True)) == 30
    for preset in PRESETS.values():
        assert re.fullmatch(ASS_COLOR_PATTERN, preset.primary_ass_color)
        assert re.fullmatch(ASS_COLOR_PATTERN, preset.active_ass_color)
        assert re.fullmatch(ASS_COLOR_PATTERN, preset.outline_ass_color)
        assert re.fullmatch(ASS_COLOR_PATTERN, preset.back_ass_color)

    bold = PRESETS["yt_bold_karaoke"]
    assert (bold.font_name, bold.font_size) == ("Arial", 66)
    assert bold.uppercase is True and bold.bold is True
    assert bold.active_ass_color == "&H0000E5FF"
    assert bold.max_words_per_line == 4
    assert bold.max_lines == 1

    short = PRESETS["short_opus_yellow"]
    assert (short.width, short.height, short.margin_v) == (
        1080,
        1920,
        480,
    )
    assert short.active_ass_color == "&H0000E5FF"

    box = PRESETS["yt_minimal_box"]
    assert box.back_ass_color == "&H80000000"
    assert box.border_style == 3

    assert resolve_preset("auto", 1920, 1080).name == "editorial_gold"
    assert resolve_preset("auto", 1080, 1920).name == "opus_punch"
    assert resolve_preset("yt_clean", 1080, 1920).name == "yt_clean"
    assert resolve_preset("short_opus_yellow", 1920, 1080).name == ("short_opus_yellow")
    with pytest.raises(ValueError, match="unknown_caption_preset"):
        resolve_preset("missing", 1920, 1080)

    status = preset_fonts_status()
    assert "Arial" in status
    assert "Segoe UI" in status
    assert "Impact" in status
    assert "Bahnschrift" in status
    assert "Calibri" in status
    assert "Consolas" in status
    assert all(isinstance(value, bool) for value in status.values())


def test_captions_do_not_import_vf_cut() -> None:
    source_dir = Path(vf_captions.__file__).parent
    for path in sorted(source_dir.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            modules: list[str] = []
            if isinstance(node, ast.Import):
                modules = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                modules = [node.module]
            for module in modules:
                assert module != "vf_cut"
                assert not module.startswith("vf_cut.")


def test_range_selectivity_and_preset_override() -> None:
    transcript = _transcript(
        [
            ("fora", 0.0, 0.5),
            ("dentro", 1.0, 1.5),
            ("tambem", 2.0, 2.5),
            ("fora2", 5.0, 5.5),
        ]
    )
    chunks = build_caption_chunks(
        transcript,
        [CaptionRange(start_sec=0.8, end_sec=2.8)],
        preset="yt_clean",
    )
    words = [word.text for chunk in chunks for word in chunk.words]
    assert words == ["dentro", "tambem"]
    assert all(chunk.preset.name == "yt_clean" for chunk in chunks)

    overridden = build_caption_chunks(
        transcript,
        [
            CaptionRange(
                start_sec=0.0,
                end_sec=0.8,
                preset="yt_clean",
            ),
            CaptionRange(
                start_sec=1.0,
                end_sec=2.8,
                preset="short_clean_white",
            ),
        ],
        preset="yt_bold_karaoke",
    )
    preset_names = {chunk.preset.name for chunk in overridden}
    assert preset_names == {"yt_clean", "short_clean_white"}
    overridden_words = {word.text for chunk in overridden for word in chunk.words}
    assert overridden_words == {"fora", "dentro", "tambem"}


def _dialogue_rows(ass_text: str) -> list[list[str]]:
    return [line.split(",", 9) for line in ass_text.splitlines() if line.startswith("Dialogue:")]


def _ass_seconds(value: str) -> float:
    hours, minutes, seconds = value.split(":")
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


def test_generate_warns_when_primary_font_falls_back(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from test_captions_styles_and_smart import (
        _pipeline_case,
        _transcript_from_texts,
    )
    from vf_captions import presets as presets_module
    from vf_captions.pipeline import generate_captions_project

    transcript = _transcript_from_texts(
        ["um dois tres quatro cinco seis sete"],
        sentence_sec=3.5,
        duration_sec=10.0,
    )
    job_path = _pipeline_case(tmp_path, transcript, name="fallback-font")
    monkeypatch.setattr(
        presets_module,
        "_installed_font_keys",
        lambda: {"arial"},
    )
    result = generate_captions_project(
        output_dir=tmp_path / "fallback-out",
        job_state_path=job_path,
        caption_mode="full",
        preset="editorial_gold",
    )
    assert not any(
        warning.startswith("caption_font_fallback_used:")
        for warning in result.warnings
    )

    monkeypatch.setattr(
        presets_module,
        "_installed_font_keys",
        lambda: {"segoeui"},
    )
    no_fallback = generate_captions_project(
        output_dir=tmp_path / "no-fallback-out",
        job_state_path=job_path,
        caption_mode="full",
        preset="editorial_gold",
    )
    assert not any(
        warning.startswith("caption_font_fallback_used:")
        for warning in no_fallback.warnings
    )

    monkeypatch.setattr(
        presets_module,
        "_installed_font_keys",
        lambda: set(),
    )
    missing = generate_captions_project(
        output_dir=tmp_path / "missing-font-out",
        job_state_path=job_path,
        caption_mode="full",
        preset="editorial_gold",
    )
    assert any(
        warning.startswith("caption_font_fallback_used:")
        for warning in missing.warnings
    )


def test_active_word_events_are_sequential_and_kdenlive_ready() -> None:
    transcript = _transcript(
        [
            ("um", 0.0, 0.4),
            ("dois", 0.5, 0.9),
            ("tres", 1.0, 1.4),
        ]
    )
    chunks = build_caption_chunks(
        transcript,
        [CaptionRange(start_sec=0.0, end_sec=2.0)],
        preset="yt_clean",
    )
    ass_text = render_ass(chunks, "active_word")
    rows = _dialogue_rows(ass_text)
    assert len(rows) == 3
    assert "[Kdenlive Extradata]" in ass_text
    assert "Style: Default," in ass_text
    assert "Style: yt_clean," in ass_text
    assert "ScaledBorderAndShadow: yes" in ass_text
    assert "ScriptType: v4.00+" in ass_text
    assert "WrapStyle: 0" in ass_text
    assert "DefaultStyles: yt_clean" in ass_text
    assert "PlayResX: 1920" in ass_text
    assert "PlayResY: 1080" in ass_text
    assert "\\c&H0000D7FF&" in ass_text
    for previous, following in zip(rows, rows[1:], strict=False):
        assert _ass_seconds(previous[2]) <= _ass_seconds(following[1])


def test_karaoke_fill_preserves_accents_and_srt() -> None:
    words = [
        ("ação,", 0.0, 0.5),
        ("público,", 0.5, 1.0),
        ("já,", 1.0, 1.5),
        ("órgão,", 1.5, 2.0),
        ("é,", 2.0, 2.5),
        ("à", 2.5, 3.0),
    ]
    transcript = _transcript(words)
    chunks = build_caption_chunks(
        transcript,
        preset="yt_bold_karaoke",
    )
    ass_text = render_ass(chunks, "karaoke_fill")
    rows = _dialogue_rows(ass_text)
    assert len(rows) == len(chunks)
    assert dialogue_count(chunks, "karaoke_fill") == len(chunks)
    assert "\\kf" in ass_text
    assert "AÇÃO," in ass_text
    assert "PÚBLICO," in ass_text
    assert "ÓRGÃO," in ass_text
    assert "Style: yt_bold_karaoke" in ass_text
    srt_text = render_srt(chunks)
    assert "-->" in srt_text
    assert "AÇÃO," in srt_text
    assert "00:00:00,000" in srt_text


def test_escape_and_empty_events(tmp_path: Path) -> None:
    assert escape_ass_text("{chaves}\\x") == "\\{chaves\\}\\\\x"
    transcript = _transcript([("{chaves}", 1.0, 1.5)])
    chunks = build_caption_chunks(transcript, preset="yt_clean")
    ass_text = render_ass(chunks)
    assert "{chaves}" not in ass_text
    assert "\\{chaves\\}" in ass_text

    outside = build_caption_chunks(
        transcript,
        [CaptionRange(start_sec=5.0, end_sec=6.0)],
        preset="yt_clean",
    )
    assert outside == []
    ass_path = tmp_path / "empty.ass"
    srt_path = tmp_path / "empty.srt"
    with pytest.raises(ValueError, match="empty_ass_events"):
        write_captions_files(outside, ass_path, srt_path)
    assert not ass_path.exists()
    assert not srt_path.exists()
    with pytest.raises(ValueError, match="empty_ass_events"):
        render_ass([])


def test_long_timestamps_and_write_validation(tmp_path: Path) -> None:
    assert format_ass_time(3661.25) == "1:01:01.25"
    assert format_srt_time(3661.25) == "01:01:01,250"

    transcript = _transcript([("ok", 0.0, 0.5)])
    chunks = build_caption_chunks(transcript, preset="yt_clean")
    ass_path = tmp_path / "captions.ass"
    srt_path = tmp_path / "captions.srt"
    written_ass, written_srt = write_captions_files(
        chunks,
        ass_path,
        srt_path,
    )
    assert written_ass == ass_path
    assert written_srt == srt_path
    assert validate_ass_file(ass_path) is True
    raw = ass_path.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf")
    assert b"[Kdenlive Extradata]" in raw

    invalid = tmp_path / "invalid.ass"
    invalid.write_text("[Script Info]\n", encoding="utf-8")
    with pytest.raises(ValueError, match="invalid_ass_file"):
        validate_ass_file(invalid)
    with pytest.raises(ValueError, match="invalid_ass_file"):
        validate_ass_file(tmp_path / "missing.ass")


def test_minimum_word_duration_and_fallback_distribution() -> None:
    transcript = _transcript([("curta", 1.0, 1.0)])
    chunks = build_caption_chunks(transcript, preset="yt_clean")
    word = chunks[0].words[0]
    assert word.end_sec >= word.start_sec + 0.06

    fallback_sentence = EditedSentence(
        id=0,
        edited_start_sec=1.0,
        edited_end_sec=2.0,
        source_start_sec=1.0,
        source_end_sec=2.0,
        text="alfa beta gama",
        words=[],
    )
    fallback = EditedTranscript(
        source_video="/tmp/source.mp4",
        width=1920,
        height=1080,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=3.0,
        sentences=[fallback_sentence],
    )
    fallback_chunks = build_caption_chunks(
        fallback,
        [CaptionRange(start_sec=0.9, end_sec=2.1)],
        preset="yt_clean",
    )
    fallback_words = [word for chunk in fallback_chunks for word in chunk.words]
    assert [word.text for word in fallback_words] == [
        "alfa",
        "beta",
        "gama",
    ]
    assert all(
        left.end_sec <= right.start_sec
        for left, right in zip(
            fallback_words,
            fallback_words[1:],
            strict=False,
        )
    )


def test_installed_font_keys_cached_frozenset(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_captions import presets as presets_module

    fonts_dir = tmp_path / "fonts"
    fonts_dir.mkdir()
    (fonts_dir / "Arial.ttf").write_bytes(b"font")
    scans = {"count": 0}

    def counting_roots() -> list[Path]:
        scans["count"] += 1
        return [fonts_dir]

    monkeypatch.setattr(presets_module, "_font_roots", counting_roots)
    presets_module._installed_font_keys.cache_clear()
    try:
        first = presets_module._installed_font_keys()
        assert isinstance(first, frozenset)
        assert "arial" in first
        assert scans["count"] == 1
        second = presets_module._installed_font_keys()
        assert second is first
        assert scans["count"] == 1
        presets_module._installed_font_keys.cache_clear()
        third = presets_module._installed_font_keys()
        assert third == first
        assert scans["count"] == 2
    finally:
        presets_module._installed_font_keys.cache_clear()


def test_ass_events_centisecond_monotonic() -> None:
    from vf_captions.models import CaptionChunk, CaptionWordTiming

    preset = resolve_preset("editorial_gold", 1920, 1080)
    chunk = CaptionChunk(
        words=[
            CaptionWordTiming(text="aa", start_sec=1.004, end_sec=1.006, line_index=0),
            CaptionWordTiming(text="bb", start_sec=1.006, end_sec=1.009, line_index=0),
        ],
        start_sec=1.004,
        end_sec=1.009,
        preset=preset,
    )
    rows = [
        line.split(",", 9)
        for line in render_ass([chunk]).splitlines()
        if line.startswith("Dialogue:")
    ]
    assert len(rows) == 2

    def _cs(value: str) -> int:
        hours, minutes, seconds = value.split(":")
        return int(round((int(hours) * 3600 + int(minutes) * 60 + float(seconds)) * 100))

    spans = [(_cs(row[1]), _cs(row[2])) for row in rows]
    assert spans[0][1] - spans[0][0] >= 1
    assert spans[1][0] >= spans[0][1]
    assert spans[1][1] - spans[1][0] >= 1


def test_ass_avoid_bottom_overlap_emits_an8_with_highlight() -> None:
    from vf_captions.models import CaptionChunk, CaptionWordTiming

    preset = resolve_preset("editorial_gold", 1920, 1080)
    chunk = CaptionChunk(
        words=[
            CaptionWordTiming(text="aa", start_sec=0.0, end_sec=0.5, line_index=0),
            CaptionWordTiming(text="bb", start_sec=0.5, end_sec=1.0, line_index=0),
        ],
        start_sec=0.0,
        end_sec=1.0,
        preset=preset,
        avoid_bottom_overlap=True,
    )
    document = render_ass([chunk])
    assert "\\an8" in document
    assert "\\c" in document
    assert preset.active_ass_color in document


def test_chunker_splits_on_long_pause() -> None:
    from vf_core.contracts import (
        EditedSentence,
        EditedTranscript,
        EditedWord,
    )

    from vf_captions.chunker import build_caption_chunks

    def _w(word: str, start: float, end: float) -> EditedWord:
        return EditedWord(
            word=word,
            edited_start_sec=start,
            edited_end_sec=end,
            source_start_sec=start,
            source_end_sec=end,
        )

    sentence = EditedSentence(
        id=0,
        edited_start_sec=0.0,
        edited_end_sec=4.0,
        source_start_sec=0.0,
        source_end_sec=4.0,
        text="antes depois",
        words=[_w("antes", 0.0, 0.5), _w("depois", 2.3, 2.8)],
    )
    transcript = EditedTranscript(
        source_video="/tmp/source.mp4",
        width=1920,
        height=1080,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=4.0,
        sentences=[sentence],
    )
    chunks = build_caption_chunks(
        transcript,
        [{"start_sec": 0.0, "end_sec": 4.0}],
        preset="editorial_gold",
        tail_linger_sec=0.0,
    )
    assert len(chunks) == 2
    assert chunks[1].start_sec - chunks[0].end_sec >= 1.5


def test_border_style3_no_scale_zoom() -> None:
    from vf_captions.models import CaptionChunk, CaptionWordTiming
    from vf_captions.presets import PRESETS

    preset = PRESETS["yt_minimal_box"]
    assert preset.border_style == 3
    assert preset.max_lines == 1
    assert preset.outline <= 6.0
    assert preset.active_scale_pct == 100
    chunk = CaptionChunk(
        words=[
            CaptionWordTiming(text="aa", start_sec=0.0, end_sec=0.5, line_index=0),
            CaptionWordTiming(text="bb", start_sec=0.5, end_sec=1.0, line_index=0),
        ],
        start_sec=0.0,
        end_sec=1.0,
        preset=preset,
    )
    import re as _re

    document = render_ass([chunk])
    scales = _re.findall(r"\\fsc[xy](\d+)", document)
    assert scales
    assert all(int(value) <= 100 for value in scales)


def test_apply_size_and_position_scales_and_positions() -> None:
    from vf_captions.presets import apply_size_and_position

    base = resolve_preset("editorial_gold", 1920, 1080)
    assert apply_size_and_position(base) == base
    assert apply_size_and_position(base).name == "editorial_gold"

    media = apply_size_and_position(base, size="media")
    assert media.font_size == round(base.font_size * 1.3)
    assert media.outline == round(min(base.outline * 1.15, 7.0), 2)
    assert media.max_chars_per_line == max(14, round(base.max_chars_per_line / 1.3))
    assert media.max_words_per_line == 4
    assert media.name == "editorial_gold_media_bottom"

    portrait = resolve_preset("editorial_gold", 1080, 1920)
    grande = apply_size_and_position(portrait, size="grande")
    assert grande.font_size == round(portrait.font_size * 1.6)
    assert grande.outline == round(min(portrait.outline * 1.30, 7.0), 2)
    assert grande.max_words_per_line == 2
    assert grande.name == "editorial_gold_grande_bottom"

    lower = apply_size_and_position(base, position="lower_third")
    assert lower.alignment == 2
    assert lower.margin_v == int(round(base.height * 0.22))
    assert lower.name == "editorial_gold_pequena_lower_third"
    assert lower.font_size == base.font_size

    center = apply_size_and_position(base, position="center")
    assert center.alignment == 5
    assert center.margin_v == 0

    with pytest.raises(ValueError, match="invalid_caption_size"):
        apply_size_and_position(base, size="enorme")  # type: ignore[arg-type]


def test_render_ass_emits_distinct_styles_per_size() -> None:
    from vf_captions.models import CaptionChunk
    from vf_captions.presets import apply_size_and_position

    base = resolve_preset("editorial_gold", 1920, 1080)
    chunks = []
    for index, size in enumerate(("pequena", "media", "grande")):
        preset = apply_size_and_position(base, size=size)  # type: ignore[arg-type]
        chunks.append(
            CaptionChunk(
                words=[
                    CaptionWordTiming(
                        text=f"w{index}",
                        start_sec=index * 2.0,
                        end_sec=index * 2.0 + 1.0,
                        line_index=0,
                    )
                ],
                start_sec=index * 2.0,
                end_sec=index * 2.0 + 1.0,
                preset=preset,
                caption_size=size,  # type: ignore[arg-type]
                caption_position="bottom",
            )
        )
    document = render_ass(chunks)
    style_lines = [line for line in document.splitlines() if line.startswith("Style:")]
    assert len(style_lines) == 4
    names = {line.split(",", 1)[0].removeprefix("Style: ") for line in style_lines}
    assert names == {
        "Default",
        "editorial_gold",
        "editorial_gold_media_bottom",
        "editorial_gold_grande_bottom",
    }
    dialogue_styles = {
        row.split(",", 9)[3] for row in document.splitlines() if row.startswith("Dialogue:")
    }
    assert dialogue_styles == names - {"Default"}


def test_ass_written_utf8_without_bom(tmp_path: Path) -> None:
    transcript = _transcript([("olá", 0.0, 0.5), ("mundo", 0.6, 1.0)])
    chunks = build_caption_chunks(transcript, preset="yt_clean")
    ass_path = tmp_path / "sem_bom.ass"
    srt_path = tmp_path / "sem_bom.srt"
    write_captions_files(chunks, ass_path, srt_path)
    raw = ass_path.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf")
    text = raw.decode("utf-8")
    assert "Style: Default," in text
    assert "olá" in text


def test_merge_hyphen_tokens_joins_dash_prefixed_word() -> None:
    merged = _merge_hyphen_tokens([("ex", 1.0, 1.2), ("-diretores", 1.2, 1.6)])
    assert merged == [("ex-diretores", 1.0, 1.6)]


def test_merge_hyphen_tokens_keeps_negative_numbers_apart() -> None:
    merged = _merge_hyphen_tokens([("menos", 1.0, 1.2), ("-16", 1.2, 1.6), ("-5%", 1.6, 1.9)])
    assert merged == [
        ("menos", 1.0, 1.2),
        ("-16", 1.2, 1.6),
        ("-5%", 1.6, 1.9),
    ]
