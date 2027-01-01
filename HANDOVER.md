# Proje Devir Belgesi — RR2 Farm Bot

Gerektiğinde okunur; her oturumda yüklenen özet `CLAUDE.md`'dedir. Bir alana dokunmadan önce ilgili bölümü oku.
Uzun vadeli plan ve keşif bulguları: `YOL_HARITASI.md`.

## 1. Mimari

```
app.py → src/gui.py (control panel, §7) ── starts ──► supervisor.py
supervisor.py ── başlatır/izler ──► src/bot.py (RR2Bot)
                 logs/heartbeat.txt     │
                                        ├─ controller.py  ADB: screencap, tap, swipe, keyevent, restart_game,
                                        │                 focused_package, package_version (hepsi timeout'lu)
                                        ├─ vision.py      şablon eşleme (DEFAULT_REGIONS), OCR (Tesseract)
                                        └─ player_db.py   rakip isimleri: aktif (15 dk) / kalıcı saldırılamaz
```

Ana döngü (`RR2Bot.loop`), her turda:
1. `_heartbeat()` (2 sn'de bir dosyaya yazar)
2. `current_screen()` (deneme başına 8 sn zaman aşımı); `None` ise `_handle_no_screen()`: son geçerli kareden beri
   90 sn → ADB yeniden bağlan + oyunu yeniden başlat, 5 dk → LDPlayer'ı yeniden başlat (koşulsuz)
3. `_check_interrupts()`: Break Time, forced update, "Downloading", I am the KING, Not enough Food, Shop (each ~5-6 ms, region-limited). IN_GAME'de yalnızca 3 sn'de bir.
4. Durum işleyicisi: HOME → TROPHY_MENU → FILTERED_RANKS → ATTACK_PREP → GAME_LOAD → IN_GAME → CHAMBER_OF_FORTUNE
5. 10 ardışık kaçırmada `_find_state()` (tam ekran tarama) ile yeniden senkron

## 2. Şablon arama bölgeleri

- `vision.DEFAULT_REGIONS`: şablon adı → (x1, y1, x2, y2). `find_template(..., region=None)` varsayılan bölgeyi
  kullanır; `region=FULL` tam ekran. Bölgesi olmayan şablon tam ekranda aranır (~330 ms).
- Bölgeler 2026-11-21'de oyun 12.9.0 / LDPlayer'da gözlenen konumlar + ~60 px pay. 2026-11-22 canlı doğrulandı:
  btn_melt, chest_4..6, btn_give_up ((426,491); ilk tahmin yanlıştı ve COF döngüsünü kilitliyordu).
  `btn_sell` canlıda hiç görülmedi → bölgesi yok, tam ekran aranır. take_me_back, chest_1..3 doğrulanmadı.
- `_find_state` bilerek `FULL` kullanır: buton bölgesinden kaymışsa bile yedek tarama bulabilsin.
- Oyun güncellemesinden sonra: `uv run python tools/check_regions.py fail_debug <yeni ekranlar>`.
  "!!" satırı = şablon tam ekranda bulunuyor ama bölgede bulunmuyor → bölgeyi düzelt.

## 3. Açılır pencereler ve kesintiler

| Ekran | Şablon | Davranış |
|---|---|---|
| Break Time | `popup_break_time` | Length varies (14-16 min). Wait 12 min (`_sleep`, heartbeat alive), then "Try again!" (810,505) every 30 s until the popup is gone (max 40 min). Pressing early is harmless (user). |
| Zorunlu güncelleme | `popup_update` | "Download now!" → Play Store'da `btn_play_update` → sürüm değişene kadar (≤10 dk) bekle → Play Store'u kapat → oyunu aç |
| Asset indirme | `text_downloading` | 5 sn bekle, HOME kaçırma sayaçlarını sıfırla |
| Shop | `title_shop` | X (1520,88). Durum HOME'a çekilir (IN_GAME hariç) |
| Kahraman öldü | `btn_retreat` | IN_GAME'de RETREAT. Asla RESURRECT (36 elmas). With revive tokens the dialog (USE TOKEN / RETREAT) is narrower, so the search region starts at x 780 (2026-12-25) |
| Açılış teklifleri | `btn_close` | HOME kaçırmalarında X |
| Lig sonucu | `btn_collect_league` | HOME'da her kaçırmada |
| Not enough Food? | `title_not_enough_food` | Farm COLLECT (`btn_big_collect`) → else (WATCH VIDEO variant, farms empty) Shop food purchase with tokens (`btn_video` → `SHOP_COORDS` → `btn_food`, at most every 30 min; **unverified live**) → else X and wait 20 min. Then `_find_state` resync |
| I am the KING! | `btn_king_claim` | Shown after ~2 min of idling (not when another device logs in — user, 2026-11-23). Interrupt: claim at once |
| Oyun ön planda değil | `focused_package()` | HOME'da 10 kaçırmada bir; Play Store ise güncelleme akışı, değilse oyunu yeniden başlat |

### Free chest video (2026-12-25, all modes)

`handle_home` calls `_watch_video` every `VIDEO_EVERY` (32 min, user's choice; also right after a start), before a match.
Path: gift box `GIFT_COORDS` → `title_daily_rewards` → `btn_extra_chest` → `btn_free_chest` → ad → Daily Rewards → X.

- **The chest's own cooldown was 1h 59m** after a watched video, so most 32-minute looks find it gray
  (`btn_extra_chest_wait`) and just close the window. The yellow template scores 0.86 on the gray button: keep 0.93.
- The TV icon on GET FREE CHEST showed 0/30 before and after a lost video; probably a daily limit, not confirmed.
- Sometimes the game has no ad: GET FREE CHEST turns gray and nothing starts (`no ad started` after 20 s). The dialog
  stays open and the big X behind it does nothing, so `_close_daily_rewards` closes `btn_dialog_close` first.
  At most `VIDEO_A_DAY` 25 per day of the game, counted from `events.csv` (`_videos_today`; user, 2026-12-29).
  It looks again after `VIDEO_RETRY` (5 min), up to 3 times in a row, then every 32 min. Seen 3 times (2026-12-25), each
  about a minute after a game start; the one 5-minute retry so far got an ad. Probably the ad was not loaded yet.
- Live ad 2026-12-26: back at 35 s and 47 s did not close it, the X came at 56 s, a second X at 64 s, game back at 67 s.
- The ad is a separate window of the game package (`...unity3d.ads...FullScreenWebViewDisplay`); the game itself is
  `RRActivity`. `focused_window()` tells them apart. Other ad networks have not been seen yet.
- Android's back key does nothing inside the ad, but closes the Play Store page the ad opens by itself.
- `ads.AdExit.next()` decides, once per second from `VIDEO_MIN` (20 s): X / skip (>|) icon in both top corners, from 45 s
  also in the bottom corners → written button by OCR (whole line "skip ad", "close", "no thanks"...) → Android back, from
  30 s when an install button is visible, else from 60 s, every ~10 s. Install buttons are never tapped. A spot tapped
  3 times without effect rests for 20 s.
- Another app in front (store, browser, launcher): back; every 4th time `bring_to_front` instead, because back does
  nothing on the Android home screen. Back is never pressed when the game's own window is in front.
- Some ads need skip first, then X. Ads took 25 s to about 2.5 min; after `VIDEO_MAX` (240 s) the game is restarted and
  that chest is lost until the next look. The one ad that never closed (Hero Wars) showed no X on its last frame.
- **New ad that doesn't close:** its frames (every ~5 s, last 15 ads) are in `logs/ads/<time>/`; add its icon or text there.
- 2026-12-27, packaged app: a Fyber ad (`InneractiveFullscreenAdActivity`) stayed open for 240 s and only its first frame was
  saved. The bot skipped the rest without a word: either the picture was almost black or white (`current_screen` drops
  those) or no window had focus. Both are handled and logged now (`any_light`, `mFocusedApp`); which one it was is unknown
  and that ad has not come again. The next live ad closed at 36 s, game back at 39 s.
- Closing late loses the chest: when an ad stayed open for minutes, the game reconnected and gave no reward.

## 4. Kayıtlar

- `logs/bot_*.log`: konsolun zaman damgalı kopyası (`_TeeLog`), son 30 dosya tutulur.
- `logs/events.csv`: `time, kind, state, match, detail`. Türler: `bot_start, game_restart, ldplayer_restart,
  break_time, forced_update, update_installed, update_failed, shop_closed, hero_died, play_store_in_front,
  king_claim, startup_failed, opponent_unattackable, food_collected, food_shop, food_shop_failed, food_empty,
  video_watched, video_failed`. Her `_restart_game(reason)` bir satır yazar.
- `logs/matches.csv`: `time, match, loop_s, outcome, gold, pearls, trophy_filter`. `outcome`: `finished` /
  `hero_died` / `unknown`.
- `session_log.txt`: her koşuda sıfırlanan saatlik özet (maç, ortalama döngü, inci, screencap ms, olay sayısı).
- `tools/report.py --hours N` hepsini özetler.

## 5. Tuzaklar (geçmişten öğrenilenler)

- **Capture pace (2026-12-25):** `current_screen()` takes raw `adb exec-out screencap` (~0.5 s; PNG only after failures).
  Outside treasure matches two captures stay `CAPTURE_PACE` (1.2 s) apart: miss counters and menu animations were tuned on
  the slow PNG capture. The treasure match sets `adb.capture_pace = 0`.
- **Chamber of Fortune hang (2026-11-22, 2026-12-25):** `_chest_taps` was not reset by the restart, so one miscounted chest
  made every following match hang 90 s. It is reset now, and with 4+ chests closed after "3 taps" one more is opened.
- **`adb kill-server` kullanma.** LDPlayer açılırken ADB sunucusunu sıfırlamak çalışacak bağlantıyı bozuyordu
  (bkz. commit af3ff2d). Yalnızca `adb connect` yoklaması.
- **Kör emülatör (2026-11-22):** LDPlayer yeniden başladıktan hemen sonra ADB bağlı görünürken her `screencap`
  zaman aşımına düştü; Google Play Games de "bağlanamıyor" hatası verdi. LDPlayer'ı yeniden başlatmak çözdü
  (oyunu silmek gerekmedi). Bu yüzden: `wait_boot_completed()`, zamana dayalı kurtarma ve supervisor'da
  `FRAME_TIMEOUT` (heartbeat satırı `<şimdi> <durum> <son geçerli kare>`).
- **LDPlayer at start (2026-12-31):** an open LDPlayer that gives a picture is kept (user: starting took too long); a closed one is
  started and the bot polls ADB, then `sys.boot_completed` (Android itself needs ~20 s). After a crash or hang the supervisor sets
  `RR2_CLEAN_START` and LDPlayer is always restarted, because a wedged one can look healthy. Castle reached after ~45 s with
  LDPlayer open, 85-130 s from closed (most of it is the game loading).
- **Never call `ldconsole list2` (or anything else than quit / launch) while an instance starts:** it rewrites
  `vms/config/leidian<N>.config`. Polling it twice a second wiped the user's resolution and ADB setting on 2026-12-31. Repair:
  close the instance, `ldconsole modify --index 0 --resolution 1600,900,240`, add `"basicSettings.adbDebug": 1` to the file.
- **Game loading screens:** small logo on black, then "Connecting...", then the season picture; HOME waits up to `GAME_LOAD_LIMIT`
  on them (`logo_loading`, `logo_connecting`, dark picture) instead of counting misses.
- **Two supervisors at once (2026-11-29):** a second supervisor started from another terminal tab ran next to
  the first; two bots drove the same emulator and recorded 3 match pairs twice (moved to
  `logs/treasure_frames_duplicates/`). Now `src/instance_lock.py` (OS file lock, freed on exit/crash) allows one
  supervisor (`supervisor.lock`, a second exits with code 1) and one bot (`bot.lock`, exit code 3). Since
  2026-12-18 the locks live in `paths.LOCK_DIR` (`%LOCALAPPDATA%\RR2FarmBot`), so the packaged app, the source
  checkout and any other copy see each other.
- **PC sleep = blind bot:** 2026-11-29 01:35-09:44 no screen frames (likely Windows sleep); the supervisor
  restarts the bot on wake. Disable sleep for overnight data runs.
- **`ldconsole quit` zaman aşımı** bir kez eklenip geri alındı (f0770e1 → 3545cae, sebep belirtilmemiş). Takılırsa
  supervisor heartbeat ile yakalar.
- **Sabit koordinata kör basma.** Attack-prep'te (896,785) "New Enemy"dir (filtresiz rakip, 4.500 altın).
  Shop'ta Worker butonu `(140–380, 730–795)` elmas harcar. Maç içinde (1300,110) ve (1490,110), 9/0 tuşları
  15'er elmas. Ölüm ekranında RESURRECT 36 elmas.
- **Sarı butonlar birbirine benzer:** maç sonu SKIP/CONTINUE `btn_collect_league` ile ~0.84 skor verir. Eşikleri
  düşürme; bölge ve ekran bağlamıyla ayır.
- **OCR'a geçiş denendi, kırılgan çıktı** (`wip/ocr-regions` dalı): `"UP" in text`, `"BACK" in text` gibi gevşek
  eşleşmeler. Şablonlar 12.9.0'da 0.93–1.00 tutuyor; tespit için şablon tercih et.
- **ADB debugging is off in a new LDPlayer 9** (tested 2026-12-29 on a fresh instance): the port refuses the connection until
  Settings > Other settings > ADB debugging is "Open local connection" (`"basicSettings.adbDebug": 1` in
  `vms/config/leidian<N>.config`, written while the instance is closed).
- **The bot sets LDPlayer up itself (2027-01-01):** before every launch `ldplayer_setup.prepare` puts 1600x900, 240 dpi and ADB into
  that file if they are missing (the old file stays next to it as `.rr2bak`). An open LDPlayer with ADB off gives no device, so it is
  restarted and passes through there. Closing takes ~9 s, but the file is written within the first second. A new LDPlayer takes
  Android's language from Windows (`tr-TR` here): `_ensure_english` does `setprop persist.sys.locale en-US` over plain ADB (no root
  needed) and restarts Android once. Tested on a fresh instance: 147 s for everything, nothing to do on the next starts.
  **At the 0.9.0 release:** the README still tells players to make these settings; remove that there, not earlier (it describes the released app).
- **Git Bash'te `adb` yolları:** `MSYS_NO_PATHCONV=1` olmadan `/sdcard/...` bozulur.
- **ADB maliyetleri:** `screencap -p` ~1.2 sn (raw `adb exec-out screencap`: ~0.45 s in a match, not in the bot yet, §5b), `input tap` ~234 ms. Hızlandırma Faz 2 (scrcpy).
- **Supervisor heartbeat okuması** bot dosyayı değiştirirken anlık başarısız olabilir; tek hata öldürme sebebi değil.
- `_connect()` 127.0.0.1:5555 bağlanmadan `emulator-5554`'e düşebilir; aynı LDPlayer örneği, sorun değil.

- **Food prediction not worth it:** the food popup check costs ~6 ms per loop; OCR of the HOME food counter costs
  ~208 ms. Predicting from the counter would cost more than reacting to the popup, which spends nothing.

## 5b. Treasure mode (`--mode treasure`, src/treasure.py)

- Flow: HOME → `COMMUNITY_BTN_COORDS` → COMMUNITY (find `card_favorites`, right of `card_leaderboard`, tap its OPEN
  at y 790) → FAVORITES → ATTACK_PREP (treasure gear set) → GAME_LOAD → IN_GAME → COF → HOME.
- The Favorites page opens at its old size and shrinks to 97 % a second later (seen since 2026-12-31): `_favorites_size` tells
  which, `treasure.FAV_LAYOUTS` has the row positions for both. Three failed openings in a row = farm for 30 min.
- **Community cards (measured 2027-01-01):** one fast swipe (1300 px in 250 ms) leaves the Favorites card at x 745-1040, a second one
  reaches the end of the list, where it always stands at x=675 (`CARD_FAVORITES_X`). If its template fails at the end of the list,
  the bot taps OPEN there anyway.
- Favorites rows: found by `btn_fav_attack` (yellow swords; saturation < 60 = inactive). Trophies by OCR, the base
  by an **image of its name** (`TreasureBases`, `treasure_bases/` gitignored: crops + bases.json). Pick = eligible
  row with the oldest last attack; scrolls when an older known base is further down.
- In-match input is a real finger (`ADBController.touch()` → `TouchInput`, sendevent on the multitouch device).
  `input tap/swipe` don't steer the king. Keys via the same device; 9/0 not mapped (gem boosts), nor q, the king's scream: never used in any mode (user, 2027-01-01).
- `PathFollower`: icon `icon_king_progress` x on the top bar = progress. Keep heading while it grows, else nearest
  untried heading. Every card is cast first, the king walks off 2 s later (walking at once missed the treasures by the gate). x ≥ 1120 = castle → finger up, spells only. Owner online ("Take me back") skips the base for 15 min. Death before the castle counts (`path_deaths` in bases.json); the 2nd in a row bans the base, reaching the castle
  clears the count (`note_castle`); at the castle
  it counts as success (user).
- **Deaths on the path** (looked into 2026-12-27; all recorded ones are on b013): the king is almost always at full health,
  then loses half of it within a second. The heal (key 5) was pressed on the fixed rhythm only, 3.8 s (median) after it was
  ready; in 2 of the 3 recorded deaths it stood ready while he died. Now `king_health()` reads the bar over his head in every
  frame and presses 5 at once below `HURT` (80 %). The third death was different: from 97 % to dead in 1.2 s, alone among
  werewolves at the gate, his troops behind him and the heal cooling. No heal helps there.
- Known limit (user, 2026-11-26): the king walks along the path **edge**, so treasures dropped in the middle are
  missed (about half). The detours below are the answer to that.
- Favorites lists active players first: `btn_fav_inactive` (gray swords) in view = end of the list, no more scrolling (user, 2026-12-27).
- After the victory the top bar disappears: no key or touch from then on, it would skip the result screen (its treasures
  were lost, and the CONTINUE tap hit a chest). An unread result is written as `?`.

### Treasure detours (2026-12-25)

- `src/treasure_detect.py`: `s960` as OpenVINO FP16 in `models/treasure.xml/.bin` (in git and in the app since 2026-12-27),
  run on every in-match frame: GPU, else CPU. Without the model the bot walks the path as before. Make the files from an Ultralytics OpenVINO export with `ov.save_model(..., compress_to_fp16=True)`.
  The repo is AGPL-3.0 since 2026-12-27 (user), because Ultralytics counts trained models as AGPL-3.0; third parties in `NOTICE`.
- `Walk` (finger commands -> where the king went), `TreasureSeeker` (which spot, for how long), `PathFollower._go` (tap).
- **How the king moves (measured):** finger held = he walks on and never stops; a tap, even 60 ms = he walks to that point
  and stops. So the path is walked with a held finger and a treasure is **tapped again on every frame**. He is fixed on
  screen, feet at (800, 420); the world moves ~330 px/s, in bursts up to ~950 px/s.
- A frame is ~0.5 s old when the bot reacts: `Walk.moved` shifts the spot by what he walked since. Following spots by the
  nearest detection alone mixed them up; image-based camera motion (ORB, patch matching) was slow and unreliable.
- **Counting treasures: the top progress bar shows a yellow dot for each one still lying there** (user, 2026-12-26), at its
  place on the path. `TreasureMap.read` reads them. A dot that goes away = picked up, one still there at the end = missed.
  Not counted: a treasure dropped right under the king's icon and taken at once.

  | Version | Matches | Dropped | Missed | Collected |
  |---|---|---|---|---|
  | 25 Dec: A, B, D (finger held / tap when near) | 30 | 123 | 84 | 32 % |
  | 26 Dec: E, always tap | 12 | 45 | 26 | 42 % |
  | 26 Dec: E + going back (`TreasureMap`) | 12 | 43 | 7 | 84 % |
  | 26 Dec: the same + longer wait after failed detours | 11 | 13 | 1 | 92 % |
  | 27 Dec: fluent walk, first version | 3 | 18 | 4 | 78 % |
  | 27 Dec: fluent walk, arrivals checked (**in the code**) | 6 | 32 | 2 | 94 % |

- **Fluent walk (2026-12-27; the user saw him slow down and linger at treasures):** in 24 matches of 26 Dec, 77 pick-ups took
  186 s against 84 s of plain walking, ways back cost 434 s and being stuck 77 s. Now, within 230 px (`LAST`), he taps the
  spot, waits only the walking time and goes on along the path at once; the next frames show whether it is gone. A
  detour that reaches the treasure he went back for also ends the way back. Matches with 3+ drops: ~104 s before (11 matches),
  88 s in the 9 new ones (match time up to the end of the frames with the king's icon).
  - **"reached" is a guess from the walking time.** In the first version he was often kept from the spot, claimed it, left
    and saw it again as a new one (53 claims for 14 pick-ups). Now a spot is looked for along the whole walk since it was
    last seen, a claimed spot seen again > 250 px away (`SHORT`) counts as a failed detour, and one is tried 3 times at most.
    `dataset/detour/arrive.py <frames folder>` measures the real distance at each claim.
  - The king died before the castle in both b013 matches (icon x ~980, a crowded stretch). It also happened there twice on
    25 Dec with the slower walk, so the cause is open; one guess is that he outruns his troops. The dropped treasures
    were still listed on the result screen.
  - The simulations (straight path, no enemies) only show the direction: they missed the false arrivals completely.

- **Going back (`TreasureMap.back`):** a dot more than 25 px behind the king turns him round (heading + 180, the usual
  stall search with the sign of the progress reversed) until he is 5 px (second time 20 px) past it. At most 2 times per dot and 15 s each, and
  only if the match clock (2:40) leaves time for the way to the castle and the gate. Matches take longer (up to 2:15),
  and in 6 of 23 the troops broke the gate before he got there (outcome `finished`); no match was lost.
- Why E missed 23 of 40 in its first 10 matches: 11 left behind (he walked on), 7 not detected in most frames near them,
  5 detected but not reached (a wall between two lanes). Detections are reliable: 155 of 161 frames with one had a dot
  within 90 px of the king on the bar. A lower threshold does not find more.
- Remembering the heading that worked on the way there and reversing it was worse in a simulation (bends): not used.
- **Drops stop near the daily limit** (80 treasures a day, user): per match 3.8, 3.6, 3.0, then 0.5 in the last 8 matches, after
  about 60 collected. Repeated bases may play a part. Measure early in the day; round E of 25 Dec (7 drops in 12
  matches) may have been the same thing.
- `result.json` of a match lists its detours (`end`, distances, seconds); "picked up" there means "disappeared next to the
  king" and is too optimistic; `went_back` and `left_behind` come from the bar. Test scripts: `dataset/detour/` (local
  only): `match_test.py`, count with `per.py <frames folder>`.

### Rewards, daily limit, farming fallback, gems only (2026-12-27)

- **Daily limit:** 80 since March 2024 (official patch note). It counts **collected** treasures, not dropped ones: drops
  faded out after about 55-65 collected on 25, 26 and 27 December, while 66 to ~176 had dropped. It fades (0.4 per match), it
  does not stop. The day changes between 20:12 and 00:11 UTC; midnight UTC is assumed (`treasure_log.day_start`).
- Pace before the limit: 4-5 drops and ~5 collected per match, ~110 an hour, so a day's treasures take 35-45 minutes.
- **Result list:** the panel shows three rows and scrolls to its end; gems, food and pearls stand on top and used to go
  unread. `RR2Bot._read_treasures` reads from the end upwards, dragging the list down until the title shows;
  `rewards.merge` joins the views by comparing row pictures. The "+" is cut off before OCR (it was read as a 4).
- `TreasureMap.dropped` / `collected()` count the dots of the top bar; amounts come from the result list.
- **End of the treasure day** (`_choose_mode`, asked at HOME before every match; always on, the panel's choice and
  `--farm-when-dry` were removed on 2026-12-29, user): the last 10 treasure matches of today dropped 15 or fewer in total
  (`treasure_log.DRY_*`; 29-58 on a running day, 11-15 at the end of 27 December) -> normal farming until the next day; no
  favorite to attack -> farming for 30 min. The decision comes from `treasures.csv`, so it survives a restart of the bot.
  The panel shows it: activity line, "Doing now: Farming", "Today: N · finished".
- **`--gems-only`:** gems are ~4.5 % of the treasures, 12-60 gems each. The king goes to gems only, and back only for a gem he left behind.
  - **Telling gems** (`TreasureDetector.kind`, linear classifier on colors and edges of the box, `models/gem.npz`, training script
    `dataset/gem/train_gem.py`, local): on matches it was not trained on, 71 of 78 gems with 12 false of 1,926 at 0.80,
    54 with 2 false at 0.98. From `GEM_SURE` 0.98 it is a "gem" and he goes at once; 0.80-0.98 is a "gem?": he goes after a
    second sighting. Reason: a pearl half behind a button or an effect looks like a gem for one frame.
    Retraining with those crops or with artificially covered ones brought nothing (more false ones on the old matches).
  - **Avoiding the others** (`_note_others`, `_around`): every treasure not known to be a gem is followed from frame to frame, also
    one of which only the beam shows, and remembered for 3 frames. He turns as far as it takes to pass `CLEAR` 170 px
    away (at most 70 degrees), from 420 px on. Where the path is narrow or one drops right before him he still takes it.
  - **Live tests 2026-12-28**, 16 matches each, other treasures counted as rows of the result list:

    | | rows of gems | other rows | dots seen | detours to no gem | deaths |
    |---|---|---|---|---|---|
    | old avoiding (35 degrees) | 3 (64 + 29 + 30) | 14 | 62 | 1 | 0 |
    | new avoiding, before "gem?" | 0 | 12 | 65 | 6 | 2 |
    | new avoiding, with "gem?" | 1 | 7 | 53 | 0 | 0 |
    | same, 2026-12-29 night (12 matches) | 2 (35 + 14) | 16 | 54 | 2 | 0 |
    | same, 2026-12-29 day (24 matches) | 1 (20) | 18 | 107 | 0 | 1 |

    The difference 14 to 12 can be chance. All 6 matches with a false detour brought other treasures; 3 of the detours
    went to a half-covered pearl, 1 to a half-covered rune, 2 are not in the recorded frames. Neither death had to do with the avoiding: nothing to avoid near him, usual heading. Replayed with
    "gem?", the 3 gem matches still start their detour in the same frame, and none of the 5 false gems found in the
    second test's recorded frames starts one. In the live test with "gem?" (16 matches,
    2026-12-28) nothing went wrong, but no frame showed a "gem" or "gem?" at all, so the second sighting never had to
    decide. The one gem of that test was picked up by chance: it lay on the road among effects and no frame's spot was
    taken for a gem. Other treasures picked up per dot: 14/62, 12/65, 7/53; few matches, chance is not ruled out.
  - **Income:** 220 gems in the 84 matches of these five tests, 341 treasures dropped: 2.6 gems a match, about 50 on a day of
    80 treasures. All of it came from 7 matches, so a single day can bring anything from 0 to over 100.
  - **Gems seen but not picked up** (fixed 2026-12-29, after 0.6.0): in the day test he turned off for real gems in two matches,
    7 detours, all logged "reached", and none brought a gem (`framesV/20261229_121943_b006`, `..._123645_b011`). Causes: a gem
    covered by a spell for one frame counted as another treasure, so it was dropped and even avoided; he walked on as soon as he
    should have been there, although he can be faster than `Walk.SPEED` or held up; and he never went back. Now:
    - the seeker follows a known gem whatever it is taken for (`tr["gem"]`; other kinds only within `SLACK`), and it is not avoided
    - he stands at the place until `LOOKS` 3 frames don't show it; the detour then ends "out of sight", which is no proof
    - `TreasureMap.note_gem` marks the gem's dot on the top bar (only from `SEEN_AT` 400 px, further ones may lie on another lane
      behind a hedge). While that dot is there he goes back for it, as in the normal mode; other dots he leaves alone
    Checked on the recorded frames (`gemreplay.py`: both lost gems get the right dot, no detour in the gem-less matches of tests S-V)
    and in the simulator (`gemsim.py`: 0.20-0.44 of the gems before, 0.29-0.50 after; other treasures 0.03-0.07 before,
    0.05-0.10 after). Both scripts: `dataset/detour/`, local.
    5 live matches on 2026-12-29 (day used up, few treasures) ran without errors: 1 gem row (43), no detour in the last 3, 1 death
    without a detour. Still to do: a longer live test on a fresh treasure day.
  - `collected()` used to count the dots left at the match end as picked up, because the whole bar vanishes then (fixed
    2026-12-28). Older `collected` values in `treasures.csv` are too high.
