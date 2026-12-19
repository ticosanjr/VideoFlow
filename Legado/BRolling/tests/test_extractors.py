"""Testes da Fase 4: tweets, sites/imagens e recorte yt-dlp/PySceneDetect."""

from __future__ import annotations

import base64
import io
import json
import math
import shutil
import subprocess
import sys
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx
import numpy as np
import pytest
from PIL import Image

import broll_factory.extractors.tweet as tweet_module
import broll_factory.extractors.video as video_module
from broll_factory.config import Settings
from broll_factory.extractors.tweet import (
    ManualTweetProvider,
    ProviderNotConfiguredError,
    SyndicationTweetProvider,
    TweetData,
    TweetExtractionError,
    TwitterApiIoProvider,
    _syndication_token,
    download_image_as_data_uri,
    extract_tweet_id,
    resolve_tweet_provider,
)
from broll_factory.extractors.video import VideoExtractionError
from broll_factory.extractors.web import (
    _HIDE_CSS,
    capture_website,
    extract_large_images,
)
from broll_factory.media.ffmpeg import encode_png_stream, probe_media

pytestmark = pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="ffmpeg/ffprobe ausentes no PATH",
)


# -- extract_tweet_id -------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("123456789", "123456789"),
        ("https://x.com/sama/status/123456789", "123456789"),
        ("https://twitter.com/sama/status/987654321?s=20", "987654321"),
        ("x.com/user/status/111222333/photo/1", "111222333"),
    ],
)
def test_extract_tweet_id_valid(raw: str, expected: str) -> None:
    assert extract_tweet_id(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "abc",
        "12a34",
        "https://example.com/user/status/123",
        "https://x.com/user",
        "https://x.com/user/status/",
    ],
)
def test_extract_tweet_id_invalid(raw: str) -> None:
    with pytest.raises(ValueError):
        extract_tweet_id(raw)


# -- syndication ------------------------------------------------------------


def _syndication_payload() -> dict[str, object]:
    return {
        "id_str": "123456789",
        "text": "hello world",
        "created_at": "Wed Jan 01 00:00:00 +0000 2026",
        "favorite_count": 42,
        "retweet_count": 7,
        "user": {
            "name": "Sam Altman",
            "screen_name": "sama",
            "profile_image_url_https": "https://pbs.twimg.com/a.png",
            "verified": True,
        },
        "entities": {
            "media": [{"media_url_https": "https://pbs.twimg.com/m.jpg"}]
        },
    }


def test_syndication_provider_ok() -> None:
    seen: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["id"] = request.url.params.get("id", "")
        seen["token"] = request.url.params.get("token", "")
        return httpx.Response(200, json=_syndication_payload())

    provider = SyndicationTweetProvider(transport=httpx.MockTransport(handler))
    tweet = provider.fetch("https://x.com/sama/status/123456789")
    assert tweet.tweet_id == "123456789"
    assert tweet.author_name == "Sam Altman"
    assert tweet.author_handle == "sama"
    assert tweet.text == "hello world"
    assert tweet.verified is True
    assert tweet.likes == 42 and tweet.retweets == 7
    assert tweet.media_urls == ["https://pbs.twimg.com/m.jpg"]
    assert tweet.source_url == "https://x.com/sama/status/123456789"
    assert seen["id"] == "123456789"
    assert seen["token"]


def _int_only_base36_token(tweet_id: str) -> str:
    digits = "0123456789abcdefghijklmnopqrstuvwxyz"
    value = abs((int(tweet_id) / 1e15) * math.pi)
    remaining = int(value)
    encoded = ""
    while remaining > 0:
        remaining, remainder = divmod(remaining, 36)
        encoded = digits[remainder] + encoded
    return encoded.replace("0", "") or "1"


def test_syndication_token_includes_fraction() -> None:
    real_id = "1234567890123456789"
    token = _syndication_token(real_id)
    int_only = _int_only_base36_token(real_id)
    assert token != int_only
    assert len(token) > len(int_only)
    assert "." not in token
    assert token != "1"
    # ID minúsculo (parte inteira 0): dígitos vêm da fração, nunca "1" fixo.
    assert _syndication_token("20") != "1"
    assert _syndication_token("20")


@pytest.mark.parametrize("status", [403, 404])
def test_syndication_provider_http_error(status: int) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, text="error")

    provider = SyndicationTweetProvider(transport=httpx.MockTransport(handler))
    with pytest.raises(TweetExtractionError):
        provider.fetch("123456789")


