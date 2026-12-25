"""Fase 4: conformidade stdio/JSON-RPC, erros estruturados e latência MCP."""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path
from typing import Any

import pytest

from vf_core.mcp_protocol import (
    MCP_CLOSE_TIMEOUT_SEC,
    McpClientSession,
    McpSessionManager,
    McpTimeoutError,
    compute_mcp_latency_stats,
    decode_mcp_tool_result,
    default_mcp_server_specs,
)

ROOT = Path(__file__).resolve().parents[1]
_REQUIRED_ERROR_KEYS = {"code", "message", "details"}
_ALL_SERVERS = (
    "vf-cut",
    "vf-decup",
    "vf-mograph",
    "vf-broll",
    "vf-audio",
    "vf-captions",
    "vf-shorts",
    "vf-planner",
    "vf-orchestrator",
    "vf-vault",
)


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


def _write_work_transcript(work: Path) -> Path:
    work.mkdir(parents=True, exist_ok=True)
    (work / "transcript.json").write_text(
        '{"clips": []}\n',
        encoding="utf-8",
    )
    return work


def _server_case(
    server: str,
    tmp_path: Path,
) -> tuple[str, dict[str, Any], Path | None, dict[str, str] | None]:
    if server in {"vf-cut", "vf-decup"}:
        work = _write_work_transcript(tmp_path / f"{server}_work")
        return (
            "cut_transcript",
            {"work_dir": str(work), "limit": 1},
            None,
            None,
        )
    if server == "vf-mograph":
        return "motion_templates", {}, None, None
    if server == "vf-broll":
        return "broll_health", {}, None, None
    if server == "vf-audio":
        return "audio_health", {}, None, None
    if server == "vf-captions":
        return "captions_presets", {}, None, None
    if server == "vf-shorts":
        return "shorts_health", {}, None, None
    if server == "vf-planner":
        return "planner_health", {}, None, None
    if server == "vf-orchestrator":
        return "studio_health", {"include_workers": False}, None, None
    if server == "vf-vault":
        cwd = tmp_path / "vault_cwd"
        cwd.mkdir(parents=True, exist_ok=True)
        return (
            "list_recipes",
            {},
            cwd,
            {"DATA_DIR": str(tmp_path / "vault_data")},
        )
    raise AssertionError(f"unhandled server {server}")


def test_default_server_specs_cover_all_workspace_servers() -> None:
    specs = default_mcp_server_specs(ROOT)
    assert set(specs) == set(_ALL_SERVERS)
    for name, spec in specs.items():
        assert spec.name == name
        assert spec.command
        assert spec.module


@pytest.mark.parametrize("server", _ALL_SERVERS)
def test_real_mcp_server_stdio_contract_and_latency(
    server: str,
    tmp_path: Path,
) -> None:
    specs = default_mcp_server_specs(ROOT)
    spec = specs[server]
    tool_name, arguments, cwd, env = _server_case(server, tmp_path)
    session = McpClientSession(
        server,
        spec.command,
        cwd=cwd,
        env=env,
        handshake_timeout_sec=10.0,
    )
    started = time.perf_counter()
    session.start()
    handshake_elapsed = time.perf_counter() - started
    assert handshake_elapsed < 10.0
    assert session.server_info.get("name")
    assert session.protocol_version
    pid = session.pid
    assert pid > 0
    try:
        tools = session.list_tools(timeout_sec=10.0)
        assert tools
        assert tool_name in {
            str(item.get("name") or "") for item in tools
        }
        assert session.spurious_stdout == []

        valid = session.call_tool(tool_name, arguments, timeout_sec=30.0)
        assert valid.get("isError") is not True, valid
        decoded = decode_mcp_tool_result(valid)
        assert decoded is not None
        if isinstance(decoded, dict):
            assert decoded.get("ok") is not False

        invalid_arguments = {
            **arguments,
            "__vf_unexpected_parameter__": True,
        }
        invalid = session.call_tool(
            tool_name,
            invalid_arguments,
            timeout_sec=15.0,
        )
        assert invalid.get("isError") is True
        invalid_payload = decode_mcp_tool_result(invalid)
        assert isinstance(invalid_payload, dict)
        assert _REQUIRED_ERROR_KEYS <= set(invalid_payload)
        assert invalid_payload["code"] == "invalid_params"
        assert isinstance(invalid_payload["message"], str)
        assert invalid_payload["message"]
        assert isinstance(invalid_payload["details"], dict)
        assert session.is_running
        assert session.pid == pid

        # Server must stay alive and reusable after a structured error.
        recovered = session.call_tool(tool_name, arguments, timeout_sec=30.0)
        assert recovered.get("isError") is not True

        samples: list[float] = []
        for _ in range(5):
            call_started = time.perf_counter()
            result = session.call_tool(
                tool_name,
                arguments,
                timeout_sec=30.0,
            )
            samples.append(time.perf_counter() - call_started)
            assert result.get("isError") is not True
        stats = compute_mcp_latency_stats(samples)
        assert stats["avg_ms"] < 200.0, (server, stats, samples)
        assert stats["p95_ms"] < 200.0, (server, stats, samples)

        # Multiple calls must reuse the exact same server process.
        assert session.pid == pid
        assert session.is_running
        assert session.spurious_stdout == []
        assert not session.stderr_tail or session.stderr_text() is not None
    finally:
        close_started = time.perf_counter()
        returncode = session.close()
        close_elapsed = time.perf_counter() - close_started

    assert returncode == 0
    assert close_elapsed <= max(MCP_CLOSE_TIMEOUT_SEC, 3.0)
    assert not session.is_running
    assert not _pid_alive(pid)


