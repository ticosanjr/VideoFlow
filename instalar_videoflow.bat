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
set "SKIP_TEST=0"
set "WITH_SHOWCASE=0"
set "LITE_FLAG="
set "SETUP_EXTRA="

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
set "SETUP_EXTRA=!SETUP_EXTRA! %1"
shift
goto :parse_args

:args_done
echo ============================================
echo  VideoFlow 1.0.12 - instalador otimizado
echo ============================================
echo [1/7] Verificando uv, ffmpeg e ffprobe...
where uv >nul 2>nul
if errorlevel 1 goto :fail_uv
where ffmpeg >nul 2>nul
if errorlevel 1 goto :fail_ffmpeg
where ffprobe >nul 2>nul
if errorlevel 1 goto :fail_ffprobe
echo [OK] uv, ffmpeg e ffprobe encontrados.

echo [2/7] Sincronizando dependencias com stamp idempotente...
rem Stamp: hash SHA-256 de pyproject.toml + packages\*\pyproject.toml.
rem .venv\.vf_install_stamp valido pula a sincronizacao; --force ignora o stamp.
set "STAMP_OK=1"
if "%FORCE%"=="1" set "STAMP_OK=0"
if not exist ".venv\Scripts\python.exe" set "STAMP_OK=0"
if not exist ".venv\.vf_install_stamp" set "STAMP_OK=0"
if "%STAMP_OK%"=="0" goto :sync_do
".venv\Scripts\python.exe" -c "import hashlib,pathlib; r=pathlib.Path('.'); fs=[r/'pyproject.toml',*sorted((r/'packages').glob('*/pyproject.toml'))]; h=hashlib.sha256(); [h.update(p.read_bytes()) for p in fs if p.is_file()]; s=r/'.venv'/'.vf_install_stamp'; raise SystemExit(0 if s.is_file() and s.read_text(encoding='utf-8').strip()==h.hexdigest() else 1)" >nul 2>nul
if errorlevel 1 set "STAMP_OK=0"
if "%STAMP_OK%"=="1" goto :sync_skip

:sync_do
set "SYNC_FLAGS=--all-packages --all-groups"
if not "%LITE_FLAG%"=="--lite" set "SYNC_FLAGS=--all-packages --all-extras --all-groups"
echo [..] Sincronizacao unica de dependencias no workspace raiz...
uv sync %SYNC_FLAGS%
if errorlevel 1 goto :fail_sync
".venv\Scripts\python.exe" -c "import hashlib,os,pathlib,uuid; r=pathlib.Path('.'); fs=[r/'pyproject.toml',*sorted((r/'packages').glob('*/pyproject.toml'))]; h=hashlib.sha256(); [h.update(p.read_bytes()) for p in fs if p.is_file()]; d=r/'.venv'; d.mkdir(parents=True,exist_ok=True); s=d/'.vf_install_stamp'; t=d/f'.vf_install_stamp.{uuid.uuid4().hex}.tmp'; t.write_text(h.hexdigest()+'\n',encoding='utf-8'); os.replace(t,s)" >nul 2>nul
if errorlevel 1 goto :fail_stamp
echo [OK] Dependencias sincronizadas e .venv\.vf_install_stamp atualizado.
goto :sync_done

:sync_skip
echo [OK] .venv\.vf_install_stamp valido; sincronizacao ignorada.

:sync_done
echo [3/7] Verificando Playwright Chromium no cache local...
set "CHROMIUM_FOUND=0"
if defined PLAYWRIGHT_BROWSERS_PATH (
  for /d %%D in ("%PLAYWRIGHT_BROWSERS_PATH%\chromium-*") do (
    if exist "%%~fD\chrome-win\chrome.exe" set "CHROMIUM_FOUND=1"
    if exist "%%~fD\chrome-win64\chrome.exe" set "CHROMIUM_FOUND=1"
    if exist "%%~fD\chrome-win32\chrome.exe" set "CHROMIUM_FOUND=1"
  )
)
for /d %%D in ("%LOCALAPPDATA%\ms-playwright\chromium-*") do (
  if exist "%%~fD\chrome-win\chrome.exe" set "CHROMIUM_FOUND=1"
  if exist "%%~fD\chrome-win64\chrome.exe" set "CHROMIUM_FOUND=1"
  if exist "%%~fD\chrome-win32\chrome.exe" set "CHROMIUM_FOUND=1"
)
for /d %%D in ("%USERPROFILE%\AppData\Local\ms-playwright\chromium-*") do (
  if exist "%%~fD\chrome-win\chrome.exe" set "CHROMIUM_FOUND=1"
  if exist "%%~fD\chrome-win64\chrome.exe" set "CHROMIUM_FOUND=1"
  if exist "%%~fD\chrome-win32\chrome.exe" set "CHROMIUM_FOUND=1"
)
if "%CHROMIUM_FOUND%"=="1" goto :chromium_done
echo [..] Chromium ausente; executando playwright install chromium...
".venv\Scripts\python.exe" -m playwright install chromium
if errorlevel 1 goto :fail_chromium
goto :chromium_done

