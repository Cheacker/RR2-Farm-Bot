# Build and run

## Control panel from source

Double-click `start.bat` (installs uv and Tesseract on the first run), or:

```powershell
uv sync
uv run python app.py
```

## Packaged app (what users download)

Needs Tesseract OCR in `C:\Program Files\Tesseract-OCR` (it is copied into the app).

```powershell
.\build.ps1
```

Output: `dist\RR2Bot\RR2Bot.exe` (run it directly) and `dist\RR2Bot-windows.zip`.

## Release

Bump `version` in `pyproject.toml`, finish its section in `CHANGELOG.md`, commit, then:

```powershell
git tag vX.Y.Z
git push origin master master:main vX.Y.Z
```

GitHub Actions (`.github/workflows/release.yml`) builds the zip and publishes it as a release.

## Command line (developers)

```powershell
uv run python supervisor.py --trophy-filter 600 --gold 1000000   # supervised run, same options as the panel
```
