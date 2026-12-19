"""Testes da Fase 1 v0.5: schema de música/metadados, áudio BGM e síntese."""

from __future__ import annotations

import sqlite3
import wave
from pathlib import Path

import numpy as np
import pytest
from pydantic import ValidationError

from broll_factory.config import Settings
from broll_factory.db import AssetCreate, AssetRepository, normalize_tag
from broll_factory.media.audio import estimate_bpm, normalize_music, probe_audio
from broll_factory.media.music_synth import MUSIC_PRESETS, synthesize_music

EXPECTED_MUSIC_PRESETS = [
    ("tech-pulse", 112.0, "Am"),
    ("calm-ambient", 80.0, "C"),
    ("dark-tension", 95.0, "Dm"),
    ("upbeat-minimal", 120.0, "G"),
]


# -- Settings ---------------------------------------------------------------------


def test_settings_music_and_lan_defaults(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "data")
    assert settings.music_dir == tmp_path / "data" / "music"
    assert settings.music_target_lufs == pytest.approx(-24.0)
    assert settings.music_true_peak_db == pytest.approx(-2.0)
    assert settings.music_max_duration_sec == pytest.approx(600.0)
    assert settings.api_token is None
    assert settings.parsed_cors_origins() == []
    settings.ensure_dirs()
    assert (tmp_path / "data" / "music").is_dir()

    with pytest.raises(ValidationError):
        Settings(music_target_lufs=-5.0)
    with pytest.raises(ValidationError):
        Settings(music_target_lufs=-40.0)
    with pytest.raises(ValidationError):
        Settings(music_true_peak_db=1.0)
    with pytest.raises(ValidationError):
        Settings(music_max_duration_sec=0)


def test_settings_token_empty_and_cors_parsing() -> None:
    assert Settings(api_token="   ").api_token is None
    settings = Settings(cors_origins=" https://a.example , https://b.example ,, ")
    assert settings.parsed_cors_origins() == [
        "https://a.example",
        "https://b.example",
    ]


# -- migração / db ---------------------------------------------------------------------


LEGACY_V04_SCHEMA = """
CREATE TABLE assets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    file_path TEXT NOT NULL UNIQUE,
    sha256 TEXT NOT NULL UNIQUE,
    thumb_path TEXT,
    source_url TEXT,
    source_type TEXT NOT NULL,
    duration_sec REAL NOT NULL,
    width INTEGER NOT NULL,
    height INTEGER NOT NULL,
    has_alpha INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL CHECK(status IN ('inbox','approved','rejected')) DEFAULT 'inbox',
    title TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    last_used_at TEXT,
    use_count INTEGER NOT NULL DEFAULT 0,
    media_type TEXT NOT NULL DEFAULT 'video',
    description TEXT NOT NULL DEFAULT '',
    lufs REAL,
    peak_db REAL,
    dhash TEXT
);
"""


def test_migration_from_v04_schema_without_bpm(tmp_path: Path) -> None:
    db_path = tmp_path / "legacy.db"
    conn = sqlite3.connect(str(db_path))
    try:
        conn.executescript(LEGACY_V04_SCHEMA)
        conn.execute(
            "INSERT INTO assets (file_path, sha256, source_type, duration_sec, "
            "width, height, title, created_at, media_type) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                str(tmp_path / "old.mp4"),
                "a" * 64,
                "footage",
                5.0,
                1920,
                1080,
                "legado",
                "2026-01-01T00:00:00+00:00",
                "video",
            ),
        )
        conn.commit()
    finally:
        conn.close()

    repo = AssetRepository(db_path)
    record = repo.get_by_sha256("a" * 64)
    assert record is not None
    assert record.bpm is None
    assert record.musical_key == ""
    repo.init_schema()


def _make_asset(
    repo: AssetRepository,
    tmp_path: Path,
    name: str,
    sha_char: str,
    media_type: str = "video",
    tags: list[str] | None = None,
    **asset_kwargs: object,
) -> int:
    record = repo.create_asset(
        AssetCreate(
            file_path=tmp_path / f"{name}.bin",
            sha256=sha_char * 64,
            source_type=media_type,
            duration_sec=float(asset_kwargs.pop("duration_sec", 3.0)),  # type: ignore[arg-type]
            width=0,
            height=0,
            media_type=media_type,  # type: ignore[arg-type]
            title=name,
            **asset_kwargs,  # type: ignore[arg-type]
        ),
        tags=tags or [],
    )
    return record.id


