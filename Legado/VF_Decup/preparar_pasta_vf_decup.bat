@echo off
setlocal
chcp 65001 >nul
echo vf_decup v0.5.0 - preparar pasta para o MCP (/testarVFDecup)
call "%~dp0vf_decup.bat" prepare %*
exit /b %errorlevel%
