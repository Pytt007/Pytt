# Lance Pytt comme application bureau autonome (fenêtre sans barre d'adresse)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

$env:OLLAMA_MODELS = Join-Path $Root "models\ollama"
$env:HF_HOME = Join-Path $Root "models\hf"
$env:HF_HUB_DISABLE_SYMLINKS_WARNING = "1"
$env:CUDA_VISIBLE_DEVICES = "-1"
$env:OLLAMA_VULKAN = "0"
$env:OLLAMA_INTEL_GPU = "0"

# 1. Démarrer Ollama si besoin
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

# 2. Démarrer server.py si besoin
$pyttUp = $false
try { Invoke-RestMethod "http://127.0.0.1:4700/health" -TimeoutSec 2 | Out-Null; $pyttUp = $true } catch {}
if (-not $pyttUp) {
    Start-Process -FilePath "python" -ArgumentList "server.py" -WorkingDirectory $Root -WindowStyle Hidden
    for ($i = 0; $i -lt 45; $i++) {
        Start-Sleep -Seconds 1
        try {
            Invoke-RestMethod "http://127.0.0.1:4700/health" -TimeoutSec 1 | Out-Null
            $pyttUp = $true
            break
        } catch {}
    }
}

# 3. Ouvrir en mode fenêtre bureau autonome (Chrome / Edge --app)
$browsers = @(
    "$env:ProgramFiles\Google\Chrome\Application\chrome.exe",
    "$env:ProgramFiles(x86)\Google\Chrome\Application\chrome.exe",
    "$env:ProgramFiles(x86)\Microsoft\Edge\Application\msedge.exe",
    "$env:ProgramFiles\Microsoft\Edge\Application\msedge.exe"
)
$browserExe = $browsers | Where-Object { Test-Path $_ } | Select-Object -First 1
if ($browserExe) {
    Start-Process -FilePath $browserExe -ArgumentList "--app=http://127.0.0.1:4700", "--window-size=1360,860", "--autoplay-policy=no-user-gesture-required"
} else {
    Start-Process "http://127.0.0.1:4700"
}
