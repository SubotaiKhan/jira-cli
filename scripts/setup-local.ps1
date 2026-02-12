$ErrorActionPreference = "Stop"

$repoDir = Split-Path -Parent $PSScriptRoot
$jiraCmdSource = Join-Path $repoDir "jira.cmd"
$jiraPs1Source = Join-Path $repoDir "jira.ps1"

if (-not (Test-Path $jiraCmdSource)) {
  throw "Missing launcher: $jiraCmdSource"
}

$installDir = Join-Path $env:USERPROFILE "bin"
New-Item -ItemType Directory -Path $installDir -Force | Out-Null

$jiraCmdTarget = Join-Path $installDir "jira.cmd"
Copy-Item -Path $jiraCmdSource -Destination $jiraCmdTarget -Force

if (Test-Path $jiraPs1Source) {
  $jiraPs1Target = Join-Path $installDir "jira.ps1"
  Copy-Item -Path $jiraPs1Source -Destination $jiraPs1Target -Force
}

$userPath = [Environment]::GetEnvironmentVariable("Path", "User")
if (-not $userPath) {
  $userPath = ""
}

$installDirNormalized = $installDir.TrimEnd("\")
$pathEntries = @()
if ($userPath) {
  $pathEntries = $userPath.Split(";") | Where-Object { $_ -ne "" }
}

$exists = $false
foreach ($entry in $pathEntries) {
  if ($entry.TrimEnd("\").ToLowerInvariant() -eq $installDirNormalized.ToLowerInvariant()) {
    $exists = $true
    break
  }
}

if (-not $exists) {
  $newPath = if ($userPath) { "$userPath;$installDir" } else { $installDir }
  [Environment]::SetEnvironmentVariable("Path", $newPath, "User")
  Write-Host "Updated user PATH with $installDir"
} else {
  Write-Host "User PATH already contains $installDir"
}

if (-not $env:Path.Split(";") | Where-Object { $_.TrimEnd("\").ToLowerInvariant() -eq $installDirNormalized.ToLowerInvariant() }) {
  $env:Path = "$installDir;$env:Path"
}

Write-Host ""
Write-Host "Installed:"
Write-Host "  $jiraCmdTarget"
if (Test-Path (Join-Path $installDir "jira.ps1")) {
  Write-Host "  $(Join-Path $installDir "jira.ps1")"
}
Write-Host ""
Write-Host "Open a new terminal, then run:"
Write-Host "  jira --help"
