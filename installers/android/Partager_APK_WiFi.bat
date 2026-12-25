@echo off
chcp 65001 >nul
setlocal
echo === Partage Wi-Fi APK Tuxthographe Android ===
powershell -ExecutionPolicy Bypass -File "%~dp0serve_apk_wifi.ps1" -Rebuild -BumpVersion
echo.
pause
