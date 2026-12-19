@echo off
setlocal enabledelayedexpansion
chcp 65001 >nul
set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"

set "MODE=%~1"
if not defined MODE set "MODE=menu"
if /I "%MODE%"=="install" goto :install
if /I "%MODE%"=="instalar" goto :install
if /I "%MODE%"=="prepare" goto :prepare
if /I "%MODE%"=="preparar" goto :prepare
if /I "%MODE%"=="test" goto :test
if /I "%MODE%"=="testar" goto :test
if /I "%MODE%"=="menu" goto :menu

echo Uso: vf_decup.bat [install ^| prepare ^<pasta^> ^| test ^<pasta^> ^| menu]
echo.
echo   install              Instala/atualiza uv, FFmpeg e vf_decup com extra align
echo   prepare ^<pasta^>      Prepara a pasta de edicao para o MCP e /testarVFDecup
echo   test ^<pasta^>         Roda o teste local e valida a pasta preparada
echo   menu                 Abre o menu interativo (padrao)
exit /b 2

:menu
echo ==================================================
echo  vf_decup v0.5.0 - Word-Atomic / MCP / teste completo
echo ==================================================
echo  1) Instalar ou atualizar o vf_decup (uv + FFmpeg + align)
echo  2) Preparar pasta de edicao para o MCP (/testarVFDecup)
echo  3) Teste completo local (pytest + health + pasta)
echo  4) Sair
echo.
set "OPCAO="
set /p "OPCAO=Escolha uma opcao [1-4]: "
if "%OPCAO%"=="1" goto :install
if "%OPCAO%"=="2" goto :prepare
if "%OPCAO%"=="3" goto :test
if "%OPCAO%"=="4" exit /b 0
echo Opcao invalida.
goto :menu

:ensure_uv
where uv >nul 2>nul
if not errorlevel 1 exit /b 0
echo [setup] uv nao encontrado. Instalando...
powershell -NoProfile -ExecutionPolicy ByPass -Command "irm https://astral.sh/uv/install.ps1 | iex"
if errorlevel 1 (
    echo ERRO: falha ao instalar o uv.
    exit /b 1
)
set "PATH=!USERPROFILE!\.local\bin;!PATH!"
where uv >nul 2>nul
if errorlevel 1 (
    echo ERRO: uv instalado, mas fora do PATH desta sessao. Feche e abra novamente.
    exit /b 1
)
exit /b 0

:ensure_ffmpeg
where ffmpeg >nul 2>nul
if errorlevel 1 goto :install_ffmpeg
where ffprobe >nul 2>nul
if not errorlevel 1 exit /b 0
:install_ffmpeg
echo [setup] FFmpeg/ffprobe nao encontrados. Tentando instalar com winget...
where winget >nul 2>nul
if errorlevel 1 (
    echo ERRO: winget indisponivel. Instale manualmente: winget install Gyan.FFmpeg
    exit /b 1
)
winget install Gyan.FFmpeg -e --accept-source-agreements --accept-package-agreements --silent
if errorlevel 1 (
    echo ERRO: winget nao instalou o FFmpeg.
    exit /b 1
)
set "PATH=!LOCALAPPDATA!\Microsoft\WinGet\Links;!PATH!"
where ffmpeg >nul 2>nul
if errorlevel 1 (
    echo ERRO: FFmpeg instalado, mas fora do PATH desta sessao. Feche e abra novamente.
    exit /b 1
)
where ffprobe >nul 2>nul
if errorlevel 1 (
    echo ERRO: ffprobe nao encontrado apos instalar o FFmpeg.
    exit /b 1
)
exit /b 0

:do_install
call :ensure_uv
if errorlevel 1 exit /b 1
call :ensure_ffmpeg
if errorlevel 1 exit /b 1
echo [install] Sincronizando vf_decup v0.5.0 com extra align (torch + torchaudio/MMS-300M)...
uv sync --project "%ROOT%" --extra align
if errorlevel 1 (
    echo ERRO: uv sync falhou.
    exit /b 1
)
uv run --project "%ROOT%" --extra align vf_decup --version
if errorlevel 1 (
    echo ERRO: vf_decup nao respondeu ao --version.
    exit /b 1
)
uv run --project "%ROOT%" --extra align vf_decup-mcp --check >nul
if errorlevel 1 (
    echo ERRO: vf_decup-mcp --check falhou.
    exit /b 1
)
exit /b 0

:install
call :do_install
if errorlevel 1 goto :fail
echo.
echo Instalacao concluida. Para preparar uma pasta de edicao:
echo   vf_decup.bat prepare "C:\Caminho\Da\Sua\Pasta"
if /I "%MODE%"=="menu" goto :menu
pause
exit /b 0

:prepare
set "TARGET=%~2"
if not defined TARGET set /p "TARGET=Digite o caminho completo da pasta de edicao: "
if not defined TARGET (
    echo ERRO: caminho da pasta de edicao vazio.
    goto :fail
)
call :do_install
if errorlevel 1 goto :fail
echo [prepare] Registrando MCP vf_decup e comando /testarVFDecup em "%TARGET%"...
uv run --project "%ROOT%" --extra align python -m vf_decup.setup_local "%TARGET%" --create
if errorlevel 1 (
    echo ERRO: falha ao preparar a pasta para o MCP.
    goto :fail
)
echo.
echo Pasta preparada com sucesso!
echo   Abra o OpenCode dentro de "%TARGET%"
echo   Digite /testarVFDecup para rodar o teste completo de ponta a ponta
echo   Config: "%TARGET%\opencode.json"
echo   Comando: "%TARGET%\.opencode\commands\testarVFDecup.md"
if /I "%MODE%"=="menu" goto :menu
pause
exit /b 0

:test
set "TARGET=%~2"
call :do_install
if errorlevel 1 goto :fail
echo [test] Rodando suite de testes do vf_decup v0.5.0...
uv run --project "%ROOT%" pytest -q
if errorlevel 1 (
    echo ERRO: a suite de testes falhou.
    goto :fail
)
echo [test] Validando health local (sem probe pesado de modelo)...
uv run --project "%ROOT%" --extra align vf_decup health --no-probe-aligner
if errorlevel 1 (
    echo ERRO: vf_decup health retornou falha.
    goto :fail
)
if defined TARGET (
    if not exist "%TARGET%\opencode.json" (
        echo ERRO: "%TARGET%\opencode.json" nao encontrado. Rode prepare antes.
        goto :fail
    )
    if not exist "%TARGET%\.opencode\commands\testarVFDecup.md" (
        echo ERRO: comando /testarVFDecup ausente na pasta preparada.
        goto :fail
    )
    echo [test] Pasta preparada validada. Abra o OpenCode nela e digite /testarVFDecup
)
echo.
echo Teste local concluido com PASS.
if /I "%MODE%"=="menu" goto :menu
pause
exit /b 0

:fail
echo.
echo Falha detectada. Leia as mensagens acima e tente novamente.
if /I "%MODE%"=="menu" goto :menu
pause
exit /b 1
