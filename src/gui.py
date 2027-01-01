"""Control panel: pick a mode, set the limits, press Start. Runs supervisor.py underneath."""
import csv
import json
import os
import queue
import re
import subprocess
import sys
import threading
import time
import webbrowser
from collections import deque
from datetime import datetime
from tkinter import filedialog, messagebox

import customtkinter as ctk

import glass
import instance_lock
import treasure_log
import updates
from bot import find_ldconsole
from paths import FROZEN, LOCK_DIR, LOG_DIR, ROOT, find_tesseract, python_command
from stats import PEARL_STEP, STORAGE_MARGIN, earned, gold_earned
from themes import DEFAULT_THEME, THEMES
from widgets import Button, Chip, Curtain, Select, Surface, ThemePicker, family, mix, paint_logo, paint_mark, set_icon, tint_title_bar

APP_NAME = "RR2 Farm Bot"
SETTINGS_PATH = os.path.join(ROOT, "settings.json")
MATCHES_CSV = os.path.join(LOG_DIR, "matches.csv")
LOCKS = (os.path.join(LOCK_DIR, "supervisor.lock"), os.path.join(LOCK_DIR, "bot.lock"))
MAX_LOG_LINES = 1500

FARM, HUNT, DROP = "Farming", "Treasures", "Drop trophies"
ABOUT = {
    FARM: "Attacks players from the ranked list and opens the reward chests.",
    HUNT: "Attacks the easy bases in your Favorites and walks the king to the hidden treasures they drop.",
    DROP: "Loses matches quickly until your trophies are down to the number you pick, then stops.",
}
TROPHY_CHOICES = {
    FARM: [*range(400, 1600, 100), *range(1600, 4001, 200)],
    HUNT: [*range(1000, 4001, 200)],
    DROP: [*range(300, 1001, 100), *range(1200, 2001, 200), *range(2500, 6001, 500)],
}
RECOMMENDED = {FARM: 600, HUNT: 2000}
TROPHY_LABEL = {FARM: "Attack players up to", HUNT: "Attack favorites up to", DROP: "Drop to"}
CLICKED = "clicked"
TROPHY_KEY = {FARM: "trophy_filter", HUNT: "hunt_trophies", DROP: "drop_to"}
GOLD_MIN = 100_000
STORAGE_MIN, STORAGE_MAX = 2_000_000, 28_000_000
STORAGE_CHOICES = [f"{n:,}" for n in range(STORAGE_MIN, STORAGE_MAX + 1, 2_000_000)]
GOLD_CHOICES = (100_000, 500_000, 1_000_000, 2_000_000, 5_000_000, 10_000_000, 15_000_000, 20_000_000, 25_000_000)
GOLD, PEARLS = "Prioritize gold", "Prioritize pearls"
ALL, GEMS = "Everything", "Only gems"
COLLECT_ABOUT = {
    ALL: "The king goes to every treasure he sees.",
    GEMS: "The king goes to gems and avoids the rest, so that more of the day's 80 treasures are gems.",
}
HUNTING, FARMING = "Treasures", "Farming"
GEAR_SETS = ["1 (A)", "2 (B)", "3 (C)", "4 (D)", "5 (E)"]     # number in the bot, letter in the game
ACTIVITY_VIEW, RUN_VIEW, TODAY_VIEW = VIEWS = ("Activity", "This run", "Today")
DEFAULTS = {"mode": FARM, "trophy_filter": 600, "hunt_trophies": 2000, "gems_only": True, "farm_gear": 3, "hunt_gear": 2, "drop_to": 1000, "storage": STORAGE_MAX, "gold": 100_000,
            "ldplayer_dir": "", "ld_index": 0, "port": 5555, "theme": DEFAULT_THEME, "seen_version": ""}