def test_syndication_provider_incomplete_json() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"id_str": "123"})

    provider = SyndicationTweetProvider(transport=httpx.MockTransport(handler))
    with pytest.raises(TweetExtractionError):
        provider.fetch("123456789")


# -- twitterapi.io / resolve ------------------------------------------------


def test_twitterapi_provider_requires_key() -> None:
    with pytest.raises(ProviderNotConfiguredError):
        TwitterApiIoProvider("")
    with pytest.raises(ProviderNotConfiguredError):
        TwitterApiIoProvider(None)


def test_twitterapi_provider_ok() -> None:
    seen_headers: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen_headers.update(dict(request.headers))
        return httpx.Response(
            200,
            json={
                "data": {
                    "tweets": [
                        {
                            "id": "555",
                            "text": "tweet via api",
                            "createdAt": "2026-01-01T00:00:00Z",
                            "likeCount": 3,
                            "retweetCount": 1,
                            "author": {
                                "userName": "sama",
                                "name": "Sam Altman",
                                "isBlueVerified": True,
                                "profilePicture": "https://img/a.png",
                            },
                        }
                    ]
                }
            },
        )

    provider = TwitterApiIoProvider(
        "secret-key", transport=httpx.MockTransport(handler)
    )
    tweet = provider.fetch("555")
    assert tweet.tweet_id == "555"
    assert tweet.author_handle == "sama"
    assert tweet.verified is True
    assert tweet.likes == 3
    assert seen_headers.get("x-api-key") == "secret-key"


def test_resolve_tweet_provider_modes() -> None:
    auto_free = resolve_tweet_provider(Settings(tweet_provider="auto"))
    assert isinstance(auto_free, SyndicationTweetProvider)

    auto_paid = resolve_tweet_provider(
        Settings(tweet_provider="auto", twitterapi_io_key="k")
    )
    assert isinstance(auto_paid, TwitterApiIoProvider)

    assert isinstance(
        resolve_tweet_provider(Settings(tweet_provider="syndication")),
        SyndicationTweetProvider,
    )
    assert isinstance(
        resolve_tweet_provider(Settings(tweet_provider="manual")),
        ManualTweetProvider,
    )
    assert isinstance(
        resolve_tweet_provider(
            Settings(tweet_provider="twitterapi_io", twitterapi_io_key="k")
        ),
        TwitterApiIoProvider,
    )


# -- manual / data uri ------------------------------------------------------


def test_manual_provider_from_path_and_stored_path(tmp_path: Path) -> None:
    payload = TweetData(
        tweet_id="77",
        author_name="Ana",
        author_handle="ana",
        text="manual",
        source_url="https://x.com/ana/status/77",
    )
    json_path = tmp_path / "tweet.json"
    json_path.write_text(payload.model_dump_json(), encoding="utf-8")

    by_argument = ManualTweetProvider().fetch(str(json_path))
    assert by_argument.tweet_id == "77"
    by_stored = ManualTweetProvider(json_path).fetch("77")
    assert by_stored.text == "manual"


def test_manual_provider_invalid_json(tmp_path: Path) -> None:
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"nope": 1}), encoding="utf-8")
    with pytest.raises(TweetExtractionError):
        ManualTweetProvider().fetch(str(bad))


def test_download_image_as_data_uri_success(monkeypatch: pytest.MonkeyPatch) -> None:
    buffer = io.BytesIO()
    Image.new("RGB", (4, 4), (255, 0, 0)).save(buffer, format="PNG")
    content = buffer.getvalue()

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, content=content, headers={"content-type": "image/png"}
        )

    def fake_build_client(timeout: float = 10.0) -> httpx.Client:
        return httpx.Client(
            transport=httpx.MockTransport(handler), timeout=timeout
        )

    monkeypatch.setattr(tweet_module, "build_http_client", fake_build_client)
    uri = download_image_as_data_uri("https://example.com/a.png")
    assert uri is not None and uri.startswith("data:image/png;base64,")
    encoded = uri.split(",", 1)[1]
    assert base64.b64decode(encoded) == content


