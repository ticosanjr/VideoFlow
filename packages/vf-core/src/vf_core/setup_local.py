"""Prepare a local vf-core workspace without touching global config."""

from __future__ import annotations

import argparse
import codecs
import json
import os
import re
import shutil
import sys
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from . import __version__
from .contracts import write_json_atomic
from .workspace import write_text_atomic


class SetupError(RuntimeError):
    """Raised when the local vf-core workspace cannot be prepared."""


def _global_config_dir() -> Path:
    return (Path.home() / ".config" / "opencode").resolve()


def _guide_text() -> str:
    return """# vf-core — guia local

Esta pasta foi preparada para usar o `vf-core` de forma isolada.

## Estrutura

- `work/` — arquivos de trabalho e transcrições geradas
- `output/` — revisões e HTMLs de conferência
- `vf_core.json` — metadados desta pasta
- `VF_CORE_GUIDE.md` — este guia

## Comandos

```bash
vf-core health
vf-core check-transcript video.mp4 --transcript caminho/edited_transcript.json
```

O `vf-core` não registra MCP global e não altera `~/.config/opencode/`.
"""


def _default_global_config_dirs() -> list[Path]:
    roots: list[Path] = [(Path.home() / ".config" / "opencode").resolve()]
    for env_name in ("XDG_CONFIG_HOME", "APPDATA", "LOCALAPPDATA"):
        raw = os.environ.get(env_name, "").strip()
        if raw:
            roots.append((Path(raw).expanduser() / "opencode").resolve())
    deduped: list[Path] = []
    for root in roots:
        if root not in deduped:
            deduped.append(root)
    return deduped


def _is_global_config_path(
    target: Path,
    global_dirs: Sequence[Path],
) -> bool:
    resolved = Path(target).expanduser().resolve()
    resolved_key = os.path.normcase(str(resolved))
    for global_dir in global_dirs:
        global_key = os.path.normcase(
            str(Path(global_dir).expanduser().resolve())
        )
        if resolved_key == global_key or resolved_key.startswith(
            global_key + os.sep
        ):
            return True
    return False


def default_global_config_dirs() -> list[Path]:
    """Global OpenCode config dirs that must never be written to."""
    return _default_global_config_dirs()


def find_package_project_root(
    module_file: str | Path,
    package_name: str,
) -> Path | None:
    """Walk up from ``module_file`` to the dir owning ``package_name``.

    Matches the first ancestor (closest first) whose
    ``pyproject.toml`` declares ``name = "<package_name>"``.
    """
    name_re = re.compile(
        r'^name\s*=\s*"' + re.escape(str(package_name)) + r'"',
        re.MULTILINE,
    )
    for parent in Path(module_file).expanduser().resolve().parents:
        pyproject = parent / "pyproject.toml"
        if not pyproject.is_file():
            continue
        try:
            text = pyproject.read_text(encoding="utf-8")
        except OSError:
            continue
        if name_re.search(text):
            return parent
    return None


def build_mcp_uv_command(
    project_root: Path | None,
    entry_point: str,
    *,
    extras: Sequence[str] = (),
) -> list[str]:
    """Build the MCP launch command (uv project or module fallback).

    ``entry_point`` is the console script (e.g. ``vf-motion-mcp``);
    the fallback derives the ``<pkg>.mcp_server`` module from it.
    """
    if not str(entry_point or "").strip():
        raise SetupError("invalid_entry_point")
    if project_root is not None and shutil.which("uv") is not None:
        command = ["uv", "run", "--project", str(project_root)]
        for extra in extras:
            command.extend(["--extra", str(extra)])
        command.append(str(entry_point))
        return command
    entry = str(entry_point)
    if "." in entry and not entry.endswith("-mcp"):
        module = entry
    else:
        base = entry[: -len("-mcp")] if entry.endswith("-mcp") else entry
        module = base.replace("-", "_") + ".mcp_server"
    return [str(Path(sys.executable).resolve()), "-m", module]


def find_package_guide(module_file: str | Path) -> Path:
    """Locate a package ``AGENTS.md`` guide from its module file."""
    start = Path(module_file).expanduser().resolve()
    if len(start.parents) > 2:
        repository_guide = start.parents[2] / "AGENTS.md"
        if repository_guide.is_file():
            return repository_guide
    packaged_guide = start.parent / "AGENTS.md"
    if packaged_guide.is_file():
        return packaged_guide
    raise SetupError("AGENTS.md not found; reinstall the package with its package data")


