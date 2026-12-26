from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
from vf_core.contracts import (
    EditedSentence,
    EditedTranscript,
    EditedWord,
    write_json_atomic,
)
from vf_core.ffmpeg import find_ffmpeg, run_ffmpeg_safe

from vf_captions.aligner import (
    _aggregate_word_spans,
    _clamp_words_to_speech_end,
    _ctc_tokens_for_words,
    _normalize_word_for_ctc,
    _viterbi_align_tokens,
    align_transcript_ranges,
)
from vf_captions.ass_writer import render_ass
from vf_captions.chunker import build_caption_chunks


def _transcript(
    words: list[tuple[str, float, float]],
    *,
    sentence_start: float,
    sentence_end: float,
    duration: float,
) -> EditedTranscript:
    edited_words = [
        EditedWord(
            word=text,
            edited_start_sec=start,
            edited_end_sec=end,
            source_start_sec=start,
            source_end_sec=end,
        )
        for text, start, end in words
    ]
    sentence = EditedSentence(
        id=0,
        edited_start_sec=sentence_start,
        edited_end_sec=sentence_end,
        source_start_sec=sentence_start,
        source_end_sec=sentence_end,
        text=" ".join(text for text, _, _ in words),
        words=edited_words,
    )
    return EditedTranscript(
        source_video="/tmp/source.mp4",
        width=1920,
        height=1080,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=duration,
        sentences=[sentence],
    )


def _dialogue_rows(ass_text: str) -> list[list[str]]:
    return [line.split(",", 9) for line in ass_text.splitlines() if line.startswith("Dialogue:")]


def _ass_seconds(value: str) -> float:
    hours, minutes, seconds = value.split(":")
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


def test_last_word_extends_to_sentence_end() -> None:
    transcript = _transcript(
        [
            ("primeira", 0.0, 1.0),
            ("ultima", 1.0, 1.75),
        ],
        sentence_start=0.0,
        sentence_end=2.4,
        duration=2.4,
    )
    chunks = build_caption_chunks(
        transcript,
        [{"start_sec": 0.0, "end_sec": 2.4}],
        preset="yt_clean",
    )
    rows = _dialogue_rows(render_ass(chunks))
    last_end = _ass_seconds(rows[-1][2])
    # v2.9 ceiling: "ultima" (6 chars) caps at 0.88 s from 1.0 s;
    # ASS last event ends at word end + 0.12 linger allowance.
    assert 1.85 <= last_end <= 2.05


def test_active_word_slots_have_zero_flicker() -> None:
    transcript = _transcript(
        [
            ("um", 0.0, 1.0),
            ("dois", 1.12, 1.5),
        ],
        sentence_start=0.0,
        sentence_end=1.5,
        duration=2.0,
    )
    chunks = build_caption_chunks(
        transcript,
        [{"start_sec": 0.0, "end_sec": 2.0}],
        preset="yt_clean",
    )
    rows = _dialogue_rows(render_ass(chunks))
    assert len(rows) == 2
    assert _ass_seconds(rows[0][2]) == _ass_seconds(rows[1][1])


def test_tail_linger_never_overlaps_next_chunk() -> None:
    transcript = _transcript(
        [
            ("um", 0.0, 1.0),
            ("dois", 1.05, 2.0),
        ],
        sentence_start=0.0,
        sentence_end=2.0,
        duration=2.0,
    )
    chunks = build_caption_chunks(
        transcript,
        [{"start_sec": 0.0, "end_sec": 2.0}],
        preset="yt_clean",
        max_words_per_line=1,
        max_lines=1,
        tail_linger_sec=0.22,
    )
    assert len(chunks) == 2
    assert chunks[0].end_sec <= chunks[1].start_sec


def test_timing_offset_clamps_to_zero() -> None:
    transcript = _transcript(
        [("inicio", 0.05, 0.5)],
        sentence_start=0.05,
        sentence_end=1.0,
        duration=1.0,
    )
    chunks = build_caption_chunks(
        transcript,
        [{"start_sec": 0.0, "end_sec": 1.0}],
        preset="yt_clean",
        timing_offset_ms=-200,
    )
    assert chunks
    assert chunks[0].words[0].start_sec == 0.0


def test_aligner_off_auto_ctc_without_dependencies(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    transcript = _transcript(
        [("um", 0.0, 1.0)],
        sentence_start=0.0,
        sentence_end=1.0,
        duration=2.0,
    )
    source = tmp_path / "source.mp4"
    source.write_bytes(b"not used in off mode")

    unchanged, info = align_transcript_ranges(
        transcript,
        source,
        [(0.0, 2.0)],
        mode="off",
    )
    assert unchanged is transcript
    assert info["applied"] is False

    monkeypatch.setattr(
        "vf_captions.aligner._dependencies_available",
        lambda: False,
    )
    auto_transcript, auto_info = align_transcript_ranges(
        transcript,
        source,
        [(0.0, 2.0)],
        mode="auto",
    )
    assert auto_transcript is transcript
    assert auto_info["applied"] is False
    assert auto_info["reason"] == "optional_dependency_missing"

    with pytest.raises(RuntimeError, match="aligner_unavailable"):
        align_transcript_ranges(
            transcript,
            source,
            [(0.0, 2.0)],
            mode="ctc",
        )
    missing_source = tmp_path / "missing.mp4"
    auto_missing, auto_missing_info = align_transcript_ranges(
        transcript,
        missing_source,
        [(0.0, 2.0)],
        mode="auto",
    )
    assert auto_missing is transcript
    assert auto_missing_info["applied"] is False
    assert auto_missing_info["reason"] == "video_not_found"
    with pytest.raises(FileNotFoundError, match="video_not_found"):
        align_transcript_ranges(
            transcript,
            missing_source,
            [(0.0, 2.0)],
            mode="ctc",
        )


def _make_mp4(path: Path) -> Path:
    ffmpeg = find_ffmpeg()
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=320x180:rate=30:duration=2",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=48000:duration=2",
            "-t",
            "2",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-ar",
            "48000",
            "-ac",
            "2",
            str(path),
        ],
        timeout=60.0,
        stage="captions_aligner_test",
    )
    return path


def test_aligner_fake_model_shifts_last_word(
    tmp_path: Path,
) -> None:
    source = _make_mp4(tmp_path / "source.mp4")
    transcript = _transcript(
        [
            ("um", 1.0, 1.2),
            ("dois", 1.2, 1.4),
        ],
        sentence_start=1.0,
        sentence_end=1.6,
        duration=2.0,
    )
    calls: dict[str, object] = {}

    class FakeAligner:
        def align_words(
            self,
            audio: object,
            sample_rate: int,
            words: list[str],
        ) -> list[tuple[float, float]]:
            calls["words"] = words
            calls["sample_rate"] = sample_rate
            # spans are relative to the padded extraction window
            return [(0.15, 0.53), (0.53, 0.73)]

    def loader(model_id: str, *, device: str) -> FakeAligner:
        calls["model_id"] = model_id
        calls["device"] = device
        return FakeAligner()

    aligned, info = align_transcript_ranges(
        transcript,
        source,
        [(0.0, 2.0)],
        mode="ctc",
        model_loader=loader,
        cache_dir=tmp_path / "aligner-cache",
    )
    assert info["applied"] is True
    assert info["aligned_sentences"] == 1
    assert info["reason"] == "ok"
    assert info["device_used"] == "cpu"
    assert calls["words"] == ["um", "dois"]
    assert calls["sample_rate"] == 16000
    assert calls["device"] == "auto"
    sentence = aligned.sentences[0]
    assert sentence.words[-1].source_end_sec == pytest.approx(1.58)
    assert sentence.words[-1].edited_end_sec == pytest.approx(1.58)
    offset = sentence.edited_start_sec - sentence.source_start_sec
    assert offset == pytest.approx(0.0)


def test_normalize_word_for_ctc_pt_numbers_and_accents() -> None:
    assert _normalize_word_for_ctc("2026") == "dois zero dois seis"
    assert _normalize_word_for_ctc("30%") == "trinta"
    assert _normalize_word_for_ctc("ação público,") == "açãopúblico"
    assert _normalize_word_for_ctc("...") == ""
    assert _normalize_word_for_ctc("—") == ""


def test_ctc_tokens_use_delimiter_between_words() -> None:
    vocab = {"a": 1, "b": 2, "|": 9, "[pad]": 0}
    token_ids, specs = _ctc_tokens_for_words(["ab", "ba"], vocab, 0)
    assert token_ids == [1, 2, 9, 2, 1]
    assert specs == [(0, 2), (3, 2)]


def test_viterbi_vectorized_spans() -> None:
    import numpy as np

    log_probs = np.full((12, 4), -20.0)
    log_probs[0:3, 0] = 5.0
    log_probs[3:6, 1] = 5.0
    log_probs[6, 0] = 5.0
    log_probs[7:11, 2] = 5.0
    log_probs[11, 0] = 5.0
    spans = _viterbi_align_tokens(log_probs, [1, 2], 0)
    assert spans == [(3, 6), (7, 11)]


