# RR2 Farm Bot

A bot that plays Royal Revolt 2 for you in the LDPlayer emulator and farms gold and pearls for hours. It only taps
the screen like a player would. Built with Python, OpenCV and Tesseract.

# [⬇ Download for Windows](https://github.com/Cheacker/RR2-Farm-Bot/releases/latest/download/RR2Bot-windows.zip)

![The control panel](docs/app.png)

## What you need

### 1. Windows 10 or 11

### 2. [LDPlayer 9](https://www.ldplayer.net/)
#### • Resolution: 1600x900
#### • Android language: English

### 3. Royal Revolt 2 inside LDPlayer
#### • You are logged in to your account
#### • A boosted Archer is in troop slot 1
#### • Your attack gear is in gear set 3

## How to run

### 1. Download the zip above and unzip it
### 2. Open RR2Bot.exe
#### If Windows shows a blue warning: More info → Run anyway
### 3. Pick your settings and press Start
#### LDPlayer and the game open by themselves. Don't click inside LDPlayer while the bot runs.

# Settings

| Setting | What it does |
|---|---|
| **Mode** | **Farming** attacks players and collects rewards. **Drop trophies** loses matches until you are down to the trophies you pick. |
| **Prioritize gold / pearls** | Sells the items you win for gold, or melts them for pearls. |
| **Your gold storage** | How much gold your castle can hold. |
| **Melt above** | Below this much gold items are sold, above it they are melted. At most 1,000,000 under your storage. |

# How it works

```
Control panel  →  Supervisor  →  Bot  ⇄  LDPlayer
```

The bot looks at the screen, recognizes where it is in the game and makes the next move. The supervisor restarts it
if it gets stuck. Everything runs on your PC, and GitHub Actions builds the app from the code on this page.

To run it from the code instead, [download the code](https://github.com/Cheacker/RR2-Farm-Bot/archive/refs/heads/main.zip),
unzip it and double-click `start.bat`.

---

Botting may be against the game's terms of service. Use it at your own risk. [MIT License](LICENSE) ·
[YouTube](https://www.youtube.com/@Cheacker-v5t)
