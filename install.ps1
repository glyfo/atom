# Atom installer. Runs in the current user's profile without elevation.
[CmdletBinding()]
param(
    [string]$Version = "main",
    [string]$Repository = "https://raw.githubusercontent.com/glyfo/atom"
)

$ErrorActionPreference = "Stop"
if (-not $IsWindows -and $env:OS -ne "Windows_NT") {
    Write-Error "Atom supports Windows. Run this installer in Windows PowerShell or PowerShell on Windows."
    exit 1
}
if ($PSVersionTable.PSVersion.Major -lt 5) {
    Write-Error "Atom requires PowerShell 5.1 or later."
    exit 1
}

$python = Get-Command python -ErrorAction SilentlyContinue
if (-not $python) { $python = Get-Command py -ErrorAction SilentlyContinue }
if (-not $python) {
    Write-Host "Python 3.10 or later is required. Install it for your user from https://www.python.org/downloads/windows/ and run this command again."
    exit 1
}
$versionOutput = if ($python.Name -eq "py") { & py -3 --version 2>&1 } else { & python --version 2>&1 }
if ($versionOutput -notmatch 'Python 3\.(1[0-9]|[2-9][0-9])') {
    Write-Error "Atom requires Python 3.10 or later. Found: $versionOutput"
    exit 1
}

$workspace = Join-Path $env:LOCALAPPDATA "GlyfoLabs\Atom"
New-Item -ItemType Directory -Force -Path $workspace, (Join-Path $workspace "runtimes"), (Join-Path $workspace "models"), (Join-Path $workspace "logs") | Out-Null
$drive = Get-PSDrive -Name ([IO.Path]::GetPathRoot($workspace).TrimEnd(':','\'))
if ($drive.Free -lt 2GB) {
    Write-Warning "Less than 2 GB is free on the Atom drive. The management API can run, but the registered model cannot be deployed until you free storage."
}

$base = "$Repository/$Version"
foreach ($file in @("atom.py")) {
    $destination = Join-Path $workspace $file
    $temporary = "$destination.download"
    Invoke-WebRequest -UseBasicParsing -Uri "$base/$file" -OutFile $temporary
    Move-Item -Force $temporary $destination
}
$config = Join-Path $workspace "atom.json"
if (-not (Test-Path $config)) {
    Invoke-WebRequest -UseBasicParsing -Uri "$base/atom.json" -OutFile $config
}

# Keep user data. atom.py initializes only absent configuration, credentials, and state.
$launcher = Join-Path $workspace "atom.cmd"
$launcherContent = "@echo off`r`n`"$($python.Source)`" `"$workspace\atom.py`" %*`r`n"
Set-Content -Path $launcher -Value $launcherContent -Encoding Ascii

$userPath = [Environment]::GetEnvironmentVariable("Path", "User")
$pathParts = @($userPath -split ';' | Where-Object { $_ })
if ($pathParts -notcontains $workspace) {
    $newPath = (@($pathParts) + $workspace) -join ';'
    [Environment]::SetEnvironmentVariable("Path", $newPath, "User")
}
if (($env:Path -split ';') -notcontains $workspace) { $env:Path = "$workspace;$env:Path" }

$nvidia = Get-Command nvidia-smi -ErrorAction SilentlyContinue
if ($nvidia) { & $nvidia.Source --query-gpu=name,driver_version --format=csv,noheader 2>$null } else { Write-Host "NVIDIA GPU or nvidia-smi was not detected. Atom management remains available." }
if (-not (Get-Command llama-server -ErrorAction SilentlyContinue)) { Write-Host "llama-server was not found. Atom can start its management API and can reuse a runtime after you install or register one." }

& $launcher doctor
