"""Testes da Fase 3 v0.6: retry HTTP, caps, EXIF, créditos e filtros de ingestão."""

from __future__ import annotations

import base64
import io
import shutil
import subprocess
from pathlib import Path

import httpx
import numpy as np
import pytest
from PIL import Image

import broll_factory.extractors.tweet as tweet_module
import broll_factory.extractors.web as web_module
from broll_factory.config import Settings
from broll_factory.db import AssetRepository
from broll_factory.extractors.tweet import (
    ManualTweetProvider,
    SyndicationTweetProvider,
    TweetData,
    download_image_as_data_uri,
)
from broll_factory.extractors.web import extract_large_images
from broll_factory.media.music_synth import synthesize_music
from broll_factory.media.sfx_synth import synthesize_sfx
from broll_factory.pipeline.ingest import IngestPipeline
from broll_factory.pipeline.music import MusicIngestPipeline
from broll_factory.pipeline.sfx import SfxIngestPipeline

pytestmark = pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="ffmpeg/ffprobe ausentes no PATH",
)


def _settings(tmp_path: Path) -> Settings:
    settings = Settings(data_dir=tmp_path / "data", video_encoder="libx264")
    settings.ensure_dirs()
    return settings


def _png_bytes(size: tuple[int, int] = (900, 400)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, (20, 120, 200)).save(buffer, format="PNG")
    return buffer.getvalue()


def _make_exif_jpeg(path: Path) -> bytes:
    width, height = 600, 1000
    arr = np.zeros((height, width, 3), dtype=np.uint8)
    arr[:, :, 0] = (
        np.arange(height, dtype=np.uint16)[:, None] * 255 // (height - 1)
    ).astype(np.uint8)
    arr[:, :, 2] = 90
    exif = Image.Exif()
    exif[274] = 6
    buffer = io.BytesIO()
    Image.fromarray(arr).save(
        buffer, format="JPEG", quality=92, exif=exif.tobytes()
    )
    data = buffer.getvalue()
    path.write_bytes(data)
    return data


