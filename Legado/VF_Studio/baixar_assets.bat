@echo off
setlocal enabledelayedexpansion
chcp 65001 >nul
for %%I in ("%~dp0.") do set "ROOT=%%~fI"
cd /d "%ROOT%"
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"

echo ============================================
echo  vf-studio v3.7.0 - baixar assets opcionais
echo ============================================

where uv >nul 2>nul
if errorlevel 1 (
    echo ERRO: uv nao encontrado. Execute instalar_vf_studio.bat antes.
    pause
    exit /b 1
)

uv run --project "%ROOT%\vf-core" python "%ROOT%\tools\fetch_assets.py" %*
if errorlevel 1 (
    echo ERRO: falha ao executar fetch_assets.py.
    if "%~1"=="" pause
    exit /b 1
)
if "%~1"=="" pause
