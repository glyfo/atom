# Atom installer. Runs in the current user's profile without elevation.
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 GLYFO LABS LLC
[CmdletBinding()]
param(
    [string]$Version = "server-v0.4.17",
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

$workspace = Join-Path $env:LOCALAPPDATA "Atom"
$legacyWorkspace = Join-Path $env:LOCALAPPDATA "GlyfoLabs\Atom"

function Clear-StaleAtomServerRecord {
    param([string]$TargetWorkspace)

    $statePath = Join-Path $TargetWorkspace "state.json"
    if (-not (Test-Path $statePath)) { return $true }

    try {
        $state = Get-Content -Raw -Path $statePath | ConvertFrom-Json
        if (-not $state.server) { return $true }
        $processId = 0
        if (-not [int]::TryParse([string]$state.server.pid, [ref]$processId) -or $processId -le 0) { return $false }
        if (Get-Process -Id $processId -ErrorAction SilentlyContinue) { return $false }

        $state.server = $null
        $state | ConvertTo-Json -Depth 10 | Set-Content -Path $statePath -Encoding utf8
        return $true
    } catch {
        return $false
    }
}

function Stop-AtomServices {
    param([string]$Launcher, [string]$TargetWorkspace)

    $null = & $Launcher stop 2>&1
    if ($LASTEXITCODE -eq 0) { return $true }

    # Older Atom versions cannot discard a state record whose PID no longer exists.
    # Clear only that proven-stale record, then let the existing launcher finish normally.
    if (-not (Clear-StaleAtomServerRecord $TargetWorkspace)) { return $false }
    $null = & $Launcher stop 2>&1
    return $LASTEXITCODE -eq 0
}

if (-not (Test-Path $workspace) -and (Test-Path $legacyWorkspace)) {
    $legacyLauncher = Join-Path $legacyWorkspace "atom.cmd"
    if (Test-Path $legacyLauncher) {
        if (-not (Stop-AtomServices $legacyLauncher $legacyWorkspace)) {
            Write-Error "Atom could not safely stop its legacy services. No files were moved. Run atom stop, then run the installer again."
            exit 1
        }
    }
    Move-Item -Path $legacyWorkspace -Destination $workspace
}
New-Item -ItemType Directory -Force -Path $workspace, (Join-Path $workspace "runtimes"), (Join-Path $workspace "models"), (Join-Path $workspace "logs") | Out-Null
$existingLauncher = Join-Path $workspace "atom.cmd"
if (Test-Path $existingLauncher) {
    if (-not (Stop-AtomServices $existingLauncher $workspace)) {
        Write-Error "Atom could not safely stop its existing services. No files were updated. Run atom stop, then run the installer again."
        exit 1
    }
}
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
$registryConfig = "$config.download"
Invoke-WebRequest -UseBasicParsing -Uri "$base/atom.json" -OutFile $registryConfig
if (-not (Test-Path $config)) {
    Move-Item -Force $registryConfig $config
} else {
    $configValue = Get-Content -Raw -Path $config | ConvertFrom-Json
    $registryValue = Get-Content -Raw -Path $registryConfig | ConvertFrom-Json
    foreach ($property in @("id", "host", "port")) {
        if ($configValue.PSObject.Properties.Name -contains $property) {
            $registryValue.$property = $configValue.$property
        }
    }
    if ($registryValue.port -eq 8090) { $registryValue.port = 9077 }
    if ($registryValue.host -eq "127.0.0.1") { $registryValue.host = "0.0.0.0" }
    $registryValue | ConvertTo-Json -Depth 10 | Set-Content -Path $config -Encoding utf8
    Remove-Item -Force $registryConfig
}

# Keep node identity and network settings. Atom refreshes its managed model registry.
$launcher = Join-Path $workspace "atom.cmd"
$launcherContent = "@echo off`r`n`"$($python.Source)`" `"$workspace\atom.py`" %*`r`n"
Set-Content -Path $launcher -Value $launcherContent -Encoding Ascii

$userPath = [Environment]::GetEnvironmentVariable("Path", "User")
$pathParts = @($userPath -split ';' | Where-Object { $_ -and $_ -ne $legacyWorkspace })
if ($pathParts -notcontains $workspace) {
    $newPath = (@($pathParts) + $workspace) -join ';'
    [Environment]::SetEnvironmentVariable("Path", $newPath, "User")
}
if (($env:Path -split ';') -notcontains $workspace) { $env:Path = "$workspace;$env:Path" }

Write-Host "Atom server $($Version -replace '^server-v', '') is installed."
Write-Host "Run: atom start"
