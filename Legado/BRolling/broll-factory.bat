@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0"
set "UV_HTTP_TIMEOUT=120"
set "PIP_DISABLE_PIP_VERSION_CHECK=1"
set "PIP_NO_INPUT=1"
set "LAUNCHER_VERSION=0.14.0"
if not "%~1"=="" set "CLI_MODE=1"
if /I "%~1"=="mcp" goto :mode_mcp
if /I "%~1"=="install" goto :mode_install_full
if /I "%~1"=="install-lite" goto :mode_install_lite
if /I "%~1"=="open" goto :mode_open
if /I "%~1"=="update" goto :mode_update
if /I "%~1"=="doctor" goto :mode_doctor
if /I "%~1"=="mcp-config" goto :mode_mcp_config
if /I "%~1"=="stats" goto :mode_stats
if /I "%~1"=="stop" goto :mode_stop
if /I "%~1"=="stop-server" goto :mode_stop
if not "%~1"=="" goto :usage_error
:menu
set "CLI_MODE="
echo ==== broll-factory v%LAUNCHER_VERSION% ====
echo Pasta: %CD%
echo [1] Instalar Completo (com IA SigLIP / GPU NVIDIA CUDA)
echo [2] Instalar Leve (sem PyTorch / IA)
echo [3] Abrir Interface Web (UI)
echo [4] Atualizar (yt-dlp + dependencias + pacote)
echo [5] Diagnostico do Ambiente (doctor)
echo [6] Gerar Configuracao MCP (JSON)
echo [7] Estatisticas da Biblioteca (stats)
echo [8] Parar servidor e liberar a porta
echo [0] Sair
set "CHOICE="
set /p "CHOICE=Escolha: "
if "%CHOICE%"=="1" goto :mode_install_full
if "%CHOICE%"=="2" goto :mode_install_lite
if "%CHOICE%"=="3" goto :mode_open
if "%CHOICE%"=="4" goto :mode_update
if "%CHOICE%"=="5" goto :mode_doctor
if "%CHOICE%"=="6" goto :mode_mcp_config
if "%CHOICE%"=="7" goto :mode_stats
if "%CHOICE%"=="8" goto :mode_stop
if "%CHOICE%"=="0" exit /b 0
echo Opcao invalida.
goto :menu
:usage_error
echo Uso: broll-factory.bat [mcp install install-lite open update doctor mcp-config stats stop] 1>&2
exit /b 2
:mode_mcp
if not exist ".venv\Scripts\broll-factory.exe" (
  echo broll-factory nao instalado. Execute broll-factory.bat install 1>&2
  exit /b 1
)
set "MCP_ARGS="
shift
:collect_mcp_args
if "%~1"=="" goto :run_mcp
set "MCP_ARGS=!MCP_ARGS! "%~1""
shift
goto :collect_mcp_args
:run_mcp
".venv\Scripts\broll-factory.exe" mcp!MCP_ARGS!
exit /b %errorlevel%
:mode_install_full
set "NO_AI="
set "INSTALL_DEV="
if /I "%~2"=="--dev" set "INSTALL_DEV=1"
goto :install_common
:mode_install_lite
set "NO_AI=1"
set "INSTALL_DEV="
if /I "%~2"=="--dev" set "INSTALL_DEV=1"
goto :install_common
:install_common
set "VENV_PY=.venv\Scripts\python.exe"
set "VENV_EXE=.venv\Scripts\broll-factory.exe"
set "TORCH_CUDA_INDEX_URL=https://download.pytorch.org/whl/cu124"
set "PY_CMD="
py -3.11 --version >nul 2>&1 && set "PY_CMD=py -3.11"
if not defined PY_CMD py -3 --version >nul 2>&1 && set "PY_CMD=py -3"
if not defined PY_CMD python --version >nul 2>&1 && set "PY_CMD=python"
if not defined PY_CMD goto :no_python
%PY_CMD% -c "import sys; sys.exit(0 if sys.version_info >= (3,11) else 1)"
if errorlevel 1 goto :no_python
echo Python OK detectado via %PY_CMD%.
for /f "delims=" %%a in ('%PY_CMD% -c "import sys; print(sys.executable)"') do set "PY_EXE=%%a"
call :detect_uv
if not exist ".venv\Scripts\python.exe" (
  if defined UV_BIN (
    "%UV_BIN%" venv .venv --python "%PY_EXE%"
    if errorlevel 1 goto :fail
  ) else (
    "%PY_EXE%" -m venv .venv
    if errorlevel 1 goto :fail
    "%VENV_PY%" -m pip install --disable-pip-version-check --no-input -q uv >nul 2>&1
    call :detect_uv
  )
)
if not defined UV_BIN if exist ".venv\Scripts\pip.exe" (
  "%VENV_PY%" -m pip install --disable-pip-version-check --no-input -q uv >nul 2>&1
  call :detect_uv
)
set "INSTALL_TARGET=."
if not defined NO_AI set "INSTALL_TARGET=.[ai]"
if defined INSTALL_DEV if defined NO_AI set "INSTALL_TARGET=.[dev]"
if defined INSTALL_DEV if not defined NO_AI set "INSTALL_TARGET=.[ai,dev]"
if exist ".env" for /f "usebackq tokens=1 delims=|" %%a in (`%VENV_PY% -c "import pathlib; txt=pathlib.Path('.env').read_text(encoding='utf-8',errors='ignore'); d={}; [d.__setitem__(k.strip(), v.split('#')[0].strip().strip(chr(34)).strip(chr(39)).strip()) for k, v in (l.split('=', 1) for l in txt.splitlines() if '=' in l and not l.strip().startswith('#'))]; print(d.get('TORCH_CUDA_INDEX_URL', ''))"`) do set "TORCH_CUDA_INDEX_URL=%%a"
if not defined TORCH_CUDA_INDEX_URL set "TORCH_CUDA_INDEX_URL=https://download.pytorch.org/whl/cu124"
if not defined NO_AI (
  set "HAS_GPU="
  where nvidia-smi >nul 2>&1 && nvidia-smi >nul 2>&1 && set "HAS_GPU=1"
  if defined HAS_GPU (
    "%VENV_PY%" -c "import torch, sys; sys.exit(0 if torch.cuda.is_available() else 1)" >nul 2>&1
    if not errorlevel 1 (
      echo PyTorch CUDA ja instalado.
    ) else (
      echo GPU NVIDIA detectada. Instalando PyTorch CUDA...
      if defined UV_BIN (
        "%UV_BIN%" pip install --python "%VENV_PY%" --reinstall-package torch torch --index-url "%TORCH_CUDA_INDEX_URL%"
      ) else (
        "%VENV_PY%" -m pip install --upgrade --force-reinstall torch --index-url "%TORCH_CUDA_INDEX_URL%"
      )
      if errorlevel 1 goto :fail
    )
  ) else (
    echo Sem GPU NVIDIA detectada. Seguindo sem CUDA.
  )
)
if defined UV_BIN (
  "%UV_BIN%" pip install --python "%VENV_PY%" -e "%INSTALL_TARGET%"
) else (
  "%VENV_PY%" -m pip install -e "%INSTALL_TARGET%"
)
if errorlevel 1 goto :fail
"%VENV_PY%" -c "import sys; from broll_factory.doctor import _find_chromium_executable; sys.exit(0 if _find_chromium_executable() else 1)" >nul 2>&1
if not errorlevel 1 (
  echo Chromium ja instalado.
) else (
  "%VENV_PY%" -m playwright install chromium
  if errorlevel 1 goto :fail
)
where ffmpeg >nul 2>&1
if errorlevel 1 (
  echo AVISO: ffmpeg nao encontrado no PATH.
  echo Para instalar com winget: winget install -e --id Gyan.FFmpeg
)
if not exist ".env" copy ".env.example" ".env" >nul
"%VENV_EXE%" init
if errorlevel 1 goto :fail
set "SFX_COUNT=0"
set "MUSIC_COUNT=0"
for /f "usebackq tokens=1,2 delims=|" %%a in (`%VENV_PY% -c "from broll_factory.config import Settings; from broll_factory.db import AssetRepository; st=AssetRepository(Settings()).get_stats(); print(str(st.by_media_type.get('sfx', 0)) + '|' + str(st.by_media_type.get('music', 0)))"`) do (
  set "SFX_COUNT=%%a"
  set "MUSIC_COUNT=%%b"
)
if %SFX_COUNT% LSS 8 (
  "%VENV_EXE%" seed-sfx --no-embed
  if errorlevel 1 goto :fail
)
if %MUSIC_COUNT% LSS 4 (
  "%VENV_EXE%" seed-music --no-embed
  if errorlevel 1 goto :fail
)
if not defined NO_AI echo Modelo IA SigLIP sera baixado automaticamente na primeira busca semantica (ou execute: broll-factory reindex).
"%VENV_EXE%" doctor
echo.
echo Instalacao concluida.
set "RC=0"
pause
if defined CLI_MODE exit /b %RC%
goto :menu
:mode_open
set "VENV_EXE=.venv\Scripts\broll-factory.exe"
set "VENV_PY=.venv\Scripts\python.exe"
if not exist "%VENV_EXE%" goto :missing_exe
set "INSTALLED_VERSION="
for /f "usebackq delims=" %%v in (`%VENV_PY% -c "import broll_factory; print(getattr(broll_factory, '__version__', 'desconhecida'))" 2^>nul`) do set "INSTALLED_VERSION=%%v"
if not defined INSTALLED_VERSION set "INSTALLED_VERSION=desconhecida"
if not "%INSTALLED_VERSION%"=="%LAUNCHER_VERSION%" (
  echo ERRO: launcher v%LAUNCHER_VERSION% nao corresponde ao pacote instalado v%INSTALLED_VERSION%.
  echo Use a pasta extraida do release v%LAUNCHER_VERSION% e execute install ou update.
  pause
  if defined CLI_MODE exit /b 1
  goto :menu
)
echo Launcher v%LAUNCHER_VERSION% - pacote instalado v%INSTALLED_VERSION% - %CD%
set "API_HOST=127.0.0.1"
set "API_PORT=64011"
if exist ".env" for /f "usebackq tokens=1,2 delims=|" %%a in (`%VENV_PY% -c "import pathlib; txt=pathlib.Path('.env').read_text(encoding='utf-8',errors='ignore') if pathlib.Path('.env').exists() else ''; d={}; [d.__setitem__(k.strip(), v.split('#')[0].strip().strip(chr(34)).strip(chr(39)).strip()) for k, v in (l.split('=', 1) for l in txt.splitlines() if '=' in l and not l.strip().startswith('#'))]; print(d.get('API_HOST', '127.0.0.1') + '|' + d.get('API_PORT', '64011'))"`) do (
  set "API_HOST=%%a"
  set "API_PORT=%%b"
)
set "BROWSER_HOST=%API_HOST%"
if /I "%BROWSER_HOST%"=="0.0.0.0" set "BROWSER_HOST=127.0.0.1"
if "%BROWSER_HOST%"=="::" set "BROWSER_HOST=127.0.0.1"
set "URL=http://%BROWSER_HOST%:%API_PORT%"
call :stop_server_on_port "%API_PORT%"
if errorlevel 1 (
  echo ERRO: nao foi possivel liberar a porta %API_PORT% para iniciar a versao atual.
  pause
  if defined CLI_MODE exit /b 1
  goto :menu
)
"%VENV_PY%" -c "import socket,sys; s=socket.socket(); s.settimeout(0.5); rc=s.connect_ex((sys.argv[1], int(sys.argv[2]))); s.close(); sys.exit(1 if rc==0 else 0)" "%BROWSER_HOST%" "%API_PORT%" >nul 2>&1
if errorlevel 1 (
  echo ERRO: ainda existe um servidor ocupando a porta %API_PORT% apos a parada.
  echo Execute broll-factory.bat stop como administrador e tente novamente.
  pause
  if defined CLI_MODE exit /b 1
  goto :menu
)
"%VENV_PY%" -c "import json,urllib.request,sys; data=json.load(urllib.request.urlopen(sys.argv[1],timeout=1)); sys.exit(0 if str(data.get('version',''))==sys.argv[2] else 2)" "%URL%/api/health" "%LAUNCHER_VERSION%" >nul 2>&1
if not errorlevel 1 (
  echo broll-factory v%LAUNCHER_VERSION% ja esta rodando em %URL%
  start "" "%URL%"
  if defined CLI_MODE exit /b 0
  goto :menu
)
if errorlevel 2 (
  echo ERRO: existe um servidor de versao diferente respondendo em %URL%.
  echo Encerre-o com broll-factory.bat stop ou como administrador.
  pause
  if defined CLI_MODE exit /b 1
  goto :menu
)
start "" /min "%VENV_PY%" -c "import sys,time,urllib.request,webbrowser; exec('for _ in range(20):\n try:\n  urllib.request.urlopen(sys.argv[1] + \"/api/health\",timeout=1)\n  webbrowser.open(sys.argv[1])\n  break\n except Exception:\n  time.sleep(1)\n')" "%URL%"
echo Subindo broll-factory em %URL% ... (Ctrl+C encerra)
"%VENV_EXE%" serve --host %API_HOST% --port %API_PORT%
set "RC=%errorlevel%"
pause
if defined CLI_MODE exit /b %RC%
goto :menu
:mode_update
set "VENV_PY=.venv\Scripts\python.exe"
set "VENV_EXE=.venv\Scripts\broll-factory.exe"
if not exist "%VENV_PY%" goto :missing_exe
call :detect_uv
set "UPDATE_TARGET=."
"%VENV_PY%" -c "import torch" >nul 2>&1
if not errorlevel 1 set "UPDATE_TARGET=.[ai]"
if defined UV_BIN (
  "%UV_BIN%" pip install --python "%VENV_PY%" --upgrade yt-dlp
  if errorlevel 1 goto :fail
  "%UV_BIN%" pip install --python "%VENV_PY%" -e "%UPDATE_TARGET%"
) else (
  "%VENV_PY%" -m pip install --upgrade yt-dlp
  if errorlevel 1 goto :fail
  "%VENV_PY%" -m pip install -e "%UPDATE_TARGET%"
)
if errorlevel 1 goto :fail
"%VENV_EXE%" doctor
echo.
echo Atualizacao concluida.
set "RC=0"
pause
if defined CLI_MODE exit /b %RC%
goto :menu
:mode_doctor
set "VENV_EXE=.venv\Scripts\broll-factory.exe"
if not exist "%VENV_EXE%" goto :missing_exe
"%VENV_EXE%" doctor
set "RC=%errorlevel%"
pause
if defined CLI_MODE exit /b %RC%
goto :menu
:mode_mcp_config
set "VENV_EXE=.venv\Scripts\broll-factory.exe"
if not exist "%VENV_EXE%" goto :missing_exe
"%VENV_EXE%" mcp-config
set "RC=%errorlevel%"
pause
if defined CLI_MODE exit /b %RC%
goto :menu
:mode_stats
set "VENV_EXE=.venv\Scripts\broll-factory.exe"
if not exist "%VENV_EXE%" goto :missing_exe
"%VENV_EXE%" stats
set "RC=%errorlevel%"
pause
if defined CLI_MODE exit /b %RC%
goto :menu
:mode_stop
set "VENV_PY=.venv\Scripts\python.exe"
set "API_HOST=127.0.0.1"
set "API_PORT=64011"
if exist ".env" if exist "%VENV_PY%" for /f "usebackq tokens=1,2 delims=|" %%a in (`%VENV_PY% -c "import pathlib; txt=pathlib.Path('.env').read_text(encoding='utf-8',errors='ignore') if pathlib.Path('.env').exists() else ''; d={}; [d.__setitem__(k.strip(), v.split('#')[0].strip().strip(chr(34)).strip(chr(39)).strip()) for k, v in (l.split('=', 1) for l in txt.splitlines() if '=' in l and not l.strip().startswith('#'))]; print(d.get('API_HOST', '127.0.0.1') + '|' + d.get('API_PORT', '64011'))"`) do (
  set "API_HOST=%%a"
  set "API_PORT=%%b"
)
set "BROWSER_HOST=%API_HOST%"
if /I "%BROWSER_HOST%"=="0.0.0.0" set "BROWSER_HOST=127.0.0.1"
if "%BROWSER_HOST%"=="::" set "BROWSER_HOST=127.0.0.1"
call :stop_server_on_port "%API_PORT%"
set "RC=%errorlevel%"
pause
if defined CLI_MODE exit /b %RC%
goto :menu
:missing_exe
echo ERRO: broll-factory nao instalado. Escolha Instalar no menu.
set "RC=1"
pause
if defined CLI_MODE exit /b %RC%
goto :menu
:no_python
echo ERRO: Python 3.11 ou superior nao encontrado.
echo Instale a partir de https://www.python.org/downloads/ e tente novamente.
pause
exit /b 1
:fail
echo ERRO: uma etapa falhou. Veja as mensagens acima.
pause
exit /b 1
:stop_server_on_port
set "STOP_PORT=%~1"
if not defined STOP_PORT set "STOP_PORT=64011"
set "STOP_HOST=%BROWSER_HOST%"
if not defined STOP_HOST set "STOP_HOST=127.0.0.1"
set "STOP_SCRIPT=scripts\free_port.py"
if exist "%VENV_PY%" if exist "%STOP_SCRIPT%" goto :stop_via_python
goto :stop_via_shell
:stop_via_python
"%VENV_PY%" "%STOP_SCRIPT%" --port %STOP_PORT% --host "%STOP_HOST%" --wait 10
if errorlevel 1 exit /b 1
exit /b 0
:stop_via_shell
set "STOP_PIDS="
for /f "usebackq delims=" %%p in (`powershell -NoProfile -ExecutionPolicy Bypass -Command "(Get-NetTCPConnection -LocalPort %STOP_PORT% -State Listen -ErrorAction SilentlyContinue).OwningProcess" 2^>nul`) do (
  if not "%%p"=="0" set "STOP_PIDS=!STOP_PIDS! %%p"
)
if not defined STOP_PIDS (
  for /f "tokens=5" %%p in ('netstat -ano -p tcp ^| findstr /R /C:":%STOP_PORT% .*LISTENING"') do (
    if not "%%p"=="0" set "STOP_PIDS=!STOP_PIDS! %%p"
  )
)
if not defined STOP_PIDS (
  echo Nenhum servidor ouvindo na porta %STOP_PORT%.
  exit /b 0
)
for %%p in (%STOP_PIDS%) do (
  echo Encerrando servidor PID %%p na porta %STOP_PORT%...
  taskkill /PID %%p /T /F >nul 2>&1
  if errorlevel 1 echo Aviso: taskkill retornou erro para o PID %%p.
)
set "STOP_WAIT=0"
:stop_wait_port
set /a STOP_WAIT+=1
powershell -NoProfile -ExecutionPolicy Bypass -Command "if (Get-NetTCPConnection -LocalPort %STOP_PORT% -State Listen -ErrorAction SilentlyContinue) { exit 0 } else { exit 1 }" >nul 2>&1
if not errorlevel 1 (
  if !STOP_WAIT! LSS 10 (
    timeout /t 1 /nobreak >nul
    goto :stop_wait_port
  )
  echo ERRO: porta %STOP_PORT% continua em uso apos encerrar os processos.
  exit /b 1
)
echo Porta %STOP_PORT% liberada.
exit /b 0
:detect_uv
set "UV_BIN="
where uv >nul 2>&1 && set "UV_BIN=uv"
if not defined UV_BIN if exist "%USERPROFILE%\.local\bin\uv.exe" set "UV_BIN=%USERPROFILE%\.local\bin\uv.exe"
if not defined UV_BIN if exist "%USERPROFILE%\.cargo\bin\uv.exe" set "UV_BIN=%USERPROFILE%\.cargo\bin\uv.exe"
if not defined UV_BIN if exist ".venv\Scripts\uv.exe" set "UV_BIN=.venv\Scripts\uv.exe"
exit /b 0
