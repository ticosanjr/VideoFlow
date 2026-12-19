"""Empacota o repositório com Repomix nomeando o arquivo pela versão atual."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG_NAME = "repomix.config.json"
LEGACY_OUTPUTS = (
    "repomix-output.md",
    "repomix-output.txt",
    "repomix-output.xml",
)


def read_version(root: Path = ROOT) -> str:
    """Lê a versão de ``broll_factory.__version__`` (fallback pyproject.toml)."""
    try:
        src_dir = str(root / "src")
        if src_dir not in sys.path:
            sys.path.insert(0, src_dir)
        from broll_factory import __version__

        version = str(__version__).strip()
        if version:
            return version
    except Exception:
        pass
    pyproject = root / "pyproject.toml"
    data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
    version = str(data.get("project", {}).get("version", "")).strip()
    if not version:
        raise RuntimeError("não foi possível determinar a versão do projeto")
    return version


def target_name_for(version: str) -> str:
    return f"repomix-broll-factory-v{version}.md"


def sync_repomix_config(root: Path, version: str) -> tuple[Path, str]:
    """Sincroniza ``output.filePath``/``style`` no config preservando o resto."""
    config_path = root / CONFIG_NAME
    data = json.loads(config_path.read_text(encoding="utf-8"))
    target_name = target_name_for(version)
    output = data.get("output")
    if not isinstance(output, dict):
        output = {}
    output["filePath"] = target_name
    output["style"] = "markdown"
    data["output"] = output
    config_path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return (config_path, target_name)


def _repomix_command() -> list[str] | None:
    direct = shutil.which("repomix")
    if direct is not None:
        return [direct]
    npx = shutil.which("npx")
    if npx is not None:
        return [npx, "-y", "repomix"]
    return None


def _remove_legacy_outputs(root: Path) -> None:
    for name in LEGACY_OUTPUTS:
        (root / name).unlink(missing_ok=True)


def main(root: Path = ROOT) -> int:
    version = read_version(root)
    config_path, target_name = sync_repomix_config(root, version)
    _remove_legacy_outputs(root)
    command = _repomix_command()
    if command is None:
        print(
            "erro: 'repomix' ou 'npx' não encontrado no PATH",
            file=sys.stderr,
        )
        return 1
    full_command = [
        *command,
        "--config",
        str(config_path),
        "--output",
        target_name,
    ]
    result = subprocess.run(
        full_command,
        cwd=str(root),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    target_path = root / target_name
    if result.returncode != 0 or not target_path.exists() or (
        target_path.stat().st_size <= 0
    ):
        detail = (result.stderr or result.stdout or "").strip()
        print(
            f"erro: falha ao gerar {target_name} "
            f"(exit {result.returncode}): {detail[-500:]}",
            file=sys.stderr,
        )
        return 1
    print(str(target_path))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
