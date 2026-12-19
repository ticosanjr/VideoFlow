"""Utilitários de I/O atômico e leitura tolerante a BOM (Windows)."""

from __future__ import annotations

import os
import shutil
from pathlib import Path
from uuid import uuid4


def read_text_utf8(path: Path) -> str:
    """Lê texto com ``utf-8-sig`` (aceita BOM gerado por editores/PowerShell)."""
    return path.read_text(encoding="utf-8-sig")


def write_bytes_atomic(path: Path, data: bytes) -> Path:
    """Escreve ``data`` em ``path`` via temporário no mesmo diretório + replace."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / f".{path.name}.{uuid4().hex}.tmp"
    try:
        tmp.write_bytes(data)
        os.replace(tmp, path)
        return path
    finally:
        tmp.unlink(missing_ok=True)


def write_text_atomic(path: Path, text: str) -> Path:
    """Escreve ``text`` (UTF-8) em ``path`` de forma atômica."""
    return write_bytes_atomic(path, text.encode("utf-8"))


def move_atomic(src: Path, dest: Path) -> Path:
    """Move ``src`` para ``dest``; em ``OSError`` (ex.: EXDEV) copia + replace."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.replace(src, dest)
        return dest
    except OSError:
        tmp = dest.parent / f".{dest.name}.{uuid4().hex}.tmp"
        try:
            shutil.copyfile(src, tmp)
            os.replace(tmp, dest)
            src.unlink(missing_ok=True)
            return dest
        finally:
            tmp.unlink(missing_ok=True)


__all__ = [
    "move_atomic",
    "read_text_utf8",
    "write_bytes_atomic",
    "write_text_atomic",
]
