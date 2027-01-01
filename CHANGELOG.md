# Release notes

## 0.9.0

- The app tells you when a new version is out: a Windows notification, a window with what is new, and an update button at the
  top. One click downloads the version that fits you, the installer or the zip.
- No more LDPlayer settings: the bot sets 1600x900, turns on ADB and switches Android to English by itself. This happens once
  and takes about two minutes.
- Treasures: "Treasures today" and "Gems today" add up all runs of the day and stay when you stop the bot or close the app.
- Treasures: the bot opens your Favorites with one or two quick swipes, and still finds them if the game changes how they look.
- The king no longer uses his scream, in any mode.
- Your version number stands under the name at the top.

## 0.8.0

- There is an installer now: open RR2Bot-Setup.exe and the bot is in your Start menu. No unzipping, no administrator password,
  and a newer setup updates the installed bot and keeps your settings. The zip is still there if you don't want to install.
- New starting settings: the Daylight theme, items melted for pearls above 100,000 gold, and only gems in the Treasures mode.
  Settings you already saved stay as they are.
- Treasures: the game now shows the Favorites page a little smaller, so the bot opened it, didn't recognize it and went back to
  the castle again and again. It knows both sizes now, opens the page straight from its own card, and farms for a while if the
  page can't be opened.
- The bot starts faster: an LDPlayer that is already open is kept instead of being closed and opened again.
- On a slow PC the bot no longer restarts the game while it is still loading.

## 0.7.0

- "Only gems": the king no longer walks away from a gem that a spell hides for a moment, looks twice before he leaves its
  place, and goes back for a gem he left behind.
- Treasures: when 10 matches in a row drop next to nothing, the day is finished. The bot says so, farms normally until the
  next day and then goes back to treasures. There is nothing to choose any more.
- The bot watches at most 25 free chest videos a day.
- You choose the gear set for farming and for treasures in the panel, 1 to 5. A set you haven't unlocked is left alone.

## 0.6.0

- The license is now AGPL-3.0 (it was MIT): everyone may use, change and share the bot, as long as they share their source
  code under the same license.
- New mode: Treasures. The bot attacks the easy bases in your Favorites, finds the hidden treasures they drop and walks the
  king to them. It goes back for the ones he missed and heals him as soon as he is hurt.
- You see how many treasures it collected, how many per hour and today, and a list of everything it won in this run and today.
- When the day's treasures run dry the bot can switch to normal farming on its own, and back the next day. You can turn that off.
- "Only gems": the king goes to gems and avoids the other treasures, so more of the daily limit is gems.
- The number of collected treasures is right: the ones still lying there at the end of a match no longer count.
- Farming: the king now walks to the castle instead of waiting at the start, so the beasts of the season quest come out.
- Farming: the bot finds its next opponent faster, because it looks at every player on the screen before it scrolls.
- The window opens, changes its theme and resizes in one piece instead of block by block.
- The Studio theme has a new look: a glowing background, see-through cards and shining buttons.
- Free chest video: the bot also handles ads whose screen is almost black or white.
- The download is bigger (about 165 MB), because it now contains the model that finds the treasures.

## 0.5.0

- The bot watches the free chest video for you, in every mode: it looks in the gift box every 32 minutes, and when the
  Legendary Magic Chest is ready it plays the video, closes it and goes on. When the game has no video yet, it looks
  again after 5 minutes.
- The bot gets out of more kinds of video ads: close and skip buttons in any corner or in words, and the back key when an
  ad shows no way out or opens the store.
- The bot sees the screen about twice as fast, so it reacts sooner.
- Fixed: after one missed chest tap in the Chamber of Fortune the bot hung there after every match and restarted the game.
- When your hero dies and the game offers a revive token, the bot retreats at once instead of waiting out the match.
- Treasure mode waits for the Favorites list to load instead of deciding that nobody can be attacked.

## 0.4.0

- New look: redesigned layout, buttons, cards and drop-downs, and its own icon.
- Five themes, one click at the top right: Royal, Studio, Aurora, Daylight and Sketchbook (pastel, hand-drawn).
  You can change the theme while the bot runs, and the app remembers it.

## 0.3.3

- 600 trophies is marked as the recommended opponent range, and the start text reads better.

## 0.3.2

- The panel shows the average loop: how long one match takes from start to start.
- Pearls earned counts every gain up to 1,200 at once; bigger ones are melted pro items.

## 0.3.1

- The activity list shows every step the bot takes, in plain words.

## 0.3.0

- Modes: Farming, or Drop trophies down to a number you pick (the bot stops there).
- Prioritize gold or pearls with one click, or set your own gold limit.
- Tell the bot how big your gold storage is (2,000,000 - 28,000,000): items are melted before it fills up.
  Once it is full, the bot keeps melting until you stop it.
- The panel shows the gold and pearls the bot earned, in total and per hour, and its activity list is in plain words and instant.

## 0.2.0

- Control panel app: nothing to set up besides LDPlayer.
- The bot recovers by itself from crashes, freezes, breaks, game updates and empty food.
