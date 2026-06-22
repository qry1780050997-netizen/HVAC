@echo off
setlocal
cd /d "%~dp0"

set "PYEXE=%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
if not exist "%PYEXE%" (
  echo Python runtime not found.
  echo Expected: %PYEXE%
  pause
  exit /b 1
)

powershell -NoProfile -Command "if (Get-NetTCPConnection -LocalPort 8506 -State Listen -ErrorAction SilentlyContinue) { Start-Process 'http://localhost:8506'; exit 0 } else { exit 1 }"
if not errorlevel 1 (
  echo HVAC app is already running at http://localhost:8506
  ping -n 4 127.0.0.1 >nul
  exit /b 0
)

"%PYEXE%" -c "import sys; raise SystemExit(0 if sys.version_info[0] >= 3 else 1)" >nul 2>nul
if errorlevel 1 (
  echo Python 3 was not found.
  pause
  exit /b 1
)

"%PYEXE%" -c "import streamlit, requests, bs4, trafilatura, pypdf, readability, playwright, pytesseract" >nul 2>nul
if errorlevel 1 (
  echo Installing dependencies...
  "%PYEXE%" -m pip install -r requirements.txt
  if errorlevel 1 (
    echo Dependency installation failed.
    pause
    exit /b 1
  )
)

echo Starting HVAC app at http://localhost:8506
"%PYEXE%" -m streamlit run app.py --server.port 8506
pause
