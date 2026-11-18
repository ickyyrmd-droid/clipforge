# ClipForge Studio launcher: checks dependencies, starts backend + frontend (no duplicates),
# waits until both are healthy and opens http://localhost:3000.
param([switch]$NoBrowser)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root
$env:NEXT_TELEMETRY_DISABLED = "1"
$Host.UI.RawUI.WindowTitle = "ClipForge Studio"

$ApiPort = 8000
$UiPort = 3000
$venvPy = Join-Path $Root "backend\.venv\Scripts\python.exe"
$buildId = Join-Path $Root "frontend\.next\BUILD_ID"

function Info($m) { Write-Host "  $m" }
function Ok($m) { Write-Host "  [ok] $m" -ForegroundColor Green }
function Warn($m) { Write-Host "  [!] $m" -ForegroundColor Yellow }

function Test-Url($url) {
    try { $r = Invoke-WebRequest -UseBasicParsing -Uri $url -TimeoutSec 2; return $r.StatusCode -lt 500 } catch { return $false }
}
function Test-Port($port) {
    try { return [bool](Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction Stop) } catch { return $false }
}

Write-Host ""
Write-Host "  ClipForge Studio" -ForegroundColor White
Write-Host "  Local AI video clipping - runs only on this computer" -ForegroundColor DarkGray
Write-Host ""

# ---------------------------------------------------------------- dependencies
if (-not (Get-Command ffmpeg -ErrorAction SilentlyContinue)) {
    Warn "FFmpeg is not on PATH."
}
if (-not (Test-Path $venvPy) -or -not (Test-Path "frontend\node_modules") -or -not (Test-Path $buildId)) {
    Warn "First run (or incomplete install) - running setup..."
    & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot "setup.ps1")
    if ($LASTEXITCODE -ne 0) { Write-Host "Setup did not finish. Fix the error above and run start.bat again." -ForegroundColor Red; exit 1 }
}
if (-not (Get-Command ffmpeg -ErrorAction SilentlyContinue)) {
    Write-Host "FFmpeg is required. Run: winget install Gyan.FFmpeg   (then restart this window)" -ForegroundColor Red
    exit 1
}
Ok "Dependencies present"

# Rebuild the UI if its sources changed since the last build.
$built = (Get-Item $buildId).LastWriteTime
$newer = Get-ChildItem -Recurse -File "frontend\src", "frontend\next.config.ts", "frontend\package.json" -ErrorAction SilentlyContinue |
    Where-Object { $_.LastWriteTime -gt $built } | Select-Object -First 1
if ($newer -and -not (Test-Port $UiPort)) {
    Info "Frontend sources changed - rebuilding..."
    Push-Location frontend; npx next build | Out-Host; Pop-Location
}

# ---------------------------------------------------------------- backend
if (Test-Url "http://127.0.0.1:$ApiPort/api/health") {
    Ok "Backend already running on 127.0.0.1:$ApiPort (reusing it)"
} elseif (Test-Port $ApiPort) {
    Write-Host "Port $ApiPort is used by another program. Close it and try again." -ForegroundColor Red; exit 1
} else {
    Info "Starting backend (FastAPI on 127.0.0.1:$ApiPort)..."
    Start-Process -FilePath "cmd.exe" -WorkingDirectory (Join-Path $Root "backend") -WindowStyle Minimized `
        -ArgumentList "/k", "title ClipForge API (close to stop) && `"$venvPy`" run.py"
}

# ---------------------------------------------------------------- frontend
if (Test-Url "http://127.0.0.1:$UiPort/") {
    Ok "Frontend already running on port $UiPort (reusing it)"
} elseif (Test-Port $UiPort) {
    Write-Host "Port $UiPort is used by another program. Close it and try again." -ForegroundColor Red; exit 1
} else {
    Info "Starting frontend (Next.js on 127.0.0.1:$UiPort)..."
    Start-Process -FilePath "cmd.exe" -WorkingDirectory (Join-Path $Root "frontend") -WindowStyle Minimized `
        -ArgumentList "/k", "title ClipForge UI (close to stop) && set NEXT_TELEMETRY_DISABLED=1 && npx next start -H 127.0.0.1 -p $UiPort"
}

# ---------------------------------------------------------------- wait
$deadline = (Get-Date).AddSeconds(90)
$apiOk = $false; $uiOk = $false
while ((Get-Date) -lt $deadline -and -not ($apiOk -and $uiOk)) {
    if (-not $apiOk) { $apiOk = Test-Url "http://127.0.0.1:$ApiPort/api/health"; if ($apiOk) { Ok "Backend ready" } }
    if (-not $uiOk) { $uiOk = Test-Url "http://127.0.0.1:$UiPort/"; if ($uiOk) { Ok "Frontend ready" } }
    if (-not ($apiOk -and $uiOk)) { Start-Sleep -Milliseconds 700 }
}
if (-not $apiOk) { Warn "Backend did not respond - check the 'ClipForge API' window for errors." }
if (-not $uiOk) { Warn "Frontend did not respond - check the 'ClipForge UI' window for errors." }

if ($apiOk -and $uiOk) {
    try {
        $sys = Invoke-RestMethod -Uri "http://127.0.0.1:$ApiPort/api/system" -TimeoutSec 30
        $gpu = if ($sys.cuda.available) { "GPU: $($sys.gpus[0].name) (CUDA)" } else { "CPU mode" }
        Info "$($sys.cpu.name) | $($sys.ram.total_gb) GB RAM | $gpu | encoder: $($sys.recommended.video_encoder)"
    } catch { }
    if (-not $NoBrowser) { Start-Process "http://localhost:$UiPort" }
    Write-Host ""
    Write-Host "  ClipForge Studio is running at http://localhost:$UiPort" -ForegroundColor Green
    Write-Host "  Logs are in the minimized 'ClipForge API' and 'ClipForge UI' windows." -ForegroundColor DarkGray
    Write-Host "  Run stop.bat (or close those windows) to shut it down." -ForegroundColor DarkGray
}
