@echo off
setlocal enabledelayedexpansion
chcp 65001 >nul
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8:replace"
powershell -NoProfile -Command "$OutputEncoding = [Console]::InputEncoding = [Console]::OutputEncoding = [System.Text.Encoding]::UTF8" >nul 2>nul
cd /d "%~dp0"
if not defined HF_HUB_DISABLE_SYMLINKS_WARNING set "HF_HUB_DISABLE_SYMLINKS_WARNING=1"
if not defined UV_LINK_MODE set "UV_LINK_MODE=copy"
set "UV_HTTP_TIMEOUT=120"
set "PIP_DISABLE_PIP_VERSION_CHECK=1"
set "PIP_NO_INPUT=1"
set "VAULT_PORT=64011"
for %%I in ("%~dp0.") do set "ROOT=%%~fI"
set "NO_PAUSE=0"
if /I "%VF_NO_PAUSE%"=="1" set "NO_PAUSE=1"
if not "%CI%"=="" set "NO_PAUSE=1"

:parse_leading_flags
if "%~1"=="" goto :menu
if /I "%~1"=="--no-pause" (
  set "NO_PAUSE=1"
  shift
  goto :parse_leading_flags
)
set "CLI_MODE=1"
set "CMD=%~1"
shift

if /I "%CMD%"=="install" goto :mode_install
if /I "%CMD%"=="install-lite" goto :mode_install_lite
if /I "%CMD%"=="prepare" goto :mode_prepare
if /I "%CMD%"=="run" goto :mode_run
if /I "%CMD%"=="vault-ui" goto :mode_vault_ui
if /I "%CMD%"=="vault-stop" goto :mode_vault_stop
if /I "%CMD%"=="vault-import" goto :mode_vault_import
if /I "%CMD%"=="test-quick" goto :mode_test_quick
if /I "%CMD%"=="test-showcase" goto :mode_test_showcase
if /I "%CMD%"=="showcase" goto :mode_test_showcase
if /I "%CMD%"=="test" goto :mode_test
if /I "%CMD%"=="doctor" goto :mode_doctor
if /I "%CMD%"=="resultados" goto :mode_resultados
if /I "%CMD%"=="apis" goto :mode_apis
if /I "%CMD%"=="configure-apis" goto :mode_apis
if /I "%CMD%"=="repomix" goto :mode_repomix
if /I "%CMD%"=="release" goto :mode_release
if /I "%CMD%"=="clean" goto :mode_clean
goto :usage_error

:menu
set "INTERACTIVE=1"
set "CMD="
echo ==== VideoFlow 1.0.11 - videoflow.bat ====
echo Pasta: %ROOT%
echo [1] Instalar completo (extras + Playwright Chromium + TesteRapido)
echo [2] Instalar leve (--lite, sem extras CUDA/SigLIP pesados)
echo [3] Preparar pasta de edicao para OpenCode
echo [4] Abrir interface Web do Vault (vault-ui)
echo [5] Parar servidor do Vault e liberar porta 64011
echo [6] Teste rapido (preparar/atualizar TesteRapido)
echo [7] Teste showcase completo (todos os motores e efeitos)
echo [8] Diagnostico do ambiente (health/doctor)
echo [9] Configurar chaves de API (.env)
echo [10] Gerar repomix
echo [11] Gerar release Windows (ZIP + SHA256)
echo [12] Auditoria detalhada de resultados (/resultados)
echo [0] Sair
set "CHOICE="
set /p "CHOICE=Escolha: "
if "%CHOICE%"=="1" goto :mode_install
if "%CHOICE%"=="2" goto :mode_install_lite
if "%CHOICE%"=="3" goto :mode_prepare
if "%CHOICE%"=="4" goto :mode_vault_ui
if "%CHOICE%"=="5" goto :mode_vault_stop
if "%CHOICE%"=="6" goto :mode_test_quick
if "%CHOICE%"=="7" goto :mode_test_showcase
if "%CHOICE%"=="8" goto :mode_doctor
if "%CHOICE%"=="9" goto :mode_apis
if "%CHOICE%"=="10" goto :mode_repomix
if "%CHOICE%"=="11" goto :mode_release
if "%CHOICE%"=="12" goto :mode_resultados
if "%CHOICE%"=="0" exit /b 0
echo Opcao invalida.
goto :menu

