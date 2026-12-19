"""Logs estruturados JSONL rotativos com redação de segredos e exportação."""

from __future__ import annotations

import contextlib
import io
import json
import logging
import logging.handlers
import re
import threading
import zipfile
from collections import deque
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, Field

from broll_factory.config import Settings

LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR"]
ExportFormat = Literal["jsonl", "txt", "zip"]

_LEVELS: tuple[str, ...] = ("DEBUG", "INFO", "WARNING", "ERROR")
_SECRET_KEY_MARKERS: tuple[str, ...] = (
    "token",
    "key",
    "secret",
    "password",
    "cookie",
    "authorization",
)
_NON_SECRET_KEYS: frozenset[str] = frozenset(
    {"anchor_key", "musical_key", "sort_key"}
)
_SECRET_QUERY_RE = re.compile(
    r"([?&][^=&\s\"']*(?:token|key|secret|password|cookie|authorization)"
    r"[^=&\s\"']*=)[^&\s\"',;]+",
    re.IGNORECASE,
)
_BEARER_RE = re.compile(r"(Bearer\s+)[^\s\"',;]+", re.IGNORECASE)
_REDACTED = "[REDACTED]"


def _redact_string(text: str) -> str:
    redacted = _SECRET_QUERY_RE.sub(rf"\g<1>{_REDACTED}", text)
    return _BEARER_RE.sub(rf"\g<1>{_REDACTED}", redacted)


def redact_secrets(value: object) -> object:
    """Mascara chaves/queries secretas recursivamente em dicts, listas e strings."""
    if isinstance(value, dict):
        result: dict[object, object] = {}
        for key, item in value.items():
            key_text = str(key).casefold()
            if key_text in _NON_SECRET_KEYS:
                result[key] = redact_secrets(item)
            elif any(marker in key_text for marker in _SECRET_KEY_MARKERS):
                result[key] = _REDACTED
            else:
                result[key] = redact_secrets(item)
        return result
    if isinstance(value, list):
        return [redact_secrets(item) for item in value]
    if isinstance(value, tuple):
        return tuple(redact_secrets(item) for item in value)
    if isinstance(value, str):
        return _redact_string(value)
    return value


class LogEntry(BaseModel):
    """Uma linha estruturada de log (1 JSON por linha no arquivo JSONL)."""

    timestamp_utc: str
    level: LogLevel
    logger: str
    event: str
    message: str
    job_id: str | None = None
    url: str | None = None
    canonical_url: str | None = None
    stage: str | None = None
    duration_ms: float | None = None
    details: dict[str, object] = Field(default_factory=dict)


def _format_txt_line(entry: LogEntry) -> str:
    parts = [
        entry.timestamp_utc,
        f"[{entry.level}]",
        entry.logger,
        entry.event,
    ]
    line = " ".join(parts)
    if entry.message:
        line = f"{line}: {entry.message}"
    extras: list[str] = []
    if entry.job_id:
        extras.append(f"job={entry.job_id}")
    if entry.stage:
        extras.append(f"stage={entry.stage}")
    if entry.duration_ms is not None:
        extras.append(f"duration_ms={entry.duration_ms:.1f}")
    if entry.url:
        extras.append(f"url={entry.url}")
    if entry.canonical_url:
        extras.append(f"canonical={entry.canonical_url}")
    if extras:
        line = f"{line} ({' '.join(extras)})"
    if entry.details:
        line = f"{line} {json.dumps(entry.details, ensure_ascii=False, sort_keys=True)}"
    return line


def _redact_bytes(data: bytes) -> bytes:
    try:
        text = bytes(data).decode("utf-8")
    except UnicodeDecodeError:
        return bytes(data)
    try:
        parsed = json.loads(text)
    except ValueError:
        parsed = None
    if isinstance(parsed, (dict, list)):
        return json.dumps(
            redact_secrets(parsed), ensure_ascii=False
        ).encode("utf-8")
    redacted = redact_secrets(text)
    return str(redacted).encode("utf-8")


def _redact_entry(entry: LogEntry) -> LogEntry:
    """Redige uma entrada (defesa em profundidade p/ linhas vindas do arquivo)."""
    redacted = redact_secrets(entry.model_dump(mode="json"))
    if isinstance(redacted, dict):
        return LogEntry.model_validate(redacted)
    return entry


