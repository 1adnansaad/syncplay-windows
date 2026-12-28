@echo off
title Syncplay: build portable
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0ci\build-windows.ps1" portable %*
set result=%errorlevel%
echo.
pause
exit /b %result%
