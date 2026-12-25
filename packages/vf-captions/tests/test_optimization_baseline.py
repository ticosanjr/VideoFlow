from __future__ import annotations

import hashlib
import json

import pytest
from vf_core.contracts import EditedSentence, EditedTranscript, EditedWord

from vf_captions import presets as presets_module
from vf_captions.aligner import _cut_reuse_spans, _textual_reuse_spans
from vf_captions.ass_writer import render_ass, render_srt
from vf_captions.chunker import build_caption_chunks
from vf_captions.presets import BrandTheme
from vf_captions.smart_selector import select_smart_caption_ranges


def _json_sha(payload: object) -> str:
    canonical = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _text_sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _chunk_transcript() -> EditedTranscript:
    words_text = (
        "cidade grande carro azul mercado subiu muito com tres carros"
    )
    tokens = words_text.split()
    words: list[EditedWord] = []
    cursor = 0.0
    for token in tokens:
        words.append(
            EditedWord(
                word=token,
                edited_start_sec=cursor,
                edited_end_sec=cursor + 0.45,
                source_start_sec=cursor,
                source_end_sec=cursor + 0.45,
            )
        )
        cursor += 0.5
    sentence = EditedSentence(
        id=0,
        edited_start_sec=0.0,
        edited_end_sec=cursor,
        source_start_sec=0.0,
        source_end_sec=cursor,
        text=words_text,
        words=words,
    )
    return EditedTranscript(
        source_video="/tmp/source.mp4",
        width=1920,
        height=1080,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=cursor,
        sentences=[sentence],
    )


def test_chunk_ass_srt_reference_snapshot(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        presets_module,
        "_installed_font_keys",
        lambda: frozenset(
            {
                "arial",
                "montserrat",
                "segoeui",
                "impact",
                "bahnschrift",
                "calibri",
                "consolas",
            }
        ),
    )
    transcript = _chunk_transcript()
    theme = BrandTheme(
        name="test_theme",
        accent_color="#112233",
        secondary_color="#445566",
        caption_font="Arial",
        caption_active_hex="#010203",
    )
    chunks = build_caption_chunks(
        transcript,
        [
            {"start_sec": 0.0, "end_sec": 2.2},
            {
                "start_sec": 2.5,
                "end_sec": 5.2,
                "caption_size": "grande",
                "caption_position": "center",
            },
        ],
        preset="yt_clean",
        text_corrections={
            "cidade grande": "metropole gigante",
            "carro": "automovel",
        },
        theme=theme,
        smart_hygiene=True,
    )
    assert len(chunks) == 2
    assert chunks[0].preset.name == "yt_clean"
    assert chunks[1].preset.name == "yt_clean_grande_center"
    assert all(
        chunk.preset.active_ass_color == "&H00030201"
        for chunk in chunks
    )
    assert [
        word.text for chunk in chunks for word in chunk.words
    ] == [
        "Metropole",
        "gigante",
        "automovel",
        "azul",
        "Subiu",
        "muito",
        "com",
        "tres",
        "carros",
    ]
    chunk_payload = [
        chunk.model_dump(mode="json") for chunk in chunks
    ]
    assert _json_sha(chunk_payload) == (
        "779802f20987777772dfe8f417db568bf61492b333a82bb176564b0299cb147c"
    )

    active_ass = render_ass(chunks, "active_word")
    karaoke_ass = render_ass(chunks, "karaoke_fill")
    srt_text = render_srt(chunks)
    assert active_ass != karaoke_ass
    assert "{\\c&H00030201&" in active_ass
    assert "\\kf" in karaoke_ass
    assert "Metropole gigante automovel azul" in srt_text
    assert _text_sha(active_ass) == (
        "f4f703296b1c109983bd94fe3ca8d104e2ad2a62d47c3b3d20816cc33d2df917"
    )
    assert _text_sha(karaoke_ass) == (
        "a8f2bf86a36ec8b46f6a43a576d616221dc9d096c38101dd3bb718b60495e398"
    )
    assert _text_sha(srt_text) == (
        "282f1143be8a4249a2fcb3eebf1dc44f9e41cd85cdd87c355acc3d1d20a5a478"
    )


