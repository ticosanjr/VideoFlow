"""Testes da Fase 1 v0.6: io/http utils, migração de schema e filtros SQL."""

from __future__ import annotations

import hashlib
import os
import sqlite3
from pathlib import Path

import httpx
import pytest
from pydantic import ValidationError

from broll_factory import __version__
from broll_factory.db import AssetCreate, AssetRepository
from broll_factory.http_utils import (
    USER_AGENT,
    DownloadTooLargeError,
    RateLimitBreaker,
    build_http_client,
    clean_source_url,
    download_with_limit,
    request_with_retry,
)
from broll_factory.io_utils import (
    move_atomic,
    read_text_utf8,
    write_bytes_atomic,
    write_text_atomic,
)

# -- io_utils -------------------------------------------------------------------------


def test_write_bytes_atomic_creates_parent_and_no_tmp(tmp_path: Path) -> None:
    dest = tmp_path / "nested" / "file.bin"
    result = write_bytes_atomic(dest, b"hello")
    assert result == dest
    assert dest.read_bytes() == b"hello"
    write_bytes_atomic(dest, b"world")
    assert dest.read_bytes() == b"world"
    leftovers = [p for p in dest.parent.iterdir() if p.name.endswith(".tmp")]
    assert leftovers == []


def test_read_text_utf8_accepts_bom(tmp_path: Path) -> None:
    path = tmp_path / "bom.txt"
    path.write_bytes(b"\xef\xbb\xbf" + "olá".encode())
    assert read_text_utf8(path) == "olá"

    written = tmp_path / "plain.txt"
    write_text_atomic(written, "texto")
    assert read_text_utf8(written) == "texto"


def test_move_atomic_same_volume(tmp_path: Path) -> None:
    src = tmp_path / "src.bin"
    src.write_bytes(b"data")
    dest = tmp_path / "sub" / "dest.bin"
    assert move_atomic(src, dest) == dest
    assert dest.read_bytes() == b"data"
    assert not src.exists()


def test_move_atomic_exdev_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    src = tmp_path / "src.bin"
    src.write_bytes(b"cross-volume")
    dest = tmp_path / "dest.bin"
    real_replace = os.replace
    calls: list[tuple[object, object]] = []

    def flaky_replace(spath: object, dpath: object) -> None:
        calls.append((spath, dpath))
        if len(calls) == 1:
            raise OSError(18, "cross-device link")
        real_replace(spath, dpath)  # type: ignore[arg-type]

    monkeypatch.setattr(os, "replace", flaky_replace)
    assert move_atomic(src, dest) == dest
    assert dest.read_bytes() == b"cross-volume"
    assert not src.exists()
    assert [p for p in tmp_path.iterdir() if p.name.endswith(".tmp")] == []


# -- http_utils -----------------------------------------------------------------------


def test_request_with_retry_429_503_then_200() -> None:
    statuses = [429, 503, 200]
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        return httpx.Response(statuses[len(calls) - 1], json={"ok": True})

    client = build_http_client(transport=httpx.MockTransport(handler))
    response = request_with_retry(
        client, "https://example.com/x", retry_delays=(0.0, 0.0)
    )
    assert response.status_code == 200
    assert len(calls) == 3


