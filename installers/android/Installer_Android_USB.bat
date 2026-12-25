@echo off
chcp 65001 >nul
setlocal
echo === Installation / Mise à jour Tuxthographe Android via USB (ADB) ===
powershell -ExecutionPolicy Bypass -File "%~dp0deploy_adb.ps1" -Rebuild -BumpVersion
echo.
pause