def _smart_transcript() -> EditedTranscript:
    bank = (
        "cidade grande carro azul",
        "mercado subiu muito com 3 carros",
        "pessoa trabalha escritório notebook",
        "praia barco floresta montanha",
        "projeto segue linha reta cidade",
        "IA GPU dados nuvem servidor",
        "show música noite cidade",
        "comida restaurante mesa família",
    )
    sentences: list[EditedSentence] = []
    cursor = 0.0
    sentence_sec = 4.0
    gap_sec = 5.0
    for index in range(30):
        text = f"{bank[index % len(bank)]} numero {index}"
        tokens = text.split()
        span = sentence_sec / len(tokens)
        words = [
            EditedWord(
                word=token,
                edited_start_sec=cursor + pos * span,
                edited_end_sec=cursor + (pos + 1) * span,
                source_start_sec=cursor + pos * span,
                source_end_sec=cursor + (pos + 1) * span,
            )
            for pos, token in enumerate(tokens)
        ]
        sentences.append(
            EditedSentence(
                id=index,
                edited_start_sec=cursor,
                edited_end_sec=cursor + sentence_sec,
                source_start_sec=cursor,
                source_end_sec=cursor + sentence_sec,
                text=text,
                words=words,
            )
        )
        cursor += sentence_sec + gap_sec
    return EditedTranscript(
        source_video="/tmp/source.mp4",
        width=1920,
        height=1080,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=cursor - gap_sec,
        sentences=sentences,
    )


def test_smart_selector_reference_snapshots() -> None:
    transcript = _smart_transcript()
    cases = (
        (
            {"max_moments": 0},
            11,
            "e0b901f907f3eaea1fe1f5d69bd821dd67f60367d7e6a8c449169433adb44d28",
        ),
        (
            {"max_moments": 8},
            8,
            "b240b74b128e12bd97f10c5f33708ee79291544384a967fb15155fbcb2f66b2d",
        ),
        (
            {"captions_per_minute": 4.0},
            15,
            "87c3b8ab6af788597c9939841443ebb26943d04f7a0bf0d42a336d0287af6014",
        ),
        (
            {
                "blocked_windows": [(0.0, 20.0), (30.0, 35.0), (88.0, 100.0)],
                "soft_windows": [(50.0, 55.0), (0.0, 10.0)],
            },
            7,
            "21e12c46fc37dc5ea7e9417b370b181f7309a86ad3eaf569528f16926fee22c3",
        ),
        (
            {
                "style_rotation": ("yt_clean", "short_clean_white"),
                "max_moments": 4,
            },
            4,
            "450f62e6fd9ef605675e0c3fc1af52b4f87d40dddebc1c4107b8c36e86bcb345",
        ),
    )
    for kwargs, expected_count, expected_sha in cases:
        moments = select_smart_caption_ranges(transcript, **kwargs)
        payload = [moment.model_dump(mode="json") for moment in moments]
        assert len(payload) == expected_count
        assert _json_sha(payload) == expected_sha


def _reuse_sentence() -> EditedSentence:
    specs = (
        ("cidade", 0.0, 0.5),
        ("noite", 0.5, 1.0),
        ("cidade", 1.0, 1.5),
    )
    return EditedSentence(
        id=0,
        edited_start_sec=0.0,
        edited_end_sec=1.5,
        source_start_sec=0.0,
        source_end_sec=1.5,
        text="cidade noite cidade",
        words=[
            EditedWord(
                word=word,
                edited_start_sec=start,
                edited_end_sec=end,
                source_start_sec=start,
                source_end_sec=end,
            )
            for word, start, end in specs
        ],
    )


def test_reuse_spans_reference_snapshot_with_repetitions() -> None:
    sentence = _reuse_sentence()
    pool = [
        ("cidade", 10.0, 10.5),
        ("noite", 10.5, 11.0),
        ("cidade", 11.0, 11.5),
        ("cidade", 20.0, 20.5),
        ("noite", 20.5, 21.0),
        ("cidade", 21.0, 21.5),
    ]
    expected_spans = [(0.0, 0.5), (0.5, 1.0), (1.0, 1.5)]
    for reuse_fn in (_cut_reuse_spans, _textual_reuse_spans):
        used: set[int] = set()
        assert reuse_fn(sentence, pool, used, 0.0) == expected_spans
        assert used == {0, 1, 2}
        assert reuse_fn(sentence, pool, used, 0.0) == expected_spans
        assert used == {0, 1, 2, 3, 4, 5}
        assert reuse_fn(sentence, pool, set(), 5.0) == [
            (-5.0, -4.5),
            (-4.5, -4.0),
            (-4.0, -3.5),
        ]
