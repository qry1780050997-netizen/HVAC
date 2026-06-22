$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$pyExe = Join-Path $env:USERPROFILE ".cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
if (-not (Test-Path $pyExe)) {
    $cmd = Get-Command python -ErrorAction SilentlyContinue
    if ($cmd) {
        $pyExe = $cmd.Source
    }
}

if (-not (Test-Path $pyExe)) {
    Write-Host "Python 3 was not found. Please install Python 3 first."
    Read-Host "Press Enter to exit"
    exit 1
}

& $pyExe -c "import sys; raise SystemExit(0 if sys.version_info[0] >= 3 else 1)"
if ($LASTEXITCODE -ne 0) {
    Write-Host "Python 3 was not found. Please install Python 3 first."
    Read-Host "Press Enter to exit"
    exit 1
}

& $pyExe -c "import streamlit, requests, bs4, trafilatura, pypdf, readability, playwright, pytesseract" 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Host "Installing dependencies..."
    & $pyExe -m pip install -r requirements.txt
}

Write-Host "Starting HVAC app..."
& $pyExe -m streamlit run app.py --server.port 8506
