from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))

from tools import vf_studio_setup  # noqa: E402


def _fake_workspace(tmp_path: Path) -> Path:
    root = tmp_path / "vf-studio"
    root.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(
        REPO_ROOT / "mcp_registry.json",
        root / "mcp_registry.json",
    )
    for name, guide in (
        ("vf-cut", "vf-cut/AGENTS.md"),
        ("vf-captions", "vf-captions/AGENTS.md"),
        ("vf-broll", "vf-broll/AGENTS.md"),
        ("vf-audio", "vf-audio/AGENTS.md"),
        ("vf-shorts", "vf-shorts/AGENTS.md"),
        ("vf-motion", "vf-motion/AGENTS.md"),
    ):
        project = root / name
        project.mkdir()
        guide_path = root / guide
        guide_path.parent.mkdir(parents=True, exist_ok=True)
        guide_path.write_text(
            f"# {name} guide\n",
            encoding="utf-8",
        )
    registry = json.loads(
        (root / "mcp_registry.json").read_text(encoding="utf-8")
    )
    for recipe in registry.get("recipes", []):
        source = REPO_ROOT / str(recipe["source"])
        destination = root / str(recipe["source"])
        destination.parent.mkdir(parents=True, exist_ok=True)
        if source.is_file():
            destination.write_text(
                source.read_text(encoding="utf-8"),
                encoding="utf-8",
            )
        else:
            destination.write_text(
                f"# {recipe['name']}\n",
                encoding="utf-8",
            )
    return root


def test_registry_has_all_packages_and_mcps() -> None:
    registry = vf_studio_setup.load_registry(REPO_ROOT)
    package_names = {
        package["name"] for package in registry["packages"]
    }
    assert package_names == {
        "vf-core",
        "vf-cut",
        "vf-captions",
        "vf-broll",
        "vf-audio",
        "vf-shorts",
        "vf-motion",
    }
    assert {
        mcp["name"] for mcp in registry["mcps"]
    } == {
        "vf-cut",
        "vf-captions",
        "vf-broll",
        "vf-audio",
        "vf-shorts",
        "vf-motion",
    }
    extras = {
        package["name"]: package["extras"]
        for package in registry["packages"]
    }
    assert extras["vf-core"] == ["asr", "vision"]
    assert extras["vf-cut"] == ["align"]
    assert extras["vf-captions"] == ["asr", "align"]
    assert extras["vf-broll"] == []
    assert extras["vf-audio"] == []
    assert extras["vf-shorts"] == []
    assert extras["vf-motion"] == ["matte"]
    assert registry["profiles"] == {
        "all": [
            "vf-cut",
            "vf-captions",
            "vf-broll",
            "vf-audio",
            "vf-shorts",
            "vf-motion",
        ],
        "youtube": [
            "vf-cut",
            "vf-captions",
            "vf-broll",
            "vf-audio",
            "vf-motion",
        ],
        "shorts": [
            "vf-cut",
            "vf-captions",
            "vf-broll",
            "vf-audio",
            "vf-shorts",
        ],
        "minimal": ["vf-cut", "vf-captions"],
    }
    for names in registry["profiles"].values():
        assert "vf-cut" in names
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
    ]
    assert registry["recipes"][0]["source"] == (
        "recipes/teste_completo.md"
    )


def test_sync_and_health_commands_cover_all_packages() -> None:
    commands: list[list[str]] = []

    def runner(
        command: list[str],
        *,
        check: bool = True,
    ) -> subprocess.CompletedProcess[str]:
        commands.append(command)
        return subprocess.CompletedProcess(command, 0, "", "")

    vf_studio_setup.sync_packages(REPO_ROOT, runner=runner)
    vf_studio_setup.health_packages(REPO_ROOT, runner=runner)
    sync_commands = [
        command for command in commands if command[1] == "sync"
    ]
    health_commands = [
        command
        for command in commands
        if command[1] == "run" and command[-1] == "health"
    ]
    assert len(sync_commands) == 7
    assert len(health_commands) == 7
    assert sync_commands[0][-1] == "vision"
    assert "asr" in sync_commands[0]
    assert "align" in sync_commands[1]
    assert sync_commands[2][-1] == "align"
    assert "asr" in sync_commands[2]
    assert "--extra" not in sync_commands[3]
    assert "--extra" not in sync_commands[4]
    assert "--extra" not in sync_commands[5]
    assert sync_commands[6][-1] == "matte"
    assert {
        "vf-core",
        "vf-cut",
        "vf-captions",
        "vf-broll",
        "vf-audio",
        "vf-shorts",
        "vf-motion",
    } == {command[-2] for command in health_commands}


