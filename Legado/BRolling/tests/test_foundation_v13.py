"""Testes da Fase 1 v0.13.0: sublabels, vídeo→imagens, tags existentes e DRY."""

from __future__ import annotations

import hashlib
import io
import shutil
import sqlite3
import subprocess
from pathlib import Path
from typing import Literal, cast

import pytest
from PIL import Image

import broll_factory.media.ffmpeg as ffmpeg_module
from broll_factory.config import Settings
from broll_factory.db import (
    AssetCreate,
    AssetRecord,
    AssetRepository,
    MediaType,
)
from broll_factory.media.ffmpeg import (
    MediaInfo,
    encode_png_stream,
    extract_frames_from_video,
)
from broll_factory.media.music_synth import synthesize_music
from broll_factory.media.sfx_synth import synthesize_sfx
from broll_factory.pipeline.ingest import IngestPipeline
from broll_factory.pipeline.music import MusicIngestPipeline
from broll_factory.pipeline.sfx import SfxIngestPipeline
from broll_factory.pipeline.tagging import (
    infer_smart_tags,
    match_existing_tags,
)

pytestmark = pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="ffmpeg/ffprobe ausentes no PATH",
)

Status = Literal["inbox", "approved", "rejected"]


def _settings(tmp_path: Path) -> Settings:
    settings = Settings(data_dir=tmp_path / "data", video_encoder="libx264")
    settings.ensure_dirs()
    return settings


def _png_bytes(
    size: tuple[int, int] = (160, 90),
    color: tuple[int, int, int] = (30, 120, 210),
) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, color).save(buffer, format="PNG")
    return buffer.getvalue()


def _write_tiny_video(
    path: Path,
    *,
    frames: int = 6,
    color: tuple[int, int, int] = (30, 120, 210),
) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    frame = _png_bytes((160, 90), color)
    encode_png_stream(iter([frame] * int(frames)), path, fps=4)
    return path


def _create_asset(
    repo: AssetRepository,
    tmp_path: Path,
    name: str,
    *,
    media_type: MediaType = "video",
    tags: list[str] | None = None,
    labels: list[str] | None = None,
    title: str | None = None,
    description: str = "",
    source_url: str | None = None,
    status: Status = "inbox",
    canonical_url: str = "",
    parent_asset_id: int | None = None,
) -> AssetRecord:
    path = tmp_path / "media" / f"{name}.bin"
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = f"asset-{name}".encode()
    path.write_bytes(payload)
    return repo.create_asset(
        AssetCreate(
            file_path=path,
            sha256=hashlib.sha256(payload).hexdigest(),
            source_type="test",
            duration_sec=1.5,
            width=640,
            height=360,
            media_type=media_type,
            title=title if title is not None else name,
            description=description,
            source_url=source_url,
            canonical_url=canonical_url,
            parent_asset_id=parent_asset_id,
            status=status,
            tags=list(tags or []),
            labels=list(labels or []),
        )
    )


# -- sublabels ---------------------------------------------------------------