def test_ctc_word_aligner_cuda_oom_falls_back_to_cpu(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextlib import nullcontext

    from vf_captions import aligner as aligner_module

    class FakeTensor:
        def __init__(self, values: np.ndarray) -> None:
            self.values = values

        def cpu(self) -> FakeTensor:
            return self

        def numpy(self) -> np.ndarray:
            return self.values

    class FakeTorch:
        @staticmethod
        def no_grad() -> object:
            return nullcontext()

        @staticmethod
        def log_softmax(logits: FakeTensor, dim: int = -1) -> FakeTensor:
            del dim
            return logits

        @staticmethod
        def device(name: str) -> str:
            return name

    class FakeModel:
        def __init__(self) -> None:
            self.device = "cuda"
            self.moves: list[str] = []

        def to(self, device: str) -> FakeModel:
            self.moves.append(device)
            self.device = device
            return self

        def __call__(self, **kwargs: object) -> object:
            del kwargs
            if self.device.startswith("cuda"):
                raise RuntimeError("CUDA out of memory")
            logits = FakeTensor(np.zeros((3, 4), dtype=np.float32))

            class FakeOutput:
                pass

            output = FakeOutput()
            output.logits = [logits]  # type: ignore[attr-defined]
            return output

    release_calls: list[int] = []
    monkeypatch.setattr(
        aligner_module,
        "release_cuda_cache",
        lambda: release_calls.append(1),
    )
    aligner = aligner_module._CtcWordAligner.__new__(
        aligner_module._CtcWordAligner
    )
    model = FakeModel()
    aligner.torch = FakeTorch()
    aligner.device = "cuda"
    aligner.device_used = "cuda"
    aligner.model = model
    aligner.processor = lambda audio, **kwargs: {"input_values": audio}

    log_probs = aligner._infer_log_probs(np.zeros(160, dtype=np.float32), 16000)

    assert isinstance(log_probs, np.ndarray)
    assert log_probs.shape == (3, 4)
    assert model.moves == ["cpu"]
    assert aligner.device_used == "cpu"
    assert aligner.device == "cpu"
    assert len(release_calls) == 1


def test_aggregate_spans_interpolates_punctuation_word() -> None:
    spans = _aggregate_word_spans(
        [(0, 2), (4, 6)],
        [(0, 1), (1, 0), (1, 1)],
        8,
    )
    assert spans == [(0.0, 0.25), (0.25, 0.5), (0.5, 0.75)]


def test_aligner_disk_cache_hit_and_corrupt_recovery(
    tmp_path: Path,
) -> None:
    source = _make_mp4(tmp_path / "cache_source.mp4")

    class CountingAligner:
        def __init__(self) -> None:
            self.calls = 0

        def align_words(
            self,
            audio: object,
            sample_rate: int,
            words: list[str],
        ) -> list[tuple[float, float]]:
            self.calls += 1
            return [(0.15, 0.35), (0.35, 0.55)]

    def make_transcript(text: str) -> EditedTranscript:
        first, second = text.split()
        return _transcript(
            [(first, 0.5, 0.8), (second, 0.8, 1.1)],
            sentence_start=0.5,
            sentence_end=1.1,
            duration=2.0,
        )

    aligner = CountingAligner()

    def loader(model_id: str, *, device: str) -> CountingAligner:
        return aligner

    cache_dir = tmp_path / "cache"
    transcript = make_transcript("cache exame")
    first_aligned, first_info = align_transcript_ranges(
        transcript,
        source,
        [(0.0, 2.0)],
        mode="ctc",
        model_loader=loader,
        cache_dir=cache_dir,
    )
    second_aligned, second_info = align_transcript_ranges(
        transcript,
        source,
        [(0.0, 2.0)],
        mode="ctc",
        model_loader=loader,
        cache_dir=cache_dir,
    )
    assert first_info["applied"] is True
    assert second_info["applied"] is True
    assert aligner.calls == 1
    assert (
        second_aligned.sentences[0].words[-1].source_end_sec
        == first_aligned.sentences[0].words[-1].source_end_sec
    )

    corrupt_dir = tmp_path / "corrupt-cache"
    corrupt_dir.mkdir()
    (corrupt_dir / "aligned_captions_cache.json").write_text(
        "{not json",
        encoding="utf-8",
    )
    recovered, info = align_transcript_ranges(
        make_transcript("cache corrupto"),
        source,
        [(0.0, 2.0)],
        mode="ctc",
        model_loader=loader,
        cache_dir=corrupt_dir,
    )
    assert info["applied"] is True
    assert aligner.calls == 2
    import json

    cached = json.loads((corrupt_dir / "aligned_captions_cache.json").read_text(encoding="utf-8"))
    assert isinstance(cached, dict) and cached
    assert recovered.sentences[0].words


def _cut_words_file(path: Path, words: list[dict[str, object]]) -> Path:
    path.write_text(
        json.dumps(
            {"version": "4.2", "entries": {"sha-cut-1": words}},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return path


def test_aligner_reuses_cut_aligned_words_without_ctc(
    tmp_path: Path,
) -> None:
    source = _make_mp4(tmp_path / "source.mp4")
    transcript = _transcript(
        [
            ("um", 1.0, 1.2),
            ("dois", 1.2, 1.4),
        ],
        sentence_start=1.0,
        sentence_end=1.6,
        duration=2.0,
    )
    cut_file = _cut_words_file(
        tmp_path / "aligned_words.json",
        [
            {
                "index": 0,
                "text": "um",
                "start_sample": 50400,
                "end_sample": 60000,
            },
            {
                "index": 1,
                "text": "dois",
                "start_sample": 60000,
                "end_sample": 69600,
            },
        ],
    )
    calls: list[str] = []

    def exploding_loader(model_id: str, *, device: str):
        calls.append(model_id)
        raise AssertionError("CTC model must not be loaded on reuse")

    aligned, info = align_transcript_ranges(
        transcript,
        source,
        [(0.0, 2.0)],
        mode="ctc",
        model_loader=exploding_loader,
        cache_dir=tmp_path / "aligner-cache",
        cut_aligned_words_path=cut_file,
    )

    assert calls == []
    assert info["applied"] is True
    assert info["aligned_sentences"] == 1
    assert info["reused_cut_alignments"] == 1
    assert info["reason"] == "reused_cut_alignments"
    sentence = aligned.sentences[0]
    assert sentence.words[0].source_start_sec == pytest.approx(1.05)
    assert sentence.words[-1].source_end_sec == pytest.approx(1.45)
    assert sentence.words[-1].edited_end_sec == pytest.approx(1.45)


def test_aligner_cut_file_malformed_or_partial_falls_back_to_ctc(
    tmp_path: Path,
) -> None:
    source = _make_mp4(tmp_path / "source.mp4")
    transcript = _transcript(
        [
            ("um", 1.0, 1.2),
            ("dois", 1.2, 1.4),
        ],
        sentence_start=1.0,
        sentence_end=1.6,
        duration=2.0,
    )

    class FakeAligner:
        def __init__(self) -> None:
            self.calls = 0

        def align_words(
            self,
            audio: object,
            sample_rate: int,
            words: list[str],
        ) -> list[tuple[float, float]]:
            self.calls += 1
            return [(0.15, 0.53), (0.53, 0.73)]

    fake = FakeAligner()

    def loader(model_id: str, *, device: str) -> FakeAligner:
        return fake

    malformed = tmp_path / "aligned_words.json"
    malformed.write_text("{not json", encoding="utf-8")
    aligned, info = align_transcript_ranges(
        transcript,
        source,
        [(0.0, 2.0)],
        mode="ctc",
        model_loader=loader,
        cache_dir=tmp_path / "cache-malformed",
        cut_aligned_words_path=malformed,
    )
    assert info["reused_cut_alignments"] == 0
    assert fake.calls == 1
    assert aligned.sentences[0].words[-1].source_end_sec == pytest.approx(1.58)

    partial_file = _cut_words_file(
        tmp_path / "aligned_words_partial.json",
        [
            {
                "index": 0,
                "text": "um",
                "start_sample": 50400,
                "end_sample": 60000,
            }
        ],
    )
    aligned_partial, info_partial = align_transcript_ranges(
        transcript,
        source,
        [(0.0, 2.0)],
        mode="ctc",
        model_loader=loader,
        cache_dir=tmp_path / "cache-partial",
        cut_aligned_words_path=partial_file,
    )
    assert info_partial["reused_cut_alignments"] == 0
    assert fake.calls == 2
    assert aligned_partial.sentences[0].words[-1].source_end_sec == (pytest.approx(1.58))


def test_aligner_clamps_last_word_end_without_pad_leak(
    tmp_path: Path,
) -> None:
    source = _make_mp4(tmp_path / "source.mp4")
    transcript = _transcript(
        [
            ("um", 1.0, 1.2),
            ("dois", 1.2, 1.4),
        ],
        sentence_start=1.0,
        sentence_end=1.6,
        duration=2.0,
    )

    class FakeAligner:
        def align_words(
            self,
            audio: object,
            sample_rate: int,
            words: list[str],
        ) -> list[tuple[float, float]]:
            # Last span ends past sentence_end+0.04 (pad leak).
            return [(0.15, 0.5), (0.5, 0.85)]

    aligned, info = align_transcript_ranges(
        transcript,
        source,
        [(0.0, 2.0)],
        mode="ctc",
        model_loader=lambda model_id, *, device: FakeAligner(),
        cache_dir=tmp_path / "aligner-cache-clamp",
    )

    assert info["applied"] is True
    last = aligned.sentences[0].words[-1]
    assert last.source_end_sec <= 1.6 + 0.04 + 1e-9
    assert last.source_end_sec == pytest.approx(1.64)


def test_aligner_reuse_reason_and_work_dir_discovery(
    tmp_path: Path,
) -> None:
    source = _make_mp4(tmp_path / "source.mp4")
    transcript = _transcript(
        [
            ("um", 1.0, 1.2),
            ("dois", 1.2, 1.4),
        ],
        sentence_start=1.0,
        sentence_end=1.6,
        duration=2.0,
    )
    work_dir = tmp_path / "work"
    work_dir.mkdir(parents=True)
    cut_file = work_dir / "aligned_words.json"
    cut_file.write_text(
        json.dumps(
            {
                "version": "4.2",
                "entries": {
                    "sha-work": [
                        {
                            "index": 0,
                            "text": "um",
                            "start_sample": 50400,
                            "end_sample": 60000,
                        },
                        {
                            "index": 1,
                            "text": "dois",
                            "start_sample": 60000,
                            "end_sample": 69600,
                        },
                    ]
                },
            }
        ),
        encoding="utf-8",
    )

    def exploding_loader(model_id: str, *, device: str):
        raise AssertionError("CTC must not load when cut cache reuses")

    reused, info = align_transcript_ranges(
        transcript,
        source,
        [(0.0, 2.0)],
        mode="ctc",
        model_loader=exploding_loader,
        cache_dir=tmp_path / "cache-work",
        cut_aligned_words_path=cut_file,
    )
    assert info["reuse_reason"] == "ok"
    assert info["reused_cut_alignments"] == 1
    assert reused.sentences[0].words[-1].source_end_sec <= 1.64 + 1e-9

    class FakeAligner:
        def align_words(
            self,
            audio: object,
            sample_rate: int,
            words: list[str],
        ) -> list[tuple[float, float]]:
            return [(0.15, 0.53), (0.53, 0.73)]

    invalid = tmp_path / "invalid.json"
    invalid.write_text("{broken", encoding="utf-8")
    _aligned, info_invalid = align_transcript_ranges(
        transcript,
        source,
        [(0.0, 2.0)],
        mode="ctc",
        model_loader=lambda model_id, *, device: FakeAligner(),
        cache_dir=tmp_path / "cache-invalid",
        cut_aligned_words_path=invalid,
    )
    assert info_invalid["reuse_reason"] == "invalid_cut_cache_json"
    assert info_invalid["reused_cut_alignments"] == 0

    missing_info_transcript, info_missing = align_transcript_ranges(
        transcript,
        source,
        [(0.0, 2.0)],
        mode="ctc",
        model_loader=lambda model_id, *, device: FakeAligner(),
        cache_dir=tmp_path / "cache-missing",
        cut_aligned_words_path=tmp_path / "absent.json",
    )
    assert info_missing["reuse_reason"] == ("cut_aligned_words_not_found")
    assert missing_info_transcript.sentences[0].words


def test_chunker_tail_linger_respected_when_aligned() -> None:
    transcript = _transcript(
        [
            ("um", 1.0, 1.2),
            ("dois", 1.2, 1.4),
        ],
        sentence_start=1.0,
        sentence_end=1.6,
        duration=2.0,
    )
    warnings: list[str] = []
    notes: list[str] = []
    chunks = build_caption_chunks(
        transcript,
        [{"start_sec": 0.0, "end_sec": 2.0}],
        preset="editorial_gold",
        tail_linger_sec=0.22,
        alignment_applied=True,
        warnings_out=warnings,
        tail_linger_note_out=notes,
    )

    # v1.4: no hidden 0.12 clamp — 0.22 is honored when the gap allows.
    assert "tail_linger_clamped" not in warnings
    assert notes == []
    assert chunks[-1].end_sec == pytest.approx(1.62, abs=0.02)


def test_chunker_tail_linger_clamped_by_next_chunk_note() -> None:
    transcript = _transcript(
        [
            ("um", 0.0, 1.0),
            ("dois", 1.05, 2.0),
        ],
        sentence_start=0.0,
        sentence_end=2.0,
        duration=2.0,
    )
    warnings: list[str] = []
    notes: list[str] = []
    chunks = build_caption_chunks(
        transcript,
        [{"start_sec": 0.0, "end_sec": 2.0}],
        preset="yt_clean",
        max_words_per_line=1,
        max_lines=1,
        tail_linger_sec=0.22,
        alignment_applied=True,
        warnings_out=warnings,
        tail_linger_note_out=notes,
    )
    assert len(chunks) == 2
    assert "tail_linger_clamped" in warnings
    assert notes and "next_chunk_gap" in notes[0]
    assert chunks[0].end_sec <= chunks[1].start_sec


def test_clamp_words_to_speech_end_rms_synthetic() -> None:
    sample_rate = 16000
    tone = np.sin(2 * np.pi * 440 * np.arange(12800) / sample_rate) * 0.5
    silence = np.zeros(22400)
    audio = np.concatenate([tone, silence]).astype(np.float32)
    words = [
        EditedWord(
            word="inicio",
            edited_start_sec=0.0,
            edited_end_sec=0.4,
            source_start_sec=0.0,
            source_end_sec=0.4,
        ),
        EditedWord(
            word="esticada",
            edited_start_sec=0.4,
            edited_end_sec=2.1,
            source_start_sec=0.4,
            source_end_sec=2.1,
        ),
    ]
    clamped = _clamp_words_to_speech_end(words, audio, sample_rate)
    assert clamped[-1].source_end_sec <= 0.92
    assert clamped[-1].source_end_sec >= 0.46
    assert clamped[-1].edited_end_sec <= 0.92

    muted = np.zeros_like(audio)
    untouched = _clamp_words_to_speech_end(words, muted, sample_rate)
    assert untouched[-1].source_end_sec == pytest.approx(2.1)


def test_hyphen_tokens_merged_into_single_word() -> None:
    for tokens in (
        [("e", 0.0, 0.2), ("-mail", 0.2, 0.5)],
        [("e", 0.0, 0.15), ("-", 0.15, 0.25), ("mail", 0.25, 0.5)],
    ):
        transcript = _transcript(
            tokens,
            sentence_start=0.0,
            sentence_end=0.5,
            duration=1.0,
        )
        chunks = build_caption_chunks(
            transcript,
            [{"start_sec": 0.0, "end_sec": 1.0}],
            preset="editorial_gold",
            tail_linger_sec=0.0,
        )
        texts = [word.text for chunk in chunks for word in chunk.words]
        assert texts == ["e-mail"]


def test_final_word_duration_cap_with_gap() -> None:
    long_sentence = EditedSentence(
        id=0,
        edited_start_sec=0.0,
        edited_end_sec=2.0,
        source_start_sec=0.0,
        source_end_sec=2.0,
        text="casa",
        words=[
            EditedWord(
                word="casa",
                edited_start_sec=0.0,
                edited_end_sec=2.0,
                source_start_sec=0.0,
                source_end_sec=2.0,
            )
        ],
    )
    next_sentence = EditedSentence(
        id=1,
        edited_start_sec=3.0,
        edited_end_sec=3.5,
        source_start_sec=3.0,
        source_end_sec=3.5,
        text="depois",
        words=[
            EditedWord(
                word="depois",
                edited_start_sec=3.0,
                edited_end_sec=3.5,
                source_start_sec=3.0,
                source_end_sec=3.5,
            )
        ],
    )
    transcript = EditedTranscript(
        source_video="/tmp/source.mp4",
        width=1920,
        height=1080,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=4.0,
        sentences=[long_sentence, next_sentence],
    )
    chunks = build_caption_chunks(
        transcript,
        [{"start_sec": 0.0, "end_sec": 4.0}],
        preset="editorial_gold",
        tail_linger_sec=0.0,
    )
    # cap = max(0.45, min(1.25, 4*0.11+0.22)) = 0.66
    assert chunks[0].words[0].end_sec == pytest.approx(0.66, abs=0.02)


def test_aligner_partial_cut_cache_reason_trimmed_clips(
    tmp_path: Path,
) -> None:
    source = _make_mp4(tmp_path / "source.mp4")
    first = _transcript(
        [("um", 1.0, 1.2), ("dois", 1.2, 1.4)],
        sentence_start=1.0,
        sentence_end=1.6,
        duration=4.0,
    )
    second = EditedSentence(
        id=1,
        edited_start_sec=2.5,
        edited_end_sec=3.1,
        source_start_sec=2.5,
        source_end_sec=3.1,
        text="tres quatro",
        words=[
            EditedWord(
                word="tres",
                edited_start_sec=2.5,
                edited_end_sec=2.8,
                source_start_sec=2.5,
                source_end_sec=2.8,
            ),
            EditedWord(
                word="quatro",
                edited_start_sec=2.8,
                edited_end_sec=3.1,
                source_start_sec=2.8,
                source_end_sec=3.1,
            ),
        ],
    )
    transcript = first.model_copy(update={"sentences": [first.sentences[0], second]})
    cut_file = _cut_words_file(
        tmp_path / "aligned_words.json",
        [
            {
                "index": 0,
                "text": "um",
                "start_sample": 50400,
                "end_sample": 60000,
            },
            {
                "index": 1,
                "text": "dois",
                "start_sample": 60000,
                "end_sample": 69600,
            },
        ],
    )

    class FakeAligner:
        def align_words(self, audio, sample_rate, words):
            return [(0.0, 0.3)] * len(words)

    _aligned, info = align_transcript_ranges(
        transcript,
        source,
        [(0.0, 4.0)],
        mode="auto",
        model_loader=lambda model_id, *, device: FakeAligner(),
        cache_dir=tmp_path / "cache-partial",
        cut_aligned_words_path=cut_file,
    )
    assert info["reused_cut_alignments"] == 1
    assert info["reuse_reason"] == ("cut_cache_only_covers_trimmed_clips")


def test_clamp_chunks_to_edited_audio_stretched_word() -> None:
    from vf_captions.aligner import clamp_chunks_to_edited_audio
    from vf_captions.models import CaptionChunk, CaptionWordTiming
    from vf_captions.presets import resolve_preset

    sample_rate = 16000
    tone = np.sin(2 * np.pi * 440 * np.arange(int(1.2 * sample_rate)) / sample_rate) * 0.5
    audio = np.concatenate([tone, np.zeros(int(3.8 * sample_rate))]).astype(np.float32)
    preset = resolve_preset("editorial_gold", 1920, 1080)
    chunk = CaptionChunk(
        words=[
            CaptionWordTiming(
                text="final",
                start_sec=1.0,
                end_sec=4.5,
                line_index=0,
            )
        ],
        start_sec=1.0,
        end_sec=4.5,
        preset=preset,
    )
    clamped, _n = clamp_chunks_to_edited_audio([chunk], audio, sample_rate)
    assert clamped[0].words[-1].end_sec <= 1.40
    assert clamped[0].words[-1].end_sec >= 1.28
    assert clamped[0].end_sec == clamped[0].words[-1].end_sec

    muted = CaptionChunk(
        words=[
            CaptionWordTiming(
                text="final",
                start_sec=1.0,
                end_sec=4.5,
                line_index=0,
            )
        ],
        start_sec=1.0,
        end_sec=4.5,
        preset=preset,
    )
    untouched, _n2 = clamp_chunks_to_edited_audio([muted], np.zeros_like(audio), sample_rate)
    assert untouched[0].words[-1].end_sec == pytest.approx(4.5)


def test_chunker_last_word_ceiling_without_audio() -> None:
    transcript = _transcript(
        [
            ("sol", 0.0, 0.3),
            ("brilha", 0.3, 3.3),
        ],
        sentence_start=0.0,
        sentence_end=3.3,
        duration=3.4,
    )
    chunks = build_caption_chunks(
        transcript,
        [{"start_sec": 0.0, "end_sec": 3.4}],
        preset="yt_clean",
        tail_linger_sec=0.0,
    )
    last = chunks[-1].words[-1]
    assert last.text == "brilha"
    assert last.end_sec - last.start_sec <= 0.95
    assert last.end_sec <= chunks[-1].end_sec <= last.end_sec + 0.12 + 1e-6


def test_aligner_textual_reuse_with_temporal_shift(
    tmp_path: Path,
) -> None:
    source = _make_mp4(tmp_path / "source.mp4")
    transcript = _transcript(
        [
            ("um", 6.05, 6.25),
            ("dois", 6.25, 6.45),
        ],
        sentence_start=6.0,
        sentence_end=6.6,
        duration=8.0,
    )
    cut_file = _cut_words_file(
        tmp_path / "aligned_words.json",
        [
            {
                "index": 0,
                "text": "um",
                "start_sample": 50400,
                "end_sample": 60000,
            },
            {
                "index": 1,
                "text": "dois",
                "start_sample": 60000,
                "end_sample": 69600,
            },
        ],
    )

    def exploding_loader(model_id: str, *, device: str):
        raise AssertionError("CTC model must not be loaded on reuse")

    aligned, info = align_transcript_ranges(
        transcript,
        source,
        [(0.0, 8.0)],
        mode="ctc",
        model_loader=exploding_loader,
        cache_dir=tmp_path / "aligner-cache",
        cut_aligned_words_path=cut_file,
    )
    assert info["applied"] is True
    assert info["reused_cut_alignments"] == 1
    sentence = aligned.sentences[0]
    assert sentence.words[0].source_start_sec == pytest.approx(6.05)
    assert sentence.words[-1].source_end_sec == pytest.approx(6.45)
    assert sentence.words[-1].edited_end_sec == pytest.approx(6.45)


def test_aligner_textual_reuse_picks_nearest_occurrence(
    tmp_path: Path,
) -> None:
    source = _make_mp4(tmp_path / "source.mp4")
    transcript = _transcript(
        [
            ("um", 198.0, 198.2),
            ("dois", 198.2, 198.4),
        ],
        sentence_start=198.0,
        sentence_end=198.6,
        duration=210.0,
    )
    cut_file = _cut_words_file(
        tmp_path / "aligned_words.json",
        [
            {
                "index": 0,
                "text": "um",
                "start_sample": 480000,
                "end_sample": 504000,
            },
            {
                "index": 1,
                "text": "dois",
                "start_sample": 504000,
                "end_sample": 528000,
            },
            {
                "index": 2,
                "text": "um",
                "start_sample": 9600000,
                "end_sample": 9609600,
            },
            {
                "index": 3,
                "text": "dois",
                "start_sample": 9609600,
                "end_sample": 9619200,
            },
        ],
    )

    def exploding_loader(model_id: str, *, device: str):
        raise AssertionError("CTC model must not be loaded on reuse")

    aligned, info = align_transcript_ranges(
        transcript,
        source,
        [(0.0, 210.0)],
        mode="ctc",
        model_loader=exploding_loader,
        cache_dir=tmp_path / "aligner-cache",
        cut_aligned_words_path=cut_file,
    )
    assert info["reused_cut_alignments"] == 1
    sentence = aligned.sentences[0]
    # Nearest occurrence (t=200 s, 0.2 s words) wins over t=10 s (0.5 s).
    assert sentence.words[0].source_start_sec == pytest.approx(198.0)
    assert sentence.words[0].source_end_sec == pytest.approx(198.2)
    assert sentence.words[1].source_end_sec == pytest.approx(198.4)


def test_clamp_chunks_internal_long_word() -> None:
    from vf_captions.aligner import clamp_chunks_to_edited_audio
    from vf_captions.models import CaptionChunk, CaptionWordTiming
    from vf_captions.presets import resolve_preset

    sample_rate = 16000

    def _tone(seconds: float) -> np.ndarray:
        return np.sin(2 * np.pi * 440 * np.arange(int(seconds * sample_rate)) / sample_rate) * 0.5

    audio = np.concatenate([_tone(1.0), np.zeros(sample_rate), _tone(1.0)]).astype(np.float32)
    preset = resolve_preset("editorial_gold", 1920, 1080)
    chunk = CaptionChunk(
        words=[
            CaptionWordTiming(text="aa", start_sec=0.0, end_sec=0.5, line_index=0),
            CaptionWordTiming(text="longa", start_sec=0.5, end_sec=2.0, line_index=0),
            CaptionWordTiming(text="cc", start_sec=2.0, end_sec=2.5, line_index=0),
        ],
        start_sec=0.0,
        end_sec=2.5,
        preset=preset,
    )
    clamped, count = clamp_chunks_to_edited_audio([chunk], audio, sample_rate)
    assert count == 1
    assert clamped[0].words[1].end_sec <= 1.2
    assert clamped[0].words[1].end_sec >= 1.0


def _ass_times_cs(ass_text: str) -> list[tuple[int, int]]:
    def _cs(stamp: str) -> int:
        _h, rest = stamp.split(":", 1)
        minutes, rest = rest.split(":", 1)
        seconds, centis = rest.split(".")
        return int(minutes) * 6000 + int(seconds) * 100 + int(centis)

    rows = []
    for line in ass_text.splitlines():
        if line.startswith("Dialogue:"):
            parts = line.split(",", 3)
            rows.append((_cs(parts[1]), _cs(parts[2])))
    return rows


def test_render_ass_inter_chunk_monotonic_centiseconds() -> None:
    from vf_captions.models import CaptionChunk, CaptionWordTiming
    from vf_captions.presets import resolve_preset

    preset = resolve_preset("editorial_gold", 1920, 1080)
    chunks = [
        CaptionChunk(
            words=[CaptionWordTiming(text="aa", start_sec=0.5, end_sec=1.004, line_index=0)],
            start_sec=0.5,
            end_sec=1.004,
            preset=preset,
        ),
        CaptionChunk(
            words=[CaptionWordTiming(text="bb", start_sec=1.005, end_sec=1.5, line_index=0)],
            start_sec=1.005,
            end_sec=1.5,
            preset=preset,
        ),
    ]
    for mode in ("active_word", "karaoke_fill"):
        rows = _ass_times_cs(render_ass(chunks, mode))  # type: ignore[arg-type]
        assert rows
        for (_prev_start, prev_end), (start, end) in zip(rows, rows[1:], strict=False):
            assert start >= prev_end
            assert end >= start + 1


def test_short_job_reuses_propagated_aligned_words(
    tmp_path: Path,
) -> None:
    from vf_core.contracts import JobState, write_json_atomic
    from vf_core.envelope import BaseTimeline
    from vf_core.kdenlive import (
        KdenliveAsset,
        KdenliveClipItem,
        KdenliveProfile,
        KdenliveTrackSpec,
    )

    from vf_captions.pipeline import generate_captions_project

    work = tmp_path / "short"
    work.mkdir(parents=True)
    video = work / "source.mp4"
    run_ffmpeg_safe(
        [
            find_ffmpeg(),
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=320x180:rate=30:duration=4",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=48000:duration=4",
            "-t",
            "4",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-ar",
            "48000",
            "-ac",
            "2",
            str(video),
        ],
        timeout=120.0,
        stage="short_reuse_video",
    )
    clip = KdenliveClipItem(
        asset_id="source",
        timeline_in_frame=0,
        source_in_frame=30,
        duration_frames=60,
        av_group_key="cut-1",
    )
    base = BaseTimeline(
        source_video=str(video.resolve()),
        edited_duration_sec=2.0,
        profile=KdenliveProfile(width=1080, height=1920, fps_num=30, fps_den=1),
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(video.resolve()),
                kind="video",
                duration_frames=120,
                width=320,
                height=180,
                fps_num=30,
                fps_den=1,
            )
        ],
        tracks=[
            KdenliveTrackSpec(name="A1", kind="audio", clips=[clip]),
            KdenliveTrackSpec(name="V1", kind="video", clips=[clip]),
        ],
    )
    base_path = work / "base_timeline.json"
    write_json_atomic(base_path, base)
    word_specs = [
        ("fala", 0.0, 0.5, 1.0, 1.5),
        ("simulada", 0.5, 1.0, 1.5, 2.0),
        ("teste", 1.0, 2.0, 2.0, 3.0),
    ]
    transcript = EditedTranscript(
        source_video=str(video.resolve()),
        width=1080,
        height=1920,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=2.0,
        sentences=[
            EditedSentence(
                id=0,
                edited_start_sec=0.0,
                edited_end_sec=2.0,
                source_start_sec=1.0,
                source_end_sec=3.0,
                text="fala simulada teste",
                words=[
                    EditedWord(
                        word=word,
                        edited_start_sec=es,
                        edited_end_sec=ee,
                        source_start_sec=ss,
                        source_end_sec=se,
                    )
                    for word, es, ee, ss, se in word_specs
                ],
            )
        ],
    )
    transcript_path = work / "edited_transcript.json"
    write_json_atomic(transcript_path, transcript)
    aligned_path = work / "aligned_words.json"
    aligned_path.write_text(
        json.dumps(
            {
                "version": "vf-cut-test",
                "entries": {
                    "c1": [
                        {
                            "text": "fala",
                            "start_sample": 48000,
                            "end_sample": 72000,
                        },
                        {
                            "text": "simulada",
                            "start_sample": 72000,
                            "end_sample": 96000,
                        },
                        {
                            "text": "teste",
                            "start_sample": 96000,
                            "end_sample": 144000,
                        },
                    ]
                },
            }
        ),
        encoding="utf-8",
    )
    job = JobState(
        job_id="short_01",
        project_dir=str(work),
        source_video=str(video.resolve()),
        base_video="",
        base_timeline_path=str(base_path.resolve()),
        edited_transcript_path=str(transcript_path.resolve()),
        cut_aligned_words_path=str(aligned_path.resolve()),
        completed_stages=["cut", "shorts"],
        manifests={},
    )
    job_path = work / "job_state.json"
    write_json_atomic(job_path, job)

    result = generate_captions_project(
        output_dir=tmp_path / "out",
        job_state_path=job_path,
        caption_mode="full",
        align_words="auto",
    )
    assert result.reused_cut_alignments >= 1
    assert result.alignment_applied is True


def test_smart_hygiene_capitalizes_and_glues_punctuation() -> None:
    from vf_captions.chunker import build_caption_chunks

    transcript = _transcript(
        [
            ("e", 0.0, 0.4),
            ("numa", 0.4, 0.8),
            ("entrevista", 0.8, 1.4),
            (",", 1.4, 1.5),
            ("OpenAI", 1.5, 2.2),
            ("disse", 2.2, 2.8),
        ],
        sentence_start=0.0,
        sentence_end=2.8,
        duration=3.0,
    )
    chunks = build_caption_chunks(
        transcript,
        [{"start_sec": 0.0, "end_sec": 2.8}],
        preset="editorial_gold",
        smart_hygiene=True,
    )
    texts = [word.text for chunk in chunks for word in chunk.words]
    assert texts[0] == "E"
    assert "," not in texts
    assert "entrevista," in texts
    assert "OpenAI" in texts


def test_short_job_reuses_edited_format_aligned_words(
    tmp_path: Path,
) -> None:
    from vf_core.contracts import JobState, write_json_atomic
    from vf_core.envelope import BaseTimeline
    from vf_core.kdenlive import (
        KdenliveAsset,
        KdenliveClipItem,
        KdenliveProfile,
        KdenliveTrackSpec,
    )

    from vf_captions.pipeline import generate_captions_project

    work = tmp_path / "short"
    work.mkdir(parents=True)
    video = _make_mp4(work / "source.mp4")
    clip = KdenliveClipItem(
        asset_id="source",
        timeline_in_frame=0,
        source_in_frame=30,
        duration_frames=60,
        av_group_key="cut-1",
    )
    base = BaseTimeline(
        source_video=str(video.resolve()),
        edited_duration_sec=2.0,
        profile=KdenliveProfile(width=1080, height=1920, fps_num=30, fps_den=1),
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(video.resolve()),
                kind="video",
                duration_frames=120,
                width=320,
                height=180,
                fps_num=30,
                fps_den=1,
            )
        ],
        tracks=[
            KdenliveTrackSpec(name="A1", kind="audio", clips=[clip]),
            KdenliveTrackSpec(name="V1", kind="video", clips=[clip]),
        ],
    )
    base_path = work / "base_timeline.json"
    write_json_atomic(base_path, base)
    word_specs = [
        ("fala", 0.0, 0.5, 1.0, 1.5),
        ("simulada", 0.5, 1.0, 1.5, 2.0),
        ("teste", 1.0, 2.0, 2.0, 3.0),
    ]
    transcript = EditedTranscript(
        source_video=str(video.resolve()),
        width=1080,
        height=1920,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=2.0,
        sentences=[
            EditedSentence(
                id=0,
                edited_start_sec=0.0,
                edited_end_sec=2.0,
                source_start_sec=1.0,
                source_end_sec=3.0,
                text="fala simulada teste",
                words=[
                    EditedWord(
                        word=word,
                        edited_start_sec=es,
                        edited_end_sec=ee,
                        source_start_sec=ss,
                        source_end_sec=se,
                    )
                    for word, es, ee, ss, se in word_specs
                ],
            )
        ],
    )
    transcript_path = work / "edited_transcript.json"
    write_json_atomic(transcript_path, transcript)
    aligned_path = work / "aligned_words.json"
    aligned_path.write_text(
        json.dumps(
            {
                "version": "vf-cut-test",
                "entries": {
                    "c1": [
                        {
                            "text": "fala",
                            "edited_start_sec": 0.0,
                            "edited_end_sec": 0.5,
                        },
                        {
                            "text": "simulada",
                            "edited_start_sec": 0.5,
                            "edited_end_sec": 1.0,
                        },
                        {
                            "text": "teste",
                            "edited_start_sec": 1.0,
                            "edited_end_sec": 2.0,
                        },
                    ]
                },
            }
        ),
        encoding="utf-8",
    )
    job = JobState(
        job_id="short_01",
        project_dir=str(work),
        source_video=str(video.resolve()),
        base_video="",
        base_timeline_path=str(base_path.resolve()),
        edited_transcript_path=str(transcript_path.resolve()),
        cut_aligned_words_path=str(aligned_path.resolve()),
        completed_stages=["cut", "shorts"],
        manifests={},
    )
    job_path = work / "job_state.json"
    write_json_atomic(job_path, job)

    result = generate_captions_project(
        output_dir=tmp_path / "out",
        job_state_path=job_path,
        caption_mode="full",
        align_words="auto",
    )
    assert result.reused_cut_alignments >= 1


