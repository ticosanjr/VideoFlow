from __future__ import annotations

import json
import shutil
import time
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from PIL import Image

from vf_broll import providers


class _FakeVaultAdapter:
    """Deterministic in-memory Vault adapter for batch tests."""

    def __init__(self, records: list[dict[str, object]]) -> None:
        self.records = records

    def query(
        self,
        media_type: str,
        query: str = "",
        **kwargs: object,
    ) -> dict[str, object]:
        requested_kind = str(media_type)
        if requested_kind not in {"video", "image"}:
            return {"ok": True, "results": []}
        raw_excluded = kwargs.get("exclude_ids") or []
        excluded = {
            int(item)
            for item in raw_excluded
            if isinstance(item, int) and not isinstance(item, bool)
        }
        requested_ids = kwargs.get("asset_ids")
        if isinstance(requested_ids, (list, tuple)):
            allowed_ids = {
                int(item)
                for item in requested_ids
                if isinstance(item, int) and not isinstance(item, bool)
            }
        else:
            allowed_ids = set()
        limit = int(kwargs.get("limit") or 10)
        results: list[dict[str, object]] = []
        for record in self.records:
            if str(record.get("media_type")) != requested_kind:
                continue
            asset_id = int(record.get("asset_id") or 0)
            if asset_id in excluded:
                continue
            if allowed_ids and asset_id not in allowed_ids:
                continue
            results.append(
                {
                    "asset_id": asset_id,
                    "media_type": requested_kind,
                    "title": record.get("title"),
                    "file_path": record.get("file_path"),
                    "score": 1.0,
                    "duration_ms": 5000,
                    "tags": list(record.get("tags") or []),
                }
            )
            if len(results) >= limit:
                break
        return {"ok": True, "results": results}

    def query_batch(self, requests: list[dict[str, object]]) -> list[dict[str, object]]:
        payloads: list[dict[str, object]] = []
        for request in requests:
            payloads.append(
                self.query(
                    str(request.get("media_type") or "image"),
                    str(request.get("query") or ""),
                    **{
                        key: value
                        for key, value in request.items()
                        if key not in {"media_type", "query"}
                    },
                )
            )
        return payloads


def _seed_images(directory: Path, count: int) -> list[Path]:
    directory.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []
    for index in range(count):
        path = directory / f"pool_{index:02d}.png"
        image = Image.new(
            "RGB",
            (1280, 720),
            (
                (index * 37) % 255,
                (index * 53) % 255,
                (index * 71) % 255,
            ),
        )
        image.save(path, format="PNG")
        paths.append(path)
    return paths


def _alternating_queries(
    count: int,
    *,
    limit: int = 1,
) -> list[dict[str, object]]:
    return [
        {
            "query": f"slot topic {index}",
            "kind": "video" if index % 2 == 0 else "image",
            "limit": limit,
        }
        for index in range(count)
    ]


def test_even_slots_fill_from_single_modality_vault_without_external_fallback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    image_dir = tmp_path / "vault_media"
    image_paths = _seed_images(image_dir, 28)
    records = [
        {
            "asset_id": 100 + index,
            "media_type": "image",
            "title": f"Vault Image {index:02d}",
            "file_path": str(path),
            "tags": ["tema:tech", "tipo:image", "orient:landscape"],
        }
        for index, path in enumerate(image_paths)
    ]
    fake_vault = _FakeVaultAdapter(records)
    monkeypatch.setattr(
        providers,
        "_prefetch_broll_vault_adapter",
        lambda *_args, **_kwargs: fake_vault,
    )
    transport_calls: list[str] = []

    def _transport_handler(request: httpx.Request) -> httpx.Response:
        transport_calls.append(str(request.url))
        return httpx.Response(503, request=request)

    transport = httpx.MockTransport(_transport_handler)
    output = tmp_path / "out_even"
    results, warnings = providers.search_broll_batch(
        _alternating_queries(28, limit=1),
        output,
        source_mode="vault_first",
        use_cache=False,
        transport=transport,
        vault_data_dir=tmp_path / "vault_data",
    )
    assert len(results) == 28
    assert all(entry["items"] for entry in results)
    all_ids = [
        candidate.candidate_id
        for entry in results
        for candidate in entry["items"]
    ]
    assert len(all_ids) == 28
    assert len(set(all_ids)) == 28
    all_warnings = [
        str(warning)
        for entry in results
        for warning in entry.get("warnings") or []
    ] + [str(warning) for warning in warnings]
    assert "broll_vault_fallback_to_external" not in all_warnings
    assert "gap_unfilled" not in all_warnings
    assert transport_calls == []


