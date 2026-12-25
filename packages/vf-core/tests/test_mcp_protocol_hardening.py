"""Fase 2: hardening de protocolo MCP stdio e pool de sessões."""

from __future__ import annotations

import collections
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest

from vf_core import mcp_protocol as protocol


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    stat_path = Path(f"/proc/{pid}/stat")
    if stat_path.is_file():
        try:
            state = stat_path.read_text(encoding="utf-8").split()[2]
        except (OSError, IndexError):
            return True
        if state == "Z":
            return False
    return True


_CONCURRENT_SERVER = r"""
import json
import sys
import time

log_path = sys.argv[1]
with open(log_path, "a", encoding="utf-8") as handle:
    handle.write("spawn\n")


def send(payload):
    sys.stdout.write(json.dumps(payload) + "\n")
    sys.stdout.flush()


for raw in sys.stdin:
    line = raw.strip()
    if not line:
        continue
    message = json.loads(line)
    method = message.get("method")
    if method == "initialize":
        time.sleep(0.15)
        send({
            "jsonrpc": "2.0",
            "id": message["id"],
            "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "serverInfo": {"name": "concurrent", "version": "1"},
            },
        })
    elif method == "tools/list":
        send({
            "jsonrpc": "2.0",
            "id": message["id"],
            "result": {
                "tools": [
                    {
                        "name": "ping",
                        "description": "ping",
                        "inputSchema": {"type": "object"},
                    }
                ]
            },
        })
    elif method == "tools/call":
        send({
            "jsonrpc": "2.0",
            "id": message["id"],
            "result": {
                "content": [{"type": "text", "text": "{\"ok\": true}"}],
                "isError": False,
            },
        })
"""

_SLOW_SERVER = r"""
import json
import sys
import time


def send(payload):
    sys.stdout.write(json.dumps(payload) + "\n")
    sys.stdout.flush()


for raw in sys.stdin:
    line = raw.strip()
    if not line:
        continue
    message = json.loads(line)
    method = message.get("method")
    if method == "initialize":
        send({
            "jsonrpc": "2.0",
            "id": message["id"],
            "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "serverInfo": {"name": "slow", "version": "1"},
            },
        })
    elif method == "tools/list":
        send({
            "jsonrpc": "2.0",
            "id": message["id"],
            "result": {"tools": []},
        })
    elif method == "tools/call":
        time.sleep(30)
"""

_OVERSIZED_SERVER = r"""
import json
import sys
import time


def send(payload):
    sys.stdout.write(json.dumps(payload) + "\n")
    sys.stdout.flush()


for raw in sys.stdin:
    line = raw.strip()
    if not line:
        continue
    message = json.loads(line)
    method = message.get("method")
    if method == "initialize":
        send({
            "jsonrpc": "2.0",
            "id": message["id"],
            "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "serverInfo": {"name": "oversized", "version": "1"},
            },
        })
    elif method == "tools/call":
        payload = (
            '{"jsonrpc":"2.0","id":'
            + str(message["id"])
            + ',"result":{"data":"'
            + ("x" * 2048)
            + '"}}'
        )
        sys.stdout.write(payload)
        sys.stdout.flush()
        time.sleep(30)
"""


def test_concurrent_start_spawns_single_server_process(
    tmp_path: Path,
) -> None:
    spawn_log = tmp_path / "spawns.log"
    session = protocol.McpClientSession(
        "concurrent",
        [sys.executable, "-u", "-c", _CONCURRENT_SERVER, str(spawn_log)],
    )
    try:
        with ThreadPoolExecutor(max_workers=4) as pool:
            started = list(
                pool.map(lambda _index: session.start(), range(4))
            )
        assert all(item is session for item in started)
        pids = {item.pid for item in started}
        assert len(pids) == 1
        pid = next(iter(pids))
        assert pid > 0
        assert spawn_log.read_text(encoding="utf-8").splitlines() == [
            "spawn"
        ]
        tools = session.list_tools(timeout_sec=5.0)
        assert [item["name"] for item in tools] == ["ping"]
    finally:
        session.close()
    assert not _pid_alive(pid)