:usage_error
echo Uso: videoflow.bat [install ^| install-lite ^| prepare ^<pasta^> ^| run ^<video^> [args] ^| vault-ui ^| vault-stop ^| vault-import ^| test-quick ^| test-showcase ^| showcase ^| test ^| doctor ^| resultados ^<pasta^> ^| apis ^| repomix ^| release ^| clean] 1>&2
exit /b 2

:mode_install
set "LITE_FLAG="
set "INSTALL_EXTRA="
goto :install_collect

:mode_install_lite
set "LITE_FLAG=--lite"
set "INSTALL_EXTRA="
goto :install_collect

:install_collect
if "%~1"=="" goto :install_common
if /I "%~1"=="--no-pause" (
  set "NO_PAUSE=1"
  shift
  goto :install_collect
)
set "INSTALL_EXTRA=!INSTALL_EXTRA! %1"
shift
goto :install_collect

:install_common
echo ============================================
echo  VideoFlow 1.0.11 - instalacao unificada
echo ============================================
where uv >nul 2>nul
if errorlevel 1 goto :install_install_uv
echo [1/7] uv encontrado.
goto :install_after_uv

:install_install_uv
echo [1/7] uv nao encontrado. Instalando...
powershell -NoProfile -ExecutionPolicy ByPass -Command "irm https://astral.sh/uv/install.ps1 | iex"
if errorlevel 1 goto :install_uv_fail
set "PATH=%USERPROFILE%\.local\bin;%PATH%"
where uv >nul 2>nul
if errorlevel 1 goto :install_uv_fail

:install_after_uv
echo [2/7] Encerrando MCPs antigos...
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
echo [3/7] Liberando porta 64011 via scripts\free_port.py...
uv run --no-project python "%ROOT%\scripts\free_port.py" --port 64011 --host 127.0.0.1 --wait 10
if errorlevel 1 goto :install_port_fail

echo [4/7] Importando chaves de API legadas (se existirem)...
uv run --project "%ROOT%\packages\vf-core" python "%ROOT%\tools\configure_apis.py" --import-legacy
if errorlevel 1 echo [AVISO] Importacao legada nao concluida; use videoflow.bat apis.
where ffmpeg >nul 2>nul
if errorlevel 1 goto :install_ffmpeg
where ffprobe >nul 2>nul
if errorlevel 1 goto :install_ffmpeg
echo [5/7] FFmpeg e ffprobe encontrados.
goto :install_ffmpeg_ready

:install_ffmpeg
echo [5/7] FFmpeg/ffprobe nao encontrados. Tentando instalar com winget...
where winget >nul 2>nul
if errorlevel 1 goto :install_no_winget
winget install Gyan.FFmpeg -e --accept-source-agreements --accept-package-agreements --silent
if errorlevel 1 goto :install_winget_fail
set "PATH=%LOCALAPPDATA%\Microsoft\WinGet\Links;%PATH%"
where ffmpeg >nul 2>nul
if errorlevel 1 goto :install_ffmpeg_fail
where ffprobe >nul 2>nul
if errorlevel 1 goto :install_ffmpeg_fail

:install_ffmpeg_ready
where melt >nul 2>nul
if errorlevel 1 (
  if exist "%PROGRAMFILES%\kdenlive\bin\melt.exe" (
    set "PATH=%PROGRAMFILES%\kdenlive\bin;%PATH%"
  ) else (
    echo [AVISO] melt/Kdenlive nao encontrado no PATH; o render opt-in via melt dependera dele.
  )
)
echo [6/7] Sincronizando pacotes, extras, MCPs e TesteRapido...
uv run --no-project python "%ROOT%\tools\vf_studio_setup.py" install %LITE_FLAG% !INSTALL_EXTRA!
if errorlevel 1 goto :install_setup_fail
echo [7/7] Smoke health check dos pacotes...
uv run --no-project python "%ROOT%\tools\vf_studio_setup.py" health
if errorlevel 1 goto :install_health_fail
echo [PASS] Health check concluido.
echo.
echo Instalacao concluida. TesteRapido criado/preparado na raiz.
echo Abra o OpenCode em TesteRapido\ e digite /teste-completo.
echo Chaves de API (opcional): videoflow.bat apis
echo.
set "RC=0"
goto :finish