def test_embedded_ctc_words_reused_without_model(
    tmp_path: Path,
) -> None:
    from vf_captions.aligner import align_transcript_ranges

    words = [
        EditedWord(
            word=text,
            edited_start_sec=start,
            edited_end_sec=end,
            source_start_sec=start,
            source_end_sec=end,
            timing_source="ctc",
        )
        for text, start, end in [
            ("fala", 0.0, 0.5),
            ("simulada", 0.5, 1.0),
        ]
    ]
    transcript = EditedTranscript(
        source_video="/tmp/source.mp4",
        width=1920,
        height=1080,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=2.0,
        sentences=[
            EditedSentence(
                id=0,
                edited_start_sec=0.0,
                edited_end_sec=1.0,
                source_start_sec=0.0,
                source_end_sec=1.0,
                text="fala simulada",
                words=words,
            )
        ],
    )

    def exploding_loader(*_args, **_kwargs):
        raise AssertionError("CTC model must not load for embedded reuse")

    aligned, info = align_transcript_ranges(
        transcript,
        tmp_path / "missing.mp4",
        [(0.0, 1.0)],
        mode="auto",
        model_loader=exploding_loader,
    )
    assert info["applied"] is True
    assert info["reused_cut_alignments"] == 1
    assert info["device_used"] == "embedded_ctc"
    assert aligned.sentences[0].words[1].edited_start_sec == 0.5