SKIPPING, ONLINE = "skipping.", "is online right now, going back."
# Bot output -> what the player reads: every step in plain words, no match scores or coordinates, and nothing about
# the taps and searches inside a match. The first pattern that fits wins; lines not listed stay in the log files.
ACTIVITY = [(re.compile(pattern), text) for pattern, text in (
    # starting up
    (r"\[EMULATOR\] (Res|S)tarting LDPlayer", "Starting LDPlayer..."),
    (r"\[EMULATOR\] LDPlayer is already open", "LDPlayer is already open."),
    (r"\[EMULATOR\] Set LDPlayer to", "Set LDPlayer to 1600x900 and turned on ADB."),
    (r"\[EMULATOR\] Android is in", "Switching LDPlayer to English, this takes half a minute, only once..."),
    (r"\[EMULATOR\] Could not (.*)", r"Could not \1"),
    (r"^Connecting to emulator", "Connecting to LDPlayer..."),
    (r"^Connected to device", "Connected to LDPlayer."),
    (r"\[ADB\] Resolution mismatch", "Setting the screen to 1600x900."),
    (r"\[ADB\] (Launching game|Could not resolve launcher)", "Opening Royal Revolt 2..."),
    (r"\[INTERRUPT\] Game is downloading", "The game is downloading files..."),
    (r"^(Failed to capture screen|No ADB devices)", "No picture from LDPlayer, trying again..."),
    (r"\[HOME\] The game is still loading", "The game is loading..."),
    # castle
    (r"\[HOME\] Searching for forge", "Checking the castle screen..."),
    (r"\[HOME\] .*(Pressing btn_close|Connected another device)", "Closing a pop-up."),
    (r"\[HOME\] .*(btn_collect|btn_big_collect)", "Collecting a reward."),
    (r"\[HOME\] Match #.* collecting", "Collecting resources from the castle."),
    (r"\[HOME\] Forge icon found", "Opening the opponent search."),
    (r"\[EVENT\] king_claim", "Collected a king reward."),
    (r"\[EVENT\] shop_closed", "The shop was open: closed it."),
    (r"\[EVENT\] storage_full", "Your gold storage is full: melting items for pearls from now on."),
    # finding an opponent
    (r"own trophies=(\d+)", r"You have \1 trophies."),
    (r"\[TROPHY_MENU\] Adjusting", "Setting the trophy range..."),
    (r"\[TROPHY_MENU\] Search button found", "Searching for opponents..."),
    (r"^List scrolled", "Scrolling down the list."),
    (r"^Player detected: \[(.*)\], active: True", r"\1 was online recently, skipping."),
    (r"^Player detected: \[(.*)\], .*unattackable: True", r"\1 can't be attacked, skipping."),
    (r"^Player detected: \[(.*)\]", r"Opponent found: \1"),
    (r"\[FILTERED_RANKS\] Could not read player name", "Couldn't read a player's name, skipping."),
    (r"\[SCROLL\] List appears exhausted", "End of the list, searching again."),
    (r"\[ATTACK_PREP\] Waiting", "Opening the attack screen..."),
    (r"\[ATTACK_PREP\] Attack button found", "Attacking."),
    (r"\[ATTACK_PREP\] Attack button is gray", "This player can't be attacked, going back."),
    (r"\[ATTACK_PREP\] .*(marked active|backing out)", "The attack didn't open, going back."),
    (r"\[GAME_LOAD\] Waiting", "Loading the match..."),
    (r"\[GAME_LOAD\] Active player! '(.*)' marked", r"\1 is online right now, going back."),
    (r"\[GAME_LOAD\] Active player", "That player is online right now, going back."),
    # match and rewards
    (r"\[GAME_LOAD\] Archer button visible", "Match started."),
    (r"\[IN_GAME\] Drop-trophies", "Giving up the match."),
    (r"\[IN_GAME\] Match ended", "Match finished."),
    (r"\[EVENT\] hero_died: at the castle", "The hero fell at the castle, that still counts."),
    (r"\[EVENT\] hero_died: on the path .*banned", "The hero died on the way for the second time: this base is left out from now on."),
    (r"\[EVENT\] hero_died", "The hero died, retreating."),
    # treasures
    (r"\[ATTACK_PREP\] Gear set (\d) is locked", r"Gear set \1 is locked in the game: keeping the gear in use."),
    (r"\[HOME\] .*opening Community", "Opening your Favorites."),
    (r"\[FAVORITES\] Attacking base \S+ \((\d+) trophies\)", r"Attacking a favorite with \1 trophies."),
    (r"\[TREASURE\] treasure left behind", "Going back for a treasure."),
    (r"\[TREASURE\] base .*, collected (\d+) of (\d+) treasures", r"Match finished: collected \1 of \2 treasures."),
    (r"\[TREASURE\] reward: (.*)", r"Treasure: \1"),
    (r"\[TREASURE\] no treasure model|openvino is not installed", "The treasure model is missing: the king only walks the path."),
    (r"\[EVENT\] treasure_dry.* until (\S+)", r"TODAY'S TREASURES ARE FINISHED: farming normally until \1, then back to treasures."),
    (r"\[EVENT\] treasure_farm", "No favorite can be attacked: SWITCHED TO NORMAL FARMING for 30 minutes."),
    (r"\[EVENT\] treasure_hunt", "SWITCHED BACK TO HUNTING TREASURES."),
    (r"\[EVENT\] treasure_base_busy", "That player is online right now, going back."),
    (r"\[EVENT\] treasure_nav_lost", "Couldn't find the Favorites, starting again from the castle."),
    (r"\[COF\] Opening chest \((\d)/(\d)\)", r"Opening chest \1 of \2."),
    (r"\[COF\] Melt \(gold=([\d,]+)\)", r"Melted an item for pearls (you have \1 gold)."),
    (r"\[COF\] Melt ", "Melted an item for pearls."),
    (r"\[COF\] Sell \(Melt not available\)", "Sold an item for gold (melting isn't available right now)."),
    (r"\[COF\] Sell", "Sold an item for gold."),
    (r"\[COF\] Match #(\d+) ", r"Match \1 done, back to the castle."),
    (r"\[EVENT\] drop_target_reached: (\d+)", r"Done: you are at \1 trophies."),
    # free chest for a video
    (r"\[VIDEO\] Opening the gift box", "Looking for the free video chest."),
    (r"\[VIDEO\] The free chest is not ready", "The free video chest isn't ready yet."),
    (r"\[VIDEO\] (\d+) videos watched today", r"\1 videos watched today: no more until tomorrow."),
    (r"\[EVENT\] video_watched", "Watched a video for a free chest."),
    (r"\[EVENT\] video_failed", "The video for the free chest didn't work, trying again later."),
    # waiting and recovering
    (r"\[EVENT\] break_time", "The game asks for a break: waiting, then continuing."),
    (r"\[BREAK\] Over", "The break is over."),
    (r"\[EVENT\] food_collected", "Out of food: collected it from the farms."),
    (r"\[EVENT\] food_shop:", "Out of food: buying some with tokens."),
    (r"\[EVENT\] food_shop_failed", "Couldn't buy food in the shop."),
    (r"\[EVENT\] food_empty", "Out of food: waiting for the farms to refill."),
    (r"\[EVENT\] (forced_update|play_store_in_front)", "The game needs an update: installing it."),
    (r"\[EVENT\] update_installed", "The game is updated."),
    (r"\[EVENT\] update_failed", "The game could not be updated."),
    (r"\[RESYNC\] \d+ consecutive misses", "Not sure which screen is open, checking..."),
    (r"\[EVENT\] game_restart", "Something got stuck: restarting the game."),
    (r"\[EVENT\] no_screen", "No picture from LDPlayer, reconnecting..."),
    (r"\[EVENT\] ldplayer_restart", "LDPlayer stopped responding: restarting it."),
    (r"\[EVENT\] startup_failed", "Could not connect to LDPlayer."),
    (r"\[SUPERVISOR\].* restarting in (\d+)s", r"The bot stopped, starting it again in \1 s."),
    (r"\[SUPERVISOR\].* another supervisor", "Another bot is already running on this PC."),
    (r"\[ERROR\] (.*)", r"\1"),
)]
OWN_TROPHIES = re.compile(r"own trophies=(\d+)")

STATUS_COLOR = {"Stopped": "muted", "Starting": "warn", "Running": "ok", "Stopping": "warn"}     # Theme field
VALUE_COLOR = {"Gold": "gold", "Pearls": "pearl", "Gems": "bad"}
WINDOW, MIN_WINDOW = (1120, 700), (980, 680)


def load_settings():
    s = dict(DEFAULTS)
    try:
        with open(SETTINGS_PATH, encoding="utf-8") as f:
            s.update({k: v for k, v in json.load(f).items() if k in DEFAULTS})
    except (OSError, ValueError):
        pass
    if s["mode"] not in ABOUT:          # settings of 0.2.0
        s["mode"] = FARM
    if s["theme"] not in THEMES:
        s["theme"] = DEFAULT_THEME
    return s


def save_settings(s):
    try:
        with open(SETTINGS_PATH, "w", encoding="utf-8") as f:
            json.dump(s, f, indent=2)
    except OSError:
        pass


def parse_int(text):
    digits = "".join(ch for ch in str(text) if ch.isdigit())
    return int(digits) if digits else None


def short_number(n):
    if n is None:
        return "–"
    if abs(n) >= 1_000_000:
        return f"{n / 1_000_000:.2f}M"
    return f"{round(n):,}"


def detect_ldplayer_dir():
    exe = find_ldconsole()
    return os.path.dirname(exe) if exe else ""


def bot_running_elsewhere():
    return any(instance_lock.is_held(p) for p in LOCKS)


