"""Testes da Fase 5: busca anti-repetição e ingestão unificada."""

from __future__ import annotations

import importlib.util
import io
import os
import tempfile
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

import broll_factory.pipeline.ingest as ingest_module
from broll_factory.config import Settings
from broll_factory.db import AssetCreate, AssetNotFoundError, AssetRepository
from broll_factory.extractors.tweet import TweetData
from broll_factory.extractors.web import WebCaptureResult
from broll_factory.media.ffmpeg import MediaInfo, encode_png_stream, probe_media
from broll_factory.pipeline.ingest import IngestPipeline, classify_url
from broll_factory.render.renderer import (
    RenderOptions,
    Site3DPayload,
    TweetCardPayload,
)
from broll_factory.search.embedder import (
    SemanticSearchEngine,
    SiglipEmbedder,
)

NOW = datetime(2026, 1, 15, 12, 0, 0, tzinfo=UTC)


class FakeEmbedder:
    """Embedder determinístico: imagens viram RGB médio; textos usam cores."""

    model_id = "fake-model-v1"

    def embed_image(self, image_path: Path) -> np.ndarray:
        with Image.open(Path(image_path)) as image:
            rgb = image.convert("RGB").resize((1, 1))
            pixel = rgb.getpixel((0, 0))
        assert isinstance(pixel, tuple)
        vector = np.zeros(8, dtype=np.float32)
        vector[0] = float(pixel[0]) / 255.0
        vector[1] = float(pixel[1]) / 255.0
        vector[2] = float(pixel[2]) / 255.0
        norm = float(np.linalg.norm(vector))
        return vector / norm if norm > 0 else vector

    def embed_text(self, text: str) -> np.ndarray:
        vector = np.zeros(8, dtype=np.float32)
        lowered = text.lower()
        if "red" in lowered:
            vector[0] = 1.0
        if "green" in lowered:
            vector[1] = 1.0
        if "blue" in lowered:
            vector[2] = 1.0
        if "yellow" in lowered:
            vector[0] = 1.0
            vector[1] = 1.0
        if not np.any(vector):
            vector[0] = 1.0
        norm = float(np.linalg.norm(vector))
        return (vector / norm).astype(np.float32) if norm > 0 else vector


# -- helpers de busca --------------------------------------------------------


@pytest.fixture()
def search_repo(tmp_path: Path) -> AssetRepository:
    return AssetRepository(tmp_path / "search.db")


def _asset_with_thumb(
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
        ),
        tags=tags,
    )
    repo.set_status(record.id, "approved")
    return record.id


def _vector_for_color(color: tuple[int, int, int]) -> np.ndarray:
    vector = np.zeros(8, dtype=np.float32)
    vector[0] = color[0] / 255.0
    vector[1] = color[1] / 255.0
    vector[2] = color[2] / 255.0
    norm = float(np.linalg.norm(vector))
    return (vector / norm).astype(np.float32) if norm > 0 else vector


# -- busca -------------------------------------------------------------------


def test_search_ranking_and_tag_filter(
    search_repo: AssetRepository, tmp_path: Path
) -> None:
    red = _asset_with_thumb(
        search_repo, tmp_path, "red", (255, 0, 0), "a", ["ent:ana", "tipo:footage"]
    )
    blue = _asset_with_thumb(
        search_repo, tmp_path, "blue", (0, 0, 255), "b", ["ent:beto", "tipo:footage"]
    )
    green = _asset_with_thumb(
        search_repo, tmp_path, "green", (0, 255, 0), "c", ["ent:ana", "tipo:footage"]
    )
    engine = SemanticSearchEngine(search_repo, FakeEmbedder())
    for asset_id in (red, blue, green):
        engine.index_asset(asset_id)

    hits = engine.search("red")
    # green e blue empatam em score 0; desempate determinístico por asset_id
    assert [hit.asset_id for hit in hits] == [red, blue, green]
    assert hits[0].score == pytest.approx(1.0, abs=0.01)
    assert hits[0].cosine_similarity == pytest.approx(1.0, abs=0.01)
    assert hits[0].penalty == pytest.approx(0.0, abs=0.01)
    assert hits[0].asset is not None and hits[0].asset.id == red

    ana_hits = engine.search("red", tags=["ent:ana"])
    assert [hit.asset_id for hit in ana_hits] == [red, green]

    with pytest.raises(ValueError):
        engine.search("   ")
    with pytest.raises(ValueError):
        engine.search("red", tags=["invalida"])