def test_request_timeout_terminates_and_cleans_resources() -> None:
    session = protocol.McpClientSession(
        "slow",
        [sys.executable, "-u", "-c", _SLOW_SERVER],
    )
    session.start()
    pid = session.pid
    process = session.process
    threads = list(session._threads)
    assert process is not None
    try:
        with pytest.raises(protocol.McpTimeoutError) as excinfo:
            session.call_tool("slow_tool", {}, timeout_sec=0.2)
        assert excinfo.value.server == "slow"
        assert excinfo.value.tool == "slow_tool"
        assert session.process is None
        assert not session.is_running
        assert session.last_returncode is not None
        assert process.stdin is not None and process.stdin.closed
        assert process.stdout is not None and process.stdout.closed
        assert process.stderr is not None and process.stderr.closed
        for thread in threads:
            thread.join(timeout=1.0)
            assert not thread.is_alive()
    finally:
        assert session.close() is None
    assert not _pid_alive(pid)


@pytest.mark.parametrize(
    "bad_timeout",
    [
        pytest.param(True, id="true"),
        pytest.param(False, id="false"),
        pytest.param(float("nan"), id="nan"),
        pytest.param(float("inf"), id="inf"),
        pytest.param(float("-inf"), id="negative-inf"),
        pytest.param(0.0, id="zero"),
        pytest.param(-1.0, id="negative"),
    ],
)
def test_mcp_timeouts_reject_nonfinite_and_nonpositive_values(
    bad_timeout: Any,
) -> None:
    with pytest.raises(ValueError) as excinfo:
        protocol.McpClientSession(
            "bad",
            [sys.executable, "-c", "pass"],
            handshake_timeout_sec=bad_timeout,
        )
    assert str(excinfo.value) == "invalid_mcp_timeout:handshake_timeout_sec"

    session = protocol.McpClientSession(
        "bad",
        [sys.executable, "-c", "pass"],
    )
    with pytest.raises(ValueError) as excinfo:
        session.tool_timeout_sec("health", timeout_sec=bad_timeout)
    assert str(excinfo.value) == "invalid_mcp_timeout:timeout_sec"

    with pytest.raises(ValueError) as excinfo:
        session.start(timeout_sec=bad_timeout)
    assert str(excinfo.value) == "invalid_mcp_timeout:timeout_sec"
    assert session.process is None

    with pytest.raises(ValueError) as excinfo:
        session.list_tools(timeout_sec=bad_timeout)
    assert str(excinfo.value) == "invalid_mcp_timeout:timeout_sec"
    assert session.process is None

    with pytest.raises(ValueError) as excinfo:
        session.call_tool("slow_tool", {}, timeout_sec=bad_timeout)
    assert str(excinfo.value) == "invalid_mcp_timeout:timeout_sec"
    assert session.process is None

    with pytest.raises(ValueError) as excinfo:
        session.call_tool_data("slow_tool", {}, timeout_sec=bad_timeout)
    assert str(excinfo.value) == "invalid_mcp_timeout:timeout_sec"
    assert session.process is None

    with pytest.raises(ValueError) as excinfo:
        session._request("tools/list", {}, timeout_sec=bad_timeout)
    assert str(excinfo.value) == "invalid_mcp_timeout:timeout_sec"

    with pytest.raises(ValueError) as excinfo:
        session.close(timeout_sec=bad_timeout)
    assert str(excinfo.value) == "invalid_mcp_timeout:timeout_sec"
    assert session._closed is False


