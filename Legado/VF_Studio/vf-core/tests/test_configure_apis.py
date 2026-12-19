from __future__ import annotations

import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = ROOT.parent
_SPEC = importlib.util.spec_from_file_location(
    "vf_configure_apis", REPO_ROOT / "tools" / "configure_apis.py"
)
assert _SPEC is not None and _SPEC.loader is not None
configure_apis = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(configure_apis)


def _seed_env(path: Path) -> Path:
    path.write_text(
        "# meu .env\n"
        "PIXABAY_API_KEY=abcd1234efgh5678\n"
        "\n"
        "# outra secao\n"
        "PEXELS_API_KEY=\n",
        encoding="utf-8",
    )
    return path


def test_status_masks_secrets(tmp_path: Path, capsys) -> None:
    env_path = _seed_env(tmp_path / ".env")
    rc = configure_apis.main(
        ["--status", "--env-file", str(env_path)]
    )
    out = capsys.readouterr().out
    assert rc == 0
    for spec in configure_apis.API_SPECS:
        assert spec["id"] in out
        assert spec["env_key"] in out
    assert "abcd...5678" in out
    assert "abcd1234efgh5678" not in out
    assert "[VAZIA]" in out


def test_set_and_unset_preserve_comments(
    tmp_path: Path, capsys
) -> None:
    env_path = _seed_env(tmp_path / ".env")
    assert (
        configure_apis.main(
            [
                "--set",
                "UNSPLASH_ACCESS_KEY='quote-key-123456'",
                "--env-file",
                str(env_path),
            ]
        )
        == 0
    )
    text = env_path.read_text(encoding="utf-8")
    assert "# meu .env" in text
    assert "# outra secao" in text
    assert "UNSPLASH_ACCESS_KEY=quote-key-123456" in text
    assert "quote-key-123456" not in capsys.readouterr().out

    assert (
        configure_apis.main(
            [
                "--unset",
                "PIXABAY_API_KEY",
                "--env-file",
                str(env_path),
            ]
        )
        == 0
    )
    text = env_path.read_text(encoding="utf-8")
    assert "PIXABAY_API_KEY=\n" in text
    assert "abcd1234efgh5678" not in text


def test_set_unknown_key_fails(tmp_path: Path) -> None:
    env_path = tmp_path / ".env"
    rc = configure_apis.main(
        ["--set", "NOPE_KEY=x", "--env-file", str(env_path)]
    )
    assert rc == 1
    assert not env_path.exists()


def _fake(status: int):
    def fetch(url, headers=None, timeout=None):
        return SimpleNamespace(status_code=status)

    return fetch


def test_provider_key_status_mapping() -> None:
    ok = configure_apis.test_provider_key(
        "pixabay", "some-key-123456", http_get_fn=_fake(200)
    )
    assert ok == {
        "ok": True,
        "provider": "pixabay",
        "status_code": 200,
        "message": "ok",
    }
    invalid = configure_apis.test_provider_key(
        "pixabay", "bad-key", http_get_fn=_fake(401)
    )
    assert invalid["ok"] is False
    assert invalid["message"] == "chave_invalida"
    limited = configure_apis.test_provider_key(
        "coverr", "some-key", http_get_fn=_fake(429)
    )
    assert limited["message"] == "rate_limit"

    def boom(url, headers=None, timeout=None):
        raise OSError("network down")

    rede = configure_apis.test_provider_key(
        "pexels", "some-key", http_get_fn=boom
    )
    assert rede == {
        "ok": False,
        "provider": "pexels",
        "status_code": 0,
        "message": "erro_rede",
    }
    with pytest.raises(ValueError, match="unknown_api_provider"):
        configure_apis.test_provider_key(
            "nope", "k", http_get_fn=_fake(200)
        )


def test_test_cli_invalid_key_exit1_no_leak(
    tmp_path: Path, capsys
) -> None:
    env_path = tmp_path / ".env"
    env_path.write_text(
        "PIXABAY_API_KEY=super-secret-value-99\n", encoding="utf-8"
    )
    rc = configure_apis.main(
        ["--test", "pixabay", "--env-file", str(env_path)],
        http_get_fn=lambda url, headers=None, timeout=None: (
            SimpleNamespace(status_code=403)
        ),
    )
    out = capsys.readouterr().out
    assert rc == 1
    assert "chave_invalida" in out
    assert "super-secret-value-99" not in out


def test_interactive_menu_set_normalizes_and_masks(
    tmp_path: Path,
) -> None:
    env_path = tmp_path / ".env"
    answers = iter(
        ["1", "n", '  "abcd123456789"  ', "n", "0"]
    )
    printed: list[str] = []

    def fake_input(_prompt: str = "") -> str:
        return next(answers)

    rc = configure_apis.interactive_menu(
        env_path,
        input_fn=fake_input,
        print_fn=printed.append,
        open_fn=lambda _url: None,
    )
    output = "\n".join(printed)
    assert rc == 0
    text = env_path.read_text(encoding="utf-8")
    assert "PIXABAY_API_KEY=abcd123456789" in text
    assert "abcd123456789" not in output
    assert "abcd...6789" in output


def test_interactive_menu_empty_keeps_and_limpar_clears(
    tmp_path: Path,
) -> None:
    env_path = _seed_env(tmp_path / ".env")
    answers = iter(["1", "n", "", "0"])
    configure_apis.interactive_menu(
        env_path,
        input_fn=lambda _prompt="": next(answers),
        print_fn=lambda _msg: None,
        open_fn=lambda _url: None,
    )
    assert "abcd1234efgh5678" in env_path.read_text(encoding="utf-8")

    answers = iter(["1", "n", "LIMPAR", "0"])
    configure_apis.interactive_menu(
        env_path,
        input_fn=lambda _prompt="": next(answers),
        print_fn=lambda _msg: None,
        open_fn=lambda _url: None,
    )
    assert "PIXABAY_API_KEY=\n" in env_path.read_text(
        encoding="utf-8"
    )


