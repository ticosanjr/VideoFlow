"""Testes da Fase 2 v0.2: qualidade visual, tweet com vídeo e near-duplicate."""

from __future__ import annotations

import io
import os
import tempfile
from collections.abc import Iterator
from pathlib import Path

import httpx
import numpy as np
import pytest
from conftest import FakeEmbedder
from PIL import Image

import broll_factory.pipeline.ingest as ingest_module
from broll_factory.config import Settings
from broll_factory.db import AssetCreate, AssetRepository
from broll_factory.extractors.tweet import (
    SyndicationTweetProvider,
    TweetData,
    TwitterApiIoProvider,
)
from broll_factory.extractors.video import VideoExtractionError, slice_video_into_brolls
from broll_factory.media.ffmpeg import encode_png_stream, probe_media
from broll_factory.media.quality import (
    compute_dhash,
    evaluate_frame_quality,
    hamming_distance,
    is_visual_duplicate,
)
from broll_factory.pipeline.ingest import IngestPipeline
from broll_factory.render.renderer import RenderOptions, TweetCardPayload
from broll_factory.search.embedder import SemanticSearchEngine

# -- padrões sintéticos -------------------------------------------------------


def _checker_array() -> np.ndarray:
    yy, xx = np.mgrid[0:1080, 0:1920]
    return np.where(
        (((xx // 20 + yy // 20) % 2) == 0)[..., None],
        np.array([220, 30, 30], dtype=np.uint8),
        np.array([10, 10, 10], dtype=np.uint8),
    ).astype(np.uint8)


def _noise_array() -> np.ndarray:
    rng = np.random.default_rng(7)
    return rng.integers(0, 256, (1080, 1920, 3), dtype=np.uint8)


def _save_png(path: Path, array: np.ndarray) -> Path:
    Image.fromarray(array).save(path, format="PNG")
    return path


def _png_bytes(array: np.ndarray) -> bytes:
    buffer = io.BytesIO()
    Image.fromarray(array).save(buffer, format="PNG")
    return buffer.getvalue()


def _solid_array(color: tuple[int, int, int]) -> np.ndarray:
    array = np.zeros((1080, 1920, 3), dtype=np.uint8)
    array[:, :] = color
    return array


# -- evaluate_frame_quality / dHash -------------------------------------------


def test_quality_black_too_dark(tmp_path: Path) -> None:
    path = _save_png(tmp_path / "black.png", _solid_array((0, 0, 0)))
    quality = evaluate_frame_quality(path)
    assert quality.mean_luma == pytest.approx(0.0, abs=0.1)
    assert quality.accepted is False
    assert quality.reject_reason == "too_dark"


def test_quality_white_too_bright(tmp_path: Path) -> None:
    path = _save_png(tmp_path / "white.png", _solid_array((255, 255, 255)))
    quality = evaluate_frame_quality(path)
    assert quality.mean_luma == pytest.approx(255.0, abs=0.1)
    assert quality.accepted is False
    assert quality.reject_reason == "too_bright"


def test_quality_smooth_gradient_too_blurry(tmp_path: Path) -> None:
    gradient = np.tile(np.linspace(0, 255, 320, dtype=np.uint8), (180, 1))
    array = np.stack([gradient, gradient, gradient], axis=-1)
    path = _save_png(tmp_path / "gradient.png", array)
    quality = evaluate_frame_quality(path)
    assert quality.accepted is False
    assert quality.reject_reason == "too_blurry"
    assert quality.sharpness < 35.0


def test_quality_checkerboard_accepted(tmp_path: Path) -> None:
    path = _save_png(tmp_path / "checker.png", _checker_array())
    quality = evaluate_frame_quality(path)
    assert quality.accepted is True
    assert quality.reject_reason is None
    assert quality.sharpness >= 35.0
    assert 18.0 <= quality.mean_luma <= 240.0


def test_quality_small_image_raises(tmp_path: Path) -> None:
    path = tmp_path / "tiny.png"
    Image.new("RGB", (2, 2), (120, 120, 120)).save(path, format="PNG")
    with pytest.raises(ValueError):
        evaluate_frame_quality(path)


def test_dhash_and_hamming(tmp_path: Path) -> None:
    first = _save_png(tmp_path / "a.png", _checker_array())
    second = _save_png(tmp_path / "b.png", _checker_array())
    other = _save_png(tmp_path / "c.png", _noise_array())
    hash_a = compute_dhash(first)
    assert hash_a == compute_dhash(second)
    assert 0 <= hash_a < (1 << 64)
    assert hamming_distance(hash_a, compute_dhash(second)) == 0
    assert hamming_distance(hash_a, compute_dhash(other)) > 6
    assert hamming_distance(0b1111, 0b0000) == 4
    assert hamming_distance(0xFF, 0x00) == 8


def test_is_visual_duplicate_threshold() -> None:
    assert is_visual_duplicate(0, [], max_hamming=6) is False
    assert is_visual_duplicate(0, [0], max_hamming=6) is True
    assert is_visual_duplicate(0, [(1 << 6) - 1], max_hamming=6) is True
    assert is_visual_duplicate(0, [(1 << 7) - 1], max_hamming=6) is False


# -- slice com filtro ----------------------------------------------------------


def _make_segmented_video(path: Path, segments: list[np.ndarray]) -> Path:
    frame_bytes = [_png_bytes(array) for array in segments]

    def frames() -> Iterator[bytes]:
        for frame in frame_bytes:
            for _index in range(30):
                yield frame

    encode_png_stream(frames(), path, fps=10, encoder="libx264")
    return path


def test_slice_discards_black_and_duplicate_segments(tmp_path: Path) -> None:
    pytest.importorskip("scenedetect")
    checker = _checker_array()
    source = _make_segmented_video(
        tmp_path / "source.mp4",
        [_solid_array((0, 0, 0)), checker, _noise_array(), checker],
    )
    output_dir = tmp_path / "clips"
    clips = slice_video_into_brolls(
        source, output_dir, min_sec=2.0, max_sec=4.0, max_clips=10, encoder="libx264"
    )
    assert len(clips) == 2
    assert [clip.name for clip in clips] == ["clip_002.mp4", "clip_003.mp4"]
    for clip in clips:
        info = probe_media(clip)
        assert info.width == 1920 and info.height == 1080
    # Sem lixo: nem PNG de qualidade, nem clipes rejeitados/temporários.
    remaining = sorted(p.name for p in output_dir.iterdir())
    assert remaining == ["clip_002.mp4", "clip_003.mp4"]


# -- parsing de tweet com vídeo -------------------------------------------------


def _syndication_payload(extra: dict[str, object]) -> dict[str, object]:
    payload: dict[str, object] = {
        "id_str": "123456789",
        "text": "com vídeo",
        "created_at": "Wed Jan 01 00:00:00 +0000 2026",
        "favorite_count": 1,
        "retweet_count": 0,
        "user": {
            "name": "Sam Altman",
            "screen_name": "sama",
            "profile_image_url_https": "https://pbs.twimg.com/a.png",
            "verified": True,
        },
    }
    payload.update(extra)
    return payload


def test_syndication_parses_native_video_best_mp4() -> None:
    payload = _syndication_payload(
        {
            "mediaDetails": [
                {
                    "type": "video",
                    "media_url_https": "https://video.twimg.com/poster.jpg",
                    "video_info": {
                        "variants": [
                            {
                                "content_type": "application/x-mpegURL",
                                "url": "https://video.twimg.com/x.m3u8",
                            },
                            {
                                "content_type": "video/mp4",
                                "bitrate": 256000,
                                "url": "https://video.twimg.com/low.mp4",
                            },
                            {
                                "content_type": "video/mp4",
                                "bitrate": 832000,
                                "url": "https://video.twimg.com/high.mp4",
                            },
                        ]
                    },
                }
            ]
        }
    )

    def handler(request: httpx.Request) -> httpx.Response:
        _ = request
        return httpx.Response(200, json=payload)

    provider = SyndicationTweetProvider(transport=httpx.MockTransport(handler))
    tweet = provider.fetch("https://x.com/sama/status/123456789")
    assert tweet.has_video is True
    assert tweet.video_url == "https://video.twimg.com/high.mp4"


def test_syndication_parses_animated_gif() -> None:
    payload = _syndication_payload(
        {
            "entities": {
                "media": [
                    {
                        "type": "animated_gif",
                        "media_url_https": "https://video.twimg.com/gif.jpg",
                        "video_info": {
                            "variants": [
                                {
                                    "content_type": "video/mp4",
                                    "bitrate": 100000,
                                    "url": "https://video.twimg.com/gif.mp4",
                                }
                            ]
                        },
                    }
                ]
            }
        }
    )

    def handler(request: httpx.Request) -> httpx.Response:
        _ = request
        return httpx.Response(200, json=payload)

    provider = SyndicationTweetProvider(transport=httpx.MockTransport(handler))
    tweet = provider.fetch("123456789")
    assert tweet.has_video is True
    assert tweet.video_url == "https://video.twimg.com/gif.mp4"


def test_syndication_without_video_flags_false() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        _ = request
        return httpx.Response(200, json=_syndication_payload({}))

    provider = SyndicationTweetProvider(transport=httpx.MockTransport(handler))
    tweet = provider.fetch("123456789")
    assert tweet.has_video is False
    assert tweet.video_url is None


def test_twitterapi_parses_video() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        _ = request
        return httpx.Response(
            200,
            json={
                "data": {
                    "tweets": [
                        {
                            "id": "555",
                            "text": "api com vídeo",
                            "author": {"userName": "sama", "name": "Sam"},
                            "extendedEntities": {
                                "media": [
                                    {
                                        "type": "video",
                                        "video_info": {
                                            "variants": [
                                                {
                                                    "content_type": "video/mp4",
                                                    "bitrate": 500000,
                                                    "url": "https://video.twimg.com/api.mp4",
                                                }
                                            ]
                                        },
                                    }
                                ]
                            },
                        }
                    ]
                }
            },
        )

    provider = TwitterApiIoProvider(
        "secret", transport=httpx.MockTransport(handler)
    )
    tweet = provider.fetch("555")
    assert tweet.has_video is True
    assert tweet.video_url == "https://video.twimg.com/api.mp4"


# -- pipeline: tweet vídeo + near-duplicate -------------------------------------


_VIDEO_CACHE: dict[str, bytes] = {}


def _cached_solid_video(key: str, color: tuple[int, int, int]) -> bytes:
    cached = _VIDEO_CACHE.get(key)
    if cached is not None:
        return cached
    fd, raw_path = tempfile.mkstemp(prefix="fake-video-", suffix=".mp4")
    os.close(fd)
    temp_path = Path(raw_path)
    try:
        def frames() -> Iterator[bytes]:
            buffer = io.BytesIO()
            Image.new("RGB", (320, 180), color).save(buffer, format="PNG")
            frame = buffer.getvalue()
            for _index in range(10):
                yield frame

        encode_png_stream(frames(), temp_path, fps=10, encoder="libx264")
        content = temp_path.read_bytes()
    finally:
        temp_path.unlink(missing_ok=True)
    _VIDEO_CACHE[key] = content
    return content


class FakeTweetProvider:
    def __init__(self, tweet: TweetData) -> None:
        self._tweet = tweet

    def fetch(self, url_or_id: str) -> TweetData:
        _ = url_or_id
        return self._tweet


class FakeDownloader:
    def __init__(self, color: tuple[int, int, int] = (0, 220, 0)) -> None:
        self.color = color
        self.calls: list[tuple[tuple[object, ...], dict[str, object]]] = []
        self.fail = False

    def __call__(self, *args: object, **kwargs: object) -> Path:
        self.calls.append((args, dict(kwargs)))
        if self.fail:
            raise VideoExtractionError("download falhou (fake)")
        output_dir = Path(str(args[1])) if len(args) > 1 else Path(".")
        output_dir.mkdir(parents=True, exist_ok=True)
        target = output_dir / "downloaded.mp4"
        target.write_bytes(_cached_solid_video("green-video", self.color))
        return target


class FakeRenderer:
    def __init__(self) -> None:
        self.calls: list[TweetCardPayload] = []

    def __call__(
        self,
        payload: TweetCardPayload,
        output_path: Path,
        options: RenderOptions | None = None,
    ) -> object:
        _ = options
        self.calls.append(payload)
        target = Path(output_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(_cached_solid_video("red-card", (220, 30, 30)))
        return probe_media(target)


def _tweet_with_video() -> TweetData:
    return TweetData(
        tweet_id="123",
        author_name="Sam Altman",
        author_handle="sama",
        text="tweet com vídeo verde",
        verified=True,
        has_video=True,
        video_url="https://video.example/clip.mp4",
        source_url="https://x.com/sama/status/123",
    )


def _make_pipeline(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    provider: FakeTweetProvider,
    downloader: FakeDownloader,
    renderer: FakeRenderer,
) -> tuple[Settings, AssetRepository, IngestPipeline]:
    settings = Settings(
        data_dir=tmp_path / "data",
        video_encoder="libx264",
        ytdlp_cookies_from_browser="firefox",
        ytdlp_js_runtime="node",
    )
    repo = AssetRepository(settings)
    monkeypatch.setattr(
        ingest_module, "resolve_tweet_provider", lambda _settings: provider
    )
    monkeypatch.setattr(ingest_module, "download_video_section", downloader)
    monkeypatch.setattr(ingest_module, "render_tweet_card", renderer)
    monkeypatch.setattr(
        ingest_module, "download_image_as_data_uri", lambda _url: None
    )
    pipeline = IngestPipeline(settings, repo, FakeEmbedder())
    return settings, repo, pipeline


def test_pipeline_prefers_native_tweet_video(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    downloader = FakeDownloader()
    renderer = FakeRenderer()
    _settings, repo, pipeline = _make_pipeline(
        tmp_path, monkeypatch, FakeTweetProvider(_tweet_with_video()), downloader, renderer
    )
    records = pipeline.ingest_url("https://x.com/sama/status/123")
    assert len(records) == 1
    assert "tipo:tweet-video" in records[0].tags
    assert "tipo:tweet" not in records[0].tags
    assert records[0].source_type == "video"
    assert renderer.calls == []
    assert len(repo.list_assets()) == 1

    args, kwargs = downloader.calls[0]
    assert args[0] == "https://video.example/clip.mp4"
    assert kwargs["cookies_from_browser"] == "firefox"
    assert kwargs["js_runtime"] == "node"
    assert kwargs["cookies_file"] is None


def test_pipeline_tweet_video_card_only_when_not_preferred(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    downloader = FakeDownloader()
    renderer = FakeRenderer()
    _settings, _repo, pipeline = _make_pipeline(
        tmp_path, monkeypatch, FakeTweetProvider(_tweet_with_video()), downloader, renderer
    )
    records = pipeline.ingest_url(
        "https://x.com/sama/status/123", prefer_tweet_video=False
    )
    assert len(records) == 1
    assert "tipo:tweet" in records[0].tags
    assert downloader.calls == []
    assert len(renderer.calls) == 1


def test_pipeline_tweet_video_and_card_when_alpha(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    downloader = FakeDownloader()
    renderer = FakeRenderer()
    _settings, _repo, pipeline = _make_pipeline(
        tmp_path, monkeypatch, FakeTweetProvider(_tweet_with_video()), downloader, renderer
    )
    # Vídeos fake sólidos teriam dhash 0 igual; desliga o bloqueio por dHash aqui.
    records = pipeline.ingest_url(
        "https://x.com/sama/status/123", alpha=True, max_dhash_distance=None
    )
    assert len(records) == 2
    assert "tipo:tweet-video" in records[0].tags
    assert "tipo:tweet" in records[1].tags
    assert "uso:alpha" in records[1].tags
    assert len(renderer.calls) == 1


def test_pipeline_tweet_video_download_failure_propagates(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    downloader = FakeDownloader()
    downloader.fail = True
    renderer = FakeRenderer()
    _settings, repo, pipeline = _make_pipeline(
        tmp_path, monkeypatch, FakeTweetProvider(_tweet_with_video()), downloader, renderer
    )
    with pytest.raises(VideoExtractionError):
        pipeline.ingest_url("https://x.com/sama/status/123")
    assert repo.list_assets() == []


def test_pipeline_blocks_embedding_near_duplicate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    downloader = FakeDownloader(color=(0, 220, 0))
    renderer = FakeRenderer()
    settings, repo, pipeline = _make_pipeline(
        tmp_path, monkeypatch, FakeTweetProvider(_tweet_with_video()), downloader, renderer
    )
    _ = settings
    # Seed: asset inbox existente com a mesma thumbnail verde indexada.
    seed_thumb = tmp_path / "seed.png"
    Image.new("RGB", (32, 32), (0, 220, 0)).save(seed_thumb, format="PNG")
    seed = repo.create_asset(
        AssetCreate(
            file_path=tmp_path / "seed.mp4",
            sha256="9" * 64,
            thumb_path=seed_thumb,
            source_type="video",
            duration_sec=1.0,
            width=320,
            height=180,
        ),
        tags=["tipo:footage"],
    )
    engine = SemanticSearchEngine(repo, FakeEmbedder())
    engine.index_asset(seed.id)

    records = pipeline.ingest_url("https://x.com/sama/status/123")
    assert len(records) == 1
    assert records[0].id == seed.id
    assert len(repo.list_assets()) == 1

    # Com max_duplicate_sim=None o bloqueio é desligado e um novo asset nasce.
    allowed = pipeline.ingest_url(
        "https://x.com/sama/status/123", max_duplicate_sim=None
    )
    assert allowed[0].id != seed.id
    assert len(repo.list_assets()) == 2


@pytest.mark.parametrize("bad_value", [0.0, -0.5, 1.5])
def test_pipeline_max_duplicate_sim_range(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    bad_value: float,
) -> None:
    downloader = FakeDownloader()
    renderer = FakeRenderer()
    _settings, _repo, pipeline = _make_pipeline(
        tmp_path, monkeypatch, FakeTweetProvider(_tweet_with_video()), downloader, renderer
    )
    with pytest.raises(ValueError):
        pipeline.ingest_url(
            "https://x.com/sama/status/123", max_duplicate_sim=bad_value
        )