def test_mcp_heavy_timeout_env_rejects_nonfinite_and_nonpositive_values(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = protocol.McpClientSession(
        "env",
        [sys.executable, "-c", "pass"],
    )
    for bad_value in ("nan", "inf", "-inf", "0", "-5", "abc"):
        monkeypatch.setenv("VF_MCP_HEAVY_TIMEOUT_SEC", bad_value)
        assert (
            session.tool_timeout_sec("studio_run")
            == protocol.MCP_HEAVY_TIMEOUT_SEC
        )
    monkeypatch.setenv("VF_MCP_HEAVY_TIMEOUT_SEC", "12.5")
    assert session.tool_timeout_sec("studio_run") == 12.5
    assert session.tool_timeout_sec("health") == protocol.MCP_LIGHT_TIMEOUT_SEC


def test_oversized_jsonrpc_frame_fails_closed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(protocol, "_MAX_JSONRPC_LINE_BYTES", 1024)
    session = protocol.McpClientSession(
        "oversized",
        [sys.executable, "-u", "-c", _OVERSIZED_SERVER],
    )
    session.start()
    pid = session.pid
    process = session.process
    assert process is not None
    try:
        with pytest.raises(protocol.McpProtocolError) as excinfo:
            session.call_tool("big", {}, timeout_sec=5.0)
        assert excinfo.value.code == "mcp_frame_too_large"
        assert session.process is None
        assert not session.is_running
        assert session.last_returncode is not None
        assert process.stdin is not None and process.stdin.closed
        assert process.stdout is not None and process.stdout.closed
        assert process.stderr is not None and process.stderr.closed
    finally:
        assert session.close() is None
    assert not _pid_alive(pid)


def test_session_bounds_latency_and_spurious_buffers() -> None:
    session = protocol.McpClientSession(
        "bounds",
        [sys.executable, "-c", "pass"],
    )
    assert isinstance(session._latency_records, collections.deque)
    assert session._latency_records.maxlen == 2000
    for index in range(2500):
        session._latency_records.append(
            {
                "server": "bounds",
                "tool": f"tool-{index}",
                "ok": True,
                "elapsed_sec": 0.001,
            }
        )
    assert len(session._latency_records) == 2000
    assert session._latency_records[0]["tool"] == "tool-500"
    assert session._latency_records[-1]["tool"] == "tool-2499"
    assert session.latency_stats()["count"] == 2000

    assert isinstance(session.spurious_stdout, collections.deque)
    assert session.spurious_stdout.maxlen == 100
    assert session.spurious_stdout == []
    for index in range(150):
        session.spurious_stdout.append(f"line-{index}")
    assert len(session.spurious_stdout) == 100
    assert session.spurious_stdout[0] == "line-50"
    assert session.spurious_stdout[-1] == "line-149"


def test_close_protocol_fd_is_idempotent_and_clears_state(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str] = []

    class FakeBuffer:
        def close(self) -> None:
            calls.append("close")

    fake_buffer = FakeBuffer()
    monkeypatch.setitem(
        protocol._GUARD_STATE,
        "protocol_buffer",
        fake_buffer,
    )
    protocol._close_protocol_fd()
    assert calls == ["close"]
    assert protocol._GUARD_STATE.get("protocol_buffer") is None
    protocol._close_protocol_fd()
    assert calls == ["close"]


def test_session_manager_closes_stale_session_outside_lock() -> None:
    specs = {
        "slow": protocol.McpServerSpec(
            "slow",
            (sys.executable, "-c", "pass"),
        ),
        "fast": protocol.McpServerSpec(
            "fast",
            (sys.executable, "-c", "pass"),
        ),
    }
    manager = protocol.McpSessionManager(specs=specs)

    class SlowStale:
        process = None
        _closed = True
        is_running = False

        def __init__(self) -> None:
            self.entered = threading.Event()
            self.release = threading.Event()
            self.closed = False

        def close(self) -> None:
            self.entered.set()
            self.release.wait(timeout=5.0)
            self.closed = True

    stale = SlowStale()
    manager._sessions["slow"] = stale
    results: list[Any] = []
    errors: list[BaseException] = []

    def _replace_slow() -> None:
        try:
            results.append(manager.session("slow"))
        except BaseException as exc:
            errors.append(exc)

    worker = threading.Thread(target=_replace_slow)
    worker.start()
    assert stale.entered.wait(timeout=2.0)
    started = time.perf_counter()
    fast_session = manager.session("fast")
    elapsed = time.perf_counter() - started
    assert elapsed < 0.5
    assert fast_session.name == "fast"
    assert not stale.closed
    stale.release.set()
    worker.join(timeout=2.0)
    assert not worker.is_alive()
    assert not errors
    assert stale.closed
    assert len(results) == 1
    assert isinstance(results[0], protocol.McpClientSession)
    assert manager._sessions["slow"] is results[0]
    manager.close()
