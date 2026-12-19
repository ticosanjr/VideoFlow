"""Testes estáticos do launcher único Windows (Fase 6 v0.4)."""

from __future__ import annotations

import tomllib
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
BAT_NAME = "broll-factory.bat"
OLD_BATS = ["instalar.bat", "abrir.bat", "atualizar.bat", "abrir-mcp.bat"]


def _read(name: str = BAT_NAME) -> tuple[bytes, str]:
    raw = (REPO_ROOT / name).read_bytes()
    return raw, raw.decode("ascii").replace("\r\n", "\n")


def _segment(text: str, start_marker: str, end_marker: str) -> str:
    start = text.index(start_marker)
    end = text.index(end_marker, start)
    return text[start:end]


def test_single_root_bat_exists_and_old_ones_removed() -> None:
    root_bats = sorted(path.name for path in REPO_ROOT.glob("*.bat"))
    assert root_bats == [BAT_NAME]
    for old in OLD_BATS:
        assert not (REPO_ROOT / old).exists()


def test_bat_header_ascii_and_crlf() -> None:
    raw, text = _read()
    assert b"\r\n" in raw
    assert b"\n" not in raw.replace(b"\r\n", b"")
    lines = text.splitlines()
    assert lines[0] == "@echo off"
    assert lines[1] == "setlocal enabledelayedexpansion"
    assert lines[2] == 'cd /d "%~dp0"'


def test_bat_dispatch_modes_present() -> None:
    _raw, text = _read()
    for mode in [
        "mcp",
        "install",
        "install-lite",
        "open",
        "update",
        "doctor",
        "mcp-config",
        "stats",
        "stop",
    ]:
        assert f'if /I "%~1"=="{mode}" goto :mode_' in text
    assert 'if /I "%~1"=="stop-server" goto :mode_stop' in text
    assert "goto :usage_error" in text


def test_bat_menu_items_present() -> None:
    _raw, text = _read()
    for item in [
        "[1] Instalar Completo (com IA SigLIP / GPU NVIDIA CUDA)",
        "[2] Instalar Leve (sem PyTorch / IA)",
        "[3] Abrir Interface Web (UI)",
        "[4] Atualizar (yt-dlp + dependencias + pacote)",
        "[5] Diagnostico do Ambiente (doctor)",
        "[6] Gerar Configuracao MCP (JSON)",
        "[7] Estatisticas da Biblioteca (stats)",
        "[8] Parar servidor e liberar a porta",
        "[0] Sair",
    ]:
        assert item in text
    assert 'if "%CHOICE%"=="8" goto :mode_stop' in text


def test_mode_mcp_is_silent() -> None:
    _raw, text = _read()
    segment = _segment(text, "\n:mode_mcp\n", "\n:mode_install_full\n")
    assert "pause" not in segment.lower()
    for line in segment.splitlines():
        if line.strip().lower().startswith("echo"):
            assert "1>&2" in line
    assert "shift" in segment
    assert "%*" not in segment
    assert "MCP_ARGS" in segment
    assert 'broll-factory.exe" mcp!MCP_ARGS!' in segment
    assert "exit /b %errorlevel%" in segment
    assert "[mcp install install-lite open update doctor mcp-config stats stop]" in text


def test_install_lite_segment_skips_gpu_and_torch() -> None:
    _raw, text = _read()
    segment = _segment(text, "\n:mode_install_lite\n", "\n:install_common\n")
    assert 'set "NO_AI=1"' in segment
    assert "nvidia-smi" not in segment.lower()
    assert "torch" not in segment.lower()


def test_install_common_contents() -> None:
    _raw, text = _read()
    segment = _segment(text, "\n:install_common\n", "\n:mode_open\n")
    assert "py -3.11" in segment
    assert "sys.version_info >= (3,11)" in segment
    assert "nvidia-smi" in segment
    assert "TORCH_CUDA_INDEX_URL" in segment
    assert "https://download.pytorch.org/whl/cu124" in segment
    assert 'set "INSTALL_TARGET=.[ai]"' in segment
    assert 'set "INSTALL_TARGET=.[ai,dev]"' in segment
    assert 'set "INSTALL_TARGET=.[dev]"' in segment
    assert '"%UV_BIN%" pip install --python "%VENV_PY%" -e "%INSTALL_TARGET%"' in segment
    assert '"%VENV_PY%" -m pip install -e "%INSTALL_TARGET%"' in segment
    assert "playwright install chromium" in segment
    assert "Gyan.FFmpeg" in segment
    assert "seed-sfx" in segment
    assert "seed-music" in segment
    assert "seed-sfx --no-embed" in segment
    assert "seed-music --no-embed" in segment
    assert "doctor" in segment
    # errorlevel checado em toda etapa crítica (venv/torch/pacote/chromium/seeds).
    assert segment.count("if errorlevel 1 goto :fail") >= 6
    assert 'set "TORCH_CUDA_INDEX_URL=%%a"' in segment