:install_health_fail
echo [FAIL] Health check reportou falhas. Veja o JSON acima. 1>&2
set "RC=1"
goto :finish

:install_uv_fail
echo ERRO: falha ao instalar o uv. Feche e abra o instalador novamente. 1>&2
set "RC=1"
goto :finish

:install_port_fail
echo ERRO: nao foi possivel liberar a porta 64011. 1>&2
set "RC=1"
goto :finish

:install_no_winget
echo ERRO: winget indisponivel. Instale manualmente com: winget install Gyan.FFmpeg 1>&2
set "RC=1"
goto :finish

:install_winget_fail
echo ERRO: winget nao conseguiu instalar o FFmpeg. 1>&2
set "RC=1"
goto :finish

:install_ffmpeg_fail
echo ERRO: FFmpeg/ffprobe nao encontrados apos a instalacao. 1>&2
set "RC=1"
goto :finish

:install_setup_fail
echo ERRO: a instalacao unificada falhou. 1>&2
set "RC=1"
goto :finish

:mode_prepare
set "TARGET_DIR="
:prepare_parse_head
if "%~1"=="" goto :prepare_prompt_target
if /I "%~1"=="--no-pause" (
  set "NO_PAUSE=1"
  shift
  goto :prepare_parse_head
)
set "TARGET_DIR=%~1"
shift
goto :prepare_check_target
:prepare_prompt_target
set /p "TARGET_DIR=Digite o caminho completo da pasta de edicao: "
:prepare_check_target
if not defined TARGET_DIR goto :prepare_empty
set "PREP_ARGS="
:prepare_collect
if "%~1"=="" goto :prepare_run
if /I "%~1"=="--no-pause" (
  set "NO_PAUSE=1"
  shift
  goto :prepare_collect
)
set "PREP_ARGS=!PREP_ARGS! %1"
shift
goto :prepare_collect

:prepare_run
for %%I in ("!TARGET_DIR!") do set "TARGET_DIR=%%~fI"
set "TARGET_DIR=%TARGET_DIR:"=%"
:strip_slash
if "!TARGET_DIR:~-1!"=="\" if not "!TARGET_DIR:~-2!"==":\" (
  set "TARGET_DIR=!TARGET_DIR:~0,-1!"
  goto :strip_slash
)
echo Sincronizando pacotes e preparando "%TARGET_DIR%" (perfil all ou --profile)...
uv run --no-project python "%ROOT%\tools\vf_studio_setup.py" prepare "!TARGET_DIR!" --create !PREP_ARGS!
if errorlevel 1 goto :prepare_fail
echo Pasta preparada. Abra o OpenCode em "%TARGET_DIR%" e reinicie a sessao.
set "RC=0"
goto :finish

:prepare_empty
echo ERRO: caminho da pasta de edicao vazio. 1>&2
set "RC=1"
goto :finish

:prepare_fail
echo ERRO: o registro local dos MCPs falhou. 1>&2
set "RC=1"
goto :finish

:mode_vault_ui
echo [vault] Liberando porta 64011...
uv run --no-project python "%ROOT%\scripts\free_port.py" --port 64011 --host 127.0.0.1 --wait 10
if errorlevel 1 goto :vault_port_fail
echo [vault] Subindo vf-vault serve em http://127.0.0.1:64011 ...
start "" /min powershell -NoProfile -Command "Start-Sleep -Seconds 2; Start-Process 'http://127.0.0.1:64011'"
uv run --project "%ROOT%\packages\vf-vault" vf-vault serve --host 127.0.0.1 --port 64011
set "RC=%errorlevel%"
goto :finish

