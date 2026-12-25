This file is a merged representation of a subset of the codebase, containing specifically included files and files not matching ignore patterns, combined into a single document by Repomix.

# File Summary

## Purpose
This file contains a packed representation of a subset of the repository's contents that is considered the most important context.
It is designed to be easily consumable by AI systems for analysis, code review,
or other automated processes.

## File Format
The content is organized as follows:
1. This summary section
2. Repository information
3. Directory structure
4. Repository files (if enabled)
5. Multiple file entries, each consisting of:
  a. A header with the file path (## File: path/to/file)
  b. The full contents of the file in a code block

## Usage Guidelines
- This file should be treated as read-only. Any changes should be made to the
  original repository files, not this packed version.
- When processing this file, use the file path to distinguish
  between different files in the repository.
- Be aware that this file may contain sensitive information. Handle it with
  the same level of security as you would the original repository.
- Pay special attention to the Repository Description. These contain important context and guidelines specific to this project.

## Notes
- Some files may have been excluded based on .gitignore rules and Repomix's configuration
- Binary files are not included in this packed representation. Please refer to the Repository Structure section for a complete list of file paths, including binary files
- Only files matching these patterns are included: instalar_videoflow.bat, preparar_pasta_videoflow.bat, videoflow.bat, tools/vf_studio_setup.py, tools/configure_apis.py, scripts/run_tests.py, mcp_registry.json, pyproject.toml, packages/*/pyproject.toml, packages/*/src/*/setup_local.py
- Files matching these patterns are excluded: Legado/**, TesteRapido/**, releases/**, dist/**, .venv/**, .git/**, data/**, **/__pycache__/**, **/.pytest_cache/**, **/.ruff_cache/**, **/.mypy_cache/**, **/*.pyc, .env, **/.env, **/.env*, **/*.pem, **/*.key, **/*.db, **/*.sqlite
- Files matching patterns in .gitignore are excluded
- Files matching default ignore patterns are excluded
- Files are sorted by Git change count (files with more changes are at the bottom)

# User Provided Header
# VideoFlow Studio — instaladores e processo de instalação (v1.0.15)

# Directory Structure
````
packages/
  vf-audio/
    src/
      vf_audio/
        setup_local.py
    pyproject.toml
  vf-broll/
    src/
      vf_broll/
        setup_local.py
    pyproject.toml
  vf-captions/
    src/
      vf_captions/
        setup_local.py
    pyproject.toml
  vf-core/
    src/
      vf_core/
        setup_local.py
    pyproject.toml
  vf-cut/
    src/
      vf_cut/
        setup_local.py
    pyproject.toml
  vf-decup/
    src/
      vf_decup/
        setup_local.py
    pyproject.toml
  vf-mograph/
    src/
      vf_mograph/
        setup_local.py
    pyproject.toml
  vf-orchestrator/
    pyproject.toml
  vf-planner/
    pyproject.toml
  vf-shorts/
    src/
      vf_shorts/
        setup_local.py
    pyproject.toml
  vf-vault/
    pyproject.toml
scripts/
  run_tests.py
tools/
  configure_apis.py
  vf_studio_setup.py
instalar_videoflow.bat
mcp_registry.json
preparar_pasta_videoflow.bat
pyproject.toml
videoflow.bat
````

# Files

## File: packages/vf-audio/src/vf_audio/setup_local.py
````python
"""Register vf-audio in a local OpenCode workspace, never globally."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from vf_core.setup_local import (
    SetupError,
    build_mcp_uv_command,
    default_global_config_dirs,
    find_package_guide,
    find_package_project_root,
    mcp_setup_cli,
    register_mcp_package,
)

from . import __version__
from .mcp_server import run_self_check

__all__ = [
    "SetupError",
    "main",
    "run",
    "run_self_check",
]

_SERVER_NAME = "vf-audio"
_GUIDE_FILENAME = "VF_AUDIO_GUIDE.md"


def _global_config_dirs() -> list[Path]:
    return default_global_config_dirs()


def _project_root() -> Path | None:
    return find_package_project_root(Path(__file__), "vf-audio")


def _mcp_command() -> list[str]:
    return build_mcp_uv_command(_project_root(), "vf-audio-mcp")


def _guide_source() -> Path:
    return find_package_guide(Path(__file__))


def run(
    target_dir: str | Path,
    *,
    create: bool = False,
    self_check: bool = True,
) -> dict[str, Any]:
    """Register the vf-audio MCP server in ``target_dir/opencode.json``."""
    return register_mcp_package(
        target_dir,
        create=create,
        self_check=self_check,
        server_name=_SERVER_NAME,
        version=__version__,
        global_config_dirs_fn=_global_config_dirs,
        mcp_command_fn=_mcp_command,
        guide_source_fn=_guide_source,
        run_self_check_fn=run_self_check,
        guide_filename=_GUIDE_FILENAME,
        preserve_bom=False,
    )


def main(argv: list[str] | None = None) -> int:
    return mcp_setup_cli(
        argv,
        prog=f"{_SERVER_NAME}-setup-local",
        register_fn=run,
    )


if __name__ == "__main__":
    raise SystemExit(main())
````

## File: packages/vf-broll/src/vf_broll/setup_local.py
````python
"""Register vf-broll in a local OpenCode workspace, never globally."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from vf_core.setup_local import (
    SetupError,
    build_mcp_uv_command,
    default_global_config_dirs,
    find_package_guide,
    find_package_project_root,
    mcp_setup_cli,
    register_mcp_package,
)

from . import __version__
from .mcp_server import run_self_check

__all__ = [
    "SetupError",
    "main",
    "run",
    "run_self_check",
]

_SERVER_NAME = "vf-broll"
_GUIDE_FILENAME = "VF_BROLL_GUIDE.md"


def _global_config_dirs() -> list[Path]:
    return default_global_config_dirs()


def _project_root() -> Path | None:
    return find_package_project_root(Path(__file__), "vf-broll")


def _mcp_command() -> list[str]:
    return build_mcp_uv_command(_project_root(), "vf-broll-mcp")


def _guide_source() -> Path:
    return find_package_guide(Path(__file__))


def run(
    target_dir: str | Path,
    *,
    create: bool = False,
    self_check: bool = True,
) -> dict[str, Any]:
    """Register the vf-broll MCP server in ``target_dir/opencode.json``."""
    return register_mcp_package(
        target_dir,
        create=create,
        self_check=self_check,
        server_name=_SERVER_NAME,
        version=__version__,
        global_config_dirs_fn=_global_config_dirs,
        mcp_command_fn=_mcp_command,
        guide_source_fn=_guide_source,
        run_self_check_fn=run_self_check,
        guide_filename=_GUIDE_FILENAME,
        preserve_bom=False,
    )


def main(argv: list[str] | None = None) -> int:
    return mcp_setup_cli(
        argv,
        prog=f"{_SERVER_NAME}-setup-local",
        register_fn=run,
    )


if __name__ == "__main__":
    raise SystemExit(main())
````

## File: packages/vf-captions/src/vf_captions/setup_local.py
````python
"""Register vf-captions in a local OpenCode workspace, never globally."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from vf_core.setup_local import (
    SetupError,
    build_mcp_uv_command,
    default_global_config_dirs,
    find_package_guide,
    find_package_project_root,
    mcp_setup_cli,
    register_mcp_package,
)

from . import __version__
from .mcp_server import run_self_check

__all__ = [
    "SetupError",
    "main",
    "run",
    "run_self_check",
]

_SERVER_NAME = "vf-captions"
_GUIDE_FILENAME = "VF_CAPTIONS_GUIDE.md"


def _global_config_dirs() -> list[Path]:
    return default_global_config_dirs()


def _project_root() -> Path | None:
    return find_package_project_root(Path(__file__), "vf-captions")


def _mcp_command() -> list[str]:
    return build_mcp_uv_command(_project_root(), "vf-captions-mcp")


def _guide_source() -> Path:
    return find_package_guide(Path(__file__))


def run(
    target_dir: str | Path,
    *,
    create: bool = False,
    self_check: bool = True,
) -> dict[str, Any]:
    """Register the vf-captions MCP server in ``target_dir/opencode.json``."""
    return register_mcp_package(
        target_dir,
        create=create,
        self_check=self_check,
        server_name=_SERVER_NAME,
        version=__version__,
        global_config_dirs_fn=_global_config_dirs,
        mcp_command_fn=_mcp_command,
        guide_source_fn=_guide_source,
        run_self_check_fn=run_self_check,
        guide_filename=_GUIDE_FILENAME,
        preserve_bom=False,
    )


def main(argv: list[str] | None = None) -> int:
    return mcp_setup_cli(
        argv,
        prog=f"{_SERVER_NAME}-setup-local",
        register_fn=run,
    )


if __name__ == "__main__":
    raise SystemExit(main())
````

## File: packages/vf-core/src/vf_core/setup_local.py
````python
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
    roots = [(Path.home() / ".config" / "opencode").resolve()]
    appdata = os.environ.get("APPDATA")
    if appdata:
        roots.append((Path(appdata) / "opencode").resolve())
    return roots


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
    target = Path(target_dir).expanduser().resolve()
    global_dirs = (
        global_config_dirs_fn()
        if global_config_dirs_fn is not None
        else _default_global_config_dirs()
    )
    for global_dir in global_dirs:
        resolved_global = Path(global_dir).resolve()
        if target == resolved_global or resolved_global in target.parents:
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
        shutil.copy2(config_path, backup_path)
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
    write_text_atomic(
        config_path,
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8-sig" if had_bom and preserve_bom else "utf-8",
    )

    if guide_source_fn is None:
        raise SetupError("guide_source_fn is required")
    guide_source = guide_source_fn()
    upper_name = server_name.replace("-", "_").upper()
    short_name = upper_name.removeprefix("VF_") if upper_name.startswith("VF_") else upper_name
    guide_name = guide_filename or f"VF_{short_name}_GUIDE.md"
    agents_path = target / "AGENTS.md"
    guide_path = target / guide_name
    agents_created: str | None = None
    guide_created: str | None = None
    if not agents_path.exists():
        shutil.copyfile(guide_source, agents_path)
        agents_created = str(agents_path.resolve())
    else:
        shutil.copyfile(guide_source, guide_path)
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


def mcp_setup_cli(
    argv: list[str] | None = None,
    *,
    prog: str,
    register_fn: Callable[..., dict[str, Any]],
) -> int:
    """Shared argparse CLI for per-package setup_local wrappers."""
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
    except Exception as exc:  # noqa: BLE001 - CLI reports, never raises
        print(f"{display} setup failed: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    for warning in summary.get("warnings") or []:
        print(f"WARNING: {warning}", file=sys.stderr)
    return 0


def run(target_dir: str | Path, *, create: bool = False) -> dict[str, Any]:
    target = Path(target_dir).expanduser().resolve()
    global_dir = _global_config_dir()
    if target == global_dir or global_dir in target.parents:
        raise SetupError(
            "refusing to prepare the global OpenCode config directory; "
            "choose a local project directory instead"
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
    write_json_atomic(config_path, payload)
    guide_path = target / "VF_CORE_GUIDE.md"
    if not guide_path.exists():
        guide_path.write_text(_guide_text(), encoding="utf-8")
    return {
        "ok": True,
        "version": __version__,
        "target_dir": str(target),
        "config": str(config_path.resolve()),
        "work_dir": str(work_dir.resolve()),
        "output_dir": str(output_dir.resolve()),
        "guide": str(guide_path.resolve()),
    }


def main(argv: list[str] | None = None) -> int:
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
    except Exception as exc:
        print(f"vf-core setup failed: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
````

## File: packages/vf-cut/src/vf_cut/setup_local.py
````python
"""Register vf-cut in a local OpenCode workspace, never in the global config."""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from pathlib import Path
from typing import Any

from vf_core.setup_local import SetupError as _CoreSetupError
from vf_core.setup_local import default_global_config_dirs, register_mcp_package

from . import __version__
from .mcp_server import run_self_check


class SetupError(RuntimeError):
    """Raised when local workspace registration cannot proceed safely."""


def _project_root() -> Path | None:
    """Return the source checkout root when vf-cut runs from a project."""
    for parent in Path(__file__).resolve().parents:
        pyproject = parent / "pyproject.toml"
        if not pyproject.is_file():
            continue
        try:
            text = pyproject.read_text(encoding="utf-8")
        except OSError:
            continue
        if re.search(r'^name\s*=\s*"vf-cut"', text, re.MULTILINE):
            return parent
    return None


def _uv_available() -> bool:
    return shutil.which("uv") is not None


def _mcp_command() -> list[str]:
    project_root = _project_root()
    if project_root is not None and _uv_available():
        return [
            "uv",
            "run",
            "--extra",
            "align",
            "--project",
            str(project_root),
            "vf-cut-mcp",
        ]
    return [
        str(Path(sys.executable).resolve()),
        "-m",
        "vf_cut.mcp_server",
    ]


def _guide_source() -> Path:
    repository_guide = Path(__file__).resolve().parents[2] / "AGENTS.md"
    if repository_guide.is_file():
        return repository_guide
    packaged_guide = Path(__file__).resolve().parent / "AGENTS.md"
    if packaged_guide.is_file():
        return packaged_guide
    raise SetupError("AGENTS.md not found; reinstall vf-cut with its package data")


def run(
    target_dir: str | Path,
    *,
    create: bool = False,
    self_check: bool = True,
) -> dict[str, Any]:
    """Register the vf-cut MCP server in ``target_dir/opencode.json``.

    Delegates the shared registration mechanics to
    ``vf_core.setup_local.register_mcp_package`` (global-config
    refusal, backup, BOM preservation, guide handling), keeping
    the vf-cut public contract (``vf_cut_guide`` key, command and
    self-check) intact.
    """
    target = Path(target_dir).expanduser().resolve()
    if not create and not target.exists():
        raise SetupError(
            f"target directory does not exist: {target}; "
            "create it first or pass --create"
        )
    try:
        return register_mcp_package(
            target_dir,
            create=create,
            self_check=self_check,
            server_name="vf-cut",
            version=__version__,
            global_config_dirs_fn=default_global_config_dirs,
            mcp_command_fn=_mcp_command,
            guide_source_fn=_guide_source,
            run_self_check_fn=run_self_check,
            guide_filename="VF_CUT_GUIDE.md",
            preserve_bom=False,
        )
    except _CoreSetupError as exc:
        raise SetupError(str(exc)) from exc

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="vf-cut-setup-local")
    parser.add_argument("target_dir", help="local OpenCode project directory")
    parser.add_argument(
        "--create",
        action="store_true",
        help="create the target directory if it does not exist",
    )
    parser.add_argument(
        "--no-self-check",
        action="store_true",
        help="skip FFmpeg/CUDA/NVENC self-check",
    )
    args = parser.parse_args(argv)

    try:
        summary = run(
            args.target_dir,
            create=args.create,
            self_check=not args.no_self_check,
        )
    except Exception as exc:
        print(f"vf-cut setup failed: {exc}", file=sys.stderr)
        return 1

    print(json.dumps(summary, ensure_ascii=False, indent=2))
    for warning in summary["warnings"]:
        print(f"WARNING: {warning}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
````

## File: packages/vf-decup/src/vf_decup/setup_local.py
````python
"""Register vf_decup in a local OpenCode workspace, never in the global config.

The ``align`` extra installs ``torch``, ``torchaudio`` (MMS-300M) and
``transformers``; ``_mcp_command`` launches the server with that extra.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from pathlib import Path
from typing import Any

from vf_core.setup_local import SetupError as _CoreSetupError
from vf_core.setup_local import default_global_config_dirs, register_mcp_package
from vf_core.workspace import write_text_atomic

from . import __version__
from .mcp_server import run_self_check

ALIGN_EXTRA = "align"

_TESTAR_VFDECUP_DESCRIPTION = (
    "Teste completo do vf_decup 0.5.0 (Word-Atomic) na pasta atual"
)
_TESTAR_VFDECUP_BODY = """# /testarVFDecup — teste completo do vf_decup 0.5.0

Execute um teste ponta a ponta do motor `vf_decup` 0.5.0 usando o MCP
`vf_decup` registrado nesta pasta. Trabalhe dentro da pasta atual e
mostre um relatório PASS/FAIL claro ao final.

O protocolo v2 (`decup_run`, `decup_review`, `decup_apply`) está disponível
com compatibilidade total com as tools `cut_*`, CLI e artefatos `vf_core`
para integração no `vf_studio`; o fluxo abaixo valida o protocolo clássico.

1. **Mídia de teste**: procure um vídeo/áudio na pasta atual ou em
   subpastas (`*.mp4`, `*.mkv`, `*.mov`, `*.webm`, `*.wav`, `*.mp3`,
   `*.m4a`). Se não houver, gere um MP4 sintético curto com FFmpeg
   (`testsrc2` + `sine`, 4 s) dentro de `.vf_decup_test/` e informe o
   caminho usado.
2. **Health**: rode `cut_health(work_dir=".vf_decup_test/work")` e
   confirme `ok`, `vad_ok`, `aligner.ok`, `aligner.probe.ok`,
   `aligner.probe.device_used` e `forward_ok`. Se falhar, pare e
   mostre `error_code` e `fix_hint`.
3. **Análise**: rode `cut_analyze(video_path=..., work_dir=".vf_decup_test/work",
   language="pt", glossary=[...], topic="...")`. Se precisar de glossário,
   rode antes `sample_only=True`, extraia 15–35 termos de `sample_text`
   e repita com `glossary=[...]`. Confirme `reused_from_shared_cache`,
   `clip_count`, `speech_clip_count`, `non_speech_clip_count` e
   `editorial_counts`.
4. **Transcript**: rode `cut_transcript(work_dir, compact=True)` e leia 100%
   dos blocos até `next_offset == null` e `read_progress.complete == true`
   (ou use `cut_transcript(offset=0, limit=40, overlap=5)`). Resuma as
   flags encontradas; cada clipe traz `w0`/`w1` e clipes flagrados trazem
   `word_ids_text`.
5. **Locate phrase**: rode `cut_locate_phrase` com uma palavra/frase do
   transcript e confirme `count >= 1` (ou reporte ausência sem falhar o
   teste se a mídia não tiver fala).
6. **Plano + micro-verify**: rode `cut_plan` com `dry_run=True` e depois
   `dry_run=False`, `verify_audio=True`, usando `word_gap_ms=35`,
   `sentence_gap_ms=95`, `min_cut_silence_ms=160`, `edge_guard_ms=15`
   (ou os parâmetros simples que o usuário pedir) e
   `auto_apply_safe_actions=True` se houver repetições residuais.
   Confira `profile_used`, `residual_repetitions`,
   `destructive_drop_warnings`, `broken_continuity_warnings`,
   `long_silent_gaps`, `risky_cuts_count`, `verify_passed` e
   `verify_summary`. Se houver pendências, tente corrigir com
   `update_mode="merge"`/`trim_clips`/`discard_ranges`; não exporte com
   `repetition_gate_passed == false` ou `verify_passed != true`.
7. **Export**: rode `cut_export(work_dir, output_dir=".vf_decup_test/output",
   targets=["kdenlive"], require_verify=True)`. Confirme `ok`, o
   `.kdenlive` final, a cópia de estágio e os artefatos em
   `_dados/state/` e `_relatorios/` (`job_state`, `base_timeline`,
   `edited_transcript`, `source_transcript`, `audio_envelope`,
   roteiro editado).
8. **Cache/status**: rode `cut_reuse_or_status` para a mídia testada e
   informe `hit`, `cache_dir` e `available_bases`.
9. **Relatório final**: mostre uma tabela PASS/FAIL por etapa, o
   `profile_used`, `verify_summary`, avisos, caminhos de saída e o
   comando para repetir. Não apague `.vf_decup_test/` sem pedido.
"""


