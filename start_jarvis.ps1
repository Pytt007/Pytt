# Lance Pytt 100 % en local (Ollama + Serveur Pytt + Navigateur)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

$env:OLLAMA_MODELS = Join-Path $Root "models\ollama"
$env:HF_HOME = Join-Path $Root "models\hf"
$env:HF_HUB_DISABLE_SYMLINKS_WARNING = "1"
# Évite le débordement VRAM sur GPU 2 Go (GTX 960M) / mémoire partagée Intel HD
$env:CUDA_VISIBLE_DEVICES = "-1"
$env:OLLAMA_VULKAN = "0"
$env:OLLAMA_INTEL_GPU = "0"

# Démarrer Ollama s'il ne répond pas encore
$ollamaUp = $false
try {
    Invoke-RestMethod "http://127.0.0.1:11434/api/tags" -TimeoutSec 2 | Out-Null
    $ollamaUp = $true
} catch {}

if (-not $ollamaUp) {
    $candidates = @(
        "D:\Applications\Ollama\ollama.exe",
        (Join-Path $env:LOCALAPPDATA "Programs\Ollama\ollama.exe")
    )
    $ollamaExe = $candidates | Where-Object { Test-Path $_ } | Select-Object -First 1
    if (-not $ollamaExe) {
        $cmd = Get-Command ollama -ErrorAction SilentlyContinue
        if ($cmd) { $ollamaExe = $cmd.Source }
    }
    if ($ollamaExe -and (Test-Path $ollamaExe)) {
        Write-Host "Démarrage d'Ollama (modèles dans $env:OLLAMA_MODELS)..." -ForegroundColor Cyan
        Start-Process -FilePath $ollamaExe -ArgumentList "serve" -WindowStyle Hidden
        Start-Sleep -Seconds 3
    } else {
        Write-Warning "Ollama introuvable. Installez-le depuis https://ollama.com/download"
    }
}

Write-Host "Lancement de Pytt sur http://127.0.0.1:4700 ..." -ForegroundColor Green
Write-Host "(Astuce : ouvrez http://127.0.0.1:4700/?mute=1 pour un onglet silencieux)" -ForegroundColor DarkGray
python server.py