def test_search_anti_repetition_penalty(
    search_repo: AssetRepository, tmp_path: Path
) -> None:
    never = _asset_with_thumb(
        search_repo, tmp_path, "never", (255, 0, 0), "a", ["tipo:footage"]
    )
    recent = _asset_with_thumb(
        search_repo, tmp_path, "recent", (255, 0, 0), "b", ["tipo:footage"]
    )
    old = _asset_with_thumb(
        search_repo, tmp_path, "old", (255, 0, 0), "c", ["tipo:footage"]
    )
    search_repo.mark_used(recent, used_at=NOW)
    search_repo.mark_used(old, used_at=NOW - timedelta(days=30))
    engine = SemanticSearchEngine(search_repo, FakeEmbedder())
    for asset_id in (never, recent, old):
        engine.index_asset(asset_id)

    hits = engine.search("red", now=NOW)
    assert [hit.asset_id for hit in hits] == [never, old, recent]
    by_id = {hit.asset_id: hit for hit in hits}
    assert by_id[never].penalty == pytest.approx(0.0, abs=0.001)
    assert by_id[recent].penalty == pytest.approx(0.25, abs=0.01)
    assert by_id[recent].score == pytest.approx(0.75, abs=0.01)
    assert 0.0 < by_id[old].penalty < by_id[recent].penalty


def test_search_without_embeddings_or_model_mismatch(
    search_repo: AssetRepository, tmp_path: Path
) -> None:
    asset_id = _asset_with_thumb(
        search_repo, tmp_path, "solo", (255, 0, 0), "a", ["tipo:footage"]
    )
    engine = SemanticSearchEngine(search_repo, FakeEmbedder())
    assert engine.search("red") == []

    search_repo.upsert_embedding(
        asset_id, "other-model", _vector_for_color((255, 0, 0)).tobytes(), dim=8
    )
    assert engine.search("red") == []


def test_index_asset_errors(search_repo: AssetRepository, tmp_path: Path) -> None:
    engine = SemanticSearchEngine(search_repo, FakeEmbedder())
    with pytest.raises(AssetNotFoundError):
        engine.index_asset(4242)

    without_thumb = search_repo.create_asset(
        AssetCreate(
            file_path=tmp_path / "x.mp4",
            sha256="d" * 64,
            source_type="footage",
            duration_sec=1.0,
            width=1920,
            height=1080,
        )
    )
    with pytest.raises(FileNotFoundError):
        engine.index_asset(without_thumb.id)

    missing_thumb = search_repo.create_asset(
        AssetCreate(
            file_path=tmp_path / "y.mp4",
            sha256="e" * 64,
            thumb_path=tmp_path / "absent.png",
            source_type="footage",
            duration_sec=1.0,
            width=1920,
            height=1080,
        )
    )
    with pytest.raises(FileNotFoundError):
        engine.index_asset(missing_thumb.id)


def test_siglip_embedder_lazy_without_ai_extra(tmp_path: Path) -> None:
    if (
        importlib.util.find_spec("torch") is not None
        and importlib.util.find_spec("transformers") is not None
    ):
        pytest.skip("extra [ai] instalado neste ambiente")
    embedder = SiglipEmbedder(
        settings=Settings(data_dir=tmp_path / "data", embed_device="cpu")
    )
    assert embedder.model_id == "google/siglip-base-patch16-256-multilingual"
    assert embedder.device == "cpu"
    with pytest.raises(RuntimeError, match=r"\[ai\]"):
        embedder.embed_text("hello")