class SetupError(RuntimeError):
    """Raised when local workspace registration cannot proceed safely."""


def _project_root() -> Path | None:
    """Return the source checkout root when vf_decup runs from a project."""
    for parent in Path(__file__).resolve().parents:
        pyproject = parent / "pyproject.toml"
        if not pyproject.is_file():
            continue
        try:
            text = pyproject.read_text(encoding="utf-8")
        except OSError:
            continue
        if re.search(r'^name\s*=\s*"vf_decup"', text, re.MULTILINE):
            return parent
    return None


def _uv_available() -> bool:
    return shutil.which("uv") is not None


def _cuda_tag_from_version(version: str) -> str:
    match = re.search(r"\+cu(\d+)", version)
    return match.group(1) if match else ""


def _expected_torch_cuda_tag(torch_module: Any) -> str:
    version_tag = _cuda_tag_from_version(str(getattr(torch_module, "__version__", "")))
    if version_tag:
        return version_tag
    version_info = getattr(torch_module, "version", None)
    cuda_version = str(getattr(version_info, "cuda", "") or "")
    return re.sub(r"[^0-9]", "", cuda_version)


def verify_align_runtime() -> dict[str, Any]:
    """Fail closed when torch/torchaudio CUDA builds diverge or MMS_FA is missing.

    A CUDA-enabled ``torch`` must be paired with a ``torchaudio`` wheel from the
    same PyTorch index; silently accepting a CPU-only wheel is forbidden.
    """
    try:
        import torch
    except Exception as exc:
        raise SetupError(
            "Extra align incompleto: torch nao instalado "
            f"({exc}). Rode uv sync --extra align."
        ) from exc
    try:
        import torchaudio
    except Exception as exc:
        raise SetupError(
            "Extra align incompleto: torchaudio nao instalado "
            f"({exc}). Rode uv sync --extra align."
        ) from exc

    try:
        cuda_available = bool(torch.cuda.is_available())
    except Exception as exc:
        raise SetupError(f"Falha ao consultar CUDA do torch: {exc}") from exc

    torch_version = str(getattr(torch, "__version__", ""))
    torchaudio_version = str(getattr(torchaudio, "__version__", ""))
    expected_tag = _expected_torch_cuda_tag(torch)
    torchaudio_tag = _cuda_tag_from_version(torchaudio_version)

    if cuda_available and (
        not torchaudio_tag or (expected_tag and torchaudio_tag != expected_tag)
    ):
        raise SetupError(
            "Mismatch de indice PyTorch/torchaudio: torch "
            f"{torch_version or 'desconhecido'} e torchaudio "
            f"{torchaudio_version or 'desconhecido'} com CUDA ativo. "
            "Instale o wheel torchaudio do mesmo indice CUDA (pytorch-cu128) "
            "com uv sync --extra align; wheel CPU nao e aceito com GPU NVIDIA."
        )
    if expected_tag and torchaudio_tag and expected_tag != torchaudio_tag:
        raise SetupError(
            "Mismatch de indice PyTorch/torchaudio: torch "
            f"{torch_version or 'desconhecido'} (cu{expected_tag}) e torchaudio "
            f"{torchaudio_version or 'desconhecido'} (cu{torchaudio_tag}). "
            "Rode uv sync --extra align com o mesmo indice."
        )

    pipelines = getattr(torchaudio, "pipelines", None)
    if getattr(pipelines, "MMS_FA", None) is None:
        raise SetupError(
            "torchaudio instalado sem torchaudio.pipelines.MMS_FA. "
            "Rode uv sync --extra align e confira o indice CUDA do PyTorch."
        )

    return {
        "ok": True,
        "torch": torch_version,
        "torchaudio": torchaudio_version,
        "cuda_available": cuda_available,
        "cuda_tag": expected_tag or torchaudio_tag,
        "mms_fa": True,
    }


def _mcp_command() -> list[str]:
    project_root = _project_root()
    if project_root is not None and _uv_available():
        return [
            "uv",
            "run",
            "--extra",
            ALIGN_EXTRA,
            "--project",
            str(project_root),
            "vf_decup-mcp",
        ]
    return [
        str(Path(sys.executable).resolve()),
        "-m",
        "vf_decup.mcp_server",
    ]


def _guide_source() -> Path:
    repository_guide = Path(__file__).resolve().parents[2] / "AGENTS.md"
    if repository_guide.is_file():
        return repository_guide
    packaged_guide = Path(__file__).resolve().parent / "AGENTS.md"
    if packaged_guide.is_file():
        return packaged_guide
    raise SetupError("AGENTS.md not found; reinstall vf_decup with its package data")


def _install_testar_command(target: Path) -> list[Path]:
    """Install the ``/testarVFDecup`` OpenCode command in the workspace."""
    text = (
        "---\n"
        f"description: {_TESTAR_VFDECUP_DESCRIPTION}\n"
        "---\n\n"
        f"{_TESTAR_VFDECUP_BODY}"
    )
    written: list[Path] = []
    for directory_name in ("commands", "command"):
        directory = target / ".opencode" / directory_name
        directory.mkdir(parents=True, exist_ok=True)
        destination = directory / "testarVFDecup.md"
        write_text_atomic(destination, text, encoding="utf-8")
        written.append(destination.resolve())
    return written


def run(
    target_dir: str | Path,
    *,
    create: bool = False,
    self_check: bool = True,
) -> dict[str, Any]:
    """Register the vf_decup MCP server in ``target_dir/opencode.json``.

    Delegates the shared registration mechanics to
    ``vf_core.setup_local.register_mcp_package`` (global-config
    refusal, backup, BOM preservation, guide handling), keeping
    the vf_decup public contract (``vf_decup_guide`` key, command and
    self-check) intact.
    """
    target = Path(target_dir).expanduser().resolve()
    if not create and not target.exists():
        raise SetupError(
            f"target directory does not exist: {target}; "
            "create it first or pass --create"
        )
    if self_check:
        verify_align_runtime()
    try:
        summary = register_mcp_package(
            target_dir,
            create=create,
            self_check=self_check,
            server_name="vf_decup",
            version=__version__,
            global_config_dirs_fn=default_global_config_dirs,
            mcp_command_fn=_mcp_command,
            guide_source_fn=_guide_source,
            run_self_check_fn=run_self_check,
            guide_filename="VF_DECUP_GUIDE.md",
            preserve_bom=False,
        )
        command_paths = _install_testar_command(target)
        summary["test_command"] = str(command_paths[0])
        summary["test_commands"] = [str(path) for path in command_paths]
        return summary
    except _CoreSetupError as exc:
        raise SetupError(str(exc)) from exc

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="vf_decup-setup-local")
    parser.add_argument("target_dir", nargs="?", help="local OpenCode project directory")
    parser.add_argument(
        "--create",
        action="store_true",
        help="create the target directory if it does not exist",
    )
    parser.add_argument(
        "--no-self-check",
        action="store_true",
        help="skip FFmpeg/CUDA/NVENC self-check",
    )
    parser.add_argument(
        "--check-align",
        action="store_true",
        help="only verify torch/torchaudio CUDA alignment and MMS_FA availability",
    )
    args = parser.parse_args(argv)

    if args.check_align:
        if args.target_dir is not None:
            parser.error("--check-align does not accept target_dir")
        try:
            result = verify_align_runtime()
        except SetupError as exc:
            print(f"vf_decup setup failed: {exc}", file=sys.stderr)
            return 1
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    if args.target_dir is None:
        parser.error("target_dir is required unless --check-align is used")

    try:
        summary = run(
            args.target_dir,
            create=args.create,
            self_check=not args.no_self_check,
        )
    except Exception as exc:
        print(f"vf_decup setup failed: {exc}", file=sys.stderr)
        return 1

    print(json.dumps(summary, ensure_ascii=False, indent=2))
    for warning in summary["warnings"]:
        print(f"WARNING: {warning}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
````

## File: packages/vf-mograph/src/vf_mograph/setup_local.py
````python
"""Register vf-mograph in a local OpenCode workspace, never globally."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from vf_core.setup_local import (
    SetupError,
    build_mcp_uv_command,
    default_global_config_dirs,
    find_package_guide,
    find_package_project_root,
    mcp_setup_cli,
    register_mcp_package,
)

from . import __version__
from .mcp_server import run_self_check

__all__ = [
    "SetupError",
    "main",
    "run",
    "run_self_check",
]

_SERVER_NAME = "vf-mograph"
_GUIDE_FILENAME = "VF_MOGRAPH_GUIDE.md"


def _global_config_dirs() -> list[Path]:
    return default_global_config_dirs()


def _project_root() -> Path | None:
    return find_package_project_root(Path(__file__), "vf-mograph")


def _mcp_command() -> list[str]:
    return build_mcp_uv_command(_project_root(), "vf-mograph-mcp")


def _guide_source() -> Path:
    return find_package_guide(Path(__file__))


def run(
    target_dir: str | Path,
    *,
    create: bool = False,
    self_check: bool = True,
) -> dict[str, Any]:
    """Register the vf-mograph MCP server in ``target_dir/opencode.json``."""
    return register_mcp_package(
        target_dir,
        create=create,
        self_check=self_check,
        server_name=_SERVER_NAME,
        version=__version__,
        global_config_dirs_fn=_global_config_dirs,
        mcp_command_fn=_mcp_command,
        guide_source_fn=_guide_source,
        run_self_check_fn=run_self_check,
        guide_filename=_GUIDE_FILENAME,
        preserve_bom=False,
    )


def main(argv: list[str] | None = None) -> int:
    return mcp_setup_cli(
        argv,
        prog=f"{_SERVER_NAME}-setup-local",
        register_fn=run,
    )


if __name__ == "__main__":
    raise SystemExit(main())
````

## File: packages/vf-shorts/src/vf_shorts/setup_local.py
````python
"""Register vf-shorts in a local OpenCode workspace, never globally."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from vf_core.setup_local import (
    SetupError,
    build_mcp_uv_command,
    default_global_config_dirs,
    find_package_guide,
    find_package_project_root,
    mcp_setup_cli,
    register_mcp_package,
)

from . import __version__
from .mcp_server import run_self_check

__all__ = [
    "SetupError",
    "main",
    "run",
    "run_self_check",
]

_SERVER_NAME = "vf-shorts"
_GUIDE_FILENAME = "VF_SHORTS_GUIDE.md"


def _global_config_dirs() -> list[Path]:
    return default_global_config_dirs()


def _project_root() -> Path | None:
    return find_package_project_root(Path(__file__), "vf-shorts")


def _mcp_command() -> list[str]:
    return build_mcp_uv_command(_project_root(), "vf-shorts-mcp")


def _guide_source() -> Path:
    return find_package_guide(Path(__file__))


def run(
    target_dir: str | Path,
    *,
    create: bool = False,
    self_check: bool = True,
) -> dict[str, Any]:
    """Register the vf-shorts MCP server in ``target_dir/opencode.json``."""
    return register_mcp_package(
        target_dir,
        create=create,
        self_check=self_check,
        server_name=_SERVER_NAME,
        version=__version__,
        global_config_dirs_fn=_global_config_dirs,
        mcp_command_fn=_mcp_command,
        guide_source_fn=_guide_source,
        run_self_check_fn=run_self_check,
        guide_filename=_GUIDE_FILENAME,
        preserve_bom=False,
    )


def main(argv: list[str] | None = None) -> int:
    return mcp_setup_cli(
        argv,
        prog=f"{_SERVER_NAME}-setup-local",
        register_fn=run,
    )


if __name__ == "__main__":
    raise SystemExit(main())
````

