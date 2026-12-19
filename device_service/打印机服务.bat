@echo off
chcp 65001 >nul
setlocal
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0printer-service.ps1" %*
endlocal
if "%~1"=="" pause
