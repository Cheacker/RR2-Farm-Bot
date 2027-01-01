# Builds the Windows app: dist\RR2Bot\RR2Bot.exe, dist\RR2Bot-windows.zip and
# dist\RR2Bot-Setup.exe (the installer, needs Inno Setup 6: winget install JRSoftware.InnoSetup).
# -Out other_folder: build there instead, for when the app in dist is running.
# Needs uv and Tesseract OCR (copied into the app so users don't install it).
param([string]$TesseractDir = "C:\Program Files\Tesseract-OCR", [string]$Out = "dist")
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

if (-not (Test-Path "$TesseractDir\tesseract.exe")) { throw "Tesseract not found in $TesseractDir" }

# PyInstaller empties the folder first: with the app open that would leave it broken
$exe = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot "$Out\RR2Bot\RR2Bot.exe"))
if (Get-Process RR2Bot -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq $exe }) {
    throw "RR2Bot is open from $Out. Close it, or build into another folder with -Out"
}

uv sync
uv run pyinstaller --noconfirm --clean --onedir --console --name RR2Bot `
    --distpath $Out --icon docs\app.ico --paths src --add-data "pyproject.toml;." --add-data "docs\icon.png;docs" --collect-submodules winrt --collect-data customtkinter --collect-all openvino app.py
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }

$app = "$Out\RR2Bot"
Copy-Item En_Templates "$app\En_Templates" -Recurse -Force
New-Item -ItemType Directory -Force "$app\models" | Out-Null
Copy-Item models\treasure.xml, models\treasure.bin, models\gem.npz "$app\models" -Force
# OpenVINO only has to run the treasure model on the graphics card or the processor: leave out the rest (170 MB)
$ov = "$app\_internal\openvino"
Remove-Item "$ov\libs\*.lib", "$ov\libs\*npu*", "$ov\include", "$ov\cmake" -Recurse -Force -ErrorAction SilentlyContinue
foreach ($f in "onnx", "tensorflow", "tensorflow_lite", "pytorch", "gguf", "paddle", "jax") {
    Remove-Item "$ov\libs\openvino_${f}_frontend.dll" -Force -ErrorAction SilentlyContinue
}
New-Item -ItemType Directory -Force "$app\tesseract\tessdata" | Out-Null
Copy-Item "$TesseractDir\tesseract.exe", "$TesseractDir\*.dll" "$app\tesseract" -Force
Copy-Item "$TesseractDir\doc" "$app\tesseract\doc" -Recurse -Force    # Tesseract's license (Apache 2.0)
Copy-Item "$TesseractDir\tessdata\eng.traineddata" "$app\tesseract\tessdata" -Force
Copy-Item LICENSE "$app\LICENSE.txt" -Force
Copy-Item NOTICE "$app\NOTICE.txt" -Force

$zip = "$Out\RR2Bot-windows.zip"     # fixed name: the README links straight to it
if (Test-Path $zip) { Remove-Item $zip }
Compress-Archive -Path $app -DestinationPath $zip
Write-Host "Built $app\RR2Bot.exe and $zip"

$iscc = "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe", "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
    "$env:ProgramFiles\Inno Setup 6\ISCC.exe" | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $iscc) { throw "No installer built: Inno Setup 6 not found" }
$version = [regex]::Match((Get-Content pyproject.toml -Raw), '(?m)^version = "(.+?)"').Groups[1].Value
$full = (Resolve-Path $Out).Path
& $iscc /Qp "/DVersion=$version" "/DAppDir=$full\RR2Bot" "/O$full" installer.iss
if ($LASTEXITCODE -ne 0) { throw "Inno Setup failed" }
Write-Host "Built $Out\RR2Bot-Setup.exe"
