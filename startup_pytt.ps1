# Démarrage automatique silencieux de Pytt à l'ouverture de session Windows
# Lance Ollama (modèles sur D:), server.py (galaxie + auto-sync) et le logo flottant Pytt Companion
$ErrorActionPreference = "SilentlyContinue"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

$env:OLLAMA_MODELS = Join-Path $Root "models\ollama"
$env:HF_HOME = Join-Path $Root "models\hf"
$env:HF_HUB_DISABLE_SYMLINKS_WARNING = "1"
$env:CUDA_VISIBLE_DEVICES = "-1"
$env:OLLAMA_VULKAN = "0"
$env:OLLAMA_INTEL_GPU = "0"

# 1. Ollama local sur D:
$ollamaUp = $false
try { Invoke-RestMethod "http://127.0.0.1:11434/api/tags" -TimeoutSec 2 | Out-Null; $ollamaUp = $true } catch {}
if (-not $ollamaUp) {
    $candidates = @("D:\Applications\Ollama\ollama.exe", (Join-Path $env:LOCALAPPDATA "Programs\Ollama\ollama.exe"))
    $ollamaExe = $candidates | Where-Object { Test-Path $_ } | Select-Object -First 1
    if ($ollamaExe) {
        Start-Process -FilePath $ollamaExe -ArgumentList "serve" -WindowStyle Hidden
        Start-Sleep -Seconds 3
    }
}

$pythonw = (Get-Command pythonw -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source)
if (-not $pythonw) { $pythonw = (Get-Command python -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source) }

# 2. Serveur Pytt en arrière-plan (sans fenêtre console)
$pyttUp = $false
try { Invoke-RestMethod "http://127.0.0.1:4700/health" -TimeoutSec 2 | Out-Null; $pyttUp = $true } catch {}
if (-not $pyttUp -and $pythonw) {
    Start-Process -FilePath $pythonw -ArgumentList "server.py" -WorkingDirectory $Root -WindowStyle Hidden
}

# 3. Logo flottant natif Pytt (clic gauche = ouvre Pytt, Ctrl+Espace = mini-barre)
$compUp = $false
try { Invoke-RestMethod "http://127.0.0.1:4701/status" -TimeoutSec 2 | Out-Null; $compUp = $true } catch {}
if (-not $compUp -and $pythonw) {
    Start-Process -FilePath $pythonw -ArgumentList "companion.py" -WorkingDirectory $Root -WindowStyle Hidden
}