def test_single_video_pool_slices_alternating_slots_uniquely(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pool = tmp_path / "video_pool"
    pool.mkdir()
    source = pool / "source_long.mp4"
    source.write_bytes(b"fake-video")
    monkeypatch.setattr(
        providers,
        "probe_media",
        lambda _path: SimpleNamespace(
            has_video=True,
            duration_sec=60.0,
            width=1280,
            height=720,
            rotation=0,
        ),
    )

    def fake_slice(
        _source: Path,
        _slice_root: Path,
        *,
        min_sec: float = 3.0,
        max_sec: float = 6.0,
        max_clips: int = 12,
        query: str = "",
        **_kwargs: object,
    ) -> list[providers.BrollCandidate]:
        del min_sec, max_sec, query
        return [
            providers.BrollCandidate(
                candidate_id=f"slice-{_source.stem}-{index:03d}",
                kind="video",
                provider="local",
                title=f"Slice {index}",
                license="local",
                source_url=str(_source),
                download_url=str(_source),
                local_path=str(_source),
                width=1280,
                height=720,
                duration_sec=5.0,
                query=f"slice-{index}",
            )
            for index in range(max_clips)
        ]

    monkeypatch.setattr(providers, "slice_broll_source", fake_slice)
    output = tmp_path / "out_slices"
    results, warnings = providers.search_broll_batch(
        _alternating_queries(28, limit=1),
        output,
        source_mode="online_only",
        providers=[],
        local_media_dir=pool,
        use_cache=False,
    )
    assert len(results) == 28
    assert all(entry["items"] for entry in results)
    all_ids = [
        candidate.candidate_id
        for entry in results
        for candidate in entry["items"]
    ]
    assert len(set(all_ids)) == 28
    all_warnings = did_flatten_warnings(results, warnings)
    assert "gap_unfilled" not in all_warnings


def did_flatten_warnings(
    results: list[dict[str, object]],
    warnings: list[str],
) -> list[str]:
    flattened = [str(item) for item in warnings]
    for entry in results:
        raw = entry.get("warnings")
        if isinstance(raw, list):
            flattened.extend(str(item) for item in raw)
    return flattened


@pytest.mark.parametrize("mode", ["empty", "429", "timeout"])
def test_batch_circuit_breaker_stops_retry_storm(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    mode: str,
) -> None:
    monkeypatch.setenv("PEXELS_API_KEY", "test-pexels-key")
    monkeypatch.setenv("PIXABAY_API_KEY", "test-pixabay-key")
    calls: list[str] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        if mode == "timeout":
            raise httpx.ReadTimeout("timeout", request=request)
        if mode == "429":
            return httpx.Response(429, request=request)
        return httpx.Response(
            200,
            json={"videos": [], "photos": [], "hits": []},
            request=request,
        )

    transport = httpx.MockTransport(_handler)
    started = time.perf_counter()
    results, warnings = providers.search_broll_batch(
        _alternating_queries(28, limit=1),
        tmp_path / "out_breaker",
        source_mode="online_only",
        providers=["pexels", "pixabay"],
        use_cache=False,
        transport=transport,
    )
    elapsed = time.perf_counter() - started
    assert elapsed < 15.0
    assert len(results) == 28
    assert all(not entry["items"] for entry in results)
    assert len(calls) <= 8
    all_warnings = did_flatten_warnings(results, warnings)
    assert any("circuit_open" in warning for warning in all_warnings)


def test_shared_cache_reuses_search_and_downloads_across_outputs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PEXELS_API_KEY", "test-pexels-key")
    image_bytes = _png_bytes((120, 200, 240))
    calls: list[str] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        url = str(request.url)
        if "api.pexels.com/v1/search" in url:
            return httpx.Response(
                200,
                json={
                    "photos": [
                        {
                            "id": 1,
                            "src": {"original": "https://img.test/1.png"},
                            "width": 1280,
                            "height": 720,
                            "alt": "Office photo 1",
                            "url": "https://pexels.test/1",
                            "photographer": "Alice",
                        },
                        {
                            "id": 2,
                            "src": {"original": "https://img.test/2.png"},
                            "width": 1280,
                            "height": 720,
                            "alt": "Office photo 2",
                            "url": "https://pexels.test/2",
                            "photographer": "Bob",
                        },
                    ]
                },
                request=request,
            )
        if url.startswith("https://img.test/"):
            return httpx.Response(
                200,
                content=image_bytes,
                headers={"content-type": "image/png"},
                request=request,
            )
        return httpx.Response(404, request=request)

    shared_cache = tmp_path / "shared_cache"
    first_output = tmp_path / "out_first"
    first_results, _first_warnings = providers.search_broll_batch(
        [
            {
                "query": "office desk",
                "kind": "image",
                "limit": 2,
            }
        ],
        first_output,
        source_mode="online_only",
        providers=["pexels"],
        shared_cache_dir=shared_cache,
        use_cache=True,
        transport=httpx.MockTransport(_handler),
    )
    assert first_results[0]["items"]
    assert calls
    cache_path = shared_cache / "search_cache.json"
    assert cache_path.is_file()
    shutil.rmtree(first_output)

    second_calls: list[str] = []

    def _forbidden_handler(request: httpx.Request) -> httpx.Response:
        second_calls.append(str(request.url))
        return httpx.Response(500, request=request)

    second_output = tmp_path / "out_second"
    second_results, second_warnings = providers.search_broll_batch(
        [
            {
                "query": "  OFFICE   desk ",
                "kind": "image",
                "limit": 1,
            }
        ],
        second_output,
        source_mode="online_only",
        providers=["pixabay"],
        shared_cache_dir=shared_cache,
        use_cache=True,
        transport=httpx.MockTransport(_forbidden_handler),
    )
    assert second_calls == []
    assert second_results[0]["items"]
    candidate = second_results[0]["items"][0]
    assert Path(str(candidate.local_path)).is_file()
    assert candidate.candidate_id.startswith("pexels-image-")
    assert did_flatten_warnings(second_results, second_warnings) == []


def test_corrupt_shared_cache_is_rebuilt_atomically(
    tmp_path: Path,
) -> None:
    shared_cache = tmp_path / "shared_cache"
    shared_cache.mkdir(parents=True)
    cache_path = shared_cache / "search_cache.json"
    cache_path.write_text("{not valid json", encoding="utf-8")
    media_dir = tmp_path / "images"
    _seed_images(media_dir, 1)
    results, warnings = providers.search_broll_batch(
        [{"query": "office", "kind": "image", "limit": 1}],
        tmp_path / "out_corrupt",
        source_mode="online_only",
        providers=[],
        local_media_dir=media_dir,
        shared_cache_dir=shared_cache,
        use_cache=True,
    )
    assert results[0]["items"]
    assert "gap_unfilled" not in did_flatten_warnings(results, warnings)
    payload = json.loads(cache_path.read_text(encoding="utf-8"))
    assert isinstance(payload, dict)
    assert isinstance(payload.get("entries"), dict)


def _png_bytes(color: tuple[int, int, int]) -> bytes:
    from io import BytesIO

    buffer = BytesIO()
    Image.new("RGB", (1280, 720), color).save(buffer, format="PNG")
    return buffer.getvalue()
