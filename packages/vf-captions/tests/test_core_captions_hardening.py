from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError
from vf_core.contracts import EditedSentence, EditedTranscript, EditedWord

from vf_captions import presets as presets_module
from vf_captions.ass_writer import (
    _active_word_events,
    _karaoke_events,
    _style_line,
    dialogue_count,
    format_ass_time,
    format_srt_time,
    render_ass,
    write_captions_files,
)
from vf_captions.chunker import build_caption_chunks
from vf_captions.models import (
    CaptionChunk,
    CaptionGenerateResult,
    CaptionPlan,
    CaptionRange,
    CaptionWordTiming,
    SmartCaptionMoment,
)
from vf_captions.presets import (
    BrandTheme,
    CaptionStylePreset,
    apply_theme_to_preset,
    resolve_preset,
)
from vf_captions.smart_selector import (
    _candidate_windows,
    select_first_seconds_range,
    select_smart_caption_ranges,
)


def _word(text: str, start: float, end: float) -> EditedWord:
    return EditedWord(
        word=text,
        edited_start_sec=start,
        edited_end_sec=end,
        source_start_sec=start,
        source_end_sec=end,
    )


def _sentence(
    sentence_id: int,
    start: float,
    end: float,
    text: str,
    words: list[tuple[str, float, float]] | None = None,
) -> EditedSentence:
    if words is None:
        tokens = text.split()
        span = (end - start) / max(1, len(tokens))
        normalized_words = [
            (token, start + index * span, start + (index + 1) * span)
            for index, token in enumerate(tokens)
        ]
    else:
        normalized_words = words
    return EditedSentence(
        id=sentence_id,
        edited_start_sec=start,
        edited_end_sec=end,
        source_start_sec=start,
        source_end_sec=end,
        text=text,
        words=[
            _word(text_value, word_start, word_end)
            for text_value, word_start, word_end in normalized_words
        ],
    )


def _transcript(
    sentences: list[EditedSentence],
    *,
    duration: float | None = None,
) -> EditedTranscript:
    if duration is None:
        duration = max(
            (sentence.edited_end_sec for sentence in sentences),
            default=1.0,
        )
    return EditedTranscript(
        source_video="/tmp/source.mp4",
        width=1920,
        height=1080,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=duration,
        sentences=sentences,
    )


def _chunk_for_tests() -> CaptionChunk:
    return CaptionChunk(
        words=[
            CaptionWordTiming(
                text="teste",
                start_sec=0.0,
                end_sec=1.0,
                line_index=0,
            )
        ],
        start_sec=0.0,
        end_sec=1.0,
        preset=resolve_preset("yt_clean", 1920, 1080),
    )


def test_candidate_windows_mid_sentence_retreat_extends_into_next_sentence() -> None:
    transcript = _transcript(
        [
            _sentence(0, 0.0, 2.0, "inicio sem pontuacao"),
            _sentence(1, 2.0, 4.0, "que termina ou"),
            _sentence(2, 4.5, 6.5, "frase fecha agora."),
        ],
        duration=7.0,
    )
    candidates = _candidate_windows(
        transcript,
        hook_window_sec=30.0,
        min_moment_sec=1.0,
        max_moment_sec=8.5,
    )
    assert any(
        candidate.start_sec == 0.0
        and candidate.end_sec == 6.5
        and candidate.text.endswith("frase fecha agora.")
        for candidate in candidates
    )


@pytest.mark.parametrize(
    "kwargs",
    [
        {"min_gap_sec": float("inf")},
        {"min_gap_sec": float("nan")},
        {"min_gap_sec": -1.0},
        {"max_moment_sec": float("nan")},
        {"max_moment_sec": float("inf")},
        {"min_moment_sec": 0.0},
        {"min_moment_sec": 4.0, "max_moment_sec": 2.0},
        {"hook_window_sec": float("nan")},
        {"hook_window_sec": -1.0},
        {"max_coverage_ratio": float("nan")},
        {"max_coverage_ratio": -0.1},
        {"captions_window_sec": float("nan")},
        {"captions_window_sec": 0.0},
        {"captions_per_minute": float("nan")},
        {"captions_per_minute": float("inf")},
        {"captions_per_minute": -1.0},
    ],
)
def test_smart_selector_rejects_nonfinite_and_invalid_bounds(
    kwargs: dict[str, object],
) -> None:
    transcript = _transcript(
        [_sentence(0, 0.0, 4.0, "frase completa aqui.")],
    )
    with pytest.raises(ValueError, match="invalid_smart_params"):
        select_smart_caption_ranges(transcript, **kwargs)


