# Royal Revolt 2 Farm Bot

ADB-based farm bot for Royal Revolt 2 on LDPlayer 9. The user speaks Turkish (reply in the prompt's language).
Users run it from a control panel app (`app.py` → `src/gui.py`), released as a zip by GitHub Actions.
Vision: OpenCV `TM_CCOEFF_NORMED` template matching (per region) + Tesseract OCR (numbers/names only).
Details: `HANDOVER.md` (read the relevant section before touching an area). Plan: `YOL_HARITASI.md`.
Build/run steps: `BUILD.md`.

## Commands

`tools/` and `src/treasure_vision.py` are developer tools: local only, gitignored, never commit them (user, 2026-12-19).

```powershell
uv sync
uv run python app.py                                             # control panel (users: start.bat or RR2Bot.exe)
.\build.ps1                                                      # packaged app -> dist\RR2Bot\RR2Bot.exe + zip + installer
uv run python supervisor.py --trophy-filter 600 --gold 1000000   # supervised, for 24h+ runs
uv run python src/bot.py --trophy-filter 600                     # one-off run
uv run python src/bot.py --mode treasure                         # treasure mode (favorites, detours)
uv run python tools/report.py --hours 24                         # run summary (logs/)
uv run python tools/check_regions.py fail_debug dev_tools/atlas_2026-11-21   # region check (no emulator)
uv run python tools/treasure_label.py                            # mark treasures on logs/treasure_frames
uv run python tools/treasure_grid.py                             # review labeled frames 16 per page
uv run python tools/treasure_dataset.py                          # crops from the marks -> dataset/treasure/
uv run tools/treasure_classify.py                                # quick crop classifier check (CPU, ~11 min)
uv run tools/treasure_yolo.py prepare | train | eval             # full-frame detector (CPU; on Colab: HANDOVER.md 5b)
uv run tools/treasure_yolo.py eval --weights dataset/colab/models/s960.pt   # score the current best model
```

Options: `--port 5555`, `--ld-index 0`, `--ldconsole`, `--trophy-filter 600` (400-4000),
`--gold 1000000` (melt/sell threshold, 100k-27M), `--storage 28000000`, `--drop-trophies drop_yes|drop_no`, `--drop-to 1000`, `--capture-inactives`,
`--mode treasure`, `--treasure-max-trophies 2000`, `--gems-only`, `--farm-gear 3`, `--treasure-gear 2` (1-5), `--save-frames`.

## Environment

- LDPlayer: `D:\LDPlayer\LDPlayer9\ldconsole.exe`, ADB `127.0.0.1:5555` (`emulator-5554` also shows up briefly).
- Game package `com.flaregames.rrtournament`, version 12.11.0 (2026-12-25; templates made on 12.9.0). Device language `en-US` only.
- Resolution fixed at 1600x900: every template and coordinate assumes it.
- Python via `uv` (old `venv/` still around).

## Layout

```
app.py                  entry point: control panel, or --supervisor / --bot (used by the packaged exe)
src/gui.py              control panel (CustomTkinter): mode, limits, Start/Stop, live log, stats
src/themes.py           the panel's five themes (colors, fonts, edge shapes)
src/widgets.py          painted cards, buttons, drop-downs, theme picker (Pillow)
src/glass.py            light and see-through cards of the Studio theme (paints the whole window as one picture)
src/paths.py            ROOT (repo or exe folder), LOCK_DIR, bundled Tesseract, child command lines
src/updates.py          looks for a newer release on GitHub, its notes from CHANGELOG.md, Windows notification
src/stats.py            gold / pearls the bot earned, in total and per hour
src/bot.py              RR2Bot: state machine, interrupts, logs
src/treasure.py         treasure mode: favorites, PathFollower, TreasureSeeker (detours), TreasureMap (goes back), FrameRecorder, treasures.csv
src/treasure_detect.py  finds treasures in a match frame, tells gems from the rest (models/: treasure.xml/.bin, gem.npz)
src/rewards.py          reads the Hidden Treasures list of the result screen
src/treasure_log.py     treasures.csv, treasure_items.csv: written by the bot, shown by the panel; "ran dry" rule
src/treasure_vision.py  treasure detection helpers (glow map, HUD mask, crop, camera shift, beam tracks)
src/ads.py              finds the close / skip icon of a video ad
src/controller.py       ADB (every shell call has a timeout), real-finger touch()
src/ldplayer_setup.py   1600x900 and ADB in LDPlayer's settings file, while the instance is closed
src/vision.py           DEFAULT_REGIONS, find_template(region=None|FULL|box), OCR
src/player_db.py        player_data.json (active 15 min / permanently unattackable)
src/instance_lock.py    one supervisor / one bot at a time (%LOCALAPPDATA%\RR2FarmBot\*.lock, freed on exit)
supervisor.py           starts the bot, watches heartbeat, restarts on crash/hang
tools/                  (local only) report.py, check_regions.py, treasure_*.py, recrop.py / get_coords.py / crop_from_file.py
start.bat, build.ps1    one-click run from source; app build (also run by .github/workflows/release.yml)
installer.iss           Inno Setup script of RR2Bot-Setup.exe (called by build.ps1)
training/               train_treasure.py: how the shipped treasure model was trained (the only published training script)
En_Templates/           templates (.png)
logs/                   bot_*.log, matches.csv, events.csv, treasures.csv, treasure_items.csv, treasure_frames/, heartbeat.txt (gitignored)
dataset/                generated crops (gitignored)
fail_debug/, dev_tools/ local only; dev_tools/atlas_2026-11-21 has player names, never committed
```

## State flow

`HOME -> TROPHY_MENU -> FILTERED_RANKS -> ATTACK_PREP -> GAME_LOAD -> IN_GAME -> CHAMBER_OF_FORTUNE -> HOME`
(active opponent: GAME_LOAD -> GOING_BACK -> FILTERED_RANKS). Each loop first runs `_check_interrupts`
(Break Time, forced update, Downloading, Not enough Food, Shop). Treasure mode: `HANDOVER.md` §5b.

## Rules

- Never tap a fixed coordinate without confirming the screen. Gem-spending areas: `HANDOVER.md` §5.
- Detect with region-limited templates, not OCR. Add region/context instead of lowering a threshold.
- Never run `adb kill-server`.
- Every game restart goes through `self._restart_game("reason")` (written to events.csv).
- Long waits use `self._sleep()` (keeps the heartbeat alive, otherwise the supervisor kills the bot).
- New template: add its region to `DEFAULT_REGIONS`, verify with `check_regions.py`.
- During exploration don't analyse frames while in a match (~1:40); script the inputs, record with `screenrecord`.
- Commit messages in English; stage changed files by name. Version: `pyproject.toml`, notes `CHANGELOG.md`.
- GitHub shows `main` (default branch); work happens on `master`. Push both: `git push origin master master:main`.
  Release = tag `vX.Y.Z` pushed → Actions builds and publishes the app zip.
- README and release page: as short as possible, no feature lists (the release text is fixed in release.yml).
- README text stays at normal size: headings only for section titles, lists for the rest (user, 2026-12-19).
- README is for players only (what it is, what you need, how to run, a glimpse of the architecture): no
  developer or troubleshooting content. Developer knowledge goes to `HANDOVER.md`.