def test_input_schema_validation_error_is_structured_and_recoverable(
    tmp_path: Path,
) -> None:
    specs = default_mcp_server_specs(ROOT)
    work = _write_work_transcript(tmp_path / "work")
    session = McpClientSession("vf-cut", specs["vf-cut"].command)
    session.start()
    pid = session.pid
    try:
        session.list_tools()
        for bad_args in (
            {"work_dir": str(work), "limit": "not-an-integer"},
            {"work_dir": str(work), "__unexpected__": True},
        ):
            failed = session.call_tool(
                "cut_transcript",
                bad_args,
                timeout_sec=15.0,
            )
            assert failed.get("isError") is True
            payload = decode_mcp_tool_result(failed)
            assert isinstance(payload, dict)
            assert _REQUIRED_ERROR_KEYS <= set(payload)
            assert payload["code"] == "invalid_params"
            assert payload["message"]
            assert isinstance(payload["details"], dict)
            assert session.is_running
            assert session.pid == pid
        valid = session.call_tool(
            "cut_transcript",
            {"work_dir": str(work), "limit": 1},
            timeout_sec=15.0,
        )
        assert valid.get("isError") is not True
        assert session.pid == pid
    finally:
        returncode = session.close()
    assert returncode == 0
    assert not _pid_alive(pid)


def test_mcp_session_manager_reuses_persistent_session() -> None:
    specs = default_mcp_server_specs(ROOT)
    manager = McpSessionManager(specs=specs)
    session = manager.session("vf-planner")
    try:
        first = manager.call_tool(
            "vf-planner",
            "planner_health",
            {},
            timeout_sec=30.0,
        )
        assert first.get("isError") is not True
        pid = session.pid
        assert pid > 0
        for _ in range(3):
            result = manager.call_tool(
                "vf-planner",
                "planner_health",
                {},
                timeout_sec=30.0,
            )
            assert result.get("isError") is not True
        assert session.pid == pid
        assert manager.session("vf-planner") is session
        report = manager.latency_report()
        assert report["servers"]["vf-planner"]["count"] >= 4
        assert report["overall"]["avg_ms"] < 200.0
    finally:
        manager.close()
    assert session.last_returncode == 0
    assert not _pid_alive(pid)


def test_nonexistent_path_returns_structured_error_and_server_survives(
    tmp_path: Path,
) -> None:
    specs = default_mcp_server_specs(ROOT)
    work = _write_work_transcript(tmp_path / "work")
    missing = tmp_path / "missing-video.mp4"
    session = McpClientSession("vf-cut", specs["vf-cut"].command)
    session.start()
    pid = session.pid
    try:
        session.list_tools()
        failed = session.call_tool(
            "cut_reuse_or_status",
            {"video_path": str(missing)},
            timeout_sec=20.0,
        )
        assert failed.get("isError") is True
        payload = decode_mcp_tool_result(failed)
        assert isinstance(payload, dict)
        assert _REQUIRED_ERROR_KEYS <= set(payload)
        assert payload["code"] == "file_not_found"
        assert "missing-video.mp4" in str(payload["message"])
        assert isinstance(payload["details"], dict)
        assert session.is_running
        assert session.pid == pid
        recovered = session.call_tool(
            "cut_transcript",
            {"work_dir": str(work), "limit": 1},
            timeout_sec=20.0,
        )
        assert recovered.get("isError") is not True
        assert session.pid == pid
    finally:
        returncode = session.close()
    assert returncode == 0
    assert not _pid_alive(pid)


