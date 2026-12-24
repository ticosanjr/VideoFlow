from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from pydantic import ValidationError
from vf_core.contracts import (
    EditedSentence,
    EditedTranscript,
    EditedWord,
    JobState,
    read_json_model,
    write_json_atomic,
)
from vf_core.envelope import BaseTimeline
from vf_core.kdenlive import (
    KdenliveAsset,
    KdenliveClipItem,
    KdenliveProfile,
    KdenliveTrackSpec,
)
from vf_core.themes import load_brand_theme

from vf_captions import presets
from vf_captions.ass_writer import render_ass
from vf_captions.chunker import build_caption_chunks
from vf_captions.models import CaptionPlan, SmartCaptionMoment
from vf_captions.pipeline import generate_captions_project
from vf_captions.presets import (
    ASS_COLOR_PATTERN,
    DEFAULT_STYLE_ROTATION,
    ELEGANT_PRESETS,
    PRESETS,
    apply_theme_to_preset,
    list_presets,
    resolve_installed_font,
    resolve_preset,
)
from vf_captions.smart_selector import (
    _candidate_windows,
    _ends_complete_sentence,
    _ends_with_blocked_token,
    _ends_with_dangling_token,
    select_first_seconds_range,
    select_smart_caption_ranges,
)

_STYLE_CONTRACT: dict[str, dict[str, object]] = {
    "editorial_gold": {
        "font_name": "Segoe UI",
        "bold": True,
        "uppercase": False,
        "primary": "&H00F8FAFC",
        "active": "&H004FBFEE",
        "outline_color": "&H00141414",
        "back_color": "&H00000000",
        "border_style": 1,
        "outline": 2.4,
        "shadow": 1.5,
        "active_scale": 104,
        "variants": {
            "16:9": (58, 5, 2, 36, 78),
            "9:16": (74, 3, 2, 20, 480),
        },
    },
    "opus_punch": {
        "font_name": "Impact",
        "bold": False,
        "uppercase": True,
        "primary": "&H00FFFFFF",
        "active": "&H0000E5FF",
        "outline_color": "&H00000000",
        "back_color": "&H00000000",
        "border_style": 1,
        "outline": 4.2,
        "shadow": 2.2,
        "active_scale": 106,
        "variants": {
            "16:9": (70, 4, 1, 24, 82),
            "9:16": (88, 3, 2, 18, 480),
        },
    },
    "cyber_neon": {
        "font_name": "Bahnschrift",
        "bold": True,
        "uppercase": True,
        "primary": "&H00F0ECE2",
        "active": "&H00F8BD38",
        "outline_color": "&H002A170F",
        "back_color": "&H00000000",
        "border_style": 1,
        "outline": 3.2,
        "shadow": 1.6,
        "active_scale": 106,
        "variants": {
            "16:9": (62, 4, 2, 28, 78),
            "9:16": (78, 3, 2, 18, 480),
        },
    },
    "cinema_pill": {
        "font_name": "Calibri",
        "bold": True,
        "uppercase": False,
        "primary": "&H00FFFFFF",
        "active": "&H0099E86E",
        "outline_color": "&H6614100C",
        "back_color": "&H6614100C",
        "border_style": 3,
        "outline": 6.0,
        "shadow": 0.0,
        "active_scale": 100,
        "variants": {
            "16:9": (54, 6, 1, 40, 74),
            "9:16": (68, 4, 1, 22, 480),
        },
    },
    "mono_terminal": {
        "font_name": "Consolas",
        "bold": True,
        "uppercase": False,
        "primary": "&H00F1E8E2",
        "active": "&H003C78FB",
        "outline_color": "&H5518120B",
        "back_color": "&H5518120B",
        "border_style": 3,
        "outline": 6.0,
        "shadow": 0.0,
        "active_scale": 100,
        "variants": {
            "16:9": (50, 5, 1, 34, 74),
            "9:16": (62, 3, 1, 19, 480),
        },
    },
}

_LONG_TEXTS = [
    "3 erros que ninguém te conta",
    "linha calma do roteiro a",
    "linha calma do roteiro b",
    "linha calma do roteiro c",
    "Atenção: o segredo é este!",
    "linha calma do roteiro d",
    "linha calma do roteiro e",
    "linha calma do roteiro f",
    "linha calma do roteiro g",
    "linha calma do roteiro h",
    "linha calma do roteiro i",
    "linha calma do roteiro j",
    "linha calma do roteiro k",
    "linha calma do roteiro l",
    "linha calma do roteiro m",
    "linha calma do roteiro n",
    "linha calma do roteiro o",
    "linha calma do roteiro p",
    "linha calma do roteiro q",
    "linha calma do roteiro r",
    "linha calma do roteiro s",
    "linha calma do roteiro t",
    "linha calma do roteiro u",
    "linha calma do roteiro v",
    "linha calma do roteiro w",
    "linha calma do roteiro x",
    "linha calma do roteiro y",
    "linha calma do roteiro z",
    "linha calma do roteiro aa",
    "linha calma do roteiro ab",
    "linha calma do roteiro ac",
    "linha calma do roteiro ad",
    "linha calma do roteiro ae",
    "linha calma do roteiro af",
    "linha calma do roteiro ag",
    "linha calma do roteiro ah",
]


def _transcript_from_texts(
    texts: list[str],
    *,
    start_sec: float = 0.0,
    gap_sec: float = 5.0,
    sentence_sec: float = 3.5,
    duration_sec: float = 180.0,
    width: int = 1920,
    height: int = 1080,
) -> EditedTranscript:
    sentences: list[EditedSentence] = []
    for index, text in enumerate(texts):
        start = start_sec + index * gap_sec
        end = start + sentence_sec
        tokens = text.split()
        share = sentence_sec / len(tokens)
        words = [
            EditedWord(
                word=token,
                edited_start_sec=start + position * share,
                edited_end_sec=start + (position + 1) * share,
                source_start_sec=start + position * share,
                source_end_sec=start + (position + 1) * share,
            )
            for position, token in enumerate(tokens)
        ]
        sentences.append(
            EditedSentence(
                id=index,
                edited_start_sec=start,
                edited_end_sec=end,
                source_start_sec=start,
                source_end_sec=end,
                text=text,
                words=words,
            )
        )
    return EditedTranscript(
        source_video="/tmp/source.mp4",
        width=width,
        height=height,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=duration_sec,
        sentences=sentences,
    )


def _word_count(transcript: EditedTranscript) -> int:
    return sum(len(sentence.words) for sentence in transcript.sentences)


def _distance(
    first: SmartCaptionMoment,
    second: SmartCaptionMoment,
) -> float:
    if first.end_sec <= second.start_sec:
        return second.start_sec - first.end_sec
    if second.end_sec <= first.start_sec:
        return first.start_sec - second.end_sec
    return 0.0


def _style_line(ass_text: str, name: str) -> list[str]:
    line = next(item for item in ass_text.splitlines() if item.startswith(f"Style: {name},"))
    return line.split(",")


def _wcag_contrast_from_ass(ass_color_a: str, ass_color_b: str) -> float:
    """Compute WCAG 2.1 contrast from two ASS ``&HAABBGGRR`` colors."""
    def _rgb(raw: str) -> tuple[int, int, int]:
        value = raw.strip().upper().removeprefix("&H")
        if len(value) != 8:
            raise ValueError("invalid_ass_color")
        blue = int(value[2:4], 16)
        green = int(value[4:6], 16)
        red = int(value[6:8], 16)
        return red, green, blue

    def _luminance(rgb: tuple[int, int, int]) -> float:
        def _channel(component: int) -> float:
            normalized = component / 255.0
            if normalized <= 0.03928:
                return normalized / 12.92
            return ((normalized + 0.055) / 1.055) ** 2.4

        red, green, blue = rgb
        return (
            0.2126 * _channel(red)
            + 0.7152 * _channel(green)
            + 0.0722 * _channel(blue)
        )

    lum_a = _luminance(_rgb(ass_color_a))
    lum_b = _luminance(_rgb(ass_color_b))
    lighter = max(lum_a, lum_b)
    darker = min(lum_a, lum_b)
    return (lighter + 0.05) / (darker + 0.05)


_NEW_MODERN_PALETTES: dict[str, dict[str, str]] = {
    "obsidian_amber": {
        "primary": "&H00FCFAF8",
        "active": "&H0024BFFB",
        "outline": "&H00190F0B",
        "back": "&H2E190F0B",
    },
    "royal_electric": {
        "primary": "&H00FFFFFF",
        "active": "&H00F8BD38",
        "outline": "&H002A170F",
        "back": "&H262A170F",
    },
    "emerald_dark": {
        "primary": "&H00FBFAF9",
        "active": "&H0099D334",
        "outline": "&H00162E05",
        "back": "&H2610140A",
    },
    "sunset_coral": {
        "primary": "&H00EBFBFF",
        "active": "&H00658AFF",
        "outline": "&H001E1218",
        "back": "&H291E1218",
    },
    "ivory_editorial": {
        "primary": "&H00271811",
        "active": "&H00AF401E",
        "outline": "&H00F2F7FA",
        "back": "&H19F2F7FA",
    },
    "lavender_night": {
        "primary": "&H00FCFAF8",
        "active": "&H00FDB5C4",
        "outline": "&H001C1113",
        "back": "&H241C1113",
    },
}