def run_stats(since, storage):
    """What the tiles show, from the logs/matches.csv rows written after `since`."""
    matches, last, series = 0, since, {"gold": [], "pearls": []}
    try:
        with open(MATCHES_CSV, encoding="utf-8", newline="") as f:
            for row in csv.DictReader(f):
                try:
                    t = datetime.strptime(row["time"], "%Y-%m-%d %H:%M:%S").timestamp()
                except (KeyError, ValueError):
                    continue
                if t < since:
                    continue
                matches, last = matches + 1, t
                for name, samples in series.items():
                    if row.get(name):
                        samples.append((t, int(row[name])))
    except OSError:
        pass
    # total time / matches, up to the last finished match so that it doesn't creep up during one
    loop = round((last - since) / matches) if matches else None
    stats = {"Matches": str(matches), "Average loop": f"{loop // 60}:{loop % 60:02d}" if matches else "–"}
    for name, (total, rate) in (("Gold", gold_earned(series["gold"], storage)),
                                ("Pearls", earned(series["pearls"], PEARL_STEP))):
        stats[f"{name} earned"] = short_number(total)
        stats[f"{name} / hour"] = short_number(rate)
    return stats


def hunt_stats(since):
    """The tiles of the treasure mode that count this run."""
    run = treasure_log.matches(since)
    got = sum(m["collected"] for m in run)
    hours = hunting_time(since) / 3600
    return {"Treasures this run": f"{got} of {sum(m['dropped'] for m in run)}" if run else "–",
            "Treasures / hour": f"{got / hours:.0f}" if hours else "–"}


def today_stats():
    """The tiles of the treasure mode that count the game's day: from the files, so Stop or closing the app keeps them."""
    day = treasure_log.day_start()
    today = treasure_log.matches(day)
    return {"Treasures today": f"{sum(m['collected'] for m in today)}" + (" · finished" if treasure_log.ran_dry() else
                                                                f" / ~{treasure_log.DAILY_LIMIT}"),
            "Gems today": f"{sum(i['amount'] for i in treasure_log.items(day) if i['kind'] == 'gem'):,}"}


def hunting_time(since):
    """Seconds of this run spent on treasure matches, with everything between them."""
    total = 0
    try:
        with open(MATCHES_CSV, encoding="utf-8", newline="") as f:
            for row in csv.DictReader(f):
                if row.get("trophy_filter") == "treasure" and row["time"] >= datetime.fromtimestamp(since).strftime(
                        "%Y-%m-%d %H:%M:%S"):
                    total += float(row["loop_s"] or 0)
    except (OSError, ValueError, KeyError):
        pass
    return total


def treasure_lines(since):
    """The rewards since then, one line each."""
    return [f"{i['name']}\t+{i['amount']:,}" + (f"   ({i['times']} matches)" if i["times"] > 1 else "")
            for i in treasure_log.items(since)]


class Activity:
    """Turns bot output into the lines of the activity list, without repeats."""

    def __init__(self):
        self.last = None
        self.skipped = set()        # players already reported while looking for this opponent

    def read(self, line):
        for pattern, text in ACTIVITY:
            m = pattern.search(line)
            if m:
                break
        else:
            return None
        text = m.expand(text)
        if text == "Match started.":
            self.skipped.clear()
        if text.endswith((SKIPPING, ONLINE)):
            # the list is read again after every try: the same players would come up each time
            player = m.group(1) if m.groups() else text
            if player in self.skipped:
                return None
            self.skipped.add(player)
        if text == self.last:
            return None
        self.last = text
        return text