def _make_video(path: Path, color: str = "red") -> Path:
    ffmpeg = shutil.which("ffmpeg")
    assert ffmpeg is not None
    result = subprocess.run(
        [
            ffmpeg,
            "-hide_banner",
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"color=c={color}:s=640x360:d=0.5:r=24",
            "-pix_fmt",
            "yuv420p",
            str(path),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    assert result.returncode == 0, result.stderr
    return path


# -- tweet: retry / BOM / cap ------------------------------------------------------------


def test_syndication_retry_429_then_200() -> None:
    calls = {"count": 0}

    def handler(_request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        if calls["count"] == 1:
            return httpx.Response(429, text="rate limited")
        return httpx.Response(
            200,
            json={
                "id_str": "123456789",
                "text": "hello retry",
                "user": {"name": "Ana", "screen_name": "ana"},
            },
        )

    provider = SyndicationTweetProvider(transport=httpx.MockTransport(handler))
    tweet = provider.fetch("https://x.com/ana/status/123456789")
    assert tweet.text == "hello retry"
    assert tweet.author_handle == "ana"
    assert calls["count"] == 2


def test_manual_provider_reads_utf8_bom(tmp_path: Path) -> None:
    payload = TweetData(
        tweet_id="77",
        author_name="Ana",
        author_handle="ana",
        text="manual bom",
        source_url="https://x.com/ana/status/77",
    )
    json_path = tmp_path / "tweet.json"
    json_path.write_bytes(b"\xef\xbb\xbf" + payload.model_dump_json().encode("utf-8"))
    tweet = ManualTweetProvider().fetch(str(json_path))
    assert tweet.tweet_id == "77"
    assert tweet.text == "manual bom"


def test_download_image_as_data_uri_byte_cap(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    content = _png_bytes()

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, content=content, headers={"content-type": "image/png"}
        )

    def fake_build_client(timeout: float = 10.0) -> httpx.Client:
        return httpx.Client(
            transport=httpx.MockTransport(handler), timeout=timeout
        )

    monkeypatch.setattr(tweet_module, "build_http_client", fake_build_client)
    assert download_image_as_data_uri("https://example.com/a.png", max_bytes=10) is None
    uri = download_image_as_data_uri(
        "https://example.com/a.png", max_bytes=len(content) + 1
    )
    assert uri is not None and uri.startswith("data:image/png;base64,")


# -- web: cap + EXIF -----------------------------------------------------------------------


def test_extract_large_images_byte_cap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    content = _png_bytes()

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, content=content, headers={"content-type": "image/png"}
        )

    def fake_build_client(timeout: float = 15.0) -> httpx.Client:
        return httpx.Client(
            transport=httpx.MockTransport(handler), timeout=timeout
        )

    monkeypatch.setattr(web_module, "build_http_client", fake_build_client)
    results = extract_large_images(
        [{"src": "https://example.com/big.png", "naturalWidth": 900}],
        tmp_path / "imgs",
        min_image_width=800,
        max_image_bytes=10,
    )
    assert results == []


def test_extract_large_images_exif_width(tmp_path: Path) -> None:
    jpeg = _make_exif_jpeg(tmp_path / "stored.jpg")
    data_uri = "data:image/jpeg;base64," + base64.b64encode(jpeg).decode("ascii")
    results = extract_large_images(
        [{"src": data_uri}],
        tmp_path / "imgs",
        min_image_width=800,
    )
    assert len(results) == 1
    assert results[0].exists()


# -- ingest: créditos + source_url limpa ---------------------------------------------------


def test_register_file_persists_creator_license_and_clean_url(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    repo = AssetRepository(settings)
    pipeline = IngestPipeline(settings, repo, None)
    temp_video = _make_video(tmp_path / "temp.mp4", color="red")
    record = pipeline._register_file(
        temp_file=temp_video,
        stem_hint="tweet_123",
        source_url="https://x.com/ana/status/123",
        source_type="tweet",
        title="hello",
        tags=["tipo:tweet"],
        max_duplicate_sim=None,
        max_dhash_distance=None,
        creator="@ana",
        license="social_embed",
    )
    assert record.creator == "@ana"
    assert record.license == "social_embed"
    assert record.source_url == "https://x.com/ana/status/123"

    dirty = _make_video(tmp_path / "temp2.mp4", color="blue")
    dirty_record = pipeline._register_file(
        temp_file=dirty,
        stem_hint="tweet_124",
        source_url="[https://x.com/ana/status/124](https://x.com/ana/status/124)",
        source_type="tweet",
        title="dirty url",
        tags=["tipo:tweet"],
        max_duplicate_sim=None,
        max_dhash_distance=None,
    )
    assert dirty_record.source_url is None


# -- SFX: filtro + persistência ------------------------------------------------------------


def test_sfx_ingest_file_filter_content_blocks_speech(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    repo = AssetRepository(settings)
    pipeline = SfxIngestPipeline(settings, repo, None)
    source = synthesize_sfx(
        "whoosh", tmp_path / "pronunciation-en-us-hello.wav"
    )
    with pytest.raises(ValueError, match="sfx_content_filtered"):
        pipeline.ingest_file(source, filter_content=True)
    assert repo.list_assets() == []


def test_sfx_ingest_file_persists_peak_and_credits(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    repo = AssetRepository(settings)
    pipeline = SfxIngestPipeline(settings, repo, None)
    source = synthesize_sfx("whoosh", tmp_path / "whoosh.wav")
    record = pipeline.ingest_file(
        source,
        auto_approve=True,
        creator="@ana",
        license="cc-by",
        attribution_required=True,
    )
    assert record.peak_offset_sec is not None
    assert record.peak_offset_sec >= 0.0
    assert record.creator == "@ana"
    assert record.license == "cc-by"
    assert record.attribution_required is True


def test_sfx_seed_pack_persists_peak_offset(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    repo = AssetRepository(settings)
    pipeline = SfxIngestPipeline(settings, repo, None)
    records = pipeline.seed_starter_pack(auto_approve=True)
    assert len(records) == 8
    assert all(
        record.peak_offset_sec is not None and record.peak_offset_sec >= 0.0
        for record in records
    )


# -- music: filtro vocal + persistência -----------------------------------------------------


def test_music_ingest_file_blocks_vocals_when_disallowed(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    repo = AssetRepository(settings)
    pipeline = MusicIngestPipeline(settings, repo, None)
    source = synthesize_music("tech-pulse", tmp_path / "bed.wav", duration_sec=2.0)
    with pytest.raises(ValueError, match="music_vocals_filtered"):
        pipeline.ingest_file(
            source,
            title="Lo-Fi Chill (feat. Vocalist)",
            allow_vocals=False,
        )
    assert repo.list_assets() == []


def test_music_ingest_file_persists_credits(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    repo = AssetRepository(settings)
    pipeline = MusicIngestPipeline(settings, repo, None)
    source = synthesize_music("tech-pulse", tmp_path / "bed.wav", duration_sec=2.0)
    record = pipeline.ingest_file(
        source,
        auto_approve=True,
        bpm=100.0,
        creator="@bob",
        license="cc0",
        attribution_required=True,
    )
    assert record.media_type == "music"
    assert record.creator == "@bob"
    assert record.license == "cc0"
    assert record.attribution_required is True
    assert record.source_url is None
