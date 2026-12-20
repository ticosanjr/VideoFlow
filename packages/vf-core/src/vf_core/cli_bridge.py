"""Deterministic JSON CLI worker bridge shared by VF packages."""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

_STDERR_TAIL_LIMIT = 2000
_FORCE_UV_VALUES = frozenset({"1", "true", "yes", "on"})


class WorkerBridgeError(RuntimeError):
    """Fail-closed error raised while invoking a CLI worker."""

    def __init__(
        self,
        code: str,
        returncode: int | None = None,
        stderr_tail: str = "",
        *,
        worker_error_code: str = "",
        worker_error: str = "",
        fix_hint: str = "",
        stdout_tail: str = "",
    ) -> None:
        self.code = code
        self.returncode = returncode
        self.stderr_tail = stderr_tail
        self.worker_error_code = worker_error_code or code
        self.worker_error = worker_error
        self.fix_hint = fix_hint
        self.stdout_tail = stdout_tail
        message = f"{code} (returncode={returncode})"
        if worker_error:
            message = f"{code}: {worker_error} (returncode={returncode})"
        if stderr_tail:
            message = f"{message}: {stderr_tail}"
        super().__init__(message)


def _force_uv_run() -> bool:
    raw = os.environ.get("VF_FORCE_UV_RUN", "").strip().lower()
    return raw in _FORCE_UV_VALUES


def _venv_entry_executable(entry_script: str) -> Path | None:
    if not sys.executable:
        return None
    bin_dir = Path(sys.executable).parent
    names = [entry_script]
    if not entry_script.lower().endswith(".exe"):
        names.append(f"{entry_script}.exe")
    for name in names:
        candidate = bin_dir / name
        if candidate.is_file():
            return candidate
    return None


def _module_available(module_name: str) -> bool:
    if not module_name:
        return False
    try:
        return importlib.util.find_spec(module_name) is not None
    except (ImportError, ValueError, AttributeError):
        return False


def build_worker_command(
    package_dir: Path | str,
    entry_script: str,
    module_name: str,
    args: Sequence[str],
) -> list[str]:
    """Resolve a fast JSON worker command with ``uv run`` fallback."""
    worker_args = [str(arg) for arg in args]
    if not _force_uv_run():
        executable = _venv_entry_executable(str(entry_script))
        if executable is not None:
            return [str(executable), *worker_args]
        if _module_available(str(module_name)):
            return [sys.executable, "-m", str(module_name), *worker_args]
    return [
        "uv",
        "run",
        "--project",
        str(package_dir),
        str(entry_script),
        *worker_args,
    ]


def _stderr_tail(stderr: str) -> str:
    return stderr[-_STDERR_TAIL_LIMIT:]


def _worker_error_payload(stdout: str) -> dict[str, Any] | None:
    try:
        payload = json.loads(stdout or "")
    except (json.JSONDecodeError, TypeError):
        return None
    if not isinstance(payload, dict) or payload.get("ok") is not False:
        return None
    return payload


def run_worker_json(
    command: Sequence[str],
    *,
    cwd: Path | None = None,
    timeout_sec: float = 600.0,
    env_extra: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Run a CLI worker without a shell and parse its strict JSON object output."""
    if not command:
        raise WorkerBridgeError(code="empty_command")

    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"
    if env_extra:
        env.update(env_extra)

    try:
        completed = subprocess.run(
            list(command),
            cwd=cwd,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_sec,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raw_stderr = exc.stderr
        stderr = (
            raw_stderr.decode("utf-8", errors="replace")
            if isinstance(raw_stderr, bytes)
            else (raw_stderr or "")
        )
        raise WorkerBridgeError(
            code="worker_timeout",
            returncode=None,
            stderr_tail=_stderr_tail(stderr),
        ) from exc
    except OSError as exc:
        raise WorkerBridgeError(
            code="worker_launch_failed",
            returncode=None,
            stderr_tail=str(exc),
        ) from exc

    stderr_tail = _stderr_tail(completed.stderr or "")
    stdout_tail = _stderr_tail(completed.stdout or "")
    if completed.returncode != 0:
        error_payload = _worker_error_payload(completed.stdout or "")
        if error_payload is not None:
            raw_code = str(error_payload.get("error_code") or "").strip()
            code = raw_code or "worker_failed"
            raw_error = error_payload.get("error")
            if raw_error is None:
                raw_error = error_payload.get("message")
            worker_error = str(raw_error).strip() if raw_error is not None else ""
            raise WorkerBridgeError(
                code=code,
                returncode=completed.returncode,
                stderr_tail=stderr_tail,
                worker_error_code=code,
                worker_error=worker_error,
                fix_hint=str(error_payload.get("fix_hint") or ""),
                stdout_tail=stdout_tail,
            )
        raise WorkerBridgeError(
            code="worker_failed",
            returncode=completed.returncode,
            stderr_tail=stderr_tail,
            stdout_tail=stdout_tail,
        )

    try:
        payload = json.loads(completed.stdout or "")
    except (json.JSONDecodeError, TypeError) as exc:
        raise WorkerBridgeError(
            code="invalid_worker_json",
            returncode=completed.returncode,
            stderr_tail=stderr_tail,
        ) from exc

    if not isinstance(payload, dict):
        raise WorkerBridgeError(
            code="invalid_worker_json",
            returncode=completed.returncode,
            stderr_tail=stderr_tail,
        )
    return payload
