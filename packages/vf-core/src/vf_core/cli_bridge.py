"""Deterministic JSON CLI worker bridge shared by VF packages."""

from __future__ import annotations

import json
import os
import subprocess
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

_STDERR_TAIL_LIMIT = 2000


class WorkerBridgeError(RuntimeError):
    """Fail-closed error raised while invoking a CLI worker."""

    def __init__(
        self,
        code: str,
        returncode: int | None = None,
        stderr_tail: str = "",
    ) -> None:
        self.code = code
        self.returncode = returncode
        self.stderr_tail = stderr_tail
        message = f"{code} (returncode={returncode})"
        if stderr_tail:
            message = f"{message}: {stderr_tail}"
        super().__init__(message)


def _stderr_tail(stderr: str) -> str:
    return stderr[-_STDERR_TAIL_LIMIT:]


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
    if completed.returncode != 0:
        raise WorkerBridgeError(
            code="worker_failed",
            returncode=completed.returncode,
            stderr_tail=stderr_tail,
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
