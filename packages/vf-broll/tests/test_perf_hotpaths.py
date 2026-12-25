from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from PIL import Image as PILImage
from vf_core.contracts import EditedSentence, EditedTranscript, EditedWord
from vf_core.scene_map import SceneMap, SceneSegment

from vf_broll import providers, slot_selector
from vf_broll.models import BrollSlotSuggestion
from vf_broll.slot_selector import suggest_broll_slots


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
    tokens: list[str],
) -> EditedSentence:
    span = max(0.01, (end - start) / max(1, len(tokens)))
    words = [
        _word(token, start + index * span, start + (index + 1) * span)
        for index, token in enumerate(tokens)
    ]
    return EditedSentence(
        id=sentence_id,
        edited_start_sec=start,
        edited_end_sec=end,
        source_start_sec=start,
        source_end_sec=end,
        text=" ".join(tokens),
        words=words,
    )


def _unsorted_overlapping_transcript() -> EditedTranscript:
    sentences = [
        _sentence(10, 20.0, 45.0, ["cidade", "grande", "carro", "azul"]),
        _sentence(0, 0.0, 12.0, ["mercado", "subiu", "muito", "3"]),
        _sentence(7, 8.0, 18.0, ["pessoa", "trabalha", "notebook"]),
        _sentence(3, 50.0, 55.0, ["praia", "barco", "floresta"]),
        _sentence(2, 30.0, 35.0, ["montanha", "cidade", "noite"]),
        _sentence(8, 60.0, 75.0, ["projeto", "linha", "reta", "dados"]),
        _sentence(1, 16.0, 28.0, ["IA", "GPU", "servidor", "nuvem"]),
        _sentence(5, 100.0, 118.0, ["pessoa", "praia", "carro"]),
        _sentence(9, 45.0, 50.0, ["cidade", "show", "música"]),
        _sentence(4, 75.0, 90.0, ["floresta", "projeto", "mercado"]),
    ]
    return EditedTranscript(
        source_video="/tmp/source.mp4",
        width=1920,
        height=1080,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=120.0,
        sentences=sentences,
    )


class _LinearTranscriptIndex:
    """Pre-index reference implementation using only linear scans."""

    def __init__(self, transcript: EditedTranscript) -> None:
        self.transcript = transcript
        self.score_cache: dict[int, tuple[float, list[str], list[str]]] = {}

    def intersecting(self, start: float, end: float) -> list[EditedSentence]:
        return [
            sentence
            for sentence in self.transcript.sentences
            if sentence.edited_end_sec > start
            and sentence.edited_start_sec < end
        ]

    def sentences_intersecting(
        self,
        start: float,
        end: float,
    ) -> list[EditedSentence]:
        return self.intersecting(start, end)

    def sentence_at(self, at_sec: float) -> EditedSentence | None:
        for sentence in self.transcript.sentences:
            if (
                sentence.edited_start_sec <= at_sec
                < sentence.edited_end_sec
            ):
                return sentence
        return None

    def containing(self, at_sec: float) -> list[EditedSentence]:
        return [
            sentence
            for sentence in self.transcript.sentences
            if (
                sentence.edited_start_sec <= at_sec
                < sentence.edited_end_sec
            )
        ]

    def score(
        self,
        sentence: EditedSentence,
    ) -> tuple[float, list[str], list[str]]:
        return slot_selector._score(sentence)


def test_transcript_index_handles_unsorted_and_overlapping_sentences() -> None:
    transcript = _unsorted_overlapping_transcript()
    index = slot_selector._TranscriptIndex(transcript)

    assert len(index.sentences_by_start) == len(transcript.sentences)
    assert index.starts == sorted(
        float(sentence.edited_start_sec)
        for sentence in transcript.sentences
    )
    assert index.prefix_max_end[-1] == max(
        float(sentence.edited_end_sec)
        for sentence in transcript.sentences
    )
    assert all(
        index.prefix_max_end[position]
        <= index.prefix_max_end[position + 1]
        for position in range(len(index.prefix_max_end) - 1)
    )

    ranges = [
        (0.0, 1.0),
        (0.0, 12.0),
        (11.0, 21.0),
        (16.5, 28.5),
        (20.0, 35.0),
        (44.0, 51.0),
        (52.0, 59.0),
        (75.0, 75.0),
        (89.0, 101.0),
        (118.0, 125.0),
        (-5.0, 200.0),
    ]
    for start, end in ranges:
        expected = [
            sentence
            for sentence in transcript.sentences
            if sentence.edited_end_sec > start
            and sentence.edited_start_sec < end
        ]
        assert index.intersecting(start, end) == expected

    points = [0.0, 5.0, 8.0, 12.0, 16.0, 17.0, 20.0, 27.99, 45.0, 74.9, 118.0]
    for point in points:
        expected_sentence = next(
            (
                sentence
                for sentence in transcript.sentences
                if sentence.edited_start_sec <= point < sentence.edited_end_sec
            ),
            None,
        )
        expected_overlaps = [
            sentence
            for sentence in transcript.sentences
            if sentence.edited_start_sec <= point < sentence.edited_end_sec
        ]
        assert index.sentence_at(point) == expected_sentence
        assert index.containing(point) == expected_overlaps

    sentence = transcript.sentences[0]
    expected_score = slot_selector._score(sentence)
    assert index.score(sentence) == expected_score
    assert index.score(sentence) == expected_score
    assert set(index.score_cache) == {0}