def test_music_mood_tags_and_media_type_isolation(tmp_path: Path) -> None:
    assert normalize_tag("music:tech") == "music:tech"
    assert normalize_tag("mood:calm") == "mood:calm"
    repo = AssetRepository(tmp_path / "music.db")
    video_id = _make_asset(repo, tmp_path, "video", "a", media_type="video")
    sfx_id = _make_asset(
        repo, tmp_path, "whoosh", "b", media_type="sfx", tags=["sfx:whoosh"]
    )
    music_id = _make_asset(
        repo,
        tmp_path,
        "bed",
        "c",
        media_type="music",
        tags=["music:tech", "mood:focused", "tipo:music", "uso:bgm"],
        bpm=112.0,
        musical_key="Am",
    )
    assert {a.id for a in repo.list_assets(media_type="video")} == {video_id}
    assert {a.id for a in repo.list_assets(media_type="sfx")} == {sfx_id}
    assert {a.id for a in repo.list_assets(media_type="music")} == {music_id}
    record = repo.get_asset(music_id)
    assert record is not None
    assert record.bpm == pytest.approx(112.0)
    assert record.musical_key == "Am"


def test_list_assets_sorting_search_and_bpm_filters(tmp_path: Path) -> None:
    repo = AssetRepository(tmp_path / "sort.db")
    slow = _make_asset(
        repo, tmp_path, "slow", "a", media_type="music", bpm=80.0, duration_sec=10.0
    )
    fast = _make_asset(
        repo, tmp_path, "fast", "b", media_type="music", bpm=140.0, duration_sec=2.0
    )
    mid = _make_asset(
        repo, tmp_path, "mid", "c", media_type="music", bpm=110.0, duration_sec=5.0
    )
    repo.mark_used(fast)
    repo.mark_used(fast)
    repo.mark_used(mid)

    by_bpm = [a.id for a in repo.list_assets(media_type="music", sort_by="bpm_asc")]
    assert by_bpm == [slow, mid, fast]
    by_bpm_desc = [
        a.id for a in repo.list_assets(media_type="music", sort_by="bpm_desc")
    ]
    assert by_bpm_desc == [fast, mid, slow]
    least_used = [
        a.id for a in repo.list_assets(media_type="music", sort_by="least_used")
    ]
    assert least_used == [slow, mid, fast]
    newest = [a.id for a in repo.list_assets(media_type="music", sort_by="newest")]
    assert newest[0] == mid

    filtered = repo.list_assets(media_type="music", min_bpm=100.0, max_bpm=130.0)
    assert {a.id for a in filtered} == {mid}
    searched = repo.list_assets(media_type="music", search_text="FAST")
    assert [a.id for a in searched] == [fast]
    assert repo.count_assets(media_type="music") == 3
    assert repo.count_assets(media_type="music", search_text="fast") == 1
    assert repo.count_assets(tags=["tipo:footage"]) == 0


def test_update_metadata_and_batch_update_tags(tmp_path: Path) -> None:
    repo = AssetRepository(tmp_path / "meta.db")
    first = _make_asset(repo, tmp_path, "one", "a", tags=["tipo:footage"])
    second = _make_asset(repo, tmp_path, "two", "b", tags=["tipo:footage"])

    updated = repo.update_metadata(
        first, title="Novo título", bpm=120.0, musical_key="G"
    )
    assert updated.title == "Novo título"
    assert updated.bpm == pytest.approx(120.0)
    assert updated.musical_key == "G"

    with pytest.raises(ValueError):
        repo.update_metadata(first, bpm=500.0)
    with pytest.raises(Exception) as exc_info:
        repo.update_metadata(9999, title="x")
    assert type(exc_info.value).__name__ == "AssetNotFoundError"

    result = repo.batch_update_tags(
        [first, second, 9999],
        add_tags=["mood:calm"],
        remove_tags=["tipo:footage"],
    )
    assert result["updated"] == [first, second]
    assert result["missing"] == [9999]
    rec1 = repo.get_asset(first)
    assert rec1 is not None and "mood:calm" in rec1.tags
    assert rec1 is not None and "tipo:footage" not in rec1.tags

    with pytest.raises(ValueError):
        repo.batch_update_tags([first], add_tags=["invalida"])
    rec_after = repo.get_asset(first)
    assert rec_after is not None and "invalida" not in rec_after.tags