def test_request_with_retry_timeout_then_200() -> None:
    state = {"calls": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        state["calls"] += 1
        if state["calls"] == 1:
            raise httpx.ConnectTimeout("slow", request=request)
        return httpx.Response(200, text="ok")

    client = build_http_client(transport=httpx.MockTransport(handler))
    response = request_with_retry(
        client, "https://example.com/x", retry_delays=(0.0,)
    )
    assert response.status_code == 200
    assert state["calls"] == 2


def test_request_with_retry_respects_retry_after_capped(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sleeps: list[float] = []

    def fake_sleep(seconds: float) -> None:
        sleeps.append(float(seconds))

    monkeypatch.setattr("time.sleep", fake_sleep)
    state = {"calls": 0}

    def handler(_request: httpx.Request) -> httpx.Response:
        state["calls"] += 1
        if state["calls"] == 1:
            return httpx.Response(503, headers={"Retry-After": "30"})
        return httpx.Response(200, text="ok")

    client = build_http_client(transport=httpx.MockTransport(handler))
    response = request_with_retry(
        client, "https://example.com/x", retry_delays=(0.4,)
    )
    assert response.status_code == 200
    assert sleeps == [5.0]


def test_rate_limit_breaker_opens_on_third_429() -> None:
    breaker = RateLimitBreaker()
    assert breaker.record_rate_limit("prov") is False
    assert breaker.is_open("prov") is False
    assert breaker.record_rate_limit("prov") is False
    assert breaker.record_rate_limit("prov") is True
    assert breaker.is_open("prov") is True
    assert breaker.record_rate_limit("prov") is False
    assert breaker.is_open("other") is False


def test_download_with_limit_content_length_abort(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "HEAD":
            return httpx.Response(200, headers={"Content-Length": "9999"})
        return httpx.Response(200, content=b"small")

    client = build_http_client(transport=httpx.MockTransport(handler))
    dest = tmp_path / "file.bin"
    with pytest.raises(DownloadTooLargeError):
        download_with_limit(client, "https://example.com/big", dest, max_bytes=10)
    assert not dest.exists()
    assert [p for p in tmp_path.iterdir() if p.name.endswith(".tmp")] == []


def test_download_with_limit_stream_abort_no_partial(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "HEAD":
            return httpx.Response(200, headers={"Content-Length": "5"})
        return httpx.Response(200, content=b"x" * 100)

    client = build_http_client(transport=httpx.MockTransport(handler))
    dest = tmp_path / "file.bin"
    with pytest.raises(DownloadTooLargeError):
        download_with_limit(client, "https://example.com/big", dest, max_bytes=10)
    assert not dest.exists()
    assert [p for p in tmp_path.iterdir() if p.name.endswith(".tmp")] == []


def test_download_with_limit_success(tmp_path: Path) -> None:
    payload = b"payload-bytes"

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "HEAD":
            return httpx.Response(
                200, headers={"Content-Length": str(len(payload))}
            )
        return httpx.Response(200, content=payload)

    client = build_http_client(transport=httpx.MockTransport(handler))
    dest = tmp_path / "file.bin"
    total = download_with_limit(
        client, "https://example.com/ok", dest, max_bytes=100
    )
    assert total == len(payload)
    assert dest.read_bytes() == payload


def test_download_with_limit_retries_on_503(tmp_path: Path) -> None:
    payload = b"payload-after-retry"
    state = {"gets": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "HEAD":
            return httpx.Response(
                200, headers={"Content-Length": str(len(payload))}
            )
        state["gets"] += 1
        if state["gets"] == 1:
            return httpx.Response(503, text="busy")
        return httpx.Response(200, content=payload)

    client = build_http_client(transport=httpx.MockTransport(handler))
    dest = tmp_path / "file.bin"
    total = download_with_limit(
        client,
        "https://example.com/flaky",
        dest,
        max_bytes=100,
        retry_delays=(0.0, 0.0),
    )
    assert total == len(payload)
    assert dest.read_bytes() == payload
    assert state["gets"] == 2
    assert [p for p in tmp_path.iterdir() if p.name.endswith(".tmp")] == []


def test_download_with_limit_no_retry_when_too_large(tmp_path: Path) -> None:
    state = {"gets": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "HEAD":
            return httpx.Response(200, headers={"Content-Length": "5"})
        state["gets"] += 1
        return httpx.Response(200, content=b"x" * 100)

    client = build_http_client(transport=httpx.MockTransport(handler))
    dest = tmp_path / "file.bin"
    with pytest.raises(DownloadTooLargeError):
        download_with_limit(
            client,
            "https://example.com/big",
            dest,
            max_bytes=10,
            retry_delays=(0.0, 0.0),
        )
    assert state["gets"] == 1
    assert not dest.exists()


def test_clean_source_url_cases() -> None:
    assert clean_source_url("https://example.com/a") == "https://example.com/a"
    assert clean_source_url("http://example.com/a") == "http://example.com/a"
    assert (
        clean_source_url(
            "[https://example.com/a...b](https://example.com/a...b)"
        )
        == ""
    )
    assert clean_source_url("file:///c:/x") == ""
    assert clean_source_url("https://example.com/a b") == ""
    assert clean_source_url("") == ""
    assert clean_source_url(None) == ""
    assert clean_source_url(123) == ""
    assert USER_AGENT.startswith(f"BrollFactory/{__version__}")


# -- db v0.6 ----------------------------------------------------------------------------


def _make_asset(
    repo: AssetRepository,
    tmp_path: Path,
    name: str,
    *,
    width: int,
    height: int,
    duration: float,
    **extra: object,
) -> int:
    payload = AssetCreate(
        file_path=tmp_path / f"{name}.mp4",
        sha256=hashlib.sha256(name.encode("utf-8")).hexdigest(),
        source_type="footage",
        duration_sec=duration,
        width=width,
        height=height,
        title=name,
        **extra,  # type: ignore[arg-type]
    )
    return repo.create_asset(payload).id


LEGACY_SCHEMA = """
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
    status TEXT NOT NULL DEFAULT 'inbox',
    title TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    last_used_at TEXT,
    use_count INTEGER NOT NULL DEFAULT 0,
    media_type TEXT NOT NULL DEFAULT 'video',
    description TEXT NOT NULL DEFAULT '',
    lufs REAL,
    peak_db REAL,
    dhash TEXT,
    bpm REAL,
    musical_key TEXT NOT NULL DEFAULT ''
);
"""


def test_migration_from_legacy_schema(tmp_path: Path) -> None:
    db_path = tmp_path / "legacy.db"
    conn = sqlite3.connect(str(db_path))
    conn.execute(LEGACY_SCHEMA)
    conn.execute(
        "INSERT INTO assets (file_path, sha256, source_type, duration_sec, "
        "width, height, title, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            str(tmp_path / "old.mp4"),
            "a" * 64,
            "footage",
            5.0,
            1920,
            1080,
            "legacy",
            "2024-01-01T00:00:00+00:00",
        ),
    )
    conn.commit()
    conn.close()

    repo = AssetRepository(db_path)
    record = repo.get_asset(1)
    assert record is not None
    assert record.peak_offset_sec is None
    assert record.creator == ""
    assert record.license == "local_curated"
    assert record.license_version == ""
    assert record.attribution_required is False

    updated = repo.update_metadata(
        1,
        peak_offset_sec=0.25,
        creator="@ana",
        license="cc-by",
        license_version="4.0",
        attribution_required=True,
    )
    assert updated.peak_offset_sec == 0.25
    assert updated.creator == "@ana"
    assert updated.license == "cc-by"
    assert updated.license_version == "4.0"
    assert updated.attribution_required is True


def test_create_asset_persists_new_fields(tmp_path: Path) -> None:
    repo = AssetRepository(tmp_path / "db.sqlite")
    asset_id = _make_asset(
        repo,
        tmp_path,
        "landscape",
        width=1920,
        height=1080,
        duration=10.0,
        peak_offset_sec=0.05,
        creator="@bob",
        license="cc0",
        attribution_required=False,
    )
    record = repo.get_asset(asset_id)
    assert record is not None
    assert record.peak_offset_sec == 0.05
    assert record.creator == "@bob"
    assert record.license == "cc0"


def test_peak_offset_validation(tmp_path: Path) -> None:
    with pytest.raises(ValidationError):
        AssetCreate(
            file_path=tmp_path / "x.mp4",
            sha256="b" * 64,
            source_type="footage",
            peak_offset_sec=-0.1,
        )
    repo = AssetRepository(tmp_path / "db.sqlite")
    asset_id = _make_asset(
        repo, tmp_path, "one", width=100, height=100, duration=1.0
    )
    with pytest.raises(ValueError):
        repo.update_metadata(asset_id, peak_offset_sec=-1.0)


def test_list_filters_orientation_duration_exclude(tmp_path: Path) -> None:
    repo = AssetRepository(tmp_path / "db.sqlite")
    landscape = _make_asset(
        repo, tmp_path, "land", width=1920, height=1080, duration=10.0
    )
    portrait = _make_asset(
        repo, tmp_path, "port", width=720, height=1280, duration=4.0
    )
    square = _make_asset(repo, tmp_path, "sq", width=100, height=100, duration=2.0)

    land_ids = [r.id for r in repo.list_assets(orientation="landscape")]
    assert set(land_ids) == {landscape, square}
    port_ids = [r.id for r in repo.list_assets(orientation="portrait")]
    assert port_ids == [portrait]

    long_ids = [r.id for r in repo.list_assets(min_duration_sec=5.0)]
    assert long_ids == [landscape]
    short_ids = [r.id for r in repo.list_assets(max_duration_sec=5.0)]
    assert set(short_ids) == {portrait, square}
    mid_ids = [r.id for r in repo.list_assets(min_duration_sec=3.0, max_duration_sec=5.0)]
    assert mid_ids == [portrait]

    excluded = [r.id for r in repo.list_assets(exclude_ids=[landscape])]
    assert landscape not in excluded
    assert set(excluded) == {portrait, square}
    all_ids = [r.id for r in repo.list_assets(exclude_ids=[])]
    assert set(all_ids) == {landscape, portrait, square}

    assert repo.count_assets(orientation="portrait") == 1
    assert repo.count_assets(exclude_ids=[landscape, portrait]) == 1
    assert repo.count_assets(min_duration_sec=3.0, max_duration_sec=5.0) == 1

    with pytest.raises(ValueError):
        repo.list_assets(min_duration_sec=10.0, max_duration_sec=5.0)
    with pytest.raises(ValueError):
        repo.count_assets(min_duration_sec=10.0, max_duration_sec=5.0)
