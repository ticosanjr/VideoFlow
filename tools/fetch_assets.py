"""Opt-in asset fetcher: matte weights and approved-media folders.

100% opt-in: ``--status`` and ``--init-approved`` never download
anything. ``--fetch-matte`` downloads ``u2net_human_seg.onnx`` into
the rembg cache (``$U2NET_HOME`` or ``~/.u2net``) only when called
explicitly, writing through a UUID temp file + atomic replace.
"""

from __future__ import annotations

import argparse
import hashlib
import http.client
import json
import os
import shutil
import subprocess
import sys
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any
from uuid import uuid4

MATTE_FILENAME = "u2net_human_seg.onnx"
MATTE_URL = (
    "https://github.com/danielgatis/rembg/releases/download/"
    "v0.0.0/u2net_human_seg.onnx"
)
_APPROVED_KINDS = ("sfx", "music", "broll")
_MAX_MATTE_BYTES = 512 * 1024 * 1024
_STREAM_CHUNK_BYTES = 65_536


def matte_cache_path() -> Path:
    """Path of the cached rembg human-segmentation weights."""
    env_home = os.environ.get("U2NET_HOME", "").strip()
    if env_home:
        return Path(env_home).expanduser() / MATTE_FILENAME
    return Path.home() / ".u2net" / MATTE_FILENAME


def _approved_root() -> Path:
    env_root = os.environ.get("VF_STUDIO_APPROVED_DIR", "").strip()
    if env_root:
        return Path(env_root).expanduser()
    return Path.home() / ".vf-studio" / "approved"


def _default_http_get(url: str, dest: Path) -> None:
    request = urllib.request.Request(
        url, headers={"User-Agent": "vf-studio-fetch-assets"}
    )
    with urllib.request.urlopen(request, timeout=300) as response:
        final_url = str(response.geturl() or "").lower()
        if not final_url.startswith(("http://", "https://")):
            raise ValueError("matte_invalid_redirect")
        length_raw = response.headers.get("Content-Length")
        if length_raw is not None:
            try:
                length = int(length_raw)
            except (TypeError, ValueError):
                length = 0
            if length > _MAX_MATTE_BYTES:
                raise ValueError("matte_download_too_large")
        total = 0
        with dest.open("wb") as handle:
            while True:
                chunk = response.read(_STREAM_CHUNK_BYTES)
                if not chunk:
                    break
                total += len(chunk)
                if total > _MAX_MATTE_BYTES:
                    raise ValueError("matte_download_too_large")
                handle.write(chunk)


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(_STREAM_CHUNK_BYTES)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def init_approved(root: Path | None = None) -> dict[str, Any]:
    """Create the three approved-media folders (idempotent)."""
    base = Path(root).expanduser() if root else _approved_root()
    created: list[str] = []
    for kind in _APPROVED_KINDS:
        folder = base / kind
        folder.mkdir(parents=True, exist_ok=True)
        readme = folder / "LEIA-ME.txt"
        if not readme.exists():
            readme.write_text(
                f"Pasta de midia aprovada ({kind}) do VF Studio.\n"
                "Arquivos aqui sao usados localmente pelos provedores "
                "vf-audio/vf-broll (source_mode).\n",
                encoding="utf-8",
            )
            created.append(str(readme))
    return {
        "ok": True,
        "approved_root": str(base),
        "readmes_created": created,
        "folders": [str(base / kind) for kind in _APPROVED_KINDS],
    }