:mode_vault_stop
uv run --no-project python "%ROOT%\scripts\free_port.py" --port 64011 --host 127.0.0.1 --wait 10
set "RC=%errorlevel%"
goto :finish

:vault_port_fail
echo ERRO: nao foi possivel liberar a porta 64011 para o Vault. 1>&2
set "RC=1"
goto :finish

:mode_vault_import
set "VAULT_IMPORT_ARGS="
:vault_import_collect
if "%~1"=="" goto :vault_import_run
if /I "%~1"=="--no-pause" (
  set "NO_PAUSE=1"
  shift
  goto :vault_import_collect
)
set "VAULT_IMPORT_ARGS=!VAULT_IMPORT_ARGS! %1"
shift
goto :vault_import_collect

:vault_import_run
uv run --project "%ROOT%\packages\vf-vault" vf-vault import-dir !VAULT_IMPORT_ARGS!
set "RC=%errorlevel%"
goto :finish

:mode_test_quick
uv run --no-project python "%ROOT%\tools\vf_studio_setup.py" quick-test
if errorlevel 1 goto :quick_fail
uv run --project "%ROOT%\packages\vf-orchestrator" vf-studio health --offline
set "RC=%errorlevel%"
echo TesteRapido pronto em "%ROOT%\TesteRapido".
goto :finish

:quick_fail
echo ERRO: falha ao preparar TesteRapido. 1>&2
set "RC=1"
goto :finish

:mode_test_showcase
rem Flags oficiais do showcase: --synthetic --synthetic-only --auto-approve-clean --decup-cache-dir <dir> --keep-out --cut-job-state <path> --decup-job-state <path>
set "SHOWCASE_ARGS="
:showcase_collect
if "%~1"=="" goto :showcase_run
if /I "%~1"=="--no-pause" (
  set "NO_PAUSE=1"
  shift
  goto :showcase_collect
)
set "SHOWCASE_ARGS=!SHOWCASE_ARGS! %1"
shift
goto :showcase_collect

:showcase_run
uv run --project "%ROOT%\packages\vf-orchestrator" python "%ROOT%\tools\run_full_showcase.py" --dir "%ROOT%\TesteRapido" !SHOWCASE_ARGS!
set "RC=%errorlevel%"
if "%RC%"=="0" (
  echo Showcase concluido em "%ROOT%\TesteRapido\showcase_out":
  echo   "%ROOT%\TesteRapido\showcase_out\vf_cut\*_vf_cut_final.kdenlive"
  echo   "%ROOT%\TesteRapido\showcase_out\vf_decup\*_vf_decup_final.kdenlive"
  echo   "%ROOT%\TesteRapido\showcase_out\kdenlive\*.kdenlive"
  echo   "%ROOT%\TesteRapido\showcase_out\decup_comparison.html"
  echo   "%ROOT%\TesteRapido\showcase_out\dashboard.html"
  echo   Flags: --synthetic --synthetic-only --auto-approve-clean --decup-cache-dir --keep-out --cut-job-state --decup-job-state
)
goto :finish

:mode_test
set "TEST_ARGS="
:test_collect
if "%~1"=="" goto :test_run
if /I "%~1"=="--no-pause" (
  set "NO_PAUSE=1"
  shift
  goto :test_collect
)
set "TEST_ARGS=!TEST_ARGS! %1"
shift
goto :test_collect

:test_run
if defined TEST_ARGS (
  uv run python "%ROOT%\scripts\run_tests.py" !TEST_ARGS!
) else (
  uv run python "%ROOT%\scripts\run_tests.py" smoke
)
set "RC=%errorlevel%"
goto :finish

:mode_doctor
set "DOCTOR_ARGS="
:doctor_collect
if "%~1"=="" goto :doctor_run
if /I "%~1"=="--no-pause" (
  set "NO_PAUSE=1"
  shift
  goto :doctor_collect
)
set "DOCTOR_ARGS=!DOCTOR_ARGS! %1"
shift
goto :doctor_collect

