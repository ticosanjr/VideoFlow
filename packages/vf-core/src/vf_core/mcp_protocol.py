"""Shared stdio-safe MCP protocol infrastructure and persistent client sessions."""

from __future__ import annotations

import atexit
import collections
import json
import logging
import math
import os
import queue
import shutil
import signal
import subprocess
import sys
import threading
import time
import warnings
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, NoReturn, TextIO

MCP_HANDSHAKE_TIMEOUT_SEC = 10.0
MCP_LIST_TIMEOUT_SEC = 10.0
MCP_LIGHT_TIMEOUT_SEC = 30.0
MCP_HEAVY_TIMEOUT_SEC = 600.0
MCP_CLOSE_TIMEOUT_SEC = 3.0
_PROTOCOL_VERSION = "2024-11-05"
_STDERR_TAIL_LIMIT = 2048
_MAX_JSONRPC_LINE_BYTES = 16 * 1024 * 1024
_OVERSIZED_FRAME_SENTINEL = object()


def _validate_timeout_sec(value: Any, name: str) -> float:
    if isinstance(value, bool):
        raise ValueError(f"invalid_mcp_timeout:{name}")
    try:
        converted = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"invalid_mcp_timeout:{name}") from exc
    if not math.isfinite(converted) or converted <= 0.0:
        raise ValueError(f"invalid_mcp_timeout:{name}")
    return converted


