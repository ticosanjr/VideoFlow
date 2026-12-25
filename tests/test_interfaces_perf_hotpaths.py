"""Fase 5: otimização orientada a evidência dos hot paths."""

from __future__ import annotations

import hashlib
import http.server
import importlib.util
import io
import threading
import tracemalloc
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest
from vf_vault.extractors.web_utils import detect_block_reason

from vf_core.mcp_protocol import McpClientSession, McpSessionManager

ROOT = Path(__file__).resolve().parents[1]


def _load_module(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


fetch_assets = _load_module(
    "vf_fetch_assets_phase5",
    ROOT / "tools" / "fetch_assets.py",
)


@pytest.fixture(autouse=True)
def _isolate_fetch_assets_env(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setenv("U2NET_HOME", str(tmp_path / "u2net"))
    monkeypatch.setenv(
        "VF_STUDIO_APPROVED_DIR", str(tmp_path / "approved_env")
    )
    monkeypatch.delenv("VF_U2NET_SHA256", raising=False)


# -- detect_block_reason -----------------------------------------------------------------------


def test_detect_block_reason_boundary_4000_matches_reference() -> None:
    marker = "access denied"
    body_3999 = marker + "x" * (3999 - len(marker))
    body_4000 = marker + "x" * (4000 - len(marker))
    assert len(body_3999) == 3999
    assert len(body_4000) == 4000
    assert (
        detect_block_reason(200, "Artigo", body_3999)
        == "cloudflare_or_bot_challenge"
    )
    assert detect_block_reason(200, "Artigo", body_4000) is None

    assert detect_block_reason(403, "Bloqueado", "x" * 2499) == (
        "http_403_blocked"
    )
    assert detect_block_reason(403, "Bloqueado", "x" * 2500) is None
    assert (
        detect_block_reason(503, "Indisponível", "x" * 2499)
        == "http_503_blocked"
    )

    long_body = (
        "Esta materia cita Cloudflare e access denied em prosa. " * 120
    )
    assert len(long_body) >= 4000
    assert detect_block_reason(200, "Artigo Técnico", long_body) is None
    assert (
        detect_block_reason(200, "Just a moment...", long_body)
        == "cloudflare_or_bot_challenge"
    )
    assert (
        detect_block_reason(200, "Artigo Técnico", "palavra " * 40000)
        is None
    )


# -- tools/fetch_assets.py: streaming + SHA-256 ------------------------------------------------


def test_sha256_file_streams_without_read_bytes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    data = (bytes(range(256)) * 1000)[:200_000]
    path = tmp_path / "blob.bin"
    path.write_bytes(data)

    def _forbidden_read_bytes(_self: Path) -> bytes:
        raise AssertionError("read_bytes nao deve ser usado no hash")

    monkeypatch.setattr(Path, "read_bytes", _forbidden_read_bytes)
    assert fetch_assets._sha256_file(path) == hashlib.sha256(data).hexdigest()


def test_default_http_get_streams_in_fixed_chunks(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert fetch_assets._STREAM_CHUNK_BYTES == 65_536
    payload = bytes(range(256)) * 1000
    read_sizes: list[int] = []

    class FakeResponse:
        headers = {"Content-Length": str(len(payload))}

        def __init__(self) -> None:
            self._offset = 0

        def geturl(self) -> str:
            return "https://example.com/matte.onnx"

        def read(self, size: int = -1) -> bytes:
            read_sizes.append(size)
            if self._offset >= len(payload):
                return b""
            end = (
                len(payload)
                if size < 0
                else min(len(payload), self._offset + size)
            )
            chunk = payload[self._offset : end]
            self._offset += len(chunk)
            return chunk

        def __enter__(self) -> FakeResponse:
            return self

        def __exit__(self, *_args: object) -> bool:
            return False

    monkeypatch.setattr(
        fetch_assets.urllib.request,
        "urlopen",
        lambda *_args, **_kwargs: FakeResponse(),
    )
    dest = tmp_path / "matte.bin"
    fetch_assets._default_http_get(
        "https://example.com/matte.onnx",
        dest,
    )
    assert dest.read_bytes() == payload
    assert read_sizes == [fetch_assets._STREAM_CHUNK_BYTES] * 5


def test_fetch_matte_streaming_success_with_local_server(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    payload = (bytes(range(251)) * 3985)[:1_000_001]
    assert len(payload) == 1_000_001

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(200)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *_args: object) -> None:
            return

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{server.server_address[1]}/matte.onnx"
    dest = tmp_path / "u2net" / fetch_assets.MATTE_FILENAME
    monkeypatch.setenv(
        "VF_U2NET_SHA256",
        hashlib.sha256(payload).hexdigest(),
    )
    try:
        result = fetch_assets.fetch_matte(force=True, url=url)
    finally:
        server.shutdown()
        server.server_close()
    assert result == {
        "ok": True,
        "status": "downloaded",
        "path": str(dest),
        "size_bytes": 1_000_001,
    }
    assert dest.read_bytes() == payload
    assert [
        path
        for path in dest.parent.iterdir()
        if path.name.endswith(".tmp")
    ] == []


def test_fetch_matte_streaming_verifies_sha256_with_low_memory(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    size = 16 * 1024 * 1024
    payload = bytes(range(256)) * (size // 256)
    assert len(payload) == size

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(200)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *_args: object) -> None:
            return

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{server.server_address[1]}/matte.onnx"
    dest = tmp_path / "u2net" / fetch_assets.MATTE_FILENAME
    monkeypatch.setenv("VF_U2NET_SHA256", "0" * 64)
    try:
        tracemalloc.start()
        try:
            result = fetch_assets.fetch_matte(force=True, url=url)
            _current, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
    finally:
        server.shutdown()
        server.server_close()
    assert result == {
        "ok": False,
        "status": "download_invalid",
        "error_code": "matte_sha256_mismatch",
        "path": str(dest),
        "size_bytes": size,
    }
    assert peak < 2 * 1024 * 1024, peak
    assert not dest.exists()
    assert [
        path
        for path in dest.parent.iterdir()
        if path.name.endswith(".tmp")
    ] == []


# -- McpClientSession stderr bytearray ---------------------------------------------------------


def test_mcp_stderr_bytearray_preserves_exact_tail_and_utf8() -> None:
    payload = ("áéíóúçã" * 2000).encode("utf-8")
    assert len(payload) > 4096
    session = McpClientSession(
        "stderr-utf8",
        ["python", "-c", "pass"],
    )
    session.process = SimpleNamespace(stderr=io.BytesIO(payload))
    session._reader_stderr()
    expected = payload[-2048:]
    assert isinstance(session._stderr_buf, bytearray)
    assert len(session._stderr_buf) == 2048
    assert session.stderr_tail == expected
    assert bytes(session.stderr_tail) == expected
    assert session.stderr_text() == expected.decode(
        "utf-8", errors="replace"
    )


def test_mcp_stderr_small_chunks_trim_exact_tail() -> None:
    chunks = [b"a" * 1500, b"b" * 1500]

    class SmallChunkStream:
        def __init__(self) -> None:
            self._chunks = iter(chunks)

        def read(self, _size: int) -> bytes:
            return next(self._chunks, b"")

    session = McpClientSession(
        "stderr-small",
        ["python", "-c", "pass"],
    )
    session.process = SimpleNamespace(stderr=SmallChunkStream())
    session._reader_stderr()
    expected = (chunks[0] + chunks[1])[-2048:]
    assert session.stderr_tail == expected
    assert session.stderr_text() == expected.decode(
        "utf-8", errors="replace"
    )


# -- McpSessionManager.latency_report ----------------------------------------------------------


def test_mcp_latency_report_single_scan_matches_reference() -> None:
    class OnePassRecords:
        def __init__(self, records: list[dict[str, Any]]) -> None:
            self._records = records
            self.scans = 0

        def __iter__(self) -> Any:
            self.scans += 1
            if self.scans > 1:
                raise AssertionError(
                    "latency_records foi varrido mais de uma vez"
                )
            return iter(self._records)

    class FakeSession:
        def __init__(self, records: list[dict[str, Any]]) -> None:
            self._latency_records = OnePassRecords(records)
            self.latency_stats_called = False

        def latency_stats(self) -> dict[str, Any]:
            self.latency_stats_called = True
            raise AssertionError("latency_stats nao deve ser chamado")

    records = [
        {
            "server": "a",
            "tool": "cut_run",
            "ok": True,
            "elapsed_sec": 0.1,
        },
        {
            "server": "a",
            "tool": "__tools_list__",
            "ok": True,
            "elapsed_sec": 0.5,
        },
        {
            "server": "a",
            "tool": "cut_plan",
            "ok": True,
            "elapsed_sec": 0.2,
        },
    ]
    session = FakeSession(records)
    manager = McpSessionManager(specs={})
    manager._sessions["a"] = session
    report = manager.latency_report()
    expected_stats = {
        "count": 2,
        "avg_ms": 150.0,
        "p95_ms": 200.0,
        "max_ms": 200.0,
    }
    assert report == {
        "servers": {"a": expected_stats},
        "overall": expected_stats,
    }
    assert session._latency_records.scans == 1
    assert session.latency_stats_called is False
