@echo off
setlocal enabledelayedexpansion
chcp 65001 >nul
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8:replace"
cd /d "%~dp0"
if not defined HF_HUB_DISABLE_SYMLINKS_WARNING set "HF_HUB_DISABLE_SYMLINKS_WARNING=1"
if not defined UV_LINK_MODE set "UV_LINK_MODE=copy"
for %%I in ("%~dp0.") do set "ROOT=%%~fI"

set "NO_PAUSE=0"
if /I "%VF_NO_PAUSE%"=="1" set "NO_PAUSE=1"
if not "%CI%"=="" set "NO_PAUSE=1"
set "FORCE=0"
set "FORCE_FLAG="
set "SKIP_TEST=0"
set "WITH_SHOWCASE=0"
set "LITE_FLAG="
set "SETUP_EXTRA="

setlocal DisableDelayedExpansion
:parse_args
if "%~1"=="" goto :args_done
set "ARG=%~1"
if /I "%ARG%"=="--no-pause" (
  set "NO_PAUSE=1"
  shift
  goto :parse_args
)
if /I "%ARG%"=="--force" (
  set "FORCE=1"
  shift
  goto :parse_args
)
if /I "%ARG%"=="--skip-test" (
  set "SKIP_TEST=1"
  shift
  goto :parse_args
)
if /I "%ARG%"=="--with-showcase" (
  set "WITH_SHOWCASE=1"
  shift
  goto :parse_args
)
if /I "%ARG%"=="--lite" (
  set "LITE_FLAG=--lite"
  shift
  goto :parse_args
)
set "SETUP_EXTRA=%SETUP_EXTRA% "%~1""
shift
goto :parse_args

:args_done
setlocal EnableDelayedExpansion
if "%FORCE%"=="1" set "FORCE_FLAG=--force"
echo ============================================
echo  VideoFlow 1.0.17 - instalador otimizado
echo ============================================
echo [1/7] Verificando uv, ffmpeg, ffprobe e melt...
where uv >nul 2>nul
if not errorlevel 1 goto :uv_ready
echo [..] uv nao encontrado; tentando instalar via install.ps1...
powershell -NoProfile -ExecutionPolicy ByPass -Command "irm https://astral.sh/uv/install.ps1 | iex"
if errorlevel 1 goto :fail_uv
set "PATH=%USERPROFILE%\.local\bin;%PATH%"
where uv >nul 2>nul
if errorlevel 1 goto :fail_uv
:uv_ready

where ffmpeg >nul 2>nul
if errorlevel 1 goto :ffmpeg_install
where ffprobe >nul 2>nul
if errorlevel 1 goto :ffmpeg_install
goto :ffmpeg_ready

:ffmpeg_install
echo [..] FFmpeg/ffprobe ausentes; tentando instalar via winget...
where winget >nul 2>nul
if errorlevel 1 goto :fail_ffmpeg
winget install Gyan.FFmpeg -e --accept-source-agreements --accept-package-agreements --silent
if errorlevel 1 goto :fail_ffmpeg
set "PATH=%LOCALAPPDATA%\Microsoft\WinGet\Links;%PATH%"
where ffmpeg >nul 2>nul
if errorlevel 1 goto :fail_ffmpeg
where ffprobe >nul 2>nul
if errorlevel 1 goto :fail_ffmpeg

:ffmpeg_ready
echo [OK] uv, ffmpeg e ffprobe encontrados.
where melt >nul 2>nul
if not errorlevel 1 goto :melt_ready
if exist "%PROGRAMFILES%\kdenlive\bin\melt.exe" (
  set "PATH=%PROGRAMFILES%\kdenlive\bin;%PATH%"
) else (
  echo [AVISO] melt/Kdenlive nao encontrado no PATH; o render opt-in via melt dependera dele.
)
:melt_ready

echo [2/7] Encerrando MCPs antigos e liberando porta 64011...
taskkill /F /IM vf-cut-mcp.exe >nul 2>nul
taskkill /F /IM vf-decup-mcp.exe >nul 2>nul
taskkill /F /IM vf-vault-mcp.exe >nul 2>nul
taskkill /F /IM vf-planner-mcp.exe >nul 2>nul
taskkill /F /IM vf-mograph-mcp.exe >nul 2>nul
taskkill /F /IM vf-broll-mcp.exe >nul 2>nul
taskkill /F /IM vf-audio-mcp.exe >nul 2>nul
taskkill /F /IM vf-captions-mcp.exe >nul 2>nul
taskkill /F /IM vf-shorts-mcp.exe >nul 2>nul
taskkill /F /IM vf-studio-mcp.exe >nul 2>nul
uv run --no-project python "%ROOT%\scripts\free_port.py" --port 64011 --host 127.0.0.1 --wait 10
if errorlevel 1 goto :fail_port

echo [3/7] Sincronizando dependencias com stamp idempotente...
uv run --no-project python "%ROOT%\tools\vf_studio_setup.py" sync %LITE_FLAG% %FORCE_FLAG%
if errorlevel 1 goto :fail_sync

