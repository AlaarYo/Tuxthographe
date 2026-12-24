@echo off
title Desinstallation de Tuxthographe (Windows 11)
cd /d "%~dp0"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0install_windows.ps1" -Mode Uninstall
echo.
pause
