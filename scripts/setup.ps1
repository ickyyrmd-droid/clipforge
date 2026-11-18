# ClipForge Studio - one-time / repair setup.
# Creates the Python environment, installs dependencies, fetches the face model and
# builds the frontend. Safe to re-run.
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root
$env:NEXT_TELEMETRY_DISABLED = "1"

function Step($msg) { Write-Host ""; Write-Host "==> $msg" -ForegroundColor Cyan }
function Fail($msg) { Write-Host ""; Write-Host "ERROR: $msg" -ForegroundColor Red; exit 1 }

# ---------------------------------------------------------------- FFmpeg
Step "Checking FFmpeg"
if (-not (Get-Command ffmpeg -ErrorAction SilentlyContinue) -or -not (Get-Command ffprobe -ErrorAction SilentlyContinue)) {
    Write-Host "FFmpeg was not found on PATH." -ForegroundColor Yellow
    if (Get-Command winget -ErrorAction SilentlyContinue) {
        $ans = Read-Host "Install FFmpeg now with 'winget install Gyan.FFmpeg'? [Y/n]"
        if ($ans -eq "" -or $ans -match "^[Yy]") {
            winget install --id Gyan.FFmpeg -e --accept-source-agreements --accept-package-agreements
            Write-Host "FFmpeg installed. Close this window and run start.bat again so PATH is refreshed." -ForegroundColor Green
            exit 2
        }
    }
    Fail "Install FFmpeg (https://www.gyan.dev/ffmpeg/builds/ or 'winget install Gyan.FFmpeg') and re-run."
}
Write-Host ("  " + (ffmpeg -hide_banner -version | Select-Object -First 1))

# ---------------------------------------------------------------- Python
Step "Checking Python"
$py = $null
foreach ($cand in @("py -3.14", "py -3.13", "py -3.12", "py -3.11", "py -3", "python")) {
    try {
        $parts = $cand.Split(" ")
        $v = & $parts[0] $parts[1..($parts.Length - 1)] -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>$null
        if ($LASTEXITCODE -eq 0 -and $v -match "^3\.(1[0-9])$") { $py = $parts; break }
    } catch { }
}
if (-not $py) { Fail "Python 3.10+ is required. Install it from https://www.python.org/downloads/ and re-run." }
Write-Host "  Using $($py -join ' ') (Python $v)"

$venvPy = Join-Path $Root "backend\.venv\Scripts\python.exe"
if (-not (Test-Path $venvPy)) {
    Step "Creating virtual environment"
    & $py[0] $py[1..($py.Length - 1)] -m venv (Join-Path $Root "backend\.venv")
}
Step "Installing backend dependencies (first run downloads ~300 MB)"
& $venvPy -m pip install --upgrade pip --disable-pip-version-check -q
& $venvPy -m pip install -r backend\requirements.txt --disable-pip-version-check
if ($LASTEXITCODE -ne 0) { Fail "pip install failed" }

if (Get-Command nvidia-smi -ErrorAction SilentlyContinue) {
    Step "NVIDIA GPU found - installing CUDA runtime libraries for GPU transcription (~800 MB)"
    & $venvPy -m pip install -r backend\requirements-gpu.txt --disable-pip-version-check
    if ($LASTEXITCODE -ne 0) { Write-Host "  GPU libraries failed to install - transcription will use the CPU." -ForegroundColor Yellow }
} else {
    Write-Host "  No NVIDIA GPU detected - transcription will run on the CPU."
}

# ---------------------------------------------------------------- face model
$yunet = Join-Path $Root "backend\assets\face_detection_yunet_2023mar.onnx"
if (-not (Test-Path $yunet)) {
    Step "Downloading YuNet face detector (OpenCV Zoo, MIT license, 230 KB)"
    New-Item -ItemType Directory -Force (Split-Path $yunet) | Out-Null
    try {
        Invoke-WebRequest -UseBasicParsing -Uri "https://huggingface.co/opencv/face_detection_yunet/resolve/main/face_detection_yunet_2023mar.onnx" -OutFile $yunet
    } catch {
        Write-Host "  Could not download YuNet - falling back to OpenCV's built-in Haar cascade." -ForegroundColor Yellow
    }
}

# ---------------------------------------------------------------- Node / frontend
Step "Checking Node.js"
if (-not (Get-Command node -ErrorAction SilentlyContinue)) { Fail "Node.js 20+ is required. Install it from https://nodejs.org/ and re-run." }
Write-Host ("  Node " + (node --version))

Step "Installing frontend dependencies"
Push-Location frontend
try {
    npm install --no-fund --no-audit
    if ($LASTEXITCODE -ne 0) { Fail "npm install failed" }
    npx next telemetry disable | Out-Null
    Step "Building the frontend"
    npx next build
    if ($LASTEXITCODE -ne 0) { Fail "Frontend build failed" }
} finally { Pop-Location }

Step "Setup complete"
Write-Host "Run start.bat to launch ClipForge Studio." -ForegroundColor Green
