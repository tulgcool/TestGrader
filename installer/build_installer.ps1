<#
.SYNOPSIS
    One-command Windows build for TestGrader: PyInstaller bundle -> WebView2
    bootstrapper -> Inno Setup installer (.exe).

.DESCRIPTION
    Run this on a Windows 10/11 machine (PyInstaller and Inno Setup are NOT
    cross-compilers, so the installer must be built on Windows). It will:
      1. Create/refresh a .venv and install requirements.
      2. Build the app with PyInstaller (dist\TestGrader\).
      3. Download the Microsoft Edge WebView2 Evergreen bootstrapper into
         installer\redist\ (skipped if already present or -SkipWebView2).
      4. Compile installer\testgrader.iss with Inno Setup's ISCC.exe.

    Output: installer\Output\TestGrader-Setup-<version>.exe

.PARAMETER SkipBuild
    Reuse an existing dist\TestGrader\ instead of re-running PyInstaller.

.PARAMETER SkipWebView2
    Do not download/bundle WebView2. The app then relies on the browser fallback
    on machines that lack the runtime (fine on Windows 11).

.PARAMETER Iscc
    Full path to ISCC.exe if it is not auto-detected.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File installer\build_installer.ps1
#>
[CmdletBinding()]
param(
    [switch]$SkipBuild,
    [switch]$SkipWebView2,
    [string]$Iscc
)

$ErrorActionPreference = "Stop"

# --- Resolve key paths -------------------------------------------------------
$InstallerDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$Root         = Split-Path -Parent $InstallerDir          # the TestGrader\ dir
$Venv         = Join-Path $Root ".venv"
$VenvPy       = Join-Path $Venv "Scripts\python.exe"
$DistDir      = Join-Path $Root "dist\TestGrader"
$RedistDir    = Join-Path $InstallerDir "redist"
$WebView2Exe  = Join-Path $RedistDir "MicrosoftEdgeWebview2Setup.exe"
$Iss          = Join-Path $InstallerDir "testgrader.iss"

# Version from app/version.py (single source of truth shared with the .deb build).
$verMatch = Select-String -Path (Join-Path $Root "app\version.py") `
    -Pattern '__version__\s*=\s*"([^"]+)"' -ErrorAction SilentlyContinue
$Version  = if ($verMatch) { $verMatch.Matches[0].Groups[1].Value } else { "1.0.0" }

function Info($m) { Write-Host "==> $m" -ForegroundColor Cyan }

Push-Location $Root
try {
    # --- 1. venv + dependencies ---------------------------------------------
    if (-not (Test-Path $VenvPy)) {
        Info "Creating virtual environment (.venv)"
        py -3 -m venv $Venv
    }
    Info "Installing Python dependencies"
    & $VenvPy -m pip install --upgrade pip | Out-Host
    if ($LASTEXITCODE -ne 0) { throw "pip upgrade failed (exit $LASTEXITCODE)." }
    & $VenvPy -m pip install -r (Join-Path $Root "requirements.txt") | Out-Host
    if ($LASTEXITCODE -ne 0) { throw "pip install -r requirements.txt failed (exit $LASTEXITCODE)." }

    # --- 2. PyInstaller build ------------------------------------------------
    if ($SkipBuild -and (Test-Path $DistDir)) {
        Info "Skipping PyInstaller (reusing $DistDir)"
    } else {
        Info "Building app with PyInstaller"
        if (Test-Path (Join-Path $Root "build")) { Remove-Item (Join-Path $Root "build") -Recurse -Force }
        if (Test-Path $DistDir) { Remove-Item $DistDir -Recurse -Force }
        & $VenvPy -m PyInstaller (Join-Path $Root "testgrader.spec") --noconfirm | Out-Host
        if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed (exit $LASTEXITCODE)." }
    }
    if (-not (Test-Path (Join-Path $DistDir "TestGrader.exe"))) {
        throw "PyInstaller output not found at $DistDir\TestGrader.exe"
    }

    # --- 3. WebView2 bootstrapper -------------------------------------------
    if ($SkipWebView2) {
        Info "Skipping WebView2 bundling (-SkipWebView2)"
    } else {
        New-Item -ItemType Directory -Force -Path $RedistDir | Out-Null
        if (Test-Path $WebView2Exe) {
            Info "WebView2 bootstrapper already present"
        } else {
            Info "Downloading WebView2 Evergreen bootstrapper"
            # Official Microsoft permalink for the Evergreen bootstrapper.
            $url = "https://go.microsoft.com/fwlink/p/?LinkId=2124703"
            Invoke-WebRequest -Uri $url -OutFile $WebView2Exe -UseBasicParsing
        }
    }

    # --- 4. Compile the installer with Inno Setup ---------------------------
    if (-not $Iscc) {
        $candidates = @(
            "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
            "${env:ProgramFiles}\Inno Setup 6\ISCC.exe"
        )
        $Iscc = $candidates | Where-Object { Test-Path $_ } | Select-Object -First 1
        if (-not $Iscc) {
            $cmd = Get-Command ISCC.exe -ErrorAction SilentlyContinue
            if ($cmd) { $Iscc = $cmd.Source }
        }
    }
    if (-not $Iscc -or -not (Test-Path $Iscc)) {
        throw "ISCC.exe (Inno Setup 6) not found. Install from https://jrsoftware.org/isdl.php or pass -Iscc <path>."
    }

    # If WebView2 was skipped, define a flag so the .iss can stay compilable
    # even without the redist file present.
    # Pass the path bare — PowerShell quotes native-command arguments itself.
    # Wrapping it in literal quotes makes ISCC see them as part of the filename
    # ("The filename, directory name, or volume label syntax is incorrect").
    $isccArgs = @($Iss, "/DMyAppVersion=$Version")
    if ($SkipWebView2 -or -not (Test-Path $WebView2Exe)) {
        Info "Building installer WITHOUT bundled WebView2"
        $isccArgs += "/DNO_WEBVIEW2=1"
    }

    Info "Compiling installer with Inno Setup"
    & $Iscc @isccArgs | Out-Host
    if ($LASTEXITCODE -ne 0) {
        throw "Inno Setup (ISCC) failed with exit code $LASTEXITCODE."
    }

    $out = Get-ChildItem (Join-Path $InstallerDir "Output") -Filter "TestGrader-Setup-*.exe" -ErrorAction SilentlyContinue |
           Sort-Object LastWriteTime -Descending | Select-Object -First 1
    if ($out) {
        Write-Host ""
        Info "Done. Installer: $($out.FullName)"
        $hash = (Get-FileHash -Algorithm SHA256 $out.FullName).Hash.ToLower()
        Info "SHA-256 (for the windows asset in your update manifest): $hash"
    } else {
        throw "Inno Setup did not produce an installer in installer\Output\."
    }
}
finally {
    Pop-Location
}