def _render_export(
    entries: list[LogEntry],
    fmt: str,
    extra_files: Mapping[str, bytes] | None = None,
) -> tuple[bytes, str, str]:
    normalized = str(fmt).strip().lower()
    if normalized not in ("jsonl", "txt", "zip"):
        raise ValueError(f"formato de exportação não suportado: {fmt!r}")
    entries = [_redact_entry(entry) for entry in entries]
    jsonl_text = "".join(f"{entry.model_dump_json()}\n" for entry in entries)
    txt_text = "".join(f"{_format_txt_line(entry)}\n" for entry in entries)
    if normalized == "jsonl":
        return (
            jsonl_text.encode("utf-8"),
            "application/x-ndjson",
            "broll-factory.jsonl",
        )
    if normalized == "txt":
        return (
            txt_text.encode("utf-8"),
            "text/plain; charset=utf-8",
            "broll-factory.txt",
        )
    buffer = io.BytesIO()
    written: set[str] = set()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("broll-factory.jsonl", jsonl_text)
        written.add("broll-factory.jsonl")
        archive.writestr("broll-factory.txt", txt_text)
        written.add("broll-factory.txt")
        for name, data in (extra_files or {}).items():
            safe_name = Path(str(name)).name
            if not safe_name or safe_name in written:
                continue
            archive.writestr(safe_name, _redact_bytes(bytes(data)))
            written.add(safe_name)
    return (buffer.getvalue(), "application/zip", "broll-factory-debug.zip")


class LogStore:
    """Arquivo JSONL rotativo + buffer em memória thread-safe com redação."""

    def __init__(
        self,
        log_dir: Path,
        max_memory: int = 2000,
        max_bytes: int = 5 * 1024 * 1024,
        backup_count: int = 5,
    ) -> None:
        self.log_dir = Path(log_dir)
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self._path = self.log_dir / "broll-factory.jsonl"
        self._backup_count = int(backup_count)
        self._max_bytes = int(max_bytes)
        self._memory: deque[LogEntry] = deque(maxlen=int(max_memory))
        self._lock = threading.Lock()
        self._logger = logging.getLogger(f"broll_factory.logstore.{uuid4().hex}")
        self._logger.setLevel(logging.DEBUG)
        self._logger.propagate = False
        self._handler: logging.handlers.RotatingFileHandler | None = None
        self._open_handler()

    @property
    def path(self) -> Path:
        """Caminho do arquivo JSONL principal."""
        return self._path

    def _open_handler(self) -> logging.handlers.RotatingFileHandler:
        handler = logging.handlers.RotatingFileHandler(
            self._path,
            maxBytes=self._max_bytes,
            backupCount=self._backup_count,
            encoding="utf-8",
        )
        handler.setLevel(logging.DEBUG)
        handler.setFormatter(logging.Formatter("%(message)s"))
        self._logger.handlers = [handler]
        self._handler = handler
        return handler

    def _close_handler(self) -> None:
        if self._handler is not None:
            self._logger.removeHandler(self._handler)
            self._handler.close()
            self._handler = None

    def close(self) -> None:
        """Fecha o handler de arquivo (idempotente)."""
        with self._lock:
            self._close_handler()

    def record(
        self,
        level: str = "INFO",
        logger: str = "broll_factory",
        event: str = "",
        message: str = "",
        *,
        job_id: str | None = None,
        url: str | None = None,
        canonical_url: str | None = None,
        stage: str | None = None,
        duration_ms: float | None = None,
        details: Mapping[str, object] | None = None,
    ) -> LogEntry:
        """Registra uma entrada redigida no arquivo e no buffer em memória."""
        level_normalized = str(level).strip().upper()
        if level_normalized not in _LEVELS:
            level_normalized = "INFO"
        safe_details_raw = redact_secrets(dict(details or {}))
        safe_details: dict[str, object] = (
            dict(safe_details_raw) if isinstance(safe_details_raw, dict) else {}
        )
        entry = LogEntry(
            timestamp_utc=datetime.now(UTC).isoformat().replace("+00:00", "Z"),
            level=level_normalized,  # type: ignore[arg-type]
            logger=str(logger or "broll_factory"),
            event=str(event or ""),
            message=_redact_string(str(message or "")),
            job_id=str(job_id) if job_id is not None else None,
            url=_redact_string(str(url)) if url is not None else None,
            canonical_url=str(canonical_url) if canonical_url is not None else None,
            stage=str(stage) if stage is not None else None,
            duration_ms=float(duration_ms) if duration_ms is not None else None,
            details=safe_details,
        )
        numeric_level = int(getattr(logging, level_normalized, logging.INFO))
        with self._lock:
            self._memory.append(entry)
            self._logger.log(numeric_level, "%s", entry.model_dump_json())
        return entry

    def query(
        self,
        level: str | None = None,
        job_id: str | None = None,
        q: str | None = None,
        limit: int = 200,
    ) -> list[LogEntry]:
        """Entradas mais recentes primeiro; lê o arquivo se o buffer estiver vazio."""
        with self._lock:
            entries = list(self._memory)
        if not entries:
            entries = self._read_file_entries()
        filtered = entries
        if level is not None:
            wanted = str(level).strip().upper()
            filtered = [entry for entry in filtered if entry.level == wanted]
        if job_id is not None:
            filtered = [entry for entry in filtered if entry.job_id == str(job_id)]
        if q is not None and str(q):
            needle = str(q).casefold()
            filtered = [
                entry for entry in filtered if needle in _entry_haystack(entry)
            ]
        filtered.reverse()
        safe_limit = max(0, int(limit))
        return filtered[:safe_limit]

    def _read_file_entries(self) -> list[LogEntry]:
        candidates: list[Path] = []
        for index in range(self._backup_count, 0, -1):
            candidates.append(self._path.with_name(f"{self._path.name}.{index}"))
        candidates.append(self._path)
        entries: list[LogEntry] = []
        for candidate in candidates:
            if not candidate.exists():
                continue
            try:
                lines = candidate.read_text(
                    encoding="utf-8", errors="replace"
                ).splitlines()
            except OSError:
                continue
            for line in lines:
                stripped = line.strip()
                if not stripped:
                    continue
                try:
                    parsed_entry = LogEntry.model_validate_json(stripped)
                except ValueError:
                    continue
                entries.append(_redact_entry(parsed_entry))
        return entries

    def clear(self) -> int:
        """Apaga buffer e arquivo principal; retorna quantas entradas foram removidas."""
        with self._lock:
            removed = len(self._memory)
            self._memory.clear()
            if removed == 0:
                removed = len(self._read_file_entries())
            self._close_handler()
            with contextlib.suppress(OSError):
                self._path.write_bytes(b"")
            self._open_handler()
            return int(removed)

    def export_bytes(
        self,
        fmt: ExportFormat,
        *,
        job_id: str | None = None,
        level: LogLevel | None = None,
        extra_files: Mapping[str, bytes] | None = None,
    ) -> tuple[bytes, str, str]:
        """Exporta as entradas filtradas como ``(bytes, media_type, filename)``."""
        newest_first = self.query(level=level, job_id=job_id, limit=1_000_000)
        chronological = list(reversed(newest_first))
        return _render_export(chronological, str(fmt), extra_files)


