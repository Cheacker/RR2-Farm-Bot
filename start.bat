@echo off
rem RR2 Farm Bot from source: installs what it needs on the first run, then opens the control panel.
cd /d "%~dp0"

where uv >nul 2>nul
if errorlevel 1 (
    echo Installing uv, the Python manager...
    powershell -NoProfile -ExecutionPolicy Bypass -Command "irm https://astral.sh/uv/install.ps1 | iex"
)
set "PATH=%USERPROFILE%\.local\bin;%PATH%"

if not exist "C:\Program Files\Tesseract-OCR\tesseract.exe" (
    echo Installing Tesseract OCR...
    winget install -e --id UB-Mannheim.TesseractOCR --accept-source-agreements --accept-package-agreements
)

echo Preparing Python packages (the first run takes a minute)...
uv sync
if errorlevel 1 (
    pause
    exit /b 1
)
start "" ".venv\Scripts\pythonw.exe" app.py