def test_aligner_five_sentences_single_ffmpeg_extraction(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_captions import aligner as aligner_module

    source = _make_mp4(tmp_path / "five_sentences.mp4")
    sentences = []
    for index in range(5):
        start = index * 0.32
        end = start + 0.28
        sentences.append(
            EditedSentence(
                id=index,
                edited_start_sec=start,
                edited_end_sec=end,
                source_start_sec=start,
                source_end_sec=end,
                text=f"frase {index} aqui",
                words=[
                    EditedWord(
                        word="frase",
                        edited_start_sec=start,
                        edited_end_sec=start + 0.14,
                        source_start_sec=start,
                        source_end_sec=start + 0.14,
                    ),
                    EditedWord(
                        word="aqui",
                        edited_start_sec=start + 0.14,
                        edited_end_sec=end,
                        source_start_sec=start + 0.14,
                        source_end_sec=end,
                    ),
                ],
            )
        )
    transcript = EditedTranscript(
        source_video=str(source.resolve()),
        width=320,
        height=180,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=2.0,
        sentences=sentences,
    )
    commands: list[list[str]] = []
    real_run = aligner_module.run_ffmpeg_safe

    def counting_run(command, **kwargs):
        commands.append([str(part) for part in command])
        return real_run(command, **kwargs)

    monkeypatch.setattr(aligner_module, "run_ffmpeg_safe", counting_run)

    class FakeAligner:
        def align_words(self, audio, sample_rate, words):
            return [(0.05, 0.12), (0.12, 0.2)]

    aligned, info = align_transcript_ranges(
        transcript,
        source,
        [(0.0, 2.0)],
        mode="ctc",
        model_loader=lambda model_id, *, device: FakeAligner(),
        cache_dir=tmp_path / "five-cache",
    )
    assert info["applied"] is True
    assert info["aligned_sentences"] == 5
    assert len(commands) == 1
    assert aligned.sentences[-1].words


def test_aligner_all_disk_cached_skips_ffmpeg_and_model(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_captions import aligner as aligner_module

    source = _make_mp4(tmp_path / "cached_source.mp4")
    transcript = _transcript(
        [("um", 1.0, 1.2), ("dois", 1.2, 1.4)],
        sentence_start=1.0,
        sentence_end=1.6,
        duration=2.0,
    )

    class FakeAligner:
        def align_words(self, audio, sample_rate, words):
            return [(0.15, 0.25), (0.25, 0.35)]

    cache_dir = tmp_path / "cached-aligner"
    align_transcript_ranges(
        transcript,
        source,
        [(0.0, 2.0)],
        mode="ctc",
        model_loader=lambda model_id, *, device: FakeAligner(),
        cache_dir=cache_dir,
    )

    def fail_ffmpeg(*args, **kwargs):
        _ = args, kwargs
        raise AssertionError("FFmpeg must not run for fully cached CTC")

    def fail_loader(*args, **kwargs):
        _ = args, kwargs
        raise AssertionError("model must not load for fully cached CTC")

    monkeypatch.setattr(aligner_module, "run_ffmpeg_safe", fail_ffmpeg)
    cached, info = align_transcript_ranges(
        transcript,
        source,
        [(0.0, 2.0)],
        mode="ctc",
        model_loader=fail_loader,
        cache_dir=cache_dir,
    )
    assert info["applied"] is True
    assert cached.sentences[0].words


def test_load_edited_audio_16k_single_ffmpeg_for_eight_clips(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_core.contracts import JobState
    from vf_core.envelope import BaseTimeline
    from vf_core.kdenlive import (
        KdenliveAsset,
        KdenliveClipItem,
        KdenliveProfile,
        KdenliveTrackSpec,
    )

    from vf_captions import pipeline as captions_pipeline

    video = _make_mp4(tmp_path / "eight_clips.mp4")
    clips = [
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=index * 5,
            source_in_frame=index * 5,
            duration_frames=4,
            av_group_key=f"cut-{index}",
        )
        for index in range(8)
    ]
    base = BaseTimeline(
        source_video=str(video.resolve()),
        edited_duration_sec=2.0,
        profile=KdenliveProfile(width=320, height=180, fps_num=30, fps_den=1),
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(video.resolve()),
                kind="video",
                duration_frames=60,
                width=320,
                height=180,
                fps_num=30,
                fps_den=1,
            )
        ],
        tracks=[
            KdenliveTrackSpec(name="A1", kind="audio", clips=clips),
            KdenliveTrackSpec(name="V1", kind="video", clips=clips),
        ],
    )
    base_path = tmp_path / "base_timeline.json"
    write_json_atomic(base_path, base)
    job = JobState(
        job_id="captions-audio",
        project_dir=str(tmp_path),
        source_video=str(video.resolve()),
        base_timeline_path=str(base_path.resolve()),
        edited_transcript_path="",
        completed_stages=[],
        manifests={},
    )
    job_path = tmp_path / "job_state.json"
    write_json_atomic(job_path, job)
    calls: list[tuple[float, float]] = []
    original_extract = captions_pipeline._extract_window

    def counting_extract(source, start_sec, end_sec, output):
        calls.append((float(start_sec), float(end_sec)))
        return original_extract(source, start_sec, end_sec, output)

    monkeypatch.setattr(captions_pipeline, "_extract_window", counting_extract)
    loaded = captions_pipeline._load_edited_audio_16k(
        job,
        job_path,
        tmp_path / "out",
    )
    assert loaded is not None
    audio, sample_rate = loaded
    assert sample_rate == 16000
    assert audio.size > 0
    assert len(calls) == 1