@pytest.mark.parametrize(
    ("kwargs", "use_scene_map"),
    [
        (
            {
                "coverage_mode": "sparse",
                "pair_video_and_image": True,
                "density_sec": 20.0,
                "min_gap_sec": 4.0,
            },
            True,
        ),
        (
            {
                "coverage_mode": "sparse",
                "pair_video_and_image": False,
                "density_sec": 25.0,
                "slot_duration_sec": 4.0,
            },
            False,
        ),
        (
            {
                "coverage_mode": "dense",
                "density_sec": 20.0,
                "slots_per_45s": 3,
            },
            True,
        ),
        (
            {
                "coverage_mode": "full_cover",
                "min_slot_duration_sec": 4.0,
                "max_slot_duration_sec": 8.0,
            },
            False,
        ),
    ],
)
def test_suggest_slots_matches_linear_reference_on_unsorted_transcript(
    monkeypatch: pytest.MonkeyPatch,
    kwargs: dict[str, Any],
    use_scene_map: bool,
) -> None:
    transcript = _unsorted_overlapping_transcript()
    scene_map = None
    if use_scene_map:
        scene_map = SceneMap(
            source_video="/tmp/source.mp4",
            segments=[
                SceneSegment(
                    start_sec=0.0,
                    end_sec=15.0,
                    is_screen_recording=True,
                ),
                SceneSegment(
                    start_sec=52.0,
                    end_sec=58.0,
                    is_screen_recording=True,
                ),
            ],
        )
    occupancy = SimpleNamespace(
        windows=[{"start_sec": 35.0, "end_sec": 42.0}],
    )
    warnings_indexed: list[str] = []
    indexed_slots = suggest_broll_slots(
        transcript,
        scene_map=scene_map,
        occupancy=occupancy,
        warnings_out=warnings_indexed,
        **kwargs,
    )
    indexed_payload = [
        slot.model_dump(mode="json") for slot in indexed_slots
    ]
    assert indexed_payload

    monkeypatch.setattr(
        slot_selector,
        "_TranscriptIndex",
        _LinearTranscriptIndex,
    )
    warnings_linear: list[str] = []
    linear_slots = suggest_broll_slots(
        transcript,
        scene_map=scene_map,
        occupancy=occupancy,
        warnings_out=warnings_linear,
        **kwargs,
    )
    assert [slot.model_dump(mode="json") for slot in linear_slots] == indexed_payload
    assert warnings_linear == warnings_indexed


def _slot(start: float, end: float) -> BrollSlotSuggestion:
    return BrollSlotSuggestion(
        start_sec=start,
        end_sec=end,
        suggested_queries=["cidade carro"],
    )


def _reference_repair_sparse_min_gaps(
    ordered: list[BrollSlotSuggestion],
    *,
    duration: float,
    blockers: list[tuple[float, float]],
    min_gap_sec: float,
) -> list[BrollSlotSuggestion]:
    required_gap = max(3.0, float(min_gap_sec))
    for index in range(1, len(ordered)):
        previous = ordered[index - 1]
        current = ordered[index]
        gap = float(current.start_sec) - float(previous.end_sec)
        if gap >= required_gap - 1e-9:
            continue
        slot_duration = max(
            0.2,
            float(current.end_sec) - float(current.start_sec),
        )
        target_start = round(float(previous.end_sec) + required_gap, 6)
        limit = max(0.0, float(duration) - slot_duration)
        if target_start > limit + 1e-6:
            continue
        search = target_start
        chosen: float | None = None
        while search <= limit + 1e-6:
            candidate_end = min(float(duration), search + slot_duration)
            if not slot_selector._hits_windows(search, candidate_end, blockers):
                chosen = round(search, 6)
                break
            search = round(search + 0.25, 6)
        if chosen is None:
            continue
        ordered[index] = slot_selector._slot_shift(current, chosen)
    return ordered


