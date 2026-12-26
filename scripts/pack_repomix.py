"""Gera todos os arquivos Repomix versionados do VideoFlow Studio."""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tomllib
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent

CONFIG_OUTPUTS: dict[str, str] = {
    "repomix.config.json": "repomix-videoflow-v{version}.md",
    "repomix.src.config.json": "repomix-videoflow-v{version}-src.md",
    "repomix.src-core-decup.config.json": (
        "repomix-videoflow-v{version}-src-core-decup.md"
    ),
    "repomix.src-media-vault.config.json": (
        "repomix-videoflow-v{version}-src-media-vault.md"
    ),
    "repomix.interfaces-apis-mcps.config.json": (
        "repomix-videoflow-v{version}-interfaces-apis-mcps.md"
    ),
}
PACKAGE_OUTPUT_TEMPLATE = "repomix-videoflow-v{version}-pkg-{package}.md"
_PACKAGE_IGNORE_PATTERNS: tuple[str, ...] = (
    "Legado/**",
    "TesteRapido/**",
    "releases/**",
    "dist/**",
    "showcase_out/**",
    ".venv/**",
    ".git/**",
    "data/**",
    "**/__pycache__/**",
    "**/.pytest_cache/**",
    "**/.ruff_cache/**",
    "**/.mypy_cache/**",
    "**/*.pyc",
    "**/*.pyo",
    "repomix-legado.md",
    "PLANO_*.md",
    "docs/repomix-*.md",
    "**/*.tmp",
    "**/*.part",
    "**/qa_metrics.json",
    "**/RESULTADOS_AUDITORIA.md",
    "uv.lock",
    ".env",
    "**/.env",
    "**/.env*",
    "**/*.pem",
    "**/*.key",
    "**/_dados/**",
    "**/_vf_cache/**",
    "**/_decup_cache/**",
    "**/_cache/**",
    "**/prepared_broll/**",
    "**/_catalog_enum_cache.json",
    "**/*.mp4",
    "**/*.mkv",
    "**/*.mov",
    "**/*.webm",
    "**/*.avi",
    "**/*.m4v",
    "**/*.wav",
    "**/*.mp3",
    "**/*.ogg",
    "**/*.flac",
    "**/*.m4a",
    "**/*.aac",
    "**/*.png",
    "**/*.jpg",
    "**/*.jpeg",
    "**/*.webp",
    "**/*.gif",
    "**/*.bmp",
    "**/*.ico",
    "**/*.pdf",
    "**/*.db",
    "**/*.sqlite",
)

Runner = Callable[..., subprocess.CompletedProcess[str]]

_LEGADO_FILE_PATTERNS = (
    re.compile(r"(?m)^##\s+File:\s*Legado/"),
    re.compile(r"(?m)^File:\s*Legado/"),
    re.compile(r"<file\s+path=[\"']Legado/"),
)


class RepomixError(RuntimeError):
    """Erro fail-closed ao sincronizar configs ou gerar Repomix."""


@dataclass(frozen=True)
class RepomixTarget:
    config_path: Path
    output_path: Path
    profile: str
    config_payload: dict[str, Any] | None = None


