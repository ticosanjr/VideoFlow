"""Testes da Fase 3: hardening de extratores e segurança de rede/subprocessos."""

from __future__ import annotations

import subprocess
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest

import vf_vault.extractors.news_meta as news_meta_module
import vf_vault.extractors.tweet as tweet_module
import vf_vault.extractors.video as video_module
from vf_vault.extractors.news_meta import extract_news_metadata_from_url
from vf_vault.extractors.tweet import download_image_as_data_uri


def test_ytdlp_download_inserts_double_dash_and_enforces_timeout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured: dict[str, object] = {}
    expected_video = tmp_path / "video.mp4"

    def fake_run(
        cmd: list[str], **kwargs: object
    ) -> subprocess.CompletedProcess[str]:
        captured["cmd"] = cmd
        captured["kwargs"] = kwargs
        expected_video.write_bytes(b"video")
        return subprocess.CompletedProcess(
            args=cmd, returncode=0, stdout=f"{expected_video}\n", stderr=""
        )

    monkeypatch.setattr(video_module.subprocess, "run", fake_run)
    result = video_module.download_video_section(
        "--exec touch pwn",
        tmp_path / "dl",
        timeout=17,
    )
    assert result == expected_video
    cmd = captured["cmd"]
    assert isinstance(cmd, list)
    assert cmd[-2:] == ["--", "--exec touch pwn"]
    kwargs = captured["kwargs"]
    assert isinstance(kwargs, dict)
    assert kwargs["timeout"] == 17

    timeouts: list[object] = []

    def timeout_run(
        cmd: list[str], **kwargs: object
    ) -> subprocess.CompletedProcess[str]:
        timeouts.append(kwargs.get("timeout"))
        raise subprocess.TimeoutExpired(cmd=cmd, timeout=3)

    monkeypatch.setattr(video_module.subprocess, "run", timeout_run)
    with pytest.raises(video_module.VideoExtractionError, match="timeout"):
        video_module.download_video_section(
            "https://example.com/video",
            tmp_path / "dl2",
            timeout=3,
        )
    assert timeouts == [3]

    expected_audio = tmp_path / "audio.wav"
    audio_capture: dict[str, object] = {}

    def fake_audio_run(
        cmd: list[str], **kwargs: object
    ) -> subprocess.CompletedProcess[str]:
        audio_capture["cmd"] = cmd
        audio_capture["kwargs"] = kwargs
        expected_audio.write_bytes(b"audio")
        return subprocess.CompletedProcess(
            args=cmd, returncode=0, stdout=f"{expected_audio}\n", stderr=""
        )

    monkeypatch.setattr(video_module.subprocess, "run", fake_audio_run)
    audio_result = video_module.download_audio_section(
        "--exec touch pwn",
        tmp_path / "audio-dl",
        timeout=9,
    )
    assert audio_result == expected_audio
    audio_cmd = audio_capture["cmd"]
    assert isinstance(audio_cmd, list)
    assert audio_cmd[-2:] == ["--", "--exec touch pwn"]
    audio_kwargs = audio_capture["kwargs"]
    assert isinstance(audio_kwargs, dict)
    assert audio_kwargs["timeout"] == 9

    with pytest.raises(ValueError, match="timeout deve ser > 0"):
        video_module.download_video_section(
            "https://example.com/video", tmp_path / "dl3", timeout=0
        )
    with pytest.raises(ValueError, match="timeout deve ser > 0"):
        video_module.download_audio_section(
            "https://example.com/audio", tmp_path / "dl4", timeout=-1
        )


