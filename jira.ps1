$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
if ($env:PYTHONPATH) {
  $env:PYTHONPATH = "$scriptDir\src;$env:PYTHONPATH"
} else {
  $env:PYTHONPATH = "$scriptDir\src"
}

if (Get-Command py -ErrorAction SilentlyContinue) {
  & py -3 -m jira_cli.cli @args
  exit $LASTEXITCODE
}

& python -m jira_cli.cli @args
exit $LASTEXITCODE