# -- classify_url ------------------------------------------------------------


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://x.com/sama/status/123", "tweet"),
        ("https://twitter.com/a/status/456", "tweet"),
        ("https://www.youtube.com/watch?v=abc", "video"),
        ("https://youtu.be/abc", "video"),
        ("https://facebook.com/watch?v=1", "video"),
        ("https://fb.watch/xyz", "video"),
        ("https://example.com/article", "website"),
        ("http://localhost:8000/page", "website"),
    ],
)
def test_classify_url(url: str, expected: str) -> None:
    assert classify_url(url) == expected


@pytest.mark.parametrize("url", ["", "nao-e-url", "file:///tmp/x.html"])
def test_classify_url_invalid(url: str) -> None:
    with pytest.raises(ValueError):
        classify_url(url)


# -- ingestão e2e com mocks que geram vídeos reais ---------------------------

_VIDEO_CACHE: dict[str, bytes] = {}


def _solid_frames(color: tuple[int, ...], count: int = 10) -> Iterator[bytes]:
    mode = "RGBA" if len(color) == 4 else "RGB"
    for _index in range(count):
        buffer = io.BytesIO()
        Image.new(mode, (320, 180), color).save(buffer, format="PNG")
        yield buffer.getvalue()


def _cached_video_bytes(key: str, color: tuple[int, ...]) -> bytes:
    cached = _VIDEO_CACHE.get(key)
    if cached is not None:
        return cached
    fd, raw_path = tempfile.mkstemp(prefix="fake-video-", suffix=".mp4")
    os.close(fd)
    temp_path = Path(raw_path)
    try:
        encode_png_stream(
            _solid_frames(color), temp_path, fps=10, encoder="libx264"
        )
        content = temp_path.read_bytes()
    finally:
        temp_path.unlink(missing_ok=True)
    _VIDEO_CACHE[key] = content
    return content


def _write_fake_video(path: Path, key: str, color: tuple[int, ...]) -> MediaInfo:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(_cached_video_bytes(key, color))
    return probe_media(path)


class FakeTweetProvider:
    def fetch(self, url_or_id: str) -> TweetData:
        _ = url_or_id
        return TweetData(
            tweet_id="123",
            author_name="Sam Altman",
            author_handle="sama",
            text="hello red world",
            created_at="Wed Jan 01 2026",
            verified=True,
            avatar_url="https://example.com/avatar.png",
            media_urls=["https://example.com/media.png"],
            likes=10,
            retweets=2,
            source_url="https://x.com/sama/status/123",
        )


def _fake_render_tweet(
    payload: TweetCardPayload, output_path: Path, options: RenderOptions | None = None
) -> MediaInfo:
    _ = options
    return _write_fake_video(Path(output_path), f"tweet-{payload.text}", (220, 30, 30))


def _fake_render_site(
    payload: Site3DPayload, output_path: Path, options: RenderOptions | None = None
) -> MediaInfo:
    _ = (payload, options)
    return _write_fake_video(Path(output_path), "site3d", (30, 30, 220))


def _fake_ken_burns(
    image_path: Path,
    output_path: Path,
    encoder: str = "auto",
    motion: str = "zoom_in",
    look_effect: str = "none",
    transition_effect: str = "none",
) -> MediaInfo:
    _ = (encoder, motion, look_effect, transition_effect)
    return _write_fake_video(
        Path(output_path), f"ken-{Path(image_path).stem}", (30, 220, 30)
    )


