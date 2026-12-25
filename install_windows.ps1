# Installation & mise en place propre de Pytt sur un PC Windows
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

Write-Host "=== Installation de Pytt (Windows) ===" -ForegroundColor Cyan

# 1. Vérifier Python
$py = Get-Command python -ErrorAction SilentlyContinue
if (-not $py) {
    Write-Error "Python 3.10+ est requis. Installez Python depuis https://www.python.org/ puis relancez ce script."
    exit 1
}
python --version

# 2. Installer les dépendances Python
Write-Host "[1/4] Installation des dépendances Python (requirements.txt)..." -ForegroundColor Yellow
python -m pip install --upgrade pip | Out-Null
python -m pip install -r (Join-Path $Root "requirements.txt")

# 3. Initialiser config.json et les dossiers locaux privés
Write-Host "[2/4] Initialisation de la configuration et des dossiers locaux..." -ForegroundColor Yellow
$cfg = Join-Path $Root "config.json"
$cfgExample = Join-Path $Root "config.example.json"
if (-not (Test-Path $cfg) -and (Test-Path $cfgExample)) {
    Copy-Item $cfgExample $cfg
    Write-Host "  -> config.json créé à partir de config.example.json"
}
foreach ($dir in @("notes", "data", "models\ollama", "models\hf", "models\piper", ".cache")) {
    $full = Join-Path $Root $dir
    if (-not (Test-Path $full)) { New-Item -ItemType Directory -Path $full -Force | Out-Null }
}

# 4. Créer les raccourcis Bureau (Pytt + Pytt Companion)
Write-Host "[3/4] Création des raccourcis Bureau..." -ForegroundColor Yellow
try {
    $ws = New-Object -ComObject WScript.Shell
    $desktop = [Environment]::GetFolderPath("Desktop")
    $ico = Join-Path $Root "viewer\pytt.ico"

    $sc1 = $ws.CreateShortcut((Join-Path $desktop "Pytt.lnk"))
    $sc1.TargetPath = "powershell.exe"
    $sc1.Arguments = "-ExecutionPolicy Bypass -WindowStyle Hidden -File `"$Root\launch_pytt_app.ps1`""
    $sc1.WorkingDirectory = $Root
    if (Test-Path $ico) { $sc1.IconLocation = $ico }
    $sc1.Save()

    $sc2 = $ws.CreateShortcut((Join-Path $desktop "Pytt Companion.lnk"))
    $sc2.TargetPath = "powershell.exe"
    $sc2.Arguments = "-ExecutionPolicy Bypass -WindowStyle Hidden -File `"$Root\launch_pytt_companion.ps1`""
    $sc2.WorkingDirectory = $Root
    if (Test-Path $ico) { $sc2.IconLocation = $ico }
    $sc2.Save()
    Write-Host "  -> Raccourcis Bureau créés : Pytt.lnk et Pytt Companion.lnk"
} catch {
    Write-Warning "Impossible de créer les raccourcis Bureau automatiquement : $_"
}

Write-Host "[4/4] Terminé !" -ForegroundColor Green
Write-Host "  1. Lancez Pytt avec : .\start_pytt.ps1 (ou le raccourci Bureau Pytt)"
Write-Host "  2. Ouvrez http://127.0.0.1:4700 puis Paramètres -> Clés API pour ajouter Groq / Fish Audio si souhaité."
Write-Host "  3. Pour le mode 100 % hors-ligne, installez Ollama et exécutez : ollama pull qwen2.5:1.5b"
