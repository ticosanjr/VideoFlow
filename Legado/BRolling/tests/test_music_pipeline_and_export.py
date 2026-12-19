"""Testes da Fase 2 v0.5: pipeline de música, busca e export FCPXML."""

from __future__ import annotations

from pathlib import Path
from xml.etree import ElementTree as ET

import pytest
from conftest import FakeEmbedder
from PIL import Image

from broll_factory.config import Settings
from broll_factory.db import AssetCreate, AssetRepository
from broll_factory.media.music_synth import synthesize_music
from broll_factory.pipeline.export import export_match_plan_fcpxml
from broll_factory.pipeline.matcher import (
    MatchedSlot,
    MatchPlan,
    attach_music_tracks,
)
from broll_factory.pipeline.music import (
    MusicIngestPipeline,
    infer_music_tags_from_name,
)
from broll_factory.search.embedder import SemanticSearchEngine, search_music_lexical


@pytest.fixture()
def env(tmp_path: Path) -> tuple[Settings, AssetRepository]:
    settings = Settings(data_dir=tmp_path / "data", video_encoder="libx264")
    settings.ensure_dirs()
    return settings, AssetRepository(settings)


def _direct_music(
    repo: AssetRepository,
    tmp_path: Path,
    name: str,
    sha_char: str,
    *,
    duration: float = 16.0,
    bpm: float | None = 112.0,
    tags: list[str] | None = None,
) -> int:
    media = tmp_path / f"{name}.flac"
    media.write_bytes(b"flac-" + name.encode())
    record = repo.create_asset(
        AssetCreate(
            file_path=media,
            sha256=sha_char * 64,
            source_type="music",
            duration_sec=duration,
            width=0,
            height=0,
            media_type="music",
            title=name,
            description=name,
            bpm=bpm,
            musical_key="Am",
        ),
        tags=tags or ["music:tech", "mood:focused", "tipo:music", "uso:bgm"],
    )
    repo.set_status(record.id, "approved")
    return record.id


def _slot(start: float, end: float) -> MatchedSlot:
    return MatchedSlot(
        cue_index=int(start) + 1,
        start_sec=start,
        end_sec=end,
        query="cena",
        asset_id=1,
        file_path="/tmp/video.mp4",
        duration_sec=end - start,
        has_alpha=False,
        tags=["tipo:tweet"],
        score=0.9,
        base_similarity=0.9,
    )


# -- inferência / seed / ingestão ----------------------------------------------------


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("ambient-pad.wav", "mood:calm"),
        ("lofi-chill.wav", "music:lofi"),
        ("tech-pulse.wav", "music:tech"),
        ("dark-suspense.wav", "mood:tense"),
        ("epic-cinematic.wav", "mood:epic"),
        ("upbeat-corporate.wav", "mood:upbeat"),
    ],
)
def test_infer_music_tags(name: str, expected: str) -> None:
    tags = infer_music_tags_from_name(name)
    assert "tipo:music" in tags
    assert "uso:bgm" in tags
    assert expected in tags


def test_seed_music_pack_idempotent(env: tuple[Settings, AssetRepository]) -> None:
    settings, repo = env
    pipeline = MusicIngestPipeline(settings, repo, FakeEmbedder())
    first = pipeline.seed_starter_pack(auto_approve=True)
    assert len(first) == 4
    assert all(record.media_type == "music" for record in first)
    assert all(record.file_path.suffix == ".flac" for record in first)
    assert all(record.bpm is not None for record in first)
    assert all(record.status == "approved" for record in first)

    second = pipeline.seed_starter_pack(auto_approve=True)
    assert [record.id for record in second] == [record.id for record in first]
    assert len(repo.list_assets(media_type="music", limit=100)) == 4


def test_ingest_music_folder_partial_errors(
    env: tuple[Settings, AssetRepository], tmp_path: Path
) -> None:
    settings, repo = env
    pipeline = MusicIngestPipeline(settings, repo, None)
    folder = tmp_path / "music-folder"
    folder.mkdir()
    synthesize_music("tech-pulse", folder / "tech-pulse.wav")
    (folder / "broken.wav").write_bytes(b"nao e audio")
    report = pipeline.ingest_folder(folder, auto_approve=True)
    assert len(report.created) == 1
    assert len(report.errors) == 1
    assert "broken.wav" in report.errors[0][0]
    assert report.created[0].media_type == "music"


# -- busca / isolamento -----------------------------------------------------------------


