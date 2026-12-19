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
