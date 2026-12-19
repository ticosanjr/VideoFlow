"""Testes da Fase 2 v0.3: pipeline SFX, busca SFX e pareamento automático."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest
from conftest import FakeEmbedder
from PIL import Image

from broll_factory.config import Settings
from broll_factory.db import AssetCreate, AssetRepository
from broll_factory.media.sfx_synth import synthesize_sfx
from broll_factory.pipeline.matcher import (
    MatchedSlot,
    MatchPlan,
    attach_sfx_suggestions,
)
from broll_factory.pipeline.sfx import SfxIngestPipeline, infer_sfx_tags_from_name
from broll_factory.search.embedder import SemanticSearchEngine, search_sfx_lexical

NOW = datetime(2026, 1, 15, 12, 0, 0, tzinfo=UTC)


@pytest.fixture()
def env(tmp_path: Path) -> tuple[Settings, AssetRepository, FakeEmbedder]:
    settings = Settings(data_dir=tmp_path / "data", video_encoder="libx264")
    settings.ensure_dirs()
    repo = AssetRepository(settings)
    return settings, repo, FakeEmbedder()


def _direct_sfx(
    repo: AssetRepository,
    tmp_path: Path,
    name: str,
    sha_char: str,
    tags: list[str],
    *,
    status: str = "approved",
) -> int:
    media = tmp_path / f"{name}.wav"
    media.write_bytes(b"wav-" + name.encode())
    record = repo.create_asset(
        AssetCreate(
            file_path=media,
            sha256=sha_char * 64,
            source_type="sfx",
            duration_sec=0.5,
            width=0,
            height=0,
            media_type="sfx",
            title=name,
            description=name,
        ),
        tags=tags,
    )
    if status == "approved":
        repo.set_status(record.id, "approved")
    return record.id


def _direct_video(
    repo: AssetRepository, tmp_path: Path, engine: SemanticSearchEngine
) -> int:
    thumb = tmp_path / "red.png"
    Image.new("RGB", (32, 32), (255, 0, 0)).save(thumb, format="PNG")
    record = repo.create_asset(
        AssetCreate(
            file_path=tmp_path / "red.mp4",
            sha256="f" * 64,
            thumb_path=thumb,
            source_type="footage",
            duration_sec=3.0,
            width=1920,
            height=1080,
            title="red video",
        ),
        tags=["tipo:footage"],
    )
    repo.set_status(record.id, "approved")
    engine.index_asset(record.id)
    return record.id


# -- inferência de tags ----------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "expected_tag"),
    [
        ("whoosh-transition.wav", "sfx:whoosh"),
        ("swoosh.mp3", "sfx:whoosh"),
        ("bubble-pop.wav", "sfx:pop"),
        ("tap-click.ogg", "sfx:click"),
        ("riser-build.wav", "sfx:riser"),
        ("boom-impact.wav", "sfx:impact"),
        ("static-glitch.wav", "sfx:glitch"),
        ("keyboard-type.wav", "sfx:typing"),
        ("ding-bell.wav", "sfx:notification"),
    ],
)
def test_infer_sfx_tags_from_name(name: str, expected_tag: str) -> None:
    tags = infer_sfx_tags_from_name(name)
    assert "tipo:sfx" in tags
    assert expected_tag in tags


def test_infer_sfx_tags_unknown_only_tipo() -> None:
    assert infer_sfx_tags_from_name("ambiente-geral.wav") == ["tipo:sfx"]


# -- ingestão ----------------------------------------------------------------------


def test_seed_starter_pack_idempotent(
    env: tuple[Settings, AssetRepository, FakeEmbedder],
) -> None:
    settings, repo, embedder = env
    pipeline = SfxIngestPipeline(settings, repo, embedder)
    first = pipeline.seed_starter_pack(auto_approve=True)
    assert len(first) == 8
    assert all(record.media_type == "sfx" for record in first)
    assert all(record.status == "approved" for record in first)
    assert all("tipo:sfx" in record.tags for record in first)
    assert {record.file_path.suffix for record in first} == {".wav"}

    second = pipeline.seed_starter_pack(auto_approve=True)
    assert [record.id for record in second] == [record.id for record in first]
    assert len(repo.list_assets(media_type="sfx", limit=100)) == 8


def test_ingest_file_infers_tags_and_fields(
    env: tuple[Settings, AssetRepository, FakeEmbedder], tmp_path: Path
) -> None:
    settings, repo, embedder = env
    pipeline = SfxIngestPipeline(settings, repo, embedder)
    source = synthesize_sfx("whoosh", tmp_path / "whoosh-cinematico.wav")
    record = pipeline.ingest_file(
        source, description="vento de transição", auto_approve=True
    )
    assert record.media_type == "sfx"
    assert record.width == 0 and record.height == 0
    assert "sfx:whoosh" in record.tags
    assert record.lufs is not None
    assert record.thumb_path is not None and record.thumb_path.exists()
    assert record.file_path.exists()


def test_ingest_folder_reports_corrupt_without_aborting(
    env: tuple[Settings, AssetRepository, FakeEmbedder], tmp_path: Path
) -> None:
    settings, repo, _embedder = env
    pipeline = SfxIngestPipeline(settings, repo, None)
    folder = tmp_path / "sfx-folder"
    folder.mkdir()
    synthesize_sfx("pop", folder / "pop.wav")
    (folder / "broken.wav").write_bytes(b"isto nao e audio")
    (folder / "notes.txt").write_text("ignorar", encoding="utf-8")

    report = pipeline.ingest_folder(folder, auto_approve=True)
    assert len(report.created) == 1
    assert len(report.errors) == 1
    assert "broken.wav" in report.errors[0][0]
    assert len(repo.list_assets(media_type="sfx")) == 1


def test_ingest_folder_invalid_paths(
    env: tuple[Settings, AssetRepository, FakeEmbedder], tmp_path: Path
) -> None:
    settings, repo, _embedder = env
    pipeline = SfxIngestPipeline(settings, repo, None)
    with pytest.raises(FileNotFoundError):
        pipeline.ingest_folder(tmp_path / "absent")
    a_file = tmp_path / "file.wav"
    a_file.write_bytes(b"x")
    with pytest.raises(NotADirectoryError):
        pipeline.ingest_folder(a_file)


def test_ingest_url_invalid_range_raises_before_download(
    env: tuple[Settings, AssetRepository, FakeEmbedder],
) -> None:
    settings, repo, _embedder = env
    pipeline = SfxIngestPipeline(settings, repo, None)
    with pytest.raises(ValueError):
        pipeline.ingest_url("https://example.com/a.mp3", start_sec=5.0, end_sec=5.0)
    with pytest.raises(ValueError):
        pipeline.ingest_url("https://example.com/a.mp3", start_sec=-1.0, end_sec=2.0)


# -- busca --------------------------------------------------------------------------


def test_video_search_never_returns_sfx_and_vice_versa(
    env: tuple[Settings, AssetRepository, FakeEmbedder], tmp_path: Path
) -> None:
    _settings, repo, embedder = env
    engine = SemanticSearchEngine(repo, embedder)
    video_id = _direct_video(repo, tmp_path, engine)
    whoosh_id = _direct_sfx(
        repo, tmp_path, "whoosh", "a", ["sfx:whoosh", "tipo:sfx"]
    )
    engine.index_asset(whoosh_id)

    video_hits = engine.search("red")
    assert [hit.asset_id for hit in video_hits] == [video_id]
    sfx_hits = engine.search_sfx("whoosh")
    assert [hit.asset_id for hit in sfx_hits] == [whoosh_id]
    direct_sfx = engine.search("whoosh", media_type="sfx")
    assert [hit.asset_id for hit in direct_sfx] == [whoosh_id]


def test_search_sfx_semantic_with_fake_embedder(
    env: tuple[Settings, AssetRepository, FakeEmbedder], tmp_path: Path
) -> None:
    _settings, repo, embedder = env
    engine = SemanticSearchEngine(repo, embedder)
    pop_id = _direct_sfx(repo, tmp_path, "pop", "a", ["sfx:pop", "tipo:sfx"])
    engine.index_asset(pop_id)
    hits = engine.search_sfx("pop")
    assert hits and hits[0].asset_id == pop_id


def test_search_sfx_lexical_without_embedder(
    env: tuple[Settings, AssetRepository, FakeEmbedder], tmp_path: Path
) -> None:
    _settings, repo, _embedder = env
    whoosh_id = _direct_sfx(
        repo, tmp_path, "whoosh", "a", ["sfx:whoosh", "tipo:sfx"]
    )
    click_id = _direct_sfx(
        repo, tmp_path, "whoosh-click", "b", ["sfx:click", "tipo:sfx"]
    )

    hits = search_sfx_lexical(repo, "whoosh")
    assert hits and hits[0].asset_id == whoosh_id

    preferred = search_sfx_lexical(repo, "whoosh", prefer_tags=["sfx:click"])
    assert preferred and preferred[0].asset_id == click_id

    with pytest.raises(ValueError):
        search_sfx_lexical(repo, "   ")


def test_search_sfx_fallback_when_no_embeddings(
    env: tuple[Settings, AssetRepository, FakeEmbedder], tmp_path: Path
) -> None:
    _settings, repo, embedder = env
    engine = SemanticSearchEngine(repo, embedder)
    whoosh_id = _direct_sfx(
        repo, tmp_path, "whoosh", "a", ["sfx:whoosh", "tipo:sfx"]
    )
    # Sem index_asset: search_sfx deve cair para o lexical automaticamente.
    hits = engine.search_sfx("whoosh")
    assert hits and hits[0].asset_id == whoosh_id


# -- attach_sfx_suggestions ----------------------------------------------------


def _slot(cue_index: int, start: float, tags: list[str]) -> MatchedSlot:
    return MatchedSlot(
        cue_index=cue_index,
        start_sec=start,
        end_sec=start + 3.0,
        query="cena",
        asset_id=900 + cue_index,
        file_path=f"/tmp/video{cue_index}.mp4",
        duration_sec=3.0,
        has_alpha=False,
        tags=tags,
        score=0.9,
        base_similarity=0.9,
    )


def test_attach_sfx_respects_min_gap_and_rotates(
    env: tuple[Settings, AssetRepository, FakeEmbedder], tmp_path: Path
) -> None:
    _settings, repo, _embedder = env
    pop_a = _direct_sfx(repo, tmp_path, "pop-a", "a", ["sfx:pop", "tipo:sfx"])
    pop_b = _direct_sfx(repo, tmp_path, "pop-b", "b", ["sfx:pop", "tipo:sfx"])
    _direct_sfx(repo, tmp_path, "impact", "c", ["sfx:impact", "tipo:sfx"])
    plan = MatchPlan(
        total_cues=3,
        matched_count=3,
        gap_count=0,
        coverage_ratio=1.0,
        matched=[
            _slot(1, 0.0, ["tipo:tweet"]),
            _slot(2, 2.0, ["tipo:tweet"]),
            _slot(3, 10.0, ["tipo:tweet"]),
        ],
    )
    result = attach_sfx_suggestions(
        plan, repo, search_engine=None, min_gap_sec=3.0, now=NOW
    )
    assert [item.cue_index for item in result.sfx_suggestions] == [1, 3]
    chosen = [item.asset_id for item in result.sfx_suggestions]
    assert chosen == [pop_a, pop_b]
    assert result.sfx_suggestions[0].tags


def test_attach_sfx_headline_mapping(
    env: tuple[Settings, AssetRepository, FakeEmbedder], tmp_path: Path
) -> None:
    _settings, repo, _embedder = env
    impact_id = _direct_sfx(
        repo, tmp_path, "impact", "c", ["sfx:impact", "tipo:sfx"]
    )
    plan = MatchPlan(
        total_cues=1,
        matched_count=1,
        gap_count=0,
        coverage_ratio=1.0,
        matched=[_slot(5, 4.0, ["tipo:headline"])],
    )
    result = attach_sfx_suggestions(plan, repo, search_engine=None, now=NOW)
    assert len(result.sfx_suggestions) == 1
    assert result.sfx_suggestions[0].asset_id == impact_id
    assert result.sfx_suggestions[0].start_sec == pytest.approx(4.0)


def test_attach_sfx_no_approved_returns_plan_intact(
    env: tuple[Settings, AssetRepository, FakeEmbedder],
) -> None:
    _settings, repo, _embedder = env
    plan = MatchPlan(
        total_cues=1,
        matched_count=1,
        gap_count=0,
        coverage_ratio=1.0,
        matched=[_slot(1, 0.0, ["tipo:tweet"])],
    )
    result = attach_sfx_suggestions(plan, repo, now=NOW)
    assert result is plan
    assert result.sfx_suggestions == []
