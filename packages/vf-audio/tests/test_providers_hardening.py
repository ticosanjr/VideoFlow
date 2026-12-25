from __future__ import annotations

import concurrent.futures
import threading
import time
import wave
from pathlib import Path

import httpx
import numpy as np
import pytest

from vf_audio import providers as providers_module
from vf_audio.models import AudioCandidate


def _write_pcm16_wav(
    path: Path,
    *,
    seconds: float,
    sample_rate: int = 48000,
    channels: int = 2,
) -> Path:
    frames = max(1, int(seconds * sample_rate))
    times = np.arange(frames, dtype=np.float64) / sample_rate
    mono = 0.2 * np.sin(2.0 * np.pi * 440.0 * times)
    samples = np.repeat(
        (mono * 32767.0).astype("<i2").reshape(-1, 1),
        channels,
        axis=1,
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as writer:
        writer.setnchannels(channels)
        writer.setsampwidth(2)
        writer.setframerate(sample_rate)
        writer.writeframes(samples.tobytes())
    return path


def _candidate(
    *,
    candidate_id: str = "hardening-candidate",
    kind: str = "sfx",
    provider: str = "openverse",
    download_url: str = "https://cdn.test/audio.mp3",
    duration_sec: float = 1.0,
) -> AudioCandidate:
    return AudioCandidate(
        candidate_id=candidate_id,
        kind=kind,
        provider=provider,
        title="Hardening candidate",
        license="CC0",
        license_safe=True,
        duration_sec=duration_sec,
        download_url=download_url,
    )


def test_warnings_never_leak_api_keys(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    freesound_key = "SECRET_FREESOUND_KEY_123"
    jamendo_key = "SECRET_JAMENDO_KEY_456"
    coverr_key = "SECRET_COVERR_KEY_789"
    monkeypatch.setenv("FREESOUND_API_KEY", freesound_key)
    monkeypatch.setenv("JAMENDO_CLIENT_ID", jamendo_key)
    monkeypatch.setenv("COVERR_API_KEY", coverr_key)
    monkeypatch.setattr(time, "sleep", lambda _seconds: None)

    def handler(request: httpx.Request) -> httpx.Response:
        _ = request
        return httpx.Response(500, json={"detail": "provider exploded"})

    for provider in ("freesound", "jamendo"):
        candidates, warnings = providers_module.search_audio(
            "ambient",
            tmp_path / f"out_{provider}",
            kind="music",
            limit=1,
            providers=[provider],
            transport=httpx.MockTransport(handler),
            use_cache=False,
            source_mode="online_only",
            min_duration_sec=0,
        )
        assert candidates == []
        joined = " ".join(warnings)
        assert "***" in joined
        assert freesound_key not in joined
        assert jamendo_key not in joined
        assert coverr_key not in joined

    sanitized = providers_module._sanitize_error_text(
        "https://freesound.org/apiv2/search/?TOKEN=abc123&Client_Id=def456"
        "&api_key=k1&apikey=k2&key=k3&access_token=a4"
    )
    assert sanitized == (
        "https://freesound.org/apiv2/search/?TOKEN=***&Client_Id=***"
        "&api_key=***&apikey=***&key=***&access_token=***"
    )
    for secret in (freesound_key, jamendo_key, coverr_key):
        assert secret not in providers_module._sanitize_error_text(
            f"upstream rejected credential {secret}"
        )
        assert "***" in providers_module._sanitize_error_text(
            f"upstream rejected credential {secret}"
        )


def test_download_rejects_oversized_payload_and_cleans_temp(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(providers_module, "MAX_SFX_DOWNLOAD_BYTES", 1024)

    def forbidden_prepare(*_args, **_kwargs):
        raise AssertionError("FFmpeg/prepare must not run for oversized payloads")

    monkeypatch.setattr(
        providers_module,
        "prepare_audio_wav",
        forbidden_prepare,
    )
    candidate = _candidate(candidate_id="oversized", download_url="https://cdn.test/big.mp3")

    def declared_handler(request: httpx.Request) -> httpx.Response:
        _ = request
        return httpx.Response(
            200,
            content=b"A" * 2048,
            headers={"content-type": "audio/mpeg"},
        )

    class _ChunkStream(httpx.SyncByteStream):
        def __iter__(self):
            yield b"A" * 600
            yield b"B" * 600

    def streaming_handler(request: httpx.Request) -> httpx.Response:
        _ = request
        return httpx.Response(
            200,
            headers={"content-type": "audio/mpeg"},
            stream=_ChunkStream(),
        )

    for index, handler in enumerate((declared_handler, streaming_handler)):
        output = tmp_path / f"out_{index}"
        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            with pytest.raises(ValueError, match="download_too_large"):
                providers_module._download_prepared(candidate, output, client)
        assert [path for path in output.rglob("*") if path.is_file()] == []


def test_download_rejects_html_content_type_early(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def forbidden_prepare(*_args, **_kwargs):
        raise AssertionError("FFmpeg/prepare must not run for HTML responses")

    monkeypatch.setattr(
        providers_module,
        "prepare_audio_wav",
        forbidden_prepare,
    )
    candidate = _candidate(candidate_id="html", download_url="https://cdn.test/html.mp3")
    content_types = ("text/html; charset=utf-8", "application/json")
    for index, content_type in enumerate(content_types):
        def handler(request: httpx.Request, value: str = content_type) -> httpx.Response:
            _ = request
            return httpx.Response(
                200,
                content=b"<html>not audio</html>",
                headers={"content-type": value},
            )

        output = tmp_path / f"out_{index}"
        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            with pytest.raises(ValueError, match="invalid_audio_content_type"):
                providers_module._download_prepared(candidate, output, client)
        assert [path for path in output.rglob("*") if path.is_file()] == []


def test_download_rejects_non_http_scheme(tmp_path: Path) -> None:
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        _ = request
        calls["count"] += 1
        return httpx.Response(200, content=b"unexpected")

    bad_urls = (
        "file:///etc/passwd",
        "ftp://cdn.test/audio.mp3",
        "https://cdn.test/audio file.mp3",
        "https://cdn.test/audio\nfile.mp3",
    )
    output = tmp_path / "out"
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        for index, url in enumerate(bad_urls):
            candidate = _candidate(
                candidate_id=f"bad-url-{index}",
                download_url=url,
            )
            with pytest.raises(ValueError, match="invalid_download_url"):
                providers_module._download_prepared(candidate, output, client)
    assert calls["count"] == 0
    assert not output.exists()


def test_batch_concurrent_same_candidate_atomic_pool(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    shared = tmp_path / "shared"
    downloads = shared / "downloads"
    _write_pcm16_wav(
        downloads / "openverse-race-1.wav",
        seconds=0.8,
    )
    output = tmp_path / "out"
    http_calls = {"api": 0, "cdn": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "api.openverse.org" in url:
            http_calls["api"] += 1
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "race-1",
                            "title": "whoosh soft",
                            "duration": 0.8,
                            "license": "cc0",
                            "url": "https://cdn.test/race.mp3",
                            "foreign_landing_url": "https://ov.test/race",
                        }
                    ]
                },
            )
        http_calls["cdn"] += 1
        return httpx.Response(500)

    real_copy = providers_module.shutil.copyfile
    targets: list[Path] = []
    targets_lock = threading.Lock()

    def tracked_copy(src, dst, *args, **kwargs):
        with targets_lock:
            targets.append(Path(dst))
        time.sleep(0.05)
        real_copy(src, dst, *args, **kwargs)
        time.sleep(0.05)

    monkeypatch.setattr(providers_module.shutil, "copyfile", tracked_copy)
    results, warnings = providers_module.search_audio_batch(
        [{"query": "whoosh", "kind": "sfx", "limit": 1} for _ in range(4)],
        output,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
        use_cache=False,
        shared_cache_dir=str(shared),
        source_mode="online_only",
        max_workers=4,
    )
    assert warnings == []
    assert len(results) == 4
    assert http_calls == {"api": 4, "cdn": 0}
    local_names = set()
    for entry in results:
        assert len(entry["items"]) == 1
        local_path = Path(entry["items"][0].local_path)
        assert local_path.is_file()
        assert local_path.stat().st_size > 44
        local_names.add(local_path.name)
    assert local_names == {"openverse-race-1.wav"}
    assert len(targets) == 4
    assert len(set(targets)) == 4
    assert all(target.name.startswith(".openverse-race-1.copy.") for target in targets)
    assert all(target.name != "openverse-race-1.wav" for target in targets)


def test_download_prepared_same_file_never_unlinks_source(
    tmp_path: Path,
) -> None:
    pool = tmp_path / "audio_pool"
    source = _write_pcm16_wav(pool / "same.wav", seconds=0.3)
    original_bytes = source.read_bytes()
    candidate = _candidate(
        candidate_id="same",
        kind="music",
        provider="local",
        download_url="https://cdn.test/same.mp3",
        duration_sec=0.3,
    )

    def handler(request: httpx.Request) -> httpx.Response:
        _ = request
        return httpx.Response(404)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(httpx.HTTPStatusError):
            providers_module._download_prepared(
                candidate,
                tmp_path,
                client,
                downloads_dir=pool,
            )
    assert source.is_file()
    assert source.read_bytes() == original_bytes
    assert [path for path in pool.glob(".same.*")] == []


def test_vault_corrupt_audio_file_is_rejected(tmp_path: Path) -> None:
    corrupt = tmp_path / "corrupt.wav"
    corrupt.write_bytes(b"not a real audio file")
    candidate = providers_module._vault_audio_candidate_from_item(
        {
            "asset_id": 7,
            "file_path": str(corrupt),
            "media_type": "sfx",
            "title": "Corrupt vault file",
            "duration_ms": 1200,
        },
        kind="sfx",
        query="whoosh",
    )
    assert candidate is None


def test_search_limit_and_batch_workers_bounds(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert providers_module.MAX_SEARCH_LIMIT == 100
    assert providers_module.MAX_BATCH_WORKERS == 16
    assert providers_module.MAX_SFX_DOWNLOAD_BYTES == 25 * 1024 * 1024
    assert providers_module.MAX_MUSIC_DOWNLOAD_BYTES == 100 * 1024 * 1024
    assert len(providers_module.RETRY_DELAYS) == 2

    called = {"count": 0}

    def forbidden_handler(request: httpx.Request) -> httpx.Response:
        _ = request
        called["count"] += 1
        return httpx.Response(200)

    with pytest.raises(ValueError, match="invalid_limit"):
        providers_module.search_audio(
            "whoosh",
            tmp_path / "out_negative",
            kind="sfx",
            limit=-1,
            providers=["openverse"],
            transport=httpx.MockTransport(forbidden_handler),
            source_mode="online_only",
        )
    assert called["count"] == 0

    seen_params: dict[str, str | None] = {}

    def capturing_handler(request: httpx.Request) -> httpx.Response:
        seen_params["page_size"] = request.url.params.get("page_size")
        return httpx.Response(200, json={"results": []})

    candidates, warnings = providers_module.search_audio(
        "ambient",
        tmp_path / "out_capped",
        kind="music",
        limit=500,
        providers=["openverse"],
        transport=httpx.MockTransport(capturing_handler),
        use_cache=False,
        source_mode="online_only",
        min_duration_sec=0,
    )
    assert candidates == []
    assert seen_params["page_size"] == "100"
    assert any("audio_search_no_results" in warning for warning in warnings)

    real_executor = concurrent.futures.ThreadPoolExecutor
    created_workers: list[int | None] = []

    class _SpyExecutor(real_executor):
        def __init__(self, max_workers=None, *args, **kwargs):
            created_workers.append(max_workers)
            super().__init__(*args, max_workers=max_workers, **kwargs)

    monkeypatch.setattr(
        concurrent.futures,
        "ThreadPoolExecutor",
        _SpyExecutor,
    )
    batch_results, batch_warnings = providers_module.search_audio_batch(
        [""] * 20,
        tmp_path / "out_batch",
        source_mode="vault_only",
        max_workers=500,
    )
    assert len(batch_results) == 20
    assert batch_warnings == ["missing_audio_query"] * 20
    assert created_workers == [16]