:doctor_run
uv run --project "%ROOT%\packages\vf-orchestrator" vf-studio doctor !DOCTOR_ARGS!
set "RC=%errorlevel%"
goto :finish

:mode_resultados
set "RESULTADOS_ARGS="
:resultados_collect
if "%~1"=="" goto :resultados_run
if /I "%~1"=="--no-pause" (
  set "NO_PAUSE=1"
  shift
  goto :resultados_collect
)
set "RESULTADOS_ARGS=!RESULTADOS_ARGS! %1"
shift
goto :resultados_collect

:resultados_run
uv run --project "%ROOT%\packages\vf-core" python "%ROOT%\tools\audit_results.py" !RESULTADOS_ARGS!
set "RC=%errorlevel%"
goto :finish

:mode_run
set "RUN_ARGS="
:run_collect
if "%~1"=="" goto :run_exec
if /I "%~1"=="--no-pause" (
  set "NO_PAUSE=1"
  shift
  goto :run_collect
)
set "RUN_ARGS=!RUN_ARGS! %1"
shift
goto :run_collect

:run_exec
uv run --project "%ROOT%\packages\vf-orchestrator" vf-studio run !RUN_ARGS!
set "RC=%errorlevel%"
goto :finish

:mode_apis
set "API_ARGS="
:apis_collect
if "%~1"=="" goto :apis_run
if /I "%~1"=="--no-pause" (
  set "NO_PAUSE=1"
  shift
  goto :apis_collect
)
set "API_ARGS=!API_ARGS! %1"
shift
goto :apis_collect

:apis_run
uv run --project "%ROOT%\packages\vf-core" python "%ROOT%\tools\configure_apis.py" !API_ARGS!
set "RC=%errorlevel%"
goto :finish

:mode_repomix
set "REPOMIX_ARGS="
:repomix_collect
if "%~1"=="" goto :repomix_run
if /I "%~1"=="--no-pause" (
  set "NO_PAUSE=1"
  shift
  goto :repomix_collect
)
set "REPOMIX_ARGS=!REPOMIX_ARGS! %1"
shift
goto :repomix_collect

:repomix_run
uv run --project "%ROOT%\packages\vf-core" python "%ROOT%\scripts\pack_repomix.py" !REPOMIX_ARGS!
set "RC=%errorlevel%"
goto :finish

:mode_release
set "RELEASE_ARGS="
:release_collect
if "%~1"=="" goto :release_run
if /I "%~1"=="--no-pause" (
  set "NO_PAUSE=1"
  shift
  goto :release_collect
)
set "RELEASE_ARGS=!RELEASE_ARGS! %1"
shift
goto :release_collect

:release_run
uv run --project "%ROOT%\packages\vf-core" python "%ROOT%\scripts\build_release.py" !RELEASE_ARGS!
set "RC=%errorlevel%"
goto :finish

:mode_clean
set "CLEAN_ARGS="
:clean_collect
if "%~1"=="" goto :clean_run
if /I "%~1"=="--no-pause" (
  set "NO_PAUSE=1"
  shift
  goto :clean_collect
)
set "CLEAN_ARGS=!CLEAN_ARGS! %1"
shift
goto :clean_collect

:clean_run
uv run python "%ROOT%\tools\clean_workspace.py" !CLEAN_ARGS!
set "RC=%errorlevel%"
goto :finish

:finish
if not defined RC set "RC=0"
if defined INTERACTIVE (
  echo.
  if not "%RC%"=="0" call :maybe_wait
  goto :menu
)
endlocal & exit /b %RC%

:maybe_wait
if "%NO_PAUSE%"=="1" goto :eof
if /I "%VF_NO_PAUSE%"=="1" goto :eof
if not "%CI%"=="" goto :eof
powershell -NoProfile -Command "if ([Console]::IsInputRedirected -or [Console]::IsOutputRedirected -or -not [Environment]::UserInteractive) { exit 0 } else { exit 1 }" 2>nul
if not errorlevel 1 goto :eof
pause
goto :eof