def test_sublabel_tree_validation_cycle_delete_and_recursive_filter(
    tmp_path: Path,
) -> None:
    settings = _settings(tmp_path)
    repo = AssetRepository(settings)
    root = repo.create_label("Canal Paula", slug="canal-paula")
    assert root.parent_slug is None
    assert root.full_path == "canal-paula"
    child = repo.create_label(
        "IA Notícias", slug="ia-noticias", parent_slug="canal-paula"
    )
    assert child.parent_slug == "canal-paula"
    assert child.full_path == "canal-paula/ia-noticias"
    grandchild = repo.create_label(
        "Sub Editoria", slug="sub-editoria", parent_slug="ia-noticias"
    )
    assert grandchild.full_path == "canal-paula/ia-noticias/sub-editoria"
    repo.create_label("Outra", slug="outra")

    with pytest.raises(ValueError):
        repo.create_label("Órfã", slug="orfa", parent_slug="nao-existe")
    with pytest.raises(ValueError, match="ciclo detectado em sublabels"):
        repo.update_label("canal-paula", parent_slug="ia-noticias")
    with pytest.raises(ValueError, match="ciclo detectado em sublabels"):
        repo.update_label("canal-paula", parent_slug="sub-editoria")
    with pytest.raises(ValueError, match="ciclo detectado em sublabels"):
        repo.update_label("ia-noticias", parent_slug="ia-noticias")

    reparented = repo.update_label(
        "sub-editoria", parent_slug="canal-paula"
    )
    assert reparented.parent_slug == "canal-paula"
    assert reparented.full_path == "canal-paula/sub-editoria"
    cleared = repo.update_label("sub-editoria", parent_slug=None)
    assert cleared.parent_slug is None
    assert cleared.full_path == "sub-editoria"
    repo.update_label("sub-editoria", parent_slug="ia-noticias")

    root_asset = _create_asset(
        repo, tmp_path, "root-asset", labels=["canal-paula"]
    )
    child_asset = _create_asset(
        repo, tmp_path, "child-asset", labels=["ia-noticias"]
    )
    grandchild_asset = _create_asset(
        repo, tmp_path, "grand-asset", labels=["sub-editoria"]
    )
    other_asset = _create_asset(
        repo, tmp_path, "other-asset", labels=["outra"]
    )

    all_ids = {root_asset.id, child_asset.id, grandchild_asset.id, other_asset.id}
    inclusive = repo.list_assets(labels=["canal-paula"], include_sublabels=True)
    assert {record.id for record in inclusive} == {
        root_asset.id,
        child_asset.id,
        grandchild_asset.id,
    }
    exact = repo.list_assets(labels=["canal-paula"], include_sublabels=False)
    assert {record.id for record in exact} == {root_asset.id}
    descendants = repo.list_assets(
        labels=["ia-noticias"], include_sublabels=True
    )
    assert {record.id for record in descendants} == {
        child_asset.id,
        grandchild_asset.id,
    }
    assert repo.count_assets(
        labels=["canal-paula"], include_sublabels=True
    ) == 3
    assert repo.count_assets(
        labels=["canal-paula"], include_sublabels=False
    ) == 1
    assert repo.count_assets(labels=["nao-existe"]) == 0

    labels_before = {item.slug: item for item in repo.list_labels()}
    assert labels_before["sub-editoria"].full_path == (
        "canal-paula/ia-noticias/sub-editoria"
    )
    promoted = repo.delete_label("ia-noticias")
    assert promoted is True
    after_delete = {item.slug: item for item in repo.list_labels()}
    assert after_delete["sub-editoria"].parent_slug == "canal-paula"
    assert after_delete["sub-editoria"].full_path == "canal-paula/sub-editoria"
    assert repo.delete_label("nao-existe") is False
    assert len(all_ids) == 4


def test_labels_parent_slug_migration_is_idempotent(tmp_path: Path) -> None:
    db_path = tmp_path / "legacy.db"
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            "CREATE TABLE labels ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, "
            "slug TEXT NOT NULL UNIQUE, "
            "name TEXT NOT NULL, "
            "color TEXT NOT NULL DEFAULT '#4f8cff', "
            "description TEXT NOT NULL DEFAULT '', "
            "created_at TEXT NOT NULL)"
        )
        conn.execute(
            "INSERT INTO labels (slug, name, color, description, created_at) "
            "VALUES ('antiga', 'Antiga', '#4f8cff', '', "
            "'2026-01-01T00:00:00+00:00')"
        )
        conn.commit()
    repo = AssetRepository(db_path)
    repo.init_schema()
    labels = repo.list_labels()
    assert len(labels) == 1
    assert labels[0].slug == "antiga"
    assert labels[0].parent_slug is None
    assert labels[0].full_path == "antiga"
    with sqlite3.connect(db_path) as conn:
        columns = {
            str(row[1])
            for row in conn.execute("PRAGMA table_info(labels)").fetchall()
        }
    assert "parent_slug" in columns