:chromium_done
echo [OK] Playwright Chromium disponivel.

echo [4/7] Importando chaves de API legadas (nao destrutivo)...
rem Importacao nao destrutiva: configure_apis.py --import-legacy-auto
uv run --project "%ROOT%\packages\vf-core" python "%ROOT%\tools\configure_apis.py" --import-legacy-auto
if errorlevel 1 echo [AVISO] Importacao automatica de chaves legadas nao concluida; use videoflow.bat apis.

echo [5/7] Preparando TesteRapido...
uv run --no-project python "%ROOT%\tools\vf_studio_setup.py" quick-test !LITE_FLAG! !SETUP_EXTRA!
if errorlevel 1 goto :fail_quick_test
echo [OK] TesteRapido preparado.

if "%SKIP_TEST%"=="1" goto :skip_self_test
rem Self-test integrado: vf-studio doctor + uv run python scripts/run_tests.py smoke
echo [6/7] Self-test: vf-studio doctor...
uv run --project "%ROOT%\packages\vf-orchestrator" vf-studio doctor
if errorlevel 1 goto :fail_doctor
echo [PASS] vf-studio doctor.
echo [7/7] Self-test: scripts/run_tests.py smoke...
uv run python "%ROOT%\scripts\run_tests.py" smoke
if errorlevel 1 goto :fail_smoke
echo [PASS] scripts/run_tests.py smoke.
if not "%WITH_SHOWCASE%"=="1" goto :self_test_pass
rem Com --with-showcase: tools/run_full_showcase.py --synthetic-only (video sintetico de 6 s em <tmp>)
echo [self-test] Mini-showcase sintetico ^(--synthetic-only^)...
uv run --project "%ROOT%\packages\vf-orchestrator" python "%ROOT%\tools\run_full_showcase.py" --synthetic-only
if errorlevel 1 goto :fail_showcase
echo [PASS] mini-showcase sintetico.

:self_test_pass
echo [PASS] Instalacao e self-test concluidos.
set "RC=0"
goto :finish

:skip_self_test
echo [OK] Self-test ignorado por --skip-test.
echo [PASS] Instalacao concluida.
set "RC=0"
goto :finish

:fail_uv
echo [FAIL] uv nao encontrado no PATH. Instale uv em https://docs.astral.sh/uv/ e reabra o terminal. 1>&2
set "RC=1"
goto :finish

:fail_ffmpeg
echo [FAIL] ffmpeg nao encontrado no PATH. Instale com: winget install Gyan.FFmpeg 1>&2
set "RC=1"
goto :finish

:fail_ffprobe
echo [FAIL] ffprobe nao encontrado no PATH. Instale com: winget install Gyan.FFmpeg 1>&2
set "RC=1"
goto :finish

:fail_sync
set "RC=%errorlevel%"
if "%RC%"=="0" set "RC=1"
echo [FAIL] Sincronizacao de dependencias falhou ^(exit !RC!^). Verifique uv.lock, rede e pyproject.toml; tente novamente com --force. 1>&2
goto :finish

:fail_stamp
set "RC=%errorlevel%"
if "%RC%"=="0" set "RC=1"
echo [FAIL] Nao foi possivel gravar .venv\.vf_install_stamp ^(exit !RC!^). Verifique permissoes da pasta .venv. 1>&2
goto :finish

:fail_chromium
set "RC=%errorlevel%"
if "%RC%"=="0" set "RC=1"
echo [FAIL] playwright install chromium falhou ^(exit !RC!^). Verifique rede/cache e rode novamente com --force. 1>&2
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
