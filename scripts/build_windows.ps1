$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$RepoRoot = Resolve-Path (Join-Path $ScriptDir "..")
$VenvDir = Join-Path $RepoRoot ".venv-build-windows"
$PyInstallerDist = Join-Path $RepoRoot "dist\ManimStudioPortable"
$WindowsDistDir = Join-Path $RepoRoot "dist\windows"
$InstallerOutput = Join-Path $WindowsDistDir "ManimStudioPortableSetup.exe"
$BuildDir = Join-Path $RepoRoot "build\windows"
$RuntimeBundle = Join-Path $RepoRoot "runtime\windows"

Write-Host "Preparing build directories..."
New-Item -ItemType Directory -Force -Path $WindowsDistDir | Out-Null
New-Item -ItemType Directory -Force -Path $BuildDir | Out-Null

if (-not (Test-Path $VenvDir)) {
    python -m venv $VenvDir
}

$PythonExe = Join-Path $VenvDir "Scripts\python.exe"
$PipExe = Join-Path $VenvDir "Scripts\pip.exe"
$PyInstallerExe = Join-Path $VenvDir "Scripts\pyinstaller.exe"

& $PythonExe -m pip install --upgrade pip
& $PipExe install ".[build]"

Write-Host "Building PyInstaller onedir bundle..."
Push-Location $RepoRoot
& $PyInstallerExe `
  --noconfirm `
  --clean `
  --windowed `
  --onedir `
  --name ManimStudioPortable `
  --paths "$RepoRoot\app" `
  --collect-submodules manim `
  --collect-submodules manim_studio `
  --collect-all manimpango `
  --collect-data manim `
  --copy-metadata manim `
  --copy-metadata ManimPango `
  app\manim_studio_launcher.py
Pop-Location

if (Test-Path $RuntimeBundle) {
    Write-Host "Copying runtime bundle from runtime/windows ..."
    Copy-Item -Recurse -Force $RuntimeBundle (Join-Path $PyInstallerDist "runtime")
}

$LauncherBat = Join-Path $PyInstallerDist "ManimStudioPortable.bat"
@"
@echo off
setlocal
set MANIM_STUDIO_PORTABLE_ROOT=%~dp0
"%~dp0ManimStudioPortable.exe" %*
"@ | Set-Content -NoNewline -Path $LauncherBat

$ISCC = Get-Command iscc -ErrorAction SilentlyContinue
if ($ISCC) {
    Write-Host "Building installer with Inno Setup..."
    & $ISCC.Source `
      "/DAppDir=$PyInstallerDist" `
      "/DOutputDir=$WindowsDistDir" `
      "packaging\windows\manim-studio.iss"

    if (Test-Path $InstallerOutput) {
        Write-Host "Installer created: $InstallerOutput"
        exit 0
    }
}

Write-Warning "Inno Setup was not found or installer generation failed. Creating fallback zip archive."
$ZipOutput = Join-Path $WindowsDistDir "ManimStudioPortable.zip"
if (Test-Path $ZipOutput) {
    Remove-Item -Force $ZipOutput
}
Compress-Archive -Path "$PyInstallerDist\*" -DestinationPath $ZipOutput
Write-Host "Fallback artifact created: $ZipOutput"