def _kill_process_tree(
    process: subprocess.Popen[bytes],
    *,
    force: bool,
) -> None:
    try:
        if sys.platform == "win32":
            subprocess.run(
                ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                check=False,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=10,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        else:
            signal_value = signal.SIGKILL if force else signal.SIGTERM
            os.killpg(os.getpgid(process.pid), signal_value)
    except (
        ProcessLookupError,
        PermissionError,
        OSError,
        subprocess.SubprocessError,
    ):
        if not force:
            return
        try:
            process.kill()
        except OSError:
            pass


class McpProtocolError(RuntimeError):
    """Fail-closed MCP stdio transport or JSON-RPC protocol error."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "mcp_protocol_error",
        details: Mapping[str, Any] | None = None,
    ) -> None:
        self.code = str(code)
        self.details = dict(details or {})
        super().__init__(message)


class McpClientError(McpProtocolError):
    """Structured MCP tool error surfaced to callers."""


class McpTimeoutError(TimeoutError):
    """Explicit timeout with server and tool context."""

    def __init__(
        self,
        server: str,
        tool: str = "",
        *,
        timeout_sec: float = 0.0,
        stage: str = "",
    ) -> None:
        self.server = str(server)
        self.tool = str(tool)
        self.timeout_sec = float(timeout_sec)
        self.stage = str(stage)
        parts = [f"mcp_timeout: server={self.server}"]
        if self.tool:
            parts.append(f"tool={self.tool}")
        if self.stage:
            parts.append(f"stage={self.stage}")
        if self.timeout_sec > 0:
            parts.append(f"timeout_sec={self.timeout_sec:g}")
        super().__init__(" ".join(parts))


class _ProtocolStdoutProxy:
    """Redirect accidental ``print`` output to stderr while exposing protocol stdout."""

    def __init__(self, protocol_buffer: Any, stderr_stream: TextIO) -> None:
        self._protocol_buffer = protocol_buffer
        self._stderr = stderr_stream
        self.encoding = "utf-8"
        self.errors = "replace"
        self.closed = False

    @property
    def buffer(self) -> Any:
        return self._protocol_buffer

    def write(self, data: str) -> int:
        if not isinstance(data, str):
            data = str(data)
        try:
            return int(self._stderr.write(data))
        except (OSError, ValueError):
            return len(data)

    def writelines(self, lines: Sequence[str]) -> None:
        for line in lines:
            self.write(line)

    def flush(self) -> None:
        try:
            self._stderr.flush()
        except (OSError, ValueError):
            pass

    def isatty(self) -> bool:
        try:
            return bool(self._stderr.isatty())
        except (AttributeError, OSError, ValueError):
            return False

    def fileno(self) -> int:
        try:
            return int(self._stderr.fileno())
        except (AttributeError, OSError, ValueError):
            return -1

    def reconfigure(self, **_kwargs: Any) -> None:
        return None

    def close(self) -> None:
        return None

    def __getattr__(self, name: str) -> Any:
        return getattr(self._stderr, name)


_GUARD_LOCK = threading.Lock()
_GUARD_STATE: dict[str, Any] = {
    "active": False,
    "protocol_buffer": None,
    "original_stdout": None,
    "proxy": None,
}


def mcp_stdio_guard_active() -> bool:
    """Return whether the stdio stdout/stderr guard is active."""
    return bool(_GUARD_STATE.get("active"))


def configure_mcp_stdio_guard(*, force: bool = False) -> bool:
    """Make stdio MCP stdout 100% protocol-only.

    The real stdout file descriptor is duplicated for MCP JSON-RPC frames while
    fd 1 and ``sys.stdout`` are redirected to stderr. JSON-RPC libraries keep
    using ``sys.stdout.buffer`` (the dedicated protocol buffer), while any
    accidental ``print``/native stdout output is captured safely by stderr.
    """
    with _GUARD_LOCK:
        if _GUARD_STATE.get("active"):
            return True
        if not force and "--check" in sys.argv:
            return False
        os.environ.setdefault("PYTHONUNBUFFERED", "1")
        os.environ.setdefault("PYTHONIOENCODING", "utf-8")
        try:
            sys.stderr.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, OSError, ValueError):
            pass
        warnings.filterwarnings(
            "ignore",
            category=DeprecationWarning,
            module=r"^(?!vf_).*",
        )
        protocol_buffer: Any = None
        original_stdout = sys.stdout
        try:
            original_stdout.flush()
        except (AttributeError, OSError, ValueError):
            pass
        try:
            stdout_fd = original_stdout.fileno()
        except (AttributeError, OSError, ValueError):
            stdout_fd = -1
        if stdout_fd >= 0:
            try:
                protocol_fd = os.dup(stdout_fd)
                protocol_buffer = os.fdopen(
                    protocol_fd,
                    "wb",
                    buffering=0,
                )
                try:
                    sys.stderr.flush()
                    os.dup2(2, stdout_fd)
                except (OSError, ValueError):
                    pass
            except (OSError, ValueError):
                protocol_buffer = getattr(original_stdout, "buffer", None)
        else:
            protocol_buffer = getattr(original_stdout, "buffer", None)
        proxy = _ProtocolStdoutProxy(protocol_buffer, sys.stderr)
        sys.stdout = proxy  # type: ignore[assignment]
        for handler in list(logging.getLogger().handlers):
            if (
                isinstance(handler, logging.StreamHandler)
                and getattr(handler, "stream", None) is original_stdout
            ):
                handler.setStream(sys.stderr)
        logging.captureWarnings(True)
        _GUARD_STATE.update(
            {
                "active": True,
                "protocol_buffer": protocol_buffer,
                "original_stdout": original_stdout,
                "proxy": proxy,
            }
        )
        return True


def configure_mcp_stdio_guard_if_server(
    entry_names: Sequence[str] = (),
    *,
    module_name: str = "",
    force: bool = False,
) -> bool:
    """Activate the stdio guard only for real MCP server entrypoints.

    CLI entrypoints import ``mcp_server`` modules to reuse implementation
    functions; activating the guard there would redirect normal CLI JSON stdout.
    """
    if not force:
        if "pytest" in sys.modules or "--check" in sys.argv:
            return False
        if module_name == "__main__":
            return configure_mcp_stdio_guard()
        invoked = Path(str(sys.argv[0] or "")).name.casefold()
        candidates: set[str] = set()
        for raw_name in entry_names:
            name = str(raw_name).strip().casefold()
            if not name:
                continue
            candidates.add(name)
            if not name.endswith(".exe"):
                candidates.add(f"{name}.exe")
        if invoked not in candidates:
            return False
    return configure_mcp_stdio_guard(force=force)


def _close_protocol_fd() -> None:
    with _GUARD_LOCK:
        buffer = _GUARD_STATE.get("protocol_buffer")
        if buffer is None:
            return
        try:
            buffer.close()
        except (OSError, ValueError):
            pass
        finally:
            _GUARD_STATE["protocol_buffer"] = None


atexit.register(_close_protocol_fd)


def mcp_error_payload(
    code: str,
    message: str,
    details: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Return the canonical fail-closed MCP structured error envelope."""
    return {
        "code": str(code or "error"),
        "message": str(message or ""),
        "details": dict(details or {}),
    }


def _json_text(payload: Mapping[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def _parse_structured_json(text: str) -> dict[str, Any] | None:
    try:
        parsed = json.loads(str(text or "").strip())
    except (TypeError, ValueError):
        return None
    if not isinstance(parsed, dict):
        return None
    if {"code", "message", "details"} <= set(parsed):
        details = parsed.get("details")
        return mcp_error_payload(
            str(parsed.get("code") or "error"),
            str(parsed.get("message") or ""),
            details if isinstance(details, Mapping) else {},
        )
    return None


def protocol_error_payload_from_result(
    result: Any,
    *,
    tool_name: str = "",
) -> dict[str, Any] | None:
    """Extract a structured error envelope from a tool result, if it failed."""
    if isinstance(result, Mapping):
        if result.get("ok") is True:
            return None
        if {"code", "message", "details"} <= set(result.keys()):
            details = result.get("details")
            return mcp_error_payload(
                str(result.get("code") or "error"),
                str(result.get("message") or ""),
                details if isinstance(details, Mapping) else {},
            )
        ok_value = result.get("ok")
        if ok_value is not False:
            return None
        errors = result.get("errors")
        if isinstance(errors, list) and errors:
            first = errors[0]
            first_map = first if isinstance(first, Mapping) else {}
            code = str(
                first_map.get("code")
                or first_map.get("error_code")
                or result.get("error_code")
                or "tool_error"
            )
            message = str(
                first_map.get("message")
                or result.get("message")
                or result.get("error")
                or code
            )
            details: dict[str, Any] = {
                "tool": tool_name,
                "error_count": len(errors),
                "errors": [
                    dict(item) if isinstance(item, Mapping) else str(item)
                    for item in errors[:5]
                ],
            }
            for key in ("output_dir", "job_state_path", "mode", "warnings"):
                if key in result:
                    details[key] = result[key]
            return mcp_error_payload(code, message, details)
        code = str(
            result.get("code")
            or result.get("error_code")
            or "tool_error"
        )
        message = str(
            result.get("message")
            or result.get("error")
            or code
        )
        details = {
            str(key): value
            for key, value in result.items()
            if key not in {"ok", "code", "error_code", "message", "error"}
        }
        if tool_name:
            details.setdefault("tool", tool_name)
        return mcp_error_payload(code, message, details)
    if isinstance(result, str) and result.lstrip().startswith("{"):
        return _parse_structured_json(result)
    return None


def protocol_error_payload_from_exception(
    exc: BaseException,
    *,
    tool_name: str = "",
) -> dict[str, Any]:
    """Classify exceptions into the canonical structured MCP error envelope."""
    raw_message = str(exc)
    parsed = _parse_structured_json(raw_message)
    if parsed is not None:
        if tool_name:
            parsed["details"].setdefault("tool", tool_name)
        return parsed
    exc_name = type(exc).__name__
    lowered_message = raw_message.casefold()
    if exc_name == "ValidationError" or hasattr(exc, "errors"):
        code = "invalid_params"
        errors: list[dict[str, Any]] = []
        try:
            raw_errors = exc.errors() if callable(getattr(exc, "errors", None)) else []
            for item in raw_errors[:8]:
                if isinstance(item, Mapping):
                    errors.append(
                        {
                            "loc": list(item.get("loc") or []),
                            "msg": str(item.get("msg") or ""),
                            "type": str(item.get("type") or ""),
                        }
                    )
        except Exception:  # noqa: BLE001 - diagnostic best-effort
            errors = []
        message = raw_message.splitlines()[0] if raw_message else "invalid params"
        return mcp_error_payload(
            code,
            message,
            {"tool": tool_name, "errors": errors, "exception_type": exc_name},
        )
    if "unknown tool" in lowered_message:
        return mcp_error_payload(
            "unknown_tool",
            raw_message,
            {"tool": tool_name, "exception_type": exc_name},
        )
    if "validation error" in lowered_message:
        return mcp_error_payload(
            "invalid_params",
            raw_message.splitlines()[0] if raw_message else "invalid params",
            {"tool": tool_name, "exception_type": exc_name},
        )
    code = str(getattr(exc, "code", "") or "")
    if not code:
        if isinstance(exc, FileNotFoundError):
            code = "file_not_found"
        elif isinstance(exc, PermissionError):
            code = "permission_denied"
        elif isinstance(exc, TimeoutError):
            code = "timeout"
        elif isinstance(exc, (ValueError, TypeError)):
            code = "validation_error"
        else:
            code = "internal_error"
    details: dict[str, Any] = {
        "tool": tool_name,
        "exception_type": exc_name,
    }
    for key in ("stderr_tail", "stage", "details", "path"):
        value = getattr(exc, key, None)
        if isinstance(value, Mapping):
            details.update(dict(value))
        elif value not in (None, ""):
            details[key] = value
    return mcp_error_payload(code, raw_message or code, details)


def install_mcp_error_middleware(mcp: Any) -> Any:
    """Attach fail-closed structured-error middleware to a FastMCP server."""
    if getattr(mcp, "_vf_mcp_error_middleware_installed", False):
        return mcp
    try:
        from fastmcp.exceptions import ToolError
        from fastmcp.server.middleware import Middleware
    except ImportError:
        return mcp

    class _VfMcpErrorMiddleware(Middleware):
        async def on_call_tool(
            self,
            context: Any,
            call_next: Any,
        ) -> Any:
            tool_name = str(
                getattr(getattr(context, "message", None), "name", "") or ""
            )
            try:
                result = await call_next(context)
            except Exception as exc:  # noqa: BLE001 - MCP error boundary
                payload = protocol_error_payload_from_exception(
                    exc,
                    tool_name=tool_name,
                )
                raise ToolError(_json_text(payload)) from None
            structured = getattr(result, "structured_content", None)
            if structured is None and isinstance(result, Mapping):
                structured = result
            payload = protocol_error_payload_from_result(
                structured,
                tool_name=tool_name,
            )
            if payload is not None:
                raise ToolError(_json_text(payload))
            return result

    mcp.add_middleware(_VfMcpErrorMiddleware())
    _install_lowlevel_validation_error_bridge(mcp)
    mcp._vf_mcp_error_middleware_installed = True  # type: ignore[attr-defined]
    return mcp


def _install_lowlevel_validation_error_bridge(mcp: Any) -> None:
    """Canonicalize low-level JSON-schema validation errors before middleware.

    FastMCP with ``strict_input_validation=True`` validates tool arguments in
    the MCP SDK low-level handler, which otherwise returns unstructured text
    before the middleware chain runs. Wrap that handler so every failure is
    still ``isError=True`` with the canonical ``{code,message,details}`` JSON.
    """
    try:
        from mcp import types as mcp_types

        lowlevel = getattr(mcp, "_mcp_server", None)
        handlers = getattr(lowlevel, "request_handlers", None)
        if not isinstance(handlers, dict):
            return
        handler_key = mcp_types.CallToolRequest
        original = handlers.get(handler_key)
        if original is None or getattr(original, "_vf_validation_bridge", False):
            return

        async def bridged(req: Any) -> Any:
            result = await original(req)
            root = getattr(result, "root", result)
            if (
                not isinstance(root, mcp_types.CallToolResult)
                or not bool(getattr(root, "isError", False))
            ):
                return result
            content = list(getattr(root, "content", None) or [])
            first = content[0] if content else None
            text = str(getattr(first, "text", "") or "")
            if not text.startswith("Input validation error:"):
                return result
            params = getattr(req, "params", None)
            tool_name = str(getattr(params, "name", "") or "")
            payload = mcp_error_payload(
                "invalid_params",
                text,
                {"tool": tool_name, "source": "input_schema"},
            )
            normalized = mcp_types.CallToolResult(
                content=[
                    mcp_types.TextContent(
                        type="text",
                        text=_json_text(payload),
                    )
                ],
                isError=True,
            )
            try:
                return mcp_types.ServerResult(normalized)
            except Exception:  # noqa: BLE001 - SDK shape fallback
                return normalized

        bridged._vf_validation_bridge = True  # type: ignore[attr-defined]
        handlers[handler_key] = bridged
    except Exception:  # noqa: BLE001 - optional low-level integration
        return


def legacy_mcp_error_result(payload: Mapping[str, Any]) -> Any:
    """Return a legacy mcp ``CallToolResult`` with isError=True and JSON content."""
    try:
        from mcp.types import CallToolResult, TextContent
    except ImportError:
        return dict(payload)
    normalized = mcp_error_payload(
        str(payload.get("code") or "error"),
        str(payload.get("message") or ""),
        payload.get("details") if isinstance(payload.get("details"), Mapping) else {},
    )
    return CallToolResult(
        isError=True,
        content=[
            TextContent(
                type="text",
                text=_json_text(normalized),
            )
        ],
        structuredContent=normalized,
    )


def create_legacy_mcp_server(base_cls: Any, name: str, **kwargs: Any) -> Any:
    """Instantiate a legacy ``mcp.server.fastmcp.FastMCP`` with error guards."""

    class _GuardedLegacyMcp(base_cls):
        async def call_tool(self, tool_name: str, arguments: dict[str, Any]) -> Any:
            normalized_args = dict(arguments or {})
            manager = getattr(self, "_tool_manager", None)
            tool = None
            if manager is not None and hasattr(manager, "get_tool"):
                try:
                    tool = manager.get_tool(str(tool_name))
                except Exception:  # noqa: BLE001 - diagnostics boundary
                    tool = None
            if tool is None:
                return legacy_mcp_error_result(
                    mcp_error_payload(
                        "unknown_tool",
                        f"Unknown tool: {tool_name}",
                        {"tool": str(tool_name)},
                    )
                )
            parameters = getattr(tool, "parameters", None)
            properties = (
                parameters.get("properties")
                if isinstance(parameters, Mapping)
                else None
            )
            allowed = (
                {str(key) for key in properties.keys()}
                if isinstance(properties, Mapping)
                else set()
            )
            unexpected = sorted(set(normalized_args) - allowed)
            if unexpected:
                return legacy_mcp_error_result(
                    mcp_error_payload(
                        "invalid_params",
                        f"Unexpected keyword argument(s) for {tool_name}: "
                        + ", ".join(unexpected),
                        {
                            "tool": str(tool_name),
                            "unexpected_arguments": unexpected,
                            "allowed_arguments": sorted(allowed),
                        },
                    )
                )
            try:
                result = await super().call_tool(str(tool_name), normalized_args)
            except Exception as exc:  # noqa: BLE001 - MCP error boundary
                payload = protocol_error_payload_from_exception(
                    exc,
                    tool_name=str(tool_name),
                )
                return legacy_mcp_error_result(payload)
            error = protocol_error_payload_from_result(
                result,
                tool_name=str(tool_name),
            )
            if error is not None:
                return legacy_mcp_error_result(error)
            return result

    instance = _GuardedLegacyMcp(name, **kwargs)
    instance._vf_mcp_error_middleware_installed = True  # type: ignore[attr-defined]
    return instance


def wrap_legacy_mcp_tool(fn: Any) -> Any:
    """Wrap a legacy MCP registration so ``ok: False`` becomes ``isError=True``."""
    import functools
    import inspect

    @functools.wraps(fn)
    def wrapped(*args: Any, **kwargs: Any) -> Any:
        result = fn(*args, **kwargs)
        error = protocol_error_payload_from_result(
            result,
            tool_name=str(getattr(fn, "__name__", "") or ""),
        )
        if error is not None:
            return legacy_mcp_error_result(error)
        return result

    try:
        wrapped.__signature__ = inspect.signature(fn)  # type: ignore[attr-defined]
    except (TypeError, ValueError):
        pass
    return wrapped


def _normalize_health_result(server: str, result: Mapping[str, Any]) -> bool:
    return not bool(result.get("isError"))


def _decode_tool_result(result: Any) -> Any:
    if isinstance(result, Mapping):
        structured = result.get("structuredContent")
        if structured is None:
            structured = result.get("structured_content")
        content = result.get("content")
    else:
        structured = getattr(result, "structured_content", None)
        if structured is None:
            structured = getattr(result, "structuredContent", None)
        content = getattr(result, "content", None)
    if structured is not None:
        return structured
    if not isinstance(result, Mapping):
        data = getattr(result, "data", None)
        if data is not None:
            return data
    if isinstance(content, list):
        text_items: list[str] = []
        for item in content:
            if isinstance(item, Mapping):
                item_type = item.get("type")
                item_text = item.get("text")
            else:
                item_type = getattr(item, "type", None)
                item_text = getattr(item, "text", None)
            if str(item_type) == "text":
                text_items.append(str(item_text or ""))
        parsed_items: list[Any] = []
        all_json = bool(text_items)
        for text in text_items:
            try:
                parsed_items.append(json.loads(text))
            except (TypeError, ValueError):
                all_json = False
                break
        if all_json:
            if len(parsed_items) == 1:
                return parsed_items[0]
            return parsed_items
        if text_items:
            return text_items[0] if len(text_items) == 1 else text_items
    return result


@dataclass(frozen=True)
class McpServerSpec:
    """Stdio launch specification for one local MCP server."""

    name: str
    command: tuple[str, ...]
    module: str = ""
    cwd: str = ""
    env: Mapping[str, str] | None = None


def _server_command(
    module: str,
    entry_script: str,
    workspace_root: Path | None = None,
) -> tuple[str, ...]:
    executable = sys.executable or "python"
    if module == "vf_vault.mcp_server":
        script_dir = Path(executable).resolve().parent
        for candidate_name in (entry_script, f"{entry_script}.exe"):
            candidate = script_dir / candidate_name
            if candidate.is_file():
                return (str(candidate),)
        found = shutil.which(entry_script)
        if found:
            return (found,)
        return (
            executable,
            "-c",
            "from vf_vault.mcp_server import run_mcp_server; run_mcp_server()",
        )
    _ = workspace_root
    return (executable, "-m", module)


_DEFAULT_SERVERS: tuple[tuple[str, str, str], ...] = (
    ("vf-cut", "vf_cut.mcp_server", "vf-cut-mcp"),
    ("vf-decup", "vf_decup.mcp_server", "vf-decup-mcp"),
    ("vf-mograph", "vf_mograph.mcp_server", "vf-mograph-mcp"),
    ("vf-broll", "vf_broll.mcp_server", "vf-broll-mcp"),
    ("vf-audio", "vf_audio.mcp_server", "vf-audio-mcp"),
    ("vf-captions", "vf_captions.mcp_server", "vf-captions-mcp"),
    ("vf-shorts", "vf_shorts.mcp_server", "vf-shorts-mcp"),
    ("vf-planner", "vf_planner.mcp_server", "vf-planner-mcp"),
    ("vf-orchestrator", "vf_orchestrator.mcp_server", "vf-studio-mcp"),
    ("vf-vault", "vf_vault.mcp_server", "vf-vault-mcp"),
)


def default_mcp_server_specs(
    workspace_root: Path | str | None = None,
) -> dict[str, McpServerSpec]:
    """Return launch specs for every VideoFlow MCP server in the workspace."""
    root = Path(workspace_root).expanduser().resolve() if workspace_root else None
    result: dict[str, McpServerSpec] = {}
    for name, module, entry in _DEFAULT_SERVERS:
        result[name] = McpServerSpec(
            name=name,
            module=module,
            command=_server_command(module, entry, root),
        )
    return result


def _p95(values: Sequence[float]) -> float:
    if not values:
        return 0.0
    ordered = sorted(float(value) for value in values)
    index = min(len(ordered) - 1, max(0, int(round(0.95 * (len(ordered) - 1)))))
    return float(ordered[index])


def _compute_latency_stats(values: Sequence[float]) -> dict[str, Any]:
    if not values:
        return {"count": 0, "avg_ms": 0.0, "p95_ms": 0.0, "max_ms": 0.0}
    total = sum(float(value) for value in values)
    return {
        "count": len(values),
        "avg_ms": round(total / len(values) * 1000.0, 3),
        "p95_ms": round(_p95(values) * 1000.0, 3),
        "max_ms": round(max(float(value) for value in values) * 1000.0, 3),
    }


def compute_mcp_latency_stats(values: Sequence[float]) -> dict[str, Any]:
    """Public latency summary (avg/p95/max in milliseconds)."""
    return _compute_latency_stats(values)


def decode_mcp_tool_result(result: Any) -> Any:
    """Decode JSON text/structured content from a ``tools/call`` result."""
    return _decode_tool_result(result)


class _BoundedDeque(collections.deque):
    """Bounded deque that keeps list-compatible equality for legacy callers."""

    def __eq__(self, other: object) -> Any:
        if isinstance(other, list):
            return list(self) == other
        return collections.deque.__eq__(self, other)


class McpClientSession:
    """Persistent stdio JSON-RPC MCP session with explicit timeouts."""

    def __init__(
        self,
        name: str,
        command: Sequence[str],
        *,
        cwd: Path | str | None = None,
        env: Mapping[str, str] | None = None,
        handshake_timeout_sec: float = MCP_HANDSHAKE_TIMEOUT_SEC,
    ) -> None:
        self.name = str(name)
        self.command = [str(part) for part in command]
        self.cwd = Path(cwd).expanduser() if cwd is not None else None
        self.env = dict(env or {})
        self.handshake_timeout_sec = _validate_timeout_sec(
            handshake_timeout_sec,
            "handshake_timeout_sec",
        )
        self.process: subprocess.Popen[bytes] | None = None
        self.server_info: dict[str, Any] = {}
        self.server_capabilities: dict[str, Any] = {}
        self.protocol_version = ""
        self.tools: list[dict[str, Any]] = []
        self.spurious_stdout: collections.deque[str] = _BoundedDeque(
            maxlen=100
        )
        self._stderr_lock = threading.Lock()
        self._stderr_buf = bytearray()
        self._stdout_queue: queue.Queue[Any] = queue.Queue()
        self._threads: list[threading.Thread] = []
        self._next_id = 0
        self._lock = threading.Lock()
        self._lifecycle_lock = threading.RLock()
        self._closed = False
        self._latency_records: collections.deque[dict[str, Any]] = (
            collections.deque(maxlen=2000)
        )
        self._stdout_bytes = 0
        self.last_returncode: int | None = None

    @property
    def pid(self) -> int:
        return int(self.process.pid) if self.process is not None else 0

    @property
    def is_running(self) -> bool:
        return self.process is not None and self.process.poll() is None

    @property
    def stderr_tail(self) -> bytes:
        with self._stderr_lock:
            return bytes(self._stderr_buf)

    def _stderr_text(self) -> str:
        return self.stderr_tail.decode("utf-8", errors="replace")

    def stderr_text(self) -> str:
        """Return the bounded stderr tail captured from this server process."""
        return self._stderr_text()

    def _reader_stdout(self) -> None:
        process = self.process
        if process is None or process.stdout is None:
            return
        oversized = False
        try:
            while True:
                line = process.stdout.readline(_MAX_JSONRPC_LINE_BYTES + 1)
                if not line:
                    break
                if len(line) > _MAX_JSONRPC_LINE_BYTES:
                    oversized = True
                    self._stdout_queue.put(_OVERSIZED_FRAME_SENTINEL)
                    break
                self._stdout_queue.put(line)
        except (OSError, ValueError):
            pass
        finally:
            if not oversized:
                self._stdout_queue.put(None)

    def _reader_stderr(self) -> None:
        process = self.process
        if process is None or process.stderr is None:
            return
        try:
            while True:
                chunk = process.stderr.read(4096)
                if not chunk:
                    break
                with self._stderr_lock:
                    if len(chunk) >= _STDERR_TAIL_LIMIT:
                        self._stderr_buf[:] = chunk[-_STDERR_TAIL_LIMIT:]
                    else:
                        self._stderr_buf.extend(chunk)
                        if len(self._stderr_buf) > _STDERR_TAIL_LIMIT:
                            del self._stderr_buf[:-_STDERR_TAIL_LIMIT]
        except (OSError, ValueError):
            pass

    def start(self, *, timeout_sec: float | None = None) -> McpClientSession:
        if timeout_sec is not None:
            timeout = _validate_timeout_sec(timeout_sec, "timeout_sec")
        else:
            timeout = _validate_timeout_sec(
                self.handshake_timeout_sec,
                "handshake_timeout_sec",
            )
        with self._lifecycle_lock:
            if self.is_running:
                return self
            env = dict(os.environ)
            env["PYTHONUNBUFFERED"] = "1"
            env["PYTHONIOENCODING"] = "utf-8"
            env.update({str(key): str(value) for key, value in self.env.items()})
            popen_kwargs: dict[str, Any] = {
                "cwd": str(self.cwd) if self.cwd is not None else None,
                "env": env,
                "stdin": subprocess.PIPE,
                "stdout": subprocess.PIPE,
                "stderr": subprocess.PIPE,
                "bufsize": 0,
            }
            if sys.platform == "win32":
                popen_kwargs["creationflags"] = getattr(
                    subprocess,
                    "CREATE_NO_WINDOW",
                    0,
                ) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            else:
                popen_kwargs["start_new_session"] = True
            try:
                self.process = subprocess.Popen(self.command, **popen_kwargs)
            except OSError as exc:
                raise McpProtocolError(
                    f"mcp_launch_failed: server={self.name}: {exc}",
                    code="mcp_launch_failed",
                    details={"server": self.name, "command": self.command},
                ) from exc
            self._closed = False
            self._stdout_queue = queue.Queue()
            with self._stderr_lock:
                self._stderr_buf.clear()
            self._threads = [
                threading.Thread(
                    target=self._reader_stdout,
                    name=f"mcp-stdout-{self.name}",
                    daemon=True,
                ),
                threading.Thread(
                    target=self._reader_stderr,
                    name=f"mcp-stderr-{self.name}",
                    daemon=True,
                ),
            ]
            for thread in self._threads:
                thread.start()
            try:
                init_result = self._request(
                    "initialize",
                    {
                        "protocolVersion": _PROTOCOL_VERSION,
                        "capabilities": {},
                        "clientInfo": {
                            "name": "vf-core-mcp-client",
                            "version": "1.20.0",
                        },
                    },
                    timeout_sec=timeout,
                    stage="handshake",
                )
            except BaseException:
                if self.process is not None:
                    self.last_returncode = self._terminate_process()
                self._cleanup_process_resources(self.process, list(self._threads))
                raise
            self.protocol_version = str(
                init_result.get("protocolVersion") or _PROTOCOL_VERSION
            )
            self.server_info = (
                dict(init_result.get("serverInfo") or {})
                if isinstance(init_result.get("serverInfo"), Mapping)
                else {}
            )
            self.server_capabilities = (
                dict(init_result.get("capabilities") or {})
                if isinstance(init_result.get("capabilities"), Mapping)
                else {}
            )
            self._send(
                {
                    "jsonrpc": "2.0",
                    "method": "notifications/initialized",
                    "params": {},
                }
            )
            return self

    def _send(self, payload: Mapping[str, Any]) -> None:
        if self.process is None or self.process.stdin is None:
            raise McpProtocolError(
                f"mcp_not_started: server={self.name}",
                code="mcp_not_started",
                details={"server": self.name},
            )
        if not self.is_running:
            raise McpProtocolError(
                f"mcp_process_dead: server={self.name}: {self._stderr_text()[-500:]}",
                code="mcp_process_dead",
                details={"server": self.name, "returncode": self.process.poll()},
            )
        data = (_json_text(payload) + "\n").encode("utf-8")
        try:
            self.process.stdin.write(data)
            self.process.stdin.flush()
        except (BrokenPipeError, OSError, ValueError) as exc:
            raise McpProtocolError(
                f"mcp_write_failed: server={self.name}: {exc}",
                code="mcp_write_failed",
                details={
                    "server": self.name,
                    "stderr_tail": self._stderr_text()[-500:],
                },
            ) from exc

    def _terminate_process(self) -> int | None:
        process = self.process
        if process is None:
            return None
        if process.poll() is None:
            _kill_process_tree(process, force=False)
            try:
                process.wait(timeout=1.0)
            except subprocess.TimeoutExpired:
                _kill_process_tree(process, force=True)
                try:
                    process.wait(timeout=2.0)
                except subprocess.TimeoutExpired:
                    pass
        try:
            return process.wait(timeout=0.5)
        except subprocess.TimeoutExpired:
            return process.poll()

    def _cleanup_process_resources(
        self,
        process: subprocess.Popen[bytes] | None,
        threads: Sequence[threading.Thread],
    ) -> None:
        if process is not None:
            for stream in (process.stdin, process.stdout, process.stderr):
                if stream is None:
                    continue
                try:
                    stream.close()
                except (OSError, ValueError):
                    pass
        for thread in threads:
            if thread is threading.current_thread():
                continue
            try:
                thread.join(timeout=0.5)
            except RuntimeError:
                pass
        self.process = None

    def _terminate_and_cleanup(self) -> None:
        self.last_returncode = self._terminate_process()
        self._cleanup_process_resources(self.process, list(self._threads))

    def _raise_request_timeout(
        self,
        method: str,
        tool_name: str,
        timeout_sec: float,
        stage: str,
        *,
        suppress_context: bool = False,
    ) -> NoReturn:
        self._terminate_and_cleanup()
        error = McpTimeoutError(
            self.name,
            tool_name or str(method),
            timeout_sec=timeout_sec,
            stage=stage or "request",
        )
        if suppress_context:
            raise error from None
        raise error

    def _handle_server_request(self, message: Mapping[str, Any]) -> None:
        server_request_id = message.get("id")
        server_method = str(message.get("method") or "")
        if server_method == "roots/list":
            self._send(
                {
                    "jsonrpc": "2.0",
                    "id": server_request_id,
                    "result": {"roots": []},
                }
            )
            return
        if server_method == "ping":
            self._send(
                {
                    "jsonrpc": "2.0",
                    "id": server_request_id,
                    "result": {},
                }
            )
            return
        self._send(
            {
                "jsonrpc": "2.0",
                "id": server_request_id,
                "error": {
                    "code": -32601,
                    "message": f"Method not found: {server_method}",
                },
            }
        )

    def _decode_stdout_frame(self, raw_line: Any) -> dict[str, Any] | None:
        if raw_line is _OVERSIZED_FRAME_SENTINEL:
            self._terminate_and_cleanup()
            raise McpProtocolError(
                f"mcp_frame_too_large: server={self.name}: "
                f"max_bytes={_MAX_JSONRPC_LINE_BYTES}",
                code="mcp_frame_too_large",
                details={
                    "server": self.name,
                    "max_bytes": _MAX_JSONRPC_LINE_BYTES,
                },
            )
        if raw_line is None:
            returncode = (
                self.process.poll() if self.process is not None else None
            )
            raise McpProtocolError(
                f"mcp_stdout_eof: server={self.name}: "
                f"{self._stderr_text()[-500:]}",
                code="mcp_stdout_eof",
                details={
                    "server": self.name,
                    "returncode": returncode,
                    "stderr_tail": self._stderr_text()[-500:],
                },
            )
        self._stdout_bytes += len(raw_line)
        line = raw_line.decode("utf-8", errors="replace").strip()
        if not line:
            return None
        try:
            message = json.loads(line)
        except json.JSONDecodeError as exc:
            self.spurious_stdout.append(line[:300])
            raise McpProtocolError(
                f"mcp_non_json_stdout: server={self.name}: {line[:300]}",
                code="mcp_non_json_stdout",
                details={
                    "server": self.name,
                    "line": line[:500],
                    "stderr_tail": self._stderr_text()[-500:],
                },
            ) from exc
        if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
            self.spurious_stdout.append(line[:300])
            raise McpProtocolError(
                f"mcp_invalid_jsonrpc: server={self.name}: {line[:300]}",
                code="mcp_invalid_jsonrpc",
                details={"server": self.name, "line": line[:500]},
            )
        return message

    def _raise_jsonrpc_error(
        self,
        message: Mapping[str, Any],
        method: str,
    ) -> NoReturn:
        error_obj = message.get("error")
        error_map = error_obj if isinstance(error_obj, Mapping) else {}
        code = str(error_map.get("code") or "mcp_jsonrpc_error")
        raise McpProtocolError(
            str(error_map.get("message") or code),
            code=code,
            details={
                "server": self.name,
                "method": str(method),
                "data": error_map.get("data"),
            },
        )

    def _request(
        self,
        method: str,
        params: Mapping[str, Any] | None = None,
        *,
        timeout_sec: float = MCP_LIGHT_TIMEOUT_SEC,
        stage: str = "",
        tool_name: str = "",
    ) -> dict[str, Any]:
        validated_timeout = _validate_timeout_sec(timeout_sec, "timeout_sec")
        with self._lock:
            self._next_id += 1
            request_id = self._next_id
            self._send(
                {
                    "jsonrpc": "2.0",
                    "id": request_id,
                    "method": str(method),
                    "params": dict(params or {}),
                }
            )
            deadline = time.monotonic() + max(0.001, validated_timeout)
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    self._raise_request_timeout(
                        method,
                        tool_name,
                        validated_timeout,
                        stage,
                    )
                try:
                    raw_line = self._stdout_queue.get(timeout=remaining)
                except queue.Empty:
                    self._raise_request_timeout(
                        method,
                        tool_name,
                        validated_timeout,
                        stage,
                        suppress_context=True,
                    )
                message = self._decode_stdout_frame(raw_line)
                if message is None:
                    continue
                if "id" not in message:
                    continue
                if "method" in message:
                    self._handle_server_request(message)
                    continue
                if message.get("id") != request_id:
                    continue
                if "error" in message and message.get("error") is not None:
                    self._raise_jsonrpc_error(message, method)
                result = message.get("result")
                if not isinstance(result, Mapping):
                    raise McpProtocolError(
                        f"mcp_invalid_result: server={self.name}: "
                        f"method={method}",
                        code="mcp_invalid_result",
                        details={"server": self.name, "method": str(method)},
                    )
                return dict(result)

    def list_tools(self, timeout_sec: float = MCP_LIST_TIMEOUT_SEC) -> list[dict[str, Any]]:
        validated_timeout = _validate_timeout_sec(timeout_sec, "timeout_sec")
        if not self.is_running:
            self.start()
        started = time.perf_counter()
        result = self._request(
            "tools/list",
            {},
            timeout_sec=validated_timeout,
            stage="tools_list",
        )
        elapsed = time.perf_counter() - started
        tools = result.get("tools")
        self.tools = [
            dict(item) for item in tools if isinstance(item, Mapping)
        ] if isinstance(tools, list) else []
        self._latency_records.append(
            {
                "server": self.name,
                "tool": "__tools_list__",
                "ok": True,
                "elapsed_sec": elapsed,
            }
        )
        return self.tools

    def tool_timeout_sec(
        self,
        tool_name: str,
        timeout_sec: float | None = None,
    ) -> float:
        if timeout_sec is not None:
            return max(
                0.001,
                _validate_timeout_sec(timeout_sec, "timeout_sec"),
            )
        heavy_markers = (
            "analyze",
            "plan",
            "export",
            "apply",
            "render",
            "create",
            "generate",
            "run",
            "batch",
            "compare",
            "review",
            "cleanup",
            "ingest",
        )
        lowered = str(tool_name or "").casefold()
        if any(marker in lowered for marker in heavy_markers):
            override = os.environ.get("VF_MCP_HEAVY_TIMEOUT_SEC", "").strip()
            if override:
                try:
                    override_sec = float(override)
                except ValueError:
                    override_sec = 0.0
                if math.isfinite(override_sec) and override_sec > 0.0:
                    return max(0.001, override_sec)
            return MCP_HEAVY_TIMEOUT_SEC
        return MCP_LIGHT_TIMEOUT_SEC

    def call_tool(
        self,
        tool_name: str,
        arguments: Mapping[str, Any] | None = None,
        *,
        timeout_sec: float | None = None,
    ) -> dict[str, Any]:
        effective_timeout = self.tool_timeout_sec(tool_name, timeout_sec)
        if not self.is_running:
            self.start()
        started = time.perf_counter()
        try:
            result = self._request(
                "tools/call",
                {
                    "name": str(tool_name),
                    "arguments": dict(arguments or {}),
                },
                timeout_sec=effective_timeout,
                stage=f"tool:{tool_name}",
                tool_name=str(tool_name),
            )
        except Exception as exc:
            elapsed = time.perf_counter() - started
            self._latency_records.append(
                {
                    "server": self.name,
                    "tool": str(tool_name),
                    "ok": False,
                    "elapsed_sec": elapsed,
                    "error": str(exc),
                }
            )
            raise
        elapsed = time.perf_counter() - started
        self._latency_records.append(
            {
                "server": self.name,
                "tool": str(tool_name),
                "ok": not bool(result.get("isError")),
                "elapsed_sec": elapsed,
            }
        )
        return dict(result)

    def call_tool_data(
        self,
        tool_name: str,
        arguments: Mapping[str, Any] | None = None,
        *,
        timeout_sec: float | None = None,
        raise_on_tool_error: bool = True,
    ) -> Any:
        result = self.call_tool(
            tool_name,
            arguments,
            timeout_sec=timeout_sec,
        )
        decoded = _decode_tool_result(result)
        if bool(result.get("isError")):
            payload = (
                decoded
                if isinstance(decoded, Mapping)
                else mcp_error_payload(
                    "mcp_tool_error",
                    str(decoded),
                    {"server": self.name, "tool": tool_name},
                )
            )
            if raise_on_tool_error:
                raise McpClientError(
                    _json_text(payload),
                    code=str(payload.get("code") or "mcp_tool_error"),
                    details=payload.get("details")
                    if isinstance(payload.get("details"), Mapping)
                    else {"server": self.name, "tool": tool_name},
                )
            return payload
        return decoded

    def latency_stats(self, tool_name: str = "") -> dict[str, Any]:
        values = [
            float(item["elapsed_sec"])
            for item in self._latency_records
            if (not tool_name or item.get("tool") == tool_name)
            and item.get("tool") != "__tools_list__"
        ]
        return _compute_latency_stats(values)

    def close(self, timeout_sec: float = MCP_CLOSE_TIMEOUT_SEC) -> int | None:
        validated_timeout = _validate_timeout_sec(timeout_sec, "timeout_sec")
        with self._lifecycle_lock:
            self._closed = True
            process = self.process
            if process is None:
                return None
            try:
                if process.stdin is not None:
                    process.stdin.close()
            except (OSError, ValueError):
                pass
            try:
                returncode = process.wait(
                    timeout=max(0.1, validated_timeout)
                )
            except subprocess.TimeoutExpired:
                returncode = self._terminate_process()
            self.last_returncode = returncode
            self._cleanup_process_resources(process, list(self._threads))
            return returncode

    def __enter__(self) -> McpClientSession:
        return self.start()

    def __exit__(self, *_exc: Any) -> None:
        self.close()

    async def __aenter__(self) -> McpClientSession:
        import asyncio

        await asyncio.to_thread(self.start)
        return self

    async def __aexit__(self, *_exc: Any) -> None:
        import asyncio

        await asyncio.to_thread(self.close)

    async def alist_tools(
        self,
        timeout_sec: float = MCP_LIST_TIMEOUT_SEC,
    ) -> list[dict[str, Any]]:
        import asyncio

        return await asyncio.to_thread(self.list_tools, timeout_sec)

    async def acall_tool(
        self,
        tool_name: str,
        arguments: Mapping[str, Any] | None = None,
        *,
        timeout_sec: float | None = None,
    ) -> dict[str, Any]:
        import asyncio

        return await asyncio.to_thread(
            self.call_tool,
            tool_name,
            arguments,
            timeout_sec=timeout_sec,
        )


class McpSessionManager:
    """Pool of persistent MCP client sessions reused across tool calls."""

    def __init__(
        self,
        specs: Mapping[str, McpServerSpec] | None = None,
        *,
        workspace_root: Path | str | None = None,
        env: Mapping[str, str] | None = None,
    ) -> None:
        self.specs: dict[str, McpServerSpec] = (
            dict(specs)
            if specs is not None
            else default_mcp_server_specs(workspace_root)
        )
        self.env = dict(env or {})
        self._sessions: dict[str, McpClientSession] = {}
        self._lock = threading.Lock()

    def session(
        self,
        server: str,
        *,
        cwd: Path | str | None = None,
        env: Mapping[str, str] | None = None,
    ) -> McpClientSession:
        stale: McpClientSession | None = None
        try:
            with self._lock:
                existing = self._sessions.get(server)
                if existing is not None and (
                    existing.is_running
                    or (existing.process is None and not existing._closed)
                ):
                    return existing
                if existing is not None:
                    self._sessions.pop(server, None)
                    stale = existing
                spec = self.specs.get(server)
                if spec is None:
                    raise KeyError(f"unknown_mcp_server:{server}")
                merged_env = dict(self.env)
                if spec.env:
                    merged_env.update(dict(spec.env))
                if env:
                    merged_env.update(dict(env))
                chosen_cwd = cwd if cwd is not None else (spec.cwd or None)
                session = McpClientSession(
                    spec.name,
                    spec.command,
                    cwd=chosen_cwd,
                    env=merged_env,
                )
                self._sessions[server] = session
                return session
        finally:
            if stale is not None:
                stale.close()

    def start(self, server: str, **kwargs: Any) -> McpClientSession:
        return self.session(server, **kwargs).start()

    def list_tools(self, server: str, **kwargs: Any) -> list[dict[str, Any]]:
        return self.session(server, **kwargs).list_tools()

    def call_tool(
        self,
        server: str,
        tool_name: str,
        arguments: Mapping[str, Any] | None = None,
        *,
        timeout_sec: float | None = None,
        cwd: Path | str | None = None,
        env: Mapping[str, str] | None = None,
    ) -> dict[str, Any]:
        return self.session(server, cwd=cwd, env=env).call_tool(
            tool_name,
            arguments,
            timeout_sec=timeout_sec,
        )

    def call_tool_data(
        self,
        server: str,
        tool_name: str,
        arguments: Mapping[str, Any] | None = None,
        *,
        timeout_sec: float | None = None,
        cwd: Path | str | None = None,
        env: Mapping[str, str] | None = None,
    ) -> Any:
        return self.session(server, cwd=cwd, env=env).call_tool_data(
            tool_name,
            arguments,
            timeout_sec=timeout_sec,
        )

    def latency_report(self) -> dict[str, Any]:
        per_server: dict[str, Any] = {}
        all_values: list[float] = []
        for name, session in sorted(self._sessions.items()):
            values = [
                float(item["elapsed_sec"])
                for item in session._latency_records
                if item.get("tool") != "__tools_list__"
            ]
            per_server[name] = _compute_latency_stats(values)
            all_values.extend(values)
        return {
            "servers": per_server,
            "overall": _compute_latency_stats(all_values),
        }

    def close(self) -> None:
        with self._lock:
            sessions = list(self._sessions.values())
            self._sessions.clear()
        for session in sessions:
            session.close()

    def __enter__(self) -> McpSessionManager:
        return self

    def __exit__(self, *_exc: Any) -> None:
        self.close()

    async def __aenter__(self) -> McpSessionManager:
        return self

    async def __aexit__(self, *_exc: Any) -> None:
        import asyncio

        await asyncio.to_thread(self.close)

    async def acall_tool(
        self,
        server: str,
        tool_name: str,
        arguments: Mapping[str, Any] | None = None,
        *,
        timeout_sec: float | None = None,
    ) -> dict[str, Any]:
        import asyncio

        return await asyncio.to_thread(
            self.call_tool,
            server,
            tool_name,
            arguments,
            timeout_sec=timeout_sec,
        )


__all__ = [
    "MCP_CLOSE_TIMEOUT_SEC",
    "MCP_HANDSHAKE_TIMEOUT_SEC",
    "MCP_HEAVY_TIMEOUT_SEC",
    "MCP_LIGHT_TIMEOUT_SEC",
    "MCP_LIST_TIMEOUT_SEC",
    "McpClientError",
    "McpClientSession",
    "McpProtocolError",
    "McpServerSpec",
    "McpSessionManager",
    "McpTimeoutError",
    "compute_mcp_latency_stats",
    "configure_mcp_stdio_guard",
    "configure_mcp_stdio_guard_if_server",
    "create_legacy_mcp_server",
    "decode_mcp_tool_result",
    "default_mcp_server_specs",
    "install_mcp_error_middleware",
    "legacy_mcp_error_result",
    "mcp_error_payload",
    "mcp_stdio_guard_active",
    "protocol_error_payload_from_exception",
    "protocol_error_payload_from_result",
    "wrap_legacy_mcp_tool",
]
