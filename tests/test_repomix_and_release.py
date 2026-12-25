"""Phase 10 tests: Repomix configs/packager and Windows release builder."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _load_module(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


pack_repomix = _load_module(
    "vf_pack_repomix_phase10",
    ROOT / "scripts" / "pack_repomix.py",
)
build_release = _load_module(
    "vf_build_release_phase10",
    ROOT / "scripts" / "build_release.py",
)


def _write_fake_workspace(tmp_path: Path, version: str = "9.9.9") -> Path:
    root = tmp_path / "workspace"
    root.mkdir(parents=True)
    (root / "pyproject.toml").write_text(
        '[project]\nname = "videoflow-studio"\nversion = "' + version + '"\n',
        encoding="utf-8",
    )
    required_files = [
        "instalar_videoflow.bat",
        "preparar_pasta_videoflow.bat",
        "videoflow.bat",
        "mcp_registry.json",
        "README.md",
        "ARCHITECTURE.md",
        "AGENTS.md",
        "tools/vf_studio_setup.py",
        "scripts/pack_repomix.py",
        "scripts/build_release.py",
        "repomix.config.json",
        "repomix.src.config.json",
        "repomix.src-core-decup.config.json",
        "repomix.src-media-vault.config.json",
        "repomix.interfaces-apis-mcps.config.json",
        "recipes/exemplo.md",
        "channels/exemplo.json",
        "themes/exemplo.json",
        "docs/exemplo.md",
        "packages/vf-core/src/dummy.py",
        "packages/vf-planner/pyproject.toml",
        "packages/vf-planner/AGENTS.md",
        "packages/vf-planner/README.md",
        "packages/vf-planner/src/vf_planner/__init__.py",
        "packages/vf-vault/AGENTS.md",
        "docs/MIDIA_APROVADA.md",
        "recipes/testar_vf_decup.md",
        "tests/test_exemplo.py",
    ]
    for relative in required_files:
        target = root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        if relative.endswith(".bat"):
            target.write_bytes(
                (
                    "@echo off\n"
                    f"echo VideoFlow {version} - wrapper\n"
                    'if "%~1"=="" goto :menu\n'
                ).encode()
            )
        elif relative == "mcp_registry.json":
            target.write_text(
                json.dumps(
                    {
                        "schema_version": 2,
                        "workspace_version": version,
                        "packages": [],
                        "mcps": [],
                        "renders": [],
                    }
                )
                + "\n",
                encoding="utf-8",
            )
        elif relative.endswith(".json"):
            target.write_text('{"ok": true}\n', encoding="utf-8")
        else:
            target.write_text(f"# {relative}\n", encoding="utf-8")
    configs = {
        "repomix.config.json": "releases/repomix-videoflow-v{version}.md",
        "repomix.src.config.json": "releases/repomix-videoflow-v{version}-src.md",
        "repomix.src-core-decup.config.json": (
            "releases/repomix-videoflow-v{version}-src-core-decup.md"
        ),
        "repomix.src-media-vault.config.json": (
            "releases/repomix-videoflow-v{version}-src-media-vault.md"
        ),
        "repomix.interfaces-apis-mcps.config.json": (
            "releases/repomix-videoflow-v{version}-interfaces-apis-mcps.md"
        ),
    }
    for config_name, output_path in configs.items():
        (root / config_name).write_text(
            json.dumps(
                {
                    "input": {"maxFileSize": 1048576},
                    "output": {
                        "filePath": output_path.format(version="0.0.1"),
                        "style": "markdown",
                    },
                    "ignore": {"customPatterns": ["Legado/**"]},
                }
            )
            + "\n",
            encoding="utf-8",
        )
    return root


def test_repomix_configs_are_valid_versioned_and_exclude_legado() -> None:
    version = pack_repomix.read_version(ROOT)
    assert re.fullmatch(r"\d+\.\d+\.\d+", version)
    assert version == build_release.read_version(ROOT)
    configs = sorted(ROOT.glob("repomix*.config.json"))
    assert {path.name for path in configs} == set(pack_repomix.CONFIG_OUTPUTS)
    for config_path in configs:
        payload = json.loads(config_path.read_text(encoding="utf-8"))
        output = payload["output"]
        expected = (
            f"releases/{pack_repomix.expected_output_name(config_path.name, version)}"
        )
        assert output["filePath"] == expected
        assert output["style"] == "markdown"
        custom = payload["ignore"]["customPatterns"]
        assert "Legado/**" in custom
        assert "TesteRapido/**" in custom
        assert "releases/**" in custom
        assert ".venv/**" in custom
    consolidated = json.loads(
        (ROOT / "repomix.config.json").read_text(encoding="utf-8")
    )
    assert consolidated["output"]["compress"] is True
    assert "**/*.mp4" in consolidated["ignore"]["customPatterns"]
    src_config = json.loads(
        (ROOT / "repomix.src.config.json").read_text(encoding="utf-8")
    )
    include = src_config["include"]
    assert "packages/*/src/**/*.py" in include
    assert "packages/vf-planner/src/**/*.py" in include
    assert "packages/vf-planner/AGENTS.md" in include
    assert "tools/*.py" in include
    assert "scripts/*.py" in include
    assert "mcp_registry.json" in include
    core_config = json.loads(
        (ROOT / "repomix.src-core-decup.config.json").read_text(encoding="utf-8")
    )
    assert "packages/vf-core/src/**/*.py" in core_config["include"]
    assert "packages/vf-decup/src/**/*.py" in core_config["include"]
    assert "packages/vf-planner/src/**/*.py" in core_config["include"]
    assert "packages/vf-planner/AGENTS.md" in core_config["include"]
    media_config = json.loads(
        (ROOT / "repomix.src-media-vault.config.json").read_text(encoding="utf-8")
    )
    assert "packages/vf-vault/src/**/*.py" in media_config["include"]
    assert "packages/vf-mograph/src/**/*.py" in media_config["include"]
    interface_config = json.loads(
        (ROOT / "repomix.interfaces-apis-mcps.config.json").read_text(
            encoding="utf-8"
        )
    )
    interface_include = interface_config["include"]
    for expected in (
        "mcp_registry.json",
        "AGENTS.md",
        "ARCHITECTURE.md",
        ".opencode/commands/*.md",
        "packages/*/src/*/mcp_server.py",
        "packages/*/src/*/cli.py",
        "packages/*/src/*/setup_local.py",
        "packages/vf-vault/src/vf_vault/api/**/*.py",
        "packages/vf-planner/src/vf_planner/llm_client.py",
        "tools/configure_apis.py",
        "tools/vf_studio_setup.py",
    ):
        assert expected in interface_include
    interface_ignore = interface_config["ignore"]["customPatterns"]
    for expected in ("Legado/**", "**/tests/**", "**/*.mp4", "**/*.db", "**/*.sqlite"):
        assert expected in interface_ignore
    packages = pack_repomix.package_names(ROOT)
    assert "vf-core" in packages
    assert "vf-planner" in packages
    assert len(packages) >= 11
    for package in packages:
        name = pack_repomix.expected_package_output_name(package, version)
        assert name == f"repomix-videoflow-v{version}-pkg-{package}.md"


def test_pack_repomix_syncs_outputs_removes_stale_and_generates(
    tmp_path: Path,
) -> None:
    root = _write_fake_workspace(tmp_path, "9.9.9")
    releases = root / "releases"
    releases.mkdir()
    stale = releases / "repomix-videoflow-v9.8.0.md"
    stale.write_text("old\n", encoding="utf-8")
    commands: list[list[str]] = []

    def fake_runner(
        command: list[str],
        *,
        cwd: Path,
    ) -> subprocess.CompletedProcess[str]:
        commands.append(list(command))
        output_index = command.index("--output") + 1
        output = Path(cwd) / command[output_index]
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(
            "# repomix\n## File: packages/vf-core/src/dummy.py\n",
            encoding="utf-8",
        )
        return subprocess.CompletedProcess(command, 0, "ok", "")

    result = pack_repomix.generate_all(
        root,
        runner=fake_runner,
        command_resolver=lambda: ["repomix"],
    )
    packages = pack_repomix.package_names(root)
    assert packages == ["vf-planner"]
    assert result["ok"] is True
    assert result["version"] == "9.9.9"
    assert len(result["outputs"]) == len(pack_repomix.CONFIG_OUTPUTS) + len(packages)
    assert len(result["subproject_outputs"]) == len(packages)
    assert not stale.exists()
    assert all(Path(path).is_file() for path in result["outputs"])
    assert len(commands) == len(pack_repomix.CONFIG_OUTPUTS) + len(packages)
    for package in packages:
        expected = root / "releases" / pack_repomix.expected_package_output_name(
            package,
            "9.9.9",
        )
        assert expected.is_file()
        assert str(expected) in result["subproject_outputs"]
    assert not list(root.glob(".repomix-pkg-*.json"))
    for config_path in root.glob("repomix*.config.json"):
        payload = json.loads(config_path.read_text(encoding="utf-8"))
        assert payload["output"]["filePath"].startswith("releases/repomix-videoflow-v9.9.9")
        assert payload["output"]["filePath"].endswith(".md")
        assert payload["ignore"]["customPatterns"] == ["Legado/**"]


def test_pack_repomix_fails_closed_on_missing_command_and_legado(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(pack_repomix.shutil, "which", lambda _name: None)
    with pytest.raises(pack_repomix.RepomixError, match="npm i -g repomix"):
        pack_repomix._resolve_command()

    root = _write_fake_workspace(tmp_path, "9.9.9")

    def legado_runner(
        command: list[str],
        *,
        cwd: Path,
    ) -> subprocess.CompletedProcess[str]:
        output_index = command.index("--output") + 1
        output = Path(cwd) / command[output_index]
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text("# repomix\n## File: Legado/segredo.py\n", encoding="utf-8")
        return subprocess.CompletedProcess(command, 0, "", "")

    with pytest.raises(pack_repomix.RepomixError, match="repomix_included_legado"):
        pack_repomix.generate_all(
            root,
            runner=legado_runner,
            command_resolver=lambda: ["repomix"],
        )

    def failing_runner(
        command: list[str],
        *,
        cwd: Path,
    ) -> subprocess.CompletedProcess[str]:
        _ = cwd
        return subprocess.CompletedProcess(command, 1, "", "falha simulada")

    with pytest.raises(pack_repomix.RepomixError, match="repomix_failed"):
        pack_repomix.generate_all(
            root,
            runner=failing_runner,
            command_resolver=lambda: ["repomix"],
        )

    def empty_runner(
        command: list[str],
        *,
        cwd: Path,
    ) -> subprocess.CompletedProcess[str]:
        _ = cwd
        return subprocess.CompletedProcess(command, 0, "", "")

    with pytest.raises(pack_repomix.RepomixError, match="repomix_output_missing"):
        pack_repomix.generate_all(
            root,
            runner=empty_runner,
            command_resolver=lambda: ["repomix"],
        )

    assert pack_repomix.main(["--root", str(tmp_path / "missing")]) == 1


def test_build_bundle_excludes_forbidden_and_writes_checksums(
    tmp_path: Path,
) -> None:
    root = _write_fake_workspace(tmp_path, "9.9.9")
    (root / "Legado" / "nested").mkdir(parents=True)
    (root / "Legado" / "nested" / "legacy.py").write_text("legacy\n", encoding="utf-8")
    (root / ".env").write_text("SECRET=1\n", encoding="utf-8")
    (root / ".venv" / "bin").mkdir(parents=True)
    (root / ".venv" / "bin" / "python").write_text("x", encoding="utf-8")
    (root / "packages" / "vf-core" / "src" / "__pycache__").mkdir(parents=True)
    (root / "packages" / "vf-core" / "src" / "__pycache__" / "dummy.pyc").write_bytes(
        b"pyc"
    )
    (root / ".pytest_cache").mkdir()
    (root / ".pytest_cache" / "state").write_text("x", encoding="utf-8")
    (root / "TesteRapido" / "output").mkdir(parents=True)
    (root / "TesteRapido" / "output" / "leak.mp4").write_bytes(b"mp4")
    (root / "releases").mkdir()
    (root / "releases" / "old.zip").write_bytes(b"old")
    (root / "releases" / "repomix-videoflow-v9.9.9.md").write_text(
        "# repomix\n", encoding="utf-8"
    )

    report = build_release.build_bundle(
        root,
        run_validation=False,
        verify=True,
    )
    assert report["ok"] is True
    assert report["version"] == "9.9.9"
    zip_path = Path(report["zip_path"])
    checksum_path = Path(report["checksum_path"])
    assert zip_path.name == "videoflow-studio-v9.9.9-windows.zip"
    assert zip_path.is_file()
    assert checksum_path.name == "SHA256SUMS.txt"
    assert report["verification"]["ok"] is True
    assert report["checksum_verification"]["ok"] is True

    with zipfile.ZipFile(zip_path, "r") as archive:
        names = set(archive.namelist())
        assert "videoflow.bat" in names
        assert "README.md" in names
        assert "packages/vf-core/src/dummy.py" in names
        assert "packages/vf-planner/src/vf_planner/__init__.py" in names
        assert "packages/vf-planner/AGENTS.md" in names
        assert "packages/vf-planner/README.md" in names
        assert "packages/vf-vault/AGENTS.md" in names
        assert "docs/MIDIA_APROVADA.md" in names
        assert "recipes/testar_vf_decup.md" in names
        assert "scripts/build_release.py" in names
        assert "repomix.config.json" in names
        assert not any(
            name.startswith(
                "packages/vf-vault/src/vf_vault/render/templates/"
            )
            for name in names
        )
        assert (
            "packages/vf-vault/src/vf_vault/pipeline/export.py"
            not in names
        )
        assert all(not name.startswith("Legado/") for name in names)
        assert ".env" not in names
        assert not any(name.startswith(".venv/") for name in names)
        assert not any("__pycache__" in name for name in names)
        assert not any(name.startswith(".pytest_cache/") for name in names)
        assert not any(name.startswith("TesteRapido/") for name in names)
        assert all(not name.startswith("releases/") for name in names)
        bat = archive.read("videoflow.bat")
        assert b"\r\n" in bat
        assert b"\n" not in bat.replace(b"\r\n", b"")
        assert b"\r" not in bat.replace(b"\r\n", b"")

    checksum_text = checksum_path.read_text(encoding="utf-8")
    expected_hash = hashlib.sha256(zip_path.read_bytes()).hexdigest()
    assert f"{expected_hash}  {zip_path.name}" in checksum_text
    assert hashlib.sha256(zip_path.read_bytes()).hexdigest() == report["verification"][
        "sha256"
    ]
    assert report["verification"]["entries"] == len(names)


def test_build_release_verify_fails_closed_on_leaks_and_validation(
    tmp_path: Path,
) -> None:
    root = _write_fake_workspace(tmp_path, "9.9.9")
    bad_zip = root / "releases" / "bad.zip"
    bad_zip.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(bad_zip, "w") as archive:
        archive.writestr("Legado/leak.py", "x")
        archive.writestr("README.md", "x")
    with pytest.raises(build_release.ReleaseError, match="release_included_legado"):
        build_release.verify_bundle(bad_zip, root)

    with zipfile.ZipFile(bad_zip, "w") as archive:
        archive.writestr(".env", "SECRET=1")
    with pytest.raises(build_release.ReleaseError, match="release_included_env"):
        build_release.verify_bundle(bad_zip, root)

    with zipfile.ZipFile(bad_zip, "w") as archive:
        archive.writestr(".env.local", "SECRET=1")
    with pytest.raises(build_release.ReleaseError, match="release_included_env"):
        build_release.verify_bundle(bad_zip, root)

    with zipfile.ZipFile(bad_zip, "w") as archive:
        archive.writestr(
            "packages/vf-vault/src/vf_vault/render/templates/stat_card.html",
            "<html/>",
        )
    with pytest.raises(
        build_release.ReleaseError,
        match="release_included_vault_templates",
    ):
        build_release.verify_bundle(bad_zip, root)

    with zipfile.ZipFile(bad_zip, "w") as archive:
        archive.writestr(
            "packages/vf-vault/src/vf_vault/pipeline/export.py",
            "legacy",
        )
    with pytest.raises(
        build_release.ReleaseError,
        match="release_included_fcpxml",
    ):
        build_release.verify_bundle(bad_zip, root)

    with zipfile.ZipFile(bad_zip, "w") as archive:
        archive.writestr("timeline.fcpxml", "<fcpxml/>")
    with pytest.raises(
        build_release.ReleaseError,
        match="release_included_fcpxml",
    ):
        build_release.verify_bundle(bad_zip, root)

    with zipfile.ZipFile(bad_zip, "w") as archive:
        archive.writestr("videoflow.bat", b"@echo off\n")
    with pytest.raises(build_release.ReleaseError, match="release_bat_not_crlf"):
        build_release.verify_bundle(bad_zip, root)

    def failing_runner(
        command: list[str],
        *,
        cwd: Path,
    ) -> subprocess.CompletedProcess[str]:
        _ = cwd
        return subprocess.CompletedProcess(command, 1, "falha", "stderr")

    with pytest.raises(build_release.ReleaseError, match="validation_failed"):
        build_release.validate_release(root, runner=failing_runner)

    with pytest.raises(build_release.ReleaseError, match="validation_failed"):
        build_release.build_bundle(root, run_validation=True, runner=failing_runner)

    missing_root = _write_fake_workspace(tmp_path / "missing_case", "9.9.9")
    (missing_root / "AGENTS.md").unlink()
    with pytest.raises(build_release.ReleaseError, match="workspace_missing_required"):
        build_release.build_bundle(missing_root, run_validation=False)

    for required_rel in (
        "packages/vf-vault/AGENTS.md",
        "packages/vf-planner/README.md",
        "docs/MIDIA_APROVADA.md",
        "recipes/testar_vf_decup.md",
    ):
        required_root = _write_fake_workspace(
            tmp_path / f"missing_{Path(required_rel).stem}",
            "9.9.9",
        )
        (required_root / required_rel).unlink()
        with pytest.raises(
            build_release.ReleaseError,
            match="workspace_missing_required",
        ):
            build_release.build_bundle(
                required_root,
                run_validation=False,
            )

    template_root = _write_fake_workspace(tmp_path / "template_leak", "9.9.9")
    templates_dir = (
        template_root
        / "packages"
        / "vf-vault"
        / "src"
        / "vf_vault"
        / "render"
        / "templates"
    )
    templates_dir.mkdir(parents=True)
    (templates_dir / "stat_card.html").write_text("<html/>", encoding="utf-8")
    with pytest.raises(
        build_release.ReleaseError,
        match="workspace_forbidden_vault_templates",
    ):
        build_release.build_bundle(template_root, run_validation=False)

    export_root = _write_fake_workspace(tmp_path / "export_leak", "9.9.9")
    export_path = (
        export_root
        / "packages"
        / "vf-vault"
        / "src"
        / "vf_vault"
        / "pipeline"
        / "export.py"
    )
    export_path.parent.mkdir(parents=True, exist_ok=True)
    export_path.write_text("# legacy fcpxml\n", encoding="utf-8")
    with pytest.raises(
        build_release.ReleaseError,
        match="workspace_forbidden_fcpxml_export",
    ):
        build_release.build_bundle(export_root, run_validation=False)


def test_release_version_matches_pyproject_and_bats_keep_crlf() -> None:
    version = build_release.read_version(ROOT)
    assert re.fullmatch(r"\d+\.\d+\.\d+", version)
    registry = json.loads(
        (ROOT / "mcp_registry.json").read_text(encoding="utf-8")
    )
    assert registry["workspace_version"] == version
    launcher = (ROOT / "videoflow.bat").read_text(encoding="utf-8")
    assert "pack_repomix.py" in launcher
    assert "build_release.py" in launcher
    assert ":mode_release" in launcher
    assert ":mode_repomix" in launcher
    assert "vf-planner-mcp.exe" in launcher
    assert version in launcher
    assert "0.3.0" not in launcher
    assert "run_full_showcase.py" in launcher
    assert "decup_comparison.html" in launcher
    raw = (ROOT / "videoflow.bat").read_bytes()
    assert b"\r\n" in raw
    assert b"\n" not in raw.replace(b"\r\n", b"")
    for name in (
        "instalar_videoflow.bat",
        "preparar_pasta_videoflow.bat",
        "videoflow.bat",
    ):
        assert (ROOT / name).is_file()
    for config_path in sorted(ROOT.glob("repomix*.config.json")):
        payload = json.loads(config_path.read_text(encoding="utf-8"))
        assert f"v{version}" in payload["output"]["filePath"]


def test_release_blocks_missing_vf_planner(tmp_path: Path) -> None:
    root = _write_fake_workspace(tmp_path, "9.9.9")
    shutil.rmtree(root / "packages" / "vf-planner")
    with pytest.raises(build_release.ReleaseError, match="workspace_missing_required"):
        build_release.build_bundle(root, run_validation=False, verify=False)


def test_publish_github_release_creates_and_updates_all_assets(
    tmp_path: Path,
) -> None:
    root = _write_fake_workspace(tmp_path, "9.9.9")
    report = build_release.build_bundle(
        root,
        run_validation=False,
        verify=False,
    )
    releases = Path(report["zip_path"]).parent
    (releases / "repomix-videoflow-v9.9.9.md").write_text(
        "# repomix\n",
        encoding="utf-8",
    )
    (releases / "repomix-videoflow-v9.9.9-src.md").write_text(
        "# repomix src\n",
        encoding="utf-8",
    )
    (releases / "repomix-videoflow-v9.9.9-pkg-vf-planner.md").write_text(
        "# repomix pkg vf-planner\n",
        encoding="utf-8",
    )
    zip_path = Path(report["zip_path"])

    created_commands: list[list[str]] = []

    def create_runner(
        command: list[str],
        *,
        cwd: Path,
    ) -> subprocess.CompletedProcess[str]:
        _ = cwd
        created_commands.append(list(command))
        if command[:3] == ["gh", "release", "view"]:
            return subprocess.CompletedProcess(command, 1, "", "not found")
        return subprocess.CompletedProcess(command, 0, "", "")

    created = build_release.publish_github_release(
        version="9.9.9",
        releases_dir=releases,
        zip_path=zip_path,
        repo="owner/repo",
        runner=create_runner,
    )
    assert created["ok"] is True
    assert created["action"] == "created"
    assert created["tag"] == "v9.9.9"
    assert created["url"] == "https://github.com/owner/repo/releases/tag/v9.9.9"
    create_cmd = created_commands[-1]
    assert create_cmd[:4] == ["gh", "release", "create", "v9.9.9"]
    assert "--verify-tag" in create_cmd
    assert "--latest" in create_cmd
    assert "--title" in create_cmd
    assert "VideoFlow 9.9.9" in create_cmd
    assert "--notes" in create_cmd
    notes = create_cmd[create_cmd.index("--notes") + 1]
    assert build_release._sha256_file(zip_path) in notes
    assert "videoflow-studio-v9.9.9-windows.zip" in notes
    for name in (
        "videoflow-studio-v9.9.9-windows.zip",
        "repomix-videoflow-v9.9.9.md",
        "repomix-videoflow-v9.9.9-src.md",
        "repomix-videoflow-v9.9.9-pkg-vf-planner.md",
        "SHA256SUMS.txt",
    ):
        assert any(Path(part).name == name for part in create_cmd)
        assert name in created["assets"]

    updated_commands: list[list[str]] = []

    def update_runner(
        command: list[str],
        *,
        cwd: Path,
    ) -> subprocess.CompletedProcess[str]:
        _ = cwd
        updated_commands.append(list(command))
        return subprocess.CompletedProcess(command, 0, "{}", "")

    updated = build_release.publish_github_release(
        version="9.9.9",
        releases_dir=releases,
        zip_path=zip_path,
        repo="owner/repo",
        runner=update_runner,
    )
    assert updated["ok"] is True
    assert updated["action"] == "updated"
    assert updated_commands[0][:4] == ["gh", "release", "view", "v9.9.9"]
    assert updated_commands[1][:4] == ["gh", "release", "edit", "v9.9.9"]
    assert "--latest" in updated_commands[1]
    upload_cmd = updated_commands[2]
    assert upload_cmd[:4] == ["gh", "release", "upload", "v9.9.9"]
    assert "--clobber" in upload_cmd
    assert str(zip_path) in upload_cmd

    def failing_runner(
        command: list[str],
        *,
        cwd: Path,
    ) -> subprocess.CompletedProcess[str]:
        _ = cwd
        if command[:3] == ["gh", "release", "view"]:
            return subprocess.CompletedProcess(command, 1, "", "not found")
        return subprocess.CompletedProcess(command, 1, "", "permission denied")

    with pytest.raises(
        build_release.ReleaseError,
        match="github_release_failed: create",
    ):
        build_release.publish_github_release(
            version="9.9.9",
            releases_dir=releases,
            zip_path=zip_path,
            repo="owner/repo",
            runner=failing_runner,
        )


def test_release_blocks_version_divergence_between_workspace_manifests(
    tmp_path: Path,
) -> None:
    root = _write_fake_workspace(tmp_path / "registry_mismatch", "9.9.9")
    registry_path = root / "mcp_registry.json"
    registry = json.loads(registry_path.read_text(encoding="utf-8"))
    registry["workspace_version"] = "9.9.8"
    registry_path.write_text(
        json.dumps(registry, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    with pytest.raises(
        build_release.ReleaseError,
        match="workspace_version_mismatch: mcp_registry.json=9.9.8",
    ):
        build_release.build_bundle(root, run_validation=False, verify=False)

    bat_root = _write_fake_workspace(tmp_path / "bat_mismatch", "9.9.9")
    launcher = bat_root / "videoflow.bat"
    launcher.write_bytes(
        b"@echo off\r\necho VideoFlow 9.9.8 - wrapper\r\nexit /b 0\r\n"
    )
    with pytest.raises(
        build_release.ReleaseError,
        match="workspace_version_mismatch: videoflow.bat=",
    ):
        build_release.build_bundle(bat_root, run_validation=False, verify=False)


def test_bump_workspace_version_updates_manifests_docs_bats_and_configs(
    tmp_path: Path,
) -> None:
    root = _write_fake_workspace(tmp_path, "9.9.9")
    (root / "ARCHITECTURE.md").write_text(
        "# Arquitetura — VideoFlow 9.9.9\nrelease v9.9.9\n",
        encoding="utf-8",
    )
    (root / "AGENTS.md").write_text(
        "Opera o VideoFlow 9.9.9.\n",
        encoding="utf-8",
    )
    (root / "README.md").write_text(
        "# VideoFlow 9.9.9\nZIP videoflow-studio-v9.9.9-windows.zip\n",
        encoding="utf-8",
    )
    (root / "docs" / "DECUP_ENGINES.md").write_text(
        "VideoFlow 9.9.9 motores\n",
        encoding="utf-8",
    )
    (root / "tools" / "vf_studio_setup.py").write_text(
        '"""Unified VideoFlow 9.9.9 setup."""\n',
        encoding="utf-8",
    )
    (root / "tools" / "run_full_showcase.py").write_text(
        'TITLE = "VideoFlow 9.9.9 — Showcase Dual"\n',
        encoding="utf-8",
    )
    (root / "uv.lock").write_text(
        '[[package]]\nname = "videoflow-studio"\nversion = "9.9.9"\n',
        encoding="utf-8",
    )
    launcher = root / "videoflow.bat"
    launcher.write_bytes(
        b"@echo off\r\necho ==== VideoFlow 9.9.9 - launcher ====\r\n"
    )
    for config_path in root.glob("repomix*.config.json"):
        text = config_path.read_text(encoding="utf-8")
        config_path.write_text(text.replace("0.0.1", "9.9.9"), encoding="utf-8")

    assert build_release.next_version("1.2.3", "patch") == "1.2.4"
    assert build_release.next_version("1.2.3", "minor") == "1.3.0"
    assert build_release.next_version("1.2.3", "major") == "2.0.0"
    with pytest.raises(build_release.ReleaseError, match="invalid_version"):
        build_release.next_version("1.2", "patch")

    result = build_release.bump_workspace_version(root, "patch")
    assert result["ok"] is True
    assert result["old_version"] == "9.9.9"
    assert result["new_version"] == "9.9.10"
    assert result["changed"]
    assert build_release.read_version(root) == "9.9.10"
    registry = json.loads(
        (root / "mcp_registry.json").read_text(encoding="utf-8")
    )
    assert registry["workspace_version"] == "9.9.10"
    raw_launcher = launcher.read_bytes()
    assert b"VideoFlow 9.9.10" in raw_launcher
    assert b"\r\n" in raw_launcher
    assert b"\n" not in raw_launcher.replace(b"\r\n", b"")
    for relative in (
        "README.md",
        "ARCHITECTURE.md",
        "AGENTS.md",
        "docs/DECUP_ENGINES.md",
        "tools/vf_studio_setup.py",
        "tools/run_full_showcase.py",
        "uv.lock",
    ):
        content = (root / relative).read_text(encoding="utf-8")
        assert "9.9.10" in content, relative
        assert "9.9.9" not in content, relative
    for config_path in root.glob("repomix*.config.json"):
        payload = json.loads(config_path.read_text(encoding="utf-8"))
        assert "v9.9.10" in payload["output"]["filePath"]
    with pytest.raises(build_release.ReleaseError, match="version_not_bumped"):
        build_release.bump_workspace_version(root, "patch", version="9.9.10")


def test_release_requires_all_repomixes_in_checksums_and_publish(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = _write_fake_workspace(tmp_path, "9.9.9")
    releases = root / "releases"
    releases.mkdir()
    expected_names = [
        "repomix-videoflow-v9.9.9.md",
        "repomix-videoflow-v9.9.9-src.md",
        "repomix-videoflow-v9.9.9-src-core-decup.md",
        "repomix-videoflow-v9.9.9-src-media-vault.md",
        "repomix-videoflow-v9.9.9-interfaces-apis-mcps.md",
        "repomix-videoflow-v9.9.9-pkg-vf-planner.md",
    ]
    assert {
        path.name
        for path in build_release.expected_repomix_paths(root, "9.9.9")
    } == set(expected_names)
    with pytest.raises(build_release.ReleaseError, match="repomix_missing"):
        build_release.require_all_repomixes(root, "9.9.9")

    for index, name in enumerate(expected_names[:-1]):
        (releases / name).write_text(
            f"# repomix {index}\n",
            encoding="utf-8",
        )
    with pytest.raises(build_release.ReleaseError, match="repomix_missing"):
        build_release.build_bundle(
            root,
            run_validation=False,
            verify=False,
            require_repomixes=True,
        )

    (releases / expected_names[-1]).write_text(
        "# repomix package\n",
        encoding="utf-8",
    )
    report = build_release.build_bundle(
        root,
        run_validation=False,
        verify=False,
        require_repomixes=True,
    )
    assert report["ok"] is True
    assert {
        Path(path).name for path in report["repomixes"]
    } == set(expected_names)
    checksum_text = Path(report["checksum_path"]).read_text(encoding="utf-8")
    for name in expected_names:
        assert f"  {name}" in checksum_text
    assert f"  {Path(report['zip_path']).name}" in checksum_text

    (releases / expected_names[1]).unlink()
    with pytest.raises(build_release.ReleaseError, match="repomix_missing"):
        build_release.publish_github_release(
            version="9.9.9",
            releases_dir=releases,
            zip_path=report["zip_path"],
            require_repomixes=True,
            runner=lambda *_args, **_kwargs: pytest.fail(
                "gh não deveria ser chamado sem todos os repomixes"
            ),
        )
    assert (
        build_release.main(
            [
                "--root",
                str(root),
                "--no-repomix",
                "--no-publish-github",
                "--no-git-push",
                "--bump",
                "none",
            ]
        )
        == 1
    )
    assert "repomix_required_for_release" in capsys.readouterr().err


def test_release_main_requires_and_publishes_all_repomixes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = _write_fake_workspace(tmp_path, "9.9.9")
    calls: list[tuple[str, Any]] = []

    def fake_run_repomix(base: Path) -> dict[str, Any]:
        calls.append(("repomix", str(base)))
        for index, path in enumerate(
            build_release.expected_repomix_paths(base, "9.9.9")
        ):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(f"# repomix {index}\n", encoding="utf-8")
        return {"ok": True, "version": "9.9.9", "outputs": [], "subproject_outputs": []}

    def fake_build_bundle(
        base: Path,
        *,
        version: str | None = None,
        verify: bool = True,
        require_repomixes: bool = False,
        **kwargs: Any,
    ) -> dict[str, Any]:
        _ = kwargs
        calls.append(("bundle", (version, verify, require_repomixes)))
        releases = base / "releases"
        zip_path = releases / f"videoflow-studio-v{version}-windows.zip"
        zip_path.parent.mkdir(parents=True, exist_ok=True)
        zip_path.write_bytes(b"zip")
        checksum_path = releases / "SHA256SUMS.txt"
        checksum_path.write_text("checksums\n", encoding="utf-8")
        return {
            "ok": True,
            "version": version,
            "zip_path": str(zip_path),
            "checksum_path": str(checksum_path),
        }

    def fake_publish(**kwargs: Any) -> dict[str, Any]:
        calls.append(("publish", kwargs.get("require_repomixes")))
        return {"ok": True, "assets": []}

    monkeypatch.setattr(build_release, "_run_repomix", fake_run_repomix)
    monkeypatch.setattr(build_release, "build_bundle", fake_build_bundle)
    monkeypatch.setattr(
        build_release,
        "publish_github_release",
        fake_publish,
    )
    rc = build_release.main(
        [
            "--root",
            str(root),
            "--no-git-push",
            "--bump",
            "none",
        ]
    )
    assert rc == 0
    assert calls[0][0] == "repomix"
    assert calls[1] == ("bundle", ("9.9.9", True, True))
    assert calls[2] == ("publish", True)


def test_verify_checksums_detects_tampering(tmp_path: Path) -> None:
    releases = tmp_path / "releases"
    releases.mkdir()
    target = releases / "artifact.bin"
    target.write_bytes(b"conteudo")
    checksum = releases / "SHA256SUMS.txt"
    digest = hashlib.sha256(b"conteudo").hexdigest()
    checksum.write_text(
        f"{digest}  artifact.bin\n{hashlib.sha256(b'outro').hexdigest()}  missing.bin\n",
        encoding="utf-8",
    )
    with pytest.raises(build_release.ReleaseError, match="checksum_target_missing"):
        build_release.verify_checksums(releases)
    checksum.write_text(f"{'0' * 64}  artifact.bin\n", encoding="utf-8")
    with pytest.raises(build_release.ReleaseError, match="checksum_mismatch"):
        build_release.verify_checksums(releases)
    checksum.write_text(f"{digest}  artifact.bin\n", encoding="utf-8")
    verified: dict[str, Any] = build_release.verify_checksums(releases)
    assert verified["ok"] is True
    assert verified["verified"] == ["artifact.bin"]
