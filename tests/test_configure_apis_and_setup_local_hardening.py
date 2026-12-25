"""Testes da Fase 3: hardening de configure_apis e setup_local."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _load_configure_apis() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "vf_configure_apis_hardening",
        ROOT / "tools" / "configure_apis.py",
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


configure_apis = _load_configure_apis()


def test_configure_apis_rejects_invalid_timeout_and_empty_key() -> None:
    called = {"value": False}

    def fail_fetch(*_args: object, **_kwargs: object) -> Any:
        called["value"] = True
        raise AssertionError("não deveria chamar HTTP")

    for invalid_timeout in (float("nan"), float("inf"), -float("inf"), 0.0, -1.0):
        with pytest.raises(ValueError, match="invalid_timeout_sec"):
            configure_apis.test_provider_key(
                "pixabay",
                "abc",
                http_get_fn=fail_fetch,
                timeout_sec=invalid_timeout,
            )
    result = configure_apis.test_provider_key(
        "pixabay",
        "   ",
        http_get_fn=fail_fetch,
    )
    assert result == {
        "ok": False,
        "provider": "pixabay",
        "status_code": 0,
        "message": "chave_vazia",
    }
    assert called["value"] is False


def test_configure_apis_blocks_non_http_redirect(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _FakeResponse:
        status = 200

        def __enter__(self) -> _FakeResponse:
            return self

        def __exit__(self, *_args: object) -> bool:
            return False

        def geturl(self) -> str:
            return "file:///etc/passwd"

    def fake_urlopen(_request: object, timeout: float = 10.0) -> _FakeResponse:
        _ = timeout
        return _FakeResponse()

    monkeypatch.setattr(
        configure_apis.urllib.request,
        "urlopen",
        fake_urlopen,
    )
    result = configure_apis.test_provider_key(
        "pixabay",
        "abc",
        timeout_sec=1.0,
    )
    assert result == {
        "ok": False,
        "provider": "pixabay",
        "status_code": 0,
        "message": "erro_rede",
    }

    opened: list[str] = []
    docs_file = ROOT / "docs" / "APIS_E_CHAVES.md"
    assert configure_apis._safe_open_target(
        str(docs_file), opened.append
    ) is True
    assert opened == [str(docs_file.resolve())]
    assert configure_apis._safe_open_target(
        "https://example.com/docs", opened.append
    ) is True
    assert configure_apis._safe_open_target(
        "file:///etc/passwd", opened.append
    ) is False
    assert configure_apis._safe_open_target(
        "javascript:alert(1)", opened.append
    ) is False


def test_configure_apis_handles_keyboard_interrupt_and_unreadable_legacy(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    env_path = tmp_path / ".env"

    def interrupt_input(_prompt: str) -> str:
        raise KeyboardInterrupt

    assert configure_apis.interactive_menu(
        env_path, input_fn=interrupt_input
    ) == 130

    def broken_print(_message: str) -> None:
        raise BrokenPipeError

    assert configure_apis.interactive_menu(
        env_path,
        input_fn=lambda _prompt: "0",
        print_fn=broken_print,
    ) == 0
    monkeypatch.setattr(
        configure_apis,
        "_print_status_table",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(BrokenPipeError()),
    )
    assert configure_apis.main(
        ["--status", "--env-file", str(env_path)]
    ) == 0

    legacy = tmp_path / "legacy.env"
    legacy.write_text("PIXABAY_API_KEY=secret\n", encoding="utf-8")
    original_parse = configure_apis._parse_env_file

    def unreadable_legacy(path: Path) -> dict[str, str]:
        if Path(path) == legacy:
            raise OSError("permission denied")
        return original_parse(path)

    monkeypatch.setattr(configure_apis, "_parse_env_file", unreadable_legacy)
    payload = configure_apis.import_legacy_env(
        legacy, env_path=tmp_path / "target.env"
    )
    assert payload == {
        "ok": False,
        "error_code": "legacy_env_read_failed",
        "imported": [],
        "legacy_path": str(legacy),
    }


def test_setup_local_blocks_all_global_dirs_and_empty_target(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_cut import setup_local as cut_setup_local
    from vf_decup import setup_local as decup_setup_local

    from vf_core import setup_local

    home = tmp_path / "home"
    xdg = tmp_path / "xdg"
    appdata = tmp_path / "appdata"
    localappdata = tmp_path / "localappdata"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(xdg))
    monkeypatch.setenv("APPDATA", str(appdata))
    monkeypatch.setenv("LOCALAPPDATA", str(localappdata))
    global_dirs = setup_local.default_global_config_dirs()
    expected = {
        (home / ".config" / "opencode").resolve(),
        (xdg / "opencode").resolve(),
        (appdata / "opencode").resolve(),
        (localappdata / "opencode").resolve(),
    }
    assert expected <= set(global_dirs)

    for target in expected:
        with pytest.raises(setup_local.SetupError, match="global_config_forbidden"):
            setup_local.run(target, create=True)

    with pytest.raises(setup_local.SetupError, match="invalid_target_dir"):
        setup_local.run("   ", create=True)
    with pytest.raises(setup_local.SetupError, match="invalid_target_dir"):
        setup_local.register_mcp_package(
            "   ",
            create=True,
            server_name="vf-test",
            version="1.0.0",
            mcp_command_fn=lambda: ["vf-test-mcp"],
            guide_source_fn=lambda: tmp_path / "guide.md",
        )

    assert issubclass(cut_setup_local.SetupError, setup_local.SetupError)
    assert issubclass(cut_setup_local.SetupError, RuntimeError)
    assert issubclass(decup_setup_local.SetupError, setup_local.SetupError)
    assert issubclass(decup_setup_local.SetupError, RuntimeError)
    with pytest.raises(cut_setup_local.SetupError, match="invalid_target_dir"):
        cut_setup_local.run("   ", create=True, self_check=False)
    with pytest.raises(decup_setup_local.SetupError, match="invalid_target_dir"):
        decup_setup_local.run("   ", create=True, self_check=False)


def test_build_mcp_uv_command_rejects_empty_entry_point() -> None:
    from vf_core import setup_local

    with pytest.raises(setup_local.SetupError, match="invalid_entry_point"):
        setup_local.build_mcp_uv_command(None, "   ")
    with pytest.raises(setup_local.SetupError, match="invalid_entry_point"):
        setup_local.build_mcp_uv_command(None, "")


def test_setup_local_wraps_atomic_write_errors(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_core import setup_local

    target = tmp_path / "project"
    target.mkdir()
    guide = tmp_path / "AGENTS.md"
    guide.write_text("# guide\n", encoding="utf-8")

    def failing_write(*_args: object, **_kwargs: object) -> Any:
        raise OSError("disk full")

    monkeypatch.setattr(setup_local, "write_text_atomic", failing_write)
    with pytest.raises(setup_local.SetupError):
        setup_local.register_mcp_package(
            target,
            create=True,
            server_name="vf-test",
            version="1.0.0",
            mcp_command_fn=lambda: ["vf-test-mcp"],
            guide_source_fn=lambda: guide,
        )