def test_get_stats(tmp_path: Path) -> None:
    repo = AssetRepository(tmp_path / "stats.db")
    v1 = _make_asset(
        repo, tmp_path, "v1", "a", tags=["ent:ana", "tipo:footage"]
    )
    _make_asset(repo, tmp_path, "v2", "b", tags=["ent:ana", "tipo:tweet"])
    _make_asset(
        repo,
        tmp_path,
        "bed",
        "c",
        media_type="music",
        tags=["mood:calm", "music:ambient", "tipo:music"],
    )
    _make_asset(
        repo, tmp_path, "pop", "d", media_type="sfx", tags=["sfx:pop", "tipo:sfx"]
    )
    repo.set_status(v1, "approved")

    stats = repo.get_stats()
    assert stats.total_assets == 4
    assert stats.by_media_type == {"video": 2, "image": 0, "sfx": 1, "music": 1}
    assert stats.by_status == {"inbox": 3, "approved": 1, "rejected": 0}
    assert stats.top_entities == [("ent:ana", 2)]
    assert stats.top_moods == [("mood:calm", 1)]
    assert stats.top_sfx_tags == [("sfx:pop", 1)]


# -- síntese -----------------------------------------------------------------------------


def test_music_presets_catalog() -> None:
    assert [(spec.preset, spec.bpm, spec.musical_key) for spec in MUSIC_PRESETS] == [
        (name, bpm, key) for name, bpm, key in EXPECTED_MUSIC_PRESETS
    ]
    for spec in MUSIC_PRESETS:
        assert spec.duration_sec == pytest.approx(16.0)
        assert "tipo:music" in spec.tags
        assert "uso:bgm" in spec.tags
        assert any(tag.startswith("mood:") for tag in spec.tags)


@pytest.mark.parametrize("preset", [name for name, _bpm, _key in EXPECTED_MUSIC_PRESETS])
def test_synthesize_music_presets(preset: str, tmp_path: Path) -> None:
    output = synthesize_music(preset, tmp_path / f"{preset}.wav")
    assert output.exists()
    with wave.open(str(output), "rb") as wav_file:
        assert wav_file.getnchannels() == 2
        assert wav_file.getsampwidth() == 2
        assert wav_file.getframerate() == 48000
        frames = wav_file.getnframes()
        assert frames == pytest.approx(16.0 * 48000, abs=4800)
        raw = wav_file.readframes(frames)
    samples = np.frombuffer(raw, dtype=np.int16)
    peak = float(np.max(np.abs(samples.astype(np.float64)))) / 32768.0
    assert 0.4 < peak <= 0.8


def test_synthesize_music_validation(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        synthesize_music("desconhecido", tmp_path / "x.wav")
    with pytest.raises(ValueError):
        synthesize_music("tech-pulse", tmp_path / "x.wav", duration_sec=0)


# -- normalize / bpm ------------------------------------------------------------------------


def test_normalize_music_flac(tmp_path: Path) -> None:
    source = synthesize_music("upbeat-minimal", tmp_path / "upbeat.wav")
    output = tmp_path / "upbeat.flac"
    info = normalize_music(source, output)
    assert output.exists()
    assert output.suffix == ".flac"
    assert info.sample_rate == 48000
    assert info.channels == 2
    assert info.duration_sec == pytest.approx(16.0, abs=1.0)
    assert info.lufs is None or -28.0 < info.lufs < -20.0
    probed = probe_audio(output)
    assert probed.channels == 2


def test_estimate_bpm_synthetic_pulse(tmp_path: Path) -> None:
    upbeat = synthesize_music("upbeat-minimal", tmp_path / "upbeat.wav")
    bpm = estimate_bpm(upbeat)
    assert bpm is not None
    assert bpm == pytest.approx(120.0, abs=5.0)

    tech = synthesize_music("tech-pulse", tmp_path / "tech.wav")
    tech_bpm = estimate_bpm(tech)
    assert tech_bpm is not None
    assert tech_bpm == pytest.approx(112.0, abs=5.0)


def test_estimate_bpm_silence_and_short_return_none(tmp_path: Path) -> None:
    silence = tmp_path / "silence.wav"
    with wave.open(str(silence), "wb") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(48000)
        wav_file.writeframes(np.zeros(48000 * 3, dtype=np.int16).tobytes())
    assert estimate_bpm(silence) is None

    short = synthesize_music("tech-pulse", tmp_path / "short.wav", duration_sec=1.0)
    assert estimate_bpm(short) is None