def _read_mcp_config(path: Path) -> tuple[dict[str, Any], bool]:
    """Read opencode.json preserving whether a UTF-8 BOM was present."""
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise SetupError(f"cannot read {path}: {exc}") from exc
    had_bom = raw.startswith(codecs.BOM_UTF8)
    try:
        payload = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise SetupError(f"invalid JSON in {path}: {exc}") from exc
    if not isinstance(payload, dict):
        raise SetupError(f"{path} must contain a JSON object")
    return payload, had_bom


def register_mcp_package(
    target_dir: str | Path,
    *,
    create: bool = False,
    self_check: bool = True,
    server_name: str,
    version: str,
    global_config_dirs_fn: Callable[[], list[Path]] | None = None,
    mcp_command_fn: Callable[[], list[str]] | None = None,
    guide_source_fn: Callable[[], Path] | None = None,
    run_self_check_fn: Callable[[], Any] | None = None,
    guide_filename: str | None = None,
    preserve_bom: bool = True,
) -> dict[str, Any]:
    """Register one MCP server in a local OpenCode workspace (DRY core).

    Mirrors the per-package ``setup_local.run`` contract: refuses
    global config dirs, backs up ``opencode.json`` before writing,
    preserves other servers/environment, injects UTF-8 env vars,
    preserves BOM when present, and never overwrites an existing
    ``AGENTS.md`` (writes the package guide instead).
    """
    if not str(target_dir or "").strip():
        raise SetupError("invalid_target_dir")
    target = Path(target_dir).expanduser().resolve()
    global_dirs = (
        global_config_dirs_fn()
        if global_config_dirs_fn is not None
        else _default_global_config_dirs()
    )
    if _is_global_config_path(target, global_dirs):
        raise SetupError("global_config_forbidden")
    if target.exists() and not target.is_dir():
        raise SetupError(f"target is not a directory: {target}")
    if not target.exists():
        if not create:
            raise SetupError(f"target directory does not exist: {target}")
        target.mkdir(parents=True, exist_ok=True)
    if mcp_command_fn is None:
        raise SetupError("mcp_command_fn is required")

    config_path = target / "opencode.json"
    backup_path = target / "opencode.json.bak"
    warnings: list[str] = []
    backup: str | None = None
    had_bom = False
    if config_path.is_file():
        payload, had_bom = _read_mcp_config(config_path)
        mcp_config = payload.get("mcp")
        if mcp_config is None:
            mcp_config = {}
            payload["mcp"] = mcp_config
        if not isinstance(mcp_config, dict):
            raise SetupError(f"mcp in {config_path} must be a JSON object")
        try:
            backup_content = config_path.read_text(encoding="utf-8-sig")
            write_text_atomic(
                backup_path,
                backup_content,
                encoding="utf-8-sig" if had_bom else "utf-8",
            )
        except OSError as exc:
            raise SetupError(f"cannot write {backup_path}: {exc}") from exc
        backup = str(backup_path.resolve())
    else:
        payload = {"$schema": "https://opencode.ai/config.json", "mcp": {}}
        mcp_config = payload["mcp"]

    existing = mcp_config.get(server_name)
    entry: dict[str, Any] = dict(existing) if isinstance(existing, dict) else {}
    environment = entry.get("environment")
    environment = dict(environment) if isinstance(environment, dict) else {}
    environment["PYTHONUTF8"] = "1"
    environment["PYTHONIOENCODING"] = "utf-8"
    entry.update(
        {
            "type": "local",
            "command": mcp_command_fn(),
            "enabled": True,
            "environment": environment,
        }
    )
    mcp_config[server_name] = entry
    try:
        write_text_atomic(
            config_path,
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8-sig" if had_bom and preserve_bom else "utf-8",
        )
    except OSError as exc:
        raise SetupError(f"cannot write {config_path}: {exc}") from exc

    if guide_source_fn is None:
        raise SetupError("guide_source_fn is required")
    guide_source = guide_source_fn()
    try:
        guide_content = guide_source.read_text(encoding="utf-8")
    except OSError as exc:
        raise SetupError(f"cannot read {guide_source}: {exc}") from exc
    upper_name = server_name.replace("-", "_").upper()
    short_name = upper_name.removeprefix("VF_") if upper_name.startswith("VF_") else upper_name
    guide_name = guide_filename or f"VF_{short_name}_GUIDE.md"
    agents_path = target / "AGENTS.md"
    guide_path = target / guide_name
    agents_created: str | None = None
    guide_created: str | None = None
    if not agents_path.exists():
        try:
            write_text_atomic(agents_path, guide_content)
        except OSError as exc:
            raise SetupError(f"cannot write {agents_path}: {exc}") from exc
        agents_created = str(agents_path.resolve())
    else:
        try:
            write_text_atomic(guide_path, guide_content)
        except OSError as exc:
            raise SetupError(f"cannot write {guide_path}: {exc}") from exc
        guide_created = str(guide_path.resolve())
        warnings.append(
            f"AGENTS.md already exists; wrote {guide_name} instead "
            "(the existing AGENTS.md was not modified)."
        )

    check = run_self_check_fn() if self_check and run_self_check_fn is not None else None
    guide_key = f"{server_name.replace('-', '_')}_guide"
    return {
        "ok": True,
        "version": version,
        "target_dir": str(target),
        "opencode_json": str(config_path.resolve()),
        "backup": backup,
        "agents_md": agents_created,
        guide_key: guide_created,
        "mcp": {server_name: mcp_config[server_name]},
        "warnings": warnings,
        "self_check": check,
    }


