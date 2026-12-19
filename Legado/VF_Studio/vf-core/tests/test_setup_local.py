from __future__ import annotations

import json
from pathlib import Path

import pytest

from vf_core import setup_local
from vf_core.setup_local import SetupError


def test_setup_local_creates_workspace(tmp_path) -> None:
    target = tmp_path / "projeto"

    summary = setup_local.run(target, create=True)

    assert summary["ok"] is True
    assert (target / "work").is_dir()
    assert (target / "output").is_dir()
    assert (target / "VF_CORE_GUIDE.md").is_file()
    payload = json.loads((target / "vf_core.json").read_text(encoding="utf-8"))
    assert payload["tool"] == "vf-core"
    assert payload["version"] == "1.20.0"
    assert payload["project_dir"] == str(target.resolve())


def test_setup_local_requires_create(tmp_path) -> None:
    with pytest.raises(setup_local.SetupError):
        setup_local.run(tmp_path / "missing")


def test_setup_local_refuses_global_opencode_config() -> None:
    with pytest.raises(setup_local.SetupError):
        setup_local.run(
            setup_local._global_config_dir() / "projeto",
            create=True,
        )


def test_register_mcp_package_preserves_and_refuses_global(
    tmp_path: Path,
) -> None:
    from vf_core.setup_local import register_mcp_package

    target = tmp_path / "project"
    target.mkdir()
    config_path = target / "opencode.json"
    config_path.write_bytes(
        b"\xef\xbb\xbf"
        + json.dumps(
            {
                "mcp": {
                    "other": {
                        "type": "local",
                        "command": ["other-mcp"],
                        "environment": {"KEEP": "1"},
                    },
                    "vf-fake": {
                        "environment": {"CUSTOM": "x"},
                    },
                }
            }
        ).encode("utf-8")
    )
    (target / "AGENTS.md").write_text("# meu guia\n", encoding="utf-8")
    guide = tmp_path / "GUIDE_SOURCE.md"
    guide.write_text("# guia fake\n", encoding="utf-8")
    global_dir = tmp_path / "global"

    summary = register_mcp_package(
        target,
        create=False,
        self_check=True,
        server_name="vf-fake",
        version="9.9.9",
        global_config_dirs_fn=lambda: [global_dir],
        mcp_command_fn=lambda: ["fake-mcp"],
        guide_source_fn=lambda: guide,
        run_self_check_fn=lambda: {"ok": True},
    )

    assert summary["ok"] is True
    raw = config_path.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")
    payload = json.loads(raw.decode("utf-8-sig"))
    assert payload["mcp"]["other"]["command"] == ["other-mcp"]
    entry = payload["mcp"]["vf-fake"]
    assert entry["command"] == ["fake-mcp"]
    assert entry["environment"]["CUSTOM"] == "x"
    assert entry["environment"]["PYTHONUTF8"] == "1"
    assert entry["environment"]["PYTHONIOENCODING"] == "utf-8"
    assert (target / "opencode.json.bak").is_file()
    assert (target / "AGENTS.md").read_text(
        encoding="utf-8"
    ) == "# meu guia\n"
    assert (target / "VF_FAKE_GUIDE.md").is_file()
    assert summary["self_check"] == {"ok": True}

    with pytest.raises(SetupError, match="global_config_forbidden"):
        register_mcp_package(
            global_dir / "inside",
            create=True,
            server_name="vf-fake",
            version="9.9.9",
            global_config_dirs_fn=lambda: [global_dir],
            mcp_command_fn=lambda: ["fake-mcp"],
            guide_source_fn=lambda: guide,
        )

    broken_target = tmp_path / "broken"
    broken_target.mkdir()
    broken_config = broken_target / "opencode.json"
    broken_config.write_text("{broken", encoding="utf-8")
    with pytest.raises(SetupError):
        register_mcp_package(
            broken_target,
            server_name="vf-fake",
            version="9.9.9",
            global_config_dirs_fn=lambda: [global_dir],
            mcp_command_fn=lambda: ["fake-mcp"],
            guide_source_fn=lambda: guide,
        )
    assert broken_config.read_text(encoding="utf-8") == "{broken"
    assert not (broken_target / "opencode.json.bak").exists()


def test_setup_local_public_helpers(tmp_path: Path) -> None:
    import vf_core
    from vf_core.setup_local import (
        build_mcp_uv_command,
        default_global_config_dirs,
        find_package_guide,
        find_package_project_root,
    )

    assert vf_core.__version__ == "1.20.0"
    root = find_package_project_root(
        Path(vf_core.__file__), "vf-core"
    )
    assert root is not None
    assert (root / "pyproject.toml").is_file()
    assert find_package_project_root(
        Path(vf_core.__file__), "nao-existe"
    ) is None

    command = build_mcp_uv_command(root, "vf-motion-mcp")
    assert command[:3] == ["uv", "run", "--project"]
    assert command[-1] == "vf-motion-mcp"
    fallback = build_mcp_uv_command(None, "vf-motion-mcp")
    assert fallback[1:3] == ["-m", "vf_motion.mcp_server"]

    dirs = default_global_config_dirs()
    assert dirs
    assert all(isinstance(d, Path) for d in dirs)

    pkg = tmp_path / "pkg"
    (pkg / "src" / "vf_x").mkdir(parents=True)
    (pkg / "AGENTS.md").write_text("# guide", encoding="utf-8")
    guide = find_package_guide(pkg / "src" / "vf_x" / "setup_local.py")
    assert guide == pkg / "AGENTS.md"
