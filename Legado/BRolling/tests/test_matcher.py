"""Testes da Fase 4 v0.2: busca híbrida e matcher de roteiro/SRT."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from conftest import FakeEmbedder
from PIL import Image

from broll_factory.db import AssetCreate, AssetRepository
from broll_factory.pipeline.matcher import (
    ScriptCue,
    build_cues_from_srt,
    group_cues_into_windows,
    match_cues,
    parse_srt,
)
from broll_factory.search.embedder import SemanticSearchEngine

NOW = datetime(2026, 1, 15, 12, 0, 0, tzinfo=UTC)


@pytest.fixture()
def repo(tmp_path: Path) -> AssetRepository:
    return AssetRepository(tmp_path / "matcher.db")


def _asset(
    repo: AssetRepository,
    tmp_path: Path,
    name: str,
    color: tuple[int, int, int],
    sha_char: str,
    tags: list[str],
) -> int:
    thumb = tmp_path / f"{name}.png"
    Image.new("RGB", (32, 32), color).save(thumb, format="PNG")
    record = repo.create_asset(
        AssetCreate(
            file_path=tmp_path / f"{name}.mp4",
            sha256=sha_char * 64,
            thumb_path=thumb,
            source_type="footage",
            duration_sec=3.0,
            width=1920,
            height=1080,
            title=name,
        ),
        tags=tags,
    )
    repo.set_status(record.id, "approved")
    return record.id


def _engine(repo: AssetRepository, *asset_ids: int) -> SemanticSearchEngine:
    engine = SemanticSearchEngine(repo, FakeEmbedder())
    for asset_id in asset_ids:
        engine.index_asset(asset_id)
    return engine


# -- busca híbrida -------------------------------------------------------------


def test_min_score_discards_before_tag_boost(
    repo: AssetRepository, tmp_path: Path
) -> None:
    red = _asset(repo, tmp_path, "red", (255, 0, 0), "a", ["ent:ana"])
    blue = _asset(repo, tmp_path, "blue", (0, 0, 255), "b", ["ent:beto"])
    engine = _engine(repo, red, blue)

    hits = engine.search(
        "red", prefer_tags=["ent:beto"], min_score=0.22, tag_boost=0.5
    )
    assert [hit.asset_id for hit in hits] == [red]
    assert hits[0].base_similarity == pytest.approx(1.0, abs=0.01)


def test_prefer_tags_boost_reorders_above_min_score(
    repo: AssetRepository, tmp_path: Path
) -> None:
    first = _asset(repo, tmp_path, "first", (255, 0, 0), "a", ["ent:beto"])
    second = _asset(repo, tmp_path, "second", (255, 0, 0), "b", ["ent:ana"])
    engine = _engine(repo, first, second)

    hits = engine.search(
        "red", prefer_tags=["ent:ana"], tag_boost=0.12, min_score=0.22
    )
    assert [hit.asset_id for hit in hits] == [second, first]
    assert hits[0].base_similarity == pytest.approx(1.0, abs=0.01)
    assert hits[0].score == pytest.approx(1.12, abs=0.01)
    assert hits[1].score == pytest.approx(1.0, abs=0.01)


def test_search_hybrid_validations(repo: AssetRepository, tmp_path: Path) -> None:
    asset_id = _asset(repo, tmp_path, "red", (255, 0, 0), "a", ["ent:ana"])
    engine = _engine(repo, asset_id)
    with pytest.raises(ValueError):
        engine.search("red", prefer_tags=["sem-prefixo"])
    with pytest.raises(ValueError):
        engine.search("red", tag_boost=0.6)
    with pytest.raises(ValueError):
        engine.search("red", tag_boost=-0.1)
    with pytest.raises(ValueError):
        engine.search("red", min_score=1.5)
    with pytest.raises(ValueError):
        engine.search("red", min_score=-1.5)


def test_search_virtual_used_at_penalizes(
    repo: AssetRepository, tmp_path: Path
) -> None:
    first = _asset(repo, tmp_path, "first", (255, 0, 0), "a", ["ent:ana"])
    second = _asset(repo, tmp_path, "second", (255, 0, 0), "b", ["ent:ana"])
    engine = _engine(repo, first, second)

    hits = engine.search(
        "red", now=NOW, virtual_used_at={first: NOW - timedelta(hours=1)}
    )
    by_id = {hit.asset_id: hit for hit in hits}
    assert by_id[first].penalty == pytest.approx(0.25, abs=0.02)
    assert by_id[second].penalty == pytest.approx(0.0, abs=0.001)
    assert hits[0].asset_id == second


# -- ScriptCue / parse_srt ------------------------------------------------------


def test_script_cue_validation() -> None:
    with pytest.raises(ValueError):
        ScriptCue(index=1, start_sec=2.0, end_sec=2.0, text="x")
    with pytest.raises(ValueError):
        ScriptCue(index=1, start_sec=-1.0, end_sec=2.0, text="x")
    with pytest.raises(ValueError):
        ScriptCue(index=1, start_sec=0.0, end_sec=1.0, text="   ")


SRT_SAMPLE = (
    "\ufeff1\r\n"
    "00:00:01,000 --> 00:00:03,500\r\n"
    "<i>Olá</i> mundo\r\n"
    "continuação da fala\r\n"
    "\r\n"
    "2\n"
    "00:00:04.000 --> 00:00:05.250\n"
    "Segunda <b>fala</b> aqui\n"
)


def test_parse_srt_bom_crlf_multiline_and_tags() -> None:
    cues = parse_srt(SRT_SAMPLE)
    assert len(cues) == 2
    assert cues[0].index == 1
    assert cues[0].start_sec == pytest.approx(1.0)
    assert cues[0].end_sec == pytest.approx(3.5)
    assert cues[0].text == "Olá mundo continuação da fala"
    assert cues[1].index == 2
    assert cues[1].start_sec == pytest.approx(4.0)
    assert cues[1].end_sec == pytest.approx(5.25)
    assert cues[1].text == "Segunda fala aqui"


def test_parse_srt_empty_or_invalid_raises() -> None:
    with pytest.raises(ValueError):
        parse_srt("")
    with pytest.raises(ValueError):
        parse_srt("   \n\n")
    with pytest.raises(ValueError):
        parse_srt("1\n00:00:05,000 --> 00:00:01,000\ninvertido\n")
    with pytest.raises(ValueError):
        parse_srt("sem timestamps aqui\n")


def test_build_cues_from_srt_content_and_path(tmp_path: Path) -> None:
    from_content = build_cues_from_srt(SRT_SAMPLE)
    assert len(from_content) == 2
    path = tmp_path / "legenda.srt"
    path.write_text(SRT_SAMPLE, encoding="utf-8")
    from_path = build_cues_from_srt(path)
    assert [cue.text for cue in from_path] == [cue.text for cue in from_content]
    from_string_path = build_cues_from_srt(str(path))
    assert len(from_string_path) == 2


# -- group_cues_into_windows ----------------------------------------------------


def test_group_cues_into_windows() -> None:
    cues = [
        ScriptCue(index=1, start_sec=0.0, end_sec=1.0, text="a"),
        ScriptCue(index=2, start_sec=1.0, end_sec=2.0, text="b"),
        ScriptCue(index=3, start_sec=2.0, end_sec=6.0, text="c"),
    ]
    windows = group_cues_into_windows(cues, min_window_sec=2.0, max_window_sec=8.0)
    assert len(windows) == 2
    assert windows[0].text == "a b"
    assert windows[0].start_sec == pytest.approx(0.0)
    assert windows[0].end_sec == pytest.approx(2.0)
    assert windows[1].text == "c"
    assert windows[1].end_sec == pytest.approx(6.0)


def test_group_cues_single_longer_than_max_kept_alone() -> None:
    cues = [ScriptCue(index=1, start_sec=0.0, end_sec=10.0, text="longa")]
    windows = group_cues_into_windows(cues, min_window_sec=2.0, max_window_sec=8.0)
    assert len(windows) == 1
    assert windows[0].end_sec == pytest.approx(10.0)


def test_group_cues_validation() -> None:
    cues = [ScriptCue(index=1, start_sec=0.0, end_sec=1.0, text="a")]
    with pytest.raises(ValueError):
        group_cues_into_windows(cues, min_window_sec=0.0, max_window_sec=8.0)
    with pytest.raises(ValueError):
        group_cues_into_windows(cues, min_window_sec=9.0, max_window_sec=8.0)


# -- match_cues ------------------------------------------------------------------


def test_match_cues_anti_repetition_and_coverage(
    repo: AssetRepository, tmp_path: Path
) -> None:
    red = _asset(repo, tmp_path, "red", (255, 0, 0), "a", ["ent:ana", "tipo:footage"])
    engine = _engine(repo, red)
    cues = [
        ScriptCue(index=1, start_sec=0.0, end_sec=3.0, text="red car driving"),
        ScriptCue(index=2, start_sec=3.0, end_sec=6.0, text="red car driving"),
    ]
    plan = match_cues(cues, engine, min_score=0.22, now=NOW)
    assert plan.total_cues == 2
    assert plan.matched_count == 1
    assert plan.gap_count == 1
    assert plan.coverage_ratio == pytest.approx(0.5)
    assert plan.matched[0].asset_id == red
    assert plan.matched[0].cue_index == 1
    assert plan.matched[0].base_similarity == pytest.approx(1.0, abs=0.01)
    assert plan.matched[0].tags == ["ent:ana", "tipo:footage"] or set(
        plan.matched[0].tags
    ) == {"ent:ana", "tipo:footage"}
    assert plan.gaps[0].cue_index == 2
    assert plan.gaps[0].reason == "no_match_above_threshold"
    assert plan.gaps[0].best_similarity == pytest.approx(1.0, abs=0.01)


def test_match_cues_allow_reuse(repo: AssetRepository, tmp_path: Path) -> None:
    red = _asset(repo, tmp_path, "red", (255, 0, 0), "a", ["ent:ana"])
    engine = _engine(repo, red)
    cues = [
        ScriptCue(index=1, start_sec=0.0, end_sec=3.0, text="red car"),
        ScriptCue(index=2, start_sec=3.0, end_sec=6.0, text="red car"),
    ]
    plan = match_cues(
        cues, engine, min_score=0.22, allow_intra_video_reuse=True, now=NOW
    )
    assert plan.matched_count == 2
    assert plan.coverage_ratio == pytest.approx(1.0)
    assert [slot.asset_id for slot in plan.matched] == [red, red]


def test_match_cues_no_match_gap(repo: AssetRepository, tmp_path: Path) -> None:
    red = _asset(repo, tmp_path, "red", (255, 0, 0), "a", ["ent:ana"])
    engine = _engine(repo, red)
    cues = [ScriptCue(index=7, start_sec=0.0, end_sec=3.0, text="blue ocean")]
    plan = match_cues(cues, engine, min_score=0.22, now=NOW)
    assert plan.matched_count == 0
    assert plan.gap_count == 1
    assert plan.coverage_ratio == pytest.approx(0.0)
    assert plan.gaps[0].cue_index == 7
    assert plan.gaps[0].reason == "no_match_above_threshold"
    assert plan.gaps[0].best_similarity is None


def test_match_cues_empty_returns_zero_plan(repo: AssetRepository) -> None:
    engine = SemanticSearchEngine(repo, FakeEmbedder())
    plan = match_cues([], engine)
    assert plan.total_cues == 0
    assert plan.matched_count == 0
    assert plan.gap_count == 0
    assert plan.coverage_ratio == 0.0
    assert plan.matched == []
    assert plan.gaps == []
