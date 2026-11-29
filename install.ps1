# Atom installer. Runs in the current user's profile without elevation.
[CmdletBinding()]
param(
    [string]$Version = "server-v0.4.7",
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
if (-not (Test-Path $workspace) -and (Test-Path $legacyWorkspace)) {
    $legacyLauncher = Join-Path $legacyWorkspace "atom.cmd"
    if (Test-Path $legacyLauncher) {
        Write-Host "Stopping the legacy Atom services before moving the workspace."
        & $legacyLauncher stop
        if ($LASTEXITCODE -ne 0) {
            Write-Error "Atom could not safely stop its legacy services. No files were moved. Run atom stop, then run the installer again."
            exit 1
        }
    }
    Move-Item -Path $legacyWorkspace -Destination $workspace
}
New-Item -ItemType Directory -Force -Path $workspace, (Join-Path $workspace "runtimes"), (Join-Path $workspace "models"), (Join-Path $workspace "logs") | Out-Null
$existingLauncher = Join-Path $workspace "atom.cmd"
if (Test-Path $existingLauncher) {
    Write-Host "Stopping the existing Atom services before updating the runtime."
    & $existingLauncher stop
    if ($LASTEXITCODE -ne 0) {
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
    } elseif ($configValue.default_model -eq "qwen3-4b") {
        $configValue.default_model = "lfm3-1.7b"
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
            } elseif (($artifactType -eq "runtimes" -and (($artifact.Name -eq "llama.cpp" -and $configValue.deployments.$artifactType.($artifact.Name).version -eq "b12496") -or ($artifact.Name -eq "stable-diffusion.cpp" -and $configValue.deployments.$artifactType.($artifact.Name).version -eq "master-1147-3b0426f"))) -or ($artifactType -eq "models" -and $artifact.Name -in @("lfm3-1.7b", "d1-3b", "d1-3b-mmproj", "nuextract-2.0-2b", "nuextract-2.0-2b-mmproj"))) {
                $configValue.deployments.$artifactType.($artifact.Name) = $artifact.Value
                $changed = $true
            }
        }
    }
    foreach ($obsoleteModel in @("clef-flash", "clef-flash-mmproj", "qwen3-4b")) {
        if ($configValue.deployments.models.PSObject.Properties.Match($obsoleteModel)) {
            $configValue.deployments.models.PSObject.Properties.Remove($obsoleteModel)
            $changed = $true
        }
    }
    if (-not $configValue.models) {
        $configValue | Add-Member -NotePropertyName "models" -NotePropertyValue $registryValue.models
        $changed = $true
    } elseif ($configValue.models.code -eq "qwen3-4b" -or $configValue.models.decision -contains "d1-omni-600m" -or $configValue.models.decision -contains "clef-flash") {
        $configValue.models = $registryValue.models
        $changed = $true
    }
    if (-not $configValue.image) {
        $configValue | Add-Member -NotePropertyName "image" -NotePropertyValue $registryValue.image
        $changed = $true
    } else {
        foreach ($imageProperty in @("default_profile", "endpoint")) {
            if (-not $configValue.image.$imageProperty -and $registryValue.image.$imageProperty) {
                $configValue.image | Add-Member -NotePropertyName $imageProperty -NotePropertyValue $registryValue.image.$imageProperty
                $changed = $true
            }
        }
        if (-not $configValue.image.profiles) {
            $configValue.image | Add-Member -NotePropertyName "profiles" -NotePropertyValue $registryValue.image.profiles
            $changed = $true
        } else {
            foreach ($profile in $registryValue.image.profiles.PSObject.Properties) {
                if (-not $configValue.image.profiles.PSObject.Properties.Match($profile.Name)) {
                    $configValue.image.profiles | Add-Member -NotePropertyName $profile.Name -NotePropertyValue $profile.Value
                    $changed = $true
                }
            }
            if ($configValue.image.default_profile -eq "flux1-schnell-q4") {
                $configValue.image.default_profile = $registryValue.image.default_profile
                $changed = $true
            }
        }
    }
    if (-not $configValue.video) {
        $configValue | Add-Member -NotePropertyName "video" -NotePropertyValue $registryValue.video
        $changed = $true
    } else {
        foreach ($videoProperty in @("default_profile", "profiles")) {
            if (-not $configValue.video.$videoProperty -and $registryValue.video.$videoProperty) {
                $configValue.video | Add-Member -NotePropertyName $videoProperty -NotePropertyValue $registryValue.video.$videoProperty
                $changed = $true
            }
        }
        foreach ($profile in $registryValue.video.profiles.PSObject.Properties) {
            if (-not $configValue.video.profiles.PSObject.Properties.Match($profile.Name)) {
                $configValue.video.profiles | Add-Member -NotePropertyName $profile.Name -NotePropertyValue $profile.Value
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
$pathParts = @($userPath -split ';' | Where-Object { $_ -and $_ -ne $legacyWorkspace })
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
Write-Host "Installed server package: atom-server $($Version -replace '^server-v', '')"
Write-Host "Run: atom stop; atom status; atom start"
Write-Host "Existing Mac connections were kept."
