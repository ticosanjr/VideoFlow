@echo off
setlocal enabledelayedexpansion
chcp 65001 >nul
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"

echo ============================================
echo  vf-studio v3.7.0 - instalador unificado
echo ============================================

where uv >nul 2>nul
if errorlevel 1 (
    echo [1/5] uv nao encontrado. Instalando...
    powershell -NoProfile -ExecutionPolicy ByPass -Command "irm https://astral.sh/uv/install.ps1 | iex"
    if errorlevel 1 (
        echo ERRO: falha ao instalar o uv.
        pause
        exit /b 1
    )
    set "PATH=!USERPROFILE!\.local\bin;!PATH!"
    where uv >nul 2>nul
    if errorlevel 1 (
        echo ERRO: uv foi instalado, mas nao esta no PATH desta sessao.
        echo Feche e abra este instalador novamente.
        pause
        exit /b 1
    )
) else (
    echo [1/5] uv encontrado.
)

echo [2/5] Encerrando MCPs antigos...
taskkill /F /IM vf-cut-mcp.exe >nul 2>nul
taskkill /F /IM vf-captions-mcp.exe >nul 2>nul
taskkill /F /IM vf-broll-mcp.exe >nul 2>nul
taskkill /F /IM vf-audio-mcp.exe >nul 2>nul
taskkill /F /IM vf-shorts-mcp.exe >nul 2>nul
taskkill /F /IM vf-motion-mcp.exe >nul 2>nul

where ffmpeg >nul 2>nul
if not errorlevel 1 (
    where ffprobe >nul 2>nul
    if not errorlevel 1 goto :ffmpeg_ready
)

echo [3/5] FFmpeg/ffprobe nao encontrados. Tentando instalar com winget...
where winget >nul 2>nul
if errorlevel 1 (
    echo ERRO: winget indisponivel.
    echo Instale manualmente com: winget install Gyan.FFmpeg
    pause
    exit /b 1
)
winget install Gyan.FFmpeg -e --accept-source-agreements --accept-package-agreements --silent
if errorlevel 1 (
    echo ERRO: winget nao conseguiu instalar o FFmpeg.
    echo Instale manualmente com: winget install Gyan.FFmpeg
    pause
    exit /b 1
)
set "PATH=!LOCALAPPDATA!\Microsoft\WinGet\Links;!PATH!"
where ffmpeg >nul 2>nul
if errorlevel 1 (
    echo FFmpeg foi instalado, mas nao esta no PATH desta sessao.
    echo Feche e abra este instalador novamente.
    pause
    exit /b 1
)
where ffprobe >nul 2>nul
if errorlevel 1 (
    echo ffprobe nao encontrado apos instalar o FFmpeg.
    pause
    exit /b 1
)

:ffmpeg_ready
echo [3/5] FFmpeg e ffprobe encontrados.

echo [4/5] Sincronizando vf-core, vf-cut, vf-captions, vf-broll, vf-audio, vf-shorts e vf-motion...
uv run --no-project python "%~dp0tools\vf_studio_setup.py" install
if errorlevel 1 (
    echo ERRO: a instalacao unificada falhou.
    pause
    exit /b 1
)

echo [5/5] Workspace instalado e TesteRapido configurado.
echo.
echo Para preparar outra pasta de edicao, execute:
echo   preparar_pasta_vf_studio.bat "C:\Caminho\Da\Sua\Pasta"
echo.
echo Chaves de API (opcional): execute configurar_apis.bat
echo Guia de APIs: docs\APIS_E_CHAVES.md
echo Temas de marca: docs\THEMES.md e pasta themes\
echo.
pause
endlocal
exit /b 0
