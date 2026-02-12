@echo off
setlocal

set "SCRIPT_DIR=%~dp0"
set "PYTHONPATH=%SCRIPT_DIR%src;%PYTHONPATH%"

where py >nul 2>nul
if %ERRORLEVEL%==0 (
  py -3 -m jira_cli.cli %*
  exit /b %ERRORLEVEL%
)

python -m jira_cli.cli %*
exit /b %ERRORLEVEL%
