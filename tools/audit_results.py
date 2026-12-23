"""Thin CLI wrapper for the deterministic VideoFlow results auditor."""

from __future__ import annotations

import sys
from collections.abc import Sequence

from vf_core.results_audit import MCP_NAMES, audit_results, build_parser
from vf_core.results_audit import main as _audit_main


def _configure_utf8_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if not callable(reconfigure):
            continue
        try:
            reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, OSError, ValueError):
            continue


def main(argv: Sequence[str] | None = None) -> int:
    _configure_utf8_stdio()
    return _audit_main(argv)


__all__ = [
    "MCP_NAMES",
    "audit_results",
    "build_parser",
    "main",
]


if __name__ == "__main__":
    raise SystemExit(main())