def test_clear_aligner_model_cache_rebuilds_model(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_captions import aligner as aligner_module

    created: list[tuple[str, str]] = []

    class FakeCtc:
        def __init__(self, model_id: str, *, device: str) -> None:
            created.append((model_id, device))

    monkeypatch.setattr(aligner_module, "_CtcWordAligner", FakeCtc)
    aligner_module.clear_aligner_model_cache()
    try:
        first = aligner_module._load_default_aligner("model-x", device="cpu")
        second = aligner_module._load_default_aligner("model-x", device="cpu")
        assert first is second
        assert created == [("model-x", "cpu")]
        aligner_module.clear_aligner_model_cache()
        third = aligner_module._load_default_aligner("model-x", device="cpu")
        assert third is not first
        assert len(created) == 2
    finally:
        aligner_module.clear_aligner_model_cache()


def test_clamp_chunks_with_envelope_db() -> None:
    from vf_captions.aligner import clamp_chunks_to_edited_audio
    from vf_captions.models import CaptionChunk, CaptionWordTiming
    from vf_captions.presets import resolve_preset

    preset = resolve_preset("editorial_gold", 1920, 1080)
    chunk = CaptionChunk(
        words=[
            CaptionWordTiming(
                text="final",
                start_sec=1.0,
                end_sec=4.5,
                line_index=0,
            )
        ],
        start_sec=1.0,
        end_sec=4.5,
        preset=preset,
    )
    envelope_db = [-20.0] * 120 + [-60.0] * 380
    clamped, count = clamp_chunks_to_edited_audio(
        [chunk],
        np.zeros(0),
        16000,
        envelope_db=envelope_db,
    )
    assert count == 1
    assert clamped[0].words[-1].end_sec <= 1.40
    assert clamped[0].end_sec == clamped[0].words[-1].end_sec


def test_generate_inherits_job_channel_profile(
    tmp_path: Path,
) -> None:
    from vf_core.contracts import JobState as _JobState
    from vf_core.envelope import BaseTimeline
    from vf_core.kdenlive import (
        KdenliveAsset,
        KdenliveClipItem,
        KdenliveProfile,
        KdenliveTrackSpec,
    )

    from vf_captions.pipeline import generate_captions_project

    work = tmp_path / "job"
    work.mkdir(parents=True)
    video = _make_mp4(work / "source.mp4")
    clip = KdenliveClipItem(
        asset_id="source",
        timeline_in_frame=0,
        source_in_frame=0,
        duration_frames=60,
        av_group_key="cut-1",
    )
    base = BaseTimeline(
        source_video=str(video.resolve()),
        edited_duration_sec=2.0,
        profile=KdenliveProfile(width=1080, height=1920, fps_num=30, fps_den=1),
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(video.resolve()),
                kind="video",
                duration_frames=120,
                width=320,
                height=180,
                fps_num=30,
                fps_den=1,
            )
        ],
        tracks=[
            KdenliveTrackSpec(name="A1", kind="audio", clips=[clip]),
            KdenliveTrackSpec(name="V1", kind="video", clips=[clip]),
        ],
    )
    base_path = work / "base_timeline.json"
    write_json_atomic(base_path, base)
    transcript = _transcript(
        [("fala", 0.0, 0.5), ("simulada", 0.5, 1.0)],
        sentence_start=0.0,
        sentence_end=1.0,
        duration=2.0,
    )
    transcript_path = work / "edited_transcript.json"
    write_json_atomic(transcript_path, transcript)
    job = _JobState(
        job_id="cap-job",
        project_dir=str(work),
        source_video=str(video.resolve()),
        base_video="",
        base_timeline_path=str(base_path.resolve()),
        edited_transcript_path=str(transcript_path.resolve()),
        channel_profile="bernardes_ai",
        completed_stages=["cut"],
        manifests={},
    )
    job_path = work / "job_state.json"
    write_json_atomic(job_path, job)
    result = generate_captions_project(
        output_dir=tmp_path / "out",
        job_state_path=job_path,
        caption_mode="full",
        preset="auto",
        align_words="off",
    )
    assert result.preset_used == "editorial_gold_media_bottom"


