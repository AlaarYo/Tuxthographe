@echo off
title Mise a jour de Tuxthographe (Windows 11)
cd /d "%~dp0"
set "SRC=%~1"
if "%SRC%"=="" (
    powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0install_windows.ps1" -Mode Update -GitPull
) else (
    powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0install_windows.ps1" -Mode Update -SourceDir "%SRC%"
)
echo.
pause
