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