def test_first_seconds_rejects_nan_and_negative_grace() -> None:
    transcript = _transcript(
        [_sentence(0, 0.0, 4.0, "frase completa aqui.")],
    )
    for first_seconds in (float("nan"), float("inf"), 0.0, -1.0):
        with pytest.raises(ValueError, match="invalid_first_seconds"):
            select_first_seconds_range(
                transcript,
                first_seconds=first_seconds,
            )
    for grace in (float("nan"), float("inf"), -0.1):
        with pytest.raises(ValueError, match="invalid_sentence_grace"):
            select_first_seconds_range(
                transcript,
                sentence_grace_sec=grace,
            )
    selected = select_first_seconds_range(transcript, first_seconds=30.0)
    assert selected and selected[0].end_sec > 0.0


def test_models_and_presets_reject_nan_and_infinity() -> None:
    preset = resolve_preset("yt_clean", 1920, 1080)
    invalid_payloads = [
        lambda: CaptionRange(start_sec=0.0, end_sec=float("inf")),
        lambda: CaptionRange(start_sec=float("nan"), end_sec=1.0),
        lambda: SmartCaptionMoment(
            start_sec=0.0,
            end_sec=1.0,
            score=float("nan"),
        ),
        lambda: CaptionWordTiming(
            text="x",
            start_sec=0.0,
            end_sec=float("inf"),
        ),
        lambda: CaptionChunk(
            words=[
                CaptionWordTiming(
                    text="x",
                    start_sec=0.0,
                    end_sec=float("inf"),
                )
            ],
            start_sec=0.0,
            end_sec=1.0,
            preset=preset,
        ),
        lambda: CaptionPlan(
            width=1920,
            height=1080,
            tail_linger_sec=float("nan"),
        ),
        lambda: CaptionGenerateResult(
            effective_tail_linger_sec=float("inf"),
        ),
        lambda: CaptionStylePreset(
            name="invalid",
            orientation="16:9",
            width=1920,
            height=1080,
            font_name="Arial",
            font_size=50,
            primary_ass_color="&H00FFFFFF",
            active_ass_color="&H0000D7FF",
            outline=float("nan"),
        ),
        lambda: CaptionStylePreset(
            name="invalid",
            orientation="16:9",
            width=1920,
            height=1080,
            font_name="Arial",
            font_size=50,
            primary_ass_color="&H00FFFFFF",
            active_ass_color="&H0000D7FF",
            shadow=float("inf"),
        ),
    ]
    for payload_factory in invalid_payloads:
        with pytest.raises(ValidationError):
            payload_factory()


def test_ass_writer_rejects_unknown_highlight_mode_and_nonfinite_times(
    tmp_path: Path,
) -> None:
    chunk = _chunk_for_tests()
    bad_mode: Any = "glow"
    with pytest.raises(ValueError, match="invalid_highlight_mode"):
        render_ass([chunk], highlight_mode=bad_mode)
    with pytest.raises(ValueError, match="invalid_highlight_mode"):
        dialogue_count([chunk], bad_mode)
    with pytest.raises(ValueError, match="invalid_highlight_mode"):
        write_captions_files(
            [chunk],
            tmp_path / "bad.ass",
            tmp_path / "bad.srt",
            highlight_mode=bad_mode,
        )
    assert not (tmp_path / "bad.ass").exists()
    for bad_gap in (float("nan"), float("inf"), -0.1):
        with pytest.raises(ValueError, match="invalid_bridge_gap"):
            render_ass([chunk], bridge_gap_sec=bad_gap)
        with pytest.raises(ValueError, match="invalid_bridge_gap"):
            _active_word_events([chunk], bridge_gap_sec=bad_gap)
        with pytest.raises(ValueError, match="invalid_bridge_gap"):
            _karaoke_events([chunk], bridge_gap_sec=bad_gap)
    for bad_time in (float("nan"), float("inf"), float("-inf")):
        with pytest.raises(ValueError, match="invalid_timestamp"):
            format_ass_time(bad_time)
        with pytest.raises(ValueError, match="invalid_timestamp"):
            format_srt_time(bad_time)