def test_new_modern_palettes_wcag_aaa_and_valid_ass(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for name, palette in _NEW_MODERN_PALETTES.items():
        assert name in ELEGANT_PRESETS
        for width, height in ((1920, 1080), (1080, 1920)):
            preset = resolve_preset(name, width, height)
            assert preset.name == name
            assert preset.primary_ass_color == palette["primary"]
            assert preset.active_ass_color == palette["active"]
            assert preset.outline_ass_color == palette["outline"]
            assert preset.back_ass_color == palette["back"]
            assert preset.border_style == 3
            if name == "ivory_editorial":
                assert preset.border_style == 3
            contrast_primary = _wcag_contrast_from_ass(
                preset.primary_ass_color,
                preset.back_ass_color,
            )
            contrast_primary_outline = _wcag_contrast_from_ass(
                preset.primary_ass_color,
                preset.outline_ass_color,
            )
            contrast_active = _wcag_contrast_from_ass(
                preset.active_ass_color,
                preset.back_ass_color,
            )
            contrast_active_outline = _wcag_contrast_from_ass(
                preset.active_ass_color,
                preset.outline_ass_color,
            )
            assert contrast_primary >= 7.0
            assert contrast_primary_outline >= 7.0
            assert contrast_active >= 7.0
            assert contrast_active_outline >= 7.0
            assert 0.0 <= _wcag_contrast_from_ass("&H00000000", "&H00FFFFFF") <= 21.0
            assert _wcag_contrast_from_ass("&H00000000", "&H00FFFFFF") == pytest.approx(21.0)
            transcript = _transcript_from_texts(
                ["teste de contraste"],
                sentence_sec=1.0,
                duration_sec=1.5,
                width=width,
                height=height,
            )
            chunks = build_caption_chunks(
                transcript,
                preset=name,
                width=width,
                height=height,
                tail_linger_sec=0.0,
            )
            ass_text = render_ass(chunks)
            assert "[V4+ Styles]" in ass_text
            assert f"Style: {name}," in ass_text
        # Resolution/unknown preset hints remain backward compatible.
    assert len(list_presets("16:9")) == 18
    assert len(list_presets("9:16")) == 18
    with pytest.raises(ValueError, match="unknown_caption_preset"):
        resolve_preset("nao_existe", 1920, 1080)
    monkeypatch.setattr(presets, "_installed_font_keys", lambda: set())
    for name in _NEW_MODERN_PALETTES:
        preset = resolve_preset(name, 1920, 1080)
        assert resolve_installed_font(preset) in (
            preset.font_name,
            *preset.font_fallbacks,
        )


def test_five_elegant_styles_adapt_to_orientation() -> None:
    assert set(_STYLE_CONTRACT).issubset(ELEGANT_PRESETS)
    transcript = _transcript_from_texts(
        ["teste"],
        sentence_sec=1.0,
        duration_sec=1.5,
    )
    outline_colors = set()
    active_scales = set()
    for name, contract in _STYLE_CONTRACT.items():
        variants = contract["variants"]
        assert isinstance(variants, dict)
        outline_colors.add(str(contract["outline_color"]))
        active_scales.add(int(str(contract["active_scale"])))
        for orientation, variant in variants.items():
            width, height = (1920, 1080) if orientation == "16:9" else (1080, 1920)
            font_size, max_words, max_lines, max_chars, margin_v = variant
            preset = resolve_preset(name, width, height)
            assert preset.orientation == orientation
            assert (preset.width, preset.height) == (width, height)
            assert preset.font_name == contract["font_name"]
            assert preset.bold is contract["bold"]
            assert preset.uppercase is contract["uppercase"]
            assert preset.primary_ass_color == contract["primary"]
            assert preset.active_ass_color == contract["active"]
            assert preset.outline_ass_color == contract["outline_color"]
            assert preset.back_ass_color == contract["back_color"]
            assert preset.border_style == contract["border_style"]
            assert preset.outline == contract["outline"]
            assert preset.shadow == contract["shadow"]
            assert preset.active_scale_pct == contract["active_scale"]
            assert preset.font_size == font_size
            assert preset.max_words_per_line == max_words
            assert preset.max_lines == max_lines
            assert preset.max_chars_per_line == max_chars
            assert preset.margin_v == margin_v
            assert preset.description
            if orientation == "9:16":
                assert preset.margin_v >= 400
            for color in (
                preset.primary_ass_color,
                preset.active_ass_color,
                preset.outline_ass_color,
                preset.back_ass_color,
            ):
                assert re.fullmatch(ASS_COLOR_PATTERN, color)

            chunks = build_caption_chunks(
                transcript,
                preset=name,
                width=width,
                height=height,
                tail_linger_sec=0.0,
            )
            ass_text = render_ass(chunks)
            assert "[V4+ Styles]" in ass_text
            fields = _style_line(ass_text, name)
            assert fields[1] in (
                preset.font_name,
                *preset.font_fallbacks,
            )
            assert int(fields[2]) == font_size
            assert fields[3] == contract["primary"]
            assert fields[4] == contract["primary"]
            assert fields[5] == contract["outline_color"]
            assert fields[6] == contract["back_color"]
            assert fields[7] == ("-1" if contract["bold"] else "0")
            scale = int(str(contract["active_scale"]))
            assert f"\\fscx{scale}\\fscy{scale}" in ass_text
    assert len(outline_colors) == len(_STYLE_CONTRACT)
    # v1.8 caps: border_style=3 -> 100, border_style=1 -> <=106.
    assert active_scales == {100, 104, 106}


def test_legacy_presets_remain_available() -> None:
    assert len(PRESETS) == 6
    for name in PRESETS:
        assert resolve_preset(name, 1920, 1080).name == name
    legacy = list_presets("all", include_legacy=True)
    assert len(legacy) == 42
    assert {preset.name for preset in legacy} >= set(PRESETS)
    assert len(list_presets("16:9")) == 18
    assert len(list_presets("9:16")) == 18
    for preset in list_presets("16:9"):
        assert preset.orientation == "16:9"
    for preset in list_presets("9:16"):
        assert preset.orientation == "9:16"
    with pytest.raises(ValueError, match="unknown_caption_preset"):
        resolve_preset("missing", 1920, 1080)


def test_font_fallback_resolution(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    editorial = resolve_preset("editorial_gold", 1920, 1080)
    cinema = resolve_preset("cinema_pill", 1920, 1080)
    mono = resolve_preset("mono_terminal", 1920, 1080)

    monkeypatch.setattr(
        presets,
        "_installed_font_keys",
        lambda: set(),
    )
    assert resolve_installed_font(editorial) == "Segoe UI"

    monkeypatch.setattr(
        presets,
        "_installed_font_keys",
        lambda: {"arial"},
    )
    assert resolve_installed_font(editorial) == "Arial"

    monkeypatch.setattr(
        presets,
        "_installed_font_keys",
        lambda: {"carlito"},
    )
    assert resolve_installed_font(cinema) == "Calibri"

    monkeypatch.setattr(
        presets,
        "_installed_font_keys",
        lambda: {"liberationmono"},
    )
    assert resolve_installed_font(mono) == "Consolas"


def test_first_seconds_range_contract() -> None:
    transcript = _transcript_from_texts(_LONG_TEXTS)
    ranges = select_first_seconds_range(
        transcript,
        first_seconds=30.0,
    )
    assert len(ranges) == 1
    assert ranges[0].start_sec == 0.0
    assert ranges[0].end_sec == 28.5
    assert ranges[0].preset == ""

    with pytest.raises(ValueError, match="invalid_first_seconds"):
        select_first_seconds_range(transcript, first_seconds=0.0)

    late_only = _transcript_from_texts(
        ["fala tardia"],
        start_sec=40.0,
        duration_sec=60.0,
    )
    assert select_first_seconds_range(late_only) == []

    short = _transcript_from_texts(
        _LONG_TEXTS[:4],
        duration_sec=20.0,
    )
    short_ranges = select_first_seconds_range(short)
    assert short_ranges[0].end_sec == 18.5


def test_smart_selector_hooks_gap_and_coverage() -> None:
    transcript = _transcript_from_texts(_LONG_TEXTS)
    moments = select_smart_caption_ranges(
        transcript,
        hook_window_sec=30.0,
        max_moments=8,
        max_coverage_ratio=0.28,
        min_gap_sec=18.0,
        hook_preset="opus_punch",
        body_preset="editorial_gold",
    )
    assert moments == sorted(moments, key=lambda item: item.start_sec)
    assert len(moments) <= 8
    hooks = [moment for moment in moments if moment.is_hook]
    assert 1 <= len(hooks) <= 2
    assert all(hook.start_sec < 30.0 for hook in hooks)
    assert all(hook.preset == "opus_punch" for hook in hooks)
    assert any(
        "editorial_turn" in hook.signals and "question_or_emphasis" in hook.signals
        for hook in hooks
    )
    for previous, following in zip(moments, moments[1:], strict=False):
        assert previous.end_sec <= following.start_sec
    covered = sum(moment.end_sec - moment.start_sec for moment in moments)
    assert covered / transcript.edited_duration_sec <= 0.28
    body = [moment for moment in moments if not moment.is_hook]
    assert body
    assert all(moment.preset == "editorial_gold" for moment in body)
    for moment in body:
        assert all(_distance(moment, other) >= 18.0 for other in moments if other is not moment)

    auto_moments = select_smart_caption_ranges(
        transcript,
        max_moments=0,
    )
    # max_moments=0 auto-scales: max(6, min(28, 180 // 35)) == 6.
    assert 1 <= len(auto_moments) <= 6
    assert auto_moments == sorted(auto_moments, key=lambda item: item.start_sec)


def _pipeline_case(
    tmp_path: Path,
    transcript: EditedTranscript,
    *,
    name: str,
) -> Path:
    work = tmp_path / name
    work.mkdir(parents=True, exist_ok=True)
    video = work / "source.mp4"
    video.write_bytes(b"fake video for envelope compilation")
    frames = max(
        1,
        int(round(transcript.edited_duration_sec * 30)),
    )
    profile = KdenliveProfile(
        width=transcript.width,
        height=transcript.height,
        fps_num=30,
        fps_den=1,
    )
    asset = KdenliveAsset(
        asset_id="source",
        path=str(video),
        kind="video",
        duration_frames=frames,
        width=transcript.width,
        height=transcript.height,
        fps_num=30,
        fps_den=1,
    )
    clip = KdenliveClipItem(
        asset_id="source",
        timeline_in_frame=0,
        source_in_frame=0,
        duration_frames=frames,
        av_group_key="cut-1",
    )
    base = BaseTimeline(
        source_video=str(video),
        edited_duration_sec=transcript.edited_duration_sec,
        profile=profile,
        assets=[asset],
        tracks=[
            KdenliveTrackSpec(name="A1", kind="audio", clips=[clip]),
            KdenliveTrackSpec(name="V1", kind="video", clips=[clip]),
        ],
    )
    base_path = work / "base_timeline.json"
    write_json_atomic(base_path, base)
    transcript_path = work / "edited_transcript.json"
    write_json_atomic(transcript_path, transcript)
    job = JobState(
        job_id=name,
        project_dir=str(work),
        source_video=str(video),
        base_video="",
        base_timeline_path=str(base_path),
        edited_transcript_path=str(transcript_path),
        completed_stages=["cut"],
        manifests={},
    )
    job_path = work / "job_state.json"
    write_json_atomic(job_path, job)
    return job_path


def test_pipeline_full_first_smart_and_ranges(tmp_path: Path) -> None:
    transcript = _transcript_from_texts(_LONG_TEXTS)
    job_path = _pipeline_case(tmp_path, transcript, name="job")

    full = generate_captions_project(
        output_dir=tmp_path / "full",
        job_state_path=job_path,
        caption_mode="full",
    )
    assert full.caption_mode == "full"
    assert full.selected_moments == []
    assert not list((tmp_path / "full").rglob("*.mp4"))
    full_plan = read_json_model(
        Path(full.caption_plan_path),
        CaptionPlan,
    )
    assert full_plan.caption_mode == "full"
    assert full_plan.selected_moments == []
    assert sum(len(chunk.words) for chunk in full_plan.chunks) == _word_count(transcript)
    assert full_plan.chunks[-1].end_sec <= 178.72 + 1e-6

    first = generate_captions_project(
        output_dir=tmp_path / "first",
        job_state_path=job_path,
        caption_mode="first_30s",
    )
    assert first.caption_mode == "first_30s"
    first_plan = read_json_model(
        Path(first.caption_plan_path),
        CaptionPlan,
    )
    assert sum(len(chunk.words) for chunk in first_plan.chunks) == 31
    assert all(chunk.end_sec <= 28.85 for chunk in first_plan.chunks)

    ranges = generate_captions_project(
        output_dir=tmp_path / "ranges",
        job_state_path=job_path,
        ranges=[{"start_sec": 45.0, "end_sec": 53.5}],
    )
    assert ranges.caption_mode == "ranges"
    ranges_plan = read_json_model(
        Path(ranges.caption_plan_path),
        CaptionPlan,
    )
    assert sum(len(chunk.words) for chunk in ranges_plan.chunks) == 10
    assert all(45.0 <= chunk.start_sec <= 53.5 for chunk in ranges_plan.chunks)

    smart = generate_captions_project(
        output_dir=tmp_path / "smart",
        job_state_path=job_path,
        caption_mode="smart",
        preset="editorial_gold",
        smart_hook_preset="opus_punch",
        smart_max_moments=4,
    )
    assert smart.caption_mode == "smart"
    assert 1 <= len(smart.selected_moments) <= 4
    assert any(moment.is_hook for moment in smart.selected_moments)
    smart_plan = read_json_model(
        Path(smart.caption_plan_path),
        CaptionPlan,
    )
    assert [moment.model_dump() for moment in smart_plan.selected_moments] == [
        moment.model_dump() for moment in smart.selected_moments
    ]
    smart_ass = Path(smart.ass_path).read_text(encoding="utf-8")
    assert "Style: opus_punch_media_bottom," in smart_ass
    assert "Style: editorial_gold_media_bottom," in smart_ass

    with pytest.raises(ValueError, match="missing_caption_ranges"):
        generate_captions_project(
            output_dir=tmp_path / "missing",
            job_state_path=job_path,
            caption_mode="ranges",
        )


def test_pipeline_empty_or_invalid_first_seconds(
    tmp_path: Path,
) -> None:
    late = _transcript_from_texts(
        ["fala tardia"],
        start_sec=40.0,
        duration_sec=60.0,
    )
    job_path = _pipeline_case(tmp_path, late, name="late")
    with pytest.raises(ValueError, match="empty_ass_events"):
        generate_captions_project(
            output_dir=tmp_path / "late-out",
            job_state_path=job_path,
            caption_mode="first_30s",
        )
    with pytest.raises(ValueError, match="invalid_first_seconds"):
        generate_captions_project(
            output_dir=tmp_path / "bad-first",
            job_state_path=job_path,
            caption_mode="first_30s",
            first_seconds=0.0,
        )
    smart = generate_captions_project(
        output_dir=tmp_path / "late-smart",
        job_state_path=job_path,
        caption_mode="smart",
    )
    assert smart.chunk_count > 0
    assert smart.selected_moments
    assert all(not moment.is_hook for moment in smart.selected_moments)


def test_pipeline_short_video_first_and_smart(tmp_path: Path) -> None:
    transcript = _transcript_from_texts(
        _LONG_TEXTS[:4],
        duration_sec=20.0,
    )
    job_path = _pipeline_case(tmp_path, transcript, name="short")

    first = generate_captions_project(
        output_dir=tmp_path / "short-first",
        job_state_path=job_path,
        caption_mode="first_30s",
    )
    assert first.chunk_count > 0
    assert first.caption_mode == "first_30s"

    smart = generate_captions_project(
        output_dir=tmp_path / "short-smart",
        job_state_path=job_path,
        caption_mode="smart",
        smart_hook_preset="opus_punch",
    )
    assert smart.chunk_count > 0
    assert smart.caption_mode == "smart"
    assert smart.selected_moments


def test_smart_moments_never_end_with_dangling_token() -> None:
    transcript = _transcript_from_texts(
        [
            "o Google One Pessoal ou",
            "o plano família vale a pena",
            "segredo importante que você precisa conhecer",
            "respira fundo e continua devagar",
        ],
        gap_sec=5.0,
        sentence_sec=3.5,
        duration_sec=20.0,
    )

    moments = select_smart_caption_ranges(transcript, max_moments=4)

    assert moments
    for moment in moments:
        assert not _ends_with_dangling_token(moment.text)
    assert not any(moment.text.casefold().rstrip().endswith(" ou") for moment in moments)


def test_smart_candidate_extension_and_retreat_close_phrases() -> None:
    extending = _transcript_from_texts(
        [
            "o Google One Pessoal ou",
            "plano família vale a pena",
            "texto calmo continua aqui",
        ],
        gap_sec=2.1,
        sentence_sec=2.0,
        duration_sec=10.0,
    )
    candidates = _candidate_windows(
        extending,
        hook_window_sec=30.0,
        min_moment_sec=2.0,
        max_moment_sec=8.5,
    )
    assert not any(_ends_with_dangling_token(candidate.text) for candidate in candidates)
    assert any(
        candidate.start_sec == 0.0
        and candidate.end_sec == pytest.approx(4.1)
        and candidate.text.endswith("pena")
        for candidate in candidates
    )

    retreating = _transcript_from_texts(
        [
            "frase completa e clara",
            "a frase termina ou",
            "outra frase qualquer aqui",
        ],
        gap_sec=5.0,
        sentence_sec=3.5,
        duration_sec=20.0,
    )
    retreat_candidates = _candidate_windows(
        retreating,
        hook_window_sec=30.0,
        min_moment_sec=2.2,
        max_moment_sec=8.5,
    )
    assert not any(_ends_with_dangling_token(candidate.text) for candidate in retreat_candidates)
    assert any(
        candidate.start_sec == 0.0 and candidate.end_sec == pytest.approx(3.5)
        for candidate in retreat_candidates
    )


def test_smart_auto_scales_coverage_on_long_video() -> None:
    transcript = _transcript_from_texts(
        [f"linha calma numero {index} importante" for index in range(180)],
        gap_sec=5.0,
        sentence_sec=4.5,
        duration_sec=900.0,
    )

    moments = select_smart_caption_ranges(transcript, max_moments=0)

    covered = sum(moment.end_sec - moment.start_sec for moment in moments)
    assert len(moments) <= 25
    assert covered / 900.0 >= 0.10
    assert covered / 900.0 <= 0.28

    explicit = select_smart_caption_ranges(transcript, max_moments=8)
    assert len(explicit) <= 8
    assert explicit


def test_pipeline_range_presets_and_text_corrections(
    tmp_path: Path,
) -> None:
    transcript = _transcript_from_texts(_LONG_TEXTS)
    job_path = _pipeline_case(tmp_path, transcript, name="ranges-job")

    ranges = generate_captions_project(
        output_dir=tmp_path / "ranges-out",
        job_state_path=job_path,
        ranges=[{"start_sec": 45.0, "end_sec": 53.5}],
    )
    assert ranges.range_presets == [{"start_sec": 45.0, "end_sec": 53.5, "preset": ""}]
    assert ranges.reused_cut_alignments == 0
    ranges_plan = read_json_model(
        Path(ranges.caption_plan_path),
        CaptionPlan,
    )
    assert ranges_plan.range_presets == ranges.range_presets

    correction_transcript = _transcript_from_texts(
        ["o team minis chegou hoje"],
        duration_sec=20.0,
    )
    correction_job = _pipeline_case(
        tmp_path,
        correction_transcript,
        name="corr-job",
    )
    corrected = generate_captions_project(
        output_dir=tmp_path / "corr-out",
        job_state_path=correction_job,
        caption_mode="full",
        text_corrections={"team minis": "Gemini"},
    )
    corrected_plan = read_json_model(
        Path(corrected.caption_plan_path),
        CaptionPlan,
    )
    gemini_words = [
        word for chunk in corrected_plan.chunks for word in chunk.words if word.text == "Gemini"
    ]
    assert len(gemini_words) == 1
    assert gemini_words[0].start_sec == pytest.approx(0.7, abs=0.05)
    assert gemini_words[0].end_sec == pytest.approx(2.1, abs=0.05)
    ass_text = Path(corrected.ass_path).read_text(encoding="utf-8")
    assert "Gemini" in ass_text
    assert "minis" not in ass_text


def test_pipeline_default_final_and_stage_paths(
    tmp_path: Path,
) -> None:
    transcript = _transcript_from_texts(
        _LONG_TEXTS[:4],
        duration_sec=20.0,
    )
    job_path = _pipeline_case(tmp_path, transcript, name="paths-job")

    result = generate_captions_project(
        output_dir=tmp_path / "paths-out",
        job_state_path=job_path,
        caption_mode="full",
    )

    final_path = Path(result.kdenlive_path)
    assert final_path.name == "source_final.kdenlive"
    assert final_path.is_file()
    stage_path = tmp_path / "paths-out" / "stages" / "source_captions.kdenlive"
    assert stage_path.is_file()
    assert stage_path.read_bytes() == final_path.read_bytes()

    explicit = generate_captions_project(
        output_dir=tmp_path / "paths-out2",
        job_state_path=job_path,
        caption_mode="full",
        project_name="custom_name",
    )
    assert Path(explicit.kdenlive_path).name == ("custom_name.kdenlive")
    assert Path(explicit.kdenlive_path).is_file()


def test_smart_moment_rejects_invalid_bounds() -> None:
    with pytest.raises(ValidationError, match="moment_invalid_bounds"):
        SmartCaptionMoment(start_sec=5.0, end_sec=5.0, score=1.0)
    with pytest.raises(ValidationError):
        SmartCaptionMoment(
            start_sec=0.0,
            end_sec=1.0,
            score=1.0,
            unexpected=True,
        )


def test_smart_moments_never_end_with_ellipsis() -> None:
    transcript = _transcript_from_texts(
        [
            "Workspace Education...",
            "continua o assunto aqui agora",
            "segredo importante revelado hoje",
            "respira fundo e continua devagar",
        ],
        gap_sec=5.0,
        sentence_sec=3.5,
        duration_sec=20.0,
    )

    moments = select_smart_caption_ranges(transcript, max_moments=4)

    assert moments
    for moment in moments:
        assert not _ends_with_blocked_token(moment.text)
        assert not moment.text.rstrip().endswith("...")


def test_pop_animation_tags_preserve_active_scale() -> None:
    transcript = _transcript_from_texts(
        ["ola mundo novo chegou"],
        duration_sec=20.0,
    )
    chunks = build_caption_chunks(
        transcript,
        [{"start_sec": 0.0, "end_sec": 20.0}],
        preset="editorial_gold",
    )
    ass_text = render_ass(chunks)

    assert "\\t(0,70,\\fscx106\\fscy106)" in ass_text
    assert "\\t(70,170,\\fscx104\\fscy104)" in ass_text
    assert "{\\fad(50,30)}" in ass_text


def test_style_rotation_cycles_body_presets(tmp_path: Path) -> None:
    transcript = _transcript_from_texts(_LONG_TEXTS)
    job_path = _pipeline_case(tmp_path, transcript, name="rotation-job")

    result = generate_captions_project(
        output_dir=tmp_path / "rotation-out",
        job_state_path=job_path,
        caption_mode="smart",
        preset="editorial_gold",
        smart_hook_preset="opus_punch",
        smart_max_moments=10,
        style_rotation=[
            "editorial_gold",
            "cyber_neon",
            "cinema_pill",
            "mono_terminal",
            "opus_punch",
        ],
    )

    body_presets = {moment.preset for moment in result.selected_moments if not moment.is_hook}
    assert len(body_presets) >= 3
    ass_text = Path(result.ass_path).read_text(encoding="utf-8")
    assert "Style: cyber_neon_media_bottom," in ass_text
    assert "Style: cinema_pill_media_bottom," in ass_text
    assert "\\t(0,70," in ass_text

    with pytest.raises(ValueError, match="unknown_caption_preset"):
        select_smart_caption_ranges(
            transcript,
            style_rotation=["nao-existe"],
        )


def test_pipeline_updates_short_kdenlive_in_place(
    tmp_path: Path,
) -> None:
    transcript = _transcript_from_texts(
        _LONG_TEXTS[:4],
        duration_sec=20.0,
    )
    job_path = _pipeline_case(tmp_path, transcript, name="short_01")
    renamed_job = job_path.parent / "short_01_job_state.json"
    job_path.rename(renamed_job)

    result = generate_captions_project(
        output_dir=job_path.parent,
        job_state_path=renamed_job,
        caption_mode="full",
    )

    assert Path(result.kdenlive_path) == (job_path.parent / "short_01.kdenlive")
    assert Path(result.kdenlive_path).is_file()
    assert not (job_path.parent / "source_final.kdenlive").exists()


def test_smart_moment_never_starts_mid_sentence() -> None:
    transcript = _transcript_from_texts(
        [
            "o sistema fica complicado demais",
            "que é muito mais fácil assim",
            "com 42 resultados importantes agora.",
            "linha calma do roteiro aqui",
        ],
        sentence_sec=4.0,
        gap_sec=4.0,
        duration_sec=60.0,
    )
    moments = select_smart_caption_ranges(transcript, max_moments=8)
    for moment in moments:
        assert not moment.text.lstrip().casefold().startswith(("que ", "mas ", "ou ")), moment.text
    assert any("sistema fica complicado" in moment.text for moment in moments)


def test_smart_hook_covers_strong_4_to_23s_window() -> None:
    transcript = _transcript_from_texts(
        [
            "linha calma inicial aqui",
            "sao 42 resultados segredo erro",
            "atencao cuidado importante agora",
            "linha calma do roteiro aqui",
            "linha calma do roteiro ali",
            "linha calma do roteiro acolá",
        ],
        sentence_sec=4.0,
        gap_sec=4.0,
        duration_sec=120.0,
    )
    moments = select_smart_caption_ranges(transcript, max_moments=8)
    hooks = [moment for moment in moments if moment.is_hook]
    assert hooks
    assert any(hook.start_sec < 23.0 and hook.end_sec > 9.0 for hook in hooks), [
        (hook.start_sec, hook.end_sec) for hook in hooks
    ]


def test_smart_exclude_terms_default_and_disabled() -> None:
    transcript = _transcript_from_texts(
        [
            "porra sao 42 resultados segredo",
            "linha calma do roteiro aqui",
            "atencao cuidado importante agora",
        ],
        sentence_sec=4.0,
        gap_sec=4.0,
        duration_sec=60.0,
    )
    default_moments = select_smart_caption_ranges(transcript, max_moments=8)
    assert all("porra" not in moment.text for moment in default_moments)

    allowed = select_smart_caption_ranges(transcript, max_moments=8, exclude_terms=[])
    assert any("porra" in moment.text for moment in allowed)


def test_pipeline_reuses_jobstate_cut_aligned_words_path(
    tmp_path: Path,
) -> None:
    import json as _json

    transcript = _transcript_from_texts(
        ["um dois tres quatro cinco seis sete"],
        sentence_sec=3.5,
        duration_sec=10.0,
    )
    job_path = _pipeline_case(tmp_path, transcript, name="jobcut")
    cut_file = tmp_path / "aligned_words.json"
    words = []
    sample = 0
    for word in transcript.sentences[0].words:
        start_sample = int(word.source_start_sec * 48000)
        end_sample = int(word.source_end_sec * 48000)
        words.append(
            {
                "index": sample,
                "text": word.word,
                "start_sample": start_sample,
                "end_sample": end_sample,
            }
        )
        sample += 1
    cut_file.write_text(
        _json.dumps({"version": "4.2", "entries": {"sha-cut-1": words}}),
        encoding="utf-8",
    )
    job = read_json_model(job_path, JobState).model_copy(
        update={"cut_aligned_words_path": str(cut_file)}
    )
    write_json_atomic(job_path, job)

    result = generate_captions_project(
        output_dir=tmp_path / "cutreuse out",
        job_state_path=job_path,
        caption_mode="full",
        align_words="auto",
    )
    assert result.reuse_reason == "ok"
    assert result.reused_cut_alignments >= 1
    assert result.reused_cut_alignments_unit == "sentences"
    assert result.reused_cut_words_count == 7
    assert result.selection_diff == []
    assert result.alignment_applied is True


def test_apply_theme_to_preset_recolors_and_refonts() -> None:
    base = resolve_preset("editorial_gold", 1920, 1080)
    themed = apply_theme_to_preset(base, load_brand_theme("bernardes_ai"))
    assert themed.active_ass_color == "&H00EED322"
    assert themed.font_fallbacks[0] == "Montserrat"
    assert themed.font_size == base.font_size
    assert themed.primary_ass_color == base.primary_ass_color


def test_pipeline_theme_empty_preserves_default_ass(
    tmp_path: Path,
) -> None:
    transcript = _transcript_from_texts(
        ["um dois tres quatro cinco seis sete"],
        sentence_sec=3.5,
        duration_sec=10.0,
    )
    job_path = _pipeline_case(tmp_path, transcript, name="jobtheme")
    plain = generate_captions_project(
        output_dir=tmp_path / "plain out",
        job_state_path=job_path,
        caption_mode="full",
    )
    explicit_empty = generate_captions_project(
        output_dir=tmp_path / "empty theme out",
        job_state_path=job_path,
        caption_mode="full",
        theme="",
        theme_path="",
    )
    assert Path(plain.ass_path).read_text(encoding="utf-8") == Path(
        explicit_empty.ass_path
    ).read_text(encoding="utf-8")


def test_pipeline_brand_theme_recolors_active_word(
    tmp_path: Path,
) -> None:
    transcript = _transcript_from_texts(
        ["um dois tres quatro cinco seis sete"],
        sentence_sec=3.5,
        duration_sec=10.0,
    )
    job_path = _pipeline_case(tmp_path, transcript, name="jobbern")
    result = generate_captions_project(
        output_dir=tmp_path / "bernardes out",
        job_state_path=job_path,
        caption_mode="full",
        theme="bernardes_ai",
    )
    ass_text = Path(result.ass_path).read_text(encoding="utf-8")
    # #22D3EE in BGR ASS order.
    assert "&H00EED322" in ass_text


def test_pipeline_custom_theme_path(tmp_path: Path) -> None:
    transcript = _transcript_from_texts(
        ["um dois tres quatro cinco seis sete"],
        sentence_sec=3.5,
        duration_sec=10.0,
    )
    job_path = _pipeline_case(tmp_path, transcript, name="jobcustom")
    theme_file = tmp_path / "meu_tema.json"
    theme_file.write_text(
        '{"name": "custom", "accent_color": "#112233",'
        ' "secondary_color": "#445566",'
        ' "caption_active_hex": "#112233",'
        ' "caption_font": "Arial Black"}',
        encoding="utf-8",
    )
    result = generate_captions_project(
        output_dir=tmp_path / "custom theme out",
        job_state_path=job_path,
        caption_mode="full",
        theme_path=str(theme_file),
    )
    ass_text = Path(result.ass_path).read_text(encoding="utf-8")
    assert "&H00332211" in ass_text


def test_pipeline_unknown_theme_raises(tmp_path: Path) -> None:
    transcript = _transcript_from_texts(
        ["um dois tres quatro cinco seis sete"],
        sentence_sec=3.5,
        duration_sec=10.0,
    )
    job_path = _pipeline_case(tmp_path, transcript, name="jobunknown")
    with pytest.raises(ValueError, match="unknown_brand_theme"):
        generate_captions_project(
            output_dir=tmp_path / "unknown out",
            job_state_path=job_path,
            caption_mode="full",
            theme="nao_existe",
        )


def test_ass_last_word_end_capped_by_word_plus_linger() -> None:
    from vf_captions.models import CaptionChunk, CaptionWordTiming

    preset = resolve_preset("editorial_gold", 1920, 1080)
    chunk = CaptionChunk(
        words=[
            CaptionWordTiming(text="aa", start_sec=0.0, end_sec=0.5, line_index=0),
            CaptionWordTiming(text="bb", start_sec=0.5, end_sec=1.0, line_index=0),
        ],
        start_sec=0.0,
        end_sec=3.0,
        preset=preset,
    )
    rows = [
        line.split(",", 9)
        for line in render_ass([chunk]).splitlines()
        if line.startswith("Dialogue:")
    ]

    def _seconds(value: str) -> float:
        hours, minutes, seconds = value.split(":")
        return int(hours) * 3600 + int(minutes) * 60 + float(seconds)

    assert _seconds(rows[-1][2]) == pytest.approx(1.14, abs=0.02)
    assert _seconds(rows[-1][2]) < 3.0


def test_generate_motion_bottom_collision_shifts_captions(
    tmp_path: Path,
) -> None:
    from vf_core.contracts import (
        AssetEntry,
        StageManifest,
        read_json_model,
        write_json_atomic,
    )

    transcript = _transcript_from_texts(_LONG_TEXTS)
    job_path = _pipeline_case(tmp_path, transcript, name="job")
    work = job_path.parent
    manifests_dir = work / "manifests"
    manifests_dir.mkdir(exist_ok=True)
    motion_manifest = StageManifest(
        stage="motion",
        base_video=str(transcript.source_video),
        assets=[
            AssetEntry(
                asset_id="lower_collide",
                stage="motion",
                kind="video",
                path="/tmp/lower.webm",
                start_sec=0.0,
                end_sec=10.0,
                duration_sec=10.0,
                z_hint=20,
                screen_zone="bottom",
            )
        ],
        kdenlive_path="",
        created_at_utc="2026-01-01T00:00:00Z",
    )
    motion_path = manifests_dir / "motion.json"
    write_json_atomic(motion_path, motion_manifest)
    job = read_json_model(job_path, JobState)
    job = job.model_copy(update={"manifests": {"motion": str(motion_path)}})
    write_json_atomic(job_path, job)

    result = generate_captions_project(
        output_dir=tmp_path / "collision out",
        job_state_path=job_path,
        caption_mode="full",
    )
    assert result.collision_shifts >= 1
    ass_text = Path(result.ass_path).read_text(encoding="utf-8")
    assert "\\an8" in ass_text
    plan = read_json_model(Path(result.caption_plan_path), CaptionPlan)
    assert plan.collision_shifts == result.collision_shifts
    assert any(chunk.avoid_bottom_overlap for chunk in plan.chunks)
    assert all(not chunk.avoid_bottom_overlap for chunk in plan.chunks if chunk.start_sec >= 10.0)


def test_generate_channel_profile_applies_theme_and_preset(
    tmp_path: Path,
) -> None:
    from vf_core.themes import hex_to_ass_color, load_brand_theme

    transcript = _transcript_from_texts(_LONG_TEXTS[:6])
    job_path = _pipeline_case(tmp_path, transcript, name="job")
    result = generate_captions_project(
        output_dir=tmp_path / "profile out",
        job_state_path=job_path,
        caption_mode="full",
        channel_profile="bernardes_ai",
    )
    assert "editorial_gold" in result.preset_used
    expected_color = hex_to_ass_color(load_brand_theme("bernardes_ai").caption_active_hex)
    ass_text = Path(result.ass_path).read_text(encoding="utf-8")
    assert expected_color in ass_text
    assert result.collision_shifts == 0


def test_smart_selector_blocked_windows() -> None:
    from vf_captions.smart_selector import (
        select_smart_caption_ranges,
    )

    transcript = _transcript_from_texts(_LONG_TEXTS)
    moments = select_smart_caption_ranges(
        transcript,
        blocked_windows=[(0.0, 30.0)],
    )
    assert moments
    assert all(moment.start_sec >= 30.0 or moment.end_sec <= 0.0 for moment in moments)


def test_smart_allow_over_broll_from_profile(tmp_path: Path) -> None:
    transcript = _transcript_from_texts(
        _LONG_TEXTS,
        duration_sec=240.0,
    )
    job_path = _pipeline_case(tmp_path, transcript, name="paula-job")
    job = read_json_model(job_path, JobState)
    job = job.model_copy(update={"channel_profile": "paula_full"})
    write_json_atomic(job_path, job)
    result = generate_captions_project(
        output_dir=tmp_path / "paula-out",
        job_state_path=job_path,
        caption_mode="smart",
    )
    assert result.chunk_count > 0
    assert result.selected_moments


def test_smart_density_per_minute_caps_moments() -> None:
    texts = [f"frase numero {index} com palavras relevantes aqui" for index in range(40)]
    transcript = _transcript_from_texts(texts, duration_sec=600.0, gap_sec=12.0, sentence_sec=4.0)
    sparse = select_smart_caption_ranges(
        transcript,
        max_moments=0,
        captions_per_minute=2.5,
    )
    dense = select_smart_caption_ranges(
        transcript,
        max_moments=0,
        captions_per_minute=4.0,
        captions_window_sec=45.0,
    )
    assert 0 < len(sparse) <= 25
    assert 0 < len(dense) <= 40
    assert len(dense) >= len(sparse)


def test_smart_vetoes_truncated_fragment_when_complete_nearby() -> None:
    assert not _ends_complete_sentence("vai a público")
    assert _ends_complete_sentence("a notícia foi revelada hoje.")
    assert _ends_complete_sentence("você sabia disso?")
    assert not _ends_complete_sentence("termina com ou.")
    transcript = _transcript_from_texts(
        [
            "vai a público",
            "a notícia completa foi revelada hoje.",
            "linha calma do roteiro aqui",
            "linha calma do roteiro ali",
            "linha calma do roteiro acolá",
            "linha calma do roteiro além",
            "linha calma do roteiro ainda",
            "linha calma do roteiro enfim",
        ],
        gap_sec=1.0,
        sentence_sec=3.5,
        duration_sec=60.0,
    )
    moments = select_smart_caption_ranges(transcript, max_moments=4)
    assert moments
    assert all(not moment.text.rstrip().endswith("público") for moment in moments)
    assert any("revelada hoje." in moment.text for moment in moments)

    raw = _transcript_from_texts(
        [
            "linha calma sem pontuacao um",
            "linha calma sem pontuacao dois",
            "linha calma sem pontuacao tres",
            "linha calma sem pontuacao quatro",
        ],
        gap_sec=1.0,
        sentence_sec=3.5,
        duration_sec=30.0,
    )
    assert select_smart_caption_ranges(raw, max_moments=4)


def test_pipeline_smart_selection_diff_on_motion_collision(
    tmp_path: Path,
) -> None:
    from vf_core.contracts import AssetEntry, StageManifest

    transcript = _transcript_from_texts(_LONG_TEXTS)
    job_path = _pipeline_case(tmp_path, transcript, name="jobdiff")
    work = job_path.parent
    manifests_dir = work / "manifests"
    manifests_dir.mkdir(exist_ok=True)
    motion_manifest = StageManifest(
        stage="motion",
        base_video=str(transcript.source_video),
        assets=[
            AssetEntry(
                asset_id="motion_v4",
                stage="motion",
                kind="video",
                path="/tmp/motion.webm",
                start_sec=0.0,
                end_sec=30.0,
                duration_sec=30.0,
                z_hint=30,
            )
        ],
        kdenlive_path="",
        created_at_utc="2026-01-01T00:00:00Z",
    )
    motion_path = manifests_dir / "motion.json"
    write_json_atomic(motion_path, motion_manifest)
    job = read_json_model(job_path, JobState)
    job = job.model_copy(update={"manifests": {"motion": str(motion_path)}})
    write_json_atomic(job_path, job)

    result = generate_captions_project(
        output_dir=tmp_path / "diff out",
        job_state_path=job_path,
        caption_mode="smart",
    )
    assert any(entry.get("reason") == "collision_v3" for entry in result.selection_diff)
    assert all(
        moment.start_sec >= 30.0 or moment.end_sec <= 0.0 for moment in result.selected_moments
    )
    plan = read_json_model(Path(result.caption_plan_path), CaptionPlan)
    assert plan.selection_diff == result.selection_diff
    assert plan.reused_cut_alignments_unit == "sentences"


def test_pipeline_smart_size_rotation_three_sizes(
    tmp_path: Path,
) -> None:
    transcript = _transcript_from_texts(_LONG_TEXTS)
    job_path = _pipeline_case(tmp_path, transcript, name="jobrot")
    result = generate_captions_project(
        output_dir=tmp_path / "rotation sizes out",
        job_state_path=job_path,
        caption_mode="smart",
        size_rotation=["pequena", "media", "grande"],
    )
    assert result.sizes_used == ["pequena", "media", "grande"]
    assert result.caption_size == "media"
    assert {moment.caption_size for moment in result.selected_moments} == {
        "pequena",
        "media",
        "grande",
    }
    plan = read_json_model(Path(result.caption_plan_path), CaptionPlan)
    assert plan.sizes_used == ["pequena", "media", "grande"]


def test_pipeline_inherits_caption_profile_from_job(
    tmp_path: Path,
) -> None:
    transcript = _transcript_from_texts(
        ["um dois tres quatro cinco seis sete"],
        sentence_sec=3.5,
        duration_sec=10.0,
    )
    job_path = _pipeline_case(tmp_path, transcript, name="jobdark")
    job = read_json_model(job_path, JobState).model_copy(update={"channel_profile": "dark_channel"})
    write_json_atomic(job_path, job)
    result = generate_captions_project(
        output_dir=tmp_path / "dark out",
        job_state_path=job_path,
        caption_mode="full",
    )
    assert result.caption_size == "media"
    assert result.caption_position == "bottom"
    assert result.sizes_used == ["media"]
    ass_text = Path(result.ass_path).read_text(encoding="utf-8")
    assert "_media_bottom" in ass_text


def test_generate_default_caption_size_and_position_by_orientation(
    tmp_path: Path,
) -> None:
    long_transcript = _transcript_from_texts(
        ["um dois tres quatro"],
        sentence_sec=2.0,
        duration_sec=3.0,
        width=1920,
        height=1080,
    )
    long_job = _pipeline_case(tmp_path, long_transcript, name="defaults-long")
    long_result = generate_captions_project(
        output_dir=tmp_path / "defaults long out",
        job_state_path=long_job,
        caption_mode="full",
    )
    assert long_result.caption_size == "media"
    assert long_result.caption_position == "bottom"
    long_plan = read_json_model(Path(long_result.caption_plan_path), CaptionPlan)
    assert long_plan.caption_size == "media"
    assert long_plan.caption_position == "bottom"
    long_ass = Path(long_result.ass_path).read_text(encoding="utf-8")
    assert "_media_bottom" in long_ass

    short_transcript = _transcript_from_texts(
        ["um dois tres quatro"],
        sentence_sec=2.0,
        duration_sec=3.0,
        width=1080,
        height=1920,
    )
    short_job = _pipeline_case(tmp_path, short_transcript, name="defaults-short")
    short_result = generate_captions_project(
        output_dir=tmp_path / "defaults short out",
        job_state_path=short_job,
        caption_mode="full",
    )
    assert short_result.caption_size == "grande"
    assert short_result.caption_position == "lower_third"
    short_plan = read_json_model(Path(short_result.caption_plan_path), CaptionPlan)
    assert short_plan.caption_size == "grande"
    assert short_plan.caption_position == "lower_third"
    short_ass = Path(short_result.ass_path).read_text(encoding="utf-8")
    assert "_grande_lower_third" in short_ass

    job = read_json_model(short_job, JobState).model_copy(
        update={"channel_profile": "bernardes_ai"}
    )
    write_json_atomic(short_job, job)
    portrait_profile = generate_captions_project(
        output_dir=tmp_path / "defaults short profile out",
        job_state_path=short_job,
        caption_mode="full",
    )
    assert portrait_profile.caption_size == "grande"
    assert portrait_profile.caption_position == "lower_third"

    override = generate_captions_project(
        output_dir=tmp_path / "defaults override out",
        job_state_path=long_job,
        caption_mode="full",
        caption_size="pequena",
        caption_position="center",
    )
    assert override.caption_size == "pequena"
    assert override.caption_position == "center"


def test_replay_captions_project_recalculates_collision(
    tmp_path: Path,
) -> None:
    from vf_core.contracts import AssetEntry, StageManifest

    from vf_captions.pipeline import replay_captions_project

    transcript = _transcript_from_texts(_LONG_TEXTS)
    job_path = _pipeline_case(tmp_path, transcript, name="jobreplay")
    first = generate_captions_project(
        output_dir=tmp_path / "replay out",
        job_state_path=job_path,
        caption_mode="full",
    )
    assert first.collision_shifts == 0
    manifest_payload = json.loads(Path(first.manifest_path).read_text(encoding="utf-8"))
    assert manifest_payload["meta"]["replay_spec"]["caption_mode"] == ("full")

    work = job_path.parent
    manifests_dir = work / "manifests"
    manifests_dir.mkdir(exist_ok=True)
    motion_manifest = StageManifest(
        stage="motion",
        base_video=str(transcript.source_video),
        assets=[
            AssetEntry(
                asset_id="lower_collide",
                stage="motion",
                kind="video",
                path="/tmp/lower.webm",
                start_sec=0.0,
                end_sec=10.0,
                duration_sec=10.0,
                z_hint=20,
                screen_zone="bottom",
            )
        ],
        kdenlive_path="",
        created_at_utc="2026-01-01T00:00:00Z",
    )
    motion_path = manifests_dir / "motion.json"
    write_json_atomic(motion_path, motion_manifest)
    job = read_json_model(Path(first.job_state_path), JobState)
    job = job.model_copy(
        update={
            "manifests": {
                "captions": str(first.manifest_path),
                "motion": str(motion_path),
            }
        }
    )
    write_json_atomic(job_path, job)

    replayed = replay_captions_project(job_path)
    assert replayed.collision_shifts >= 1
    ass_text = Path(replayed.ass_path).read_text(encoding="utf-8")
    assert "\\an8" in ass_text

    # Missing replay_spec fails closed through the CLI payload.
    bare_job = _pipeline_case(tmp_path, transcript, name="jobbare")
    from vf_captions.cli import main as cli_main

    assert cli_main(["replay", str(bare_job)]) == 1


def test_pipeline_layout2_writes_dados_legendas(
    tmp_path: Path,
) -> None:
    from vf_core.kdenlive import validate_kdenlive_file

    transcript = _transcript_from_texts(
        ["um dois tres quatro cinco seis sete"],
        sentence_sec=3.5,
        duration_sec=10.0,
    )
    job_path = _pipeline_case(tmp_path, transcript, name="jobdados")
    job = read_json_model(job_path, JobState).model_copy(update={"layout_version": 2})
    write_json_atomic(job_path, job)
    output = job_path.parent
    result = generate_captions_project(
        output_dir=output,
        job_state_path=job_path,
        caption_mode="full",
    )
    assert Path(result.ass_path).parent.name == "legendas"
    assert Path(result.ass_path).is_file()
    assert Path(result.srt_path).parent.name == "legendas"
    assert Path(result.caption_plan_path).parent.name == "legendas"
    assert Path(result.manifest_path).parent.name == "manifests"
    assert Path(result.manifest_path).parent.parent.name == "_dados"
    assert Path(result.kdenlive_path).parent == output
    report = validate_kdenlive_file(Path(result.kdenlive_path))
    assert report["ok"] is True
    assert report["subtitle_file"] == (f"{Path(result.kdenlive_path).name}.ass")


def test_smart_captions_per_minute_reaches_density_target() -> None:
    transcript = _transcript_from_texts(
        [f"frase completa numero {index} importante." for index in range(130)],
        gap_sec=5.0,
        sentence_sec=4.5,
        duration_sec=650.0,
    )

    moments = select_smart_caption_ranges(
        transcript,
        captions_per_minute=4.0,
    )

    assert len(moments) >= 36
    assert all(_ends_complete_sentence(moment.text) for moment in moments)


def test_suggest_generate_smart_count_parity(tmp_path: Path) -> None:
    from vf_captions.mcp_server import captions_suggest_smart_impl

    transcript = _transcript_from_texts(
        [f"frase completa numero {index} importante." for index in range(130)],
        gap_sec=5.0,
        sentence_sec=4.5,
        duration_sec=650.0,
    )
    job_path = _pipeline_case(tmp_path, transcript, name="parity-job")
    job = read_json_model(job_path, JobState).model_copy(update={"channel_profile": "dark_channel"})
    write_json_atomic(job_path, job)

    suggested = captions_suggest_smart_impl(job_state_path=str(job_path))
    generated = generate_captions_project(
        output_dir=tmp_path / "parity-out",
        job_state_path=job_path,
        caption_mode="smart",
    )

    assert suggested["ok"] is True
    assert len(suggested["moments"]) == len(generated.selected_moments)
    assert len(suggested["moments"]) >= 36


def test_generate_inherits_job_text_corrections(
    tmp_path: Path,
) -> None:
    transcript = _transcript_from_texts(
        [
            "Semaltman apresentou resultados hoje.",
            "segunda frase continua aqui.",
        ],
        duration_sec=20.0,
    )
    job_path = _pipeline_case(tmp_path, transcript, name="corrections-job")
    job = read_json_model(job_path, JobState).model_copy(
        update={"text_corrections": {"Semaltman": "Sam Altman"}}
    )
    write_json_atomic(job_path, job)

    inherited = generate_captions_project(
        output_dir=tmp_path / "corr-out",
        job_state_path=job_path,
        caption_mode="full",
    )
    ass_text = Path(inherited.ass_path).read_text(encoding="utf-8")
    cleaned = re.sub(r"\{[^}]*\}", "", ass_text)
    assert "Sam Altman" in cleaned
    assert "Semaltman" not in cleaned

    overridden = generate_captions_project(
        output_dir=tmp_path / "corr-out2",
        job_state_path=job_path,
        caption_mode="full",
        text_corrections={"Semaltman": "Samuel Altman"},
    )
    ass2 = Path(overridden.ass_path).read_text(encoding="utf-8")
    cleaned2 = re.sub(r"\{[^}]*\}", "", ass2)
    assert "Samuel" in cleaned2


def test_min_gap_sec_exposed_in_mcp_and_cli() -> None:
    import inspect
    import subprocess
    import sys

    from vf_captions.mcp_server import captions_generate_impl

    assert "min_gap_sec" in inspect.signature(captions_generate_impl).parameters
    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "vf_captions.cli",
            "generate",
            "--help",
        ],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert "--min-gap-sec" in completed.stdout


def test_generate_preserves_short_kdenlive_name(
    tmp_path: Path,
) -> None:
    transcript = _transcript_from_texts(_LONG_TEXTS)
    input_job_path = _pipeline_case(tmp_path, transcript, name="short-input-job")
    output = tmp_path / "short proj"
    state_dir = output / "_dados" / "state"
    state_dir.mkdir(parents=True)
    short_kdenlive = output / "short_01.kdenlive"
    short_kdenlive.write_text("<mlt/>", encoding="utf-8")
    job = read_json_model(input_job_path, JobState).model_copy(
        update={
            "project_dir": str(output),
            "layout_version": 2,
            "kdenlive_path": str(short_kdenlive.resolve()),
        }
    )
    short_job_path = state_dir / "short_01_job_state.json"
    write_json_atomic(short_job_path, job)

    result = generate_captions_project(
        output_dir=output,
        job_state_path=short_job_path,
        caption_mode="full",
    )

    assert result.kdenlive_path == str(short_kdenlive.resolve())
    assert not (output / "job_state.json").exists()
    assert not (output / "short_01_job_state.json").exists()


def test_generate_applies_job_text_corrections_decimal_to_ass(
    tmp_path: Path,
) -> None:
    transcript = _transcript_from_texts(
        ["BENT 4 .1 saiu hoje."],
        sentence_sec=3.5,
        duration_sec=20.0,
    )
    job_path = _pipeline_case(tmp_path, transcript, name="decimal-corrections")
    job = read_json_model(job_path, JobState).model_copy(
        update={"text_corrections": {"BENT 4 .1": "Bento 4.1"}}
    )
    write_json_atomic(job_path, job)
    result = generate_captions_project(
        output_dir=tmp_path / "decimal out",
        job_state_path=job_path,
        caption_mode="full",
    )
    ass_text = Path(result.ass_path).read_text(encoding="utf-8")
    cleaned = re.sub(r"\{[^}]*\}", "", ass_text)
    assert "Bento 4.1" in cleaned
    assert "BENT 4 .1" not in cleaned
    assert "BENT" not in cleaned

    short_job_path = _pipeline_case(tmp_path, transcript, name="short_02")
    short_job = read_json_model(short_job_path, JobState).model_copy(
        update={
            "job_id": "short_02",
            "text_corrections": {"BENT 4 .1": "Bento 4.1"},
        }
    )
    write_json_atomic(short_job_path, short_job)
    short_result = generate_captions_project(
        output_dir=tmp_path / "short decimal out",
        job_state_path=short_job_path,
        caption_mode="full",
    )
    short_ass = Path(short_result.ass_path).read_text(encoding="utf-8")
    short_cleaned = re.sub(r"\{[^}]*\}", "", short_ass)
    assert "Bento 4.1" in short_cleaned
    assert "BENT 4 .1" not in short_cleaned


def test_select_smart_moments_avoid_windows_keeps_coverage_band() -> None:
    from vf_captions.smart_selector import select_smart_moments

    transcript = _transcript_from_texts(
        [f"linha calma numero {index} importante." for index in range(120)],
        gap_sec=5.0,
        sentence_sec=3.5,
        duration_sec=600.0,
    )
    avoid_windows = [(0.0, 30.0), (100.0, 130.0), (300.0, 330.0)]
    moments = select_smart_moments(
        transcript,
        max_moments=0,
        avoid_windows=avoid_windows,
    )
    assert moments
    assert moments == sorted(moments, key=lambda item: item.start_sec)
    coverage = (
        sum(moment.end_sec - moment.start_sec for moment in moments)
        / transcript.edited_duration_sec
    )
    assert 0.12 <= coverage <= 0.22
    assert all(
        not any(moment.start_sec < end and moment.end_sec > start for start, end in avoid_windows)
        for moment in moments
    )

    extreme = select_smart_caption_ranges(
        transcript,
        max_moments=0,
        avoid_windows=[(0.0, 540.0)],
    )
    assert all(moment.start_sec >= 540.0 or moment.end_sec <= 0.0 for moment in extreme)
    extreme_coverage = (
        sum(moment.end_sec - moment.start_sec for moment in extreme)
        / transcript.edited_duration_sec
    )
    assert extreme_coverage <= 0.22

    soft_only = select_smart_caption_ranges(
        transcript,
        max_moments=0,
        soft_windows=[(0.0, 540.0)],
    )
    assert soft_only
    assert all(moment.start_sec >= 540.0 or moment.end_sec <= 0.0 for moment in soft_only)


def test_all_twelve_elegant_styles_adapt_to_orientation_and_safe_area(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_core.contracts import safe_area_for

    assert len(ELEGANT_PRESETS) == 18
    assert set(DEFAULT_STYLE_ROTATION) == set(ELEGANT_PRESETS)
    assert len(DEFAULT_STYLE_ROTATION) == 18
    transcript = _transcript_from_texts(
        ["teste"],
        sentence_sec=1.0,
        duration_sec=1.5,
    )
    for name in ELEGANT_PRESETS:
        for orientation, width, height in (
            ("16:9", 1920, 1080),
            ("9:16", 1080, 1920),
        ):
            preset = resolve_preset(name, width, height)
            safe = safe_area_for(
                "portrait_9_16"
                if orientation == "9:16"
                else "landscape_16_9"
            )
            assert preset.name == name
            assert preset.orientation == orientation
            assert (preset.width, preset.height) == (width, height)
            assert preset.margin_l >= safe.left_px
            assert preset.margin_r >= safe.right_px
            assert preset.margin_v >= safe.bottom_px
            if preset.border_style == 3:
                assert preset.active_scale_pct == 100
                assert preset.max_lines == 1
            if preset.border_style == 1:
                assert preset.active_scale_pct <= 106
                assert preset.outline <= 6.0
            for color in (
                preset.primary_ass_color,
                preset.active_ass_color,
                preset.outline_ass_color,
                preset.back_ass_color,
            ):
                assert re.fullmatch(ASS_COLOR_PATTERN, color)
            chunks = build_caption_chunks(
                transcript,
                preset=name,
                width=width,
                height=height,
                tail_linger_sec=0.0,
            )
            ass_text = render_ass(chunks)
            assert "[V4+ Styles]" in ass_text
            fields = _style_line(ass_text, name)
            assert int(fields[15]) == preset.border_style
            assert int(fields[19]) >= safe.left_px
            assert int(fields[20]) >= safe.right_px
            assert int(fields[21]) >= safe.bottom_px
    monkeypatch.setattr(presets, "_installed_font_keys", lambda: set())
    for name in (
        "minimal_clean",
        "viral_box",
        "studio_serif",
        "bold_impact",
        "podcast_warm",
        "crimson_alert",
        "mint_glass",
    ):
        preset = resolve_preset(name, 1920, 1080)
        assert resolve_installed_font(preset) in (
            preset.font_name,
            *preset.font_fallbacks,
        )
    monkeypatch.setattr(
        presets,
        "_installed_font_keys",
        lambda: {"dejavusans"},
    )
    assert (
        resolve_installed_font(resolve_preset("studio_serif", 1920, 1080))
        == "DejaVu Sans"
    )
    assert (
        resolve_installed_font(resolve_preset("bold_impact", 1920, 1080))
        == "DejaVu Sans"
    )


def test_style_rotation_uses_new_elegant_styles(tmp_path: Path) -> None:
    transcript = _transcript_from_texts(_LONG_TEXTS)
    moments = select_smart_caption_ranges(
        transcript,
        style_rotation=DEFAULT_STYLE_ROTATION,
        max_moments=10,
    )
    body = [moment for moment in moments if not moment.is_hook]
    assert body
    assert all(moment.preset in DEFAULT_STYLE_ROTATION for moment in body)
    assert len({moment.preset for moment in body}) >= 3

    job_path = _pipeline_case(tmp_path, transcript, name="rotation-v12-job")
    result = generate_captions_project(
        output_dir=tmp_path / "rotation-v12-out",
        job_state_path=job_path,
        caption_mode="smart",
        preset="editorial_gold",
        smart_hook_preset="opus_punch",
        smart_max_moments=10,
        style_rotation=DEFAULT_STYLE_ROTATION,
    )
    body_presets = {
        moment.preset
        for moment in result.selected_moments
        if not moment.is_hook
    }
    assert body_presets
    assert body_presets.issubset(ELEGANT_PRESETS)
    assert len(body_presets) >= 3
    ass_text = Path(result.ass_path).read_text(encoding="utf-8")
    assert any(
        f"Style: {name}_media_bottom," in ass_text
        for name in (
            "minimal_clean",
            "viral_box",
            "studio_serif",
            "bold_impact",
            "podcast_warm",
            "crimson_alert",
            "mint_glass",
        )
    )
    with pytest.raises(ValueError, match="unknown_caption_preset"):
        select_smart_caption_ranges(
            transcript,
            style_rotation=["nao-existe"],
        )


def test_declared_font_fallback_is_clean_and_missing_fonts_warn(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_core.contracts import StageManifest, read_json_model

    transcript = _transcript_from_texts(
        ["um dois tres quatro cinco seis sete"],
        sentence_sec=3.5,
        duration_sec=10.0,
    )
    job_path = _pipeline_case(tmp_path, transcript, name="declared-font")
    monkeypatch.setattr(
        presets,
        "_installed_font_keys",
        lambda: {"segoeui"},
    )
    declared = generate_captions_project(
        output_dir=tmp_path / "declared-font-out",
        job_state_path=job_path,
        caption_mode="full",
        preset="viral_box",
    )
    assert declared.font_resolved == "Segoe UI"
    assert not any(
        warning.startswith("caption_font_fallback_used:")
        for warning in declared.warnings
    )
    declared_plan = read_json_model(
        Path(declared.caption_plan_path),
        CaptionPlan,
    )
    assert declared_plan.font_resolved == "Segoe UI"
    declared_manifest = read_json_model(
        Path(declared.manifest_path),
        StageManifest,
    )
    assert declared_manifest.meta["font_resolved"] == "Segoe UI"

    monkeypatch.setattr(
        presets,
        "_installed_font_keys",
        lambda: set(),
    )
    missing = generate_captions_project(
        output_dir=tmp_path / "missing-font-out",
        job_state_path=job_path,
        caption_mode="full",
        preset="viral_box",
    )
    assert any(
        warning.startswith("caption_font_fallback_used:")
        for warning in missing.warnings
    )


def test_brand_theme_preserves_box_preset_rules() -> None:
    for name in (
        "viral_box",
        "podcast_warm",
        "mint_glass",
    ):
        preset = resolve_preset(name, 1080, 1920)
        themed = apply_theme_to_preset(
            preset,
            load_brand_theme("bernardes_ai"),
        )
        assert themed.active_ass_color == "&H00EED322"
        assert themed.font_fallbacks[0] == "Montserrat"
        assert themed.border_style == 3
        assert themed.active_scale_pct == 100
        assert themed.max_lines == 1



def test_pipeline_smart_channel_profile_applies_profile_preset_to_body(
    tmp_path: Path,
) -> None:
    transcript = _transcript_from_texts(_LONG_TEXTS)
    job_path = _pipeline_case(tmp_path, transcript, name="smart-profile")
    result = generate_captions_project(
        output_dir=tmp_path / "smart-profile-out",
        job_state_path=job_path,
        caption_mode="smart",
        channel_profile="paula_full",
        preset="auto",
        smart_max_moments=10,
    )
    body = [moment for moment in result.selected_moments if not moment.is_hook]
    assert body
    assert all(moment.preset == "opus_punch" for moment in body)
    assert "opus_punch" in result.preset_used
