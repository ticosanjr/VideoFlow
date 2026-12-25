"""Workspace ``.env`` loading without leaking secret values."""

from __future__ import annotations

import json
import os
import re
import sys
import threading
import warnings
from pathlib import Path
from typing import Any

from .workspace import write_text_atomic

_KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_ENV_WRITE_LOCK = threading.Lock()

_THIRD_PARTY_WARNING_MODULE = r"^(?!vf_).*"


def configure_clean_cli() -> None:
    """Keep CLI stderr clean: UTF-8/replace streams, no third-party noise.

    Suppresses ``DeprecationWarning`` raised outside ``vf_*`` packages and
    reconfigures stdout/stderr to UTF-8 with ``errors="replace"`` so
    PT-BR output never crashes on legacy consoles. Streams without a
    ``reconfigure`` method (captured/replaced streams) are left alone.
    """
    try:
        # authlib.deprecate registers simplefilter("always") for its
        # DeprecationWarning subclass at import time; importing it
        # first lets the ignore filter below (inserted at the front)
        # win over that later "always" during FastMCP/authlib imports.
        import authlib.deprecate  # noqa: F401
    except ImportError:
        pass
    warnings.filterwarnings(
        "ignore",
        category=DeprecationWarning,
        module=_THIRD_PARTY_WARNING_MODULE,
    )
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if not callable(reconfigure):
            continue
        try:
            reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, OSError, ValueError):
            continue


def load_json_arg(raw: str) -> Any:
    """Parse inline JSON or ``@path.json`` (UTF-8/UTF-8-SIG or UTF-16)."""
    text = str(raw)
    source_label = "argument"
    if text.startswith("@"):
        path = Path(text[1:].strip()).expanduser()
        source_label = str(path)
        try:
            payload = path.read_bytes()
        except FileNotFoundError as exc:
            raise FileNotFoundError(f"file_not_found: {path}") from exc
        decoded: str | None = None
        decode_error: UnicodeError | None = None
        for encoding in ("utf-8-sig", "utf-16"):
            try:
                decoded = payload.decode(encoding)
                break
            except UnicodeError as exc:
                decode_error = exc
        if decoded is None:
            raise ValueError(
                f"invalid_json_encoding: {path}: {decode_error}"
            ) from decode_error
        text = decoded
    if not text.strip():
        raise ValueError(f"invalid_json ({source_label}): empty_json")
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(
            f"invalid_json ({source_label}): {exc}"
        ) from exc


def _start_dir(search_from: Path | None) -> Path:
    if search_from is None:
        return Path(__file__).resolve().parent
    candidate = Path(search_from).expanduser()
    if candidate.is_dir():
        return candidate.resolve()
    return candidate.resolve().parent


def _candidate_dirs(search_from: Path | None) -> list[Path]:
    dirs: list[Path] = []

    def add(path: Path) -> None:
        resolved = path.resolve()
        if resolved not in dirs:
            dirs.append(resolved)

    add(Path.cwd())
    current = _start_dir(search_from)
    for _level in range(4):
        add(current)
        parent = current.parent
        if parent == current:
            break
        current = parent
    return dirs


def _parse_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export ") :].lstrip()
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if not _KEY_RE.match(key):
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        values[key] = value
    return values


def mask_secret(value: str) -> str:
    """Mask a secret for display: empty, ``****`` or ``abcd...wxyz``."""
    text = str(value or "")
    if not text:
        return ""
    if len(text) <= 8:
        return "****"
    return f"{text[:4]}...{text[-4:]}"


def resolve_workspace_env_path(
    search_from: Path | None = None,
) -> Path:
    """First existing ``.env`` in the workspace search dirs (or cwd target)."""
    dirs = _candidate_dirs(search_from)
    for directory in dirs:
        candidate = directory / ".env"
        if candidate.is_file():
            return candidate
    return dirs[0] / ".env" if dirs else Path.cwd() / ".env"


def upsert_env_key(env_path: Path, key: str, value: str) -> Path:
    """Atomically set ``key=value`` in an env file, preserving other lines.

    Comments and the order of unrelated lines are preserved. An empty
    value writes a bare ``KEY=`` line (removal semantics).
    """

    name = str(key or "").strip()
    if not _KEY_RE.match(name):
        raise ValueError("invalid_env_key")
    text_value = str(value or "")
    if "\n" in text_value or "\r" in text_value:
        raise ValueError("invalid_env_value")
    target = Path(env_path).expanduser()
    key_line_re = re.compile(r"^\s*(?:export\s+)?" + re.escape(name) + r"\s*=")
    with _ENV_WRITE_LOCK:
        target.parent.mkdir(parents=True, exist_ok=True)
        lines = (
            target.read_text(encoding="utf-8-sig").splitlines()
            if target.is_file()
            else []
        )
        replaced = False
        output_lines: list[str] = []
        for line in lines:
            if key_line_re.match(line):
                if not replaced:
                    output_lines.append(f"{name}={text_value}")
                    replaced = True
                continue
            output_lines.append(line)
        if not replaced:
            output_lines.append(f"{name}={text_value}")
        content = "\n".join(output_lines) + "\n"
        return write_text_atomic(target, content)


def user_env_path() -> Path:
    """Persistent per-user .env that survives studio updates."""
    return Path.home() / ".vf-studio" / ".env"


def load_workspace_env(search_from: Path | None = None) -> list[str]:
    """Load the first ``.env`` found, filling only absent/empty values.

    Returns the names of the keys that were actually set (never values).
    """
    for directory in _candidate_dirs(search_from):
        env_path = directory / ".env"
        if not env_path.is_file():
            continue
        loaded: list[str] = []
        for key, value in _parse_env_file(env_path).items():
            if os.environ.get(key):
                continue
            os.environ[key] = value
            loaded.append(key)
        _fill_from_user_env(loaded)
        return loaded
    loaded = _fill_from_user_env([])
    return loaded


def _fill_from_user_env(loaded: list[str]) -> list[str]:
    user_path = user_env_path()
    if not user_path.is_file():
        return loaded
    for key, value in _parse_env_file(user_path).items():
        # Fill absent *and empty* values (an empty local KEY= must
        # not shadow a real user value); never overwrite non-empty.
        if os.environ.get(key):
            continue
        if not value:
            continue
        os.environ[key] = value
        if key not in loaded:
            loaded.append(key)
    return loaded
