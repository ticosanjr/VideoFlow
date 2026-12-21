@echo off
setlocal enabledelayedexpansion
chcp 65001 >nul
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8:replace"
cd /d "%~dp0"
if not defined HF_HUB_DISABLE_SYMLINKS_WARNING set "HF_HUB_DISABLE_SYMLINKS_WARNING=1"
if not defined UV_LINK_MODE set "UV_LINK_MODE=copy"
rem Wrapper 1-clique: delega para videoflow.bat install.
rem Fluxo completo: where uv / astral.sh/uv/install.ps1; where ffmpeg / where ffprobe / winget install Gyan.FFmpeg;
rem taskkill /F /IM vf-cut-mcp.exe (e demais *-mcp.exe); scripts\free_port.py porta 64011;
rem where melt (Kdenlive opcional para render opt-in); tools\vf_studio_setup.py install; TesteRapido/ + vault_seed/; health dos pacotes.
call "%~dp0videoflow.bat" install %*
set "RC=%errorlevel%"
if not "%RC%"=="0" if "%CI%"=="" pause
endlocal & exit /b %RC%
