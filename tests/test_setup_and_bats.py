"""Phase 8 tests: unified setup, registry and Windows 1-click launcher."""

from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
import tomllib
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _load_module(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


setup = _load_module("vf_studio_setup_phase8", ROOT / "tools" / "vf_studio_setup.py")
free_port = _load_module("vf_free_port_phase8", ROOT / "scripts" / "free_port.py")
configure_apis = _load_module(
    "vf_configure_apis_phase8",
    ROOT / "tools" / "configure_apis.py",
)
fetch_assets = _load_module(
    "vf_fetch_assets_phase8",
    ROOT / "tools" / "fetch_assets.py",
)

EXPECTED_PACKAGES = {
    "vf-core",
    "vf-cut",
    "vf-decup",
    "vf-vault",
    "vf-planner",
    "vf-mograph",
    "vf-broll",
    "vf-audio",
    "vf-captions",
    "vf-shorts",
    "vf-orchestrator",
}
EXPECTED_MCPS = {
    "vf-cut",
    "vf-decup",
    "vf-vault",
    "vf-planner",
    "vf-mograph",
    "vf-broll",
    "vf-audio",
    "vf-captions",
    "vf-shorts",
    "vf-orchestrator",
}
EXPECTED_PROFILES = {"all", "youtube", "shorts", "vault", "minimal"}


def _fake_workspace(tmp_path: Path, name: str = "workspace") -> Path:
    root = tmp_path / name
    root.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(ROOT / "mcp_registry.json", root / "mcp_registry.json")
    registry = json.loads((root / "mcp_registry.json").read_text(encoding="utf-8"))
    for package in registry["packages"]:
        project = root / str(package["path"])
        project.mkdir(parents=True, exist_ok=True)
        (project / "pyproject.toml").write_text(
            f'[project]\nname = "{package["name"]}"\nversion = "0.0.0"\n',
            encoding="utf-8",
        )
        (project / "AGENTS.md").write_text(
            f"# {package['name']} guide\n",
            encoding="utf-8",
        )
        (project / "README.md").write_text(
            f"# {package['name']} readme\n",
            encoding="utf-8",
        )
    for recipe in registry["recipes"]:
        source = ROOT / str(recipe["source"])
        destination = root / str(recipe["source"])
        destination.parent.mkdir(parents=True, exist_ok=True)
        if source.is_file():
            shutil.copyfile(source, destination)
        else:
            destination.write_text(
                f"# {recipe['name']}\n",
                encoding="utf-8",
            )
    command_source = ROOT / ".opencode" / "commands" / "resultados.md"
    if command_source.is_file():
        command_destination = (
            root / ".opencode" / "commands" / "resultados.md"
        )
        command_destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(command_source, command_destination)
    return root


def _make_runner(commands: list[list[str]]) -> Any:
    def runner(
        command: list[str],
        *,
        check: bool = True,
    ) -> subprocess.CompletedProcess[str]:
        _ = check
        commands.append(list(command))
        return subprocess.CompletedProcess(command, 0, "", "")

    return runner


def _clean_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("APPDATA", str(home / "AppData" / "Roaming"))
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    return home


def test_mcp_registry_v2_is_complete_and_paths_exist() -> None:
    registry = setup.load_registry(ROOT)
    assert registry["schema_version"] == 2
    pyproject = tomllib.loads(
        (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    )
    assert (
        registry.get("workspace_version")
        == pyproject["project"]["version"]
    )
    package_names = {item["name"] for item in registry["packages"]}
    assert package_names == EXPECTED_PACKAGES
    for package in registry["packages"]:
        project = ROOT / str(package["path"])
        assert project.is_dir(), package["name"]
        assert (project / "pyproject.toml").is_file(), package["name"]
        assert isinstance(package.get("extras"), list)
        assert package.get("health_entry")
    assert {item["name"] for item in registry["mcps"]} == EXPECTED_MCPS
    for mcp in registry["mcps"]:
        project = ROOT / str(mcp["project"])
        assert project.is_dir(), mcp["name"]
        assert (ROOT / str(mcp["guide"])).is_file(), mcp["name"]
        assert mcp.get("entry")
    profiles = registry["profiles"]
    assert set(profiles) == EXPECTED_PROFILES
    for names in profiles.values():
        assert names
        assert set(names) <= EXPECTED_MCPS
    assert set(profiles["all"]) == EXPECTED_MCPS
    assert "vf-orchestrator" in profiles["all"]
    assert "vf-planner" in profiles["all"]
    assert "vf-planner" in profiles["youtube"]
    assert "vf-decup" in profiles["youtube"]
    assert "vf-planner" in profiles["shorts"]
    assert "vf-decup" in profiles["shorts"]
    assert "vf-vault" in profiles["vault"]
    vault_mcp = next(
        item for item in registry["mcps"] if item["name"] == "vf-vault"
    )
    assert vault_mcp["guide"] == "packages/vf-vault/AGENTS.md"
    assert "vf-cut" in profiles["minimal"]
    assert [recipe["name"] for recipe in registry["recipes"]] == [
        "teste-completo",
        "decupar",
        "youtube",
        "shorts",
        "paula-simples",
        "paula-full",
        "dark-channel",
        "tech-demo",
        "news-rapido",
        "aula-limpa",
        "short-viral",
        "short-demo",
        "short-split-broll",
        "short-dark",
        "testar-vf-decup",
    ]
    for recipe in registry["recipes"]:
        assert (ROOT / str(recipe["source"])).is_file(), recipe["name"]


def test_mcp_registry_parity_with_pyproject_and_local_registration(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clean_home(tmp_path, monkeypatch)
    registry = setup.load_registry(ROOT)
    scripts_by_project: dict[Path, set[str]] = {}
    all_mcp_scripts: set[str] = set()
    for pyproject in sorted((ROOT / "packages").glob("*/pyproject.toml")):
        payload = tomllib.loads(pyproject.read_text(encoding="utf-8"))
        scripts = payload.get("project", {}).get("scripts", {})
        mcp_scripts = {
            str(name) for name in scripts if str(name).endswith("-mcp")
        }
        if mcp_scripts:
            scripts_by_project[pyproject.parent.resolve()] = mcp_scripts
            all_mcp_scripts.update(mcp_scripts)
    registry_projects: set[Path] = set()
    registry_entries: set[str] = set()
    registry_aliases: set[str] = set()
    for mcp in registry["mcps"]:
        project = (ROOT / str(mcp["project"])).resolve()
        registry_projects.add(project)
        entry = str(mcp["entry"])
        registry_entries.add(entry)
        assert entry in scripts_by_project.get(project, set()), mcp["name"]
        aliases = mcp.get("aliases") or []
        for alias in aliases:
            assert str(alias) in scripts_by_project.get(project, set())
            registry_aliases.add(str(alias))
        assert (ROOT / str(mcp["guide"])).is_file()
        command = setup._mcp_command(ROOT, mcp)
        assert command[-1] == entry
        assert "--project" in command
    assert set(scripts_by_project) <= registry_projects
    assert all_mcp_scripts <= registry_entries | registry_aliases

    workspace = _fake_workspace(tmp_path)
    target = tmp_path / "parity_project"
    target.mkdir()
    summary = setup.prepare_folder(
        target,
        root=workspace,
        create=True,
        sync=False,
        profile="all",
    )
    assert summary["ok"] is True
    payload = json.loads(
        (target / "opencode.json").read_text(encoding="utf-8-sig")
    )
    assert set(payload["mcp"]) == {
        str(mcp["name"]) for mcp in registry["mcps"]
    }
    for mcp in registry["mcps"]:
        entry = payload["mcp"][str(mcp["name"])]
        assert entry["command"][-1] == str(mcp["entry"])
        assert (target / "MCP_GUIDES" / f"{mcp['name']}-AGENTS.md").is_file()


def test_setup_prunes_broken_legacy_mcp_entries_and_keeps_other_mcps(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clean_home(tmp_path, monkeypatch)
    workspace = _fake_workspace(tmp_path)
    target = tmp_path / "legacy_project"
    target.mkdir()
    legacy_command = [
        "uv",
        "run",
        "--project",
        str(workspace / "packages" / "vf-legacy"),
        "vf-legacy-mcp",
    ]
    valid_user_command = [
        "uv",
        "run",
        "--project",
        str(workspace / "packages" / "vf-cut"),
        "vf-cut-mcp",
    ]
    (target / "opencode.json").write_text(
        json.dumps(
            {
                "$schema": "https://opencode.ai/config.json",
                "mcp": {
                    "other-mcp": {"command": ["other-mcp"]},
                    "vf-legacy": {"command": legacy_command},
                    "old-legado": {
                        "command": ["python", "Legado/VF_Studio/old_mcp.py"]
                    },
                    "user-custom-cut": {"command": valid_user_command},
                },
            }
        ),
        encoding="utf-8",
    )
    summary = setup.register_mcps(
        target,
        root=workspace,
        create=True,
        profile="minimal",
    )
    assert summary["ok"] is True
    assert (target / "opencode.json.bak").is_file()
    payload = json.loads(
        (target / "opencode.json").read_text(encoding="utf-8-sig")
    )
    assert "other-mcp" in payload["mcp"]
    assert "user-custom-cut" in payload["mcp"]
    assert "vf-legacy" not in payload["mcp"]
    assert "old-legado" not in payload["mcp"]
    assert set(payload["mcp"]) == {
        "other-mcp",
        "user-custom-cut",
        "vf-cut",
        "vf-captions",
    }
    assert "vf-orchestrator" not in payload["mcp"]


def test_sync_and_health_commands_cover_all_packages_and_lite(
    tmp_path: Path,
) -> None:
    workspace = _fake_workspace(tmp_path, "sync_workspace")
    commands: list[list[str]] = []
    runner = _make_runner(commands)
    synced = setup.sync_packages(workspace, runner=runner)
    checked = setup.health_packages(workspace, runner=runner)
    assert len(synced) == 1
    assert len(checked) == 11
    assert len(commands) == 12
    assert synced[0][1] == "sync"
    assert "--all-packages" in synced[0]
    assert "--all-extras" in synced[0]
    assert "--all-groups" in synced[0]
    assert all(command[1] == "run" for command in checked)
    assert any(
        "packages/vf-cut" in part for command in checked for part in command
    )
    assert any(
        "packages/vf-decup" in part for command in checked for part in command
    )
    assert any(
        "packages/vf-orchestrator" in part
        for command in checked
        for part in command
    )
    assert any(
        "packages/vf-planner" in part for command in checked for part in command
    )
    assert any(
        "packages/vf-vault" in part for command in checked for part in command
    )
    assert any(
        "packages/vf-mograph" in part for command in checked for part in command
    )
    assert any(
        "vf-studio" in part for command in checked for part in command
    )
    assert any(
        "doctor" in part for command in checked for part in command
    )
    assert any(
        "vf-vault" in part for command in checked for part in command
    )

    lite_commands: list[list[str]] = []
    lite_synced = setup.sync_packages(
        workspace,
        runner=_make_runner(lite_commands),
        lite=True,
    )
    assert len(lite_synced) == 1
    assert "--all-packages" in lite_synced[0]
    assert "--all-groups" in lite_synced[0]
    assert "--all-extras" not in lite_synced[0]
    assert all("--extra" not in command for command in lite_synced)
    assert len(lite_commands) == 1


def test_install_dry_run_and_quick_test_creation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clean_home(tmp_path, monkeypatch)
    workspace = _fake_workspace(tmp_path)
    commands: list[list[str]] = []
    result = setup.install_all(
        workspace,
        runner=_make_runner(commands),
        dry_run=True,
    )
    assert result["ok"] is True
    assert result["dry_run"] is True
    assert result["lite"] is False
    assert len(result["synced"]) == 1
    assert len(result["health"]) == 11
    assert any("playwright" in part for part in result["browser_install"])
    assert commands == []
    assert not (workspace / "TesteRapido").exists()
    assert result["quick_test"]["dry_run"] is True

    quick = setup.create_quick_test(workspace)
    assert quick["ok"] is True
    target = workspace / "TesteRapido"
    assert Path(quick["quick_test_dir"]) == target.resolve()
    assert (target / "opencode.json").is_file()
    assert (target / "AGENTS.md").is_file()
    assert (target / ".opencode" / "commands" / "teste-completo.md").is_file()
    assert (target / ".opencode" / "command" / "teste-completo.md").is_file()
    assert (target / ".opencode" / "commands" / "testar-vf-decup.md").is_file()
    assert (target / ".opencode" / "command" / "testar-vf-decup.md").is_file()
    assert (target / ".opencode" / "commands" / "resultados.md").is_file()
    assert (target / ".opencode" / "command" / "resultados.md").is_file()
    resultados_text = (
        target / ".opencode" / "commands" / "resultados.md"
    ).read_text(encoding="utf-8")
    assert "studio_resultados" in resultados_text
    assert "audit_results.py" in resultados_text
    assert "RESULTADOS_AUDITORIA.md" in resultados_text
    assert (target / "MCP_GUIDES" / "teste-completo.md").is_file()
    assert (target / "vault_seed").is_dir()
    assert (target / "LEIA-ME.txt").is_file()
    payload = json.loads((target / "opencode.json").read_text(encoding="utf-8-sig"))
    assert set(payload["mcp"]) == EXPECTED_MCPS
    assert "vf-orchestrator" in payload["mcp"]
    assert "vf-planner" in payload["mcp"]
    assert any(
        "packages/vf-planner" in part
        for part in payload["mcp"]["vf-planner"]["command"]
    )
    assert "vf-planner-mcp" in payload["mcp"]["vf-planner"]["command"]
    assert "--project" in payload["mcp"]["vf-vault"]["command"]
    command_text = (target / ".opencode" / "commands" / "teste-completo.md").read_text(
        encoding="utf-8"
    )
    assert command_text.startswith("---\ndescription: ")
    assert "teste completo de todos os MCPs instalados" in command_text

    install_commands: list[list[str]] = []
    installed = setup.install_all(
        workspace,
        runner=_make_runner(install_commands),
        quick_test=True,
    )
    assert installed["ok"] is True
    assert len(installed["synced"]) == 1
    assert len(installed["health"]) == 11
    assert any("playwright" in part for command in install_commands for part in command)
    assert (workspace / "TesteRapido" / "opencode.json").is_file()


def test_prepare_merges_existing_opencode_with_bom_and_spaces(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clean_home(tmp_path, monkeypatch)
    workspace = _fake_workspace(tmp_path)
    target = tmp_path / "Edição" / "Meu Vídeo"
    target.mkdir(parents=True)
    config_path = target / "opencode.json"
    existing_payload = {
        "$schema": "https://opencode.ai/config.json",
        "model": "custom/model",
        "mcp": {
            "other-mcp": {
                "type": "local",
                "command": ["other-mcp"],
                "environment": {"KEEP": "1"},
            },
            "vf-cut": {
                "environment": {"CUSTOM": "x"},
                "enabled": False,
            },
        },
    }
    config_path.write_bytes(
        b"\xef\xbb\xbf"
        + json.dumps(existing_payload, ensure_ascii=False).encode("utf-8")
    )
    custom_agents = "# meu guia customizado\n"
    (target / "AGENTS.md").write_text(custom_agents, encoding="utf-8")
    custom_command = target / ".opencode" / "commands" / "meu-comando.md"
    custom_command.parent.mkdir(parents=True)
    custom_command.write_text("# comando do usuario\n", encoding="utf-8")

    summary = setup.prepare_folder(
        target,
        root=workspace,
        create=True,
        sync=False,
    )
    assert summary["ok"] is True
    assert summary["profile"] == "all"
    assert set(summary["mcps"]) == EXPECTED_MCPS
    assert summary["backup"]
    assert (target / "opencode.json.bak").is_file()
    raw = config_path.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")
    payload = json.loads(raw.decode("utf-8-sig"))
    assert payload["model"] == "custom/model"
    assert payload["mcp"]["other-mcp"]["command"] == ["other-mcp"]
    assert payload["mcp"]["other-mcp"]["environment"]["KEEP"] == "1"
    cut_entry = payload["mcp"]["vf-cut"]
    assert cut_entry["type"] == "local"
    assert cut_entry["enabled"] is True
    assert cut_entry["environment"]["CUSTOM"] == "x"
    assert cut_entry["environment"]["PYTHONUTF8"] == "1"
    assert cut_entry["environment"]["PYTHONIOENCODING"] == "utf-8"
    assert any("packages/vf-cut" in part for part in cut_entry["command"])
    assert any("packages/vf-decup" in part for part in payload["mcp"]["vf-decup"]["command"])
    assert any("packages/vf-vault" in part for part in payload["mcp"]["vf-vault"]["command"])
    assert any(
        "packages/vf-planner" in part
        for part in payload["mcp"]["vf-planner"]["command"]
    )
    assert "matte" in payload["mcp"]["vf-mograph"]["command"]
    orchestrator_entry = payload["mcp"]["vf-orchestrator"]
    assert "vf-studio-mcp" in orchestrator_entry["command"]
    assert (target / "AGENTS.md").read_text(encoding="utf-8") == custom_agents
    assert summary["agents_md"] is None
    assert custom_command.read_text(encoding="utf-8") == "# comando do usuario\n"
    for mcp in EXPECTED_MCPS:
        assert (target / "MCP_GUIDES" / f"{mcp}-AGENTS.md").is_file()
    command_path = target / ".opencode" / "commands" / "teste-completo.md"
    assert command_path.is_file()
    assert command_path.read_text(encoding="utf-8").startswith("---\ndescription: ")
    assert (target / "MCP_GUIDES" / "teste-completo.md").is_file()
    assert (target / ".opencode" / "commands" / "teste-completo.md").is_file()
    assert (target / ".opencode" / "command" / "teste-completo.md").is_file()
    assert (target / ".opencode" / "commands" / "testar-vf-decup.md").is_file()
    assert (target / ".opencode" / "command" / "testar-vf-decup.md").is_file()
    assert (target / ".opencode" / "commands" / "resultados.md").is_file()
    assert (target / ".opencode" / "command" / "resultados.md").is_file()
    assert summary["resultados_command"] == str(
        (target / ".opencode" / "commands" / "resultados.md").resolve()
    )
    assert (target / "MCP_GUIDES" / "testar-vf-decup.md").is_file()
    vault_guide = (target / "MCP_GUIDES" / "vf-vault-AGENTS.md").read_text(
        encoding="utf-8"
    )
    assert vault_guide.startswith("# vf-vault guide")

    second = setup.register_mcps(target, root=workspace, create=True)
    assert second["ok"] is True
    assert json.loads(config_path.read_text(encoding="utf-8-sig"))["mcp"][
        "other-mcp"
    ]["command"] == ["other-mcp"]

    trailing = setup.prepare_folder(
        f"{target}/",
        root=workspace,
        create=False,
        sync=False,
    )
    assert trailing["ok"] is True


def test_prepare_profiles_and_global_config_refusal(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    home = _clean_home(tmp_path, monkeypatch)
    workspace = _fake_workspace(tmp_path)
    expected = {
        "all": EXPECTED_MCPS,
        "youtube": {
            "vf-orchestrator",
            "vf-cut",
            "vf-decup",
            "vf-captions",
            "vf-broll",
            "vf-audio",
            "vf-mograph",
            "vf-planner",
        },
        "shorts": {
            "vf-orchestrator",
            "vf-cut",
            "vf-decup",
            "vf-captions",
            "vf-broll",
            "vf-audio",
            "vf-shorts",
            "vf-planner",
        },
        "vault": {"vf-vault", "vf-broll", "vf-audio"},
        "minimal": {"vf-cut", "vf-captions"},
    }
    for profile, names in expected.items():
        target = tmp_path / f"project_{profile}"
        target.mkdir()
        summary = setup.prepare_folder(
            target,
            root=workspace,
            create=True,
            sync=False,
            profile=profile,
        )
        assert summary["profile"] == profile
        assert set(summary["mcps"]) == names
        payload = json.loads(
            (target / "opencode.json").read_text(encoding="utf-8-sig")
        )
        assert set(payload["mcp"]) == names

    bad_target = tmp_path / "project_bad"
    bad_target.mkdir()
    with pytest.raises(setup.SetupError, match="unknown_profile"):
        setup.register_mcps(
            bad_target,
            root=workspace,
            create=True,
            profile="inexistente",
        )
    assert not (bad_target / "opencode.json").exists()

    global_dir = home / ".config" / "opencode"
    global_dir.mkdir(parents=True)
    with pytest.raises(setup.SetupError, match="global_config_forbidden"):
        setup.register_mcps(global_dir, root=workspace, create=True)
    assert not (global_dir / "opencode.json").exists()
    commands: list[list[str]] = []
    with pytest.raises(setup.SetupError, match="global_config_forbidden"):
        setup.prepare_folder(
            global_dir / "inside",
            root=workspace,
            create=True,
            sync=True,
            runner=_make_runner(commands),
        )
    assert commands == []

    appdata = Path(home / "AppData" / "Roaming") / "opencode"
    with pytest.raises(setup.SetupError, match="global_config_forbidden"):
        setup.register_mcps(appdata / "child", root=workspace, create=True)

    broken = tmp_path / "broken"
    broken.mkdir()
    (broken / "opencode.json").write_text("{broken", encoding="utf-8")
    with pytest.raises(setup.SetupError):
        setup.register_mcps(broken, root=workspace, create=True)
    assert (broken / "opencode.json").read_text(encoding="utf-8") == "{broken"
    assert not (broken / "opencode.json.bak").exists()


def test_missing_package_fails_closed_and_versioned_dir_resolves(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clean_home(tmp_path, monkeypatch)
    workspace = _fake_workspace(tmp_path, "missing_case")
    shutil.rmtree(workspace / "packages" / "vf-audio")
    target = tmp_path / "project_missing"
    target.mkdir()
    with pytest.raises(setup.SetupError, match="missing_registered_mcp"):
        setup.register_mcps(target, root=workspace, create=True)
    assert not (target / "opencode.json").exists()

    versioned_ws = _fake_workspace(tmp_path, "versioned_case")
    original = versioned_ws / "packages" / "vf-cut"
    versioned = versioned_ws / "packages" / "vf-cut-4.5.0"
    shutil.move(str(original), str(versioned))
    (versioned / "pyproject.toml").write_text(
        '[project]\nname = "vf-cut"\nversion = "4.5.0"\n',
        encoding="utf-8",
    )
    (versioned / "AGENTS.md").write_text(
        "# vf-cut guide 4.5.0\n",
        encoding="utf-8",
    )
    assert setup._resolve_package_dir(versioned_ws, "packages/vf-cut") == versioned
    versioned_target = tmp_path / "project_versioned"
    versioned_target.mkdir()
    summary = setup.prepare_folder(
        versioned_target,
        root=versioned_ws,
        create=True,
        sync=False,
        profile="minimal",
    )
    assert summary["ok"] is True
    payload = json.loads(
        (versioned_target / "opencode.json").read_text(encoding="utf-8-sig")
    )
    assert str(versioned) in payload["mcp"]["vf-cut"]["command"]
    assert "4.5.0" in (
        versioned_target / "MCP_GUIDES" / "vf-cut-AGENTS.md"
    ).read_text(encoding="utf-8")
    with pytest.raises(setup.SetupError, match="package_dir_missing"):
        setup._resolve_package_dir(versioned_ws, "packages/vf-inexistente")


def test_setup_cli_dry_run_and_health_dry_run(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    home = _clean_home(tmp_path, monkeypatch)
    workspace = _fake_workspace(tmp_path)
    monkeypatch.setattr(setup, "workspace_root", lambda: workspace)
    rc = setup.main(["install", "--dry-run"])
    assert rc == 0
    output = json.loads(capsys.readouterr().out)
    assert output["ok"] is True
    assert output["dry_run"] is True
    assert len(output["synced"]) == 1
    assert len(output["health"]) == 11
    assert not (workspace / "TesteRapido").exists()
    assert home.is_dir()

    rc_health = setup.main(["health", "--dry-run"])
    assert rc_health == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is True
    assert payload["dry_run"] is True
    assert payload["missing"] == []
    assert set(payload["packages"]) == EXPECTED_PACKAGES
    assert set(payload["mcps"]) == EXPECTED_MCPS
    assert len(payload["commands"]) == 11


def test_write_config_bom_and_atomic_retry(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import os as _os

    target = tmp_path / "opencode.json"
    target.write_bytes(b"\xef\xbb\xbf" + b'{"mcp": {}}')
    setup._write_config(target, {"mcp": {"x": {}}})
    raw = target.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")
    assert json.loads(raw.decode("utf-8-sig")) == {"mcp": {"x": {}}}
    assert list(tmp_path.glob("*.tmp")) == []

    original_replace = _os.replace
    attempts = {"count": 0}

    def flaky_replace(src: object, dst: object) -> None:
        attempts["count"] += 1
        if attempts["count"] <= 2:
            raise PermissionError(5, "Access is denied")
        original_replace(src, dst)

    monkeypatch.setattr(_os, "replace", flaky_replace)
    setup._write_config(target, {"mcp": {"y": {}}})
    assert attempts["count"] == 3
    assert json.loads(target.read_text(encoding="utf-8-sig")) == {"mcp": {"y": {}}}


def test_bats_have_cli_contract_and_crlf() -> None:
    launcher_path = ROOT / "videoflow.bat"
    installer_path = ROOT / "instalar_videoflow.bat"
    preparer_path = ROOT / "preparar_pasta_videoflow.bat"
    for path in (launcher_path, installer_path, preparer_path):
        raw = path.read_bytes()
        assert not raw.startswith(b"\xef\xbb\xbf")
        assert b"\r\n" in raw
        assert b"\n" not in raw.replace(b"\r\n", b"")
        bat_text = path.read_text(encoding="utf-8").lower()
        assert "chcp 65001 >nul" in bat_text
        assert 'set "pythonutf8=1"' in bat_text
        assert 'set "pythonioencoding=utf-8:replace"' in bat_text

    launcher = launcher_path.read_text(encoding="utf-8")
    lowered = launcher.lower()
    for token in (
        "setlocal enabledelayedexpansion",
        'cd /d "%~dp0"',
        "chcp 65001",
        'set "pythonutf8=1"',
        'set "pythonioencoding=utf-8:replace"',
        "scripts\\free_port.py",
        "port 64011",
        "vf_studio_setup.py",
        "install-lite",
        "--lite",
        " prepare ",
        "--create",
        "--profile",
        "vault-ui",
        "vault-stop",
        "test-quick",
        "test-showcase",
        "doctor",
        "resultados",
        "tools\\audit_results.py",
        "apis",
        "repomix",
        "clean",
        "clean_workspace.py",
        "mode_clean",
        "packages\\vf-vault",
        "vf-vault serve",
        "http://127.0.0.1:64011",
        "configure_apis.py",
        "pack_repomix.py",
        "run_full_showcase.py",
        "showcase_out\\vf_cut\\*_vf_cut_final.kdenlive",
        "showcase_out\\vf_decup\\*_vf_decup_final.kdenlive",
        "showcase_out\\decup_comparison.html",
        "usage_error",
        "exit /b 2",
        "1>&2",
        "pause",
        ":menu",
    ):
        assert token in lowered, token
    assert "TesteRapido" in launcher
    assert 'if /i "%cmd%"=="install" goto :mode_install' in lowered
    assert 'if /i "%cmd%"=="install-lite" goto :mode_install_lite' in lowered
    assert 'if /i "%cmd%"=="prepare" goto :mode_prepare' in lowered
    assert (
        'call "%~dp0instalar_videoflow.bat" !no_pause_flag! !install_extra!'
        in lowered
    )
    assert (
        'call "%~dp0instalar_videoflow.bat" --lite '
        "!no_pause_flag! !install_extra!"
    ) in lowered
    assert lowered.count('call "%~dp0instalar_videoflow.bat"') == 2
    for removed in (
        "where uv",
        "astral.sh/uv/install.ps1",
        "where ffmpeg",
        "where ffprobe",
        "winget install gyan.ffmpeg",
        "taskkill /f /im vf-cut-mcp.exe",
        'tools\\vf_studio_setup.py" install',
        'tools\\vf_studio_setup.py" health',
        'configure_apis.py" --import-legacy',
    ):
        assert removed not in lowered, removed
    usage_start = lowered.index("\n:usage_error")
    next_label = lowered.index("\n:mode_install", usage_start)
    usage_block = lowered[usage_start:next_label]
    assert "exit /b 2" in usage_block
    assert "pause" not in usage_block
    assert "1>&2" in usage_block

    # Launcher CLI: --no-pause in any position, no pause for CLI subcommands,
    # exact ERRORLEVEL propagation and pause only in interactive menu/helper.
    assert "--no-pause" in lowered
    assert "vf_no_pause" in lowered
    assert ":parse_leading_flags" in lowered
    assert ":maybe_wait" in lowered
    assert lowered.count('if /i "%~1"=="--no-pause"') >= 12
    showcase_collect_start = lowered.index("\n:showcase_collect")
    showcase_collect_end = lowered.index("\n:showcase_run", showcase_collect_start)
    showcase_collect_block = lowered[showcase_collect_start:showcase_collect_end]
    assert 'if /i "%~1"=="--no-pause"' in showcase_collect_block
    finish_start = lowered.index("\n:finish")
    pause_helper_start = lowered.index("\n:maybe_wait", finish_start)
    finish_block = lowered[finish_start:pause_helper_start]
    assert "if defined interactive" in finish_block
    assert "call :maybe_wait" in finish_block
    assert "goto :menu" in finish_block
    assert "endlocal & exit /b %rc%" in finish_block
    assert all(line.strip() != "pause" for line in finish_block.splitlines())
    pause_helper_block = lowered[pause_helper_start:]
    assert any(line.strip() == "pause" for line in pause_helper_block.splitlines())
    assert 'if "%no_pause%"=="1"' in pause_helper_block
    assert "isinputredirected" in pause_helper_block
    assert "isoutputredirected" in pause_helper_block

    installer = installer_path.read_text(encoding="utf-8").lower()
    for token in (
        "--no-pause",
        "--force",
        "--skip-test",
        "--with-showcase",
        "--lite",
        "vf_no_pause",
        "no_pause",
        "parse_args",
        "where uv",
        "astral.sh/uv/install.ps1",
        "where ffmpeg",
        "where ffprobe",
        "winget install gyan.ffmpeg",
        "where melt",
        "taskkill /f /im vf-cut-mcp.exe",
        "taskkill /f /im vf-decup-mcp.exe",
        "taskkill /f /im vf-vault-mcp.exe",
        "taskkill /f /im vf-planner-mcp.exe",
        "taskkill /f /im vf-mograph-mcp.exe",
        "taskkill /f /im vf-broll-mcp.exe",
        "taskkill /f /im vf-audio-mcp.exe",
        "taskkill /f /im vf-captions-mcp.exe",
        "taskkill /f /im vf-shorts-mcp.exe",
        "taskkill /f /im vf-studio-mcp.exe",
        "scripts\\free_port.py",
        "port 64011",
        "vf_studio_setup.py",
        'vf_studio_setup.py" sync',
        'vf_studio_setup.py" ensure-chromium',
        'vf_studio_setup.py" quick-test',
        "configure_apis.py",
        "--import-legacy-auto",
        "vf-studio doctor",
        "scripts\\run_tests.py",
        "smoke",
        "run_full_showcase.py",
        "--synthetic-only",
        "teste-completo",
        "maybe_wait",
        "isinputredirected",
        "isoutputredirected",
        'set "rc=1"',
        'set "rc=%errorlevel%"',
        'if "%rc%"=="0" set "rc=1"',
        "exit /b %rc%",
    ):
        assert token in installer, token
    for inline in (
        "hashlib.sha256",
        "uv sync",
        "--all-packages",
        "playwright install chromium",
        "ms-playwright",
        "chromium-*",
        "chrome.exe",
        ".venv\\.vf_install_stamp",
        "python -c",
    ):
        assert inline not in installer, inline
    assert "if errorlevel 1 goto :fail" in installer
    assert 'if "%skip_test%"=="1" goto :skip_self_test' in installer
    first_taskkill = installer.index("taskkill /f /im vf-cut-mcp.exe")
    last_taskkill = installer.index("taskkill /f /im vf-studio-mcp.exe")
    free_port_index = installer.index('scripts\\free_port.py')
    sync_index = installer.index('tools\\vf_studio_setup.py" sync')
    chromium_index = installer.index(
        'tools\\vf_studio_setup.py" ensure-chromium'
    )
    legacy_index = installer.index('configure_apis.py" --import-legacy-auto')
    quick_index = installer.index('tools\\vf_studio_setup.py" quick-test')
    doctor_index = installer.index("vf-studio doctor")
    smoke_index = installer.index("scripts\\run_tests.py")
    showcase_index = installer.index("--synthetic-only")
    assert (
        first_taskkill
        < last_taskkill
        < free_port_index
        < sync_index
        < chromium_index
        < legacy_index
        < quick_index
        < doctor_index
        < smoke_index
        < showcase_index
    )
    installer_pause_start = installer.index("\n:maybe_wait")
    installer_pause_block = installer[installer_pause_start:]
    assert "pause" in installer_pause_block
    assert 'if "%no_pause%"=="1"' in installer_pause_block
    assert 'if /i "%vf_no_pause%"=="1"' in installer_pause_block
    assert 'if not "%ci%"==""' in installer_pause_block
    assert all(
        line.strip() != "pause"
        for line in installer[:installer_pause_start].splitlines()
    )

    preparer = preparer_path.read_text(encoding="utf-8").lower()
    for token in (
        'call "%~dp0videoflow.bat" prepare',
        "%*",
        "%~1",
        "set /p",
        "--no-pause",
        "vf_no_pause",
        "maybe_wait",
        "isinputredirected",
        "isoutputredirected",
        "set \"rc=%errorlevel%\"",
        "exit /b %rc%",
    ):
        assert token in preparer, token
    assert "setlocal enabledelayedexpansion" not in preparer
    assert "setlocal disabledelayedexpansion" in preparer
    assert 'call "%~dp0videoflow.bat" prepare %*' in preparer
    assert (
        'call "%~dp0videoflow.bat" prepare "%target%"' in preparer
    )
    preparer_finish_start = preparer.index("\n:finish")
    preparer_pause_start = preparer.index("\n:maybe_wait", preparer_finish_start)
    preparer_finish_block = preparer[preparer_finish_start:preparer_pause_start]
    assert 'if "%interactive_prompt%"=="1"' in preparer_finish_block
    assert "call :maybe_wait" in preparer_finish_block
    assert "endlocal & exit /b %rc%" in preparer_finish_block
    assert all(
        line.strip() != "pause"
        for line in preparer_finish_block.splitlines()
    )
    preparer_pause_block = preparer[preparer_pause_start:]
    assert any(line.strip() == "pause" for line in preparer_pause_block.splitlines())
    assert 'if "%no_pause%"=="1"' in preparer_pause_block


def test_bat_prepare_forwards_quotes_and_normalizes_trailing_slash() -> None:
    preparer = (ROOT / "preparar_pasta_videoflow.bat").read_text(
        encoding="utf-8"
    ).lower()
    launcher = (ROOT / "videoflow.bat").read_text(encoding="utf-8").lower()
    assert "setlocal disabledelayedexpansion" in preparer
    assert "setlocal enabledelayedexpansion" not in preparer
    assert 'call "%~dp0videoflow.bat" prepare %*' in preparer
    assert "forward_args" not in preparer
    prepare_start = launcher.index("\n:mode_prepare")
    prepare_end = launcher.index("\n:mode_vault_ui", prepare_start)
    prepare_block = launcher[prepare_start:prepare_end]
    assert 'set "target_dir=%~1"' in prepare_block
    assert 'for /f "delims=" %%a in ("!target_dir!")' in prepare_block
    assert 'for %%i in ("!target_dir!") do set "target_dir=%%~fi"' in prepare_block
    backslash = "\\"
    assert (
        f'if "!target_dir:~-1!"=="{backslash}" '
        f'if not "!target_dir:~-2!"==":{backslash}"'
        in prepare_block
    )
    assert 'set "target_dir=%target_dir:"=%"' not in prepare_block
    assert "if errorlevel 1 goto :prepare_fail" in prepare_block


def test_resultados_command_source_and_local_installation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clean_home(tmp_path, monkeypatch)
    source = ROOT / ".opencode" / "commands" / "resultados.md"
    assert source.is_file()
    source_text = source.read_text(encoding="utf-8")
    assert source_text.startswith("---\ndescription: ")
    assert "studio_resultados" in source_text
    assert "audit_results.py" in source_text
    assert "RESULTADOS_AUDITORIA.md" in source_text

    workspace = _fake_workspace(tmp_path)
    target = tmp_path / "resultados_project"
    target.mkdir()
    summary = setup.prepare_folder(
        target,
        root=workspace,
        create=True,
        sync=False,
    )
    assert summary["ok"] is True
    destination = target / ".opencode" / "commands" / "resultados.md"
    mirror = target / ".opencode" / "command" / "resultados.md"
    assert destination.is_file()
    assert mirror.is_file()
    assert destination.read_text(encoding="utf-8") == source_text
    assert mirror.read_text(encoding="utf-8") == source_text
    assert Path(summary["resultados_command"]) == destination.resolve()
    assert Path(summary["resultados_command_mirror"]) == mirror.resolve()

    dry_target = tmp_path / "dry_resultados"
    dry = setup.register_mcps(
        dry_target,
        root=workspace,
        create=True,
        dry_run=True,
    )
    assert dry["dry_run"] is True
    assert Path(dry["resultados_command"]).name == "resultados.md"

    launcher = (ROOT / "videoflow.bat").read_text(encoding="utf-8").lower()
    assert 'if /i "%cmd%"=="resultados" goto :mode_resultados' in launcher
    assert "tools\\audit_results.py" in launcher
    assert ":mode_resultados" in launcher


def test_showcase_synthetic_only_flag_uses_short_smoke(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    showcase = _load_module(
        "vf_run_full_showcase_phase5",
        ROOT / "tools" / "run_full_showcase.py",
    )
    calls: list[dict[str, Any]] = []

    def fake_smoke(**kwargs: Any) -> dict[str, Any]:
        calls.append(dict(kwargs))
        return {
            "ok": True,
            "synthetic_only": True,
            "video_duration_sec": 6.0,
            "errors": [],
        }

    monkeypatch.setattr(showcase, "run_synthetic_only_smoke", fake_smoke)
    rc = showcase.main(["--synthetic-only", "--workspace-root", str(ROOT)])
    assert rc == 0
    assert calls == [
        {
            "workspace_root": str(ROOT),
            "auto_approve_clean": True,
        }
    ]
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is True
    assert payload["synthetic_only"] is True
    assert payload["video_duration_sec"] == 6.0


def test_copied_tools_free_port_configure_and_fetch_assets(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    sample = "\n".join(
        [
            "  TCP    127.0.0.1:64011    0.0.0.0:0    LISTENING    4321",
            "  TCP    127.0.0.1:64011    127.0.0.1:50000    ESTABLISHED    9999",
            "  TCP    0.0.0.0:64011      0.0.0.0:0    LISTENING    4321",
            "  TCP    0.0.0.0:64012      0.0.0.0:0    LISTENING    7777",
        ]
    )
    assert free_port.parse_listening_pids(sample, 64011) == [4321]
    assert free_port.parse_listening_pids(sample, 64012) == [7777]

    env_path = tmp_path / ".env"
    env_path.write_text(
        "PIXABAY_API_KEY=abcd1234efgh5678\nPEXELS_API_KEY=\n",
        encoding="utf-8",
    )
    rc = configure_apis.main(["--status", "--env-file", str(env_path)])
    out = capsys.readouterr().out
    assert rc == 0
    assert "abcd...5678" in out
    assert "abcd1234efgh5678" not in out

    approved = tmp_path / "approved"
    init_payload = fetch_assets.init_approved(approved)
    assert init_payload["ok"] is True
    for kind in ("sfx", "music", "broll"):
        assert (approved / kind / "LEIA-ME.txt").is_file()
    (approved / "sfx" / "whoosh.wav").write_bytes(b"x" * 10)
    status = fetch_assets.assets_status(approved)
    assert status["approved_counts"]["sfx"] == 1
    monkeypatch.setenv("U2NET_HOME", str(tmp_path / "u2net"))
    assert fetch_assets.assets_status(approved)["matte"]["cached"] is False
