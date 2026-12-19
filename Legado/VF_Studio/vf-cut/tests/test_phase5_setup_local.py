from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from vf_cut import setup_local

SOURCE_AGENTS = Path(__file__).resolve().parents[1] / "AGENTS.md"


def test_register_in_empty_dir(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    target = tmp_path / "projeto com espaços"
    monkeypatch.setattr(setup_local, "_project_root", lambda: None)
    monkeypatch.setattr(setup_local, "_uv_available", lambda: False)

    summary = setup_local.run(target, create=True, self_check=False)

    assert summary["ok"] is True
    config_path = target / "opencode.json"
    raw = config_path.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf")
    config = json.loads(raw.decode("utf-8"))
    assert config["$schema"] == "https://opencode.ai/config.json"
    vf_cut = config["mcp"]["vf-cut"]
    assert vf_cut["type"] == "local"
    assert vf_cut["enabled"] is True
    assert vf_cut["command"] == [
        str(Path(sys.executable).resolve()),
        "-m",
        "vf_cut.mcp_server",
    ]
    assert vf_cut["environment"] == {
        "PYTHONUTF8": "1",
        "PYTHONIOENCODING": "utf-8",
    }
    assert (target / "AGENTS.md").read_text(encoding="utf-8") == (
        SOURCE_AGENTS.read_text(encoding="utf-8")
    )
    assert not (target / "VF_CUT_GUIDE.md").exists()
    assert summary["backup"] is None


def test_register_preserves_existing_mcp_environment(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    target = tmp_path / "projeto"
    target.mkdir()
    config_path = target / "opencode.json"
    config_path.write_text(
        json.dumps(
            {
                "$schema": "https://opencode.ai/config.json",
                "mcp": {
                    "outro-mcp": {
                        "type": "local",
                        "command": ["outro"],
                    },
                    "vf-cut": {
                        "type": "local",
                        "command": ["old"],
                        "enabled": False,
                        "timeout": 30,
                        "environment": {
                            "KEEP": "1",
                            "PYTHONUTF8": "0",
                        },
                    },
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(setup_local, "_project_root", lambda: None)
    monkeypatch.setattr(setup_local, "_uv_available", lambda: False)

    setup_local.run(target, self_check=False)

    config = json.loads(config_path.read_text(encoding="utf-8"))
    vf_cut = config["mcp"]["vf-cut"]
    assert config["mcp"]["outro-mcp"] == {
        "type": "local",
        "command": ["outro"],
    }
    assert vf_cut["timeout"] == 30
    assert vf_cut["enabled"] is True
    assert vf_cut["environment"] == {
        "KEEP": "1",
        "PYTHONUTF8": "1",
        "PYTHONIOENCODING": "utf-8",
    }


def test_register_uses_uv_extra_align_in_source_checkout(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "pyproject.toml").write_text(
        '[project]\nname = "vf-cut"\nversion = "4.2.0"\n',
        encoding="utf-8",
    )
    target = tmp_path / "projeto"
    monkeypatch.setattr(setup_local, "_project_root", lambda: repo)
    monkeypatch.setattr(setup_local, "_uv_available", lambda: True)

    setup_local.run(target, create=True, self_check=False)

    config = json.loads(
        (target / "opencode.json").read_text(encoding="utf-8")
    )
    assert config["mcp"]["vf-cut"]["command"] == [
        "uv",
        "run",
        "--extra",
        "align",
        "--project",
        str(repo),
        "vf-cut-mcp",
    ]


def test_preserve_bom_other_mcp_and_existing_agents(tmp_path: Path) -> None:
    target = tmp_path / "projeto"
    target.mkdir()
    original = {
        "$schema": "https://opencode.ai/config.json",
        "theme": "dark",
        "mcp": {
            "outro-mcp": {
                "type": "local",
                "command": ["outro"],
                "enabled": True,
            }
        },
    }
    original_bytes = b"\xef\xbb\xbf" + json.dumps(
        original, ensure_ascii=False, indent=2
    ).encode("utf-8")
    config_path = target / "opencode.json"
    config_path.write_bytes(original_bytes)
    (target / "AGENTS.md").write_text("# Meu AGENTS\n", encoding="utf-8")

    summary = setup_local.run(target, self_check=False)

    assert summary["backup"] == str((target / "opencode.json.bak").resolve())
    assert (target / "opencode.json.bak").read_bytes() == original_bytes
    assert not (target / "opencode.json").read_bytes().startswith(b"\xef\xbb\xbf")

    updated = json.loads((target / "opencode.json").read_text(encoding="utf-8"))
    assert updated["theme"] == "dark"
    assert updated["mcp"]["outro-mcp"] == original["mcp"]["outro-mcp"]
    assert updated["mcp"]["vf-cut"]["type"] == "local"

    assert (target / "AGENTS.md").read_text(encoding="utf-8") == "# Meu AGENTS\n"
    guide = target / "VF_CUT_GUIDE.md"
    assert guide.read_text(encoding="utf-8") == SOURCE_AGENTS.read_text(
        encoding="utf-8"
    )
    assert any("AGENTS.md" in warning for warning in summary["warnings"])


def test_missing_target_requires_create(tmp_path: Path) -> None:
    target = tmp_path / "nao-existe"
    with pytest.raises(setup_local.SetupError, match="--create"):
        setup_local.run(target, self_check=False)
    assert not target.exists()


def test_refuses_global_config_target(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    global_dir = home / ".config" / "opencode"
    global_dir.mkdir(parents=True)

    with pytest.raises(setup_local.SetupError, match="global"):
        setup_local.run(global_dir, create=True, self_check=False)

    assert not (global_dir / "opencode.json").exists()


def test_global_config_is_not_created_or_touched(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    global_dir = home / ".config" / "opencode"
    global_dir.mkdir(parents=True)
    sentinel = global_dir / "sentinel.txt"
    sentinel.write_text("keep", encoding="utf-8")
    before = sorted(path.name for path in global_dir.iterdir())

    setup_local.run(tmp_path / "projeto", create=True, self_check=False)

    after = sorted(path.name for path in global_dir.iterdir())
    assert after == before
    assert sentinel.read_text(encoding="utf-8") == "keep"


def test_invalid_existing_json_fails_closed(tmp_path: Path) -> None:
    target = tmp_path / "projeto"
    target.mkdir()
    config_path = target / "opencode.json"
    config_path.write_text("{not json", encoding="utf-8")

    with pytest.raises(setup_local.SetupError, match="JSON"):
        setup_local.run(target, self_check=False)

    assert config_path.read_text(encoding="utf-8") == "{not json"
    assert not (target / "opencode.json.bak").exists()


def test_module_cli_registers_local_workspace(tmp_path: Path) -> None:
    target = tmp_path / "cli"
    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "vf_cut.setup_local",
            str(target),
            "--create",
            "--no-self-check",
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    payload = json.loads(completed.stdout)
    assert payload["ok"] is True
    assert (target / "opencode.json").is_file()
    assert (target / "AGENTS.md").is_file()


def test_unified_installer_bat_contains_required_steps() -> None:
    bat = (
        Path(__file__).resolve().parents[2]
        / "instalar_vf_studio.bat"
    ).read_text(encoding="utf-8")
    lowered = bat.lower()
    for token in (
        "setlocal enabledelayedexpansion",
        'cd /d "%~dp0"',
        'set "PYTHONUTF8=1"',
        'set "PYTHONIOENCODING=utf-8"',
        "where uv",
        "taskkill /F /IM vf-cut-mcp.exe",
        "taskkill /F /IM vf-captions-mcp.exe",
        "vf_studio_setup.py",
        "install",
        "where ffmpeg",
        "where ffprobe",
        "winget install gyan.ffmpeg",
        "preparar_pasta_vf_studio.bat",
        "pause",
    ):
        assert token.lower() in lowered
    assert lowered.index("taskkill") < lowered.index(
        "vf_studio_setup.py"
    )
    assert "aligner" not in lowered
    assert "qwen-asr" not in lowered
    assert "set /p" not in lowered