# -- copy tags ---------------------------------------------------------------


def test_copy_tags_between_assets_merge_replace_and_invariants(
    tmp_path: Path,
) -> None:
    settings = _settings(tmp_path)
    repo = AssetRepository(settings)
    repo.create_label("Canal A", slug="canal-a")
    repo.create_label("Canal B", slug="canal-b")
    repo.create_label("Canal C", slug="canal-c")
    source = _create_asset(
        repo,
        tmp_path,
        "source",
        tags=["ent:openai", "tema:ia"],
        labels=["canal-a"],
        title="Origem",
        description="desc origem",
        source_url="https://origem.example.com/a",
        canonical_url="https://origem.example.com/a",
        status="approved",
    )
    target_one = _create_asset(
        repo,
        tmp_path,
        "target-one",
        media_type="image",
        tags=["tema:existente", "ent:openai"],
        labels=["canal-b"],
        title="Título Um",
        description="descrição um",
        source_url="https://alvo.example.com/1",
        canonical_url="https://alvo.example.com/1",
        status="inbox",
        parent_asset_id=source.id,
    )
    target_two = _create_asset(
        repo,
        tmp_path,
        "target-two",
        tags=["tema:dois"],
        labels=["canal-c"],
        title="Título Dois",
        source_url="https://alvo.example.com/2",
    )

    merged = repo.copy_tags_between_assets(
        source.id,
        [target_one.id, source.id, target_two.id],
        mode="merge",
    )
    assert [record.id for record in merged] == [target_one.id, target_two.id]
    merged_by_id = {record.id: record for record in merged}
    assert set(merged_by_id[target_one.id].tags) == {
        "tema:existente",
        "ent:openai",
        "tema:ia",
    }
    assert set(merged_by_id[target_two.id].tags) == {
        "tema:dois",
        "ent:openai",
        "tema:ia",
    }
    assert merged_by_id[target_one.id].labels == ["canal-b"]

    replaced = repo.copy_tags_between_assets(
        source.id,
        [target_one.id],
        mode="replace",
        include_labels=True,
    )
    assert len(replaced) == 1
    updated = replaced[0]
    assert set(updated.tags) == {"ent:openai", "tema:ia"}
    assert updated.labels == ["canal-a"]
    assert updated.title == "Título Um"
    assert updated.description == "descrição um"
    assert updated.source_url == "https://alvo.example.com/1"
    assert updated.canonical_url == "https://alvo.example.com/1"
    assert updated.parent_asset_id == source.id
    assert updated.status == "inbox"
    assert updated.media_type == "image"
    assert updated.file_path.exists()

    with pytest.raises(ValueError):
        repo.copy_tags_between_assets(999999, [target_one.id])
    with pytest.raises(ValueError):
        repo.copy_tags_between_assets(
            source.id, [target_one.id], mode=cast(Literal["merge"], "invalido")
        )


# -- ffmpeg frames & pipeline extraction -------------------------------------