def test_video_extractor_rejects_nonfinite_intervals_and_missing_cookies(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    called = {"value": False}

    def fake_run(
        cmd: list[str], **kwargs: object
    ) -> subprocess.CompletedProcess[str]:
        _ = (cmd, kwargs)
        called["value"] = True
        return subprocess.CompletedProcess(
            args=[], returncode=0, stdout="", stderr=""
        )

    monkeypatch.setattr(video_module.subprocess, "run", fake_run)
    for start_sec, end_sec in (
        (0.0, float("inf")),
        (float("nan"), 1.0),
        (-float("inf"), 1.0),
    ):
        with pytest.raises(ValueError):
            video_module.download_video_section(
                "https://example.com/video",
                tmp_path / "dl",
                start_sec=start_sec,
                end_sec=end_sec,
            )
        with pytest.raises(ValueError):
            video_module.download_audio_section(
                "https://example.com/audio",
                tmp_path / "dl-audio",
                start_sec=start_sec,
                end_sec=end_sec,
            )
    with pytest.raises(FileNotFoundError):
        video_module.download_audio_section(
            "https://example.com/audio",
            tmp_path / "dl-audio",
            cookies_file=tmp_path / "missing-cookies.txt",
        )
    for kwargs in (
        {"min_duration_sec": float("inf")},
        {"max_duration_sec": float("nan")},
    ):
        with pytest.raises(ValueError):
            video_module.search_youtube_urls("query", **kwargs)
    source = tmp_path / "dummy.mp4"
    source.write_bytes(b"not-a-real-video")
    for slice_kwargs in (
        {"min_sec": float("nan")},
        {"max_sec": float("inf")},
        {"min_luma": float("nan")},
        {"max_luma": float("inf")},
        {"min_sharpness": float("nan")},
    ):
        with pytest.raises(ValueError):
            video_module.slice_video_into_brolls(
                source, tmp_path / "clips", **slice_kwargs
            )
    assert called["value"] is False


def test_tweet_download_image_enforces_local_max_bytes(tmp_path: Path) -> None:
    local_file = tmp_path / "image.bin"
    local_file.write_bytes(b"x" * 200)
    assert download_image_as_data_uri(str(local_file), max_bytes=100) is None
    uri = download_image_as_data_uri(str(local_file), max_bytes=200)
    assert uri is not None and uri.startswith("data:image/png;base64,")
    for invalid in (0, -1):
        with pytest.raises(ValueError, match="max_bytes deve ser > 0"):
            download_image_as_data_uri(str(local_file), max_bytes=invalid)


class _FakeStreamResponse:
    def __init__(self, url: str) -> None:
        self.url = url
        self.status_code = 200
        self.headers = {"content-type": "image/png"}
        self._chunks = [b"image-bytes"]

    def iter_bytes(self) -> Iterator[bytes]:
        return iter(self._chunks)


class _FakeStreamContext:
    def __init__(self, response: _FakeStreamResponse) -> None:
        self._response = response

    def __enter__(self) -> _FakeStreamResponse:
        return self._response

    def __exit__(self, *args: object) -> bool:
        _ = args
        return False


class _FakeHttpClient:
    def __init__(self, response: _FakeStreamResponse) -> None:
        self._response = response

    def __enter__(self) -> _FakeHttpClient:
        return self

    def __exit__(self, *args: object) -> bool:
        _ = args
        return False

    def stream(
        self, method: str, url: str, **kwargs: object
    ) -> _FakeStreamContext:
        _ = (method, url, kwargs)
        return _FakeStreamContext(self._response)


def test_tweet_download_image_rejects_non_http_redirect(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_client = _FakeHttpClient(_FakeStreamResponse("file:///etc/passwd"))

    def fake_build_client(timeout: float = 10.0) -> _FakeHttpClient:
        _ = timeout
        return fake_client

    monkeypatch.setattr(tweet_module, "build_http_client", fake_build_client)
    assert download_image_as_data_uri("https://example.com/a.png") is None


def test_tweet_download_image_narrows_exception_handling(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        raise TypeError("erro de programação")

    def fake_build_client(timeout: float = 10.0) -> httpx.Client:
        return httpx.Client(
            transport=httpx.MockTransport(handler), timeout=timeout
        )

    monkeypatch.setattr(tweet_module, "build_http_client", fake_build_client)
    with pytest.raises(TypeError):
        download_image_as_data_uri("https://example.com/a.png")


class _CountingByteStream(httpx.SyncByteStream):
    def __init__(self, payload: bytes, chunk_size: int = 65536) -> None:
        self._payload = payload
        self._chunk_size = chunk_size
        self.bytes_yielded = 0

    def __iter__(self) -> Iterator[bytes]:
        for offset in range(0, len(self._payload), self._chunk_size):
            chunk = self._payload[offset : offset + self._chunk_size]
            self.bytes_yielded += len(chunk)
            yield chunk


def test_news_meta_validates_timeout_and_caps_stream_bytes() -> None:
    for invalid_timeout in (
        float("nan"),
        float("inf"),
        -float("inf"),
        0.0,
        -1.0,
    ):
        with pytest.raises(ValueError, match="timeout deve ser finito e > 0"):
            extract_news_metadata_from_url(
                "https://example.com/news", timeout=invalid_timeout
            )

    prefix = (
        b"<html><head><title>Noticia Grande</title>"
        b'<meta property="og:title" content="Manchete">'
        b'<meta property="og:description" content="Resumo">'
        b"</head><body>"
    )
    late_meta = b'<meta property="og:site_name" content="TARDIO">'
    payload = prefix + b"x" * (4 * 1024 * 1024) + late_meta + b"</body></html>"
    stream = _CountingByteStream(payload)

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={
                "content-type": "text/html; charset=utf-8",
                "content-length": str(len(payload)),
            },
            stream=stream,
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        meta = extract_news_metadata_from_url(
            "https://example.com/news", client=client
        )
    assert meta.headline == "Manchete"
    assert meta.summary == "Resumo"
    assert meta.source_name == "example.com"
    assert meta.source_name != "TARDIO"
    assert stream.bytes_yielded == news_meta_module._MAX_HTML_BYTES
    assert stream.bytes_yielded < len(payload)


def test_news_meta_rejects_binary_content_type() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "video/mp4"},
            content=b"not-html",
        )

    with (
        httpx.Client(transport=httpx.MockTransport(handler)) as client,
        pytest.raises(ValueError, match="content_type_nao_html"),
    ):
        extract_news_metadata_from_url(
            "https://example.com/video", client=client
        )