def fetch_matte(
    *,
    force: bool = False,
    http_get_fn: Callable[[str, Path], Any] | None = None,
    url: str = MATTE_URL,
) -> dict[str, Any]:
    """Download the matte weights explicitly (atomic, validated)."""
    dest = matte_cache_path()
    if not str(url).lower().startswith(("http://", "https://")):
        return {
            "ok": False,
            "status": "download_invalid",
            "error_code": "matte_invalid_url",
            "path": str(dest),
        }
    expected_sha = os.environ.get(
        "VF_U2NET_SHA256", ""
    ).strip().lower()
    if dest.is_file() and dest.stat().st_size > 1_000_000 and not force:
        return {
            "ok": True,
            "status": "already_cached",
            "path": str(dest),
            "size_bytes": dest.stat().st_size,
        }
    dest.parent.mkdir(parents=True, exist_ok=True)
    temporary = dest.with_name(
        f".{dest.name}.{uuid4().hex}.tmp"
    )
    getter = http_get_fn or _default_http_get
    try:
        getter(url, temporary)
        size = temporary.stat().st_size if temporary.is_file() else 0
        if size <= 1_000_000:
            return {
                "ok": False,
                "status": "download_invalid",
                "error_code": "matte_download_invalid",
                "path": str(dest),
                "size_bytes": size,
            }
        if expected_sha:
            digest = _sha256_file(temporary)
            if digest != expected_sha:
                return {
                    "ok": False,
                    "status": "download_invalid",
                    "error_code": "matte_sha256_mismatch",
                    "path": str(dest),
                    "size_bytes": size,
                }
        os.replace(temporary, dest)
    except (OSError, http.client.HTTPException, ValueError) as exc:
        message = str(exc)
        if "matte_invalid_redirect" in message:
            error_code = "matte_invalid_redirect"
        elif "matte_download_too_large" in message:
            error_code = "matte_download_too_large"
        else:
            error_code = "matte_download_failed"
        return {
            "ok": False,
            "status": "download_failed",
            "error_code": error_code,
            "error": message,
            "path": str(dest),
        }
    finally:
        temporary.unlink(missing_ok=True)
    return {
        "ok": True,
        "status": "downloaded",
        "path": str(dest),
        "size_bytes": dest.stat().st_size,
    }


def assets_status(root: Path | None = None) -> dict[str, Any]:
    """Report approved-media counts and matte cache state."""
    base = Path(root).expanduser() if root else _approved_root()
    counts: dict[str, int] = {}
    for kind in _APPROVED_KINDS:
        folder = base / kind
        count = 0
        if folder.is_dir():
            for path in folder.rglob("*"):
                if (
                    not path.is_file()
                    or path.name.startswith(".")
                    or path.suffix.casefold() == ".txt"
                ):
                    continue
                try:
                    size = path.stat().st_size
                except OSError:
                    continue
                if size > 0:
                    count += 1
        counts[kind] = count
    matte = matte_cache_path()
    matte_cached = matte.is_file()
    matte_size = 0
    if matte_cached:
        try:
            matte_size = matte.stat().st_size
        except OSError:
            matte_cached = False
            matte_size = 0
    return {
        "ok": True,
        "approved_root": str(base),
        "approved_counts": counts,
        "matte": {
            "path": str(matte),
            "cached": matte_cached,
            "size_bytes": matte_size,
        },
    }


def _default_open_dir(path: Path) -> None:
    """Open a folder in the OS file manager (best-effort)."""
    if sys.platform == "win32":
        os.startfile(path)  # noqa: S606 - opt-in local folder open
        return
    opener_name = "open" if sys.platform == "darwin" else "xdg-open"
    opener = shutil.which(opener_name)
    if not opener:
        return
    subprocess.Popen(
        [opener, str(path)],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )


def main(
    argv: list[str] | None = None,
    *,
    open_dir_fn: Callable[[Path], Any] | None = None,
) -> int:
    parser = argparse.ArgumentParser(prog="fetch_assets")
    parser.add_argument(
        "--init-approved",
        action="store_true",
        help="create ~/.vf-studio/approved/{sfx,music,broll}",
    )
    parser.add_argument(
        "--fetch-matte",
        action="store_true",
        help="download u2net_human_seg.onnx explicitly",
    )
    parser.add_argument(
        "--status",
        action="store_true",
        help="show approved counts and matte cache status",
    )
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--approved-root", default="")
    parser.add_argument(
        "--open-folder",
        action="store_true",
        help="open the approved-media folder in the file manager",
    )
    parser.add_argument(
        "--no-open",
        action="store_true",
        help="never open the file manager",
    )
    args = parser.parse_args(argv)
    root = (
        Path(args.approved_root).expanduser()
        if args.approved_root
        else None
    )
    explicit = bool(
        args.init_approved or args.fetch_matte or args.status
    )
    should_open = (
        (not explicit or args.open_folder) and not args.no_open
    )
    if args.init_approved:
        payload = init_approved(root)
    elif args.fetch_matte:
        payload = fetch_matte(force=bool(args.force))
    elif args.status:
        payload = assets_status(root)
    else:
        # No flags: create the three approved roots, show status.
        init_payload = init_approved(root)
        payload = assets_status(root)
        payload["init"] = init_payload
    try:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        if should_open and payload.get("ok"):
            target = (
                Path(root).expanduser()
                if root is not None
                else _approved_root()
            )
            (open_dir_fn or _default_open_dir)(target)
    except BrokenPipeError:
        return 0
    return 0 if payload.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