def test_register_mcps_preserves_vf_cut_and_builds_guides(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("APPDATA", str(home / "AppData" / "Roaming"))
    workspace = _fake_workspace(tmp_path)
    target = tmp_path / "project"
    target.mkdir()
    (target / "opencode.json").write_text(
        "\ufeff"
        + json.dumps(
            {"mcp": {"vf-cut": {"type": "local", "command": ["old"]}}}
        ),
        encoding="utf-8",
    )
    summary = vf_studio_setup.register_mcps(
        target,
        root=workspace,
        create=True,
    )
    assert summary["ok"] is True
    assert summary["backup"]
    assert set(summary["mcps"]) == {
        "vf-cut",
        "vf-captions",
        "vf-broll",
        "vf-audio",
        "vf-shorts",
        "vf-motion",
    }
    assert summary["profile"] == "all"
    assert [recipe["name"] for recipe in summary["recipes"]] == [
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
    ]
    for _recipe_name in (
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
    ):
        assert (
            target / ".opencode" / "commands" / f"{_recipe_name}.md"
        ).is_file()
        assert (
            target / "MCP_GUIDES" / f"{_recipe_name}.md"
        ).is_file()
    payload = json.loads(
        (target / "opencode.json").read_text(encoding="utf-8-sig")
    )
    assert "vf-cut" in payload["mcp"]
    entry = payload["mcp"]["vf-captions"]
    assert entry["type"] == "local"
    assert entry["enabled"] is True
    assert entry["command"][0] == "uv"
    assert str(workspace / "vf-captions") in entry["command"]
    broll = payload["mcp"]["vf-broll"]
    assert broll["type"] == "local"
    assert broll["enabled"] is True
    assert str(workspace / "vf-broll") in broll["command"]
    assert broll["environment"]["PYTHONUTF8"] == "1"
    audio = payload["mcp"]["vf-audio"]
    assert audio["type"] == "local"
    assert audio["enabled"] is True
    assert str(workspace / "vf-audio") in audio["command"]
    assert audio["environment"]["PYTHONUTF8"] == "1"
    shorts_entry = payload["mcp"]["vf-shorts"]
    assert shorts_entry["type"] == "local"
    assert str(workspace / "vf-shorts") in shorts_entry["command"]
    motion_entry = payload["mcp"]["vf-motion"]
    assert motion_entry["type"] == "local"
    assert str(workspace / "vf-motion") in motion_entry["command"]
    assert "matte" in motion_entry["command"]
    assert entry["environment"]["PYTHONUTF8"] == "1"
    assert (target / "AGENTS.md").is_file()
    agents_text = (target / "AGENTS.md").read_text(encoding="utf-8")
    assert "/teste-completo" in agents_text
    assert "MCP_GUIDES/teste-completo.md" in agents_text
    assert (target / "MCP_GUIDES" / "vf-cut-AGENTS.md").is_file()
    assert (
        target / "MCP_GUIDES" / "vf-captions-AGENTS.md"
    ).is_file()
    assert (
        target / "MCP_GUIDES" / "vf-broll-AGENTS.md"
    ).is_file()
    assert (
        target / "MCP_GUIDES" / "vf-audio-AGENTS.md"
    ).is_file()
    assert (
        target / "MCP_GUIDES" / "vf-shorts-AGENTS.md"
    ).is_file()
    assert (
        target / "MCP_GUIDES" / "vf-motion-AGENTS.md"
    ).is_file()
    for recipe_name in (
        "teste-completo",
        "decupar",
        "youtube",
        "shorts",
    ):
        assert (
            target / "MCP_GUIDES" / f"{recipe_name}.md"
        ).is_file()
        recipe_command_path = (
            target / ".opencode" / "commands" / f"{recipe_name}.md"
        )
        assert recipe_command_path.is_file()
        assert recipe_command_path.read_text(
            encoding="utf-8"
        ).startswith("---\ndescription: ")
    recipe_guide = target / "MCP_GUIDES" / "teste-completo.md"
    assert recipe_guide.is_file()
    assert "vf-audio" in recipe_guide.read_text(encoding="utf-8")
    recipe_command = (
        target / ".opencode" / "commands" / "teste-completo.md"
    )
    assert recipe_command.is_file()
    command_text = recipe_command.read_text(encoding="utf-8")
    assert command_text.startswith("---\ndescription: ")
    assert "teste completo de todos os MCPs instalados" in command_text
    # v2.7: _write_config preserves an existing UTF-8 BOM.
    assert (target / "opencode.json").read_bytes().startswith(
        b"\xef\xbb\xbf"
    )
    second = vf_studio_setup.register_mcps(
        target,
        root=workspace,
        create=True,
    )
    assert second["ok"] is True
    assert (target / "AGENTS.md").is_file()


def test_quick_test_and_dry_run_install(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    workspace = _fake_workspace(tmp_path)
    summary = vf_studio_setup.create_quick_test(workspace)
    assert summary["quick_test_dir"] == str(
        (workspace / "TesteRapido").resolve()
    )
    assert (
        workspace / "TesteRapido" / "opencode.json"
    ).is_file()
    assert (workspace / "TesteRapido" / "LEIA-ME.txt").is_file()
    for recipe_name in (
        "teste-completo",
        "decupar",
        "youtube",
        "shorts",
    ):
        assert (
            workspace
            / "TesteRapido"
            / "MCP_GUIDES"
            / f"{recipe_name}.md"
        ).is_file()
        assert (
            workspace
            / "TesteRapido"
            / ".opencode"
            / "commands"
            / f"{recipe_name}.md"
        ).is_file()
    quick_payload = json.loads(
        (workspace / "TesteRapido" / "opencode.json").read_text(
            encoding="utf-8-sig"
        )
    )
    assert "vf-cut" in quick_payload["mcp"]
    assert "vf-audio" in quick_payload["mcp"]
    assert "/teste-completo" in (
        workspace / "TesteRapido" / "LEIA-ME.txt"
    ).read_text(encoding="utf-8")
    assert (
        workspace
        / "TesteRapido"
        / "MCP_GUIDES"
        / "teste-completo.md"
    ).is_file()
    assert (
        workspace
        / "TesteRapido"
        / ".opencode"
        / "commands"
        / "teste-completo.md"
    ).is_file()

    commands: list[list[str]] = []

    def runner(
        command: list[str],
        *,
        check: bool = True,
    ) -> subprocess.CompletedProcess[str]:
        commands.append(command)
        return subprocess.CompletedProcess(command, 0, "", "")

    result = vf_studio_setup.install_all(
        REPO_ROOT,
        runner=runner,
        quick_test=False,
    )
    assert result["ok"] is True
    assert len(result["synced"]) == 7
    assert len(result["health"]) == 7


def test_register_mcps_refuses_global_config(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    global_dir = home / ".config" / "opencode"
    global_dir.mkdir(parents=True)
    with pytest.raises(
        vf_studio_setup.SetupError,
        match="global_config_forbidden",
    ):
        vf_studio_setup.register_mcps(
            global_dir,
            root=REPO_ROOT,
            create=True,
        )


def test_unified_bats_and_wrappers_contract() -> None:
    installer = (REPO_ROOT / "instalar_vf_studio.bat").read_text(
        encoding="utf-8"
    )
    preparer = (
        REPO_ROOT / "preparar_pasta_vf_studio.bat"
    ).read_text(encoding="utf-8")
    lowered = installer.lower()
    for token in (
        "setlocal enabledelayedexpansion",
        'cd /d "%~dp0"',
        'set "pythonutf8=1"',
        'set "pythonioencoding=utf-8"',
        "where uv",
        "taskkill /f /im vf-cut-mcp.exe",
        "taskkill /f /im vf-captions-mcp.exe",
        "taskkill /f /im vf-broll-mcp.exe",
        "taskkill /f /im vf-audio-mcp.exe",
        "taskkill /f /im vf-shorts-mcp.exe",
        "taskkill /f /im vf-motion-mcp.exe",
        "vf-studio v3.7.0",
        "where ffmpeg",
        "where ffprobe",
        "winget install gyan.ffmpeg",
        "vf_studio_setup.py",
        "install",
        "preparar_pasta_vf_studio.bat",
        "pause",
    ):
        assert token.lower() in lowered
    prepared = preparer.lower()
    assert "%~1" in preparer
    assert "set /p" in prepared
    assert 'set "target_dir=%target_dir:"=%"' in prepared
    assert ":strip_slash" in prepared
    assert "vf_studio_setup.py" in prepared
    assert "prepare" in prepared
    assert "pause" in prepared
    assert "--profile" in preparer
    assert "PROFILE" in preparer
    assert "vf-studio v3.7.0" in preparer

    for package, version, root_bat, root_prepare in (
        ("vf-core", "v1.20.0", "instalar_vf_studio.bat", "preparar_pasta_vf_studio.bat"),
        ("vf-cut", "v5.5.0", "instalar_vf_studio.bat", "preparar_pasta_vf_studio.bat"),
        ("vf-captions", "v1.19.0", "instalar_vf_studio.bat", "preparar_pasta_vf_studio.bat"),
        ("vf-broll", "v1.20.0", "instalar_vf_studio.bat", "preparar_pasta_vf_studio.bat"),
        ("vf-audio", "v1.19.0", "instalar_vf_studio.bat", "preparar_pasta_vf_studio.bat"),
        ("vf-shorts", "v1.18.0", "instalar_vf_studio.bat", "preparar_pasta_vf_studio.bat"),
        ("vf-motion", "v1.18.0", "instalar_vf_studio.bat", "preparar_pasta_vf_studio.bat"),
    ):
        install_wrapper = (
            REPO_ROOT / package / f"instalar_{package.replace('-', '_')}.bat"
        ).read_text(encoding="utf-8")
        prepare_wrapper = (
            REPO_ROOT
            / package
            / f"preparar_pasta_{package.replace('-', '_')}.bat"
        ).read_text(encoding="utf-8")
        assert version in install_wrapper
        assert version in prepare_wrapper
        assert root_bat in install_wrapper.lower()
        assert root_prepare in prepare_wrapper.lower()
        assert "call" in install_wrapper.lower()
        assert "call" in prepare_wrapper.lower()
    assert "vf-studio v3.7.0" in preparer


def test_register_recipes_preserve_custom_agents_and_commands(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    workspace = _fake_workspace(tmp_path)
    target = tmp_path / "project"
    target.mkdir()
    custom_agents = "# meu guia customizado\n"
    (target / "AGENTS.md").write_text(custom_agents, encoding="utf-8")
    other_command = target / ".opencode" / "commands" / "meu-comando.md"
    other_command.parent.mkdir(parents=True)
    other_command.write_text("# comando do usuário\n", encoding="utf-8")

    summary = vf_studio_setup.register_mcps(
        target,
        root=workspace,
        create=True,
    )
    assert summary["ok"] is True
    assert summary["agents_md"] is None
    assert (target / "AGENTS.md").read_text(encoding="utf-8") == (
        custom_agents
    )
    assert other_command.read_text(encoding="utf-8") == (
        "# comando do usuário\n"
    )
    assert (
        target / "MCP_GUIDES" / "teste-completo.md"
    ).is_file()
    assert (
        target / ".opencode" / "commands" / "teste-completo.md"
    ).is_file()


def test_register_mcps_fails_closed_when_project_missing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    workspace = _fake_workspace(tmp_path)
    shutil.rmtree(workspace / "vf-audio")
    target = tmp_path / "project"
    target.mkdir()
    with pytest.raises(
        vf_studio_setup.SetupError,
        match="missing_registered_mcp",
    ):
        vf_studio_setup.register_mcps(
            target,
            root=workspace,
            create=True,
        )
    assert not (target / "opencode.json").exists()


def test_recipe_covers_every_registered_mcp() -> None:
    registry = vf_studio_setup.load_registry(REPO_ROOT)
    recipe_text = (
        REPO_ROOT / "recipes" / "teste_completo.md"
    ).read_text(encoding="utf-8")
    for mcp in registry["mcps"]:
        assert mcp["name"] in recipe_text
        prefix = mcp["name"].removeprefix("vf-")
        assert f"{prefix}_health" in recipe_text
    assert "/teste-completo" in recipe_text
    assert "teste_completo_out" in recipe_text
    assert "density_sec=45.0" in recipe_text
    assert "pair_video_and_image=True" in recipe_text
    assert "1 vídeo e 1 imagem para cada 45 segundos" in recipe_text
    assert "<stem>_final.kdenlive" in recipe_text
    assert "_final.kdenlive" in recipe_text
    assert "validate-project" in recipe_text
    assert "CREDITS.md" in recipe_text
    assert "allow_vocals=False" in recipe_text
    assert "cut_health(probe_aligner=True)" in recipe_text
    assert "export_blocked == false" in recipe_text
    assert "smart_max_moments=0" in recipe_text
    assert "stages/" in recipe_text
    assert "short_01" in recipe_text
    assert "short_02" in recipe_text
    assert "short_03" in recipe_text
    assert 'dialogue_mode="auto"' in recipe_text
    assert "motion_apply" in recipe_text
    assert "shorts_create" in recipe_text
    # v2.2.0/v2.3.0 guards retained; v2.4.0 consolidation guards below.
    assert (
        'style_rotation=["editorial_gold", "cyber_neon", '
        '"cinema_pill", "mono_terminal", "opus_punch"]'
        in recipe_text
    )
    assert "candidate_id" in recipe_text
    assert "camera_fx" in recipe_text
    assert "motion_suggest_camera_fx" in recipe_text
    assert "blur_bg" in recipe_text
    assert "uv run --project" in recipe_text
    assert "qa-sheet" in recipe_text
    assert "add_trim_clips" in recipe_text
    assert "add_discard_clip_ids" in recipe_text
    assert "complete == true" in recipe_text
    assert "post_glossary_candidates == []" in recipe_text
    assert 'bottom_fit_mode="blur_bg"' in recipe_text
    # Per-item fields must never be written as top-level apply arguments.
    for line in recipe_text.splitlines():
        lowered = line.casefold()
        if "broll_apply(" in lowered:
            assert "fade_in_sec=" not in lowered
            assert "fade_out_sec=" not in lowered
        if "audio_apply(" in lowered or "audio_apply`" in lowered:
            assert "duck_gain_db=" not in lowered
            assert "base_gain_db=" not in lowered
            assert "loop=" not in lowered
    # v2.3.0 consolidation guards: isolated pools, cleanup tools,
    # directed QA sheet and persisted motion result.
    assert "broll_pool" in recipe_text
    assert "audio_pool" in recipe_text
    assert "broll_cleanup_unused" in recipe_text
    assert "audio_cleanup_unused" in recipe_text
    assert "--job-state" in recipe_text
    assert "motion_apply_result.json" in recipe_text
    assert "generate_qa_sheet" in recipe_text
    assert "--timeout 0" in recipe_text


def test_register_mcps_profiles(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))

    minimal_workspace = _fake_workspace(tmp_path / "min-case")
    minimal_target = tmp_path / "min-case" / "project"
    minimal_target.mkdir()
    minimal = vf_studio_setup.register_mcps(
        minimal_target,
        root=minimal_workspace,
        create=True,
        profile="minimal",
    )
    assert minimal["profile"] == "minimal"
    assert set(minimal["mcps"]) == {"vf-cut", "vf-captions"}
    minimal_payload = json.loads(
        (minimal_target / "opencode.json").read_text(
            encoding="utf-8-sig"
        )
    )
    assert set(minimal_payload["mcp"]) == {
        "vf-cut",
        "vf-captions",
    }

    youtube_workspace = _fake_workspace(tmp_path / "yt-case")
    youtube_target = tmp_path / "yt-case" / "project"
    youtube_target.mkdir()
    youtube = vf_studio_setup.register_mcps(
        youtube_target,
        root=youtube_workspace,
        create=True,
        profile="youtube",
    )
    assert set(youtube["mcps"]) == {
        "vf-cut",
        "vf-captions",
        "vf-broll",
        "vf-audio",
        "vf-motion",
    }
    assert "vf-cut" in youtube["mcps"]

    bad_workspace = _fake_workspace(tmp_path / "bad-case")
    bad_target = tmp_path / "bad-case" / "project"
    bad_target.mkdir()
    with pytest.raises(
        vf_studio_setup.SetupError,
        match="unknown_profile",
    ):
        vf_studio_setup.register_mcps(
            bad_target,
            root=bad_workspace,
            create=True,
            profile="invalido",
        )
    assert not (bad_target / "opencode.json").exists()


def test_register_mcps_with_versioned_vf_cut_bundle(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))

    workspace = _fake_workspace(tmp_path / "versioned-case")
    versioned = workspace / "vf-cut-4.4.1"
    shutil.move(str(workspace / "vf-cut"), str(versioned))
    (versioned / "pyproject.toml").write_text(
        '[project]\nname = "vf-cut"\nversion = "4.4.1"\n',
        encoding="utf-8",
    )
    resolved = vf_studio_setup._resolve_package_dir(
        workspace,
        "vf-cut",
    )
    assert resolved == versioned

    target = tmp_path / "versioned-case" / "project"
    target.mkdir()
    summary = vf_studio_setup.register_mcps(
        target,
        root=workspace,
        create=True,
    )
    assert summary["ok"] is True
    assert "vf-cut" in summary["mcps"]
    payload = json.loads(
        (target / "opencode.json").read_text(encoding="utf-8-sig")
    )
    assert "vf-cut" in payload["mcp"]
    assert str(versioned) in payload["mcp"]["vf-cut"]["command"]
    guide_copy = target / "MCP_GUIDES" / "vf-cut-AGENTS.md"
    assert guide_copy.is_file()
    assert "# vf-cut guide" in guide_copy.read_text(encoding="utf-8")

    newest = workspace / "vf-cut-4.5.0"
    newest.mkdir()
    (newest / "pyproject.toml").write_text(
        '[project]\nname = "vf-cut"\nversion = "4.5.0"\n',
        encoding="utf-8",
    )
    (newest / "AGENTS.md").write_text(
        "# vf-cut guide 4.5.0\n",
        encoding="utf-8",
    )
    assert vf_studio_setup._resolve_package_dir(
        workspace,
        "vf-cut",
    ) == newest
    second_target = tmp_path / "versioned-case" / "project2"
    second_target.mkdir()
    second = vf_studio_setup.register_mcps(
        second_target,
        root=workspace,
        create=True,
    )
    assert second["ok"] is True
    second_payload = json.loads(
        (second_target / "opencode.json").read_text(
            encoding="utf-8-sig"
        )
    )
    assert str(newest) in second_payload["mcp"]["vf-cut"]["command"]
    assert "4.5.0" in (
        second_target / "MCP_GUIDES" / "vf-cut-AGENTS.md"
    ).read_text(encoding="utf-8")

    with pytest.raises(
        vf_studio_setup.SetupError,
        match="package_dir_missing: vf-inexistente",
    ):
        vf_studio_setup._resolve_package_dir(
            workspace,
            "vf-inexistente",
        )


def test_v24_root_organization_artifacts() -> None:
    assert (REPO_ROOT / "configurar_apis.bat").is_file()
    assert (REPO_ROOT / "tools" / "configure_apis.py").is_file()
    assert (REPO_ROOT / "docs" / "APIS_E_CHAVES.md").is_file()
    assert (REPO_ROOT / "docs" / "THEMES.md").is_file()
    assert (REPO_ROOT / "themes" / "bernardes_ai.json").is_file()
    assert (REPO_ROOT / "themes" / "canal_principal.json").is_file()
    gitignore = (REPO_ROOT / ".gitignore").read_text(encoding="utf-8")
    assert "\n.env\n" in gitignore
    assert "!.env.example" in gitignore

    recipe_text = (
        REPO_ROOT / "recipes" / "teste_completo.md"
    ).read_text(encoding="utf-8")
    for fragment in (
        "dashboard",
        "clean-cache",
        "diagonal_kb",
        "micro_drift",
        "line_chart",
        "theme=\"bernardes_ai\"",
        "broll_pool",
        "audio_pool",
        # v2.6.0 consolidation guards.
        "broll_search_batch",
        "anchor_word",
        "at_sec",
        "max_duration_sec",
        "5 animações HTML",
        "lower_third",
        "kpi_counter",
        "comparison_table",
        "timeline_steps",
        "attributions_complete",
        "has_alpha == true",
        "no máximo 2 passadas de ASR",
        "matte_model_not_cached_sign_only_fallback",
    ):
        assert fragment in recipe_text, fragment
    # Cache cleanup only after the Shorts stage.
    assert recipe_text.index("clean-cache") > recipe_text.index(
        "shorts_create"
    )
    # v2.8.0 consolidation guards.
    for fragment in (
        "voice_polish",
        "tight_adaptive",
        "variable_pacing",
        "broll_apply_review",
        "youtube-pack",
        "channel_profile",
        "align_peak",
        "music_tracks",
    ):
        assert fragment in recipe_text, fragment
    for recipe_name in (
        "teste_completo.md",
        "youtube.md",
        "shorts.md",
        "decupar.md",
    ):
        lowered = (
            REPO_ROOT / "recipes" / recipe_name
        ).read_text(encoding="utf-8").casefold()
        assert not re.search(r"\bresolve\b", lowered), recipe_name
        assert "premiere" not in lowered, recipe_name
        assert "recut" not in lowered, recipe_name
    assert (REPO_ROOT / "channels" / "bernardes_ai.json").is_file()
    assert (REPO_ROOT / "channels" / "canal_principal.json").is_file()
    assert (REPO_ROOT / "docs" / "CHANNELS.md").is_file()


def test_studio_setup_write_config_preserves_bom_no_tmp(
    tmp_path: Path,
) -> None:
    config_path = tmp_path / "opencode.json"
    config_path.write_bytes(
        b"\xef\xbb\xbf" + b'{"mcp": {}}'
    )
    vf_studio_setup._write_config(config_path, {"mcp": {"x": {}}})
    raw = config_path.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")
    payload = json.loads(raw.decode("utf-8-sig"))
    assert payload == {"mcp": {"x": {}}}
    assert list(tmp_path.glob("*.tmp")) == []
    assert list(tmp_path.glob(".*.tmp")) == []


def test_recipe_v290_pipeline_order_and_terms() -> None:
    recipe = (
        REPO_ROOT / "recipes" / "teste_completo.md"
    ).read_text(encoding="utf-8")
    # Canonical order: cut -> broll -> motion -> audio -> captions.
    order = [
        recipe.index("## Etapa 1 — `vf-cut`"),
        recipe.index("## Etapa 2 — `vf-broll`"),
        recipe.index("## Etapa 3 — `vf-motion`"),
        recipe.index("## Etapa 4 — `vf-audio`"),
        recipe.index("## Etapa 5 — `vf-captions`"),
        recipe.index("## Etapa 6 — `vf-shorts`"),
        recipe.index("## Etapa 7 — Validação final"),
    ]
    assert order == sorted(order)
    for fragment in (
        "anchor_text",
        "enforce_reading_time",
        "screen_speaker_split",
        "allow_attribution",
        "--summary",
        "shared_cache_dir",
        "pre_roll_sec=0.15",
        "dialogue_a1_norm.wav",
    ):
        assert fragment in recipe, fragment
    # Motion renders directly via motion_apply (no duplicated
    # standalone graphic renders), audio before captions.
    assert "`motion_render_graphic` duplicado" in recipe
    assert "motion_apply` direto" in recipe
    assert recipe.index("voice_polish") < recipe.index(
        "## Etapa 5 — `vf-captions`"
    )

    youtube = (
        REPO_ROOT / "recipes" / "youtube.md"
    ).read_text(encoding="utf-8")
    youtube_order = [
        youtube.index("**B-roll (`vf-broll`)**"),
        youtube.index("**Motion (`vf-motion`)**"),
        youtube.index("**Áudio (`vf-audio`)**"),
        youtube.index("**Legendas (`vf-captions`)**"),
        youtube.index("**Validação (`vf-core`)**"),
    ]
    assert youtube_order == sorted(youtube_order)
    for fragment in (
        "anchor_text",
        "enforce_reading_time",
        "allow_attribution",
        "--summary",
        "screen_speaker_split",
    ):
        assert fragment in youtube or fragment in recipe, fragment
    assert "screen_speaker_split" in (
        REPO_ROOT / "recipes" / "shorts.md"
    ).read_text(encoding="utf-8")
    assert "~/.vf-studio/.env" in (
        REPO_ROOT / "docs" / "APIS_E_CHAVES.md"
    ).read_text(encoding="utf-8")

    # Old plan files removed in the v2.9.0/v2.10.0 cleanups.
    assert not (REPO_ROOT / "PLAN-vf-studio-v2.7.0.md").exists()
    assert not (REPO_ROOT / "PLAN-vf-studio-v2.8.0.md").exists()
    assert not (REPO_ROOT / "PLAN-vf-studio-v2.9.0.md").exists()
    assert not (REPO_ROOT / "PLAN-vf-studio-v2.10.0.md").exists()
    # v2.11.0 consolidation guards.
    assert (REPO_ROOT / "docs" / "MIDIA_APROVADA.md").is_file()
    for fragment in ("align_scope", "source_mode", "editorial_checks"):
        assert fragment in recipe, fragment
    # v2.12.0 consolidation guards.
    assert not (REPO_ROOT / "PLAN-vf-studio-v2.11.0.md").exists()
    assert (REPO_ROOT / "baixar_assets.bat").is_file()
    assert (REPO_ROOT / "tools" / "fetch_assets.py").is_file()
    for fragment in (
        "scene-map",
        "extract-thumbnails",
    ):
        assert fragment in recipe, fragment
    assert (
        "locate_phrase" in recipe or "anchor_phrase" in recipe
    )
    assert not (REPO_ROOT / "PLAN-vf-studio-v2.12.0.md").exists()
    assert not (REPO_ROOT / "PLAN-vf-studio-v2.13.0.md").exists()
    # v2.14.0 consolidation guards (strict again after v3.5.0).
    assert not list(REPO_ROOT.glob("PLAN-vf-studio-*.md"))
    # v3.0.0 consolidation guards.
    repomix_config = REPO_ROOT / "repomix.config.json"
    assert repomix_config.is_file()
    _repomix = json.loads(repomix_config.read_text(encoding="utf-8"))
    _patterns = _repomix.get("ignore", {}).get("customPatterns", [])
    assert "releases/**" in _patterns
    assert not any("src" in pattern for pattern in _patterns)
    for _main_recipe in ("teste_completo.md", "youtube.md"):
        _recipe_text = (
            REPO_ROOT / "recipes" / _main_recipe
        ).read_text(encoding="utf-8")
        assert "cache-status" in _recipe_text
        assert "_dados" in _recipe_text
    for _short_recipe in sorted(
        (REPO_ROOT / "recipes").glob("short_*.md")
    ):
        _short_text = _short_recipe.read_text(encoding="utf-8")
        assert "centralizada" not in _short_text
        assert "lower_third" in _short_text
    # v3.1.0 consolidation guards.
    _src_config_path = REPO_ROOT / "repomix.src.config.json"
    assert _src_config_path.is_file()
    _src_config = json.loads(
        _src_config_path.read_text(encoding="utf-8")
    )
    assert _src_config["output"]["filePath"] == (
        "releases/repomix-vf-studio-v3.7.0-src.md"
    )
    _src_patterns = _src_config.get("ignore", {}).get(
        "customPatterns", []
    )
    assert "**/tests/**" in _src_patterns
    assert "releases/**" in _src_patterns
    assert "*/src/**/*.py" in _src_config.get("include", [])
    for _long_name in (
        "aula_limpa.md",
        "dark_channel.md",
        "news_rapido.md",
        "paula_full.md",
        "paula_simples.md",
        "tech_demo.md",
    ):
        _long_text = (
            REPO_ROOT / "recipes" / _long_name
        ).read_text(encoding="utf-8")
        assert "apresentador centralizado nos Shorts" not in _long_text
    for _short_name in (
        "short_dark.md",
        "short_demo.md",
        "short_split_broll.md",
        "short_viral.md",
    ):
        _short_full = (
            REPO_ROOT / "recipes" / _short_name
        ).read_text(encoding="utf-8")
        assert "_dados/relatorios/qa_contact_sheet.png" in _short_full
    _viral_text = (
        REPO_ROOT / "recipes" / "short_viral.md"
    ).read_text(encoding="utf-8")
    assert "sem loop excessivo" not in _viral_text
    # v3.3.0 consolidation guards.
    for _split_config_name, _split_file in (
        (
            "repomix.src-core-cut.config.json",
            "releases/repomix-vf-studio-v3.7.0-src-core-cut.md",
        ),
        (
            "repomix.src-media.config.json",
            "releases/repomix-vf-studio-v3.7.0-src-media.md",
        ),
    ):
        _split_path = REPO_ROOT / _split_config_name
        assert _split_path.is_file()
        _split_cfg = json.loads(
            _split_path.read_text(encoding="utf-8")
        )
        assert _split_cfg["output"]["filePath"] == _split_file
    assert "sem tapar o rosto" not in _viral_text
    assert _viral_text.index("**B-roll") < _viral_text.index(
        "**Motion"
    )
    for _qa_name in (
        "short_viral.md",
        "short_demo.md",
        "short_split_broll.md",
        "short_dark.md",
        "shorts.md",
    ):
        _qa_text = (
            REPO_ROOT / "recipes" / _qa_name
        ).read_text(encoding="utf-8")
        assert "qa-sheet" in _qa_text
        _legendas_pos = _qa_text.find("Legendas")
        if _legendas_pos < 0:
            _legendas_pos = _qa_text.index("captions_generate")
        assert _qa_text.index("qa-sheet") > _legendas_pos
    for _full_name in (
        "teste_completo.md",
        "youtube.md",
        "shorts.md",
        "decupar.md",
    ):
        _full_text = (
            REPO_ROOT / "recipes" / _full_name
        ).read_text(encoding="utf-8")
        assert "_dados/relatorios/qa_contact_sheet.png" in _full_text
        assert "reuse-or-status" in _full_text
        assert "cache-prune" in _full_text
    for fragment in (
        "motion_status",
        "qa_contact_sheet.png",
        "auto_apply_safe_actions",
        "cross_stage_duplicate_sources",
        "caption_size=\"media\"",
        "caption_position=\"bottom\"",
        "media",
        "grande",
        "lower_third",
        "refresh_downstream",
    ):
        assert fragment in recipe, fragment
    decupar = (
        REPO_ROOT / "recipes" / "decupar.md"
    ).read_text(encoding="utf-8")
    assert 'align_scope="all_kept"' in decupar
    channels_doc = (
        REPO_ROOT / "docs" / "CHANNELS.md"
    ).read_text(encoding="utf-8")
    assert "local_broll_dir" in channels_doc
    # v3.4.0 consolidation guards: native subtitle sidecar, dados
    # artifact paths and scene_map preflight in the recipes.
    for _recipe_file in sorted(
        (REPO_ROOT / "recipes").glob("*.md")
    ):
        _recipe_body = _recipe_file.read_text(encoding="utf-8")
        assert ".kdenlive.ass" in _recipe_body, _recipe_file.name
    for fragment in (
        "_dados/revisao/broll_candidates.html",
        "_dados/relatorios/thumbnails/thumbnails_sheet.png",
        "_dados/relatorios/YOUTUBE_UPLOAD.md",
        "has_face && !is_screen_recording && !in_corner",
        "~12–15 s/gráfico",
        "audio_sfx_repeated_same_file",
        "text_behind_segment_not_presenter_face",
    ):
        assert fragment in recipe, fragment
    _shorts_text = (
        REPO_ROOT / "recipes" / "shorts.md"
    ).read_text(encoding="utf-8")
    assert "pip_corner_risk_avoid_full_face_or_split" in _shorts_text
    assert "screen_frac >= 0.35" in _shorts_text
    # v3.4.1 consolidation guards: uncompressed split Repomixes,
    # vf-cut AGENTS naming and per-short post-caption QA sheet.
    for _split_name in (
        "repomix.src-core-cut.config.json",
        "repomix.src-media.config.json",
    ):
        _split_cfg = json.loads(
            (REPO_ROOT / _split_name).read_text(encoding="utf-8")
        )
        assert _split_cfg["output"]["compress"] is False
    _cut_agents = (
        REPO_ROOT / "vf-cut" / "AGENTS.md"
    ).read_text(encoding="utf-8")
    assert "<video_stem>_kdenlive.kdenlive" not in _cut_agents
    _etapa6 = recipe[
        recipe.index("## Etapa 6") : recipe.index("## Etapa 7")
    ]
    for _num in (1, 2, 3):
        assert (
            f"qa-sheet teste_completo_out/short_0{_num}/"
            f"short_0{_num}.kdenlive"
            in _etapa6
        )
    assert "~1–2 min" not in youtube


def test_v350_consolidation_guards() -> None:
    offenders: list[str] = []
    for path in sorted(REPO_ROOT.glob("*/src/**/*.py")):
        text = path.read_text(encoding="utf-8")
        if '"-vsync"' in text or "'-vsync'" in text:
            offenders.append(str(path.relative_to(REPO_ROOT)))
    assert offenders == []

    recipe = (REPO_ROOT / "recipes" / "teste_completo.md").read_text(
        encoding="utf-8"
    )
    assert 'caption_size="media"' in recipe
    assert 'caption_position="bottom"' in recipe
    etapa6 = recipe[recipe.index("## Etapa 6") : recipe.index("## Etapa 7")]
    assert etapa6.count('caption_size="grande"') >= 3
    assert etapa6.count('caption_position="lower_third"') >= 3
    short_demo = (REPO_ROOT / "recipes" / "short_demo.md").read_text(
        encoding="utf-8"
    )
    assert 'caption_size="grande"' in short_demo
    assert 'caption_position="lower_third"' in short_demo
    for name in ("teste_completo.md", "youtube.md"):
        body = (REPO_ROOT / "recipes" / name).read_text(encoding="utf-8")
        assert "_dados/revisao/review.html" not in body
        assert "_dados/revisao/review_broll.html" in body

    baixar = (REPO_ROOT / "baixar_assets.bat").read_text(encoding="utf-8")
    assert 'for %%I in ("%~dp0.") do set "ROOT=%%~fI"' in baixar
    assert r'"%ROOT%\vf-core"' in baixar
    assert r'"%ROOT%\tools\fetch_assets.py"' in baixar

    expected_configs = {
        "repomix.config.json": "releases/repomix-vf-studio-v3.7.0.md",
        "repomix.src.config.json": "releases/repomix-vf-studio-v3.7.0-src.md",
        "repomix.src-core-cut.config.json": (
            "releases/repomix-vf-studio-v3.7.0-src-core-cut.md"
        ),
        "repomix.src-media.config.json": (
            "releases/repomix-vf-studio-v3.7.0-src-media.md"
        ),
    }
    for name, target in expected_configs.items():
        config = json.loads(
            (REPO_ROOT / name).read_text(encoding="utf-8")
        )
        assert config["output"]["filePath"] == target
        if "src-" in name:
            assert config["output"]["compress"] is False
    assert not list(REPO_ROOT.glob("PLAN-vf-studio-*.md"))


def test_v360_consolidation_guards() -> None:
    recipe = (REPO_ROOT / "recipes" / "teste_completo.md").read_text(
        encoding="utf-8"
    )
    etapa6 = recipe[recipe.index("## Etapa 6") : recipe.index("## Etapa 7")]
    for number in (1, 2, 3):
        expected = (
            f"qa-sheet teste_completo_out/short_0{number}/"
            f"short_0{number}.kdenlive --output-dir "
            f"teste_completo_out/short_0{number}"
        )
        assert expected in etapa6
    for qa_line in etapa6.splitlines():
        if "vf-core qa-sheet" in qa_line and "teste_completo_out/short_" in qa_line:
            assert "--output-dir" in qa_line

    for name in ("shorts.md", "short_viral.md", "short_demo.md",
                 "short_split_broll.md", "short_dark.md"):
        body = (REPO_ROOT / "recipes" / name).read_text(encoding="utf-8")
        normalized = " ".join(body.split())
        assert "vf-core qa-sheet" in normalized
        assert "--output-dir <pasta-do-short>" in normalized

    for name in ("teste_completo.md", "decupar.md", "youtube.md"):
        body = (REPO_ROOT / "recipes" / name).read_text(encoding="utf-8")
        assert "text_corrections={...}" in body, name
        assert "cut_export" in body, name
        assert "3ª" in body or "terceira" in body, name
        assert "0.5 s" in body, name
        assert "1.0 s" in body, name
        assert "palavra-alvo" in body, name

    for path in sorted(REPO_ROOT.glob("*/src/**/*.py")):
        text = path.read_text(encoding="utf-8")
        assert '"-vsync"' not in text and "'-vsync'" not in text
    for split_name in (
        "repomix.src-core-cut.config.json",
        "repomix.src-media.config.json",
    ):
        cfg = json.loads(
            (REPO_ROOT / split_name).read_text(encoding="utf-8")
        )
        assert "v3.7.0" in cfg["output"]["filePath"]
        assert cfg["output"]["compress"] is False
    assert not list(REPO_ROOT.glob("PLAN-vf-studio-*.md"))


def test_write_config_retries_permission_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import os as _os

    target = tmp_path / "opencode.json"
    target.write_text("{}", encoding="utf-8")
    original_replace = _os.replace
    attempts = {"count": 0}

    def flaky_replace(src, dst):
        attempts["count"] += 1
        if attempts["count"] <= 2:
            raise PermissionError(5, "Access is denied")
        return original_replace(src, dst)

    monkeypatch.setattr(_os, "replace", flaky_replace)
    vf_studio_setup._write_config(target, {"mcp": {"x": {}}})
    payload = json.loads(target.read_text(encoding="utf-8-sig"))
    assert payload == {"mcp": {"x": {}}}
    assert attempts["count"] == 3
    assert list(tmp_path.glob("*.tmp")) == []


def test_v370_consolidation_guards() -> None:
    for path in sorted(REPO_ROOT.glob("*/src/**/*.py")):
        text = path.read_text(encoding="utf-8")
        assert "-vsync" not in text, path
    recipe = (REPO_ROOT / "recipes" / "teste_completo.md").read_text(
        encoding="utf-8"
    )
    normalized_recipe = " ".join(recipe.split())
    assert "audio_search_batch" in recipe
    assert (
        "vf-core organize-output <pasta-de-saida> --dry-run"
        in normalized_recipe
    )
    assert 'avoid_screen_recording=True' in recipe
    assert 'update_mode="merge"' in recipe
    assert 'shorts_create(layout="split_screen")' in recipe
    assert "bottom_media_paths" in recipe
    assert "broll.json" in recipe
    for name in ("teste_completo.md", "youtube.md"):
        body = (REPO_ROOT / "recipes" / name).read_text(
            encoding="utf-8"
        )
        normalized_body = " ".join(body.split())
        assert "audio_search_batch" in body, name
        assert (
            "vf-core organize-output <pasta-de-saida> --dry-run"
            in normalized_body
        ), name
        assert 'avoid_screen_recording=True' in body, name
    for name in ("shorts.md", "short_split_broll.md"):
        body = (REPO_ROOT / "recipes" / name).read_text(
            encoding="utf-8"
        )
        assert "broll.json" in body, name
        assert "bottom_media_paths" in body, name
    expected_configs = {
        "repomix.config.json": "releases/repomix-vf-studio-v3.7.0.md",
        "repomix.src.config.json": "releases/repomix-vf-studio-v3.7.0-src.md",
        "repomix.src-core-cut.config.json": (
            "releases/repomix-vf-studio-v3.7.0-src-core-cut.md"
        ),
        "repomix.src-media.config.json": (
            "releases/repomix-vf-studio-v3.7.0-src-media.md"
        ),
    }
    for name, target in expected_configs.items():
        config = json.loads(
            (REPO_ROOT / name).read_text(encoding="utf-8")
        )
        assert config["output"]["filePath"] == target
        if "src-core-cut" in name or "src-media" in name:
            assert config["output"]["compress"] is False
    assert not list(REPO_ROOT.glob("PLAN-vf-studio-*.md"))
