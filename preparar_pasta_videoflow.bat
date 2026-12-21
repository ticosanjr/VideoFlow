@echo off
setlocal enabledelayedexpansion
chcp 65001 >nul
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8:replace"
cd /d "%~dp0"
rem Wrapper 1-clique: delega para videoflow.bat prepare %*.
rem Uso: preparar_pasta_videoflow.bat "<pasta>" [--profile all|youtube|shorts|vault|minimal] [--lite]
rem Normalizacao de barra final ocorre em videoflow.bat (:strip_slash); nunca toca configs globais.
if "%~1"=="" (
  set /p "TARGET=Digite o caminho completo da pasta de edicao: "
  if not defined TARGET (
    echo ERRO: caminho da pasta de edicao vazio. 1>&2
    pause
    endlocal & exit /b 1
  )
  call "%~dp0videoflow.bat" prepare "!TARGET!" %*
) else (
  call "%~dp0videoflow.bat" prepare %*
)
set "RC=%errorlevel%"
if "%~1"=="" pause
endlocal & exit /b %RC%