def _entry_haystack(entry: LogEntry) -> str:
    parts = [
        entry.timestamp_utc,
        entry.level,
        entry.logger,
        entry.event,
        entry.message,
        entry.job_id or "",
        entry.url or "",
        entry.canonical_url or "",
        entry.stage or "",
        json.dumps(entry.details, ensure_ascii=False, sort_keys=True),
    ]
    return " ".join(parts).casefold()


_STORE_LOCK = threading.Lock()
_STORE: LogStore | None = None


def configure_log_store(settings: Settings) -> LogStore:
    """Configura (ou reconfigura) o ``LogStore`` global a partir das settings."""
    global _STORE
    log_dir = settings.log_dir or (settings.data_dir / "logs")
    store = LogStore(Path(log_dir))
    with _STORE_LOCK:
        previous = _STORE
        _STORE = store
    if previous is not None:
        previous.close()
    return store


def get_log_store() -> LogStore | None:
    """Retorna o ``LogStore`` global configurado (ou ``None``)."""
    with _STORE_LOCK:
        return _STORE


def log_event(
    level: str,
    logger: str,
    event: str,
    message: str = "",
    *,
    job_id: str | None = None,
    url: str | None = None,
    canonical_url: str | None = None,
    stage: str | None = None,
    duration_ms: float | None = None,
    details: Mapping[str, object] | None = None,
) -> LogEntry | None:
    """Registra um evento se houver store global; nunca quebra a operação principal."""
    store = get_log_store()
    if store is None:
        return None
    try:
        return store.record(
            level,
            logger,
            event,
            message,
            job_id=job_id,
            url=url,
            canonical_url=canonical_url,
            stage=stage,
            duration_ms=duration_ms,
            details=details,
        )
    except Exception:
        return None


def query_logs(
    level: str | None = None,
    job_id: str | None = None,
    q: str | None = None,
    limit: int = 200,
) -> list[LogEntry]:
    """Consulta o store global (``[]`` quando não configurado)."""
    store = get_log_store()
    if store is None:
        return []
    return store.query(level=level, job_id=job_id, q=q, limit=limit)


def export_debug_bundle(
    fmt: ExportFormat = "zip",
    *,
    job_id: str | None = None,
    level: LogLevel | None = None,
    extra_files: Mapping[str, bytes] | None = None,
) -> tuple[bytes, str, str]:
    """Exporta logs do store global (bundle vazio válido quando não configurado)."""
    store = get_log_store()
    if store is None:
        return _render_export([], str(fmt), extra_files)
    return store.export_bytes(
        fmt, job_id=job_id, level=level, extra_files=extra_files
    )


def clear_log_store() -> int:
    """Limpa o store global (``0`` quando não configurado)."""
    store = get_log_store()
    if store is None:
        return 0
    return store.clear()


__all__ = [
    "ExportFormat",
    "LogEntry",
    "LogLevel",
    "LogStore",
    "clear_log_store",
    "configure_log_store",
    "export_debug_bundle",
    "get_log_store",
    "log_event",
    "query_logs",
    "redact_secrets",
]