def test_mcp_timeout_cancels_and_kills_stuck_server() -> None:
    script = r"""
import json
import sys
import time

def send(payload):
    sys.stdout.write(json.dumps(payload) + "\n")
    sys.stdout.flush()

for raw in sys.stdin:
    message = json.loads(raw)
    method = message.get("method")
    if method == "initialize":
        send({"jsonrpc": "2.0", "id": message["id"], "result": {
            "protocolVersion": "2024-11-05",
            "capabilities": {},
            "serverInfo": {"name": "hang", "version": "1"},
        }})
    elif method == "tools/list":
        send({"jsonrpc": "2.0", "id": message["id"], "result": {"tools": []}})
    elif method == "tools/call":
        time.sleep(30)
"""
    session = McpClientSession(
        "hang",
        [sys.executable, "-u", "-c", script],
        handshake_timeout_sec=5.0,
    )
    session.start()
    pid = session.pid
    try:
        with pytest.raises(McpTimeoutError) as exc_info:
            session.call_tool("slow_tool", {}, timeout_sec=0.2)
        assert exc_info.value.server == "hang"
        assert exc_info.value.tool == "slow_tool"
        assert "timeout" in str(exc_info.value).lower()
        deadline = time.monotonic() + 2.0
        while session.is_running and time.monotonic() < deadline:
            time.sleep(0.02)
        assert not session.is_running
    finally:
        session.close(timeout_sec=1.0)
    assert not _pid_alive(pid)


def test_stdio_guard_redirects_noise_and_keeps_protocol_clean() -> None:
    script = r"""
import json
import sys

from vf_core.mcp_protocol import configure_mcp_stdio_guard

configure_mcp_stdio_guard()
print("ACCIDENTAL_STDOUT_NOISE")
sys.stderr.write("STDERR_NOISE\n")
sys.stderr.flush()

def send(payload):
    stream = sys.stdout.buffer
    stream.write((json.dumps(payload) + "\n").encode("utf-8"))
    stream.flush()

for raw in sys.stdin:
    line = raw.strip()
    if not line:
        continue
    message = json.loads(line)
    method = message.get("method")
    if method == "initialize":
        send({"jsonrpc": "2.0", "id": message["id"], "result": {
            "protocolVersion": "2024-11-05",
            "capabilities": {},
            "serverInfo": {"name": "noisy", "version": "1"},
        }})
    elif method == "tools/list":
        send({"jsonrpc": "2.0", "id": message["id"], "result": {"tools": [
            {"name": "ping", "description": "ping", "inputSchema": {"type": "object"}}
        ]}})
    elif method == "tools/call":
        send({"jsonrpc": "2.0", "id": message["id"], "result": {
            "content": [{"type": "text", "text": json.dumps({"ok": True})}],
            "isError": False,
        }})
"""
    session = McpClientSession(
        "noisy",
        [sys.executable, "-u", "-c", script],
        handshake_timeout_sec=10.0,
    )
    session.start()
    pid = session.pid
    try:
        tools = session.list_tools()
        assert [item["name"] for item in tools] == ["ping"]
        result = session.call_tool("ping", {}, timeout_sec=10.0)
        assert result.get("isError") is not True
        assert decode_mcp_tool_result(result) == {"ok": True}
        assert session.spurious_stdout == []
        deadline = time.monotonic() + 2.0
        stderr = session.stderr_text()
        while (
            "ACCIDENTAL_STDOUT_NOISE" not in stderr
            and time.monotonic() < deadline
        ):
            time.sleep(0.02)
            stderr = session.stderr_text()
        assert "ACCIDENTAL_STDOUT_NOISE" in stderr
        assert "STDERR_NOISE" in stderr
    finally:
        returncode = session.close()
    assert returncode == 0
    assert not _pid_alive(pid)
