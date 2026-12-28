@echo off
title Syncplay: build setup
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0ci\build-windows.ps1" setup %*
set result=%errorlevel%
echo.
pause
exit /b %result%