def _ass_events(ass_text: str) -> list[tuple[int, int, str]]:
    events: list[tuple[int, int, str]] = []

    def _cs(stamp: str) -> int:
        parts = stamp.split(":")
        return int(parts[0]) * 360000 + int(parts[1]) * 6000 + int(float(parts[2]) * 100)

    for line in ass_text.splitlines():
        if not line.startswith("Dialogue:"):
            continue
        fields = line.split(",", 9)
        events.append((_cs(fields[1]), _cs(fields[2]), fields[9]))
    return events


def _chunk_words(
    preset,
    specs: list[tuple[str, float, float]],
    *,
    start: float,
    end: float,
):
    from vf_captions.models import CaptionChunk, CaptionWordTiming

    return CaptionChunk(
        words=[
            CaptionWordTiming(text=text, start_sec=s, end_sec=e, line_index=0)
            for text, s, e in specs
        ],
        start_sec=start,
        end_sec=end,
        preset=preset,
    )


def test_ass_intra_chunk_contiguity_and_fad_rules() -> None:
    from vf_captions.ass_writer import render_ass
    from vf_captions.presets import resolve_preset

    preset = resolve_preset("editorial_gold", 1920, 1080)
    chunk = _chunk_words(
        preset,
        [
            ("a", 0.0, 0.40),
            ("b", 0.48, 0.90),
            ("c", 0.98, 1.40),
            ("d", 1.48, 1.90),
        ],
        start=0.0,
        end=2.02,
    )
    events = _ass_events(render_ass([chunk]))
    assert len(events) == 4
    for index in range(len(events) - 1):
        assert events[index][1] == events[index + 1][0]
    fad_indexes = [i for i, event in enumerate(events) if "\\fad" in event[2]]
    assert fad_indexes == [0]


