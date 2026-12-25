# Build Script: Pytt Standalone Bundle + Windows Installer (Pytt-Setup-1.0.0.exe)
# Usage: .\build_installer.ps1
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root
if (-not $env:PIP_CACHE_DIR) { $env:PIP_CACHE_DIR = Join-Path $Root ".cache\pip" }

Write-Host "=== 1/4 Vérification de PyInstaller ===" -ForegroundColor Cyan
$hasPyInstaller = $true
try { python -m PyInstaller --version | Out-Null } catch { $hasPyInstaller = $false }
if (-not $hasPyInstaller) {
    Write-Host "Installation de PyInstaller..." -ForegroundColor Yellow
    python -m pip install --upgrade pyinstaller
}

Write-Host "=== 2/4 Nettoyage des builds précédents ===" -ForegroundColor Cyan
foreach ($dir in @("build", "dist", "installer_out")) {
    $full = Join-Path $Root $dir
    if (Test-Path $full) { Remove-Item -Recurse -Force $full }
}

Write-Host "=== 3/4 Compilation PyInstaller (Pytt.exe + PyttCompanion.exe) ===" -ForegroundColor Cyan
python -m PyInstaller --clean --noconfirm (Join-Path $Root "pytt.spec")

$exePath = Join-Path $Root "dist\Pytt\Pytt.exe"
if (-not (Test-Path $exePath)) {
    Write-Error "Compilation échouée : $exePath introuvable."
    exit 1
}
Write-Host "  -> Bundle autonome prêt : $exePath" -ForegroundColor Green

Write-Host "=== 4/4 Compilation de l'installateur Inno Setup (Pytt-Setup-1.0.0.exe) ===" -ForegroundColor Cyan
$isccCandidates = @(
    "C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
    "C:\Program Files\Inno Setup 6\ISCC.exe",
    (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 6\ISCC.exe"),
    "D:\Applications\Inno Setup 6\ISCC.exe"
)
$iscc = $isccCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $iscc) {
    Write-Warning "Inno Setup 6 (ISCC.exe) n'est pas encore installé."
    Write-Host "Installez-le gratuitement avec : winget install JRSoftware.InnoSetup" -ForegroundColor Yellow
    Write-Host "Puis relancez : .\build_installer.ps1" -ForegroundColor Yellow
    Write-Host "En attendant, le dossier portable dist\Pytt\Pytt.exe est déjà utilisable tel quel !" -ForegroundColor Green
    exit 0
}

& $iscc (Join-Path $Root "pytt_setup.iss")
$setupExe = Get-ChildItem (Join-Path $Root "installer_out\Pytt-Setup-*.exe") | Select-Object -First 1
if ($setupExe) {
    $mb = [math]::Round($setupExe.Length / 1MB, 1)
    Write-Host "=== SUCCÈS ! Installateur prêt : $($setupExe.FullName) ($mb Mo) ===" -ForegroundColor Green
}