echo [4/7] Verificando Chromium do Playwright no cache local...
uv run --no-project python "%ROOT%\tools\vf_studio_setup.py" ensure-chromium %FORCE_FLAG%
if errorlevel 1 goto :fail_chromium

echo [5/7] Importando chaves de API legadas (nao destrutivo)...
uv run --project "%ROOT%\packages\vf-core" python "%ROOT%\tools\configure_apis.py" --import-legacy-auto
if errorlevel 1 echo [AVISO] Importacao automatica de chaves legadas nao concluida; use videoflow.bat apis.

echo [6/7] Preparando TesteRapido...
uv run --no-project python "%ROOT%\tools\vf_studio_setup.py" quick-test %LITE_FLAG% !SETUP_EXTRA!
if errorlevel 1 goto :fail_quick_test
echo [OK] TesteRapido preparado.

if "%SKIP_TEST%"=="1" goto :skip_self_test
echo [7/7] Self-test: vf-studio doctor...
uv run --project "%ROOT%\packages\vf-orchestrator" vf-studio doctor
if errorlevel 1 goto :fail_doctor
echo [PASS] vf-studio doctor.
echo [7/7] Self-test: scripts/run_tests.py smoke...
uv run python "%ROOT%\scripts\run_tests.py" smoke
if errorlevel 1 goto :fail_smoke
echo [PASS] scripts/run_tests.py smoke.
if not "%WITH_SHOWCASE%"=="1" goto :self_test_pass
echo [self-test] Mini-showcase sintetico (--synthetic-only)...
uv run --project "%ROOT%\packages\vf-orchestrator" python "%ROOT%\tools\run_full_showcase.py" --synthetic-only
if errorlevel 1 goto :fail_showcase
echo [PASS] mini-showcase sintetico.

:self_test_pass
echo [PASS] Instalacao e self-test concluidos.
echo Abra o OpenCode em TesteRapido\ e digite /teste-completo.
echo Chaves de API (opcional): videoflow.bat apis
set "RC=0"
goto :finish

:skip_self_test
echo [OK] Self-test ignorado por --skip-test.
echo [PASS] Instalacao concluida.
echo Abra o OpenCode em TesteRapido\ e digite /teste-completo.
set "RC=0"
goto :finish

:fail_uv
echo [FAIL] uv ausente e a instalacao automatica falhou. Instale em https://docs.astral.sh/uv/ e reabra o terminal. 1>&2
set "RC=1"
goto :finish

:fail_ffmpeg
echo [FAIL] FFmpeg/ffprobe ausentes e a instalacao via winget falhou. Instale com: winget install Gyan.FFmpeg 1>&2
set "RC=1"
goto :finish

:fail_port
set "RC=%errorlevel%"
if "%RC%"=="0" set "RC=1"
echo [FAIL] Nao foi possivel liberar a porta 64011 ^(exit !RC!^). Feche o Vault/MCPs antigos e tente novamente. 1>&2
goto :finish

:fail_sync
set "RC=%errorlevel%"
if "%RC%"=="0" set "RC=1"
echo [FAIL] Sincronizacao de dependencias falhou ^(exit !RC!^). Verifique uv.lock, rede e pyproject.toml; tente novamente com --force. 1>&2
goto :finish

:fail_chromium
set "RC=%errorlevel%"
if "%RC%"=="0" set "RC=1"
echo [FAIL] Instalacao/verificacao do Playwright Chromium falhou ^(exit !RC!^). Verifique rede/cache e rode novamente com --force. 1>&2
goto :finish

:fail_quick_test
set "RC=%errorlevel%"
if "%RC%"=="0" set "RC=1"
echo [FAIL] Preparacao do TesteRapido falhou ^(exit !RC!^). Verifique mcp_registry.json e permissoes. 1>&2
goto :finish

:fail_doctor
set "RC=%errorlevel%"
if "%RC%"=="0" set "RC=1"
echo [FAIL] vf-studio doctor retornou falha critica ^(exit !RC!^). Veja warnings/fix_hints no JSON acima. 1>&2
goto :finish

:fail_smoke
set "RC=%errorlevel%"
if "%RC%"=="0" set "RC=1"
echo [FAIL] scripts/run_tests.py smoke falhou ^(exit !RC!^). Corrija os testes indicados e rode novamente. 1>&2
goto :finish

:fail_showcase
set "RC=%errorlevel%"
if "%RC%"=="0" set "RC=1"
echo [FAIL] Mini-showcase sintetico falhou ^(exit !RC!^). Rode tools/run_full_showcase.py --synthetic-only para o detalhe. 1>&2
goto :finish

:finish
if not defined RC set "RC=1"
if not "%RC%"=="0" call :maybe_wait
endlocal & exit /b %RC%

:maybe_wait
if "%NO_PAUSE%"=="1" goto :eof
if /I "%VF_NO_PAUSE%"=="1" goto :eof
if not "%CI%"=="" goto :eof
powershell -NoProfile -Command "if ([Console]::IsInputRedirected -or [Console]::IsOutputRedirected -or -not [Environment]::UserInteractive) { exit 0 } else { exit 1 }" 2>nul
if not errorlevel 1 goto :eof
pause
goto :eof
