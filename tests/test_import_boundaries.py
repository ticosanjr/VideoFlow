"""Fail-closed AST guard against direct imports between sibling packages."""

from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGES_DIR = ROOT / "packages"

FORBIDDEN_SIBLING_MODULES = frozenset(
    {
        "vf_cut",
        "vf_decup",
        "vf_vault",
        "vf_mograph",
        "vf_broll",
        "vf_audio",
        "vf_captions",
        "vf_shorts",
        "vf_orchestrator",
        "vf_planner",
    }
)
EXPECTED_PACKAGE_MODULES = frozenset({"vf_core", *FORBIDDEN_SIBLING_MODULES})


def _module_name(package_dir: Path) -> str:
    return package_dir.name.replace("-", "_")


def _package_dirs() -> list[Path]:
    return [
        path
        for path in sorted(PACKAGES_DIR.iterdir())
        if path.is_dir() and not path.name.startswith(".")
    ]


def _iter_imported_modules(
    tree: ast.AST,
) -> list[tuple[int, str]]:
    modules: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                modules.append((node.lineno, alias.name))
        elif (
            isinstance(node, ast.ImportFrom)
            and node.level == 0
            and node.module
        ):
            modules.append((node.lineno, node.module))
    return modules


def _scan_package(package_dir: Path) -> list[str]:
    src_dir = package_dir / "src"
    if not src_dir.is_dir():
        return []
    owner = _module_name(package_dir)
    forbidden = {
        module
        for module in FORBIDDEN_SIBLING_MODULES
        if module != owner and module != "vf_core"
    }
    violations: list[str] = []
    for path in sorted(src_dir.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for lineno, module in _iter_imported_modules(tree):
            top_level = module.split(".", 1)[0]
            if top_level in forbidden:
                relative = path.relative_to(ROOT)
                violations.append(
                    f"{relative}:{lineno}: forbidden sibling import "
                    f"'{module}' in package {owner}"
                )
    return violations


def test_no_cross_package_python_imports() -> None:
    assert PACKAGES_DIR.is_dir(), "packages/ directory must exist"
    package_dirs = _package_dirs()
    package_modules = {_module_name(path) for path in package_dirs}
    assert package_modules == EXPECTED_PACKAGE_MODULES, (
        "All 11 workspace packages must be covered by the import boundary "
        f"gate: {sorted(EXPECTED_PACKAGE_MODULES)}"
    )
    violations: list[str] = []
    for package_dir in package_dirs:
        violations.extend(_scan_package(package_dir))
    assert not violations, "Cross-package imports detected:\n" + "\n".join(violations)