def test_extract_frames_from_video_real_and_short(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    video = _write_tiny_video(tmp_path / "clip.mp4", frames=6)
    output_dir = tmp_path / "frames-out"
    frames = extract_frames_from_video(video, output_dir, count=3)
    assert [path.name for path in frames] == [
        "frame_01.png",
        "frame_02.png",
        "frame_03.png",
    ]
    for frame in frames:
        assert frame.exists() and frame.stat().st_size > 0
        with Image.open(frame) as image:
            assert image.format == "PNG"
            assert image.size == (160, 90)

    explicit = extract_frames_from_video(
        video,
        tmp_path / "frames-explicit",
        count=4,
        timestamps=[0.0, 0.25],
    )
    assert [path.name for path in explicit] == ["frame_01.png", "frame_02.png"]

    with pytest.raises(FileNotFoundError):
        extract_frames_from_video(tmp_path / "missing.mp4", output_dir)
    with pytest.raises(ValueError):
        extract_frames_from_video(video, output_dir, count=0)
    with pytest.raises(ValueError):
        extract_frames_from_video(video, output_dir, count=21)
    with pytest.raises(ValueError):
        extract_frames_from_video(
            video, output_dir, timestamps=[-0.1]
        )

    short_source = tmp_path / "short.mp4"
    short_source.write_bytes(b"fake")
    monkeypatch.setattr(
        ffmpeg_module,
        "probe_media",
        lambda _path: MediaInfo(
            duration_sec=0.1,
            width=160,
            height=90,
            fps=30.0,
            has_audio=False,
            has_alpha=False,
        ),
    )
    monkeypatch.setattr(ffmpeg_module, "require_binary", lambda _name: "ffmpeg")

    def fake_run(
        cmd: list[str], *, cleanup: Path | None = None
    ) -> subprocess.CompletedProcess[str]:
        _ = cleanup
        Path(cmd[-1]).write_bytes(_png_bytes())
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(ffmpeg_module, "run_ffmpeg", fake_run)
    short_frames = extract_frames_from_video(
        short_source, tmp_path / "short-frames", count=4
    )
    assert [path.name for path in short_frames] == ["frame_01.png"]
    with Image.open(short_frames[0]) as image:
        assert image.format == "PNG"


def test_extract_images_from_video_preserves_original_and_validates_type(
    tmp_path: Path,
) -> None:
    settings = _settings(tmp_path)
    repo = AssetRepository(settings)
    repo.create_label("Canal", slug="canal")
    video_file = _write_tiny_video(tmp_path / "source-video.mp4", frames=6)
    original_bytes = video_file.read_bytes()
    video_record = repo.create_asset(
        AssetCreate(
            file_path=video_file,
            sha256=hashlib.sha256(original_bytes).hexdigest(),
            source_type="footage",
            duration_sec=1.5,
            width=160,
            height=90,
            media_type="video",
            title="Vídeo Original",
            source_url="https://example.com/video-original",
        ),
        tags=["tema:video"],
    )
    pipeline = IngestPipeline(settings, repo, None)
    extracted = pipeline.extract_images_from_video(
        video_record.id,
        count=2,
        extra_tags=["tema:frame"],
        labels=["canal"],
        auto_approve=True,
    )
    assert len(extracted) == 2
    assert [record.title for record in extracted] == [
        "Vídeo Original (frame 1)",
        "Vídeo Original (frame 2)",
    ]
    for index, record in enumerate(extracted, start=1):
        assert record.media_type == "image"
        assert record.parent_asset_id == video_record.id
        assert record.source_url == "https://example.com/video-original"
        assert record.status == "approved"
        assert record.labels == ["canal"]
        assert "tema:frame" in record.tags
        assert "tipo:image" in record.tags
        assert Path(record.file_path).exists()
        assert f"(frame {index})" in record.title
        assert record.title.startswith("Vídeo Original")

    original = repo.get_asset(video_record.id)
    assert original is not None
    assert original.media_type == "video"
    assert Path(original.file_path).exists()
    assert Path(original.file_path).read_bytes() == original_bytes

    image_asset_id = extracted[0].id
    with pytest.raises(ValueError):
        pipeline.extract_images_from_video(image_asset_id)
    sfx_record = _create_asset(
        repo, tmp_path, "asset-sfx", media_type="sfx"
    )
    with pytest.raises(ValueError):
        pipeline.extract_images_from_video(sfx_record.id)
    with pytest.raises(ValueError):
        pipeline.extract_images_from_video(999999)


# -- existing tags reuse -----------------------------------------------------


def test_match_existing_tags_and_infer_smart_tags_priority() -> None:
    assert match_existing_tags(
        "Novo app da OpenAI",
        ["ent:openai", "fmt:mp4", "tema:ia"],
    ) == ["ent:openai"]
    assert match_existing_tags(
        "OpenAI lança IA para todos",
        ["tema:ia", "src:openai", "ent:openai", "mood:calm"],
    ) == ["ent:openai", "src:openai"]
    assert match_existing_tags(
        "Inteligência Artificial com Sam Altman",
        ["tema:inteligencia-artificial", "ent:sam-altman"],
    ) == ["ent:sam-altman", "tema:inteligencia-artificial"]
    assert match_existing_tags("OpenAIX", ["ent:openai"]) == []
    assert match_existing_tags(
        "Novo app da OpenAI",
        ["tema:app", "ent:openai"],
        max_matches=1,
    ) == ["ent:openai"]
    assert match_existing_tags("", ["ent:openai"]) == []
    assert match_existing_tags(
        "App", ["ent:app"], max_matches=0
    ) == []

    video_tags = infer_smart_tags(
        media_type="video",
        title="OpenAI e Sam Altman",
        file_path=Path("clip.mp4"),
        width=1920,
        height=1080,
        existing_tags=[
            "ent:sam-altman",
            "fmt:mp4",
            "tema:ia",
            "music:openai",
        ],
    )
    assert "ent:sam-altman" in video_tags
    assert "music:openai" not in video_tags
    assert "tema:ia" not in video_tags
    assert video_tags.index("ent:sam-altman") < video_tags.index("tema:openai")


def test_pipelines_reuse_existing_tags_by_media_type(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    repo = AssetRepository(settings)
    _create_asset(
        repo,
        tmp_path,
        "seed-image",
        media_type="image",
        tags=["ent:openai"],
    )
    pipeline = IngestPipeline(settings, repo, None)
    image_path = tmp_path / "foto.png"
    image_path.write_bytes(_png_bytes())
    images = pipeline.ingest_image_file(
        image_path,
        title="OpenAI novo escritório",
    )
    assert any("ent:openai" in record.tags for record in images)

    video_seed = _write_tiny_video(tmp_path / "seed-video.mp4", frames=4)
    repo.create_asset(
        AssetCreate(
            file_path=video_seed,
            sha256=hashlib.sha256(video_seed.read_bytes()).hexdigest(),
            source_type="footage",
            duration_sec=1.0,
            width=160,
            height=90,
            media_type="video",
            title="Seed",
        ),
        tags=["ent:sam-altman"],
    )
    temp_video = _write_tiny_video(tmp_path / "temp-video.mp4", frames=4)
    video_record = pipeline._register_file(
        temp_file=temp_video,
        stem_hint="sam-altman",
        source_url=None,
        source_type="video",
        title="Sam Altman palestra",
        tags=[],
    )
    assert "ent:sam-altman" in video_record.tags

    _create_asset(
        repo,
        tmp_path,
        "seed-sfx",
        media_type="sfx",
        tags=["sfx:explosao"],
    )
    sfx_path = synthesize_sfx("whoosh", tmp_path / "explosao-grande.wav")
    sfx_pipeline = SfxIngestPipeline(settings, repo, None)
    sfx_record = sfx_pipeline.ingest_file(
        sfx_path,
        title="Explosao grande",
        filter_content=False,
    )
    assert "sfx:explosao" in sfx_record.tags

    _create_asset(
        repo,
        tmp_path,
        "seed-music",
        media_type="music",
        tags=["music:custom"],
    )
    music_path = synthesize_music(
        "tech-pulse", tmp_path / "custom-track.wav", duration_sec=1.0
    )
    music_pipeline = MusicIngestPipeline(settings, repo, None)
    music_record = music_pipeline.ingest_file(
        music_path,
        title="Custom track",
        bpm=100.0,
    )
    assert "music:custom" in music_record.tags
