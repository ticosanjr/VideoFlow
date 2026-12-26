"""Fase 4: paridade de versões do workspace, setup e docs."""

from __future__ import annotations

import importlib.util
import json
import tomllib
from pathlib import Path
from types import ModuleType

ROOT = Path(__file__).resolve().parents[1]


def _load_setup() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "vf_studio_setup_version_parity",
        ROOT / "tools" / "vf_studio_setup.py",
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


setup = _load_setup()


def _pyproject_version(path: Path) -> str:
    payload = tomllib.loads(path.read_text(encoding="utf-8"))
    return str(payload["project"]["version"])


def test_root_version_parity_between_pyproject_registry_readme_and_setup() -> None:
    version = _pyproject_version(ROOT / "pyproject.toml")
    registry = json.loads(
        (ROOT / "mcp_registry.json").read_text(encoding="utf-8-sig")
    )
    assert registry.get("workspace_version") == version
    readme_first_line = (ROOT / "README.md").read_text(
        encoding="utf-8"
    ).splitlines()[0]
    assert readme_first_line == f"# VideoFlow {version}"
    assert setup.workspace_version(ROOT) == version
    setup_source = (ROOT / "tools" / "vf_studio_setup.py").read_text(
        encoding="utf-8"
    )
    assert "1.0.15" not in setup_source
    assert f"VideoFlow {version}" not in setup_source
    assert "VideoFlow 1.20.0" not in setup_source


def test_vf_core_readme_matches_vf_core_pyproject_version() -> None:
    version = _pyproject_version(ROOT / "packages" / "vf-core" / "pyproject.toml")
    readme_first_line = (
        ROOT / "packages" / "vf-core" / "README.md"
    ).read_text(encoding="utf-8").splitlines()[0]
    assert readme_first_line == f"# vf-core v{version}"


def test_setup_reads_workspace_version_dynamically(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "videoflow-studio"\nversion = "9.9.9"\n',
        encoding="utf-8",
    )
    assert setup.workspace_version(tmp_path) == "9.9.9"
    (tmp_path / "mcp_registry.json").write_text(
        json.dumps(
            {
                "schema_version": 2,
                "workspace_version": "8.8.8",
                "packages": [],
                "mcps": [],
            }
        ),
        encoding="utf-8",
    )
    assert setup.workspace_version(tmp_path) == "8.8.8"
    agents = setup._combined_agents([], version="8.8.8")
    assert "VideoFlow 8.8.8" in agents
    assert "1.0.15" not in agents
    assert "1.0.19" not in agents


def test_obsolete_repomix_installer_snapshot_removed() -> None:
    assert not (
        ROOT / "docs" / "repomix-instaladores-v1.0.15.md"
    ).exists()