def _write_text_atomic(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        temporary.write_text(content, encoding="utf-8", newline="\n")
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def read_version(root: Path = ROOT) -> str:
    """Lê a versão única do workspace em ``pyproject.toml``."""
    pyproject = Path(root) / "pyproject.toml"
    try:
        payload = tomllib.loads(pyproject.read_text(encoding="utf-8"))
    except OSError as exc:
        raise RepomixError(f"pyproject_not_found: {pyproject}") from exc
    except tomllib.TOMLDecodeError as exc:
        raise RepomixError(f"pyproject_invalid: {exc}") from exc
    version = str(payload.get("project", {}).get("version", "")).strip()
    if not version:
        raise RepomixError("project_version_missing")
    return version


def expected_output_name(config_name: str, version: str) -> str:
    template = CONFIG_OUTPUTS.get(config_name)
    if template is None:
        raise RepomixError(f"unknown_repomix_config: {config_name}")
    return template.format(version=version)


def package_names(root: Path = ROOT) -> list[str]:
    """Lista os subprojetos versionados em ``packages/*/pyproject.toml``."""
    packages_dir = Path(root) / "packages"
    if not packages_dir.is_dir():
        return []
    return sorted(
        path.name
        for path in packages_dir.iterdir()
        if path.is_dir() and (path / "pyproject.toml").is_file()
    )


def expected_package_output_name(package: str, version: str) -> str:
    return PACKAGE_OUTPUT_TEMPLATE.format(
        version=version,
        package=package,
    )


def _package_config_payload(
    package: str,
    version: str,
) -> dict[str, Any]:
    return {
        "$schema": "https://repomix.com/schema/repomix-config.json",
        "input": {"maxFileSize": 1048576},
        "output": {
            "filePath": (
                f"releases/{expected_package_output_name(package, version)}"
            ),
            "style": "markdown",
            "compress": False,
            "headerText": (
                f"# VideoFlow Studio — repomix subprojeto {package} "
                "(sem Legado/)"
            ),
            "instructionFilePath": "",
        },
        "include": [f"packages/{package}/**/*"],
        "ignore": {
            "useDefaultPatterns": True,
            "useGitignore": True,
            "customPatterns": list(_PACKAGE_IGNORE_PATTERNS),
        },
        "security": {"enableSecurityCheck": True},
    }


def package_targets(
    root: Path = ROOT,
    version: str | None = None,
) -> list[RepomixTarget]:
    """Targets de repomix individuais para cada subprojeto em ``packages/``."""
    base = Path(root).expanduser().resolve()
    resolved_version = str(version) if version else read_version(base)
    targets: list[RepomixTarget] = []
    for package in package_names(base):
        output_name = expected_package_output_name(package, resolved_version)
        targets.append(
            RepomixTarget(
                config_path=base / f"repomix.pkg-{package}.config.json",
                output_path=base / "releases" / output_name,
                profile=f"pkg:{package}",
                config_payload=_package_config_payload(
                    package,
                    resolved_version,
                ),
            )
        )
    return targets


def sync_configs(root: Path = ROOT, version: str | None = None) -> list[RepomixTarget]:
    """Sincroniza ``output.filePath``/``style`` nos configs versionados."""
    base = Path(root).expanduser().resolve()
    resolved_version = str(version) if version else read_version(base)
    targets: list[RepomixTarget] = []
    for config_name, template in CONFIG_OUTPUTS.items():
        config_path = base / config_name
        try:
            data = json.loads(config_path.read_text(encoding="utf-8-sig"))
        except OSError as exc:
            raise RepomixError(f"config_not_found: {config_path}") from exc
        except json.JSONDecodeError as exc:
            raise RepomixError(f"config_invalid_json: {config_name}: {exc}") from exc
        if not isinstance(data, dict):
            raise RepomixError(f"config_invalid_root: {config_name}")
        output = data.get("output")
        if not isinstance(output, dict):
            output = {}
        output["filePath"] = f"releases/{template.format(version=resolved_version)}"
        output["style"] = "markdown"
        data["output"] = output
        _write_text_atomic(
            config_path,
            json.dumps(data, ensure_ascii=False, indent=2) + "\n",
        )
        targets.append(
            RepomixTarget(
                config_path=config_path,
                output_path=base / output["filePath"],
                profile=config_name,
            )
        )
    return targets


def _resolve_command() -> list[str]:
    direct = shutil.which("repomix")
    if direct is not None:
        return [direct]
    npx = shutil.which("npx")
    if npx is not None:
        return [npx, "-y", "repomix"]
    raise RepomixError(
        "repomix_not_found: instale com `npm i -g repomix` ou disponibilize `npx` no PATH"
    )


def _run_command(
    command: Sequence[str],
    *,
    cwd: Path,
    runner: Runner | None,
) -> subprocess.CompletedProcess[str]:
    if runner is None:
        try:
            return subprocess.run(
                list(command),
                cwd=str(cwd),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
        except OSError as exc:
            raise RepomixError(f"repomix_launch_failed: {exc}") from exc
    try:
        return runner(list(command), cwd=cwd)
    except OSError as exc:
        raise RepomixError(f"repomix_launch_failed: {exc}") from exc


def _contains_legado_source(text: str) -> bool:
    return any(pattern.search(text) for pattern in _LEGADO_FILE_PATTERNS)


def _remove_stale_outputs(root: Path, expected_names: set[str]) -> list[str]:
    releases_dir = Path(root) / "releases"
    removed: list[str] = []
    if not releases_dir.is_dir():
        return removed
    for path in sorted(releases_dir.glob("repomix-videoflow-v*.md")):
        if path.name in expected_names:
            continue
        path.unlink(missing_ok=True)
        removed.append(str(path))
    return removed


def generate_all(
    root: Path = ROOT,
    *,
    runner: Runner | None = None,
    command_resolver: Callable[[], list[str]] | None = None,
) -> dict[str, Any]:
    """Sincroniza configs e gera todos os Repomix fail-closed."""
    base = Path(root).expanduser().resolve()
    version = read_version(base)
    targets = [
        *sync_configs(base, version),
        *package_targets(base, version),
    ]
    expected_names = {target.output_path.name for target in targets}
    removed = _remove_stale_outputs(base, expected_names)
    command = command_resolver() if command_resolver is not None else _resolve_command()
    if not command:
        raise RepomixError(
            "repomix_not_found: instale com `npm i -g repomix` ou disponibilize `npx` no PATH"
        )
    outputs: list[str] = []
    subproject_outputs: list[str] = []
    for target in targets:
        target.output_path.parent.mkdir(parents=True, exist_ok=True)
        target.output_path.unlink(missing_ok=True)
        relative_output = target.output_path.relative_to(base).as_posix()
        active_config = target.config_path
        temporary_config: Path | None = None
        try:
            if target.config_payload is not None:
                temporary_config = base / (
                    f".repomix-pkg-{uuid.uuid4().hex}.json"
                )
                _write_text_atomic(
                    temporary_config,
                    json.dumps(
                        target.config_payload,
                        ensure_ascii=False,
                        indent=2,
                    )
                    + "\n",
                )
                active_config = temporary_config
            full_command = [
                *command,
                "--config",
                str(active_config),
                "--output",
                relative_output,
            ]
            completed = _run_command(full_command, cwd=base, runner=runner)
        finally:
            if temporary_config is not None:
                temporary_config.unlink(missing_ok=True)
        detail = (completed.stderr or completed.stdout or "").strip()
        if completed.returncode != 0:
            raise RepomixError(
                f"repomix_failed: {relative_output} (exit {completed.returncode}): "
                f"{detail[-500:]}"
            )
        if not target.output_path.is_file() or target.output_path.stat().st_size <= 0:
            raise RepomixError(f"repomix_output_missing_or_empty: {relative_output}")
        content = target.output_path.read_text(encoding="utf-8-sig", errors="replace")
        if _contains_legado_source(content):
            target.output_path.unlink(missing_ok=True)
            raise RepomixError(f"repomix_included_legado: {relative_output}")
        outputs.append(str(target.output_path))
        if target.config_payload is not None:
            subproject_outputs.append(str(target.output_path))
    return {
        "ok": True,
        "version": version,
        "root": str(base),
        "removed_stale": removed,
        "outputs": outputs,
        "subproject_outputs": subproject_outputs,
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=str(ROOT), help="raiz do workspace")
    args = parser.parse_args(list(argv) if argv is not None else None)
    try:
        payload = generate_all(Path(args.root))
    except RepomixError as exc:
        print(f"erro: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
