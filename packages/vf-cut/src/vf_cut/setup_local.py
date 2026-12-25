"""Register vf-cut in a local OpenCode workspace, never in the global config."""

from __future__ import annotations

import shutil
import sys
from pathlib import Path
from typing import Any

from vf_core.setup_local import SetupError as _CoreSetupError
from vf_core.setup_local import (
    default_global_config_dirs,
    find_package_guide,
    find_package_project_root,
    mcp_setup_cli,
    register_mcp_package,
)

from . import __version__
from .mcp_server import run_self_check


class SetupError(_CoreSetupError):
    """Raised when local workspace registration cannot proceed safely."""


def _project_root() -> Path | None:
    """Return the source checkout root when vf-cut runs from a project."""
    return find_package_project_root(__file__, "vf-cut")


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
    return find_package_guide(__file__)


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
    if not str(target_dir or "").strip():
        raise SetupError("invalid_target_dir")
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
    return mcp_setup_cli(
        argv,
        prog="vf-cut-setup-local",
        register_fn=run,
    )


if __name__ == "__main__":
    sys.exit(main())