def test_ass_bridge_and_silence_gap() -> None:
    from vf_captions.ass_writer import render_ass
    from vf_captions.presets import resolve_preset

    preset = resolve_preset("editorial_gold", 1920, 1080)
    first = _chunk_words(
        preset,
        [("a", 0.0, 0.9), ("b", 0.98, 1.9)],
        start=0.0,
        end=2.02,
    )
    second = _chunk_words(
        preset,
        [("c", 2.15, 2.6), ("d", 2.68, 3.1)],
        start=2.15,
        end=3.22,
    )
    third = _chunk_words(preset, [("e", 5.5, 6.0)], start=5.5, end=6.12)
    events = _ass_events(render_ass([first, second, third]))
    assert len(events) == 5
    # Bridged: chunk1 last end == chunk2 first start (gap 0.25 s).
    assert events[1][1] == events[2][0]
    # Silence > 0.40 s preserved before third chunk.
    assert events[4][0] - events[3][1] > 40
    boundary_fad = [i for i, event in enumerate(events) if "\\fad" in event[2] and i in (1, 2, 3)]
    assert boundary_fad == []


def test_chunker_applies_range_caption_size_and_position() -> None:
    words = [(f"palavra{index}", index * 0.5, index * 0.5 + 0.4) for index in range(12)]
    transcript = _transcript(words, sentence_start=0.0, sentence_end=6.0, duration=30.0)
    chunks = build_caption_chunks(
        transcript,
        [
            {
                "start_sec": 0.0,
                "end_sec": 10.0,
                "caption_size": "grande",
                "caption_position": "center",
            }
        ],
        preset="editorial_gold",
    )
    assert chunks
    for chunk in chunks:
        assert chunk.caption_size == "grande"
        assert chunk.caption_position == "center"
        assert chunk.preset.name.endswith("_grande_center")
        assert chunk.preset.alignment == 5
        assert chunk.preset.max_words_per_line == 3
        lines: dict[int, int] = {}
        for word in chunk.words:
            lines[word.line_index] = lines.get(word.line_index, 0) + 1
        assert all(count <= 3 for count in lines.values())


