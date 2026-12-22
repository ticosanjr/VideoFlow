@echo off
setlocal enabledelayedexpansion
chcp 65001 >nul
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8:replace"
cd /d "%~dp0"
if not defined HF_HUB_DISABLE_SYMLINKS_WARNING set "HF_HUB_DISABLE_SYMLINKS_WARNING=1"
if not defined UV_LINK_MODE set "UV_LINK_MODE=copy"
rem Wrapper 1-clique: delega para videoflow.bat prepare %*.
rem Uso: preparar_pasta_videoflow.bat "<pasta>" [--profile all|youtube|shorts|vault|minimal] [--lite] [--no-pause]
rem Normalizacao de barra final ocorre em videoflow.bat (:strip_slash); nunca toca configs globais.
set "NO_PAUSE=0"
if /I "%VF_NO_PAUSE%"=="1" set "NO_PAUSE=1"
if not "%CI%"=="" set "NO_PAUSE=1"
set "TARGET="
set "FORWARD_ARGS="
set "INTERACTIVE_PROMPT=0"

:parse_args
if "%~1"=="" goto :args_done
if /I "%~1"=="--no-pause" (
  set "NO_PAUSE=1"
  shift
  goto :parse_args
)
if not defined TARGET set "TARGET=%~1"
set "FORWARD_ARGS=!FORWARD_ARGS! "%~1""
shift
goto :parse_args

:args_done
if not defined TARGET goto :prompt_target
call "%~dp0videoflow.bat" prepare !FORWARD_ARGS!
set "RC=%errorlevel%"
goto :finish

:prompt_target
set "INTERACTIVE_PROMPT=1"
set /p "TARGET=Digite o caminho completo da pasta de edicao: "
if not defined TARGET (
  echo ERRO: caminho da pasta de edicao vazio. 1>&2
  set "RC=1"
  goto :finish
)
call "%~dp0videoflow.bat" prepare "!TARGET!"
set "RC=%errorlevel%"
goto :finish

:finish
if not defined RC set "RC=0"
if "%INTERACTIVE_PROMPT%"=="1" if not "%RC%"=="0" call :maybe_wait
endlocal & exit /b %RC%

:maybe_wait
if "%NO_PAUSE%"=="1" goto :eof
if /I "%VF_NO_PAUSE%"=="1" goto :eof
if not "%CI%"=="" goto :eof
powershell -NoProfile -Command "if ([Console]::IsInputRedirected -or [Console]::IsOutputRedirected -or -not [Environment]::UserInteractive) { exit 0 } else { exit 1 }" 2>nul
if not errorlevel 1 goto :eof
pause
goto :eof
