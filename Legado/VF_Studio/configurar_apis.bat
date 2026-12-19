@echo off
setlocal
chcp 65001 >nul
for %%I in ("%~dp0.") do set "ROOT=%%~fI"
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
uv run --project "%ROOT%\vf-core" python "%ROOT%\tools\configure_apis.py" %*
exit /b %errorlevel%
