@echo off
title Installation de Tuxthographe (Windows 11)
cd /d "%~dp0"
set "SRC=%~1"
if "%SRC%"=="" (
    powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0install_windows.ps1" -Mode Install
) else (
    powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0install_windows.ps1" -Mode Install -SourceDir "%SRC%"
)
echo.
pause