def test_update_mode_without_no_deps() -> None:
    _raw, text = _read()
    assert "--no-deps" not in text
    segment = _segment(text, "\n:mode_update\n", "\n:mode_doctor\n")
    assert "yt-dlp" in segment
    assert 'set "UPDATE_TARGET=.[ai]"' in segment
    assert '"%UV_BIN%" pip install --python "%VENV_PY%" -e "%UPDATE_TARGET%"' in segment
    assert '"%VENV_PY%" -m pip install -e "%UPDATE_TARGET%"' in segment
    assert "doctor" in segment


def test_open_mode_waits_on_health() -> None:
    _raw, text = _read()
    segment = _segment(text, "\n:mode_open\n", "\n:mode_update\n")
    assert "/api/health" in segment
    assert segment.count("/api/health") >= 2
    assert "webbrowser.open" in segment
    assert "serve --host" in segment
    assert "urllib.request" in segment
    assert 'set "BROWSER_HOST=%API_HOST%"' in segment
    assert 'set "BROWSER_HOST=127.0.0.1"' in segment
    assert 'set "URL=http://%BROWSER_HOST%:%API_PORT%"' in segment
    assert 'call :stop_server_on_port "%API_PORT%"' in segment
    assert segment.index('call :stop_server_on_port "%API_PORT%"') < segment.index(
        'urlopen(sys.argv[1],timeout=1)'
    )
    # Diagnóstico/guarda de versão: nunca abrir pacote ou servidor antigo.
    assert "INSTALLED_VERSION" in segment
    assert "LAUNCHER_VERSION" in segment
    assert "nao corresponde ao pacote instalado" in segment
    assert "socket.socket()" in segment
    assert "data.get('version','')" in segment
    assert "servidor de versao diferente" in segment
    assert segment.index("nao corresponde ao pacote instalado") < segment.index(
        'call :stop_server_on_port "%API_PORT%"'
    )
    assert segment.index("socket.socket()") < segment.index(
        "data.get('version','')"
    )


def test_stats_mode_present() -> None:
    _raw, text = _read()
    assert 'if /I "%~1"=="stats" goto :mode_stats' in text
    segment = _segment(text, "\n:mode_stats\n", "\n:missing_exe\n")
    assert "stats" in segment
    assert "broll-factory.exe" in segment


def test_cli_mode_pause_and_exit_preserved() -> None:
    _raw, text = _read()
    assert 'if not "%~1"=="" set "CLI_MODE=1"' in text
    menu_segment = _segment(text, "\n:menu\n", "\n:usage_error\n")
    assert 'set "CLI_MODE="' in menu_segment
    segments = {
        "install_common": _segment(text, "\n:install_common\n", "\n:mode_open\n"),
        "open": _segment(text, "\n:mode_open\n", "\n:mode_update\n"),
        "update": _segment(text, "\n:mode_update\n", "\n:mode_doctor\n"),
        "doctor": _segment(text, "\n:mode_doctor\n", "\n:mode_mcp_config\n"),
        "mcp_config": _segment(text, "\n:mode_mcp_config\n", "\n:mode_stats\n"),
        "stats": _segment(text, "\n:mode_stats\n", "\n:mode_stop\n"),
        "stop": _segment(text, "\n:mode_stop\n", "\n:missing_exe\n"),
        "missing_exe": _segment(text, "\n:missing_exe\n", "\n:no_python\n"),
    }
    for name, segment in segments.items():
        assert "pause" in segment, name
        assert "if defined CLI_MODE exit /b %RC%" in segment, name


