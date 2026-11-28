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
$atomScript = Join-Path $workspace "atom.py"

function Stop-AtomServer {
    $scriptPattern = [regex]::Escape($atomScript)
    $servers = @(Get-CimInstance Win32_Process | Where-Object {
        $_.CommandLine -and $_.CommandLine -match $scriptPattern -and $_.CommandLine -match '(^|\s)serve(\s|$)'
    })
    foreach ($server in $servers) {
        & taskkill.exe /PID $server.ProcessId /T /F 2>$null | Out-Null
    }
}

# Stop only Atom processes launched from this user's Atom workspace. Credentials and data remain untouched.
Stop-AtomServer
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
    $changed = $false
    if ($configValue.port -eq 8090) {
        $configValue.port = 9077
        $changed = $true
    }
    if ($configValue.host -eq "127.0.0.1") {
        $configValue.host = "0.0.0.0"
        $changed = $true
    }
    if (-not $configValue.PSObject.Properties.Match("default_model")) {
        $configValue | Add-Member -NotePropertyName "default_model" -NotePropertyValue "lfm3-1.7b"
        $changed = $true
    }
    if (-not $configValue.deployments) {
        $configValue | Add-Member -NotePropertyName "deployments" -NotePropertyValue ([PSCustomObject]@{})
        $changed = $true
    }
    foreach ($artifactType in @("runtimes", "models")) {
        if (-not $configValue.deployments.$artifactType) {
            $configValue.deployments | Add-Member -NotePropertyName $artifactType -NotePropertyValue ([PSCustomObject]@{})
            $changed = $true
        }
        foreach ($artifact in $registryValue.deployments.$artifactType.PSObject.Properties) {
            if ($configValue.deployments.$artifactType.PSObject.Properties.Name -notcontains $artifact.Name) {
                $configValue.deployments.$artifactType | Add-Member -NotePropertyName $artifact.Name -NotePropertyValue $artifact.Value
                $changed = $true
            }
        }
    }
    if ($changed) {
        $configValue | ConvertTo-Json -Depth 10 | Set-Content -Path $config -Encoding utf8
    }
    Remove-Item -Force $registryConfig
}

# Keep user settings and data. The installer adds only missing registry entries.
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
Write-Host ""
Write-Host "Atom files are up to date."
& $launcher start
if ($LASTEXITCODE -ne 0) { throw "Atom did not start after installation. See $workspace\logs\atom.log." }
Write-Host "Atom started in the background. Existing Mac connections were kept."
