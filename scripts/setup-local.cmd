@echo off
setlocal
powershell -ExecutionPolicy Bypass -File "%~dp0setup-local.ps1"
exit /b %ERRORLEVEL%