- Frames and result screens are saved only with `--save-frames` (8 GB of pictures are nothing for a player's PC).

### Treasure detection (data stage, 2026-11-28)

- Markers: when a building drops a treasure, a light beam comes down from the top of the screen onto the item
  (purple orb = rune, brown stone, gem...). In the user's 8 sample shots (`dev_tools/treasure/beams_user/`) the
  beam's warm-light excess (`treasure_vision.glow`) scores ~40-52 against its sides; the background scores 15-35.
- **A hand-made beam detector does not work on real frames** (`dev_tools/treasure/beam3.py`, `beam4.py`): over
  181 frames it gave 2-5 false hits per frame (ice crystals, spell explosions, HUD, the victory screen). Even with
  "must reach the top" + score >= 20, 68 hits, nearly all wrong. Beams are sometimes white and slanted, and
  units/spells cover them. So labels come from a human, not from the detector.
- **A beam stays until its treasure is collected** (user, 2026-11-28); it only seems to vanish when the camera
  moves or units cover it. So one treasure appears in many frames and a detector with partial recall is enough.
- Wider HUD mask (Q/W portraits up to x 330, match timer) cut the hints to 20 over 181 frames;
  `treasure_vision.beam_candidates` (~0.2 s/frame) is shown as yellow dashed hints in the labeler (`g` accepts).
  Example 004 0033.5: the hint lands exactly on a purple treasure at the beam's foot; the second beam's gem was missed.
- Camera shift between frames could not be measured: phase correlation locks onto the mask edges, and ORB+RANSAC
  finds only 2-7 inliers in most pairs (1.2 s apart, crowded battle). So no cross-frame beam tracking for now.
- Pipeline: `tools/treasure_label.py` (drag a box around an item or click a point, per frame; writes
  `labels.json` next to the frames: `frames` = marks, `rejected` = dismissed suggestions, `skipped` = frames
  with a hidden treasure; every frame stepped past counts as reviewed, empty = negative) ->
  `tools/treasure_dataset.py` (crops scaled to 96 px into `dataset/treasure/{treasure,beam,spark,neg,neg_hard}/`
  + `index.csv`; boxes cropped 1.3x their longer side, negatives at random scales; `neg_hard` = dismissed
  suggestions + brightest glow spots away from marks; skipped frames left out). Treasures are often larger
  than 52 px and sit among units/effects: keep those (real conditions), skip only when unrecognisable.
- `tools/treasure_grid.py`: 4x4 pages of reviewed frames (marked and unmarked) with marks drawn, matches ordered by
  labels.json mtime so the last page is the latest work; click a tile -> runs treasure_label.py --match --frame, then reloads.
- `tools/treasure_review.py` -> `dataset/review_marks.jpg`: numbered tile per mark to catch wrong ones; fix with
  `treasure_label.py --match <m> --frame <f>`. Marks centred under the HUD are left out of the dataset (crop is
  mostly HUD; the detector ignores the HUD): 10 of 27 on 2026-11-28.
- State 2026-11-28 23:55: the 4 old matches (181 frames) fully reviewed: 48 marks (17 under the HUD), 14
  dismissed suggestions -> 95 treasure + 60 beam crops. The user marks most visible treasures with both a box (1)
  and a beam point (2) at the same spot, so the two classes overlap: merge them for the first model.
  Beam suggestions found **0 of 18** beam marks (within 80 px): the hand-made finder is no help; the model
  replaces it. Treasure mode keeps hitting b004 (few active favorites <= 2000): low base variety. Next: once there are ~100+ marked items, train a small classifier on the crops,
  then a detector (YOLO-nano class) over full frames; then the PathFollower detour.
- **Labeling guide (2026-12-18, plan in `YOL_HARITASI.md` 5.6):** treasure visible -> `1` box (`o` if partly
  hidden); no extra `2` on the same spot. Beam visible -> `4` line from its highest visible point to the foot,
  even when the foot is hidden; `o` sets the foot state (unit / HUD / off screen; at the frame edge when off
  screen). Spark -> `3`. Nothing recognisable but a treasure is there -> `x`. Never leave a visible beam unmarked:
  unmarked bright spots become hard negatives. Line marks store `x1,y1` (top), `x2,y2` (foot), `x,y` = foot,
  `foot`; box marks may carry `occ: "partial"`. The dataset crops a line's body at 0.2/0.4/0.6/0.8 of its length
  (`beam_body`, points under the HUD skipped), writes `lines.csv`, and keeps negatives away from the whole line.
- Class `spark` (key 3, 2026-12-18): the burst of light where a treasure first appears, before its beam; lasts 1-2
  frames. Kept apart so it can be merged with beam or dropped if it gets confused with tower/spell explosions.
- **First models (2026-12-24, 57 labeled matches, 15 bases; b007, b012, b014 held out and never trained on):**
  - Crop classifier (MobileNetV3-small, held-out crops): treasure 35/38 (clear 21/21, partly hidden 14/17), beam body
    110/118, spark 15/17, 35 false hits on 2,924 negatives. The labels are learnable.
  - Full-frame detector (`yolo26n-pose`, 960 px, 40 epochs, 397 frames, last checkpoint; no checkpoint was picked on
    the held-out bases), 418 held-out frames at confidence 0.3: beams 38/50 (precision 0.60, foot error median
    14 px), treasures 19/45 (clear 16/23, precision 0.43), sparks 0/20. False alarm in 32 of 361 empty frames.
    62 ms per frame on the i5-12450H (PyTorch, not exported).
  - 33 of the 50 false alarms are in b012 (desert), mostly red rocks and blue-hooded archers taken for treasures. A few
    false alarms look like real treasures missing from the labels (`20261218_165645_b014` 0015.5,
    `20261129_135701_b007` 0015.6, `20261218_164440_b012` 0044.1); the labels and the scores above were left as is.
  - Not good enough on its own; replaced by the second round below. Keep the three bases out of training.
  - Weights: `dataset/runs/first/weights/last.pt` (gitignored). Training dependencies are declared inside the two
    scripts (`uv run tools/...`), never in `pyproject.toml`.
- **Second round (2026-12-24/25, Colab T4, 100 epochs each, same three held-out bases):** 75 more matches labeled by
  Claude and checked, all empty frames used: 2,114 training frames, 555 with marks (497 treasures, 625 beams, 70 sparks).
  Time per frame = PyTorch on the i5-12450H, idle PC.
- **Full held-out set (2026-12-25):** all frames of the three bases are now labeled: 1,278 frames (11 skipped), 1,074 of
  them empty, 191 treasures, 199 beams, 23 sparks. Confidence 0.3; "spots" = places to walk to (treasure or beam foot,
  within 80 px). Earlier scores on 418 of these frames are not comparable (`s960` had 46/65 spots there).

  | Model | Treasures | False | Clear ones | Beams | False | Spots | False | Empty frames with a false alarm | Time |
  |---|---|---|---|---|---|---|---|---|---|
  | first (26n, 960) | 111/191 | 71 | 89/119 | 148/199 | 143 | 176/263 | 192 | 121/1074 | 62 ms |
  | `n960` (26n, 960) | 118/191 | 3 | 88/119 | 147/199 | 55 | 174/263 | 40 | 19/1074 | 60 ms |
  | **`s960`** (26s, 960) | 127/191 | 12 | 97/119 | 165/199 | 71 | 197/263 | 60 | 33/1074 | 153 ms |
  | `s1280` (26s, 1280) | 130/191 | 16 | 96/119 | 167/199 | 89 | 201/263 | 79 | 43/1074 | 312 ms |

  - **Use `s960`**: `s1280` finds four more spots but has more false alarms and is twice as slow. `n960` is the fallback
    if the bot cannot afford the time: fewer false alarms, 23 fewer spots. Three models were compared on these bases, so
    the winner's score is slightly optimistic.
  - How the 861 new frames were labeled: first without any model output (118 treasures, 135 beams), then the places only
    a model had marked were checked by eye, which added 22 treasures and 11 beams. `s960` hints were used for the
    additions; `n960` and `s1280` showed no further missed treasure there. The same check on the
    417 older frames added 2 treasures with their beams; a few faint, doubtful light rays were left unmarked. On the labels before the additions the order is the same
    (spots 160 / 172 / 178 of 241 for `n960` / `s960` / `s1280`).
  - Time per frame depends on the PC's load: the same runs took 150 / 431 / 916 ms on a busy or throttled PC.
  - Scoring again: `test_preds.py <dir>` caches all models' detections (~30 min), `test_score.py <dir>` scores them in
    seconds (both in `dataset/colab/`, local only, run from the repo root with Ultralytics installed).
  - Foot error median 7-8 px (first model 15). Sparks 0/23 at 0.3 (70 examples): do not rely on them.
  - What `s960` misses: mostly treasures still inside the building's explosion, or covered by HUD buttons, cards and units.
    False alarms: purple aura and swirl glow, light rays on sand cracks.
  - Weights: `dataset/colab/models/{n960,s960,s1280}.pt` (gitignored; evaluate `s1280` with `--imgsz 1280`).
- **Speed test (2026-12-25, i5-12450H + Intel UHD, 12 real matches, 2 per setup, medians):** models exported to OpenVINO
  (fixed 960x544 input, FP32); same scores as PyTorch on the held-out set (`s960` 197/263 spots, `n960` 174/263, both on CPU
  and GPU). The bot played normally; the model ran on every frame in its own thread.

  | Capture | Model | Model time, game closed | Model time, in a match | Time between frames | Game FPS (two matches) |
  |---|---|---|---|---|---|
  | `screencap -p` (now) | - | - | - | 1.30 s | 49, 54 |
  | raw `exec-out` | - | - | - | 0.65 s | 44, 42 |
  | raw `exec-out` | `n960` GPU | 20 ms | 46 ms | 0.66 s | 52, 47 |
  | raw `exec-out` | **`s960` GPU** | 43-50 ms | 76 ms | 0.66 s | 51, 50 |
  | raw `exec-out` | `n960` CPU | 37-41 ms | 112 ms | 0.66 s | 45, 46 |
  | raw `exec-out` | `s960` CPU | 109-169 ms | 244 ms | 0.61 s | 43, 50 |

  - **Use `s960` on the integrated GPU, CPU as fallback.** The model never limits the frame rate; capture does. From the
    start of a capture to the result: ~0.55 s. FPS differences are within match-to-match noise.
  - Capture: the slow part of `device.shell("screencap")` is adbutils' shell transfer (raw 1.37 s), not the capture.
    `adb exec-out screencap` = 16-byte header + RGBA, pixel-identical to the PNG.
  - At ~0.6 s per frame the walk along the path must stay at ~1.3 s (`STEP_EVERY`), or "stalled" triggers too early.
  - Equal false alarms (~40 wrong spots): `s960` at 0.4 finds 188/263, `n960` at 0.3 finds 174/263.
  - Scripts in `dataset/speed/` (local only): `export.py`, `idle.py`, `match_test.py <rounds>` (starts on a running emulator).
- **Third round (2026-12-26/27): twice the marked frames, no better model. Keep `s960`.** Training set 4,072 frames, 1,018 marked
  (before: 555 marked): the 3,283 leftover frames (2,420 empty by the bar and the model, a rule that was right on 427 of
  427 held-out frames; 863 by eye, 368 doubtful ones left out) and 1,058 frames of the detour matches. `s960c` = 26s, 960 px,
  80 epochs, 3.7 h on a T4. Spots found / false ones on the held-out bases:

  | Model, confidence | Snow and forest (b007, b014) | Desert (b012) |
  |---|---|---|
  | `s960` 0.4 (**in the bot**) | 153/207, 22 | 35/56, 20 |
  | `s960c` 0.4 | 164/207, 30 | 34/56, 68 |
  | `s960c` 0.7 (same number of false ones) | 154/207, 22 | 32/56, 20 |

  - Its false alarms are desert sand edges and the desert's own light rays. b012 is the only desert base and is held out, so no
    model has trained on one. Before playing desert bases: collect frames of another desert base.
  - The held-out labels are not perfect: of 84 unmatched detections of both models, judged without knowing the model, 16 were
    real treasures, mostly labeled beams with the foot elsewhere. That does not change the order.
  - Labels were written by `dataset/colab/apply3.py` (backup of the old ones: `labels_backup.zip`); weights `models/s960c.pt`.
- **Training on Colab** (scripts in `dataset/colab/`, local only, except `train_colab.py` = `training/train_treasure.py`, published
  2026-12-27 because of the AGPL, user; `uvx --from google-colab-cli colab ...`, user signs in):
  `colab new -s rr2 --gpu T4`, then `colab exec -s rr2 --timeout 0 -f dataset/colab/kernel.py` in the background (waits for
  the data, then trains, which keeps the session alive), then in the CLI's Python (`uvx --from google-colab-cli python`)
  `push.py treasure_train.zip train_colab.py` and `watch.py <model>`. When done: `colab stop -s rr2`, check `colab usage`.
  - An idle session is reclaimed within minutes and its disk is lost: start `kernel.py` before uploading. Large single
    uploads fail (SSL); 2 MB parts in 4 threads take ~9 min for 390 MB.
  - One GPU session at a time; L4 and A100 were refused while the T4 was open. T4 is 1.32 units/h; per epoch 60 s (`n960`),
    90 s (`s960`), 165 s (`s1280`). Results stay on the Colab disk until `watch.py` fetches them, so keep the PC on.
  - Git Bash: set `MSYS_NO_PATHCONV=1`, `PYTHONUTF8=1`.

## 6. Açık işler

- **2x boost of Pal Farm and Blacksmith by video, checked hourly (user, 2027-01-01; waits for the user's screenshots of the buttons).**
  Found so far: dragging the castle map to its top left corner (3x swipe 400,300 -> 1250,780 in 250 ms) always ends in the same place.
  From there slow drags repeat within ~20 px: (700,750 -> 700,300, 1500 ms) puts the Pal Farm at (830,700); then
  (1000,780 -> 550,230, 1500 ms) and (900,600 -> 800,350, 1200 ms) put the Blacksmith at (680,410). A tap opens the building's menu. While
  boosted there is a purple ring around it and the time left at the top; an unboosted building (seen on the Farm) has a round purple
  arrow button as the first one of its menu. Unknown: what that button opens, and whether it can cost gems: not tapped.
  The TV button in the Blacksmith's window is only a YouTube tutorial.

- Faz 0 çıktısı: 24 saatlik gözetimli koşu + `tools/report.py` raporu.
- `btn_archer_boosted` template not captured yet.
- Food Shop purchase (`_buy_food_in_shop`, legacy flow) not verified on 12.9.0: where `SHOP_COORDS` (1540,508)
  lands and whether `btn_food` still matches. On the first `food_shop`/`food_shop_failed` event, check fail_debug.
- Food cost depends on the farming gear set (36 food/match on 2026-11-23); the bot taps the set before ATTACK.
- **Gear sets** (2026-12-29): `--farm-gear` (default 3, also for dropping trophies) and `--treasure-gear` (default 2), 1-5 = A-E in
  the game, chosen in the panel. A locked set has a dark coin with a "+" and a tap offers it for sale, so `_has_gear_set` checks the
  coin's brightness (`GEAR_BRIGHT` 160; 206-214 owned, 108 locked) and otherwise keeps the set in use. Checked live with sets 2, 3, 4
  and the locked 5 (`dataset/detour/gear_test.py`, local, does not attack).
- `btn_sell` konumu: ilk görüldüğünde (fail_debug) bölge ekle.
- Maç sonu altın OCR'ı tutarsız olabilir (ardışık maçlarda 1.09M → 0.96M → 2.31M); incele.
- Faz 1-4: `YOL_HARITASI.md`.

### The king walks in normal farming too (2026-12-27, user)

- `_start_farm_match` gives the match a `PathFollower` without a detector: same walk, keys and healing as in treasure mode.
  Only `--drop-trophies` still taps (10, 10). CONTINUE is looked for in every picture, because a touch would skip that screen.
- Why: a season quest asks for beasts. The defender's beast leaves his castle gate after the attacker's first crown (25 %,
  game wiki); a king who stays at the start never gets there. It shows as a green icon on the top bar and "Untamed ...".
- 8 test matches: all won, no death, 22-28 s each including the result screen, loop as before (~100 s). No beast came: probably none of
  these inactive low-trophy players has one. In all recorded treasure matches only b008, b011, b013
  and b016 had one: it came when the king was about halfway (icon x mostly 750-1000), after 18-35 s. None in 193 matches on the other bases.
- Evening run of the packaged app (2026-12-27, 600 trophies): 70 of 70 matches finished, no death, no restart, median loop
  101.9 s; the version without walking had 102.4 s over 70 matches. Matches took 19-50 s, median 22 s. No beast in the log or
  in the test frames (the log does not look for one).
- Key E (green ogre, no gem price) calls an "Avenger", not the beast. Tried in 3 matches, not used by the bot: its cost is unknown.
- Test script: `dataset/detour/farm_test.py <matches> <folder>` (local only).

### Searching an opponent in the ranked list (2026-12-28)

- Loop time rose from 83-86 s (median, 17-19 Dec) to 102 s. Phase by phase only the search was slower: 12 s -> 29 s. The top of the
  list is always the same few unattackable or active players; after 4 of them the bot scrolled (5-8 s) without looking at rows 5
  and 6, then went on with the rows of the old picture and sometimes tapped the wrong player.
- Now all rows of a picture are read before scrolling, and after a scroll a new picture is taken. 10 matches: median loop
  80 s without the first one, no scroll needed (without the free chest video; small sample).
- The list is back at its top after every visit to an opponent. `_scroll_count` = pages with nobody left, `_list_page` = page it
  shows now; the difference is scrolled. Tested with `FORCE=2` in `dataset/detour/farm_test.py` (local only).

## 7. Control panel app and release (2026-12-18)

- `app.py` is the single entry point: no arguments = control panel (`src/gui.py`, CustomTkinter);
  `--supervisor ...` / `--bot ...` run `supervisor.main()` / `bot.main()`. The packaged exe re-launches itself
  with those flags (`paths.python_command`), the source checkout runs `python -u supervisor.py` / `src/bot.py`.
- `src/paths.py`: `ROOT` = repo root, or the exe's folder when frozen (templates, `logs/`, `player_data.json`,
  `settings.json` all live there); `find_tesseract()` prefers the bundled `tesseract/` folder.
- The panel starts the supervisor with `CREATE_NO_WINDOW` and reads its stdout (the bot inherits the pipe);
  Stop = `taskkill /T /F` on the supervisor. LDPlayer's folder is put first on the child's PATH so `adb` works
  without a PATH setup. Stats come from `logs/matches.csv` rows written since Start.
  The activity box shows only lines matched by `gui.ACTIVITY`, reworded for players: a new bot message the player
  should see needs an entry there (every step, but no match scores, coordinates or taps inside a match; user's rule). Raw output is in `logs/bot_*.log`.
- The exe is a console program whose window `gui.hide_own_console()` hides: as a windowed program every `adb`
  call of the bot would flash a console window. Same reason `start.bat` runs `pythonw` for the panel but the
  panel runs `python.exe` for the supervisor.
- **Look (0.4.0):** every color, font and edge shape comes from a `Theme` in `src/themes.py`; a new theme is one more
  entry there. `src/widgets.py` paints backgrounds with Pillow (`paint`: round / chamfer / sketch edges, gradient,
  soft or offset shadow) because CustomTkinter only has plain rounded corners. `App._set_theme` destroys and rebuilds
  the whole window: anything shown must be restorable from `settings`, `values` (tiles; write with `_set_tile`) or
  `history` (activity). Start height must fit Sketchbook, whose font is the tallest (980x680 minimum).
- **Studio's glass look (2026-12-27, user: like Artlist, with glows and see-through cards):** `Theme.glass` -> `src/glass.py`.
  Tk has no transparency, so `Scene.paint` paints page lights, button halos and cards into one array and every widget
  shows its crop. Inside the window use `App._pane`, `_label` and `_picture`, never a bare `CTkFrame`/`CTkLabel`: those would
  show as flat boxes. Text boxes and entries stay opaque (an entry takes the color behind it). Dialogs have no scene and
  look flat. A full paint takes ~0.1 s.
- **No piece-by-piece drawing (2026-12-27, user):** Tk draws every widget as its own window. `widgets.Curtain` stops the
  screen output (WM_SETREDRAW), lets Tk finish the layout, paints everything and shows it at once: on opening, theme or
  mode change and while resizing. After building or moving many widgets call `self.curtain.up()`. Resizing runs at ~5-8 pictures a
  second; smoother than that needs another toolkit (e.g. a web page in a window, drawn by the graphics card).
- `docs/app.ico` is the exe icon; the window icon is painted per theme (`widgets.set_icon`).
- The app in `dist` can't be rebuilt while it runs: `.\build.ps1 -Out dist\new`. PyInstaller empties the folder before it fails, which
  broke the user's open app once (2026-12-27); `build.ps1` now refuses first.
- Build: `build.ps1` (PyInstaller onedir + En_Templates + Tesseract exe/dlls/eng.traineddata/license → zip).
  Release: push a tag `vX.Y.Z` → `.github/workflows/release.yml` builds on windows-latest (Tesseract from choco)
  and publishes `RR2Bot-Setup.exe` and `RR2Bot-windows.zip` with a fixed text.
- **Installer (2026-12-31):** `installer.iss` (Inno Setup 6, on Actions from choco) installs per user into
  `%LOCALAPPDATA%\Programs\RR2 Farm Bot`: `ROOT` is the exe's folder, so the app must be able to write there (Program Files would
  break it). An update deletes `_internal` and `En_Templates` first and keeps settings and logs; uninstalling asks about them.
  A file or folder the bot newly writes to `ROOT` must go into `Excludes` and `CurUninstallStepChanged` there. Setup refuses while
  the installed exe is open. Not signed: same blue Windows warning as the zip.
- **Update check (2027-01-01):** `src/updates.py` asks GitHub's `releases/latest` at start and every 6 h (30 min after a failure)
  and compares it with `version` in `pyproject.toml`, which `build.ps1` packs into `_internal`. What is new comes from
  `CHANGELOG.md` **at the release's tag**, all versions the user missed, because the release page text stays fixed and short.
  So its format matters: `## X.Y.Z` headings and `- ` items. The first item of the newest version is the notification's text.
  A version is announced once (`seen_version` in settings): notification, and a window that waits until the bot is stopped;
  the header button stays. Nothing is downloaded or replaced on its own. Copies up to 0.8.0 don't have the check.
- Notifications go through WinRT (`winrt-*` packages). Tried and dropped: the balloon of a tray icon (Shell_NotifyIcon) reports
  success, but Windows 11 never shows it. The icon must be a PNG, and Windows keeps the first icon it saw for an `APP_ID`.
- The video shows the zip, so "Download for Windows" stays the zip.
- Panel defaults (user, 2026-12-31): Farming, 600, pearls (melt above 100,000), storage 28M, favorites 2,000, only gems, Daylight.
- Pitfall: never test the packaged exe with `--supervisor`/`--bot` (other than `--help`) while a bot runs from
  the checkout: it really starts a bot, which restarts LDPlayer.
- Requirements stated in the README come from the code: `btn_archer` (boosted Archer card, pink glow) is the
  match-start anchor, so a boosted Archer in troop slot 1 is required; ATTACK_PREP taps the farming or treasure gear set
  (treasure).
- **Treasures mode** (2026-12-27): "Doing now" and the activity lines tell when the bot switches to farming and back. "This run"
  and "Today" replace the activity list with the summed rewards. The "Before you start" card hides while it runs.
- The app carries OpenVINO without its NPU parts and the readers for other model formats (`build.ps1`): zip 165 MB, was 116.
- **Gold storage** (user's rule, 2026-12-19): the player enters the storage size in the panel (2M-28M); "Melt above"
  can be at most 1M below it, and "Prioritize gold" means exactly that. A full storage reads exactly its size (28,000,000 in 109 rows), so
  `gold == --storage` once means full: the bot melts for the rest of the run, whatever gold does later. Guessing a full
  storage from gold that stops growing was tried and dropped (early alarms at 4-5M).
- **Earned gold / pearls** (`stats.earned`, user's rule): sum of the changes between matches, never below 0. Left out:
  gold falling over 1M or any fall in pearls (the player spent them), pearls rising over 1,200 at once (a melted pro
  item), and misread numbers. The hourly numbers use the same sum. Both gold numbers stop at the first full reading.
- **LDPlayer is launched from its own folder** (`cwd`): it keeps its start folder locked, and the app folder could not
  be deleted, updated or rebuilt while LDPlayer was open.
- **Output of the packaged exe:** it ignores `PYTHONUNBUFFERED`, so `app.py` turns on line buffering; without it the
  panel showed minutes of activity at once.
- **MELT can be inactive** for about 2 h after melting an expensive item (user): the bot then sells, by design.
- **Drop trophies:** `--drop-to N` ends the run at N trophies: bot exits with `paths.EXIT_DONE`, the supervisor stops
  too. A fall of over 300 trophies between two readings counts as a misread unless the next reading repeats it.