def test_aligner_reuses_vf_decup_exported_aligned_words(
    tmp_path: Path,
) -> None:
    source = _make_mp4(tmp_path / "source_decup.mp4")
    transcript = _transcript(
        [
            ("um", 1.0, 1.2),
            ("dois", 1.2, 1.4),
        ],
        sentence_start=1.0,
        sentence_end=1.6,
        duration=2.0,
    )
    calls: list[str] = []

    def exploding_loader(model_id: str, *, device: str):
        calls.append(model_id)
        raise AssertionError("CTC model must not load on vf-decoup reuse")

    exported = tmp_path / "aligned_words_decup.json"
    exported.write_text(
        json.dumps(
            {
                "version": "0.5.0",
                "entries": {
                    "0": [
                        {
                            "index": 0,
                            "text": "um",
                            "start_sample": 50400,
                            "end_sample": 60000,
                        },
                        {
                            "index": 1,
                            "text": "dois",
                            "start_sample": 60000,
                            "end_sample": 69600,
                        },
                    ]
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    aligned, info = align_transcript_ranges(
        transcript,
        source,
        [(0.0, 2.0)],
        mode="ctc",
        model_loader=exploding_loader,
        cache_dir=tmp_path / "decup-aligner-cache",
        cut_aligned_words_path=exported,
    )
    assert calls == []
    assert info["reused_cut_alignments"] == len(transcript.sentences)
    assert info["reused_cut_alignments"] > 0
    assert info["reason"] == "reused_cut_alignments"
    assert aligned.sentences[0].words[0].source_start_sec == pytest.approx(1.05)
    assert aligned.sentences[0].words[-1].source_end_sec == pytest.approx(1.45)

    list_exported = tmp_path / "aligned_words_decup_list.json"
    list_exported.write_text(
        json.dumps(
            {
                "version": "1.0",
                "sample_rate": 48000,
                "entries": [
                    {
                        "text": "um",
                        "start_sample": 50400,
                        "end_sample": 60000,
                    },
                    {
                        "text": "dois",
                        "start_sample": 60000,
                        "end_sample": 69600,
                    },
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    aligned_list, info_list = align_transcript_ranges(
        transcript,
        source,
        [(0.0, 2.0)],
        mode="ctc",
        model_loader=exploding_loader,
        cache_dir=tmp_path / "decup-aligner-cache-list",
        cut_aligned_words_path=list_exported,
    )
    assert calls == []
    assert info_list["reused_cut_alignments"] == len(transcript.sentences)
    assert aligned_list.sentences[0].words[-1].source_end_sec == pytest.approx(1.45)



def test_hygiene_chunk_preserves_timestamps_after_loose_punctuation() -> None:
    from vf_captions.chunker import _hygiene_chunk
    from vf_captions.models import CaptionChunk, CaptionWordTiming
    from vf_captions.presets import resolve_preset

    chunk = CaptionChunk(
        words=[
            CaptionWordTiming(text="olá", start_sec=0.0, end_sec=0.4, line_index=0),
            CaptionWordTiming(text=",", start_sec=0.4, end_sec=0.5, line_index=0),
            CaptionWordTiming(text="mundo", start_sec=0.8, end_sec=1.3, line_index=1),
        ],
        start_sec=0.0,
        end_sec=1.3,
        preset=resolve_preset("editorial_gold", 1920, 1080),
    )
    cleaned = _hygiene_chunk(chunk)
    assert [word.text for word in cleaned.words] == ["Olá,", "mundo"]
    assert cleaned.words[0].start_sec == pytest.approx(0.0)
    assert cleaned.words[0].end_sec == pytest.approx(0.5)
    assert cleaned.words[1].start_sec == pytest.approx(0.8)
    assert cleaned.words[1].end_sec == pytest.approx(1.3)
    assert cleaned.words[1].line_index == 1


def test_aligner_cache_key_isolates_different_source_videos(tmp_path: Path) -> None:
    import shutil

    from vf_captions import aligner as aligner_module
    from vf_captions.aligner import align_transcript_ranges

    source_a = _make_mp4(tmp_path / "source_a.mp4")
    source_b = tmp_path / "source_b.mp4"
    shutil.copyfile(source_a, source_b)
    transcript = _transcript(
        [
            ("um", 0.5, 0.7),
            ("dois", 0.7, 0.9),
        ],
        sentence_start=0.5,
        sentence_end=0.9,
        duration=2.0,
    )
    sentence = transcript.sentences[0]
    assert aligner_module._cache_key("model", sentence, "video-a") != (
        aligner_module._cache_key("model", sentence, "video-b")
    )
    calls = {"align": 0}

    class CountingAligner:
        def align_words(
            self,
            audio: object,
            sample_rate: int,
            words: list[str],
        ) -> list[tuple[float, float]]:
            _ = audio, sample_rate, words
            calls["align"] += 1
            return [(0.15, 0.35), (0.35, 0.55)]

    def loader(model_id: str, *, device: str) -> CountingAligner:
        _ = model_id, device
        return CountingAligner()

    cache_dir = tmp_path / "aligner-cache"
    align_transcript_ranges(
        transcript,
        source_a,
        [(0.0, 2.0)],
        mode="ctc",
        model_loader=loader,
        cache_dir=cache_dir,
    )
    align_transcript_ranges(
        transcript,
        source_b,
        [(0.0, 2.0)],
        mode="ctc",
        model_loader=loader,
        cache_dir=cache_dir,
    )
    assert calls["align"] == 2


def _caption_job_fixture(
    tmp_path: Path,
    transcript: EditedTranscript,
    *,
    name: str,
    cut_aligned_words_path: str = "",
    manifests: dict[str, str] | None = None,
) -> tuple[Path, Path]:
    from vf_core.contracts import JobState, write_json_atomic
    from vf_core.envelope import BaseTimeline
    from vf_core.kdenlive import (
        KdenliveAsset,
        KdenliveClipItem,
        KdenliveProfile,
        KdenliveTrackSpec,
    )

    work = tmp_path / name
    work.mkdir(parents=True, exist_ok=True)
    video = work / "source.mp4"
    video.write_bytes(b"fake video for captions pipeline")
    frames = max(1, int(round(transcript.edited_duration_sec * 30)))
    profile = KdenliveProfile(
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
        source_video=str(video.resolve()),
        edited_duration_sec=transcript.edited_duration_sec,
        profile=profile,
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(video.resolve()),
                kind="video",
                duration_frames=frames,
                width=transcript.width,
                height=transcript.height,
                fps_num=30,
                fps_den=1,
            )
        ],
        tracks=[
            KdenliveTrackSpec(name="A1", kind="audio", clips=[clip]),
            KdenliveTrackSpec(name="V1", kind="video", clips=[clip]),
        ],
    )
    base_path = work / "base_timeline.json"
    write_json_atomic(base_path, base)
    transcript = transcript.model_copy(
        update={"source_video": str(video.resolve())}
    )
    transcript_path = work / "edited_transcript.json"
    write_json_atomic(transcript_path, transcript)
    job = JobState(
        job_id=name,
        project_dir=str(work),
        source_video=str(video.resolve()),
        base_video="",
        base_timeline_path=str(base_path.resolve()),
        edited_transcript_path=str(transcript_path.resolve()),
        cut_aligned_words_path=cut_aligned_words_path,
        completed_stages=["cut"],
        manifests=dict(manifests or {}),
    )
    job_path = work / "job_state.json"
    write_json_atomic(job_path, job)
    return work, job_path


@pytest.mark.parametrize("subdir", ["decup_work", "state"])
def test_pipeline_reuses_mms_aligned_words_without_ctc(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    subdir: str,
) -> None:
    from vf_captions import aligner as aligner_module
    from vf_captions.pipeline import generate_captions_project

    transcript = _transcript(
        [("um", 1.0, 1.2), ("dois", 1.2, 1.4)],
        sentence_start=1.0,
        sentence_end=1.6,
        duration=2.0,
    )
    work, job_path = _caption_job_fixture(
        tmp_path,
        transcript,
        name=f"mms-{subdir}",
    )
    decup_dir = work / subdir
    decup_dir.mkdir(parents=True, exist_ok=True)
    (decup_dir / "mms_aligned_words.json").write_text(
        json.dumps(
            {
                "version": "6.0",
                "backend": "mms_fa",
                "signature": "sig-test",
                "words": [
                    {
                        "word_id": 0,
                        "clip_id": 0,
                        "index_in_clip": 0,
                        "text": "um",
                        "norm_text": "um",
                        "phonetic_start_sample": 48000,
                        "phonetic_end_sample": 57600,
                        "acoustic_start_sample": 48000,
                        "acoustic_end_sample": 57600,
                    },
                    {
                        "word_id": 1,
                        "clip_id": 0,
                        "index_in_clip": 1,
                        "text": "dois",
                        "norm_text": "dois",
                        "phonetic_start_sample": 57600,
                        "phonetic_end_sample": 67200,
                        "acoustic_start_sample": 57600,
                        "acoustic_end_sample": 67200,
                    },
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    def exploding_loader(*_args: object, **_kwargs: object) -> object:
        raise AssertionError("CTC model must not load for mms_aligned_words reuse")

    monkeypatch.setattr(
        aligner_module,
        "_load_default_aligner",
        exploding_loader,
    )
    result = generate_captions_project(
        output_dir=tmp_path / f"mms-out-{subdir}",
        job_state_path=job_path,
        caption_mode="full",
        align_words="auto",
    )
    assert result.alignment_applied is True
    assert result.reused_cut_alignments >= 1
    assert result.reuse_reason == "ok"
    assert result.reused_cut_words_count == 2


def test_pipeline_inherits_text_corrections_from_cut_manifest(
    tmp_path: Path,
) -> None:
    from vf_core.contracts import JobState, read_json_model, write_json_atomic

    from vf_captions.pipeline import generate_captions_project

    transcript = _transcript(
        [("Semaltman", 0.0, 0.5), ("apresentou", 0.5, 1.0)],
        sentence_start=0.0,
        sentence_end=1.2,
        duration=2.0,
    )
    work, job_path = _caption_job_fixture(
        tmp_path,
        transcript,
        name="manifest-cut-corrections",
    )
    manifest_path = work / "manifests" / "cut.json"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(
        json.dumps(
            {"text_corrections": {"Semaltman": "Sam Altman"}},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    job = read_json_model(job_path, JobState).model_copy(
        update={"manifests": {"cut": str(manifest_path.resolve())}}
    )
    write_json_atomic(job_path, job)
    result = generate_captions_project(
        output_dir=tmp_path / "manifest-cut-out",
        job_state_path=job_path,
        caption_mode="full",
        align_words="off",
    )
    ass_text = Path(result.ass_path).read_text(encoding="utf-8")
    cleaned = __import__("re").sub(r"\{[^}]*\}", "", ass_text)
    assert "Sam Altman" in cleaned
    assert "Semaltman" not in cleaned


def test_quantize_and_render_ass_have_zero_overlap_and_positive_duration() -> None:
    from vf_captions.ass_writer import _quantize_events
    from vf_captions.models import CaptionChunk, CaptionWordTiming
    from vf_captions.presets import resolve_preset

    quantized = _quantize_events(
        [
            (0.80, 1.55, "style", "b"),
            (0.50, 1.20, "style", "a"),
            (0.50, 1.26, "style", "c"),
        ]
    )
    rows = [(int(round(start * 100)), int(round(end * 100))) for start, end, _s, _t in quantized]
    assert rows == sorted(rows, key=lambda item: item[0])
    for start_cs, end_cs in rows:
        assert end_cs > start_cs
    for (_prev_start, prev_end), (start, _end) in zip(
        rows,
        rows[1:],
        strict=False,
    ):
        assert prev_end <= start

    preset = resolve_preset("editorial_gold", 1920, 1080)
    chunks = [
        CaptionChunk(
            words=[
                CaptionWordTiming(
                    text="um",
                    start_sec=0.5,
                    end_sec=1.20,
                    line_index=0,
                )
            ],
            start_sec=0.5,
            end_sec=1.20,
            preset=preset,
        ),
        CaptionChunk(
            words=[
                CaptionWordTiming(
                    text="dois",
                    start_sec=1.19,
                    end_sec=1.80,
                    line_index=0,
                )
            ],
            start_sec=1.19,
            end_sec=1.80,
            preset=preset,
        ),
    ]
    rows = _ass_times_cs(render_ass(chunks))
    assert len(rows) >= 2
    assert rows == sorted(rows, key=lambda item: item[0])
    for start_cs, end_cs in rows:
        assert end_cs > start_cs
    for (_prev_start, prev_end), (start, _end) in zip(
        rows,
        rows[1:],
        strict=False,
    ):
        assert prev_end <= start


def test_chunker_rebalances_orphan_short_line_with_previous_line() -> None:
    transcript = _transcript(
        [
            ("primeira", 0.0, 0.4),
            ("palavra", 0.4, 0.8),
            ("de", 0.8, 1.0),
        ],
        sentence_start=0.0,
        sentence_end=1.0,
        duration=1.5,
    )
    chunks = build_caption_chunks(
        transcript,
        [{"start_sec": 0.0, "end_sec": 1.5}],
        preset="yt_clean",
        max_words_per_line=2,
        max_lines=2,
        tail_linger_sec=0.0,
    )
    assert chunks
    for chunk in chunks:
        lines: dict[int, list[str]] = {}
        for word in chunk.words:
            lines.setdefault(word.line_index, []).append(word.text)
        for texts in lines.values():
            joined = " ".join(texts)
            visible = joined.strip(".,;:!?…\"'()[]{}")
            assert len(visible) > 2, f"orphan line: {joined!r}"
            assert len(joined) <= 42

    single_previous_transcript = _transcript(
        [
            ("texto", 0.0, 0.4),
            ("e", 0.4, 0.6),
        ],
        sentence_start=0.0,
        sentence_end=0.6,
        duration=1.0,
    )
    merged_chunks = build_caption_chunks(
        single_previous_transcript,
        [{"start_sec": 0.0, "end_sec": 1.0}],
        preset="yt_clean",
        max_words_per_line=1,
        max_lines=2,
        tail_linger_sec=0.0,
    )
    merged_lines = {
        word.line_index
        for chunk in merged_chunks
        for word in chunk.words
    }
    assert len(merged_lines) == 1


def test_chunker_enforces_min_word_duration_without_overlapping_next() -> None:
    transcript = _transcript(
        [
            ("a", 0.0, 0.01),
            ("b", 0.30, 0.32),
        ],
        sentence_start=0.0,
        sentence_end=0.32,
        duration=0.6,
    )
    chunks = build_caption_chunks(
        transcript,
        [{"start_sec": 0.0, "end_sec": 0.6}],
        preset="yt_clean",
        tail_linger_sec=0.0,
    )
    words = [word for chunk in chunks for word in chunk.words]
    assert len(words) == 2
    first, second = words
    assert first.end_sec - first.start_sec >= 0.12 - 1e-6
    assert first.end_sec <= second.start_sec
    assert second.end_sec - second.start_sec >= 0.12 - 1e-6

    tight_transcript = _transcript(
        [
            ("a", 0.0, 0.01),
            ("b", 0.05, 0.06),
        ],
        sentence_start=0.0,
        sentence_end=0.06,
        duration=0.3,
    )
    tight_chunks = build_caption_chunks(
        tight_transcript,
        [{"start_sec": 0.0, "end_sec": 0.3}],
        preset="yt_clean",
        tail_linger_sec=0.0,
    )
    tight_words = [word for chunk in tight_chunks for word in chunk.words]
    assert len(tight_words) == 2
    assert tight_words[0].end_sec <= tight_words[1].start_sec
    assert tight_words[1].end_sec > tight_words[1].start_sec
