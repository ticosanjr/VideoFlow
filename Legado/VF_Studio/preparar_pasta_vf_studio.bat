@echo off
setlocal enabledelayedexpansion
chcp 65001 >nul
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"

echo ============================================
echo  vf-studio v3.7.0 - preparar pasta de edicao
echo ============================================

where uv >nul 2>nul
if errorlevel 1 (
    echo ERRO: uv nao encontrado. Rode instalar_vf_studio.bat primeiro.
    pause
    exit /b 1
)

set "TARGET_DIR=%~1"
if not defined TARGET_DIR (
    set /p "TARGET_DIR=Digite o caminho completo da pasta de edicao: "
)
if not defined TARGET_DIR (
    echo ERRO: caminho da pasta de edicao vazio.
    pause
    exit /b 1
)
set "TARGET_DIR=%TARGET_DIR:"=%"
:strip_slash
if "%TARGET_DIR:~-1%"=="\" if not "%TARGET_DIR:~-2%"==":\" (
    set "TARGET_DIR=%TARGET_DIR:~0,-1%"
    goto :strip_slash
)

set "PROFILE=all"
set "PROFILE_ARG=%~2"
if defined PROFILE_ARG (
    if "%PROFILE_ARG:~0,10%"=="--profile=" set "PROFILE=!PROFILE_ARG:~10!"
    if "%PROFILE_ARG%"=="--profile" set "PROFILE=%~3"
)
echo Sincronizando pacotes e registrando MCPs (perfil %PROFILE%) em "%TARGET_DIR%"...
uv run --no-project python "%~dp0tools\vf_studio_setup.py" prepare "%TARGET_DIR%" --create --profile "%PROFILE%"
if errorlevel 1 (
    echo ERRO: o registro local dos MCPs falhou.
    pause
    exit /b 1
)

echo Concluido.
echo Abra o OpenCode dentro de "%TARGET_DIR%" e reinicie a sessao.
echo Chaves de API (opcional): execute configurar_apis.bat na raiz do bundle.
echo Guia: docs\APIS_E_CHAVES.md - Temas: docs\THEMES.md e pasta themes\
pause
endlocal
exit /b 0