## File: packages/vf-audio/pyproject.toml
````toml
[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[project]
name = "vf-audio"
version = "1.19.0"
description = "Free music/SFX search, dialogue gain and ducking for VF Studio"
requires-python = ">=3.11"
dependencies = [
    "fastmcp>=2.12,<3",
    "httpx>=0.27",
    "numpy>=1.26",
    "pydantic>=2.8",
    "vf-core",
]

[dependency-groups]
dev = [
    "pytest>=8.3",
    "ruff>=0.8",
]

[project.scripts]
vf-audio = "vf_audio.cli:main"
vf-audio-mcp = "vf_audio.mcp_server:main"

[tool.uv.sources]
vf-core = { workspace = true }

[tool.hatch.build.targets.wheel]
packages = ["src/vf_audio"]

[tool.hatch.build.targets.wheel.force-include]
"AGENTS.md" = "vf_audio/AGENTS.md"

[tool.pytest.ini_options]
testpaths = ["tests"]
addopts = "-q"
markers = [
    "integration: tests that require melt or long media jobs",
    "smoke: fast critical-path smoke tier",
    "core: main functional core tier (non-extended/non-integration)",
    "extended: historical regression and WebUI extended tier",
    "ui: WebUI/UI tests",
]

[tool.ruff]
line-length = 100
target-version = "py311"
src = ["src", "tests"]

[tool.ruff.lint]
select = ["E", "F", "I", "UP", "B"]

[tool.ruff.lint.isort]
known-first-party = ["vf_audio"]
````

## File: packages/vf-broll/pyproject.toml
````toml
[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[project]
name = "vf-broll"
version = "1.20.0"
description = "Free B-roll search and Ken Burns Kdenlive projects for VF Studio"
requires-python = ">=3.11"
dependencies = [
    "fastmcp>=2.12,<3",
    "httpx>=0.27",
    "numpy>=1.26",
    "pillow>=10",
    "pydantic>=2.8",
    "vf-core",
]

[dependency-groups]
dev = [
    "pytest>=8.3",
    "ruff>=0.8",
]

[project.scripts]
vf-broll = "vf_broll.cli:main"
vf-broll-mcp = "vf_broll.mcp_server:main"

[tool.uv.sources]
vf-core = { workspace = true }

[tool.hatch.build.targets.wheel]
packages = ["src/vf_broll"]

[tool.hatch.build.targets.wheel.force-include]
"AGENTS.md" = "vf_broll/AGENTS.md"

[tool.pytest.ini_options]
testpaths = ["tests"]
addopts = "-q"
markers = [
    "integration: tests that require melt or long media jobs",
    "smoke: fast critical-path smoke tier",
    "core: main functional core tier (non-extended/non-integration)",
    "extended: historical regression and WebUI extended tier",
    "ui: WebUI/UI tests",
]

[tool.ruff]
line-length = 100
target-version = "py311"
src = ["src", "tests"]

[tool.ruff.lint]
select = ["E", "F", "I", "UP", "B"]

[tool.ruff.lint.isort]
known-first-party = ["vf_broll"]
````

## File: packages/vf-captions/pyproject.toml
````toml
[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[project]
name = "vf-captions"
version = "1.19.0"
description = "Kdenlive-native selective karaoke captions for VF Studio"
requires-python = ">=3.11"
dependencies = [
    "fastmcp>=2.12,<3",
    "numpy>=1.26",
    "pydantic>=2.8",
    "vf-core",
]

[project.optional-dependencies]
asr = ["vf-core[asr]"]
align = [
    "torch>=2.5",
    "transformers>=4.48",
]

[dependency-groups]
dev = [
    "pytest>=8.3",
    "ruff>=0.8",
]

[project.scripts]
vf-captions = "vf_captions.cli:main"
vf-captions-mcp = "vf_captions.mcp_server:main"

[[tool.uv.index]]
name = "pytorch-cu128"
url = "https://download.pytorch.org/whl/cu128"
explicit = true

[tool.uv.sources]
torch = { index = "pytorch-cu128" }
vf-core = { workspace = true }

[tool.hatch.build.targets.wheel]
packages = ["src/vf_captions"]

[tool.hatch.build.targets.wheel.force-include]
"AGENTS.md" = "vf_captions/AGENTS.md"

[tool.pytest.ini_options]
testpaths = ["tests"]
addopts = "-q"
markers = [
    "integration: tests that require melt or long media jobs",
    "smoke: fast critical-path smoke tier",
    "core: main functional core tier (non-extended/non-integration)",
    "extended: historical regression and WebUI extended tier",
    "ui: WebUI/UI tests",
]

[tool.ruff]
line-length = 100
target-version = "py311"
src = ["src", "tests"]

[tool.ruff.lint]
select = ["E", "F", "I", "UP", "B"]

[tool.ruff.lint.isort]
known-first-party = ["vf_captions"]
````

## File: packages/vf-core/pyproject.toml
````toml
[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[project]
name = "vf-core"
version = "2.0.0"
description = "Shared media, transcript and review primitives for VF tools"
readme = "README.md"
requires-python = ">=3.11"
dependencies = [
    "numpy>=1.26",
    "pillow>=10",
    "pydantic>=2.8",
]

[project.optional-dependencies]
asr = ["faster-whisper>=1.1"]
vision = ["opencv-python-headless>=4.10,<5"]

[dependency-groups]
dev = [
    "pytest>=8.3",
    "ruff>=0.8",
]

[project.scripts]
vf-core = "vf_core.cli:main"

[tool.hatch.build.targets.wheel]
packages = ["src/vf_core"]

[tool.pytest.ini_options]
testpaths = ["tests"]
addopts = "-q"
markers = [
    "smoke: fast critical-path smoke tier",
    "core: main functional core tier (non-extended/non-integration)",
    "extended: historical regression and WebUI extended tier",
    "integration: tests that require melt or long media jobs",
    "ui: WebUI/UI tests",
]

[tool.ruff]
line-length = 100
target-version = "py311"
src = ["src", "tests"]

[tool.ruff.lint]
select = ["E", "F", "I", "UP", "B"]

[tool.ruff.lint.isort]
known-first-party = ["vf_core"]
````

## File: packages/vf-cut/pyproject.toml
````toml
[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[project]
name = "vf-cut"
version = "5.5.0"
description = "Standalone AI rough-cut engine with MCP tools"
readme = "README.md"
requires-python = ">=3.11"
dependencies = [
    "av>=11,<19",
    "fastmcp>=2.12,<3",
    "faster-whisper>=1.1",
    "numpy>=1.26",
    "nvidia-cublas-cu12>=12.4,<12.9.3; sys_platform == 'win32'",
    "nvidia-cudnn-cu12>=9.1; sys_platform == 'win32'",
    "pydantic>=2.8",
    "vf-core",
]

[project.optional-dependencies]
cuda = [
    "nvidia-cublas-cu12>=12.4,<12.9.3",
    "nvidia-cudnn-cu12>=9.1",
]
crisper = [
    "torch>=2.5",
    "transformers>=4.48",
]
align = [
    "torch>=2.5",
    "transformers>=4.48",
]

[project.scripts]
vf-cut = "vf_cut.cli:main"
vf-cut-mcp = "vf_cut.mcp_server:main"
vf-cut-benchmark = "vf_cut.benchmark:main"

[dependency-groups]
dev = [
    "pytest>=8.3",
    "ruff>=0.8",
]

[[tool.uv.index]]
name = "pytorch-cu128"
url = "https://download.pytorch.org/whl/cu128"
explicit = true

[tool.uv.sources]
torch = { index = "pytorch-cu128" }
vf-core = { workspace = true }

[tool.hatch.build.targets.wheel]
packages = ["src/vf_cut"]

[tool.hatch.build.targets.wheel.force-include]
"AGENTS.md" = "vf_cut/AGENTS.md"

[tool.pytest.ini_options]
testpaths = ["tests"]
addopts = "-q"
markers = [
    "integration: tests that download models or run long FFmpeg jobs",
    "smoke: fast critical-path smoke tier",
    "core: main functional core tier (non-extended/non-integration)",
    "extended: historical regression and WebUI extended tier",
    "ui: WebUI/UI tests",
]

[tool.ruff]
line-length = 100
target-version = "py311"
src = ["src", "tests"]

[tool.ruff.lint]
select = ["E", "F", "I", "UP", "B"]

[tool.ruff.lint.isort]
known-first-party = ["vf_cut"]
````

## File: packages/vf-decup/pyproject.toml
````toml
[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[project]
name = "vf_decup"
version = "0.5.0"
description = "Standalone AI rough-cut engine with MCP tools"
readme = "README.md"
requires-python = ">=3.11"
dependencies = [
    "av>=11,<19",
    "fastmcp>=2.12,<3",
    "faster-whisper>=1.1",
    "numpy>=1.26",
    "nvidia-cublas-cu12>=12.4,<12.9.3; sys_platform == 'win32'",
    "nvidia-cudnn-cu12>=9.1; sys_platform == 'win32'",
    "pydantic>=2.8",
    "vf-core",
]

[project.optional-dependencies]
cuda = [
    "nvidia-cublas-cu12>=12.4,<12.9.3",
    "nvidia-cudnn-cu12>=9.1",
]
crisper = [
    "torch>=2.5",
    "transformers>=4.48",
]
align = [
    "torch>=2.5",
    "torchaudio>=2.5",
    "transformers>=4.48",
]

[project.scripts]
vf_decup = "vf_decup.cli:main"
vf_decup-mcp = "vf_decup.mcp_server:main"
vf-decup = "vf_decup.cli:main"
vf-decup-mcp = "vf_decup.mcp_server:main"

[dependency-groups]
dev = [
    "pytest>=8.3",
    "ruff>=0.8",
]

[[tool.uv.index]]
name = "pytorch-cu128"
url = "https://download.pytorch.org/whl/cu128"
explicit = true

[tool.uv.sources]
torch = { index = "pytorch-cu128" }
torchaudio = { index = "pytorch-cu128" }
vf-core = { workspace = true }

[tool.hatch.build.targets.wheel]
packages = ["src/vf_decup"]

[tool.hatch.build.targets.wheel.force-include]
"AGENTS.md" = "vf_decup/AGENTS.md"

[tool.pytest.ini_options]
testpaths = ["tests"]
addopts = "-q"
markers = [
    "integration: tests that download models or run long FFmpeg jobs",
    "real_media: golden smoke tests against real speech media and models",
    "smoke: fast critical-path smoke tier",
    "core: main functional core tier (non-extended/non-integration)",
    "extended: historical regression and WebUI extended tier",
    "ui: WebUI/UI tests",
]

[tool.ruff]
line-length = 100
target-version = "py311"
src = ["src", "tests"]

[tool.ruff.lint]
select = ["E", "F", "I", "UP", "B"]

[tool.ruff.lint.isort]
known-first-party = ["vf_decup"]
````

## File: packages/vf-mograph/pyproject.toml
````toml
[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[project]
name = "vf-mograph"
version = "1.18.0"
description = "Isolated MoGraph engine: HTML cards/templates to verified WebM VP9 Alpha plus Kdenlive camera motion"
readme = "README.md"
requires-python = ">=3.11"
dependencies = [
    "fastmcp>=2.12,<3",
    "numpy>=1.26",
    "pillow>=10",
    "playwright>=1.48",
    "pydantic>=2.8",
    "vf-core",
]

[project.optional-dependencies]
matte = [
    "onnxruntime>=1.19",
    "rembg>=2.0",
]

[dependency-groups]
dev = [
    "pytest>=8.3",
    "ruff>=0.8",
]

[project.scripts]
vf-mograph = "vf_mograph.cli:main"
vf-mograph-mcp = "vf_mograph.mcp_server:main"

[tool.uv.sources]
vf-core = { workspace = true }

[tool.hatch.build.targets.wheel]
packages = ["src/vf_mograph"]

[tool.hatch.build.targets.wheel.force-include]
"AGENTS.md" = "vf_mograph/AGENTS.md"

[tool.hatch.build]
artifacts = [
    "src/vf_mograph/cards_engine/templates/*.html",
    "src/vf_mograph/cards_engine/templates/*.js",
]

[tool.pytest.ini_options]
testpaths = ["tests"]
addopts = "-q"
markers = [
    "integration: tests that require melt or long media jobs",
    "smoke: fast critical-path smoke tier",
    "core: main functional core tier (non-extended/non-integration)",
    "extended: historical regression and WebUI extended tier",
    "ui: WebUI/UI tests",
]

[tool.ruff]
line-length = 100
target-version = "py311"
src = ["src", "tests"]

[tool.ruff.lint]
select = ["E", "F", "I", "UP", "B"]

[tool.ruff.lint.isort]
known-first-party = ["vf_mograph"]
````

## File: packages/vf-orchestrator/pyproject.toml
````toml
[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[project]
name = "vf-orchestrator"
version = "1.0.0"
description = "Unified VideoFlow Studio orchestrator: CLI/MCP facade over isolated workers"
readme = "README.md"
requires-python = ">=3.11"
dependencies = [
    "fastmcp>=2.12,<3",
    "pydantic>=2.8",
    "vf-core",
]

[dependency-groups]
dev = [
    "pytest>=8.3",
    "ruff>=0.8",
]

[project.scripts]
vf-studio = "vf_orchestrator.cli:main"
vf-studio-mcp = "vf_orchestrator.mcp_server:main"

[tool.uv.sources]
vf-core = { workspace = true }

[tool.hatch.build.targets.wheel]
packages = ["src/vf_orchestrator"]

[tool.hatch.build.targets.wheel.force-include]
"AGENTS.md" = "vf_orchestrator/AGENTS.md"

[tool.pytest.ini_options]
testpaths = ["tests"]
addopts = "-q"
markers = [
    "smoke: fast critical-path smoke tier",
    "core: main functional core tier (non-extended/non-integration)",
    "extended: historical regression and WebUI extended tier",
    "integration: tests that require melt or long media jobs",
    "ui: WebUI/UI tests",
]

[tool.ruff]
line-length = 100
target-version = "py311"
src = ["src", "tests"]

[tool.ruff.lint]
select = ["E", "F", "B", "I", "UP"]

[tool.ruff.lint.isort]
known-first-party = ["vf_orchestrator", "vf_core"]
````

## File: packages/vf-planner/pyproject.toml
````toml
[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[project]
name = "vf-planner"
version = "1.0.0"
description = "Restricted editorial LLM planner bound to the closed Vault enum"
requires-python = ">=3.11"
dependencies = [
    "fastmcp>=2.12,<3",
    "httpx>=0.27",
    "pydantic>=2.8",
    "vf-core",
]

[dependency-groups]
dev = [
    "pytest>=8.3",
    "ruff>=0.8",
]

[project.scripts]
vf-planner = "vf_planner.cli:main"
vf-planner-mcp = "vf_planner.mcp_server:main"

[tool.uv.sources]
vf-core = { workspace = true }

[tool.hatch.build.targets.wheel]
packages = ["src/vf_planner"]

[tool.hatch.build.targets.wheel.force-include]
"AGENTS.md" = "vf_planner/AGENTS.md"

[tool.pytest.ini_options]
testpaths = ["tests"]
addopts = "-q"
markers = [
    "smoke: fast critical-path smoke tier",
    "core: main functional core tier (non-extended/non-integration)",
    "extended: historical regression and WebUI extended tier",
    "integration: tests that require melt or long media jobs",
    "ui: WebUI/UI tests",
]

[tool.ruff]
line-length = 100
target-version = "py311"
src = ["src", "tests"]

[tool.ruff.lint]
select = ["E", "F", "B", "I", "UP"]

[tool.ruff.lint.isort]
known-first-party = ["vf_planner", "vf_core"]
````

## File: packages/vf-shorts/pyproject.toml
````toml
[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[project]
name = "vf-shorts"
version = "1.18.0"
description = "9:16 Shorts projects with face tracking and split-screen for VF Studio"
requires-python = ">=3.11"
dependencies = [
    "fastmcp>=2.12,<3",
    "numpy>=1.26",
    "opencv-python-headless>=4.10,<5",
    "pillow>=10",
    "pydantic>=2.8",
    "vf-core",
]

[dependency-groups]
dev = [
    "pytest>=8.3",
    "ruff>=0.8",
]

[project.scripts]
vf-shorts = "vf_shorts.cli:main"
vf-shorts-mcp = "vf_shorts.mcp_server:main"

[tool.uv.sources]
vf-core = { workspace = true }

[tool.hatch.build.targets.wheel]
packages = ["src/vf_shorts"]

[tool.hatch.build.targets.wheel.force-include]
"AGENTS.md" = "vf_shorts/AGENTS.md"

[tool.pytest.ini_options]
testpaths = ["tests"]
addopts = "-q"
markers = [
    "integration: tests that require melt or long media jobs",
    "smoke: fast critical-path smoke tier",
    "core: main functional core tier (non-extended/non-integration)",
    "extended: historical regression and WebUI extended tier",
    "ui: WebUI/UI tests",
]

[tool.ruff]
line-length = 100
target-version = "py311"
src = ["src", "tests"]

[tool.ruff.lint]
select = ["E", "F", "I", "UP", "B"]

[tool.ruff.lint.isort]
known-first-party = ["vf_shorts"]
````

## File: scripts/run_tests.py
````python
"""Runner determinístico das camadas de testes do VideoFlow Studio."""

from __future__ import annotations

import argparse
import subprocess
import sys
import time
from collections.abc import Sequence
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

SMOKE_TEST_FILES: tuple[str, ...] = (
    "tests/test_import_boundaries.py",
    "tests/test_all_recipes_valid.py",
    "packages/vf-core/tests/test_v4_contracts_and_bridge.py",
    "packages/vf-core/tests/test_edit_plan_and_recipes.py",
    "packages/vf-core/tests/test_vault_client.py",
    "packages/vf-core/tests/test_decup_protocol.py",
    "packages/vf-cut/tests/test_smoke.py",
    "packages/vf-cut/tests/test_v45_cli_parity_health_and_gates.py",
    "packages/vf-decup/tests/test_e2e_mcp_cli.py",
    "packages/vf-vault/tests/test_vault_enum_and_cooldown.py",
    "packages/vf-vault/tests/test_vault_mograph_dedup_and_plan_export.py",
    "packages/vf-mograph/tests/test_mograph_alpha_cache_and_safe_area.py",
    "packages/vf-planner/tests/test_planner_and_repair.py",
    "packages/vf-orchestrator/tests/test_orchestrator_edit_plan.py",
    "packages/vf-orchestrator/tests/test_orchestrator_modes.py",
)


def valid_packages(root: Path = ROOT) -> list[str]:
    packages_dir = Path(root) / "packages"
    if not packages_dir.is_dir():
        return []
    return sorted(
        path.name
        for path in packages_dir.iterdir()
        if path.is_dir() and (path / "pyproject.toml").is_file()
    )


def collect_test_roots(root: Path = ROOT) -> list[str]:
    """Lista diretórios de testes para coleta isolada (evita conflito de basenames)."""
    base = Path(root)
    roots: list[str] = []
    if (base / "tests").is_dir():
        roots.append("tests")
    for package in valid_packages(base):
        relative = Path("packages") / package / "tests"
        if (base / relative).is_dir():
            roots.append(relative.as_posix())
    return roots


def smoke_test_paths(root: Path = ROOT) -> list[str]:
    paths: list[str] = []
    for relative in SMOKE_TEST_FILES:
        if not (Path(root) / relative).is_file():
            raise FileNotFoundError(f"smoke_test_missing: {relative}")
        paths.append(relative)
    return paths


def _pkg_marker_expression(
    *,
    include_extended: bool,
    include_integration: bool,
) -> str:
    excluded: list[str] = []
    if not include_extended:
        excluded.append("extended")
    if not include_integration:
        excluded.append("integration")
    return " and ".join(f"not {name}" for name in excluded)


def build_pytest_command(
    profile: str,
    *,
    package: str | None = None,
    include_extended: bool = False,
    include_integration: bool = False,
    collect_only: bool = False,
    root: Path = ROOT,
) -> list[str]:
    base = Path(root)
    command = [sys.executable, "-m", "pytest"]
    if collect_only:
        command.append("--collect-only")
    if profile == "smoke":
        command.extend(["-m", "not integration", *smoke_test_paths(base)])
    elif profile == "core":
        command.extend(["-m", "not extended and not integration"])
    elif profile == "extended":
        command.extend(["-m", "extended"])
    elif profile == "integration":
        command.extend(["-m", "integration"])
    elif profile == "all":
        pass
    elif profile == "pkg":
        packages = valid_packages(base)
        if package is None:
            raise ValueError("missing_package")
        if package not in packages:
            raise ValueError(
                f"invalid_package: {package}; valid: {', '.join(packages)}"
            )
        expression = _pkg_marker_expression(
            include_extended=include_extended,
            include_integration=include_integration,
        )
        if expression:
            command.extend(["-m", expression])
        command.append(f"packages/{package}/tests")
    else:
        raise ValueError(f"invalid_profile: {profile}")
    return command


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "profile",
        nargs="?",
        default="smoke",
        choices=("smoke", "core", "pkg", "extended", "integration", "all"),
    )
    parser.add_argument("package", nargs="?")
    parser.add_argument("--extended", action="store_true")
    parser.add_argument("--integration", action="store_true")
    parser.add_argument("--collect-only", action="store_true")
    args = parser.parse_args(list(argv) if argv is not None else None)
    try:
        command = build_pytest_command(
            args.profile,
            package=args.package,
            include_extended=bool(args.extended),
            include_integration=bool(args.integration),
            collect_only=bool(args.collect_only),
            root=ROOT,
        )
    except ValueError as exc:
        message = str(exc)
        if message.startswith("invalid_package"):
            print(
                f"Pacote inválido. {message}",
                file=sys.stderr,
            )
            return 2
        print(f"erro: {message}", file=sys.stderr)
        return 2
    except FileNotFoundError as exc:
        print(f"FileNotFoundError: {exc}", file=sys.stderr)
        return 2
    started = time.perf_counter()
    if args.collect_only and args.profile in (
        "core",
        "extended",
        "integration",
        "all",
    ):
        commands = [
            [*command, "--rootdir", str(ROOT), test_root]
            for test_root in collect_test_roots(ROOT)
        ]
    else:
        commands = [command]
    returncode = 0
    collected_any = False
    for item in commands:
        completed = subprocess.run(item, cwd=str(ROOT), check=False)
        item_rc = int(completed.returncode)
        if item_rc == 0:
            collected_any = True
        elif args.collect_only and item_rc == 5:
            continue
        else:
            returncode = item_rc
            break
    if returncode == 0 and args.collect_only and not collected_any:
        returncode = 5
    elapsed = time.perf_counter() - started
    print(f"Tempo total ({args.profile}): {elapsed:.2f}s")
    return returncode


if __name__ == "__main__":
    raise SystemExit(main())
````

## File: packages/vf-vault/pyproject.toml
````toml
[build-system]
requires = ["hatchling>=1.24"]
build-backend = "hatchling.build"

[project]
name = "vf-vault"
version = "0.14.0"
description = "Asset Vault local do VideoFlow Studio: SQLite + busca semântica SigLIP, ingestão unificada de B-rolls/imagens/SFX/músicas e Enum fechado para LLM"
readme = "README.md"
requires-python = ">=3.11"
license = { text = "MIT" }
authors = [{ name = "vf-vault contributors" }]
dependencies = [
    "pydantic>=2.7",
    "pydantic-settings>=2.3",
    "httpx>=0.27",
    "numpy>=1.26",
    "pillow>=10.3",
    "playwright>=1.44",
    "yt-dlp>=2024.5",
    "scenedetect[opencv]>=0.6.3",
    "fastapi>=0.111",
    "python-multipart>=0.0.9",
    "uvicorn[standard]>=0.30",
    "mcp>=1.2,<3",
    "vf-core",
]

[project.optional-dependencies]
ai = [
    "torch>=2.3",
    "transformers>=4.41",
    "sentencepiece>=0.2",
    "protobuf>=4.25",
]
dev = [
    "pytest>=8.2",
    "pytest-asyncio>=0.23",
    "ruff>=0.5",
    "mypy>=1.10",
    "build>=1.2",
]

[dependency-groups]
dev = [
    "pytest>=8.2",
    "pytest-asyncio>=0.23",
    "ruff>=0.5",
    "mypy>=1.10",
    "build>=1.2",
]

[project.scripts]
vf-vault = "vf_vault.cli:main"
vf-vault-mcp = "vf_vault.mcp_server:run_mcp_server"

[tool.uv.sources]
vf-core = { workspace = true }

[tool.hatch.build.targets.wheel]
packages = ["src/vf_vault"]

[tool.hatch.build.targets.wheel.force-include]
"AGENTS.md" = "vf_vault/AGENTS.md"

[tool.hatch.build]
artifacts = [
    "src/vf_vault/api/static/*.html",
    "src/vf_vault/api/static/*.css",
    "src/vf_vault/api/static/*.js",
    "src/vf_vault/api/static/*.svg",
]

[tool.ruff]
line-length = 100
target-version = "py311"

[tool.ruff.lint]
select = ["E", "F", "I", "UP", "B", "SIM"]

[tool.mypy]
python_version = "3.11"
strict = true
ignore_missing_imports = true
mypy_path = "src"
files = ["src", "tests"]

[[tool.mypy.overrides]]
module = ["scenedetect.*", "mcp.*", "yt_dlp.*"]
ignore_missing_imports = true

[tool.pytest.ini_options]
testpaths = ["tests"]
addopts = "-q"
markers = [
    "smoke: fast critical-path smoke tier",
    "core: main functional core tier (non-extended/non-integration)",
    "extended: historical regression and WebUI extended tier",
    "integration: tests that require melt or long media jobs",
    "ui: WebUI/UI tests",
]
pythonpath = ["src"]
asyncio_mode = "auto"
asyncio_default_fixture_loop_scope = "function"
````

## File: tools/configure_apis.py
````python
"""Configure and test free API keys for the VF Studio providers.

Interactive menu (default) and CLI modes (``--status``, ``--set``,
``--unset``, ``--test``, ``--open``). Keys are read/written through
``vf_core.env`` helpers and are **never** printed in full — only
masked forms (``abcd...wxyz``) ever reach stdout/stderr.
"""

from __future__ import annotations

import argparse
import json
import os
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from collections.abc import Callable
from pathlib import Path
from typing import Any

from vf_core.env import (
    _parse_env_file,
    load_workspace_env,
    mask_secret,
    resolve_workspace_env_path,
    upsert_env_key,
    user_env_path,
)

HttpGetFn = Callable[..., Any]

API_SPECS: tuple[dict[str, Any], ...] = (
    {
        "id": "pixabay",
        "env_key": "PIXABAY_API_KEY",
        "name": "Pixabay",
        "usage": "Fotos e vídeos B-roll",
        "license": "Pixabay Content License (sem atribuição)",
        "free_limit": "100 req/min",
        "url": "https://pixabay.com/api/docs/",
        "steps": (
            "Crie a conta em pixabay.com",
            "Abra a documentação da API e copie sua chave",
            "Cole a chave aqui ou no .env como PIXABAY_API_KEY",
        ),
        "test_url": "https://pixabay.com/api/?key={key}&q=test&per_page=1",
        "header_kind": "query",
    },
    {
        "id": "coverr",
        "env_key": "COVERR_API_KEY",
        "name": "Coverr",
        "usage": "Vídeos B-roll e música instrumental",
        "license": "Coverr (atribuição recomendada)",
        "free_limit": "50 req/h",
        "url": "https://coverr.co/developers",
        "steps": (
            "Crie a conta em coverr.co",
            "Abra a área de desenvolvedores e gere a chave",
            "Cole a chave aqui ou no .env como COVERR_API_KEY",
        ),
        "test_url": "https://coverr.co/api/videos?query=test",
        "header_kind": "bearer",
    },
    {
        "id": "unsplash",
        "env_key": "UNSPLASH_ACCESS_KEY",
        "name": "Unsplash",
        "usage": "Fotos B-roll (com download_location tracking)",
        "license": "Unsplash (atribuição ao fotógrafo)",
        "free_limit": "50 req/h Demo (1.000/h Prod)",
        "url": "https://unsplash.com/developers",
        "steps": (
            "Crie o app em unsplash.com/developers",
            "Copie a Access Key na seção Keys do app",
            "Cole a chave aqui ou no .env como UNSPLASH_ACCESS_KEY",
        ),
        "test_url": "https://api.unsplash.com/search/photos?query=test",
        "header_kind": "client-id",
    },
    {
        "id": "pexels",
        "env_key": "PEXELS_API_KEY",
        "name": "Pexels",
        "usage": "Fotos e vídeos B-roll (emissão de novas chaves "
        "pode estar pausada; útil se já possuir uma)",
        "license": "Pexels License (sem atribuição)",
        "free_limit": "200 req/h",
        "url": "https://www.pexels.com/api/",
        "steps": (
            "Peça a chave em pexels.com/api (se disponível)",
            "Copie a chave gerada no painel",
            "Cole a chave aqui ou no .env como PEXELS_API_KEY",
        ),
        "test_url": "https://api.pexels.com/v1/search?query=test",
        "header_kind": "pexels",
    },
    {
        "id": "freesound",
        "env_key": "FREESOUND_API_KEY",
        "name": "Freesound",
        "usage": "SFX e música CC0/CC-BY",
        "license": "CC0/CC-BY conforme a faixa (veja a fonte)",
        "free_limit": "Tier gratuito com chave",
        "url": "https://freesound.org/apiv2/apply/",
        "steps": (
            "Crie a conta em freesound.org",
            "Solicite a chave da API v2 no formulário",
            "Cole a chave aqui ou no .env como FREESOUND_API_KEY",
        ),
        "test_url": (
            "https://freesound.org/apiv2/search/text/"
            "?query=test&token={key}"
        ),
        "header_kind": "query",
    },
    {
        "id": "jamendo",
        "env_key": "JAMENDO_CLIENT_ID",
        "name": "Jamendo",
        "usage": "Música instrumental de fundo",
        "license": "Jamendo (atribuição quando CC-BY)",
        "free_limit": "Tier gratuito com client_id",
        "url": "https://devportal.jamendo.com/",
        "steps": (
            "Crie a conta em devportal.jamendo.com",
            "Registre um app e copie o Client Id",
            "Cole o id aqui ou no .env como JAMENDO_CLIENT_ID",
        ),
        "test_url": (
            "https://api.jamendo.com/v3.0/tracks/"
            "?client_id={key}&search=test&limit=1"
        ),
        "header_kind": "query",
    },
)

_SPEC_BY_ID = {str(spec["id"]): spec for spec in API_SPECS}
_SPEC_BY_ENV_KEY = {str(spec["env_key"]): spec for spec in API_SPECS}


def _spec_by_id(provider_id: str) -> dict[str, Any]:
    spec = _SPEC_BY_ID.get(str(provider_id or "").strip().casefold())
    if spec is None:
        raise ValueError("unknown_api_provider")
    return spec


def _normalise_key(value: str) -> str:
    text = str(value or "").strip()
    if (
        len(text) >= 2
        and text[0] == text[-1]
        and text[0] in {"'", '"'}
    ):
        text = text[1:-1].strip()
    return text


def _configured_values(
    env_path: Path,
    fallback_path: Path | None = None,
) -> dict[str, str]:
    # Runtime precedence: workspace .env > ~/.vf-studio/.env.
    # Here env_path is the persistent/explicit file and
    # fallback_path is the local workspace .env, so the local
    # values merge last (empty values never shadow real ones).
    values: dict[str, str] = {}

    def _merge(path: Path) -> None:
        if path.is_file():
            for key, value in _parse_env_file(path).items():
                if value:
                    values[key] = value

    _merge(env_path)
    if fallback_path is not None:
        _merge(fallback_path)
    for spec in API_SPECS:
        env_key = str(spec["env_key"])
        if not values.get(env_key) and os.environ.get(env_key):
            values[env_key] = os.environ[env_key]
    return values


def _status_label(spec: dict[str, Any], values: dict[str, str]) -> str:
    value = str(values.get(str(spec["env_key"])) or "")
    if value:
        return f"[OK {mask_secret(value)}]"
    return "[VAZIA]"


def _default_http_get(
    url: str,
    *,
    headers: dict[str, str] | None = None,
    timeout: float = 10.0,
) -> Any:
    request = urllib.request.Request(
        url, headers=dict(headers or {}), method="GET"
    )

    class _Response:
        def __init__(self, status_code: int) -> None:
            self.status_code = status_code

    http_error: urllib.error.HTTPError | None = None
    try:
        with urllib.request.urlopen(
            request, timeout=float(timeout)
        ) as response:
            return _Response(int(getattr(response, "status", 200)))
    except urllib.error.HTTPError as exc:
        http_error = exc
        return _Response(int(exc.code))
    finally:
        if http_error is not None:
            close_fn = getattr(http_error, "close", None)
            if callable(close_fn):
                close_fn()


def test_provider_key(
    provider_id: str,
    key: str,
    *,
    http_get_fn: HttpGetFn | None = None,
    timeout_sec: float = 10.0,
) -> dict[str, Any]:
    """Test one API key; never echoes the key back."""
    spec = _spec_by_id(provider_id)
    provider = str(spec["id"])
    secret = _normalise_key(str(key or ""))
    quoted = urllib.parse.quote(secret, safe="")
    url = str(spec["test_url"]).format(key=quoted)
    headers: dict[str, str] = {}
    kind = str(spec["header_kind"])
    if kind == "bearer":
        headers["Authorization"] = f"Bearer {secret}"
    elif kind == "client-id":
        headers["Authorization"] = f"Client-ID {secret}"
        headers["Accept-Version"] = "v1"
    elif kind == "pexels":
        headers["Authorization"] = secret
    fetch = http_get_fn or _default_http_get
    try:
        result = fetch(url, headers=headers, timeout=float(timeout_sec))
    except Exception as exc:  # noqa: BLE001 - mapped to erro_rede
        code = getattr(exc, "code", None)
        if isinstance(code, int) and code > 0:
            return _verdict(provider, code)
        return {
            "ok": False,
            "provider": provider,
            "status_code": 0,
            "message": "erro_rede",
        }
    if isinstance(result, tuple):
        status = int(result[0]) if result else 0
    else:
        status = int(getattr(result, "status_code", 0) or 0)
    return _verdict(provider, status)


def _verdict(provider: str, status_code: int) -> dict[str, Any]:
    if 200 <= status_code < 300:
        return {
            "ok": True,
            "provider": provider,
            "status_code": status_code,
            "message": "ok",
        }
    if status_code in {401, 403}:
        message = "chave_invalida"
    elif status_code == 429:
        message = "rate_limit"
    elif status_code == 0:
        message = "erro_rede"
    else:
        message = f"http_{status_code}"
    return {
        "ok": False,
        "provider": provider,
        "status_code": status_code,
        "message": message,
    }


def _print_status_table(
    env_path: Path,
    fallback_path: Path | None = None,
    *,
    print_fn: Callable[[str], Any] = print,
) -> dict[str, str]:
    values = _configured_values(env_path, fallback_path)
    print_fn(f"Arquivo .env: {env_path}")
    for spec in API_SPECS:
        print_fn(
            f"{spec['id']:<10} {spec['env_key']:<24} "
            f"{_status_label(spec, values)}"
        )
    return values


def _upsert_both(
    env_path: Path,
    mirror_path: Path | None,
    key: str,
    value: str,
) -> None:
    upsert_env_key(env_path, key, value)
    if mirror_path is not None and mirror_path != env_path:
        upsert_env_key(mirror_path, key, value)

def _clear_key(
    env_path: Path,
    mirror_path: Path | None,
    key: str,
) -> None:
    """Clear a key in the primary file and mirrored local .env.

    The mirror is only written when it actually contains the key,
    so an unset never creates stray ``KEY=`` lines locally.
    """
    upsert_env_key(env_path, key, "")
    if mirror_path is None or mirror_path == env_path:
        return
    if mirror_path.is_file() and _parse_env_file(mirror_path).get(key):
        upsert_env_key(mirror_path, key, "")

def import_legacy_env(
    legacy_path: Path | str,
    *,
    env_path: Path | None = None,
) -> dict[str, Any]:
    """Import non-empty legacy env keys without overwriting existing values."""
    legacy = Path(legacy_path).expanduser()
    target = Path(env_path).expanduser() if env_path is not None else user_env_path()
    if not legacy.is_file():
        return {
            "ok": True,
            "imported": [],
            "skipped_reason": "legacy_env_not_found",
        }
    legacy_values = _parse_env_file(legacy)
    existing_values = (
        _parse_env_file(target) if target.is_file() else {}
    )
    imported: list[str] = []
    skipped: list[str] = []
    for key, value in legacy_values.items():
        if not str(value or "").strip():
            continue
        if str(existing_values.get(key) or "").strip():
            skipped.append(key)
            continue
        upsert_env_key(target, key, value)
        existing_values[key] = value
        imported.append(key)
    return {
        "ok": True,
        "imported": imported,
        "skipped": skipped,
        "legacy_path": str(legacy),
        "env_path": str(target),
    }


LEGACY_AUTO_KEYS: tuple[str, ...] = (
    "PEXELS_API_KEY",
    "PIXABAY_API_KEY",
    "UNSPLASH_ACCESS_KEY",
    "COVERR_API_KEY",
    "FREESOUND_API_KEY",
    "JAMENDO_CLIENT_ID",
    "VF_LLM_BASE_URL",
    "VF_LLM_MODEL",
    "VF_LLM_API_KEY",
)
_LEGACY_ENV_RELATIVE_PATHS: tuple[tuple[str, ...], ...] = (
    ("Legado", "VF_Studio", ".env"),
    ("Legado", "BRolling", ".env"),
)


def legacy_env_candidates(root: Path | str | None = None) -> list[Path]:
    """Locate known legacy ``.env`` files under the workspace/cwd root."""
    if root is not None:
        roots = [Path(root).expanduser().resolve()]
    else:
        roots = [
            Path.cwd().resolve(),
            Path(__file__).resolve().parents[1],
        ]
    ordered: list[Path] = []
    seen: set[str] = set()
    for base in roots:
        for parts in _LEGACY_ENV_RELATIVE_PATHS:
            candidate = base.joinpath(*parts)
            key = str(candidate)
            if key in seen:
                continue
            seen.add(key)
            ordered.append(candidate)
    return ordered


def import_legacy_auto(
    env_path: Path | str | None = None,
    *,
    root: Path | str | None = None,
) -> dict[str, Any]:
    """Import allowlisted legacy keys without overwriting existing values."""
    target = (
        Path(env_path).expanduser()
        if env_path is not None
        else user_env_path()
    )
    existing = _parse_env_file(target) if target.is_file() else {}
    imported_keys: list[str] = []
    skipped_existing_keys: list[str] = []
    sources_checked: list[str] = []
    for candidate in legacy_env_candidates(root):
        if not candidate.is_file():
            continue
        resolved_source = str(candidate.expanduser().resolve())
        sources_checked.append(resolved_source)
        try:
            values = _parse_env_file(candidate)
        except OSError:
            continue
        for key in LEGACY_AUTO_KEYS:
            value = str(values.get(key) or "").strip()
            if not value:
                continue
            if str(existing.get(key) or "").strip():
                if key not in skipped_existing_keys:
                    skipped_existing_keys.append(key)
                continue
            upsert_env_key(target, key, value)
            existing[key] = value
            if key not in imported_keys:
                imported_keys.append(key)
    return {
        "ok": True,
        "imported_keys": imported_keys,
        "skipped_existing_keys": skipped_existing_keys,
        "sources_checked": sources_checked,
        "legacy_env_detected": bool(sources_checked),
        "env_path": str(target),
    }


def interactive_menu(
    env_path: Path,
    *,
    input_fn: Callable[[str], str] = input,
    print_fn: Callable[[str], Any] = print,
    open_fn: Callable[[str], Any] | None = None,
    http_get_fn: HttpGetFn | None = None,
    mirror_path: Path | None = None,
) -> int:
    """Numbered interactive menu; returns 0 on exit."""
    opener = open_fn or webbrowser.open
    while True:
        values = _configured_values(env_path, mirror_path)
        print_fn("")
        print_fn("VF Studio — Configurar chaves de API")
        print_fn(f".env: {env_path}")
        for position, spec in enumerate(API_SPECS, start=1):
            print_fn(
                f"[{position}] {spec['name']} "
                f"({spec['env_key']}) {_status_label(spec, values)}"
            )
        print_fn("[T] Testar configuradas")
        print_fn("[G] Abrir guia docs/APIS_E_CHAVES.md")
        print_fn("[0] Sair")
        try:
            choice = str(input_fn("Escolha: ") or "").strip().casefold()
        except EOFError:
            return 0
        if choice in {"", "0"}:
            return 0
        if choice == "t":
            tested = 0
            for spec in API_SPECS:
                value = str(values.get(str(spec["env_key"])) or "")
                if not value:
                    continue
                tested += 1
                result = test_provider_key(
                    str(spec["id"]), value, http_get_fn=http_get_fn
                )
                print_fn(
                    f"{spec['id']}: {result['message']} "
                    f"(HTTP {result['status_code']})"
                )
            if not tested:
                print_fn("Nenhuma chave configurada para testar.")
            continue
        if choice == "g":
            guide = (
                Path(__file__).resolve().parents[1]
                / "docs"
                / "APIS_E_CHAVES.md"
            )
            print_fn(f"Guia: {guide}")
            opener(str(guide))
            continue
        if not choice.isdigit() or not (
            1 <= int(choice) <= len(API_SPECS)
        ):
            print_fn("Opção inválida.")
            continue
        spec = API_SPECS[int(choice) - 1]
        print_fn("")
        print_fn(f"{spec['name']} — {spec['usage']}")
        print_fn(f"Licença: {spec['license']}")
        print_fn(f"Limite grátis: {spec['free_limit']}")
        print_fn(f"Obter chave: {spec['url']}")
        for step in spec["steps"]:
            print_fn(f"  - {step}")
        try:
            answer = str(
                input_fn("Abrir a página da API? (s/N): ") or ""
            ).strip().casefold()
        except EOFError:
            return 0
        if answer in {"s", "sim", "y", "yes"}:
            opener(str(spec["url"]))
        current = str(values.get(str(spec["env_key"])) or "")
        print_fn(
            f"Atual ({spec['env_key']}): "
            f"{mask_secret(current) if current else '[VAZIA]'}"
        )
        try:
            raw = str(
                input_fn(
                    "Cole a chave (Enter mantém, LIMPAR apaga): "
                )
                or ""
            )
        except EOFError:
            return 0
        normalised = _normalise_key(raw)
        if not raw.strip():
            print_fn("Valor mantido.")
            continue
        if normalised.casefold() == "limpar":
            _clear_key(env_path, mirror_path, str(spec["env_key"]))
            print_fn(f"{spec['env_key']} removida.")
            continue
        _upsert_both(env_path, mirror_path, str(spec["env_key"]), normalised)
        print_fn(
            f"{spec['env_key']} salva: {mask_secret(normalised)}"
        )
        try:
            answer = str(
                input_fn("Testar a chave agora? (s/N): ") or ""
            ).strip().casefold()
        except EOFError:
            return 0
        if answer in {"s", "sim", "y", "yes"}:
            result = test_provider_key(
                str(spec["id"]),
                normalised,
                http_get_fn=http_get_fn,
            )
            print_fn(
                f"{spec['id']}: {result['message']} "
                f"(HTTP {result['status_code']})"
            )


def main(
    argv: list[str] | None = None,
    *,
    http_get_fn: HttpGetFn | None = None,
) -> int:
    parser = argparse.ArgumentParser(
        prog="configure_apis",
        description="Configura e testa as chaves de API do VF Studio",
    )
    parser.add_argument(
        "--status",
        action="store_true",
        help="mostra o status mascarado das 6 APIs",
    )
    parser.add_argument(
        "--set",
        dest="set_value",
        metavar="KEY=VALOR",
        help="grava KEY=VALOR no .env (valor nunca é impresso)",
    )
    parser.add_argument(
        "--unset",
        dest="unset_key",
        metavar="KEY",
        help="remove o valor da chave KEY (grava KEY=)",
    )
    parser.add_argument(
        "--test",
        nargs="?",
        const="__all__",
        default=None,
        metavar="PROVIDER",
        help="testa uma API (ou todas as configuradas, sem valor)",
    )
    parser.add_argument(
        "--open",
        dest="open_provider",
        metavar="PROVIDER",
        help="abre a página da API no navegador",
    )
    parser.add_argument(
        "--env-file",
        dest="env_file",
        default=None,
        help="caminho explícito do .env (default: resolvido)",
    )
    parser.add_argument(
        "--import-legacy",
        nargs="?",
        const="__default__",
        default=None,
        metavar="CAMINHO",
        help="importa chaves não vazias de Legado/VF_Studio/.env sem sobrescrever",
    )
    parser.add_argument(
        "--import-legacy-auto",
        action="store_true",
        help=(
            "detecta Legado/VF_Studio/.env e Legado/BRolling/.env e importa "
            "apenas chaves conhecidas ausentes/vazias"
        ),
    )
    args = parser.parse_args(argv)
    load_workspace_env()
    mirror_path: Path | None = None
    fallback_path: Path | None = None
    if args.env_file:
        env_path = Path(args.env_file).expanduser()
    else:
        env_path = user_env_path()
        local_env = resolve_workspace_env_path()
        if local_env.is_file() and local_env != env_path:
            mirror_path = local_env
            fallback_path = local_env

    if args.import_legacy_auto:
        payload = import_legacy_auto(env_path=env_path)
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    if args.import_legacy is not None:
        if args.import_legacy == "__default__":
            legacy_candidate = (
                Path(__file__).resolve().parents[1]
                / "Legado"
                / "VF_Studio"
                / ".env"
            )
        else:
            legacy_candidate = Path(str(args.import_legacy)).expanduser()
        payload = import_legacy_env(legacy_candidate, env_path=env_path)
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    if args.set_value:
        key, separator, value = str(args.set_value).partition("=")
        spec = _SPEC_BY_ENV_KEY.get(key.strip())
        if not separator or spec is None:
            print(
                "Erro: use --set CHAVE=valor com uma das 6 chaves "
                "suportadas."
            )
            return 1
        normalised = _normalise_key(value)
        _upsert_both(env_path, mirror_path, key.strip(), normalised)
        print(
            f"{key.strip()} salva em {env_path}: "
            f"{mask_secret(normalised)}"
        )
        return 0

    if args.unset_key:
        spec = _SPEC_BY_ENV_KEY.get(str(args.unset_key).strip())
        if spec is None:
            print("Erro: chave não suportada para --unset.")
            return 1
        _clear_key(env_path, mirror_path, str(spec["env_key"]))
        print(f"{spec['env_key']} removida de {env_path}.")
        return 0

    if args.open_provider:
        try:
            spec = _spec_by_id(str(args.open_provider))
        except ValueError:
            print(f"Erro: provedor desconhecido: {args.open_provider}")
            return 1
        webbrowser.open(str(spec["url"]))
        print(f"Abrindo {spec['url']}")
        return 0

    if args.test is not None:
        if args.test == "__all__":
            selected = list(API_SPECS)
            explicit = False
        else:
            try:
                selected = [_spec_by_id(str(args.test))]
            except ValueError:
                print(f"Erro: provedor desconhecido: {args.test}")
                return 1
            explicit = True
        values = _configured_values(env_path, mirror_path)
        tested_ok = True
        tested_any = False
        for spec in selected:
            value = str(values.get(str(spec["env_key"])) or "")
            if not value:
                print(
                    f"{spec['id']}: chave_nao_configurada "
                    f"({spec['env_key']} vazia)"
                )
                if explicit:
                    return 1
                continue
            tested_any = True
            result = test_provider_key(
                str(spec["id"]), value, http_get_fn=http_get_fn
            )
            print(
                f"{spec['id']}: {result['message']} "
                f"(HTTP {result['status_code']})"
            )
            if not result["ok"]:
                tested_ok = False
        return 0 if tested_ok and tested_any else 1

    if args.status:
        _print_status_table(env_path, fallback_path)
        return 0

    return interactive_menu(
        env_path, http_get_fn=http_get_fn, mirror_path=mirror_path
    )


if __name__ == "__main__":
    raise SystemExit(main())
````

## File: preparar_pasta_videoflow.bat
````batch
@echo off
setlocal enabledelayedexpansion
chcp 65001 >nul
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8:replace"
cd /d "%~dp0"
if not defined HF_HUB_DISABLE_SYMLINKS_WARNING set "HF_HUB_DISABLE_SYMLINKS_WARNING=1"
if not defined UV_LINK_MODE set "UV_LINK_MODE=copy"
rem Wrapper 1-clique: delega para videoflow.bat prepare %*.
rem Uso: preparar_pasta_videoflow.bat "<pasta>" [--profile all|youtube|shorts|vault|minimal] [--lite] [--no-pause]
rem Normalizacao de barra final ocorre em videoflow.bat (:strip_slash); nunca toca configs globais.
set "NO_PAUSE=0"
if /I "%VF_NO_PAUSE%"=="1" set "NO_PAUSE=1"
if not "%CI%"=="" set "NO_PAUSE=1"
set "TARGET="
set "FORWARD_ARGS="
set "INTERACTIVE_PROMPT=0"

:parse_args
if "%~1"=="" goto :args_done
if /I "%~1"=="--no-pause" (
  set "NO_PAUSE=1"
  shift
  goto :parse_args
)
if not defined TARGET set "TARGET=%~1"
set "FORWARD_ARGS=!FORWARD_ARGS! "%~1""
shift
goto :parse_args

:args_done
if not defined TARGET goto :prompt_target
call "%~dp0videoflow.bat" prepare !FORWARD_ARGS!
set "RC=%errorlevel%"
goto :finish

:prompt_target
set "INTERACTIVE_PROMPT=1"
set /p "TARGET=Digite o caminho completo da pasta de edicao: "
if not defined TARGET (
  echo ERRO: caminho da pasta de edicao vazio. 1>&2
  set "RC=1"
  goto :finish
)
call "%~dp0videoflow.bat" prepare "!TARGET!"
set "RC=%errorlevel%"
goto :finish

:finish
if not defined RC set "RC=0"
if "%INTERACTIVE_PROMPT%"=="1" if not "%RC%"=="0" call :maybe_wait
endlocal & exit /b %RC%

:maybe_wait
if "%NO_PAUSE%"=="1" goto :eof
if /I "%VF_NO_PAUSE%"=="1" goto :eof
if not "%CI%"=="" goto :eof
powershell -NoProfile -Command "if ([Console]::IsInputRedirected -or [Console]::IsOutputRedirected -or -not [Environment]::UserInteractive) { exit 0 } else { exit 1 }" 2>nul
if not errorlevel 1 goto :eof
pause
goto :eof
````

## File: instalar_videoflow.bat
````batch
@echo off
setlocal enabledelayedexpansion
chcp 65001 >nul
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8:replace"
cd /d "%~dp0"
if not defined HF_HUB_DISABLE_SYMLINKS_WARNING set "HF_HUB_DISABLE_SYMLINKS_WARNING=1"
if not defined UV_LINK_MODE set "UV_LINK_MODE=copy"
for %%I in ("%~dp0.") do set "ROOT=%%~fI"

set "NO_PAUSE=0"
if /I "%VF_NO_PAUSE%"=="1" set "NO_PAUSE=1"
if not "%CI%"=="" set "NO_PAUSE=1"
set "FORCE=0"
set "SKIP_TEST=0"
set "WITH_SHOWCASE=0"
set "LITE_FLAG="
set "SETUP_EXTRA="

:parse_args
if "%~1"=="" goto :args_done
set "ARG=%~1"
if /I "%ARG%"=="--no-pause" (
  set "NO_PAUSE=1"
  shift
  goto :parse_args
)
if /I "%ARG%"=="--force" (
  set "FORCE=1"
  shift
  goto :parse_args
)
if /I "%ARG%"=="--skip-test" (
  set "SKIP_TEST=1"
  shift
  goto :parse_args
)
if /I "%ARG%"=="--with-showcase" (
  set "WITH_SHOWCASE=1"
  shift
  goto :parse_args
)
if /I "%ARG%"=="--lite" (
  set "LITE_FLAG=--lite"
  shift
  goto :parse_args
)
set "SETUP_EXTRA=!SETUP_EXTRA! %1"
shift
goto :parse_args

:args_done
echo ============================================
echo  VideoFlow 1.0.15 - instalador otimizado
echo ============================================
echo [1/7] Verificando uv, ffmpeg e ffprobe...
where uv >nul 2>nul
if errorlevel 1 goto :fail_uv
where ffmpeg >nul 2>nul
if errorlevel 1 goto :fail_ffmpeg
where ffprobe >nul 2>nul
if errorlevel 1 goto :fail_ffprobe
echo [OK] uv, ffmpeg e ffprobe encontrados.

echo [2/7] Sincronizando dependencias com stamp idempotente...
rem Stamp: hash SHA-256 de pyproject.toml + packages\*\pyproject.toml.
rem .venv\.vf_install_stamp valido pula a sincronizacao; --force ignora o stamp.
set "STAMP_OK=1"
if "%FORCE%"=="1" set "STAMP_OK=0"
if not exist ".venv\Scripts\python.exe" set "STAMP_OK=0"
if not exist ".venv\.vf_install_stamp" set "STAMP_OK=0"
if "%STAMP_OK%"=="0" goto :sync_do
".venv\Scripts\python.exe" -c "import hashlib,pathlib; r=pathlib.Path('.'); fs=[r/'pyproject.toml',*sorted((r/'packages').glob('*/pyproject.toml'))]; h=hashlib.sha256(); [h.update(p.read_bytes()) for p in fs if p.is_file()]; s=r/'.venv'/'.vf_install_stamp'; raise SystemExit(0 if s.is_file() and s.read_text(encoding='utf-8').strip()==h.hexdigest() else 1)" >nul 2>nul
if errorlevel 1 set "STAMP_OK=0"
if "%STAMP_OK%"=="1" goto :sync_skip

:sync_do
set "SYNC_FLAGS=--all-packages --all-groups"
if not "%LITE_FLAG%"=="--lite" set "SYNC_FLAGS=--all-packages --all-extras --all-groups"
echo [..] Sincronizacao unica de dependencias no workspace raiz...
uv sync %SYNC_FLAGS%
if errorlevel 1 goto :fail_sync
".venv\Scripts\python.exe" -c "import hashlib,os,pathlib,uuid; r=pathlib.Path('.'); fs=[r/'pyproject.toml',*sorted((r/'packages').glob('*/pyproject.toml'))]; h=hashlib.sha256(); [h.update(p.read_bytes()) for p in fs if p.is_file()]; d=r/'.venv'; d.mkdir(parents=True,exist_ok=True); s=d/'.vf_install_stamp'; t=d/f'.vf_install_stamp.{uuid.uuid4().hex}.tmp'; t.write_text(h.hexdigest()+'\n',encoding='utf-8'); os.replace(t,s)" >nul 2>nul
if errorlevel 1 goto :fail_stamp
echo [OK] Dependencias sincronizadas e .venv\.vf_install_stamp atualizado.
goto :sync_done

:sync_skip
echo [OK] .venv\.vf_install_stamp valido; sincronizacao ignorada.

:sync_done
echo [3/7] Verificando Playwright Chromium no cache local...
set "CHROMIUM_FOUND=0"
if defined PLAYWRIGHT_BROWSERS_PATH (
  for /d %%D in ("%PLAYWRIGHT_BROWSERS_PATH%\chromium-*") do (
    if exist "%%~fD\chrome-win\chrome.exe" set "CHROMIUM_FOUND=1"
    if exist "%%~fD\chrome-win64\chrome.exe" set "CHROMIUM_FOUND=1"
    if exist "%%~fD\chrome-win32\chrome.exe" set "CHROMIUM_FOUND=1"
  )
)
for /d %%D in ("%LOCALAPPDATA%\ms-playwright\chromium-*") do (
  if exist "%%~fD\chrome-win\chrome.exe" set "CHROMIUM_FOUND=1"
  if exist "%%~fD\chrome-win64\chrome.exe" set "CHROMIUM_FOUND=1"
  if exist "%%~fD\chrome-win32\chrome.exe" set "CHROMIUM_FOUND=1"
)
for /d %%D in ("%USERPROFILE%\AppData\Local\ms-playwright\chromium-*") do (
  if exist "%%~fD\chrome-win\chrome.exe" set "CHROMIUM_FOUND=1"
  if exist "%%~fD\chrome-win64\chrome.exe" set "CHROMIUM_FOUND=1"
  if exist "%%~fD\chrome-win32\chrome.exe" set "CHROMIUM_FOUND=1"
)
if "%CHROMIUM_FOUND%"=="1" goto :chromium_done
echo [..] Chromium ausente; executando playwright install chromium...
".venv\Scripts\python.exe" -m playwright install chromium
if errorlevel 1 goto :fail_chromium
goto :chromium_done

:chromium_done
echo [OK] Playwright Chromium disponivel.

echo [4/7] Importando chaves de API legadas (nao destrutivo)...
rem Importacao nao destrutiva: configure_apis.py --import-legacy-auto
uv run --project "%ROOT%\packages\vf-core" python "%ROOT%\tools\configure_apis.py" --import-legacy-auto
if errorlevel 1 echo [AVISO] Importacao automatica de chaves legadas nao concluida; use videoflow.bat apis.

echo [5/7] Preparando TesteRapido...
uv run --no-project python "%ROOT%\tools\vf_studio_setup.py" quick-test !LITE_FLAG! !SETUP_EXTRA!
if errorlevel 1 goto :fail_quick_test
echo [OK] TesteRapido preparado.

if "%SKIP_TEST%"=="1" goto :skip_self_test
rem Self-test integrado: vf-studio doctor + uv run python scripts/run_tests.py smoke
echo [6/7] Self-test: vf-studio doctor...
uv run --project "%ROOT%\packages\vf-orchestrator" vf-studio doctor
if errorlevel 1 goto :fail_doctor
echo [PASS] vf-studio doctor.
echo [7/7] Self-test: scripts/run_tests.py smoke...
uv run python "%ROOT%\scripts\run_tests.py" smoke
if errorlevel 1 goto :fail_smoke
echo [PASS] scripts/run_tests.py smoke.
if not "%WITH_SHOWCASE%"=="1" goto :self_test_pass
rem Com --with-showcase: tools/run_full_showcase.py --synthetic-only (video sintetico de 6 s em <tmp>)
echo [self-test] Mini-showcase sintetico ^(--synthetic-only^)...
uv run --project "%ROOT%\packages\vf-orchestrator" python "%ROOT%\tools\run_full_showcase.py" --synthetic-only
if errorlevel 1 goto :fail_showcase
echo [PASS] mini-showcase sintetico.

:self_test_pass
echo [PASS] Instalacao e self-test concluidos.
set "RC=0"
goto :finish

:skip_self_test
echo [OK] Self-test ignorado por --skip-test.
echo [PASS] Instalacao concluida.
set "RC=0"
goto :finish

:fail_uv
echo [FAIL] uv nao encontrado no PATH. Instale uv em https://docs.astral.sh/uv/ e reabra o terminal. 1>&2
set "RC=1"
goto :finish

:fail_ffmpeg
echo [FAIL] ffmpeg nao encontrado no PATH. Instale com: winget install Gyan.FFmpeg 1>&2
set "RC=1"
goto :finish

:fail_ffprobe
echo [FAIL] ffprobe nao encontrado no PATH. Instale com: winget install Gyan.FFmpeg 1>&2
set "RC=1"
goto :finish

:fail_sync
set "RC=%errorlevel%"
if "%RC%"=="0" set "RC=1"
echo [FAIL] Sincronizacao de dependencias falhou ^(exit !RC!^). Verifique uv.lock, rede e pyproject.toml; tente novamente com --force. 1>&2
goto :finish

:fail_stamp
set "RC=%errorlevel%"
if "%RC%"=="0" set "RC=1"
echo [FAIL] Nao foi possivel gravar .venv\.vf_install_stamp ^(exit !RC!^). Verifique permissoes da pasta .venv. 1>&2
goto :finish

:fail_chromium
set "RC=%errorlevel%"
if "%RC%"=="0" set "RC=1"
echo [FAIL] playwright install chromium falhou ^(exit !RC!^). Verifique rede/cache e rode novamente com --force. 1>&2
goto :finish

:fail_quick_test
set "RC=%errorlevel%"
if "%RC%"=="0" set "RC=1"
echo [FAIL] Preparacao do TesteRapido falhou ^(exit !RC!^). Verifique mcp_registry.json e permissoes. 1>&2
goto :finish

:fail_doctor
set "RC=%errorlevel%"
if "%RC%"=="0" set "RC=1"
echo [FAIL] vf-studio doctor retornou falha critica ^(exit !RC!^). Veja warnings/fix_hints no JSON acima. 1>&2
goto :finish

:fail_smoke
set "RC=%errorlevel%"
if "%RC%"=="0" set "RC=1"
echo [FAIL] scripts/run_tests.py smoke falhou ^(exit !RC!^). Corrija os testes indicados e rode novamente. 1>&2
goto :finish

:fail_showcase
set "RC=%errorlevel%"
if "%RC%"=="0" set "RC=1"
echo [FAIL] Mini-showcase sintetico falhou ^(exit !RC!^). Rode tools/run_full_showcase.py --synthetic-only para o detalhe. 1>&2
goto :finish

:finish
if not defined RC set "RC=1"
if not "%RC%"=="0" call :maybe_wait
endlocal & exit /b %RC%


:maybe_wait
if "%NO_PAUSE%"=="1" goto :eof
if /I "%VF_NO_PAUSE%"=="1" goto :eof
if not "%CI%"=="" goto :eof
powershell -NoProfile -Command "if ([Console]::IsInputRedirected -or [Console]::IsOutputRedirected -or -not [Environment]::UserInteractive) { exit 0 } else { exit 1 }" 2>nul
if not errorlevel 1 goto :eof
pause
goto :eof
````

## File: mcp_registry.json
````json
{
  "schema_version": 2,
  "workspace_version": "1.0.15",
  "packages": [
    {
      "name": "vf-core",
      "path": "packages/vf-core",
      "extras": [
        "asr",
        "vision"
      ],
      "health_entry": "vf-core",
      "health_args": [
        "health"
      ]
    },
    {
      "name": "vf-cut",
      "path": "packages/vf-cut",
      "extras": [
        "align"
      ],
      "health_entry": "vf-cut",
      "health_args": [
        "health"
      ]
    },
    {
      "name": "vf-decup",
      "path": "packages/vf-decup",
      "extras": [
        "align"
      ],
      "health_entry": "vf-decup",
      "health_args": [
        "health"
      ]
    },
    {
      "name": "vf-vault",
      "path": "packages/vf-vault",
      "extras": [
        "ai"
      ],
      "health_entry": "vf-vault",
      "health_args": [
        "doctor",
        "--json"
      ]
    },
    {
      "name": "vf-planner",
      "path": "packages/vf-planner",
      "extras": [],
      "health_entry": "vf-planner",
      "health_args": [
        "health"
      ]
    },
    {
      "name": "vf-mograph",
      "path": "packages/vf-mograph",
      "extras": [
        "matte"
      ],
      "health_entry": "vf-mograph",
      "health_args": [
        "health"
      ]
    },
    {
      "name": "vf-broll",
      "path": "packages/vf-broll",
      "extras": [],
      "health_entry": "vf-broll",
      "health_args": [
        "health"
      ]
    },
    {
      "name": "vf-audio",
      "path": "packages/vf-audio",
      "extras": [],
      "health_entry": "vf-audio",
      "health_args": [
        "health"
      ]
    },
    {
      "name": "vf-captions",
      "path": "packages/vf-captions",
      "extras": [
        "asr",
        "align"
      ],
      "health_entry": "vf-captions",
      "health_args": [
        "health"
      ]
    },
    {
      "name": "vf-shorts",
      "path": "packages/vf-shorts",
      "extras": [],
      "health_entry": "vf-shorts",
      "health_args": [
        "health"
      ]
    },
    {
      "name": "vf-orchestrator",
      "path": "packages/vf-orchestrator",
      "extras": [],
      "health_entry": "vf-studio",
      "health_args": [
        "health"
      ]
    }
  ],
  "mcps": [
    {
      "name": "vf-cut",
      "project": "packages/vf-cut",
      "extras": [
        "align"
      ],
      "entry": "vf-cut-mcp",
      "guide": "packages/vf-cut/AGENTS.md"
    },
    {
      "name": "vf-decup",
      "project": "packages/vf-decup",
      "extras": [
        "align"
      ],
      "entry": "vf-decup-mcp",
      "aliases": [
        "vf_decup-mcp"
      ],
      "guide": "packages/vf-decup/AGENTS.md"
    },
    {
      "name": "vf-vault",
      "project": "packages/vf-vault",
      "extras": [
        "ai"
      ],
      "entry": "vf-vault-mcp",
      "guide": "packages/vf-vault/AGENTS.md"
    },
    {
      "name": "vf-planner",
      "project": "packages/vf-planner",
      "extras": [],
      "entry": "vf-planner-mcp",
      "guide": "packages/vf-planner/AGENTS.md"
    },
    {
      "name": "vf-mograph",
      "project": "packages/vf-mograph",
      "extras": [
        "matte"
      ],
      "entry": "vf-mograph-mcp",
      "guide": "packages/vf-mograph/AGENTS.md"
    },
    {
      "name": "vf-broll",
      "project": "packages/vf-broll",
      "extras": [],
      "entry": "vf-broll-mcp",
      "guide": "packages/vf-broll/AGENTS.md"
    },
    {
      "name": "vf-audio",
      "project": "packages/vf-audio",
      "extras": [],
      "entry": "vf-audio-mcp",
      "guide": "packages/vf-audio/AGENTS.md"
    },
    {
      "name": "vf-captions",
      "project": "packages/vf-captions",
      "extras": [
        "asr",
        "align"
      ],
      "entry": "vf-captions-mcp",
      "guide": "packages/vf-captions/AGENTS.md"
    },
    {
      "name": "vf-shorts",
      "project": "packages/vf-shorts",
      "extras": [],
      "entry": "vf-shorts-mcp",
      "guide": "packages/vf-shorts/AGENTS.md"
    },
    {
      "name": "vf-orchestrator",
      "project": "packages/vf-orchestrator",
      "extras": [],
      "entry": "vf-studio-mcp",
      "guide": "packages/vf-orchestrator/AGENTS.md"
    }
  ],
  "profiles": {
    "all": [
      "vf-cut",
      "vf-decup",
      "vf-vault",
      "vf-mograph",
      "vf-broll",
      "vf-audio",
      "vf-captions",
      "vf-shorts",
      "vf-orchestrator",
      "vf-planner"
    ],
    "youtube": [
      "vf-orchestrator",
      "vf-cut",
      "vf-decup",
      "vf-captions",
      "vf-broll",
      "vf-audio",
      "vf-mograph",
      "vf-planner"
    ],
    "shorts": [
      "vf-orchestrator",
      "vf-cut",
      "vf-decup",
      "vf-captions",
      "vf-broll",
      "vf-audio",
      "vf-shorts",
      "vf-planner"
    ],
    "vault": [
      "vf-vault",
      "vf-broll",
      "vf-audio"
    ],
    "minimal": [
      "vf-cut",
      "vf-captions"
    ]
  },
  "recipes": [
    {
      "name": "teste-completo",
      "source": "recipes/teste_completo.md",
      "description": "Executa teste completo de todos os MCPs instalados sobre o video na pasta raiz"
    },
    {
      "name": "decupar",
      "source": "recipes/decupar.md",
      "description": "Decupa o video da pasta raiz em modo 2b sem gerar MP4"
    },
    {
      "name": "youtube",
      "source": "recipes/youtube.md",
      "description": "Monta o video longo completo em um unico kdenlive cumulativo"
    },
    {
      "name": "shorts",
      "source": "recipes/shorts.md",
      "description": "Cria 3 Shorts 9:16 distintos a partir do video longo"
    },
    {
      "name": "paula-simples",
      "source": "recipes/paula_simples.md",
      "description": "Video longo limpo so com voz, camera hibrida e legendas smart contidas"
    },
    {
      "name": "paula-full",
      "source": "recipes/paula_full.md",
      "description": "Video longo completo com B-roll denso, camera hibrida e legendas frequentes"
    },
    {
      "name": "dark-channel",
      "source": "recipes/dark_channel.md",
      "description": "Video faceless com B-roll cobrindo 100% e hide_v1, aceita audio puro"
    },
    {
      "name": "tech-demo",
      "source": "recipes/tech_demo.md",
      "description": "Demo tecnica com graficos de codigo e camera semantica"
    },
    {
      "name": "news-rapido",
      "source": "recipes/news_rapido.md",
      "description": "Video de noticias agil com camera hibrida e legendas frequentes"
    },
    {
      "name": "aula-limpa",
      "source": "recipes/aula_limpa.md",
      "description": "Aula direta so com voz tratada e capitulos para publicar"
    },
    {
      "name": "short-viral",
      "source": "recipes/short_viral.md",
      "description": "Short viral de apresentador com camera ativa e B-rolls rapidos"
    },
    {
      "name": "short-demo",
      "source": "recipes/short_demo.md",
      "description": "Short tecnico com tela embaixo e cards de codigo"
    },
    {
      "name": "short-split-broll",
      "source": "recipes/short_split_broll.md",
      "description": "Short dividido com B-roll rotativo na metade inferior"
    },
    {
      "name": "short-dark",
      "source": "recipes/short_dark.md",
      "description": "Short faceless com B-roll cobrindo 100% do video"
    },
    {
      "name": "testar-vf-decup",
      "source": "recipes/testar_vf_decup.md",
      "description": "Testa o motor vf-decupp de ponta a ponta sem gerar MP4"
    }
  ]
}
````

## File: tools/vf_studio_setup.py
````python
"""Unified VideoFlow 1.0.15 setup, registry and local OpenCode preparer.

The script is intentionally stdlib-only so it can run directly with
``uv run --no-project python tools/vf_studio_setup.py ...`` before the
workspace has been synchronized. It resolves every package under
``packages/<name>``, supports ``--lite`` (drops heavy CUDA/SigLIP extras),
merges local ``opencode.json`` without touching global configs, installs
``.opencode/commands/*.md`` (com espelho ``.opencode/command/*.md``)
and creates ``TesteRapido/`` automatically.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any
from uuid import uuid4

Runner = Callable[..., subprocess.CompletedProcess[str]]

_HEAVY_EXTRAS = frozenset({"ai", "align", "asr", "matte", "vision"})
_ALLOWED_PROFILES = ("all", "youtube", "shorts", "vault", "minimal")
_RESULTADOS_COMMAND_FALLBACK = """---
description: Auditoria detalhada de resultados de execuções MCP com referências exatas
---

# /resultados — Auditoria detalhada de execuções

Execute `studio_resultados` (vf-orchestrator) ou
`uv run python tools/audit_results.py "<pasta>"` e apresente todos os erros,
problemas, avisos, inconsistências e melhorias priorizadas com referências
exatas (`arquivo:chave=valor`) e o `RESULTADOS_AUDITORIA.md` gerado.
"""


class SetupError(RuntimeError):
    """Raised when the workspace install/registration cannot proceed."""


def workspace_root() -> Path:
    return Path(__file__).resolve().parents[1]


def load_registry(root: Path | None = None) -> dict[str, Any]:
    base = Path(root) if root is not None else workspace_root()
    path = base / "mcp_registry.json"
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        raise SetupError(f"invalid registry: {exc}") from exc
    if not isinstance(payload, dict):
        raise SetupError("mcp_registry.json must contain an object")
    if not isinstance(payload.get("packages"), list):
        raise SetupError("mcp_registry.json packages must be a list")
    if not isinstance(payload.get("mcps"), list):
        raise SetupError("mcp_registry.json mcps must be a list")
    return payload


def _version_key(suffix: str) -> tuple[int, ...]:
    parts: list[int] = []
    for chunk in suffix.replace("-", ".").split("."):
        digits = "".join(character for character in chunk if character.isdigit())
        parts.append(int(digits) if digits else 0)
    return tuple(parts)


def _resolve_package_dir(root: Path, declared_path: str) -> Path:
    """Resolve a registry package dir under ``packages/`` or versioned siblings."""
    base = Path(root)
    declared = str(declared_path).strip()
    if not declared:
        raise SetupError("package_dir_missing: <empty>")
    raw = Path(declared)
    exact = raw if raw.is_absolute() else base / raw
    if exact.is_dir():
        return exact

    name = raw.name
    fallback_candidates = [exact.parent, base / "packages", base]
    searched: set[Path] = set()
    for parent in fallback_candidates:
        parent_key = parent.resolve() if parent.exists() else parent
        if parent_key in searched:
            continue
        searched.add(parent_key)
        normalized = parent / name
        if normalized.is_dir():
            return normalized
        if not parent.is_dir():
            continue
        candidates: list[tuple[tuple[int, ...], Path]] = []
        for candidate in parent.glob(f"{name}-*"):
            if not candidate.is_dir():
                continue
            if not (candidate / "pyproject.toml").is_file():
                continue
            suffix = candidate.name[len(name) + 1 :]
            candidates.append((_version_key(suffix), candidate))
        if candidates:
            candidates.sort(key=lambda item: item[0], reverse=True)
            return candidates[0][1]
    raise SetupError(f"package_dir_missing: {declared}")


def _guide_source_path(
    root: Path,
    mcp: Mapping[str, Any],
    project_dir: Path,
) -> Path:
    guide = Path(str(mcp["guide"]))
    direct = guide if guide.is_absolute() else Path(root) / guide
    if direct.is_file():
        return direct
    project = str(mcp["project"])
    project_name = Path(project).name
    if guide.parts and guide.parts[0] == "packages" and len(guide.parts) > 2:
        candidate = project_dir.joinpath(*guide.parts[2:])
        if candidate.is_file():
            return candidate
    if guide.parts and guide.parts[0] in {project, project_name}:
        candidate = project_dir.joinpath(*guide.parts[1:])
        if candidate.is_file():
            return candidate
    candidate = project_dir / "AGENTS.md"
    if candidate.is_file():
        return candidate
    return direct


def _extras_args(extras: Sequence[str]) -> list[str]:
    result: list[str] = []
    for extra in extras:
        result.extend(["--extra", str(extra)])
    return result


def _effective_extras(extras: Sequence[str], *, lite: bool) -> list[str]:
    if not lite:
        return [str(item) for item in extras]
    return [str(item) for item in extras if str(item) not in _HEAVY_EXTRAS]


def _uv() -> str:
    found = shutil.which("uv")
    if found is None:
        raise SetupError("uv_not_found")
    return found


def _runner(runner: Runner | None) -> Runner:
    return runner or subprocess.run


def _find_package(registry: Mapping[str, Any], name: str) -> dict[str, Any] | None:
    for package in registry.get("packages", []):
        if isinstance(package, Mapping) and package.get("name") == name:
            return dict(package)
    return None


def sync_packages(
    root: Path | None = None,
    *,
    runner: Runner | None = None,
    lite: bool = False,
    dry_run: bool = False,
) -> list[list[str]]:
    base = Path(root) if root is not None else workspace_root()
    registry = load_registry(base)
    uv = _uv()
    commands: list[list[str]] = []
    for package in registry.get("packages", []):
        if not isinstance(package, Mapping):
            continue
        project = _resolve_package_dir(base, str(package["path"]))
        extras = _effective_extras(package.get("extras", []), lite=lite)
        command = [
            uv,
            "sync",
            "--project",
            str(project),
            *_extras_args(extras),
        ]
        commands.append(command)
        if not dry_run:
            _runner(runner)(command, check=True)
    return commands


def health_packages(
    root: Path | None = None,
    *,
    runner: Runner | None = None,
    lite: bool = False,
    dry_run: bool = False,
    strict: bool = True,
) -> list[list[str]]:
    base = Path(root) if root is not None else workspace_root()
    registry = load_registry(base)
    uv = _uv()
    commands: list[list[str]] = []
    for package in registry.get("packages", []):
        if not isinstance(package, Mapping):
            continue
        entry = package.get("health_entry")
        if not entry:
            continue
        project = _resolve_package_dir(base, str(package["path"]))
        extras = _effective_extras(package.get("extras", []), lite=lite)
        health_args = package.get("health_args") or ["health"]
        command = [
            uv,
            "run",
            "--project",
            str(project),
            *_extras_args(extras),
            str(entry),
            *[str(item) for item in health_args],
        ]
        commands.append(command)
        if dry_run:
            continue
        try:
            _runner(runner)(command, check=True)
        except Exception:  # noqa: BLE001 - strict/lite mode decide below
            if strict:
                raise
    return commands


def playwright_command(root: Path | None = None) -> list[str]:
    base = Path(root) if root is not None else workspace_root()
    registry = load_registry(base)
    package = _find_package(registry, "vf-mograph")
    if package is None:
        package = {"path": "packages/vf-mograph"}
    project = _resolve_package_dir(base, str(package["path"]))
    return [
        _uv(),
        "run",
        "--project",
        str(project),
        "python",
        "-m",
        "playwright",
        "install",
        "chromium",
    ]


def install_chromium(
    root: Path | None = None,
    *,
    runner: Runner | None = None,
    dry_run: bool = False,
) -> list[str]:
    command = playwright_command(root)
    if not dry_run:
        _runner(runner)(command, check=True)
    return command


def _global_config_dirs() -> list[Path]:
    roots: list[Path] = [(Path.home() / ".config" / "opencode").resolve()]
    xdg = os.environ.get("XDG_CONFIG_HOME", "").strip()
    if xdg:
        roots.append((Path(xdg).expanduser() / "opencode").resolve())
    appdata = os.environ.get("APPDATA", "").strip()
    if appdata:
        roots.append((Path(appdata).expanduser() / "opencode").resolve())
    deduped: list[Path] = []
    for root in roots:
        if root not in deduped:
            deduped.append(root)
    return deduped


def _is_global(target: Path) -> bool:
    resolved = Path(target).expanduser().resolve()
    for global_dir in _global_config_dirs():
        if resolved == global_dir or global_dir in resolved.parents:
            return True
    return False


def _read_config(path: Path) -> dict[str, Any]:
    try:
        text = Path(path).read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise SetupError(f"cannot read {path}: {exc}") from exc
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        raise SetupError(f"invalid JSON in {path}: {exc}") from exc
    if not isinstance(payload, dict):
        raise SetupError(f"{path} must contain a JSON object")
    return payload


def _normalized_command_path(path: Path) -> str:
    return str(path).replace("\\", "/").casefold()


def _prune_stale_workspace_mcps(
    mcp_config: dict[str, Any],
    registry: Mapping[str, Any],
    base: Path,
) -> None:
    """Remove legacy workspace commands pointing to missing packages/Legado."""
    registered_names = {
        str(mcp.get("name") or "")
        for mcp in registry.get("mcps", [])
        if isinstance(mcp, Mapping)
    }
    valid_dirs: set[str] = set()
    for mcp in registry.get("mcps", []):
        if not isinstance(mcp, Mapping):
            continue
        try:
            project = _resolve_package_dir(base, str(mcp["project"]))
        except SetupError:
            continue
        valid_dirs.add(_normalized_command_path(project.resolve()))
    packages_root = _normalized_command_path((base / "packages").resolve())
    for name in list(mcp_config):
        if name in registered_names:
            continue
        entry = mcp_config.get(name)
        if not isinstance(entry, Mapping):
            continue
        command = entry.get("command")
        if not isinstance(command, list):
            continue
        tokens = [str(token).replace("\\", "/").casefold() for token in command]
        if any("legado/" in token or token.endswith("/legado") for token in tokens):
            mcp_config.pop(name, None)
            continue
        package_tokens = [
            token
            for token in tokens
            if packages_root in token or "/packages/vf-" in token
        ]
        if package_tokens and not any(
            any(valid in token for valid in valid_dirs)
            for token in package_tokens
        ):
            mcp_config.pop(name, None)


def _write_config(path: Path, payload: dict[str, Any]) -> None:
    target = Path(path)
    had_bom = False
    try:
        had_bom = target.is_file() and target.read_bytes()[:3] == b"\xef\xbb\xbf"
    except OSError:
        had_bom = False
    temporary = target.with_name(f".{target.name}.{uuid4().hex}.tmp")
    try:
        temporary.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8-sig" if had_bom else "utf-8",
        )
        delays = (0.02, 0.05, 0.10, 0.20, 0.40)
        for attempt in range(len(delays) + 1):
            try:
                os.replace(temporary, target)
                break
            except PermissionError:
                if attempt >= len(delays):
                    raise
                time.sleep(delays[attempt])
    finally:
        temporary.unlink(missing_ok=True)


def _mcp_command(
    root: Path,
    mcp: Mapping[str, Any],
    *,
    project_dir: Path | None = None,
    lite: bool = False,
) -> list[str]:
    project = project_dir or _resolve_package_dir(root, str(mcp["project"]))
    extras = _effective_extras(mcp.get("extras", []), lite=lite)
    return [
        "uv",
        "run",
        "--project",
        str(project),
        *_extras_args(extras),
        str(mcp["entry"]),
    ]


def _combined_agents(
    mcps: Sequence[Mapping[str, Any]],
    recipes: Sequence[Mapping[str, Any]] | None = None,
) -> str:
    lines = [
        "# VideoFlow 1.0.15 — MCPs locais",
        "",
        "Esta pasta reúne os MCPs do workspace VideoFlow 1.0.15:",
        "",
    ]
    for mcp in mcps:
        lines.append(
            f"- `{mcp['name']}` — guia em `MCP_GUIDES/{mcp['name']}-AGENTS.md`"
        )
    for recipe in recipes or []:
        name = str(recipe.get("name") or "")
        if not name:
            continue
        lines.append(f"- `{name}` — receita em `MCP_GUIDES/{name}.md`")
    lines.extend(
        [
            "",
            "Para rodar o teste completo sobre o vídeo da pasta raiz, use",
            "`/teste-completo` ou siga `MCP_GUIDES/teste-completo.md`.",
            "Para auditoria detalhada de resultados, use `/resultados <pasta>`.",
            "O orquestrador unificado também está disponível via `vf-studio`.",
            "Nunca altere o `opencode.json` global do usuário.",
            "",
        ]
    )
    return "\n".join(lines)


def _install_resultados_command(
    base: Path,
    target: Path,
) -> tuple[Path, Path]:
    source = base / ".opencode" / "commands" / "resultados.md"
    body = (
        source.read_text(encoding="utf-8")
        if source.is_file()
        else _RESULTADOS_COMMAND_FALLBACK
    )
    commands_dir = target / ".opencode" / "commands"
    commands_dir.mkdir(parents=True, exist_ok=True)
    destination = commands_dir / "resultados.md"
    destination.write_text(body, encoding="utf-8")
    mirror_dir = target / ".opencode" / "command"
    mirror_dir.mkdir(parents=True, exist_ok=True)
    mirror = mirror_dir / "resultados.md"
    mirror.write_text(body, encoding="utf-8")
    return destination.resolve(), mirror.resolve()


def register_mcps(
    target_dir: str | Path,
    *,
    root: Path | None = None,
    create: bool = False,
    mcp_names: Sequence[str] | None = None,
    profile: str | None = None,
    lite: bool = False,
    dry_run: bool = False,
) -> dict[str, Any]:
    base = Path(root) if root is not None else workspace_root()
    target = Path(target_dir).expanduser().resolve()
    if _is_global(target):
        raise SetupError("global_config_forbidden")
    if target.exists() and not target.is_dir():
        raise SetupError(f"target is not a directory: {target}")
    if not target.exists() and not create and not dry_run:
        raise SetupError(f"target directory does not exist: {target}")

    registry = load_registry(base)
    resolved_profile = profile or "all"
    mcps_raw = [dict(item) for item in registry.get("mcps", []) if isinstance(item, Mapping)]
    names_in_registry = [str(mcp.get("name") or "") for mcp in mcps_raw]
    if mcp_names is not None:
        selected_names: list[str] | None = [str(name) for name in mcp_names]
    elif profile is not None:
        profiles = registry.get("profiles") or {}
        if profile not in profiles:
            raise SetupError("unknown_profile")
        selected_names = [str(name) for name in profiles[profile]]
    else:
        selected_names = None
    selected = [
        mcp
        for mcp in mcps_raw
        if selected_names is None or mcp.get("name") in selected_names
    ]
    if selected_names is not None and len(selected) != len(set(selected_names)):
        raise SetupError("missing_registered_mcp")
    if selected_names is not None and any(
        name not in names_in_registry for name in selected_names
    ):
        raise SetupError("missing_registered_mcp")

    project_dirs: dict[str, Path] = {}
    available: list[dict[str, Any]] = []
    for mcp in selected:
        name = str(mcp.get("name") or "")
        try:
            project_dir = _resolve_package_dir(base, str(mcp["project"]))
        except SetupError:
            raise SetupError("missing_registered_mcp") from None
        guide_source = _guide_source_path(base, mcp, project_dir)
        if not guide_source.is_file():
            raise SetupError("missing_registered_mcp")
        project_dirs[name] = project_dir
        available.append(mcp)
    expected_names = [str(mcp["name"]) for mcp in selected]
    if {str(mcp["name"]) for mcp in available} != set(expected_names):
        raise SetupError("missing_registered_mcp")

    if not target.exists() and not dry_run:
        target.mkdir(parents=True, exist_ok=True)

    recipe_entries: list[dict[str, str]] = []
    for recipe in registry.get("recipes") or []:
        if not isinstance(recipe, Mapping):
            continue
        name = str(recipe.get("name") or "").strip()
        source_rel = str(recipe.get("source") or "").strip()
        if not name or not source_rel:
            continue
        source = base / source_rel
        if not source.is_file():
            continue
        recipe_entries.append(
            {
                "name": name,
                "source": str(source),
                "description": str(recipe.get("description") or name),
            }
        )

    config_path = target / "opencode.json"
    plan_entries: dict[str, Any] = {}
    if dry_run:
        for mcp in available:
            name = str(mcp["name"])
            plan_entries[name] = {
                "type": "local",
                "command": _mcp_command(
                    base,
                    mcp,
                    project_dir=project_dirs[name],
                    lite=lite,
                ),
                "enabled": True,
                "environment": {
                    "PYTHONUTF8": "1",
                    "PYTHONIOENCODING": "utf-8",
                },
            }
        return {
            "ok": True,
            "dry_run": True,
            "target_dir": str(target),
            "opencode_json": str(config_path.resolve()),
            "backup": None,
            "mcps": expected_names,
            "profile": resolved_profile,
            "command_entries": plan_entries,
            "agents_md": None,
            "guides": [],
            "recipes": recipe_entries,
            "resultados_command": str(
                (target / ".opencode" / "commands" / "resultados.md").resolve()
            ),
            "resultados_command_mirror": str(
                (target / ".opencode" / "command" / "resultados.md").resolve()
            ),
            "warnings": [] if available else ["no_mcp_present"],
        }

    backup_path = target / "opencode.json.bak"
    backup: str | None = None
    if config_path.is_file():
        payload = _read_config(config_path)
        shutil.copy2(config_path, backup_path)
        backup = str(backup_path.resolve())
    else:
        payload = {
            "$schema": "https://opencode.ai/config.json",
            "mcp": {},
        }
    mcp_config = payload.get("mcp")
    if mcp_config is None:
        mcp_config = {}
        payload["mcp"] = mcp_config
    if not isinstance(mcp_config, dict):
        raise SetupError(f"mcp in {config_path} must be a JSON object")
    _prune_stale_workspace_mcps(mcp_config, registry, base)

    for mcp in available:
        name = str(mcp["name"])
        existing = mcp_config.get(name)
        entry: dict[str, Any] = dict(existing) if isinstance(existing, dict) else {}
        environment = entry.get("environment")
        environment = dict(environment) if isinstance(environment, dict) else {}
        environment["PYTHONUTF8"] = "1"
        environment["PYTHONIOENCODING"] = "utf-8"
        entry.update(
            {
                "type": "local",
                "command": _mcp_command(
                    base,
                    mcp,
                    project_dir=project_dirs[name],
                    lite=lite,
                ),
                "enabled": True,
                "environment": environment,
            }
        )
        mcp_config[name] = entry
    _write_config(config_path, payload)
    written = _read_config(config_path)
    written_mcp = written.get("mcp")
    if not isinstance(written_mcp, dict) or any(
        name not in written_mcp for name in expected_names
    ):
        raise SetupError("missing_registered_mcp")

    guides_dir = target / "MCP_GUIDES"
    guides: list[str] = []
    for mcp in available:
        name = str(mcp["name"])
        guide = _guide_source_path(base, mcp, project_dirs[name])
        guides_dir.mkdir(parents=True, exist_ok=True)
        destination = guides_dir / f"{name}-AGENTS.md"
        shutil.copyfile(guide, destination)
        guides.append(str(destination.resolve()))

    installed_recipes: list[dict[str, Any]] = []
    for recipe in recipe_entries:
        name = recipe["name"]
        source = Path(recipe["source"])
        guides_dir.mkdir(parents=True, exist_ok=True)
        guide_dest = guides_dir / f"{name}.md"
        shutil.copyfile(source, guide_dest)
        commands_dir = target / ".opencode" / "commands"
        commands_dir.mkdir(parents=True, exist_ok=True)
        command_dest = commands_dir / f"{name}.md"
        body = source.read_text(encoding="utf-8")
        command_body = (
            f"---\ndescription: {recipe['description']}\n---\n\n{body}"
        )
        command_dest.write_text(command_body, encoding="utf-8")
        command_mirror_dir = target / ".opencode" / "command"
        command_mirror_dir.mkdir(parents=True, exist_ok=True)
        command_mirror = command_mirror_dir / f"{name}.md"
        command_mirror.write_text(command_body, encoding="utf-8")
        installed_recipes.append(
            {
                "name": name,
                "guide": str(guide_dest.resolve()),
                "command": str(command_dest.resolve()),
                "command_mirror": str(command_mirror.resolve()),
            }
        )

    resultado_command, resultado_mirror = _install_resultados_command(
        base,
        target,
    )

    agents_path = target / "AGENTS.md"
    agents_created: str | None = None
    if available and not agents_path.exists():
        agents_path.write_text(
            _combined_agents(available, installed_recipes),
            encoding="utf-8",
        )
        agents_created = str(agents_path.resolve())

    return {
        "ok": True,
        "dry_run": False,
        "target_dir": str(target),
        "opencode_json": str(config_path.resolve()),
        "backup": backup,
        "mcps": expected_names,
        "profile": resolved_profile,
        "agents_md": agents_created,
        "guides": guides,
        "recipes": installed_recipes,
        "resultados_command": str(resultado_command),
        "resultados_command_mirror": str(resultado_mirror),
        "warnings": [] if available else ["no_mcp_present"],
    }


def create_quick_test(
    root: Path | None = None,
    *,
    lite: bool = False,
    dry_run: bool = False,
) -> dict[str, Any]:
    base = Path(root) if root is not None else workspace_root()
    target = base / "TesteRapido"
    if dry_run:
        return {
            "ok": True,
            "dry_run": True,
            "quick_test_dir": str(target.resolve()),
            "readme": str((target / "LEIA-ME.txt").resolve()),
            "vault_seed_dir": str((target / "vault_seed").resolve()),
        }
    summary = register_mcps(
        target,
        root=base,
        create=True,
        profile="all",
        lite=lite,
    )
    vault_seed = target / "vault_seed"
    vault_seed.mkdir(parents=True, exist_ok=True)
    seed_readme = vault_seed / "LEIA-ME.txt"
    if not seed_readme.exists():
        seed_readme.write_text(
            "\n".join(
                [
                    "vault_seed do VideoFlow 1.0.15",
                    "",
                    "Coloque aqui assets locais (vídeos, fotos, SFX, músicas)",
                    "para ingerir no vf-vault durante o teste/showcase.",
                    "",
                ]
            ),
            encoding="utf-8",
        )
    readme = target / "LEIA-ME.txt"
    if not readme.exists():
        readme.write_text(
            "\n".join(
                [
                    "TesteRapido do VideoFlow 1.0.15",
                    "",
                    "Abra o OpenCode nesta pasta para testar os MCPs.",
                    "Config local: opencode.json | Guias: MCP_GUIDES/",
                    "",
                    "Coloque um vídeo (.mp4/.mkv/.mov) na raiz desta pasta e",
                    "digite /teste-completo (ou rode `videoflow.bat "
                    "test-quick`).",
                    "Comando instalado: .opencode/commands/teste-completo.md",
                    "Também disponível: /testar-vf-decupp "
                    "(.opencode/commands/testar-vf-decupp.md)",
                    "Espelho compatível: .opencode/command/*.md",
                    "Seed local do Vault: vault_seed/",
                    "",
                    "Showcase dual (vf-cut + vf-decup):",
                    "  videoflow.bat test-showcase --synthetic",
                    "  saidas: showcase_out/vf_cut/<stem>_vf_cut_final.kdenlive,",
                    "          showcase_out/vf_decup/<stem>_vf_decup_final.kdenlive,",
                    "          showcase_out/decup_comparison.html",
                    "Planejamento editorial: vf-planner (edit_plan.json).",
                    "",
                    "Também disponível: `vf-studio` (orquestrador unificado).",
                    "Receitas: /decupar, /youtube, /shorts.",
                    "",
                ]
            ),
            encoding="utf-8",
        )
    summary["quick_test_dir"] = str(target.resolve())
    summary["readme"] = str(readme.resolve())
    summary["vault_seed_dir"] = str(vault_seed.resolve())
    summary["vault_seed_readme"] = str(seed_readme.resolve())
    return summary


def install_all(
    root: Path | None = None,
    *,
    runner: Runner | None = None,
    quick_test: bool = True,
    lite: bool = False,
    dry_run: bool = False,
) -> dict[str, Any]:
    base = Path(root) if root is not None else workspace_root()
    synced = sync_packages(base, runner=runner, lite=lite, dry_run=dry_run)
    browser_command = playwright_command(base)
    if not dry_run:
        install_chromium(base, runner=runner, dry_run=False)
    checked = health_packages(
        base,
        runner=runner,
        lite=lite,
        dry_run=dry_run,
        strict=not lite,
    )
    summary: dict[str, Any] = {
        "ok": True,
        "dry_run": dry_run,
        "lite": lite,
        "root": str(base),
        "synced": synced,
        "browser_install": browser_command,
        "health": checked,
    }
    if quick_test:
        summary["quick_test"] = create_quick_test(
            base,
            lite=lite,
            dry_run=dry_run,
        )
    return summary


def prepare_folder(
    target_dir: str | Path,
    *,
    root: Path | None = None,
    create: bool = False,
    sync: bool = True,
    runner: Runner | None = None,
    mcp_names: Sequence[str] | None = None,
    profile: str | None = None,
    lite: bool = False,
    dry_run: bool = False,
) -> dict[str, Any]:
    base = Path(root) if root is not None else workspace_root()
    target = Path(target_dir).expanduser().resolve()
    if _is_global(target):
        raise SetupError("global_config_forbidden")
    synced = (
        sync_packages(base, runner=runner, lite=lite, dry_run=dry_run)
        if sync
        else []
    )
    summary = register_mcps(
        target,
        root=base,
        create=create,
        mcp_names=mcp_names,
        profile=profile,
        lite=lite,
        dry_run=dry_run,
    )
    summary["synced"] = synced
    return summary


def health_dry_run(
    root: Path | None = None,
    *,
    lite: bool = False,
) -> dict[str, Any]:
    base = Path(root) if root is not None else workspace_root()
    registry = load_registry(base)
    missing: list[str] = []
    package_names: list[str] = []
    for package in registry.get("packages", []):
        if not isinstance(package, Mapping):
            continue
        name = str(package.get("name") or "")
        package_names.append(name)
        try:
            project = _resolve_package_dir(base, str(package["path"]))
        except SetupError as exc:
            missing.append(str(exc))
            continue
        if not (project / "pyproject.toml").is_file():
            missing.append(f"missing_pyproject:{name}")
    mcp_names: list[str] = []
    for mcp in registry.get("mcps", []):
        if not isinstance(mcp, Mapping):
            continue
        name = str(mcp.get("name") or "")
        mcp_names.append(name)
        try:
            project = _resolve_package_dir(base, str(mcp["project"]))
        except SetupError as exc:
            missing.append(str(exc))
            continue
        guide = _guide_source_path(base, mcp, project)
        if not guide.is_file():
            missing.append(f"missing_guide:{name}")
    recipe_names: list[str] = []
    for recipe in registry.get("recipes") or []:
        if not isinstance(recipe, Mapping):
            continue
        source_rel = str(recipe.get("source") or "")
        recipe_names.append(str(recipe.get("name") or ""))
        if not source_rel or not (base / source_rel).is_file():
            missing.append(f"missing_recipe:{source_rel}")
    profiles = registry.get("profiles") or {}
    for profile_name in _ALLOWED_PROFILES:
        if profile_name not in profiles:
            missing.append(f"missing_profile:{profile_name}")
    for profile_name, names in profiles.items():
        if not isinstance(names, list):
            missing.append(f"invalid_profile:{profile_name}")
            continue
        for name in names:
            if str(name) not in mcp_names:
                missing.append(f"profile_unknown_mcp:{profile_name}:{name}")
    try:
        commands = health_packages(
            base,
            runner=None,
            lite=lite,
            dry_run=True,
            strict=False,
        )
    except SetupError as exc:
        missing.append(str(exc))
        commands = []
    return {
        "ok": not missing,
        "dry_run": True,
        "root": str(base),
        "schema_version": registry.get("schema_version"),
        "packages": package_names,
        "mcps": mcp_names,
        "profiles": sorted(profiles.keys()),
        "recipes": recipe_names,
        "commands": commands,
        "missing": missing,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="vf-studio-setup")
    subparsers = parser.add_subparsers(dest="command", required=True)

    install_parser = subparsers.add_parser("install")
    install_parser.add_argument("--no-quick-test", action="store_true")
    install_parser.add_argument("--dry-run", action="store_true")
    install_parser.add_argument("--lite", action="store_true")

    prepare_parser = subparsers.add_parser("prepare")
    prepare_parser.add_argument("target_dir")
    prepare_parser.add_argument("--create", action="store_true")
    prepare_parser.add_argument("--no-sync", action="store_true")
    prepare_parser.add_argument("--profile", default="all")
    prepare_parser.add_argument("--dry-run", action="store_true")
    prepare_parser.add_argument("--lite", action="store_true")

    quick_parser = subparsers.add_parser("quick-test")
    quick_parser.add_argument("--dry-run", action="store_true")
    quick_parser.add_argument("--lite", action="store_true")

    health_parser = subparsers.add_parser("health")
    health_parser.add_argument("--dry-run", action="store_true")
    health_parser.add_argument("--lite", action="store_true")
    health_parser.add_argument("--json", action="store_true")

    args = parser.parse_args(argv)
    try:
        if args.command == "install":
            summary = install_all(
                quick_test=not args.no_quick_test,
                lite=bool(args.lite),
                dry_run=bool(args.dry_run),
            )
            rc = 0 if summary.get("ok") else 1
        elif args.command == "prepare":
            summary = prepare_folder(
                args.target_dir,
                create=bool(args.create),
                sync=not args.no_sync,
                profile=args.profile,
                lite=bool(args.lite),
                dry_run=bool(args.dry_run),
            )
            rc = 0 if summary.get("ok") else 1
        elif args.command == "quick-test":
            summary = create_quick_test(
                lite=bool(args.lite),
                dry_run=bool(args.dry_run),
            )
            rc = 0 if summary.get("ok") else 1
        else:
            if args.dry_run:
                summary = health_dry_run(lite=bool(args.lite))
            else:
                base = workspace_root()
                commands = health_packages(
                    base,
                    runner=None,
                    lite=bool(args.lite),
                    dry_run=False,
                    strict=True,
                )
                summary = {
                    "ok": True,
                    "dry_run": False,
                    "root": str(base),
                    "commands": commands,
                }
            rc = 0 if summary.get("ok") else 1
    except Exception as exc:  # noqa: BLE001 - CLI reports structured failure
        code = str(exc) if isinstance(exc, SetupError) else type(exc).__name__
        payload = {
            "ok": False,
            "error_code": code,
            "error": f"{type(exc).__name__}: {exc}",
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 1
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
````

## File: pyproject.toml
````toml
[project]
name = "videoflow-studio"
version = "1.0.15"
description = "VideoFlow Studio monorepo workspace"
requires-python = ">=3.11"
dependencies = []

[tool.uv]
package = false

[tool.uv.workspace]
members = ["packages/*"]

[tool.pytest.ini_options]
testpaths = ["packages", "tests"]
addopts = "-q --strict-markers"
asyncio_default_fixture_loop_scope = "function"
markers = [
    "smoke: fast critical-path smoke tier",
    "core: main functional core tier (non-extended/non-integration)",
    "extended: historical regression and WebUI extended tier",
    "integration: tests requiring melt or long media jobs",
    "ui: WebUI/UI tests",
    "real_media: golden smoke tests against real speech media and models",
]

[tool.ruff]
line-length = 100
target-version = "py311"
extend-exclude = ["Legado", ".venv"]

[tool.ruff.lint]
select = ["E", "F", "I", "UP", "B"]

[tool.ruff.lint.isort]
known-first-party = ["vf_core"]
````

## File: videoflow.bat
````batch
@echo off
setlocal enabledelayedexpansion
chcp 65001 >nul
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8:replace"
powershell -NoProfile -Command "$OutputEncoding = [Console]::InputEncoding = [Console]::OutputEncoding = [System.Text.Encoding]::UTF8" >nul 2>nul
cd /d "%~dp0"
if not defined HF_HUB_DISABLE_SYMLINKS_WARNING set "HF_HUB_DISABLE_SYMLINKS_WARNING=1"
if not defined UV_LINK_MODE set "UV_LINK_MODE=copy"
set "UV_HTTP_TIMEOUT=120"
set "PIP_DISABLE_PIP_VERSION_CHECK=1"
set "PIP_NO_INPUT=1"
set "VAULT_PORT=64011"
for %%I in ("%~dp0.") do set "ROOT=%%~fI"
set "NO_PAUSE=0"
if /I "%VF_NO_PAUSE%"=="1" set "NO_PAUSE=1"
if not "%CI%"=="" set "NO_PAUSE=1"

:parse_leading_flags
if "%~1"=="" goto :menu
if /I "%~1"=="--no-pause" (
  set "NO_PAUSE=1"
  shift
  goto :parse_leading_flags
)
set "CLI_MODE=1"
set "CMD=%~1"
shift

if /I "%CMD%"=="install" goto :mode_install
if /I "%CMD%"=="install-lite" goto :mode_install_lite
if /I "%CMD%"=="prepare" goto :mode_prepare
if /I "%CMD%"=="run" goto :mode_run
if /I "%CMD%"=="vault-ui" goto :mode_vault_ui
if /I "%CMD%"=="vault-stop" goto :mode_vault_stop
if /I "%CMD%"=="vault-import" goto :mode_vault_import
if /I "%CMD%"=="test-quick" goto :mode_test_quick
if /I "%CMD%"=="test-showcase" goto :mode_test_showcase
if /I "%CMD%"=="showcase" goto :mode_test_showcase
if /I "%CMD%"=="test" goto :mode_test
if /I "%CMD%"=="doctor" goto :mode_doctor
if /I "%CMD%"=="resultados" goto :mode_resultados
if /I "%CMD%"=="apis" goto :mode_apis
if /I "%CMD%"=="configure-apis" goto :mode_apis
if /I "%CMD%"=="repomix" goto :mode_repomix
if /I "%CMD%"=="release" goto :mode_release
if /I "%CMD%"=="clean" goto :mode_clean
goto :usage_error

:menu
set "INTERACTIVE=1"
set "CMD="
echo ==== VideoFlow 1.0.15 - videoflow.bat ====
echo Pasta: %ROOT%
echo [1] Instalar completo (extras + Playwright Chromium + TesteRapido)
echo [2] Instalar leve (--lite, sem extras CUDA/SigLIP pesados)
echo [3] Preparar pasta de edicao para OpenCode
echo [4] Abrir interface Web do Vault (vault-ui)
echo [5] Parar servidor do Vault e liberar porta 64011
echo [6] Teste rapido (preparar/atualizar TesteRapido)
echo [7] Teste showcase completo (todos os motores e efeitos)
echo [8] Diagnostico do ambiente (health/doctor)
echo [9] Configurar chaves de API (.env)
echo [10] Gerar repomix
echo [11] Gerar release Windows (ZIP + SHA256)
echo [12] Auditoria detalhada de resultados (/resultados)
echo [0] Sair
set "CHOICE="
set /p "CHOICE=Escolha: "
if "%CHOICE%"=="1" goto :mode_install
if "%CHOICE%"=="2" goto :mode_install_lite
if "%CHOICE%"=="3" goto :mode_prepare
if "%CHOICE%"=="4" goto :mode_vault_ui
if "%CHOICE%"=="5" goto :mode_vault_stop
if "%CHOICE%"=="6" goto :mode_test_quick
if "%CHOICE%"=="7" goto :mode_test_showcase
if "%CHOICE%"=="8" goto :mode_doctor
if "%CHOICE%"=="9" goto :mode_apis
if "%CHOICE%"=="10" goto :mode_repomix
if "%CHOICE%"=="11" goto :mode_release
if "%CHOICE%"=="12" goto :mode_resultados
if "%CHOICE%"=="0" exit /b 0
echo Opcao invalida.
goto :menu

:usage_error
echo Uso: videoflow.bat [install ^| install-lite ^| prepare ^<pasta^> ^| run ^<video^> [args] ^| vault-ui ^| vault-stop ^| vault-import ^| test-quick ^| test-showcase ^| showcase ^| test ^| doctor ^| resultados ^<pasta^> ^| apis ^| repomix ^| release ^| clean] 1>&2
exit /b 2

:mode_install
set "LITE_FLAG="
set "INSTALL_EXTRA="
goto :install_collect

:mode_install_lite
set "LITE_FLAG=--lite"
set "INSTALL_EXTRA="
goto :install_collect

:install_collect
if "%~1"=="" goto :install_common
if /I "%~1"=="--no-pause" (
  set "NO_PAUSE=1"
  shift
  goto :install_collect
)
set "INSTALL_EXTRA=!INSTALL_EXTRA! %1"
shift
goto :install_collect

:install_common
echo ============================================
echo  VideoFlow 1.0.15 - instalacao unificada
echo ============================================
where uv >nul 2>nul
if errorlevel 1 goto :install_install_uv
echo [1/7] uv encontrado.
goto :install_after_uv

:install_install_uv
echo [1/7] uv nao encontrado. Instalando...
powershell -NoProfile -ExecutionPolicy ByPass -Command "irm https://astral.sh/uv/install.ps1 | iex"
if errorlevel 1 goto :install_uv_fail
set "PATH=%USERPROFILE%\.local\bin;%PATH%"
where uv >nul 2>nul
if errorlevel 1 goto :install_uv_fail

:install_after_uv
echo [2/7] Encerrando MCPs antigos...
taskkill /F /IM vf-cut-mcp.exe >nul 2>nul
taskkill /F /IM vf-decup-mcp.exe >nul 2>nul
taskkill /F /IM vf-vault-mcp.exe >nul 2>nul
taskkill /F /IM vf-planner-mcp.exe >nul 2>nul
taskkill /F /IM vf-mograph-mcp.exe >nul 2>nul
taskkill /F /IM vf-broll-mcp.exe >nul 2>nul
taskkill /F /IM vf-audio-mcp.exe >nul 2>nul
taskkill /F /IM vf-captions-mcp.exe >nul 2>nul
taskkill /F /IM vf-shorts-mcp.exe >nul 2>nul
taskkill /F /IM vf-studio-mcp.exe >nul 2>nul
echo [3/7] Liberando porta 64011 via scripts\free_port.py...
uv run --no-project python "%ROOT%\scripts\free_port.py" --port 64011 --host 127.0.0.1 --wait 10
if errorlevel 1 goto :install_port_fail

echo [4/7] Importando chaves de API legadas (se existirem)...
uv run --project "%ROOT%\packages\vf-core" python "%ROOT%\tools\configure_apis.py" --import-legacy
if errorlevel 1 echo [AVISO] Importacao legada nao concluida; use videoflow.bat apis.
where ffmpeg >nul 2>nul
if errorlevel 1 goto :install_ffmpeg
where ffprobe >nul 2>nul
if errorlevel 1 goto :install_ffmpeg
echo [5/7] FFmpeg e ffprobe encontrados.
goto :install_ffmpeg_ready

:install_ffmpeg
echo [5/7] FFmpeg/ffprobe nao encontrados. Tentando instalar com winget...
where winget >nul 2>nul
if errorlevel 1 goto :install_no_winget
winget install Gyan.FFmpeg -e --accept-source-agreements --accept-package-agreements --silent
if errorlevel 1 goto :install_winget_fail
set "PATH=%LOCALAPPDATA%\Microsoft\WinGet\Links;%PATH%"
where ffmpeg >nul 2>nul
if errorlevel 1 goto :install_ffmpeg_fail
where ffprobe >nul 2>nul
if errorlevel 1 goto :install_ffmpeg_fail

:install_ffmpeg_ready
where melt >nul 2>nul
if errorlevel 1 (
  if exist "%PROGRAMFILES%\kdenlive\bin\melt.exe" (
    set "PATH=%PROGRAMFILES%\kdenlive\bin;%PATH%"
  ) else (
    echo [AVISO] melt/Kdenlive nao encontrado no PATH; o render opt-in via melt dependera dele.
  )
)
echo [6/7] Sincronizando pacotes, extras, MCPs e TesteRapido...
uv run --no-project python "%ROOT%\tools\vf_studio_setup.py" install %LITE_FLAG% !INSTALL_EXTRA!
if errorlevel 1 goto :install_setup_fail
echo [7/7] Smoke health check dos pacotes...
uv run --no-project python "%ROOT%\tools\vf_studio_setup.py" health
if errorlevel 1 goto :install_health_fail
echo [PASS] Health check concluido.
echo.
echo Instalacao concluida. TesteRapido criado/preparado na raiz.
echo Abra o OpenCode em TesteRapido\ e digite /teste-completo.
echo Chaves de API (opcional): videoflow.bat apis
echo.
set "RC=0"
goto :finish

:install_health_fail
echo [FAIL] Health check reportou falhas. Veja o JSON acima. 1>&2
set "RC=1"
goto :finish

:install_uv_fail
echo ERRO: falha ao instalar o uv. Feche e abra o instalador novamente. 1>&2
set "RC=1"
goto :finish

:install_port_fail
echo ERRO: nao foi possivel liberar a porta 64011. 1>&2
set "RC=1"
goto :finish

:install_no_winget
echo ERRO: winget indisponivel. Instale manualmente com: winget install Gyan.FFmpeg 1>&2
set "RC=1"
goto :finish

:install_winget_fail
echo ERRO: winget nao conseguiu instalar o FFmpeg. 1>&2
set "RC=1"
goto :finish

:install_ffmpeg_fail
echo ERRO: FFmpeg/ffprobe nao encontrados apos a instalacao. 1>&2
set "RC=1"
goto :finish

:install_setup_fail
echo ERRO: a instalacao unificada falhou. 1>&2
set "RC=1"
goto :finish

:mode_prepare
set "TARGET_DIR="
:prepare_parse_head
if "%~1"=="" goto :prepare_prompt_target
if /I "%~1"=="--no-pause" (
  set "NO_PAUSE=1"
  shift
  goto :prepare_parse_head
)
set "TARGET_DIR=%~1"
shift
goto :prepare_check_target
:prepare_prompt_target
set /p "TARGET_DIR=Digite o caminho completo da pasta de edicao: "
:prepare_check_target
if not defined TARGET_DIR goto :prepare_empty
set "PREP_ARGS="
:prepare_collect
if "%~1"=="" goto :prepare_run
if /I "%~1"=="--no-pause" (
  set "NO_PAUSE=1"
  shift
  goto :prepare_collect
)
set "PREP_ARGS=!PREP_ARGS! %1"
shift
goto :prepare_collect

:prepare_run
for %%I in ("!TARGET_DIR!") do set "TARGET_DIR=%%~fI"
set "TARGET_DIR=%TARGET_DIR:"=%"
:strip_slash
if "!TARGET_DIR:~-1!"=="\" if not "!TARGET_DIR:~-2!"==":\" (
  set "TARGET_DIR=!TARGET_DIR:~0,-1!"
  goto :strip_slash
)
echo Sincronizando pacotes e preparando "%TARGET_DIR%" (perfil all ou --profile)...
uv run --no-project python "%ROOT%\tools\vf_studio_setup.py" prepare "!TARGET_DIR!" --create !PREP_ARGS!
if errorlevel 1 goto :prepare_fail
echo Pasta preparada. Abra o OpenCode em "%TARGET_DIR%" e reinicie a sessao.
set "RC=0"
goto :finish

:prepare_empty
echo ERRO: caminho da pasta de edicao vazio. 1>&2
set "RC=1"
goto :finish

:prepare_fail
echo ERRO: o registro local dos MCPs falhou. 1>&2
set "RC=1"
goto :finish

:mode_vault_ui
echo [vault] Liberando porta 64011...
uv run --no-project python "%ROOT%\scripts\free_port.py" --port 64011 --host 127.0.0.1 --wait 10
if errorlevel 1 goto :vault_port_fail
echo [vault] Subindo vf-vault serve em http://127.0.0.1:64011 ...
start "" /min powershell -NoProfile -Command "Start-Sleep -Seconds 2; Start-Process 'http://127.0.0.1:64011'"
uv run --project "%ROOT%\packages\vf-vault" vf-vault serve --host 127.0.0.1 --port 64011
set "RC=%errorlevel%"
goto :finish

:mode_vault_stop
uv run --no-project python "%ROOT%\scripts\free_port.py" --port 64011 --host 127.0.0.1 --wait 10
set "RC=%errorlevel%"
goto :finish

:vault_port_fail
echo ERRO: nao foi possivel liberar a porta 64011 para o Vault. 1>&2
set "RC=1"
goto :finish

:mode_vault_import
set "VAULT_IMPORT_ARGS="
:vault_import_collect
if "%~1"=="" goto :vault_import_run
if /I "%~1"=="--no-pause" (
  set "NO_PAUSE=1"
  shift
  goto :vault_import_collect
)
set "VAULT_IMPORT_ARGS=!VAULT_IMPORT_ARGS! %1"
shift
goto :vault_import_collect

:vault_import_run
uv run --project "%ROOT%\packages\vf-vault" vf-vault import-dir !VAULT_IMPORT_ARGS!
set "RC=%errorlevel%"
goto :finish

:mode_test_quick
uv run --no-project python "%ROOT%\tools\vf_studio_setup.py" quick-test
if errorlevel 1 goto :quick_fail
uv run --project "%ROOT%\packages\vf-orchestrator" vf-studio health --offline
set "RC=%errorlevel%"
echo TesteRapido pronto em "%ROOT%\TesteRapido".
goto :finish

:quick_fail
echo ERRO: falha ao preparar TesteRapido. 1>&2
set "RC=1"
goto :finish

:mode_test_showcase
rem Flags oficiais do showcase: --synthetic --synthetic-only --auto-approve-clean --decup-cache-dir <dir> --keep-out --cut-job-state <path> --decup-job-state <path>
set "SHOWCASE_ARGS="
:showcase_collect
if "%~1"=="" goto :showcase_run
if /I "%~1"=="--no-pause" (
  set "NO_PAUSE=1"
  shift
  goto :showcase_collect
)
set "SHOWCASE_ARGS=!SHOWCASE_ARGS! %1"
shift
goto :showcase_collect

:showcase_run
uv run --project "%ROOT%\packages\vf-orchestrator" python "%ROOT%\tools\run_full_showcase.py" --dir "%ROOT%\TesteRapido" !SHOWCASE_ARGS!
set "RC=%errorlevel%"
if "%RC%"=="0" (
  echo Showcase concluido em "%ROOT%\TesteRapido\showcase_out":
  echo   "%ROOT%\TesteRapido\showcase_out\vf_cut\*_vf_cut_final.kdenlive"
  echo   "%ROOT%\TesteRapido\showcase_out\vf_decup\*_vf_decup_final.kdenlive"
  echo   "%ROOT%\TesteRapido\showcase_out\kdenlive\*.kdenlive"
  echo   "%ROOT%\TesteRapido\showcase_out\decup_comparison.html"
  echo   "%ROOT%\TesteRapido\showcase_out\dashboard.html"
  echo   Flags: --synthetic --synthetic-only --auto-approve-clean --decup-cache-dir --keep-out --cut-job-state --decup-job-state
)
goto :finish

:mode_test
set "TEST_ARGS="
:test_collect
if "%~1"=="" goto :test_run
if /I "%~1"=="--no-pause" (
  set "NO_PAUSE=1"
  shift
  goto :test_collect
)
set "TEST_ARGS=!TEST_ARGS! %1"
shift
goto :test_collect

:test_run
if defined TEST_ARGS (
  uv run python "%ROOT%\scripts\run_tests.py" !TEST_ARGS!
) else (
  uv run python "%ROOT%\scripts\run_tests.py" smoke
)
set "RC=%errorlevel%"
goto :finish

:mode_doctor
set "DOCTOR_ARGS="
:doctor_collect
if "%~1"=="" goto :doctor_run
if /I "%~1"=="--no-pause" (
  set "NO_PAUSE=1"
  shift
  goto :doctor_collect
)
set "DOCTOR_ARGS=!DOCTOR_ARGS! %1"
shift
goto :doctor_collect

:doctor_run
uv run --project "%ROOT%\packages\vf-orchestrator" vf-studio doctor !DOCTOR_ARGS!
set "RC=%errorlevel%"
goto :finish

:mode_resultados
set "RESULTADOS_ARGS="
:resultados_collect
if "%~1"=="" goto :resultados_run
if /I "%~1"=="--no-pause" (
  set "NO_PAUSE=1"
  shift
  goto :resultados_collect
)
set "RESULTADOS_ARGS=!RESULTADOS_ARGS! %1"
shift
goto :resultados_collect

:resultados_run
uv run --project "%ROOT%\packages\vf-core" python "%ROOT%\tools\audit_results.py" !RESULTADOS_ARGS!
set "RC=%errorlevel%"
goto :finish

:mode_run
set "RUN_ARGS="
:run_collect
if "%~1"=="" goto :run_exec
if /I "%~1"=="--no-pause" (
  set "NO_PAUSE=1"
  shift
  goto :run_collect
)
set "RUN_ARGS=!RUN_ARGS! %1"
shift
goto :run_collect

:run_exec
uv run --project "%ROOT%\packages\vf-orchestrator" vf-studio run !RUN_ARGS!
set "RC=%errorlevel%"
goto :finish

:mode_apis
set "API_ARGS="
:apis_collect
if "%~1"=="" goto :apis_run
if /I "%~1"=="--no-pause" (
  set "NO_PAUSE=1"
  shift
  goto :apis_collect
)
set "API_ARGS=!API_ARGS! %1"
shift
goto :apis_collect

:apis_run
uv run --project "%ROOT%\packages\vf-core" python "%ROOT%\tools\configure_apis.py" !API_ARGS!
set "RC=%errorlevel%"
goto :finish

:mode_repomix
set "REPOMIX_ARGS="
:repomix_collect
if "%~1"=="" goto :repomix_run
if /I "%~1"=="--no-pause" (
  set "NO_PAUSE=1"
  shift
  goto :repomix_collect
)
set "REPOMIX_ARGS=!REPOMIX_ARGS! %1"
shift
goto :repomix_collect

:repomix_run
uv run --project "%ROOT%\packages\vf-core" python "%ROOT%\scripts\pack_repomix.py" !REPOMIX_ARGS!
set "RC=%errorlevel%"
goto :finish

:mode_release
set "RELEASE_ARGS="
:release_collect
if "%~1"=="" goto :release_run
if /I "%~1"=="--no-pause" (
  set "NO_PAUSE=1"
  shift
  goto :release_collect
)
set "RELEASE_ARGS=!RELEASE_ARGS! %1"
shift
goto :release_collect

:release_run
uv run --project "%ROOT%\packages\vf-core" python "%ROOT%\scripts\build_release.py" !RELEASE_ARGS!
set "RC=%errorlevel%"
goto :finish

:mode_clean
set "CLEAN_ARGS="
:clean_collect
if "%~1"=="" goto :clean_run
if /I "%~1"=="--no-pause" (
  set "NO_PAUSE=1"
  shift
  goto :clean_collect
)
set "CLEAN_ARGS=!CLEAN_ARGS! %1"
shift
goto :clean_collect

:clean_run
uv run python "%ROOT%\tools\clean_workspace.py" !CLEAN_ARGS!
set "RC=%errorlevel%"
goto :finish

:finish
if not defined RC set "RC=0"
if defined INTERACTIVE (
  echo.
  if not "%RC%"=="0" call :maybe_wait
  goto :menu
)
endlocal & exit /b %RC%

:maybe_wait
if "%NO_PAUSE%"=="1" goto :eof
if /I "%VF_NO_PAUSE%"=="1" goto :eof
if not "%CI%"=="" goto :eof
powershell -NoProfile -Command "if ([Console]::IsInputRedirected -or [Console]::IsOutputRedirected -or -not [Environment]::UserInteractive) { exit 0 } else { exit 1 }" 2>nul
if not errorlevel 1 goto :eof
pause
goto :eof
````
