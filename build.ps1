# Builds the Windows app: dist\RR2Bot\RR2Bot.exe and dist\RR2Bot-v<version>-windows.zip.
# Needs uv and Tesseract OCR (copied into the app so users don't install it).
param([string]$TesseractDir = "C:\Program Files\Tesseract-OCR")
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

if (-not (Test-Path "$TesseractDir\tesseract.exe")) { throw "Tesseract not found in $TesseractDir" }
$version = (Select-String -Path pyproject.toml -Pattern '^version = "(.+)"').Matches[0].Groups[1].Value

uv sync
uv run pyinstaller --noconfirm --clean --onedir --console --name RR2Bot `
    --paths src --collect-data customtkinter app.py
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }

$app = "dist\RR2Bot"
Copy-Item En_Templates "$app\En_Templates" -Recurse -Force
New-Item -ItemType Directory -Force "$app\tesseract\tessdata" | Out-Null
Copy-Item "$TesseractDir\tesseract.exe", "$TesseractDir\*.dll" "$app\tesseract" -Force
Copy-Item "$TesseractDir\doc" "$app\tesseract\doc" -Recurse -Force    # Tesseract's license (Apache 2.0)
Copy-Item "$TesseractDir\tessdata\eng.traineddata" "$app\tesseract\tessdata" -Force
Copy-Item LICENSE "$app\LICENSE.txt" -Force

$zip = "dist\RR2Bot-v$version-windows.zip"
if (Test-Path $zip) { Remove-Item $zip }
Compress-Archive -Path $app -DestinationPath $zip
Write-Host "Built $app\RR2Bot.exe and $zip"
