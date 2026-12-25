from __future__ import annotations

import json
import threading
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path

import httpx
import numpy as np
import pytest
from PIL import Image
from vf_core.ffmpeg import MediaProbe

from vf_broll import providers as providers_module
from vf_broll import source_slicer
from vf_broll.models import BrollCandidate
from vf_broll.providers import search_broll, search_broll_batch


def _png_bytes(width: int, height: int, color: tuple[int, int, int] = (200, 30, 40)) -> bytes:
    buffer = BytesIO()
    Image.new("RGB", (width, height), color).save(buffer, format="PNG")
    return buffer.getvalue()


def _write_png(path: Path, width: int = 1280, height: int = 720) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(_png_bytes(width, height))
    return path


def test_warnings_never_leak_api_keys(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    secrets = {
        "PIXABAY_API_KEY": "SECRET_PIXABAY_123",
        "PEXELS_API_KEY": "SECRET_PEXELS_456",
        "UNSPLASH_ACCESS_KEY": "SECRET_UNSPLASH_789",
        "COVERR_API_KEY": "SECRET_COVERR_000",
    }
    for name, secret in secrets.items():
        monkeypatch.setenv(name, secret)
    monkeypatch.setattr(providers_module.time, "sleep", lambda _seconds: None)

    sanitized = providers_module._sanitize_error_text(
        "https://pixabay.com/api/?key=abc&API_KEY=def&apikey=ghi"
        "&token=jkl&client_id=mno&access_token=pqr"
    )
    assert sanitized == (
        "https://pixabay.com/api/?key=***&API_KEY=***&apikey=***"
        "&token=***&client_id=***&access_token=***"
    )
    for secret in secrets.values():
        assert secret not in providers_module._sanitize_error_text(
            f"upstream rejected credential {secret}"
        )

    def handler(request: httpx.Request) -> httpx.Response:
        _ = request
        return httpx.Response(500, json={"error": "boom"})

    candidates, warnings = search_broll(
        "city street",
        tmp_path / "out",
        kind="image",
        limit=1,
        providers=["pixabay"],
        transport=httpx.MockTransport(handler),
        use_cache=False,
        source_mode="online_only",
    )
    assert candidates == []
    joined = " ".join(warnings)
    assert "pixabay" in joined
    assert "***" in joined
    for secret in secrets.values():
        assert secret not in joined


class _ChunkStream(httpx.SyncByteStream):
    def __init__(self, first: bytes, second: bytes) -> None:
        self._first = first
        self._second = second

    def __iter__(self):
        yield self._first
        yield self._second


def test_download_streaming_enforces_byte_cap_and_cleans_temp(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(providers_module, "MAX_DOWNLOAD_BYTES", 1024)
    monkeypatch.setattr(providers_module, "MAX_IMAGE_DOWNLOAD_BYTES", 512)

    def video_handler(request: httpx.Request) -> httpx.Response:
        if request.method == "HEAD":
            return httpx.Response(200, headers={"content-type": "video/mp4"})
        return httpx.Response(
            200,
            headers={"content-type": "video/mp4"},
            stream=_ChunkStream(b"a" * 600, b"b" * 600),
        )

    video_dest = tmp_path / "video.tmp"
    with httpx.Client(transport=httpx.MockTransport(video_handler)) as client:
        with pytest.raises(ValueError, match="broll_video_too_large"):
            providers_module._download_with_limit(
                client,
                "https://cdn.test/huge.mp4",
                video_dest,
                is_video=True,
            )
    assert not video_dest.exists()

    def image_handler(request: httpx.Request) -> httpx.Response:
        _ = request
        return httpx.Response(
            200,
            headers={"content-type": "image/png"},
            stream=_ChunkStream(b"a" * 300, b"b" * 300),
        )

    image_dest = tmp_path / "image.tmp"
    with httpx.Client(transport=httpx.MockTransport(image_handler)) as client:
        with pytest.raises(ValueError, match="broll_image_too_large"):
            providers_module._download_with_limit(
                client,
                "https://cdn.test/huge.png",
                image_dest,
                is_video=False,
            )
    assert not image_dest.exists()


def test_download_rejects_html_content_type_early(
    tmp_path: Path,
) -> None:
    calls = {"get": 0}

    def video_handler(request: httpx.Request) -> httpx.Response:
        if request.method == "HEAD":
            return httpx.Response(
                200,
                headers={"content-type": "text/html; charset=utf-8"},
            )
        calls["get"] += 1
        return httpx.Response(200, content=b"<html>not video</html>")

    video_dest = tmp_path / "video.tmp"
    with httpx.Client(transport=httpx.MockTransport(video_handler)) as client:
        with pytest.raises(ValueError, match="invalid_media_content_type"):
            providers_module._download_with_limit(
                client,
                "https://cdn.test/page.mp4",
                video_dest,
                is_video=True,
            )
    assert calls["get"] == 0
    assert not video_dest.exists()

    def image_handler(request: httpx.Request) -> httpx.Response:
        _ = request
        return httpx.Response(
            200,
            content=b'{"error":"not image"}',
            headers={"content-type": "application/json; charset=utf-8"},
        )

    image_dest = tmp_path / "image.tmp"
    with httpx.Client(transport=httpx.MockTransport(image_handler)) as client:
        with pytest.raises(ValueError, match="invalid_media_content_type"):
            providers_module._download_with_limit(
                client,
                "https://cdn.test/page.png",
                image_dest,
                is_video=False,
            )
    assert not image_dest.exists()


def test_download_rejects_non_http_url(tmp_path: Path) -> None:
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        _ = request
        calls["count"] += 1
        return httpx.Response(200, content=b"unexpected")

    bad_urls = (
        "file:///etc/passwd",
        "ftp://cdn.test/video.mp4",
        "https://cdn.test/video file.mp4",
        "https://cdn.test/video\nfile.mp4",
    )
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        for index, url in enumerate(bad_urls):
            dest = tmp_path / f"bad_{index}.tmp"
            with pytest.raises(ValueError, match="invalid_download_url"):
                providers_module._download_with_limit(
                    client,
                    url,
                    dest,
                    is_video=index % 2 == 0,
                )
            assert not dest.exists()
    assert calls["count"] == 0


def test_batch_concurrent_catalog_and_cache_atomic(
    tmp_path: Path,
) -> None:
    output = tmp_path / "out"
    shared = tmp_path / "shared"
    downloads = shared / "downloads"
    downloads.mkdir(parents=True)
    image_bytes = _png_bytes(1280, 720)
    for candidate_id in ("openverse-alpha", "openverse-beta"):
        (downloads / f"{candidate_id}.png").write_bytes(image_bytes)

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "api.openverse.org" in url:
            query = request.url.params.get("q", "")
            key = "alpha" if "alpha" in query.casefold() else "beta"
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": key,
                            "title": f"{query} urban scene",
                            "license": "cc0",
                            "url": f"https://cdn.test/{key}.png",
                            "foreign_landing_url": f"https://ov.test/{key}",
                            "width": 1280,
                            "height": 720,
                        }
                    ]
                },
            )
        raise AssertionError("unexpected CDN request when cache is seeded")

    results, _warnings = search_broll_batch(
        ["alpha scene", "beta scene"],
        output,
        kind="image",
        orientation="landscape",
        limit=1,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
        use_cache=False,
        shared_cache_dir=str(shared),
        source_mode="online_only",
        max_workers=2,
    )
    assert len(results) == 2
    returned_ids = set()
    for entry in results:
        assert len(entry["items"]) == 1
        candidate = entry["items"][0]
        returned_ids.add(candidate.candidate_id)
        assert Path(candidate.local_path).is_file()
    assert returned_ids == {"openverse-alpha", "openverse-beta"}
    catalog = json.loads(
        (output / "broll_catalog.json").read_text(encoding="utf-8")
    )
    assert returned_ids <= set(catalog)

    concurrent_output = tmp_path / "concurrent-catalog"
    candidates = [
        BrollCandidate(
            candidate_id=f"thread-{index}",
            kind="image",
            provider="local",
            local_path=str(output / "broll_pool" / "seed.png"),
            title=f"Thread {index}",
            width=1280,
            height=720,
        )
        for index in range(8)
    ]
    with ThreadPoolExecutor(max_workers=8) as executor:
        list(
            executor.map(
                lambda candidate: providers_module._persist_catalog(
                    concurrent_output,
                    [candidate],
                ),
                candidates,
            )
        )
    merged = json.loads(
        (concurrent_output / "broll_catalog.json").read_text(encoding="utf-8")
    )
    assert {candidate.candidate_id for candidate in candidates} <= set(merged)