def _mcp_setup_cli_impl(
    argv: list[str] | None = None,
    *,
    prog: str,
    register_fn: Callable[..., dict[str, Any]],
) -> int:
    parser = argparse.ArgumentParser(prog=prog)
    parser.add_argument("target_dir", help="local OpenCode project directory")
    parser.add_argument(
        "--create",
        action="store_true",
        help="create the target directory if it does not exist",
    )
    parser.add_argument(
        "--no-self-check",
        action="store_true",
        help="skip the package self-check",
    )
    args = parser.parse_args(argv)
    display = prog.removesuffix("-setup-local")
    try:
        summary = register_fn(
            args.target_dir,
            create=args.create,
            self_check=not args.no_self_check,
        )
    except BrokenPipeError:
        return 0
    except Exception as exc:  # noqa: BLE001 - CLI reports, never raises
        print(f"{display} setup failed: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    for warning in summary.get("warnings") or []:
        print(f"WARNING: {warning}", file=sys.stderr)
    return 0


def mcp_setup_cli(
    argv: list[str] | None = None,
    *,
    prog: str,
    register_fn: Callable[..., dict[str, Any]],
) -> int:
    """Shared argparse CLI for per-package setup_local wrappers."""
    try:
        return _mcp_setup_cli_impl(
            argv,
            prog=prog,
            register_fn=register_fn,
        )
    except BrokenPipeError:
        return 0


def run(target_dir: str | Path, *, create: bool = False) -> dict[str, Any]:
    if not str(target_dir or "").strip():
        raise SetupError("invalid_target_dir")
    target = Path(target_dir).expanduser().resolve()
    if _is_global_config_path(target, _default_global_config_dirs()):
        raise SetupError(
            "global_config_forbidden: refusing to prepare the global "
            "OpenCode config directory; choose a local project directory instead"
        )
    if target.exists() and not target.is_dir():
        raise SetupError(f"target is not a directory: {target}")
    if not target.exists():
        if not create:
            raise SetupError(
                f"target directory does not exist: {target}; create it first or pass --create"
            )
        target.mkdir(parents=True, exist_ok=True)

    work_dir = target / "work"
    output_dir = target / "output"
    work_dir.mkdir(exist_ok=True)
    output_dir.mkdir(exist_ok=True)
    config_path = target / "vf_core.json"
    payload = {
        "schema_version": 1,
        "tool": "vf-core",
        "version": __version__,
        "project_dir": str(target),
        "work_dir": str(work_dir),
        "output_dir": str(output_dir),
        "created_at_utc": datetime.now(UTC).isoformat(),
    }
    try:
        write_json_atomic(config_path, payload)
    except OSError as exc:
        raise SetupError(f"cannot write {config_path}: {exc}") from exc
    guide_path = target / "VF_CORE_GUIDE.md"
    if not guide_path.exists():
        try:
            write_text_atomic(guide_path, _guide_text(), encoding="utf-8")
        except OSError as exc:
            raise SetupError(f"cannot write {guide_path}: {exc}") from exc
    return {
        "ok": True,
        "version": __version__,
        "target_dir": str(target),
        "config": str(config_path.resolve()),
        "work_dir": str(work_dir.resolve()),
        "output_dir": str(output_dir.resolve()),
        "guide": str(guide_path.resolve()),
    }


def _main_impl(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="vf-core-setup-local")
    parser.add_argument("target_dir", help="local vf-core workspace directory")
    parser.add_argument(
        "--create",
        action="store_true",
        help="create the target directory if it does not exist",
    )
    args = parser.parse_args(argv)
    try:
        summary = run(args.target_dir, create=args.create)
    except BrokenPipeError:
        return 0
    except Exception as exc:
        print(f"vf-core setup failed: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


def main(argv: list[str] | None = None) -> int:
    try:
        return _main_impl(argv)
    except BrokenPipeError:
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