class App(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.settings = load_settings()
        if not self.settings["ldplayer_dir"] or not os.path.isdir(self.settings["ldplayer_dir"]):
            self.settings["ldplayer_dir"] = detect_ldplayer_dir()
        self.proc = None
        self.started_at = None
        self.lines = queue.Queue()
        self.activity = Activity()
        self.status = "Stopped"
        self.history = deque(maxlen=MAX_LOG_LINES)      # what the activity list shows, kept for a theme change
        self.values = {}                                # and what the tiles show
        self.view, self.found_lines = ACTIVITY_VIEW, None
        self.theme = THEMES[self.settings["theme"]]
        self.scene = None                               # the painted window of glass themes
        self.news = queue.Queue()                       # from the update check: an Update, or CLICKED on its notification
        self.new_version, self.show_news = None, False  # show_news: open the window about it as soon as nothing is in the way

        self.title(APP_NAME)
        self.geometry("{}x{}".format(*WINDOW))
        self.minsize(*MIN_WINDOW)
        self.grid_columnconfigure(0, weight=0, minsize=400)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(1, weight=1)

        self.attributes("-alpha", 0)                    # shown when everything is painted
        self.curtain = Curtain(self)
        self._build()
        self.after(60, self._reveal)
        self._log_line("Ready. Press Start and the bot will open LDPlayer and the game for you.")
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(200, self._pump)
        self.after(1000, self._tick)
        updates.watch(self.news.put)

    # ── layout ────────────────────────────────────────────────────────────────
    def _build(self):
        t = self.theme
        ctk.set_appearance_mode("dark" if t.dark else "light")
        self.configure(fg_color=t.page)
        if t.glass:
            self.scene = glass.Scene(self, t)
            glass.Pane(self).place(x=0, y=0, relwidth=1, relheight=1)      # the page itself
        self.gap = 16 - t.inset             # the shadow is part of the card's box
        self._build_header()
        self._build_settings()
        self._build_status()
        self._show_mode()
        self._refresh_checks()
        self._set_status(self.status)
        self._lock_form(self.proc is not None)
        self.after(50, lambda: tint_title_bar(self, t))
        set_icon(self, t)

    def _reveal(self):
        self.curtain.up()
        self.attributes("-alpha", 1)

    def _set_theme(self, name):
        if name == self.theme.name:
            return
        self.curtain.down()
        self.settings["gold"] = parse_int(self.gold.get()) or self.settings["gold"]
        self.settings["storage"] = parse_int(self.storage.get()) or self.settings["storage"]
        self.settings["theme"], self.theme = name, THEMES[name]
        if self.scene:
            self.scene.close()
        for child in self.winfo_children():
            child.destroy()
        self._build()
        self._show_log()
        self.curtain.up()
        saved = load_settings()             # only the theme: the form is saved on Start and on closing
        save_settings({**saved, "theme": name})

    def _font(self, size, weight="normal"):
        return ctk.CTkFont(family(self, self.theme), size + self.theme.size, weight)

    def _pane(self, parent):
        """An invisible frame to lay things out in."""
        if getattr(parent.winfo_toplevel(), "scene", None):
            return glass.Pane(parent)
        return ctk.CTkFrame(parent, fg_color="transparent")

    def _picture(self, parent, paint_it, size, back):
        """A small picture; paint_it(pixels, back) paints it, back=None means see-through."""
        n = round(size * self._get_window_scaling())
        if getattr(parent.winfo_toplevel(), "scene", None):
            return glass.Text(parent, image=paint_it(n, None))
        return ctk.CTkLabel(parent, text="", height=20, image=ctk.CTkImage(paint_it(n, back), size=(size, size)))

    def _label(self, parent, text="", size=13, weight="normal", color=None, height=18, **kwargs):
        if getattr(parent.winfo_toplevel(), "scene", None):
            return glass.Text(parent, text, self._font(size, weight), color or self.theme.text, height=height, **kwargs)
        return ctk.CTkLabel(parent, text=text, font=self._font(size, weight), text_color=color or self.theme.text,
                            height=height, **kwargs)

    def _title(self, parent, text):
        return self._label(parent, text.upper() if self.theme.caps else text, 12 if self.theme.caps else 14, "bold",
                           self.theme.muted)

    def _card(self, **grid):
        """A card on the page. Returns the frame to fill."""
        t = self.theme
        card = Surface(self, t, t.card, t.page, line=t.line, shadow=t.shadow)
        card.grid(sticky="nsew", **grid)
        inside = self._pane(card)
        inside.pack(fill="both", expand=True, padx=18 + t.inset, pady=16 + t.inset)
        return inside

    def _build_header(self):
        t = self.theme
        head = self._pane(self)
        head.grid(row=0, column=0, columnspan=2, sticky="ew", padx=24, pady=(18, 16 - t.inset))
        self._picture(head, lambda n, back: paint_logo(n, t, back), 46, t.page).pack(side="left", padx=(0, 12))
        names = self._pane(head)
        names.pack(side="left")
        self._label(names, APP_NAME, 23, "bold", height=28).pack(anchor="w")
        self._label(names, f"Royal Revolt 2 on LDPlayer · {updates.current_version()}", 13, color=t.muted).pack(anchor="w")
        self.status_chip = Chip(head, t, t.page)
        self.status_chip.pack(side="right")
        ThemePicker(head, t, THEMES, self._set_theme).pack(side="right", padx=(0, 20))
        self.update_btn = Button(head, t, "", self._open_update, kind="go", outer=t.page, height=34, width=140, size=13)
        self._show_update_button()

    def _build_settings(self):
        t = self.theme
        space = 10 if t.shape == "sketch" else 16      # the handwriting is taller
        card = self._card(row=1, column=0, padx=(24 - t.inset, self.gap // 2), pady=(0, 24 - t.inset))

        def pair(parent, names, command):
            row = self._pane(parent)
            row.pack(fill="x", pady=(6, 0))
            row.grid_columnconfigure(tuple(range(len(names))), weight=1, uniform="pair")
            buttons = {}
            for i, name in enumerate(names):
                buttons[name] = Button(row, t, name, lambda n=name: command(n), size=14 if len(names) < 3 else 12)
                n = len(names)
                buttons[name].grid(row=0, column=i, sticky="ew", padx=(10 * i / n, 10 * (n - 1 - i) / n))
            return buttons

        self._title(card, "Mode").pack(anchor="w")
        self.mode = pair(card, ABOUT, self._on_mode)
        self.mode_about = self._label(card, wraplength=330, justify="left", color=t.muted)
        self.mode_about.pack(anchor="w", pady=(8, 0))

        limits = self.limits = self._pane(card)
        limits.pack(fill="x", pady=(space, 0))
        limits.grid_columnconfigure(0, weight=9, uniform="limits")
        limits.grid_columnconfigure(1, weight=5, uniform="limits")
        self.trophy_title = self._title(limits, "")
        self.trophy_title.grid(row=0, column=0, sticky="w")
        self.trophies = Select(limits, t, command=self._on_trophies)
        self.trophies.grid(row=1, column=0, sticky="ew", padx=(0, 5), pady=(6, 0))
        self._title(limits, "Gear set").grid(row=0, column=1, sticky="w", padx=(5, 0))
        self.gear = Select(limits, t, GEAR_SETS, self._on_gear)
        self.gear.grid(row=1, column=1, sticky="ew", padx=(5, 0), pady=(6, 0))

        self.hunt_only = self._pane(card)
        self._title(self.hunt_only, "Collect").pack(anchor="w", pady=(space, 0))
        self.collect = pair(self.hunt_only, (ALL, GEMS), lambda n: self._set_hunt("gems_only", n == GEMS))
        self.collect_about = self._label(self.hunt_only, color=t.muted, wraplength=330, justify="left")
        self.collect_about.pack(anchor="w", pady=(8, 0))
        self._title(self.hunt_only, "When the day's treasures are finished").pack(anchor="w", pady=(space, 0))
        self._label(self.hunt_only, "The bot switches to normal farming with your Farming settings, and goes back to "
                                    "treasures on the next day.", color=t.muted, wraplength=330,
                    justify="left").pack(anchor="w", pady=(8, 0))

        self.farm_only = self._pane(card)
        self._title(self.farm_only, "Priority").pack(anchor="w", pady=(space, 0))
        self.priority = pair(self.farm_only, (GOLD, PEARLS), lambda n: self._set_gold(self._priority_gold(n)))
        row = self._pane(self.farm_only)
        row.pack(fill="x", pady=(space, 0))
        row.grid_columnconfigure((0, 1), weight=1, uniform="gold")
        self.storage = Select(row, t, STORAGE_CHOICES, lambda _: self._on_storage(), editable=True)
        self.gold = Select(row, t, command=lambda _: self._show_priority(), editable=True)
        for i, (text, box) in enumerate((("Your gold storage", self.storage), ("Melt above", self.gold))):
            pad = (0, 5) if i == 0 else (5, 0)
            self._title(row, text).grid(row=0, column=i, sticky="w", padx=pad)
            box.grid(row=1, column=i, sticky="ew", padx=pad, pady=(6, 0))
        self.storage.on_key("<FocusOut>", lambda _: self._on_storage())
        self.storage.on_key("<Return>", lambda _: self._on_storage())
        self.gold.on_key("<KeyRelease>", lambda _: self._show_priority())
        self._label(self.farm_only, "Items you win are sold for gold. Once you have more gold than "
                                    "\"Melt above\", they are melted for pearls.", color=t.muted, wraplength=330,
                    justify="left").pack(anchor="w", pady=(8, 0))
        self.storage.set(f"{self.settings['storage']:,}")
        self._set_gold(self.settings["gold"])
        self._on_storage()

        self.start_btn = Button(card, t, "Start", self._start_stop, kind="go", height=54, size=19)
        self.start_btn.pack(side="bottom", fill="x")
        self.adv_btn = Button(card, t, "Advanced settings", self._open_advanced, kind="plain", height=36, size=13,
                              weight="normal")
        self.adv_btn.pack(side="bottom", fill="x", pady=(10, 10))

    def _open_advanced(self):
        AdvancedDialog(self)

    def _build_status(self):
        t = self.theme
        side = self._pane(self)
        side.grid(row=1, column=1, sticky="nsew", padx=(self.gap - self.gap // 2, 24 - t.inset), pady=(0, 24 - t.inset))
        side.grid_columnconfigure(0, weight=1)
        side.grid_rowconfigure(2, weight=1)
        self.tile_box = self._pane(side)
        self.tile_box.grid(row=0, column=0, sticky="ew", padx=t.inset, pady=(t.inset, 0))
        self.tiles = {}

        def card(row, pad):
            box = Surface(side, t, t.card, t.page, line=t.line, shadow=t.shadow)
            box.grid(row=row, column=0, sticky="nsew", pady=pad)
            inside = self._pane(box)
            inside.pack(fill="both", expand=True, padx=18 + t.inset, pady=14 + t.inset)
            return inside

        start = card(1, (12 - t.inset, 0))
        self.start_card = start.master
        self._title(start, "Before you start").pack(anchor="w", pady=(0, 6))
        self.checks = self._pane(start)
        self.checks.pack(fill="x")

        activity = card(2, (self.gap, 0) if not t.inset else (max(0, 14 - 2 * t.inset), 0))
        bar = self._pane(activity)
        bar.pack(fill="x", pady=(0, 8))
        self.log_title = self._title(bar, "Activity")
        self.log_title.pack(side="left")
        self.views = self._pane(bar)
        self.view_buttons = {}
        for name in VIEWS:
            b = Button(self.views, t, name, lambda n=name: self._show_view(n), height=30, width=88, size=12, weight="normal")
            b.pack(side="left", padx=(0, 6))
            self.view_buttons[name] = b
        Button(bar, t, "Open logs folder", self._open_logs, kind="plain", height=30, width=140, size=12,
               weight="normal").pack(side="right")
        well, self.log_pad = activity, dict(padx=10, pady=10) if t.glass else {}
        if t.glass:                         # a text box cannot be see-through: it lies in a dark one
            well = Surface(activity, t, t.log, t.card, radius=12)
            well.pack(fill="both", expand=True)
        self.log = ctk.CTkTextbox(well, font=self._font(13), wrap="word", height=60, fg_color=t.log,
                                  text_color=t.text, corner_radius=0 if t.glass else 8, border_width=0,
                                  scrollbar_button_color=mix(t.log, t.text, 0.25),
                                  scrollbar_button_hover_color=mix(t.log, t.text, 0.45))
        self.log.pack(fill="both", expand=True, **self.log_pad)
        self.log.tag_config("time", foreground=t.muted)
        tab = round(self._font(13).measure("00:00:00") * self._get_window_scaling()) + 12
        self.log.configure(tabs=tab)
        self.log.tag_config("line", lmargin2=tab)
        self.log.bind("<Configure>", lambda _: self.log.see("end"))
        self.log.configure(state="disabled")
        self.found = ctk.CTkTextbox(well, font=self._font(13), wrap="word", height=60, fg_color=t.log,
                                    text_color=t.text, corner_radius=0 if t.glass else 8, border_width=0,
                                    scrollbar_button_color=mix(t.log, t.text, 0.25),
                                    scrollbar_button_hover_color=mix(t.log, t.text, 0.45))
        self.found.configure(tabs=round(300 * self._get_window_scaling()), state="disabled")

    # ── settings ──────────────────────────────────────────────────────────────
    def _on_mode(self, mode):
        if mode != self.settings["mode"]:
            self.settings["mode"] = mode
            self.values.clear()
            self._show_mode()
            self._refresh_checks()
            self.curtain.up()

    def _set_hunt(self, key, on):
        self.settings[key] = on
        self._show_hunt()

    def _show_hunt(self):
        collect = GEMS if self.settings["gems_only"] else ALL
        for name, b in self.collect.items():
            b.configure(kind="on" if name == collect else "off")
        self.collect_about.configure(text=COLLECT_ABOUT[collect])

    def _show_view(self, view):
        """Activity, or the treasures of this run / of today, in the same place."""
        self.view = view
        for name, b in self.view_buttons.items():
            b.configure(kind="on" if name == view else "off")
        if view == ACTIVITY_VIEW:
            self.found.pack_forget()
            self.log.pack(fill="both", expand=True, **self.log_pad)
            return
        self.log.pack_forget()
        self.found.pack(fill="both", expand=True, **self.log_pad)
        self.found_lines = None
        self._refresh_found()

    def _refresh_found(self):
        if self.view == ACTIVITY_VIEW:
            return
        since = treasure_log.day_start() if self.view == TODAY_VIEW else self.started_at
        lines = treasure_lines(since) if since else []
        lines = lines or ["No treasures yet." if since else "Press Start: the treasures of the run are listed here."]
        if lines == self.found_lines:
            return
        self.found_lines = lines
        self.found.configure(state="normal")
        self.found.delete("1.0", "end")
        self.found.insert("end", "\n".join(lines))
        self.found.configure(state="disabled")

    def _show_mode(self):
        mode = self.settings["mode"]
        for name, b in self.mode.items():
            b.configure(kind="on" if name == mode else "off")
        self.mode_about.configure(text=ABOUT[mode])
        title = TROPHY_LABEL[mode]
        self.trophy_title.configure(text=title.upper() if self.theme.caps else title)
        self.trophies.configure(values=[self._trophy_text(n) for n in TROPHY_CHOICES[mode]])
        self.trophies.set(self._trophy_text(self.settings[TROPHY_KEY[mode]]))
        self.gear.set(GEAR_SETS[self.settings[self._gear_key()] - 1])
        self.farm_only.pack_forget()
        self.hunt_only.pack_forget()
        if mode == HUNT:
            self.log_title.pack_forget()
            self.views.pack(side="left")
        else:
            self.views.pack_forget()
            self.log_title.pack(side="left")
        self._show_view(self.view if mode == HUNT else ACTIVITY_VIEW)
        if mode == HUNT:
            self.hunt_only.pack(fill="x", after=self.limits)
            self._show_hunt()
            self._show_tiles(("Running for", "Matches", "Average loop", "Doing now"),
                             ("Treasures this run", "Treasures / hour", "Treasures today", "Gems today"),
                             ("Gold earned", "Gold / hour", "Pearls earned", "Pearls / hour"))
            self._show_today()
        elif mode == FARM:
            self.farm_only.pack(fill="x", after=self.limits)
            self._show_tiles(("Running for", "Matches", "Average loop"),
                             ("Gold earned", "Gold / hour", "Pearls earned", "Pearls / hour"))
        else:
            self._show_tiles(("Running for", "Matches", "Average loop"), ("Trophies now", "Drop to"))
            self._set_tile("Drop to", f"{self.settings['drop_to']:,}")

    def _show_tiles(self, *rows):
        t = self.theme
        for child in self.tile_box.winfo_children():
            child.destroy()
        self.tiles, count = {}, 0
        for r, names in enumerate(rows):
            row = self._pane(self.tile_box)     # own columns, so each row is split evenly
            row.pack(fill="x", pady=(0 if r == 0 else 10, 0))
            row.grid_columnconfigure(tuple(range(len(names))), weight=1, uniform="tile")
            for c, name in enumerate(names):
                fill = t.tiles[count % len(t.tiles)]
                count += 1
                tile = Surface(row, t, fill, t.page, line=t.line, radius=min(t.card_radius, 14), width=1)
                n = len(names)              # 10 between tiles, shared so that all come out equally wide
                tile.grid(row=0, column=c, sticky="ew", padx=(10 * c / n, 10 * (n - 1 - c) / n))
                self._label(tile, name, 12, color=t.muted).pack(anchor="w", padx=14, pady=(10, 0))
                value = self._label(tile, self.values.get(name, "–"), 21, "bold", height=28,
                                    color=getattr(t, VALUE_COLOR.get(name.split()[0], "text")))
                value.pack(anchor="w", padx=14, pady=(0, 9))
                self.tiles[name] = value

    def _show_today(self):
        for name, value in today_stats().items():
            self._set_tile(name, value)

    def _set_tile(self, name, text):
        self.values[name] = text
        self.tiles[name].configure(text=text)

    def _trophy_text(self, n):
        return f"{n:,}" + (" (recommended)" if n == RECOMMENDED.get(self.settings["mode"]) else "")

    def _gear_key(self):
        """Dropping trophies uses the farming gear too."""
        return "hunt_gear" if self.settings["mode"] == HUNT else "farm_gear"

    def _on_gear(self, text):
        self.settings[self._gear_key()] = GEAR_SETS.index(text) + 1
        self._refresh_checks()

    def _on_trophies(self, text):
        mode = self.settings["mode"]
        self.settings[TROPHY_KEY[mode]] = parse_int(text)
        if mode == DROP:
            self._set_tile("Drop to", f"{parse_int(text):,}")

    def _set_gold(self, gold):
        self.gold.set(f"{gold:,}")
        self._show_priority()

    def _priority_gold(self, name):
        return GOLD_MIN if name == PEARLS else self.settings["storage"] - STORAGE_MARGIN

    def _on_storage(self):
        """The gold limit can't pass the storage size minus the margin, and follows it in gold priority."""
        storage = parse_int(self.storage.get())
        storage = self.settings["storage"] if storage is None else min(max(storage, STORAGE_MIN), STORAGE_MAX)
        gold = parse_int(self.gold.get()) or GOLD_MIN
        followed = gold == self._priority_gold(GOLD)
        self.settings["storage"] = storage
        self.storage.set(f"{storage:,}")
        top = self._priority_gold(GOLD)
        self.gold.configure(values=[f"{n:,}" for n in GOLD_CHOICES if n < top] + [f"{top:,}"])
        self._set_gold(top if followed or gold > top else gold)

    def _show_priority(self):
        """The button whose amount is in the gold box is lit, otherwise both are dim."""
        gold = parse_int(self.gold.get())
        for name, b in self.priority.items():
            on = gold == self._priority_gold(name)
            b.configure(kind="on" if on else "off")

    def _refresh_checks(self):
        ld = self.settings["ldplayer_dir"]
        ld_ok = os.path.exists(os.path.join(ld, "ldconsole.exe")) and os.path.exists(os.path.join(ld, "adb.exe"))
        ocr_ok = find_tesseract() is not None
        t = self.theme
        ok, bad, todo = ("check", t.ok), ("cross", t.bad), ("dot", t.muted)
        lines = [
            (ok, "LDPlayer found. The bot sets its screen size, language and ADB itself") if ld_ok else (bad, "LDPlayer not found: set its folder in Advanced settings"),
            (todo, "Royal Revolt 2 is installed in it and you are logged in to your account"),
            (todo, f"Boosted Archer in troop slot 1, your farming gear in gear set {self.settings['farm_gear']}"),
        ]
        if self.settings["mode"] == HUNT:
            lines.append((todo, "Easy bases with many towers in your Favorites, treasure gear in gear set "
                          f"{self.settings['hunt_gear']}"))
        if not ocr_ok:
            lines.insert(1, (bad, "Tesseract OCR not found: run start.bat to install it"))
        for child in self.checks.winfo_children():
            child.destroy()
        for (mark, color), text in lines:
            row = self._pane(self.checks)
            row.pack(fill="x", pady=1)
            self._picture(row, lambda n, back, m=mark, c=color: paint_mark(m, n, c, back), 16, t.card).pack(side="left", padx=(0, 8))
            self._label(row, text, 13, color=t.bad if mark == "cross" else None).pack(side="left")
        return ld_ok, ocr_ok

    def _collect(self):
        """Reads the form into self.settings. Returns an error message or None."""
        self._on_storage()
        gold, top = parse_int(self.gold.get()), self._priority_gold(GOLD)
        if gold < GOLD_MIN:
            return f"\"Melt above\" must be between {GOLD_MIN:,} and {top:,}."
        self._set_gold(gold)
        self.settings["gold"] = gold
        return None

    def _bot_args(self):
        s = self.settings
        args = ["--gold", str(s["gold"]), "--storage", str(s["storage"]), "--port", str(s["port"]), "--ld-index", str(s["ld_index"]),
                "--ldconsole", os.path.join(s["ldplayer_dir"], "ldconsole.exe"),
                "--farm-gear", str(s["farm_gear"]), "--treasure-gear", str(s["hunt_gear"])]
        if s["mode"] == FARM:
            args += ["--trophy-filter", str(s["trophy_filter"])]
        elif s["mode"] == HUNT:
            args += ["--mode", "treasure", "--treasure-max-trophies", str(s["hunt_trophies"]),
                     "--trophy-filter", str(s["trophy_filter"])]
            args += ["--gems-only"] if s["gems_only"] else []
        else:
            args += ["--drop-trophies", "drop_yes", "--drop-to", str(s["drop_to"])]
        return args

    # ── run / stop ────────────────────────────────────────────────────────────
    def _start_stop(self):
        if self.proc is None:
            self._start()
        else:
            self._stop()

    def _start(self):
        error = self._collect()
        if error:
            messagebox.showerror(APP_NAME, error)
            return
        ld_ok, ocr_ok = self._refresh_checks()
        if not ld_ok:
            messagebox.showerror(APP_NAME, "LDPlayer was not found.\n\nChoose the LDPlayer folder (the one "
                                           "that contains ldconsole.exe) in Advanced settings.")
            self._open_advanced()
            return
        if not ocr_ok:
            messagebox.showerror(APP_NAME, "Tesseract OCR was not found.\n\nRun start.bat to install it, then "
                                           "start again.")
            return
        if bot_running_elsewhere():
            messagebox.showwarning(APP_NAME, "A bot is already running on this PC (started from another "
                                             "window). Stop that one first.")
            return
        save_settings(self.settings)

        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1")
        env["PATH"] = self.settings["ldplayer_dir"] + os.pathsep + env.get("PATH", "")
        cmd = python_command("supervisor", self._bot_args())
        try:
            self.proc = subprocess.Popen(cmd, cwd=ROOT, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                         stderr=subprocess.STDOUT,
                                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError as e:
            messagebox.showerror(APP_NAME, f"Could not start the bot:\n{e}")
            return
        threading.Thread(target=self._read_output, args=(self.proc,), daemon=True).start()
        self.started_at = time.time()
        self._log_line(f"Starting: {self.settings['mode']}.")
        if self.settings["mode"] == HUNT and treasure_log.matches(treasure_log.day_start()):
            today = today_stats()
            self._log_line(f"Today so far, all runs together: {today['Treasures today'].split()[0]} treasures, "
                           f"{today['Gems today']} gems.")
        for name in self.tiles:
            if name not in ("Drop to", "Treasures today", "Gems today"):
                self._set_tile(name, "–")
        self._set_status("Starting")
        self._lock_form(True)

    def _read_output(self, proc):
        for raw in proc.stdout:
            self.lines.put(raw.decode("utf-8", errors="replace").rstrip())
        proc.wait()
        self.lines.put(None)

    def _stop(self):
        if self.proc is None:
            return
        self._set_status("Stopping")
        self._log_line("Stopping...")
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(self.proc.pid), "/T", "/F"], capture_output=True,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        else:
            self.proc.kill()

    def _finished(self):
        code = self.proc.returncode if self.proc else None
        was_stopping = self.status == "Stopping"
        self.proc = None
        self._set_status("Stopped")
        self._lock_form(False)
        if was_stopping or code == 0:
            self._log_line("Stopped.")
        else:
            self._log_line(f"The bot stopped on its own (code {code}). The logs folder has the details.")

    def _lock_form(self, running):
        state = "disabled" if running else "normal"
        for w in (self.trophies, self.gear, self.storage, self.gold, self.adv_btn, *self.mode.values(), *self.priority.values(),
                  *self.collect.values()):
            w.configure(state=state)
        if running and self.settings["mode"] == HUNT:
            self.start_card.grid_remove()       # room for the list of treasures
        else:
            self.start_card.grid()
        if running:
            self.start_btn.configure(text="Stop", kind="stop")
        else:
            self.start_btn.configure(text="Start", kind="go")

    def _set_status(self, status):
        self.status = status
        self.status_chip.show(status, getattr(self.theme, STATUS_COLOR[status]))

    # ── updates ───────────────────────────────────────────────────────────────
    def _show_update_button(self):
        if self.new_version:
            self.update_btn.configure(text=f"Update to {self.new_version.version}")
            self.update_btn.pack(side="right", padx=(0, 4))

    def _read_news(self):
        try:
            while True:
                news = self.news.get_nowait()
                if news == CLICKED:
                    self.deiconify()
                    self.lift()
                    self.focus_force()
                    self._open_update()
                elif news != self.new_version:
                    self._found_update(news)
        except queue.Empty:
            pass
        if self.show_news and self.proc is None and self.state() == "normal" and not self.grab_current():
            self._open_update()

    def _found_update(self, update):
        self.new_version = update
        self._show_update_button()
        self.curtain.up()
        if update.version == self.settings["seen_version"]:
            return                          # told before: from now on only the button reminds of it
        self._log_line(f"Version {update.version} is out.")
        self.show_news = True
        first = update.notes[0][1][0] if update.notes and update.notes[0][1] else "Click to see what is new."
        updates.notify(f"Version {update.version} is out", first, lambda: self.news.put(CLICKED))

    def _open_update(self):
        if self.grab_current():             # another window of the app is open
            return
        self.show_news = False
        self.settings["seen_version"] = self.new_version.version
        save_settings({**load_settings(), "seen_version": self.new_version.version})
        UpdateDialog(self, self.new_version)

    # ── periodic ──────────────────────────────────────────────────────────────
    def _pump(self):
        batch = []
        try:
            while len(batch) < 300:
                line = self.lines.get_nowait()
                if line is None:
                    if batch:
                        self._log_lines(batch)
                        batch = []
                    self._finished()
                    continue
                if self.status == "Starting" and "bot started" in line:
                    self._set_status("Running")
                own = OWN_TROPHIES.search(line)
                if own and "Trophies now" in self.tiles:
                    self._set_tile("Trophies now", f"{int(own.group(1)):,}")
                if "Doing now" in self.tiles:
                    if "[EVENT] treasure_dry" in line or "[EVENT] treasure_farm" in line:
                        self._set_tile("Doing now", FARMING)
                    elif "[EVENT] treasure_hunt" in line or "bot started" in line:
                        self._set_tile("Doing now", HUNTING)
                text = self.activity.read(line)
                if text:
                    batch.append(f"{time.strftime('%H:%M:%S')}  {text}")
        except queue.Empty:
            pass
        if batch:
            self._log_lines(batch)
        self.after(200, self._pump)

    def _tick(self):
        self._read_news()
        if self.started_at and self.proc is not None:
            secs = int(time.time() - self.started_at)
            self._set_tile("Running for", f"{secs // 3600}:{secs // 60 % 60:02d}:{secs % 60:02d}")
            if secs % 5 == 0:
                stats = run_stats(self.started_at, self.settings["storage"])
                if self.settings["mode"] == HUNT:
                    stats.update(hunt_stats(self.started_at))
                    self._refresh_found()
                for name, value in stats.items():
                    if name in self.tiles:
                        self._set_tile(name, value)
        if "Treasures today" in self.tiles and int(time.time()) % 5 == 0:
            self._show_today()              # also while stopped: a new day begins at 0
        self.after(1000, self._tick)

    def _log_line(self, line):
        self._log_lines([f"{time.strftime('%H:%M:%S')}  {line}"])

    def _log_lines(self, lines):
        self.history.extend(lines)
        at_bottom = self.log.yview()[1] > 0.98
        self._insert_log(lines)
        extra = int(self.log.index("end-1c").split(".")[0]) - MAX_LOG_LINES
        if extra > 0:
            self.log.configure(state="normal")
            self.log.delete("1.0", f"{extra + 1}.0")
            self.log.configure(state="disabled")
        if at_bottom:
            self.log.see("end")

    def _show_log(self):
        self._insert_log(self.history)
        self.log.see("end")

    def _insert_log(self, lines):
        self.log.configure(state="normal")
        for line in lines:
            clock, text = line[:8], line[8:].strip()
            self.log.insert("end", clock, ("time", "line"))
            self.log.insert("end", f"\t{text}\n", "line")
        self.log.configure(state="disabled")

    def _open_logs(self):
        os.makedirs(LOG_DIR, exist_ok=True)
        os.startfile(LOG_DIR)

    def _on_close(self):
        if self.proc is not None:
            if not messagebox.askyesno(APP_NAME, "The bot is running. Stop it and close?"):
                return
            self._stop()
        self._collect()
        save_settings(self.settings)
        self.destroy()


class AdvancedDialog(ctk.CTkToplevel):
    def __init__(self, app):
        super().__init__(app, fg_color=app.theme.card)
        self.app = app
        s, t = app.settings, app.theme
        self.title("Advanced settings")
        self.resizable(False, False)
        self.transient(app)
        box = ctk.CTkFrame(self, fg_color="transparent")
        box.pack(padx=24, pady=20)

        def entry(parent, value, width):
            e = ctk.CTkEntry(parent, width=width, height=38, font=app._font(14), fg_color=t.field, text_color=t.text,
                             border_color=mix(t.field, t.text, 0.25), border_width=1, corner_radius=2 if t.shape == "chamfer" else 8)
            e.insert(0, str(value))
            return e

        app._title(box, "LDPlayer folder").pack(anchor="w")
        row = ctk.CTkFrame(box, fg_color="transparent")
        row.pack(fill="x", pady=(6, 0))
        self.ld_dir = entry(row, s["ldplayer_dir"], 340)
        self.ld_dir.pack(side="left", padx=(0, 8))
        Button(row, t, "Browse", self._browse, kind="plain", height=38, width=96, size=13).pack(side="left")
        app._label(box, "The folder that contains ldconsole.exe.", color=t.muted).pack(anchor="w", pady=(6, 0))

        row = ctk.CTkFrame(box, fg_color="transparent")
        row.pack(fill="x", pady=(18, 0))
        self.ld_index, self.port = entry(row, s["ld_index"], 150), entry(row, s["port"], 150)
        for i, (text, e) in enumerate((("Instance number", self.ld_index), ("ADB port", self.port))):
            app._title(row, text).grid(row=0, column=i, sticky="w", padx=(0, 16))
            e.grid(row=1, column=i, sticky="w", padx=(0, 16), pady=(6, 0))
        app._label(box, "Instance 0 uses port 5555, instance 1 uses 5557, and so on.", color=t.muted).pack(
            anchor="w", pady=(6, 0))

        row = ctk.CTkFrame(box, fg_color="transparent")
        row.pack(anchor="e", pady=(22, 0))
        Button(row, t, "Cancel", self.destroy, kind="plain", width=110).pack(side="left", padx=(0, 10))
        Button(row, t, "Save", self._save, kind="go", width=110).pack(side="left")
        self.after(100, self._focus)
        self.after(50, lambda: tint_title_bar(self, t))
        set_icon(self, t)

    def _focus(self):
        self.lift()
        self.focus_force()
        self.grab_set()

    def _browse(self):
        path = filedialog.askdirectory(parent=self, title="Folder that contains ldconsole.exe")
        if path:
            self.ld_dir.delete(0, "end")
            self.ld_dir.insert(0, os.path.normpath(path))

    def _save(self):
        index, port = parse_int(self.ld_index.get()), parse_int(self.port.get())
        if index is None:
            messagebox.showerror(APP_NAME, "Instance number must be a number (0 is the first instance).", parent=self)
            return
        if port is None or not 1 <= port <= 65535:
            messagebox.showerror(APP_NAME, "ADB port must be a number (5555 for the first instance).", parent=self)
            return
        self.app.settings.update(ldplayer_dir=self.ld_dir.get().strip(), ld_index=index, port=port)
        save_settings(self.app.settings)
        self.app._refresh_checks()
        self.destroy()


class UpdateDialog(ctk.CTkToplevel):
    """What is new, and the download. The user installs it: nothing is downloaded or replaced on its own."""

    def __init__(self, app, update):
        super().__init__(app, fg_color=app.theme.card)
        t = app.theme
        self.update_url = update.url
        self.title("New version")
        self.resizable(False, False)
        self.transient(app)
        box = ctk.CTkFrame(self, fg_color="transparent")
        box.pack(padx=24, pady=20)
        app._label(box, f"Version {update.version} is out", 20, "bold", height=28).pack(anchor="w")
        app._label(box, f"You have {updates.current_version()}.", color=t.muted).pack(anchor="w", pady=(2, 14))

        if update.notes:
            app._title(box, "What's new").pack(anchor="w", pady=(0, 6))
            notes = ctk.CTkTextbox(box, width=520, height=260, font=app._font(13), wrap="word", fg_color=t.log,
                                   text_color=t.text, corner_radius=8, border_width=0,
                                   scrollbar_button_color=mix(t.log, t.text, 0.25),
                                   scrollbar_button_hover_color=mix(t.log, t.text, 0.45))
            notes.pack()
            indent = round(14 * self._get_window_scaling())
            notes.configure(tabs=indent)
            notes.tag_config("version", foreground=t.muted, spacing1=6, spacing3=4)
            notes.tag_config("item", lmargin2=indent, spacing3=6)
            for version, items in update.notes:
                if len(update.notes) > 1:
                    notes.insert("end", f"{version}\n", "version")
                for item in items:
                    notes.insert("end", f"•\t{item}\n", "item")
            notes.configure(state="disabled")

        if updates.INSTALLED:
            how = "Close this app, then open the downloaded RR2Bot-Setup.exe. Your settings stay."
        elif FROZEN:
            how = ("Unzip the download into a new folder. To keep your settings and numbers, copy settings.json, "
                   "player_data.json and the logs folder from the old one.")
        else:
            how = "Opens the release page. You run the bot from its source code: get the new code the way you got this one."
        app._label(box, how, color=t.muted, wraplength=520, justify="left").pack(anchor="w", pady=(14, 0))

        row = ctk.CTkFrame(box, fg_color="transparent")
        row.pack(anchor="e", pady=(18, 0))
        Button(row, t, "Later", self.destroy, kind="plain", width=110).pack(side="left", padx=(0, 10))
        Button(row, t, "Download" if FROZEN else "Open page", self._download, kind="go", width=130).pack(side="left")
        self.after(100, self._focus)
        self.after(50, lambda: tint_title_bar(self, t))
        set_icon(self, t)

    _focus = AdvancedDialog._focus

    def _download(self):
        webbrowser.open(self.update_url)
        self.destroy()


def hide_own_console():
    """The packaged app is a console program (so the bot's adb calls stay windowless).
    Hide that console when it belongs to this app alone, not when started from a terminal."""
    if os.name != "nt":
        return
    import ctypes
    kernel32 = ctypes.windll.kernel32
    hwnd = kernel32.GetConsoleWindow()
    if hwnd and kernel32.GetConsoleProcessList((ctypes.c_uint * 4)(), 4) <= 1:
        ctypes.windll.user32.ShowWindow(hwnd, 0)


def main():
    hide_own_console()
    if os.name == "nt":
        import ctypes
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("RR2FarmBot")
        except (AttributeError, OSError):
            pass
    App().mainloop()


if __name__ == "__main__":
    sys.exit(main())
