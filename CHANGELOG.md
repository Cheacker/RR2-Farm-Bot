# Release notes

## 0.2.0

A control panel app, and a bot that runs unattended for days.

- **Control panel app:** download, unzip and run RR2Bot.exe. Choose Trophies or Pearls, set the trophy limit and
  the gold limit, and press Start. The window shows the bot's activity, running time, matches, gold and pearls.
  Tesseract OCR comes inside the app, and LDPlayer is found automatically. The app is built from the source code
  by GitHub Actions. Prefer the source? Double-click `start.bat`: it installs what it needs on the first run.
- **Pearls mode (experimental):** attacks your favorite bases (active, at or below the trophy limit) with gear
  set 2 and walks the king along the path to pick up hidden treasures. At the castle it stops and only casts
  spells. Bases where the king died on the path are skipped from then on.
- **Recovers by itself:** if the bot crashes or stops responding for 5 minutes, it is restarted together with
  LDPlayer. Every ADB command has a time limit, so a frozen connection can't lock the bot forever. If the
  emulator gives no picture, the bot reconnects after 90 s and restarts LDPlayer after 5 minutes.
- **Only one bot at a time:** starting a second copy stops at once with a message, instead of two bots fighting
  over the same game.
- **Handles more screens:** Break Time (waits, then continues within half a minute of the break ending), forced
  game updates (updates through the Play Store), the download after an update, the hero dying (always Retreat,
  never a gem resurrect), a Shop opened by mistake (closed at once), the game not being in front, league results,
  "I am the KING!" and "Not enough Food?" (collects from the farms or buys food with tokens, never with gems).
- **Faster screen recognition:** buttons are searched only where they appear on screen (about 330 ms → 5-10 ms).
- **Fixes:** the Chamber of Fortune "Better luck next time" screen no longer stalls the bot (it never presses the
  15-gem TRY AGAIN), LDPlayer's short-lived `emulator-5554` entry no longer leaves the bot blind, and several
  smaller crashes are gone.
- **Run records:** every match, recovery and restart is written to the `logs` folder.