def test_search_music_bpm_filter_and_isolation(
    env: tuple[Settings, AssetRepository], tmp_path: Path
) -> None:
    _settings, repo = env
    engine = SemanticSearchEngine(repo, FakeEmbedder())
    calm = _direct_music(
        repo,
        tmp_path,
        "calm bed",
        "a",
        bpm=80.0,
        tags=["music:ambient", "mood:calm", "tipo:music", "uso:bgm"],
    )
    tech = _direct_music(repo, tmp_path, "tech bed", "b", bpm=112.0)
    engine.index_asset(calm)
    engine.index_asset(tech)

    hits = engine.search_music("tech", min_bpm=100.0, max_bpm=120.0)
    assert [hit.asset_id for hit in hits] == [tech]
    lexical = search_music_lexical(repo, "calm", min_bpm=70.0, max_bpm=90.0)
    assert lexical and lexical[0].asset_id == calm

    with pytest.raises(ValueError):
        engine.search_music("tech", min_bpm=140.0, max_bpm=100.0)
    with pytest.raises(ValueError):
        search_music_lexical(repo, "tech", min_bpm=140.0, max_bpm=100.0)

    # Busca de vídeo/SFX nunca retorna música.
    thumb = tmp_path / "red.png"
    Image.new("RGB", (16, 16), (255, 0, 0)).save(thumb, format="PNG")
    video = repo.create_asset(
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
        tags=["tipo:tweet"],
    )
    repo.set_status(video.id, "approved")
    engine.index_asset(video.id)
    assert all(hit.asset_id == video.id for hit in engine.search("red"))
    assert all(
        hit.asset_id in (calm, tech) for hit in engine.search_music("tech") if hit.asset
    )


# -- attach + export ------------------------------------------------------------------------


def test_attach_music_tracks_loops_to_fit(
    env: tuple[Settings, AssetRepository], tmp_path: Path
) -> None:
    _settings, repo = env
    music_id = _direct_music(repo, tmp_path, "tech bed", "a", duration=16.0, bpm=112.0)
    plan = MatchPlan(
        total_cues=2,
        matched_count=2,
        gap_count=0,
        coverage_ratio=1.0,
        matched=[_slot(0.0, 20.0), _slot(20.0, 40.0)],
    )
    result = attach_music_tracks(plan, repo, search_engine=None)
    assert len(result.music_tracks) == 3
    spans = [(t.start_sec, t.end_sec) for t in result.music_tracks]
    assert spans == [(0.0, 16.0), (16.0, 32.0), (32.0, 40.0)]
    assert all(t.asset_id == music_id for t in result.music_tracks)
    assert result.music_tracks[-1].duration_sec == pytest.approx(8.0)


def test_attach_music_tracks_no_music_returns_empty(
    env: tuple[Settings, AssetRepository],
) -> None:
    _settings, repo = env
    plan = MatchPlan(
        total_cues=1,
        matched_count=1,
        gap_count=0,
        coverage_ratio=1.0,
        matched=[_slot(0.0, 5.0)],
    )
    result = attach_music_tracks(plan, repo)
    assert result.music_tracks == []


def test_export_fcpxml_music_lane(env: tuple[Settings, AssetRepository], tmp_path: Path) -> None:
    _settings, repo = env
    music_id = _direct_music(repo, tmp_path, "tech bed", "a", duration=16.0)
    plan = MatchPlan(
        total_cues=1,
        matched_count=1,
        gap_count=0,
        coverage_ratio=1.0,
        matched=[_slot(0.0, 10.0)],
    )
    attach_music_tracks(plan, repo, search_engine=None)
    assert plan.music_tracks and plan.music_tracks[0].asset_id == music_id

    output = export_match_plan_fcpxml(plan, tmp_path / "timeline.fcpxml")
    content = output.read_text(encoding="utf-8")
    assert "<media-rep" in content
    root = ET.fromstring(content)
    resources = root.find("resources")
    assert resources is not None
    assets = list(resources.findall("asset"))
    audio_assets = [a for a in assets if a.attrib.get("hasAudio") == "1"]
    assert len(audio_assets) == 1
    assert "format" not in audio_assets[0].attrib
    assert audio_assets[0].find("media-rep") is not None

    spine = root.find("./library/event/project/sequence/spine")
    assert spine is not None
    music_clips = [
        clip for clip in spine.iter("asset-clip") if clip.attrib.get("lane") == "-2"
    ]
    assert len(music_clips) == 1
    assert music_clips[0].attrib["role"] == "music"
    assert music_clips[0].attrib["offset"] == "0s"