def _fake_download(
    url: str,
    output_dir: Path,
    start_sec: float | None = None,
    end_sec: float | None = None,
    max_height: int = 1080,
    **kwargs: object,
) -> Path:
    _ = (start_sec, end_sec, max_height, kwargs)
    target_dir = Path(output_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / "downloaded.mp4"
    _write_fake_video(target, f"download-{url}", (220, 200, 30))
    return target


def _fake_slice(
    input_video: Path,
    output_dir: Path,
    min_sec: float = 4.0,
    max_sec: float = 8.0,
    max_clips: int = 40,
    encoder: str = "auto",
    fit_mode: str = "auto",
) -> list[Path]:
    _ = (input_video, min_sec, max_sec, encoder, fit_mode)
    target_dir = Path(output_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    clips: list[Path] = []
    colors: list[tuple[int, int, int]] = [(220, 30, 30), (30, 30, 220)]
    for index, color in enumerate(colors[:max_clips], start=1):
        clip = target_dir / f"clip_{index:03d}.mp4"
        _write_fake_video(clip, f"entity-{index}", color)
        clips.append(clip)
    return clips


def _fake_capture(
    url: str,
    output_dir: Path,
    extract_images: bool = False,
    min_image_width: int = 800,
    max_images: int = 5,
    timeout_ms: int = 25000,
    **kwargs: object,
) -> WebCaptureResult:
    _ = (min_image_width, max_images, timeout_ms, kwargs)
    target_dir = Path(output_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    screenshot = target_dir / "screenshot.png"
    Image.new("RGB", (900, 400), (220, 30, 30)).save(screenshot, format="PNG")
    extracted: list[Path] = []
    if extract_images:
        images_dir = target_dir / "images"
        images_dir.mkdir(parents=True, exist_ok=True)
        photo = images_dir / "photo.png"
        Image.new("RGB", (1200, 800), (30, 220, 30)).save(photo, format="PNG")
        extracted.append(photo)
    return WebCaptureResult(
        url=url,
        title="Example Site",
        screenshot_path=screenshot,
        extracted_images=extracted,
    )


@pytest.fixture()
def mocked_pipeline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[Settings, AssetRepository, IngestPipeline]:
    settings = Settings(data_dir=tmp_path / "data", video_encoder="libx264")
    repo = AssetRepository(settings)
    monkeypatch.setattr(
        ingest_module, "resolve_tweet_provider", lambda _settings: FakeTweetProvider()
    )
    monkeypatch.setattr(
        ingest_module, "download_image_as_data_uri", lambda _url: None
    )
    monkeypatch.setattr(ingest_module, "render_tweet_card", _fake_render_tweet)
    monkeypatch.setattr(ingest_module, "render_site_3d", _fake_render_site)
    monkeypatch.setattr(ingest_module, "image_to_ken_burns", _fake_ken_burns)
    monkeypatch.setattr(ingest_module, "capture_website", _fake_capture)
    monkeypatch.setattr(ingest_module, "download_video_section", _fake_download)
    monkeypatch.setattr(ingest_module, "slice_video_into_brolls", _fake_slice)
    pipeline = IngestPipeline(settings, repo, FakeEmbedder())
    return settings, repo, pipeline


def test_ingest_tweet_url(
    mocked_pipeline: tuple[Settings, AssetRepository, IngestPipeline],
) -> None:
    settings, repo, pipeline = mocked_pipeline
    records = pipeline.ingest_url(
        "https://x.com/sama/status/123", extra_tags=["ent:sam-altman"]
    )
    assert len(records) == 1
    record = records[0]
    assert record.source_type == "tweet"
    assert record.status == "inbox"
    assert "tipo:tweet" in record.tags
    assert "ent:sam-altman" in record.tags
    assert "uso:fullscreen" in record.tags
    assert record.file_path.exists()
    assert record.thumb_path is not None and record.thumb_path.exists()
    assert settings.media_dir is not None
    assert record.file_path.is_relative_to(settings.media_dir)

    assert len(repo.load_embeddings(status="inbox")) == 1
    repo.set_status(record.id, "approved")
    engine = SemanticSearchEngine(repo, FakeEmbedder())
    hits = engine.search("red")
    assert hits and hits[0].asset_id == record.id


def test_ingest_website_with_ken_burns(
    mocked_pipeline: tuple[Settings, AssetRepository, IngestPipeline],
) -> None:
    _settings, repo, pipeline = mocked_pipeline
    # max_dhash_distance=None: os vídeos fake são cores sólidas (dhash 0 igual).
    records = pipeline.ingest_url(
        "https://example.com/article",
        include_ken_burns=True,
        max_dhash_distance=None,
    )
    assert len(records) == 2
    assert "tipo:site3d" in records[0].tags
    assert records[0].source_type == "website"
    assert "tipo:kenburns" in records[1].tags
    assert all(record.file_path.exists() for record in records)
    assert len(repo.list_assets()) == 2


def test_ingest_video_url(
    mocked_pipeline: tuple[Settings, AssetRepository, IngestPipeline],
) -> None:
    _settings, _repo, pipeline = mocked_pipeline
    records = pipeline.ingest_url(
        "https://youtube.com/watch?v=abc", start_sec=1.0, end_sec=5.0
    )
    assert len(records) == 1
    assert records[0].source_type == "video"
    assert "tipo:footage" in records[0].tags
    assert records[0].width == 1920 and records[0].height == 1080


def test_ingest_deduplicates_by_sha256(
    mocked_pipeline: tuple[Settings, AssetRepository, IngestPipeline],
) -> None:
    _settings, repo, pipeline = mocked_pipeline
    first = pipeline.ingest_url("https://x.com/sama/status/123")
    second = pipeline.ingest_url("https://x.com/sama/status/123")
    assert first[0].id == second[0].id
    assert len(repo.list_assets()) == 1


def test_ingest_entity_video(
    mocked_pipeline: tuple[Settings, AssetRepository, IngestPipeline],
) -> None:
    _settings, repo, pipeline = mocked_pipeline
    records = pipeline.ingest_entity_video(
        "https://youtube.com/watch?v=entity",
        "sam-altman",
        max_clips=2,
        auto_approve=True,
        max_dhash_distance=None,
    )
    assert len(records) == 2
    assert all(record.status == "approved" for record in records)
    assert all("ent:sam-altman" in record.tags for record in records)
    assert all("tipo:footage" in record.tags for record in records)

    engine = SemanticSearchEngine(repo, FakeEmbedder())
    blue_hits = engine.search("blue")
    assert blue_hits and blue_hits[0].asset_id == records[1].id


def test_ingest_entity_invalid_slug_fails_before_download(
    mocked_pipeline: tuple[Settings, AssetRepository, IngestPipeline],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _settings, _repo, pipeline = mocked_pipeline
    called = {"value": False}

    def counting_download(url: str, output_dir: Path) -> Path:
        called["value"] = True
        return Path(output_dir) / "x.mp4"

    monkeypatch.setattr(ingest_module, "download_video_section", counting_download)
    with pytest.raises(ValueError):
        pipeline.ingest_entity_video("https://youtube.com/watch?v=x", "Bad Slug")
    assert called["value"] is False


def test_ingest_batch_partial_errors_and_cleanup(
    mocked_pipeline: tuple[Settings, AssetRepository, IngestPipeline],
) -> None:
    settings, repo, pipeline = mocked_pipeline
    report = pipeline.ingest_urls_batch(
        [
            "https://x.com/sama/status/123",
            "not-a-url",
            "https://example.com/article",
        ],
        max_dhash_distance=None,
    )
    assert len(report.created) == 2
    assert len(report.errors) == 1
    assert report.errors[0][0] == "not-a-url"
    assert report.errors[0][1] == "ValueError"
    assert len(repo.list_assets()) == 2
    assert settings.tmp_dir is not None
    assert list(settings.tmp_dir.glob("ingest-*")) == []


def test_ingest_invalid_extra_tag_fails_fast(
    mocked_pipeline: tuple[Settings, AssetRepository, IngestPipeline],
) -> None:
    _settings, repo, pipeline = mocked_pipeline
    with pytest.raises(ValueError):
        pipeline.ingest_url(
            "https://x.com/sama/status/123", extra_tags=["bogus"]
        )
    assert repo.list_assets() == []
