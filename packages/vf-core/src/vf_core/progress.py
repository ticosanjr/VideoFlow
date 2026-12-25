"""Proportional task timeouts and atomic heartbeat progress files."""

from __future__ import annotations

import json
import math
import re
import threading
import time
from datetime import UTC, datetime
from pathlib import Path

from .workspace import write_text_atomic


def compute_task_timeout(
    work_units: float,
    *,
    base_sec: float = 30.0,
    per_unit_sec: float = 1.0,
    max_sec: float = 300.0,
) -> float:
    """Deadline scaled by work size: ``min(max, base + units * per_unit)``."""
    try:
        units = float(work_units)
        base = float(base_sec)
        per_unit = float(per_unit_sec)
        maximum = float(max_sec)
    except (TypeError, ValueError) as exc:
        raise ValueError("invalid_timeout_params") from exc
    if (
        not all(math.isfinite(value) for value in (units, base, per_unit, maximum))
        or maximum <= 0.0
        or base < 0.0
        or per_unit < 0.0
    ):
        raise ValueError("invalid_timeout_params")
    return min(maximum, base + max(0.0, units) * per_unit)


class TaskProgress:
    """Heartbeat writer for long tasks (atomic ``progress.json``)."""

    def __init__(
        self,
        work_dir: Path,
        stage: str,
        total: int,
        *,
        filename: str = "progress.json",
    ) -> None:
        self.work_dir = Path(work_dir)
        self.stage = str(stage)
        self.total = max(0, int(total))
        self.filename = filename
        self._started = time.monotonic()
        self._lock = threading.Lock()
        self._last_write_error = ""
        self.work_dir.mkdir(parents=True, exist_ok=True)

    def _write(self, current: int, message: str) -> None:
        # Serialized so concurrent ThreadPoolExecutor workers cannot
        # interleave temp files or corrupt the heartbeat JSON.
        with self._lock:
            self._write_locked(current, message)

    def _write_locked(self, current: int, message: str) -> None:
        current = max(0, int(current))
        percent = round(current * 100.0 / self.total, 2) if self.total > 0 else 100.0
        payload = {
            "stage": self.stage,
            "current": current,
            "total": self.total,
            "percent": percent,
            "message": str(message),
            "updated_at_utc": datetime.now(UTC).isoformat(),
            "elapsed_sec": round(time.monotonic() - self._started, 3),
        }
        payload_text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
        targets = [self.work_dir / self.filename]
        if self.filename == "progress.json":
            safe_stage = re.sub(r"[^A-Za-z0-9_-]+", "_", self.stage).strip("_") or "stage"
            stage_target = self.work_dir / f"progress_{safe_stage}.json"
            if stage_target != targets[0]:
                targets.append(stage_target)
        for target in targets:
            try:
                write_text_atomic(target, payload_text)
            except PermissionError as exc:
                # Heartbeat is best-effort: a transiently locked file
                # (antivirus/indexer) must not abort long renders.
                self._last_write_error = str(exc)
                continue
            self._last_write_error = ""

    def update(self, current: int, message: str = "") -> None:
        self._write(current, message)

    def done(self, message: str = "ok") -> None:
        self._write(self.total, message)