def test_ass_style_line_sanitizes_font_delimiters() -> None:
    theme = BrandTheme(
        name="unsafe",
        accent_color="#112233",
        secondary_color="#445566",
        caption_font="Arial,20\nDialogue: hacked",
        caption_active_hex="#FF0000",
    )
    themed = apply_theme_to_preset(
        resolve_preset("yt_clean", 1920, 1080),
        theme,
    )
    assert themed.font_fallbacks[0] == "Arial 20 Dialogue: hacked"
    assert "\n" not in themed.font_fallbacks[0]
    chunk = _chunk_for_tests().model_copy(update={"preset": themed})
    document = render_ass([chunk], "active_word")
    style_lines = [
        line for line in document.splitlines() if line.startswith("Style:")
    ]
    assert len(style_lines) == 2
    for line in style_lines:
        assert len(line.split(",")) == 23
    assert not any(
        line.startswith("Dialogue: hacked")
        for line in document.splitlines()
    )
    unsafe_style = _style_line(
        chunk,
        "active_word",
        style_name="bad,style\r\nDialogue: hacked",
    )
    assert "\n" not in unsafe_style
    assert "\r" not in unsafe_style
    assert len(unsafe_style.split(",")) == 23


def test_presets_font_scan_handles_empty_localappdata_and_oserror(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(presets_module.sys, "platform", "win32")
    monkeypatch.setenv("WINDIR", "C:/Windows")
    monkeypatch.setenv("LOCALAPPDATA", "")
    roots = presets_module._font_roots()
    assert roots == [Path("C:/Windows") / "Fonts"]
    monkeypatch.setenv("LOCALAPPDATA", "   ")
    assert presets_module._font_roots() == [Path("C:/Windows") / "Fonts"]
    monkeypatch.setenv("LOCALAPPDATA", "C:/Users/test/AppData/Local")
    roots = presets_module._font_roots()
    assert Path("C:/Users/test/AppData/Local") / "Microsoft/Windows/Fonts" in roots

    denied = tmp_path / "denied"
    denied.mkdir()
    allowed = tmp_path / "allowed"
    allowed.mkdir()
    (allowed / "Minha Fonte.ttf").write_bytes(b"font")
    monkeypatch.setattr(
        presets_module,
        "_font_roots",
        lambda: [denied, allowed],
    )
    original_rglob = Path.rglob

    def flaky_rglob(self: Path, pattern: str):
        if self == denied:
            raise PermissionError("denied")
        return original_rglob(self, pattern)

    monkeypatch.setattr(Path, "rglob", flaky_rglob)
    presets_module._installed_font_keys.cache_clear()
    try:
        keys = presets_module._installed_font_keys()
        assert "minhafonte" in keys
    finally:
        presets_module._installed_font_keys.cache_clear()


def test_chunker_rejects_invalid_params_and_handles_unsorted_sentences() -> None:
    transcript = _transcript(
        [
            _sentence(10, 10.0, 12.0, "depois", [("depois", 10.0, 11.0)]),
            _sentence(0, 0.0, 2.0, "antes", [("antes", 0.0, 1.0)]),
        ],
        duration=13.0,
    )
    invalid_params = (
        {"tail_linger_sec": float("nan")},
        {"tail_linger_sec": float("inf")},
        {"tail_linger_sec": -0.1},
        {"min_last_word_sec": float("nan")},
        {"min_last_word_sec": -0.1},
        {"max_sentence_tail_expand_sec": float("inf")},
        {"max_sentence_tail_expand_sec": -0.1},
        {"max_words_per_line": -1},
        {"max_lines": -1},
    )
    for kwargs in invalid_params:
        with pytest.raises(ValueError, match="invalid_chunker_params"):
            build_caption_chunks(transcript, **kwargs)

    chunks = build_caption_chunks(
        transcript,
        [CaptionRange(start_sec=0.0, end_sec=13.0)],
        preset="yt_clean",
        tail_linger_sec=0.0,
    )
    words = [word for chunk in chunks for word in chunk.words]
    assert [word.text for word in words] == ["antes", "depois"]
    assert words[0].start_sec == 0.0
    assert words[1].start_sec == 10.0
    assert all(word.end_sec >= word.start_sec for word in words)
    assert [chunk.start_sec for chunk in chunks] == sorted(
        chunk.start_sec for chunk in chunks
    )