def test_repo_artifacts_exist() -> None:
    bat = (REPO_ROOT / "configurar_apis.bat").read_text(
        encoding="utf-8"
    )
    assert "chcp 65001" in bat
    assert "PYTHONUTF8=1" in bat
    assert "tools\\configure_apis.py" in bat
    assert "--project" in bat

    guide = (REPO_ROOT / "docs" / "APIS_E_CHAVES.md").read_text(
        encoding="utf-8"
    )
    for fragment in (
        "PIXABAY_API_KEY",
        "COVERR_API_KEY",
        "UNSPLASH_ACCESS_KEY",
        "PEXELS_API_KEY",
        "FREESOUND_API_KEY",
        "JAMENDO_CLIENT_ID",
        "https://coverr.co/developers",
        "monetizado",
    ):
        assert fragment in guide

    themes_doc = (REPO_ROOT / "docs" / "THEMES.md").read_text(
        encoding="utf-8"
    )
    assert "BrandTheme" in themes_doc
    for name in ("bernardes_ai", "canal_principal"):
        theme_path = REPO_ROOT / "themes" / f"{name}.json"
        assert theme_path.is_file()
    from vf_core.themes import load_brand_theme

    assert (
        load_brand_theme(
            theme_path=REPO_ROOT / "themes" / "bernardes_ai.json"
        ).name
        == "bernardes_ai"
    )
    assert (
        load_brand_theme(
            theme_path=REPO_ROOT / "themes" / "canal_principal.json"
        ).caption_active_hex
        == "#EC4899"
    )

    gitignore = (REPO_ROOT / ".gitignore").read_text(encoding="utf-8")
    assert "\n.env\n" in gitignore
    assert "!.env.example" in gitignore

    example = (REPO_ROOT / ".env.example").read_text(
        encoding="utf-8"
    )
    for env_key in (
        "PIXABAY_API_KEY",
        "COVERR_API_KEY",
        "UNSPLASH_ACCESS_KEY",
        "PEXELS_API_KEY",
        "FREESOUND_API_KEY",
        "JAMENDO_CLIENT_ID",
    ):
        assert env_key in example


def test_default_http_get_closes_http_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import io
    import urllib.error
    import urllib.request

    calls: list[str] = []
    error = urllib.error.HTTPError(
        "https://api.test/x", 401, "unauthorized", hdrs=None,
        fp=io.BytesIO(b"no"),
    )
    error.close = lambda: calls.append("closed")  # type: ignore[method-assign]

    def raising_urlopen(*_args, **_kwargs):
        raise error

    monkeypatch.setattr(
        configure_apis.urllib.request, "urlopen", raising_urlopen
    )
    response = configure_apis._default_http_get("https://api.test/x")
    assert response.status_code == 401
    assert calls == ["closed"]


def test_main_without_env_file_persists_to_user_env(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    workspace = tmp_path / "ws"
    workspace.mkdir()
    (workspace / ".env").write_text("EXISTING=1\n", encoding="utf-8")
    monkeypatch.chdir(workspace)
    rc = configure_apis.main(
        ["--set", "PIXABAY_API_KEY=abcd1234secret"]
    )
    assert rc == 0
    user_env = home / ".vf-studio" / ".env"
    assert user_env.is_file()
    assert "PIXABAY_API_KEY=abcd1234secret" in user_env.read_text(
        encoding="utf-8"
    )
    assert "PIXABAY_API_KEY=abcd1234secret" in (
        workspace / ".env"
    ).read_text(encoding="utf-8")


def test_configured_values_local_wins_over_user(tmp_path: Path) -> None:
    user_env = tmp_path / "user.env"
    local_env = tmp_path / "local.env"
    user_env.write_text(
        "PIXABAY_API_KEY=user_key\nFREESOUND_API_KEY=fs_user\n",
        encoding="utf-8",
    )
    local_env.write_text(
        "PIXABAY_API_KEY=local_key\n", encoding="utf-8"
    )
    values = configure_apis._configured_values(user_env, local_env)
    # Runtime precedence: workspace .env > persistent user .env.
    assert values["PIXABAY_API_KEY"] == "local_key"
    assert values["FREESOUND_API_KEY"] == "fs_user"


def test_main_unset_clears_user_and_local_mirror_only_if_present(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    workspace = tmp_path / "ws"
    workspace.mkdir()
    (workspace / ".env").write_text(
        "PIXABAY_API_KEY=local_secret\nOUTRA=1\n", encoding="utf-8"
    )
    monkeypatch.chdir(workspace)
    rc = configure_apis.main(["--set", "PIXABAY_API_KEY=abcd1234secret"])
    assert rc == 0
    rc = configure_apis.main(["--unset", "PIXABAY_API_KEY"])
    assert rc == 0
    user_env = home / ".vf-studio" / ".env"
    assert "abcd1234secret" not in user_env.read_text(encoding="utf-8")
    local_text = (workspace / ".env").read_text(encoding="utf-8")
    assert "local_secret" not in local_text
    assert "OUTRA=1" in local_text

    # Unset when the mirror does not contain the key must not
    # create a stray KEY= line locally.
    workspace2 = tmp_path / "ws2"
    workspace2.mkdir()
    (workspace2 / ".env").write_text("OUTRA=2\n", encoding="utf-8")
    monkeypatch.chdir(workspace2)
    rc = configure_apis.main(["--unset", "PIXABAY_API_KEY"])
    assert rc == 0
    assert "PIXABAY_API_KEY" not in (workspace2 / ".env").read_text(
        encoding="utf-8"
    )