def test_stop_mode_stops_port_owner_and_waits_port_release() -> None:
    _raw, text = _read()
    stop_segment = _segment(text, "\n:mode_stop\n", "\n:missing_exe\n")
    assert 'call :stop_server_on_port "%API_PORT%"' in stop_segment
    assert 'set "RC=%errorlevel%"' in stop_segment
    assert 'set "API_PORT=64011"' in stop_segment
    assert 'set "BROWSER_HOST=%API_HOST%"' in stop_segment

    helper = _segment(
        text, "\n:stop_server_on_port\n", "\n:detect_uv\n"
    )
    assert 'set "STOP_PORT=%~1"' in helper
    assert "scripts\\free_port.py" in helper
    assert '--port %STOP_PORT% --host "%STOP_HOST%" --wait 10' in helper
    assert "Get-NetTCPConnection" in helper
    assert "-State Listen" in helper
    assert "netstat -ano -p tcp" in helper
    assert "taskkill /PID %%p /T /F" in helper
    assert "timeout /t 1 /nobreak" in helper
    assert "STOP_WAIT" in helper
    assert "Porta %STOP_PORT% liberada." in helper
    assert "exit /b 0" in helper
    assert "exit /b 1" in helper

    open_segment = _segment(text, "\n:mode_open\n", "\n:mode_update\n")
    assert 'call :stop_server_on_port "%API_PORT%"' in open_segment
    assert "nao foi possivel liberar a porta" in open_segment


def test_launcher_version_matches_project_and_free_port_script() -> None:
    _raw, text = _read()
    pyproject = tomllib.loads(
        (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    )
    version = str(pyproject["project"]["version"])
    assert f'set "LAUNCHER_VERSION={version}"' in text
    assert "==== broll-factory v%LAUNCHER_VERSION% ====" in text
    assert "echo Pasta: %CD%" in text
    assert (REPO_ROOT / "scripts" / "free_port.py").exists()


def test_for_f_command_uses_unquoted_relative_venv_python() -> None:
    """CMD quebra `for /f ... in (`\"path\" -c ...`)` ao remover aspas externas."""
    _raw, text = _read()
    venv_lines = [
        line for line in text.splitlines()
        if "for /f" in line and "%VENV_PY%" in line
    ]
    assert len(venv_lines) >= 5
    for line in venv_lines:
        assert 'in (`"%VENV_PY%"' not in line
        assert "in (`%VENV_PY% -c" in line
    assert text.count("in (`%VENV_PY% -c") == len(venv_lines)


def test_detect_uv_subroutine_and_perf_env() -> None:
    _raw, text = _read()
    assert 'set "UV_HTTP_TIMEOUT=120"' in text
    assert 'set "PIP_DISABLE_PIP_VERSION_CHECK=1"' in text
    assert 'set "PIP_NO_INPUT=1"' in text
    assert text.index('set "UV_HTTP_TIMEOUT=120"') < text.index(":mode_install_full")
    segment = text[text.index("\n:detect_uv\n") :]
    markers = [
        'where uv >nul 2>&1 && set "UV_BIN=uv"',
        r'if exist "%USERPROFILE%\.local\bin\uv.exe"',
        r'if exist "%USERPROFILE%\.cargo\bin\uv.exe"',
        r'if exist ".venv\Scripts\uv.exe"',
    ]
    positions = [segment.index(marker) for marker in markers]
    assert positions == sorted(positions)
    assert "exit /b 0" in segment


def test_install_uv_fallback_skips_and_dev_flag() -> None:
    _raw, text = _read()
    full_segment = _segment(text, "\n:mode_install_full\n", "\n:mode_install_lite\n")
    assert 'set "INSTALL_DEV="' in full_segment
    assert 'if /I "%~2"=="--dev" set "INSTALL_DEV=1"' in full_segment

    segment = _segment(text, "\n:install_common\n", "\n:mode_open\n")
    assert segment.count("call :detect_uv") >= 2
    assert '"%UV_BIN%" venv .venv --python "%PY_EXE%"' in segment
    assert '"%PY_EXE%" -m venv .venv' in segment
    assert "-m pip install --disable-pip-version-check --no-input -q uv" in segment
    assert "install --upgrade pip" not in text
    # Skip idempotente de PyTorch CUDA funcional.
    assert "torch.cuda.is_available()" in segment
    assert "PyTorch CUDA ja instalado." in segment
    assert "--reinstall-package torch" in segment
    assert "--force-reinstall torch" in segment
    # Skip idempotente de Chromium.
    assert "_find_chromium_executable" in segment
    assert "Chromium ja instalado." in segment
    # Seeds tarefas preguiçosos: contagem no SQLite + --no-embed + erro separado.
    assert "get_stats()" in segment
    assert "LSS 8" in segment
    assert "LSS 4" in segment
    assert "Modelo IA SigLIP sera baixado" in segment


@pytest.mark.parametrize(
    "mode_label", [":mode_doctor", ":mode_mcp_config", ":mode_stats", ":menu"]
)
def test_mode_labels_present(mode_label: str) -> None:
    _raw, text = _read()
    assert mode_label in text