def test_search_rejects_negative_limit(tmp_path: Path) -> None:
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        _ = request
        calls["count"] += 1
        return httpx.Response(200, json={"results": []})

    with pytest.raises(ValueError, match="invalid_limit"):
        search_broll(
            "city",
            tmp_path / "out",
            kind="image",
            limit=-1,
            providers=["openverse"],
            transport=httpx.MockTransport(handler),
            source_mode="online_only",
        )
    with pytest.raises(ValueError, match="invalid_limit"):
        search_broll_batch(
            ["city"],
            tmp_path / "out-batch",
            kind="image",
            limit=-1,
            providers=["openverse"],
            transport=httpx.MockTransport(handler),
            source_mode="online_only",
        )
    assert calls["count"] == 0


def test_limits_and_batch_workers_are_clamped(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert providers_module.MAX_SEARCH_LIMIT == 100
    assert providers_module.MAX_BATCH_WORKERS == 16
    assert providers_module._search_page_size(500) <= 100
    created_workers: list[int | None] = []
    real_executor = providers_module.ThreadPoolExecutor

    class _SpyExecutor(real_executor):
        def __init__(self, max_workers=None, *args, **kwargs):
            created_workers.append(max_workers)
            super().__init__(*args, max_workers=max_workers, **kwargs)

    monkeypatch.setattr(providers_module, "ThreadPoolExecutor", _SpyExecutor)
    queries = [f"tema{index} cidade" for index in range(20)]
    results, _warnings = search_broll_batch(
        queries,
        tmp_path / "out",
        kind="image",
        limit=1,
        providers=["local"],
        source_mode="online_only",
        use_cache=False,
        max_workers=500,
    )
    assert len(results) == 20
    assert created_workers == [16]


def test_vault_corrupt_file_is_rejected(tmp_path: Path) -> None:
    corrupt_image = tmp_path / "corrupt.png"
    corrupt_image.write_bytes(b"not an image")
    assert (
        providers_module._vault_candidate_from_item(
            {
                "asset_id": 1,
                "file_path": str(corrupt_image),
                "media_type": "image",
                "title": "Corrupt",
            },
            query="city",
            kind_filter="image",
        )
        is None
    )
    corrupt_video = tmp_path / "corrupt.mp4"
    corrupt_video.write_bytes(b"not a video")
    assert (
        providers_module._vault_candidate_from_item(
            {
                "asset_id": 2,
                "file_path": str(corrupt_video),
                "media_type": "video",
                "title": "Corrupt video",
            },
            query="city",
            kind_filter="video",
        )
        is None
    )


def test_slice_broll_source_rejects_invalid_and_nonfinite_params(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = {"probe": 0, "ffmpeg": 0}

    def forbidden_probe(path: Path) -> MediaProbe:
        calls["probe"] += 1
        raise AssertionError(f"probe_media must not run: {path}")

    def forbidden_ffmpeg(*_args, **_kwargs):
        calls["ffmpeg"] += 1
        raise AssertionError("ffmpeg must not run")

    monkeypatch.setattr(source_slicer, "probe_media", forbidden_probe)
    monkeypatch.setattr(source_slicer, "run_ffmpeg_safe", forbidden_ffmpeg)
    source = tmp_path / "source.mp4"
    source.write_bytes(b"dummy")
    output = tmp_path / "slices"
    invalid_kwargs = (
        {"min_sec": float("nan")},
        {"max_sec": float("inf")},
        {"min_sharpness": float("nan")},
        {"min_luminance": float("nan")},
        {"max_luminance": float("inf")},
        {"min_luminance": 200.0, "max_luminance": 50.0},
        {"min_luminance": -1.0},
        {"max_luminance": 256.0},
        {"max_clips": -1},
    )
    for override in invalid_kwargs:
        with pytest.raises(ValueError, match="invalid_slice_params"):
            source_slicer.slice_broll_source(
                source,
                output,
                **override,
            )
    assert calls == {"probe": 0, "ffmpeg": 0}


def test_slice_manifest_concurrent_writes_preserve_all_entries(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source_a = tmp_path / "source_a.mp4"
    source_b = tmp_path / "source_b.mp4"
    source_a.write_bytes(b"source-a")
    source_b.write_bytes(b"source-b")
    output = tmp_path / "slices-output"
    barrier = threading.Barrier(2)

    def fake_probe(path: Path) -> MediaProbe:
        return MediaProbe(
            path=str(Path(path).resolve()),
            duration_sec=4.0,
            has_video=True,
            has_audio=False,
            width=1280,
            height=720,
        )

    def fake_extract_grays(
        _source: Path,
        timestamps,
        _temp_dir: Path,
    ) -> list[np.ndarray | None]:
        base = np.arange(100 * 100, dtype=np.float32).reshape(100, 100)
        return [base.copy() for _ in timestamps]

    def fake_encode(_source: Path, accepted) -> None:
        for item in accepted:
            item.destination.parent.mkdir(parents=True, exist_ok=True)
            item.destination.write_bytes(b"encoded")
        barrier.wait(timeout=10.0)

    monkeypatch.setattr(source_slicer, "probe_media", fake_probe)
    monkeypatch.setattr(
        source_slicer,
        "_extract_center_grays",
        fake_extract_grays,
    )
    monkeypatch.setattr(source_slicer, "_frame_is_usable", lambda *_a, **_k: True)
    monkeypatch.setattr(source_slicer, "_encode_accepted_slices", fake_encode)

    def run(source: Path) -> list[BrollCandidate]:
        return source_slicer.slice_broll_source(
            source,
            output,
            min_sec=3.0,
            max_sec=6.0,
            max_clips=2,
        )

    with ThreadPoolExecutor(max_workers=2) as executor:
        future_a = executor.submit(run, source_a)
        future_b = executor.submit(run, source_b)
        result_a = future_a.result(timeout=30.0)
        result_b = future_b.result(timeout=30.0)
    assert len(result_a) == 1
    assert len(result_b) == 1
    manifest = json.loads(
        (output / source_slicer._MANIFEST_NAME).read_text(encoding="utf-8")
    )
    entries = manifest["entries"]
    assert len(entries) == 2
    assert all(isinstance(value, list) and len(value) == 1 for value in entries.values())