def test_download_image_as_data_uri_failure_returns_none(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        raise RuntimeError("rede indisponível")

    def fake_build_client(timeout: float = 10.0) -> httpx.Client:
        return httpx.Client(
            transport=httpx.MockTransport(handler), timeout=timeout
        )

    monkeypatch.setattr(tweet_module, "build_http_client", fake_build_client)
    assert download_image_as_data_uri("https://example.com/a.png") is None


# -- web --------------------------------------------------------------------


@pytest.mark.parametrize(
    "url",
    ["file:///etc/passwd", "javascript:alert(1)", "ftp://example.com/x", "sem-esquema"],
)
def test_capture_website_rejects_non_http(url: str, tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        capture_website(url, tmp_path)


def test_hide_css_covers_gdpr_and_scroll_unlock() -> None:
    assert "onetrust" in _HIDE_CSS
    assert "didomi" in _HIDE_CSS
    assert "modal-backdrop" in _HIDE_CSS
    assert "overflow: auto !important" in _HIDE_CSS
    assert "height: auto !important" in _HIDE_CSS


def test_extract_large_images_pools_single_http_client(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _png = _png_bytes((900, 400))

    class FakeClient:
        instances = 0
        closed = False

        def __init__(
            self,
            timeout: float = 15.0,
            follow_redirects: bool = False,
            headers: object = None,
            transport: object = None,
        ) -> None:
            _ = (timeout, follow_redirects, headers, transport)
            type(self).instances += 1

        def __enter__(self) -> FakeClient:
            return self

        def __exit__(self, *args: object) -> None:
            type(self).closed = True

        def get(self, url: str, **kwargs: object) -> httpx.Response:
            _ = (url, kwargs)
            return httpx.Response(
                200, content=_png, headers={"content-type": "image/png"}
            )

    monkeypatch.setattr(httpx, "Client", FakeClient)
    data_uri = "data:image/png;base64," + base64.b64encode(_png).decode("ascii")
    results = extract_large_images(
        [
            {"src": "https://example.com/a.png", "naturalWidth": 900},
            {"src": data_uri, "naturalWidth": 900},
            {"src": "https://example.com/b.png", "naturalWidth": 900},
        ],
        tmp_path / "imgs",
        min_image_width=800,
        max_images=5,
    )
    assert len(results) == 3
    assert FakeClient.instances == 1
    assert FakeClient.closed is True

    FakeClient.instances = 0
    only_data = extract_large_images(
        [{"src": data_uri, "naturalWidth": 900}],
        tmp_path / "imgs2",
        min_image_width=800,
    )
    assert len(only_data) == 1
    assert FakeClient.instances == 0


def _png_bytes(size: tuple[int, int]) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, (20, 120, 200)).save(buffer, format="PNG")
    return buffer.getvalue()


class _LocalSiteHandler(BaseHTTPRequestHandler):
    png: bytes = b""

    def do_GET(self) -> None:
        if self.path == "/big.png":
            body = type(self).png
            content_type = "image/png"
        else:
            body = (
                b"<html><head><title>Local Site</title></head><body>"
                b'<div id="cookie-banner">cookies</div>'
                b"<h1>ola</h1><img src=\"/big.png\">"
                b"</body></html>"
            )
            content_type = "text/html; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        _ = (format, args)


def test_capture_website_local_server(tmp_path: Path) -> None:
    pytest.importorskip("playwright")
    _LocalSiteHandler.png = _png_bytes((900, 400))
    server = ThreadingHTTPServer(("127.0.0.1", 0), _LocalSiteHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        port = int(server.server_address[1])
        result = capture_website(
            f"http://127.0.0.1:{port}/",
            tmp_path / "cap",
            extract_images=True,
            min_image_width=800,
            max_images=5,
            timeout_ms=15000,
        )
    finally:
        server.shutdown()
        server.server_close()
    assert result.title == "Local Site"
    assert result.screenshot_path.exists()
    assert len(result.extracted_images) == 1
    assert result.extracted_images[0].exists()


# -- download_video_section (mock) ------------------------------------------


def test_download_video_section_builds_command(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    captured: dict[str, object] = {}
    expected_file = tmp_path / "video [abc].mp4"

    def fake_run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        captured["cmd"] = cmd
        captured["kwargs"] = kwargs
        expected_file.write_bytes(b"video")
        return subprocess.CompletedProcess(
            args=cmd, returncode=0, stdout=f"{expected_file}\n", stderr=""
        )

    monkeypatch.setattr(subprocess, "run", fake_run)
    result = video_module.download_video_section(
        "https://youtube.com/watch?v=abc",
        tmp_path / "dl",
        start_sec=10.0,
        end_sec=15.0,
    )
    cmd = captured["cmd"]
    assert isinstance(cmd, list)
    assert cmd[0] == sys.executable
    assert cmd[1:3] == ["-m", "yt_dlp"]
    assert "--download-sections" in cmd
    assert "*10.0-15.0" in cmd
    assert "--force-keyframes-at-cuts" in cmd
    assert result == expected_file


def test_download_video_section_invalid_range(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    called = {"value": False}

    def fake_run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        called["value"] = True
        return subprocess.CompletedProcess(args=cmd, returncode=0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    with pytest.raises(ValueError):
        video_module.download_video_section(
            "https://youtube.com/watch?v=x", tmp_path, start_sec=15.0, end_sec=10.0
        )
    with pytest.raises(ValueError):
        video_module.download_video_section(
            "https://youtube.com/watch?v=x", tmp_path, start_sec=-1.0, end_sec=5.0
        )
    with pytest.raises(ValueError):
        video_module.download_video_section(
            "https://youtube.com/watch?v=x", tmp_path, start_sec=5.0
        )
    assert called["value"] is False


def test_download_video_section_failure(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def fake_run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(
            args=cmd, returncode=1, stdout="", stderr="ERROR: unavailable"
        )

    monkeypatch.setattr(subprocess, "run", fake_run)
    with pytest.raises(VideoExtractionError):
        video_module.download_video_section(
            "https://youtube.com/watch?v=x", tmp_path
        )


# -- slice_video_into_brolls (real, sintético) -------------------------------


def _synthetic_cuts_video(path: Path) -> Path:
    # Padrões nítidos e distintos (dHash) por segmento: passam no filtro de
    # qualidade da v0.2 Fase 2 mantendo os cortes de cena detectáveis.
    yy, xx = np.mgrid[0:1080, 0:1920]
    checker = np.where(
        (((xx // 20 + yy // 20) % 2) == 0)[..., None],
        np.array([220, 30, 30], dtype=np.uint8),
        np.array([10, 10, 10], dtype=np.uint8),
    ).astype(np.uint8)
    rng = np.random.default_rng(7)
    noise = rng.integers(0, 256, (1080, 1920, 3), dtype=np.uint8)
    stripes = np.where(
        (((xx // 30) % 2) == 0)[..., None],
        np.array([30, 30, 220], dtype=np.uint8),
        np.array([230, 200, 30], dtype=np.uint8),
    ).astype(np.uint8)

    def png_bytes(array: np.ndarray) -> bytes:
        buffer = io.BytesIO()
        Image.fromarray(array).save(buffer, format="PNG")
        return buffer.getvalue()

    frame_bytes = [png_bytes(checker), png_bytes(noise), png_bytes(stripes)]

    def frames() -> Iterator[bytes]:
        for frame in frame_bytes:
            for _index in range(30):
                yield frame

    encode_png_stream(frames(), path, fps=10, encoder="libx264")
    return path


def test_slice_video_into_brolls_synthetic(tmp_path: Path) -> None:
    pytest.importorskip("scenedetect")
    source = _synthetic_cuts_video(tmp_path / "cuts.mp4")
    output_dir = tmp_path / "clips"
    clips = video_module.slice_video_into_brolls(
        source, output_dir, min_sec=2.0, max_sec=4.0, max_clips=10, encoder="libx264"
    )
    assert len(clips) == 3
    for clip in clips:
        assert clip.exists()
        info = probe_media(clip)
        assert info.width == 1920 and info.height == 1080
        assert info.has_audio is False
        assert info.duration_sec == pytest.approx(3.0, abs=0.6)


def test_slice_video_into_brolls_validation(tmp_path: Path) -> None:
    source = _synthetic_cuts_video(tmp_path / "cuts.mp4")
    with pytest.raises(ValueError):
        video_module.slice_video_into_brolls(
            source, tmp_path / "out", min_sec=0, max_sec=4.0
        )
    with pytest.raises(ValueError):
        video_module.slice_video_into_brolls(
            source, tmp_path / "out", min_sec=5.0, max_sec=4.0
        )
    with pytest.raises(FileNotFoundError):
        video_module.slice_video_into_brolls(tmp_path / "missing.mp4", tmp_path / "out")