def test_repair_sparse_min_gaps_jump_matches_step_grid() -> None:
    slots = [
        _slot(0.0, 3.0),
        _slot(3.5, 4.5),
        _slot(19.0, 20.0),
        _slot(140.10, 141.10),
    ]
    blockers = [
        (141.0, 143.3),
        (20.0, 140.0),
        (10.13, 17.13),
    ]
    optimized = slot_selector._repair_sparse_min_gaps(
        [slot.model_copy(deep=True) for slot in slots],
        duration=500.0,
        blockers=blockers,
        min_gap_sec=10.0,
    )
    reference = _reference_repair_sparse_min_gaps(
        [slot.model_copy(deep=True) for slot in slots],
        duration=500.0,
        blockers=blockers,
        min_gap_sec=10.0,
    )
    assert [slot.model_dump(mode="json") for slot in optimized] == [
        slot.model_dump(mode="json") for slot in reference
    ]
    assert optimized[1].start_sec == 17.25
    assert optimized[2].start_sec == 140.0


def _write_png(path: Path, size: tuple[int, int] = (800, 600)) -> None:
    image = PILImage.new("RGB", size, (120, 40, 40))
    image.putpixel((0, 0), (121, 40, 40))
    image.save(path, format="PNG")


def _install_image_proxy(
    monkeypatch: pytest.MonkeyPatch,
) -> list[Path]:
    opened: list[Path] = []

    class _ImageProxy:
        @staticmethod
        def open(path: Any, *args: Any, **kwargs: Any) -> Any:
            opened.append(Path(path))
            return PILImage.open(path, *args, **kwargs)

    monkeypatch.setattr(providers, "Image", _ImageProxy)
    return opened


def test_local_search_ranks_matching_before_probe_and_stops_at_limit(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    media = tmp_path / "media"
    media.mkdir()
    for index in range(38):
        _write_png(media / f"frame_{index:02d}.png")
    _write_png(media / "zz_cidade_a.png")
    _write_png(media / "zz_cidade_b.png")
    opened = _install_image_proxy(monkeypatch)
    probe_calls: list[Path] = []

    def forbidden_probe(path: Any, *args: Any, **kwargs: Any) -> Any:
        probe_calls.append(Path(path))
        raise AssertionError("probe_media must not run for image local search")

    monkeypatch.setattr(providers, "probe_media", forbidden_probe)
    candidates = providers._local_candidates(
        "cidade",
        "image",
        "landscape",
        1,
        media,
        warnings_out=[],
    )
    assert len(candidates) == 1
    assert Path(candidates[0].local_path).name == "zz_cidade_a.png"
    assert opened == [media / "zz_cidade_a.png"]
    assert probe_calls == []


def test_local_video_search_probes_only_matching_candidate(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    media = tmp_path / "media"
    media.mkdir()
    for index in range(38):
        (media / f"frame_{index:02d}.mp4").write_bytes(b"irrelevant")
    matching = media / "zz_cidade_a.mp4"
    matching.write_bytes(b"matching")
    probe_calls: list[Path] = []

    def fake_probe(path: Path, *args: Any, **kwargs: Any) -> Any:
        probe_calls.append(Path(path))
        return SimpleNamespace(
            has_video=True,
            duration_sec=3.0,
            width=1280,
            height=720,
            display_width=1280,
            display_height=720,
            rotation=0,
        )

    monkeypatch.setattr(providers, "probe_media", fake_probe)
    candidates = providers._local_candidates(
        "cidade",
        "video",
        "landscape",
        1,
        media,
        warnings_out=[],
    )
    assert len(candidates) == 1
    assert Path(candidates[0].local_path).name == "zz_cidade_a.mp4"
    assert probe_calls == [matching]


def test_local_search_falls_through_corrupt_match_to_next_valid(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    media = tmp_path / "media"
    media.mkdir()
    corrupt = media / "cidade_a_corrupt.png"
    corrupt.write_bytes(b"not a png")
    _write_png(media / "cidade_b_small.png", (100, 100))
    _write_png(media / "zz_valid.png")
    opened = _install_image_proxy(monkeypatch)

    candidates = providers._local_candidates(
        "cidade",
        "image",
        "landscape",
        1,
        media,
        warnings_out=[],
    )
    assert len(candidates) == 1
    assert Path(candidates[0].local_path).name == "zz_valid.png"
    assert opened == [
        corrupt,
        media / "cidade_b_small.png",
        media / "zz_valid.png",
    ]
