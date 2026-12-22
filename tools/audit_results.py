"""Thin CLI wrapper for the deterministic VideoFlow results auditor."""

from __future__ import annotations

from vf_core.results_audit import (
    MCP_NAMES,
    audit_results,
    build_parser,
    main,
)

__all__ = [
    "MCP_NAMES",
    "audit_results",
    "build_parser",
    "main",
]


if __name__ == "__main__":
    raise SystemExit(main())
