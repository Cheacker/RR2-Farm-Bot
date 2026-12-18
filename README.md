# RR2 Farm Bot

A bot that plays Royal Revolt 2 for you in the LDPlayer emulator. It attacks, collects the rewards and keeps
going for hours, restarting the game by itself if something goes wrong. It only taps the screen the way a player
would: no game files are changed and it never asks for your account.

### [⬇ Download the app for Windows](https://github.com/Cheacker/RR2-Farm-Bot/releases/latest)

![The control panel](docs/app.png)

## What you need

1. **Windows 10 or 11**
2. **[LDPlayer 9](https://www.ldplayer.net/)** with Royal Revolt 2 installed, set to:
   - resolution **1600x900** (LDPlayer settings → Display)
   - Android language **English** (Android settings → Languages & input)
3. **In the game:**
   - a **boosted Archer in troop slot 1**
   - **Trophies:** gear set 3 holds the gear you want to attack with
   - **Pearls:** gear set 2 holds the gear you want to attack with, and the bases you want to raid are in your
     Favorite Players list

Nothing else to install: the app has everything it needs inside.

## How to run

1. Download **RR2Bot-…-windows.zip** from the [latest release](https://github.com/Cheacker/RR2-Farm-Bot/releases/latest)
   and unzip it.
2. Open LDPlayer.
3. Run **RR2Bot.exe**. If Windows says "Windows protected your PC", click **More info → Run anyway**: the app
   isn't code-signed.
4. Pick what to farm, set the limits and press **Start**. Press **Stop** to end the run.

| Setting | What it does |
|---|---|
| **Trophies / Pearls** | Trophies attacks opponents from the ranked list. Pearls raids your favorite bases for hidden treasures (experimental). |
| **Opponents up to** | Highest trophy count of the opponents the bot looks for (Trophies). |
| **Favorite bases up to** | Highest trophy count of the favorite bases it attacks (Pearls). |
| **Melt items when gold is above** | Above this gold the bot melts reward items, below it sells them. |
| **Advanced settings** | LDPlayer folder (found automatically), instance number and port, losing trophies on purpose. |

Don't click inside LDPlayer while the bot runs. You can minimize it.

**Run from the source code instead:** [download the code](https://github.com/Cheacker/RR2-Farm-Bot/archive/refs/heads/main.zip),
unzip it and double-click **start.bat**. The first run installs Python (via uv) and Tesseract OCR, then the same
window opens.

## How it works

```
Control panel ──▶ Supervisor ──▶ Bot ──ADB──▶ LDPlayer (Royal Revolt 2)
 (gui.py)        (supervisor.py)  (bot.py)
                 restarts the bot   │  ▲
                 if it freezes      ▼  │ screenshots
                                  Vision: OpenCV template matching + Tesseract OCR
```

The bot is a state machine: it takes a screenshot, recognizes which screen the game is on and does the next step
(search, attack, play the match, open the chests). Popups such as breaks, updates and offers are handled along the
way. The supervisor watches the bot and restarts it, and LDPlayer, if it crashes or stops responding. Everything
runs on your PC. The app is built from this code by GitHub Actions.

Python · OpenCV · Tesseract · CustomTkinter · ADB

---

Automating a game is against most games' terms of service. Use it at your own risk.
[MIT License](LICENSE) · [YouTube](https://www.youtube.com/@Cheacker-v5t)
