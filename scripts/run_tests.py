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
