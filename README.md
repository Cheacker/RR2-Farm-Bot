# RR2 Farm Bot

A bot that plays Royal Revolt 2 for you in the LDPlayer emulator and farms gold and pearls for hours. It also
watches the video ads for the free Legendary Magic Chest. It only taps the screen like a player would. Built with Python, OpenCV and Tesseract.

### [⬇ Download for Windows](https://github.com/Cheacker/RR2-Farm-Bot/releases/latest/download/RR2Bot-windows.zip)

![The control panel](docs/app.png)

## What you need

1. **Windows 10 or 11**
2. **[LDPlayer 9](https://www.ldplayer.net/)**, set to:
   - resolution **1600x900**
   - Android language **English**
   - **ADB debugging** (under Other settings): **Open local connection**. It is off in a new LDPlayer, and the bot can't
     connect without it.
3. **Royal Revolt 2** installed in LDPlayer, where:
   - you are **logged in to your account**
   - a **boosted Archer** is in troop slot 1
   - your attack gear is in **gear set 3**
   - for the Treasures mode: easy bases with many towers in your **Favorites** and your treasure gear in **gear set 2**

## How to run

1. Download the zip above and unzip it.
2. Open **RR2Bot.exe**. If Windows shows a blue warning, click **More info → Run anyway**.
3. Pick your settings and press **Start**. LDPlayer and the game open by themselves. Don't click inside LDPlayer while
   the bot runs.

## Check the file yourself

GitHub Actions builds the zip from the code on this page. To check your copy, paste this into PowerShell:

```powershell
cd ~\Downloads
$r = irm https://api.github.com/repos/Cheacker/RR2-Farm-Bot/releases/latest
$r.assets | select name, digest, @{n="published by";e={$_.uploader.login}} | fl
(Get-FileHash .\RR2Bot-windows.zip).Hash
```

The last line must be the same as `digest`, and `published by` must say `github-actions[bot]`.

## Settings

| Setting | What it does |
|---|---|
| **Mode** | **Farming** attacks players and collects rewards. **Treasures** attacks the easy bases in your Favorites and collects the hidden treasures they drop. **Drop trophies** loses matches until you are down to the trophies you pick. |
| **Collect** | Treasures: everything, or only gems. The game gives about 80 treasures a day. |
| **When the treasures run dry** | Treasures: farm normally until the next day, or keep hunting. |
| **Prioritize gold / pearls** | Sells the items you win for gold, or melts them for pearls. |
| **Your gold storage** | How much gold your castle can hold. |
| **Melt above** | Below this much gold items are sold, above it they are melted. At most 1,000,000 under your storage. |

## How it works

```
Control panel  →  Supervisor  →  Bot  ⇄  LDPlayer
```

The bot looks at the screen, recognizes where it is in the game and makes the next move. The supervisor restarts it
if it gets stuck. Everything runs on your PC, and GitHub Actions builds the app from the code on this page.

To run it from the code instead, [download the code](https://github.com/Cheacker/RR2-Farm-Bot/archive/refs/heads/main.zip),
unzip it and double-click `start.bat`.

---

Botting may be against the game's terms of service. Use it at your own risk. [AGPL-3.0 License](LICENSE) ·
[YouTube](https://www.youtube.com/@Cheacker-v5t)
