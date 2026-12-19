@echo off
setlocal
chcp 65001 >nul
for %%I in ("%~dp0..") do set "ROOT=%%~fI"
echo vf-captions v1.19.0 - wrapper do instalador unificado vf-studio
if not exist "%ROOT%\instalar_vf_studio.bat" (
    echo ERRO: pacote isolado detectado. Use o bundle vf-studio unificado.
    pause
    exit /b 1
)
call "%ROOT%\instalar_vf_studio.bat" %*
exit /b %errorlevel%
