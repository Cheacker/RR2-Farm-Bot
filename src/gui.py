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
from datetime import datetime
from tkinter import filedialog, messagebox

import customtkinter as ctk

import instance_lock
from bot import find_ldconsole
from paths import LOCK_DIR, LOG_DIR, ROOT, find_tesseract, python_command
from stats import PEARL_STEP, STORAGE_MARGIN, earned, gold_earned

APP_NAME = "RR2 Farm Bot"
SETTINGS_PATH = os.path.join(ROOT, "settings.json")
MATCHES_CSV = os.path.join(LOG_DIR, "matches.csv")
LOCKS = (os.path.join(LOCK_DIR, "supervisor.lock"), os.path.join(LOCK_DIR, "bot.lock"))
MAX_LOG_LINES = 1500

FARM, DROP = "Farming", "Drop trophies"
ABOUT = {
    FARM: "Attacks players from the ranked list and opens the reward chests.",
    DROP: "Loses matches quickly until your trophies are down to the number you pick, then stops.",
}
TROPHY_CHOICES = {
    FARM: [*range(400, 1600, 100), *range(1600, 4001, 200)],
    DROP: [*range(300, 1001, 100), *range(1200, 2001, 200), *range(2500, 6001, 500)],
}
RECOMMENDED = {FARM: 600}
TROPHY_LABEL = {FARM: "ATTACK PLAYERS UP TO", DROP: "DROP TO"}
TROPHY_KEY = {FARM: "trophy_filter", DROP: "drop_to"}
GOLD_MIN = 100_000
STORAGE_MIN, STORAGE_MAX = 2_000_000, 28_000_000
STORAGE_CHOICES = [f"{n:,}" for n in range(STORAGE_MIN, STORAGE_MAX + 1, 2_000_000)]
GOLD_CHOICES = (100_000, 500_000, 1_000_000, 2_000_000, 5_000_000, 10_000_000, 15_000_000, 20_000_000, 25_000_000)
GOLD, PEARLS = "Prioritize gold", "Prioritize pearls"
DEFAULTS = {"mode": FARM, "trophy_filter": 600, "drop_to": 1000, "storage": STORAGE_MAX, "gold": 1_000_000,
            "ldplayer_dir": "", "ld_index": 0, "port": 5555}

SKIPPING, ONLINE = "skipping.", "is online right now, going back."
# Bot output -> what the player reads: every step in plain words, no match scores or coordinates, and nothing about
# the taps and searches inside a match. The first pattern that fits wins; lines not listed stay in the log files.
ACTIVITY = [(re.compile(pattern), text) for pattern, text in (
    # starting up
    (r"\[EMULATOR\] Restarting LDPlayer", "Starting LDPlayer..."),
    (r"^Connecting to emulator", "Connecting to LDPlayer..."),
    (r"^Connected to device", "Connected to LDPlayer."),
    (r"\[ADB\] Resolution mismatch", "Setting the screen to 1600x900."),
    (r"\[ADB\] (Launching game|Could not resolve launcher)", "Opening Royal Revolt 2..."),
    (r"\[INTERRUPT\] Game is downloading", "The game is downloading files..."),
    (r"^(Failed to capture screen|No ADB devices)", "No picture from LDPlayer, trying again..."),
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
    (r"\[EVENT\] hero_died", "The hero died, retreating."),
    (r"\[COF\] Opening chest \((\d)/(\d)\)", r"Opening chest \1 of \2."),
    (r"\[COF\] Melt \(gold=([\d,]+)\)", r"Melted an item for pearls (you have \1 gold)."),
    (r"\[COF\] Melt ", "Melted an item for pearls."),
    (r"\[COF\] Sell \(Melt not available\)", "Sold an item for gold (melting isn't available right now)."),
    (r"\[COF\] Sell", "Sold an item for gold."),
    (r"\[COF\] Match #(\d+) ", r"Match \1 done, back to the castle."),
    (r"\[EVENT\] drop_target_reached: (\d+)", r"Done: you are at \1 trophies."),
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

ACCENT = ("#C98A12", "#E0A526")
ACCENT_HOVER = ("#A87210", "#C48F1F")
GREEN, GREEN_HOVER = "#2E9E5B", "#25804A"
RED, RED_HOVER = "#C4473D", "#A23A31"
MUTED = ("gray40", "gray65")
CARD = ("gray92", "gray17")
TILE = ("gray86", "gray22")
STATUS_COLORS = {"Stopped": "gray55", "Starting": "#E0A526", "Running": "#2E9E5B", "Stopping": "#E0A526"}


def load_settings():
    s = dict(DEFAULTS)
    try:
        with open(SETTINGS_PATH, encoding="utf-8") as f:
            s.update({k: v for k, v in json.load(f).items() if k in DEFAULTS})
    except (OSError, ValueError):
        pass
    if s["mode"] not in ABOUT:          # settings of 0.2.0
        s["mode"] = FARM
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
        ctk.set_appearance_mode("dark")
        self.settings = load_settings()
        if not self.settings["ldplayer_dir"] or not os.path.isdir(self.settings["ldplayer_dir"]):
            self.settings["ldplayer_dir"] = detect_ldplayer_dir()
        self.proc = None
        self.started_at = None
        self.lines = queue.Queue()
        self.activity = Activity()
        self.status = "Stopped"

        self.title(APP_NAME)
        self.geometry("1040x700")
        self.minsize(900, 620)
        self.grid_columnconfigure(0, weight=0, minsize=400)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(1, weight=1)

        self._build_header()
        self._build_settings()
        self._build_status()
        self._on_mode(self.settings["mode"])
        self._refresh_checks()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(200, self._pump)
        self.after(1000, self._tick)

    # ── layout ────────────────────────────────────────────────────────────────
    def _build_header(self):
        head = ctk.CTkFrame(self, fg_color="transparent")
        head.grid(row=0, column=0, columnspan=2, sticky="ew", padx=24, pady=(20, 8))
        ctk.CTkLabel(head, text=APP_NAME, font=ctk.CTkFont(size=26, weight="bold")).pack(side="left")
        ctk.CTkLabel(head, text="  Royal Revolt 2 on LDPlayer", text_color=MUTED,
                     font=ctk.CTkFont(size=14)).pack(side="left", pady=(8, 0))
        self.status_pill = ctk.CTkLabel(head, text="●  Stopped", font=ctk.CTkFont(size=15, weight="bold"),
                                        text_color=STATUS_COLORS["Stopped"])
        self.status_pill.pack(side="right")

    def _section(self, parent, text):
        ctk.CTkLabel(parent, text=text, font=ctk.CTkFont(size=13, weight="bold"),
                     text_color=MUTED).pack(anchor="w", padx=20, pady=(16, 6))

    def _build_settings(self):
        card = ctk.CTkFrame(self, fg_color=CARD, corner_radius=14)
        card.grid(row=1, column=0, sticky="nsew", padx=(24, 12), pady=(8, 24))
        self.settings_card = card

        menu = dict(height=38, font=ctk.CTkFont(size=15), dropdown_font=ctk.CTkFont(size=14), fg_color=TILE,
                    text_color=("black", "white"), button_color=ACCENT, button_hover_color=ACCENT_HOVER)
        self._section(card, "MODE")
        self.mode = ctk.CTkOptionMenu(card, values=list(ABOUT), command=self._on_mode, **menu)
        self.mode.set(self.settings["mode"])
        self.mode.pack(fill="x", padx=20)
        self.mode_about = ctk.CTkLabel(card, text="", wraplength=330, justify="left", text_color=MUTED)
        self.mode_about.pack(anchor="w", padx=20, pady=(8, 0))

        self.trophy_title = ctk.CTkLabel(card, text="", font=ctk.CTkFont(size=13, weight="bold"), text_color=MUTED)
        self.trophy_title.pack(anchor="w", padx=20, pady=(16, 6))
        self.trophies = ctk.CTkOptionMenu(card, command=self._on_trophies, **menu)
        self.trophies.pack(fill="x", padx=20)

        self.farm_only = ctk.CTkFrame(card, fg_color="transparent")
        self._section(self.farm_only, "PRIORITY")
        row = ctk.CTkFrame(self.farm_only, fg_color="transparent")
        row.pack(fill="x", padx=20)
        row.grid_columnconfigure((0, 1), weight=1, uniform="priority")
        self.priority = {}
        for i, name in enumerate((GOLD, PEARLS)):
            b = ctk.CTkButton(row, text=name, height=38, font=ctk.CTkFont(size=14, weight="bold"),
                              command=lambda n=name: self._set_gold(self._priority_gold(n)))
            b.grid(row=0, column=i, sticky="ew", padx=(0, 5) if i == 0 else (5, 0))
            self.priority[name] = b
        row = ctk.CTkFrame(self.farm_only, fg_color="transparent")
        row.pack(fill="x", padx=20, pady=(16, 0))
        row.grid_columnconfigure((0, 1), weight=1, uniform="gold")
        combo = dict(width=100, height=38, font=ctk.CTkFont(size=15), dropdown_font=ctk.CTkFont(size=14),
                     button_color=ACCENT, button_hover_color=ACCENT_HOVER)
        self.storage = ctk.CTkComboBox(row, values=STORAGE_CHOICES, command=lambda _: self._on_storage(), **combo)
        self.gold = ctk.CTkComboBox(row, command=lambda _: self._show_priority(), **combo)
        for i, (text, box) in enumerate((("YOUR GOLD STORAGE", self.storage), ("MELT ABOVE", self.gold))):
            pad = (0, 5) if i == 0 else (5, 0)
            ctk.CTkLabel(row, text=text, font=ctk.CTkFont(size=13, weight="bold"), text_color=MUTED).grid(
                row=0, column=i, sticky="w", padx=pad, pady=(0, 6))
            box.grid(row=1, column=i, sticky="ew", padx=pad)
        self.storage.bind("<FocusOut>", lambda _: self._on_storage())
        self.storage.bind("<Return>", lambda _: self._on_storage())
        self.gold.bind("<KeyRelease>", lambda _: self._show_priority())
        ctk.CTkLabel(self.farm_only, text="Items you win are sold for gold. Once you have more gold than "
                                          "\"Melt above\", they are melted for pearls.",
                     text_color=MUTED, wraplength=330, justify="left").pack(anchor="w", padx=20, pady=(6, 0))
        self.storage.set(f"{self.settings['storage']:,}")
        self._set_gold(self.settings["gold"])
        self._on_storage()

        self.adv_btn = ctk.CTkButton(card, text="⚙  Advanced settings", fg_color="transparent", hover_color=TILE,
                                     text_color=MUTED, anchor="w", command=self._open_advanced)
        self.adv_btn.pack(fill="x", padx=12, pady=(12, 0))

        self.start_btn = ctk.CTkButton(card, text="Start", height=56, corner_radius=12,
                                       font=ctk.CTkFont(size=20, weight="bold"),
                                       fg_color=GREEN, hover_color=GREEN_HOVER, command=self._start_stop)
        self.start_btn.pack(side="bottom", fill="x", padx=20, pady=20)

    def _open_advanced(self):
        AdvancedDialog(self)

    def _build_status(self):
        card = ctk.CTkFrame(self, fg_color=CARD, corner_radius=14)
        card.grid(row=1, column=1, sticky="nsew", padx=(12, 24), pady=(8, 24))
        card.grid_columnconfigure(0, weight=1)
        card.grid_rowconfigure(4, weight=1)
        self.tile_box = ctk.CTkFrame(card, fg_color="transparent")
        self.tile_box.grid(row=0, column=0, sticky="ew", padx=14, pady=(14, 0))
        self.tiles = {}

        ctk.CTkLabel(card, text="BEFORE YOU START", font=ctk.CTkFont(size=13, weight="bold"),
                     text_color=MUTED).grid(row=1, column=0, sticky="w", padx=20, pady=(18, 4))
        self.checks = ctk.CTkLabel(card, text="", justify="left", anchor="w", font=ctk.CTkFont(size=13))
        self.checks.grid(row=2, column=0, sticky="ew", padx=24)

        bar = ctk.CTkFrame(card, fg_color="transparent")
        bar.grid(row=3, column=0, sticky="ew", padx=20, pady=(18, 6))
        ctk.CTkLabel(bar, text="ACTIVITY", font=ctk.CTkFont(size=13, weight="bold"), text_color=MUTED).pack(side="left")
        ctk.CTkButton(bar, text="Open logs folder", width=130, height=28, fg_color=TILE, hover_color=CARD,
                      text_color=("black", "white"), command=self._open_logs).pack(side="right")

        self.log = ctk.CTkTextbox(card, font=ctk.CTkFont(family="Consolas", size=12), wrap="word",
                                  fg_color=("gray97", "gray12"), corner_radius=10)
        self.log.grid(row=4, column=0, sticky="nsew", padx=20, pady=(0, 20))
        self.log.configure(state="disabled")
        self._log_line("Ready. Press Start and the bot will open LDPlayer and the game for you.")

    # ── settings ──────────────────────────────────────────────────────────────
    def _on_mode(self, mode):
        self.settings["mode"] = mode
        self.mode_about.configure(text=ABOUT[mode])
        self.trophy_title.configure(text=TROPHY_LABEL[mode])
        self.trophies.configure(values=[self._trophy_text(n) for n in TROPHY_CHOICES[mode]])
        self.trophies.set(self._trophy_text(self.settings[TROPHY_KEY[mode]]))
        if mode == FARM:
            self.farm_only.pack(fill="x", after=self.trophies)
            self._show_tiles(("Running for", "Matches", "Average loop"),
                             ("Gold earned", "Gold / hour", "Pearls earned", "Pearls / hour"))
        else:
            self.farm_only.pack_forget()
            self._show_tiles(("Running for", "Matches", "Average loop"), ("Trophies now", "Drop to"))
            self.tiles["Drop to"].configure(text=f"{self.settings['drop_to']:,}")

    def _show_tiles(self, *rows):
        for child in self.tile_box.winfo_children():
            child.destroy()
        self.tiles = {}
        for names in rows:
            row = ctk.CTkFrame(self.tile_box, fg_color="transparent")     # own columns, so each row is split evenly
            row.pack(fill="x")
            row.grid_columnconfigure(tuple(range(len(names))), weight=1, uniform="tile")
            for c, name in enumerate(names):
                tile = ctk.CTkFrame(row, width=1, fg_color=TILE, corner_radius=10)
                tile.grid(row=0, column=c, sticky="ew", padx=6, pady=6)
                ctk.CTkLabel(tile, text=name, text_color=MUTED,
                             font=ctk.CTkFont(size=12)).pack(anchor="w", padx=14, pady=(8, 0))
                value = ctk.CTkLabel(tile, text="–", font=ctk.CTkFont(size=22, weight="bold"))
                value.pack(anchor="w", padx=14, pady=(0, 8))
                self.tiles[name] = value

    def _trophy_text(self, n):
        return f"{n:,} trophies" + (" (recommended)" if n == RECOMMENDED.get(self.settings["mode"]) else "")

    def _on_trophies(self, text):
        mode = self.settings["mode"]
        self.settings[TROPHY_KEY[mode]] = parse_int(text)
        if mode == DROP:
            self.tiles["Drop to"].configure(text=f"{parse_int(text):,}")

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
            b.configure(fg_color=ACCENT if on else TILE, hover_color=ACCENT_HOVER,
                        text_color="white" if on else MUTED)

    def _refresh_checks(self):
        ld = self.settings["ldplayer_dir"]
        ld_ok = os.path.exists(os.path.join(ld, "ldconsole.exe")) and os.path.exists(os.path.join(ld, "adb.exe"))
        ocr_ok = find_tesseract() is not None
        lines = [
            "✓  LDPlayer found" if ld_ok else "✗  LDPlayer not found: set its folder in Advanced settings",
            "•  LDPlayer is set to 1600x900 and English",
            "•  Royal Revolt 2 is installed in it and you are logged in to your account",
            "•  Boosted Archer in troop slot 1, your attack gear in gear set 3",
        ]
        if not ocr_ok:
            lines.insert(1, "✗  Tesseract OCR not found: run start.bat to install it")
        self.checks.configure(text="\n".join(lines))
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
                "--ldconsole", os.path.join(s["ldplayer_dir"], "ldconsole.exe")]
        if s["mode"] == FARM:
            args += ["--trophy-filter", str(s["trophy_filter"])]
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
        for name, tile in self.tiles.items():
            if name != "Drop to":
                tile.configure(text="–")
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
        for w in (self.mode, self.trophies, self.storage, self.gold, self.adv_btn, *self.priority.values()):
            w.configure(state=state)
        if running:
            self.start_btn.configure(text="Stop", fg_color=RED, hover_color=RED_HOVER)
        else:
            self.start_btn.configure(text="Start", fg_color=GREEN, hover_color=GREEN_HOVER)

    def _set_status(self, status):
        self.status = status
        self.status_pill.configure(text=f"●  {status}", text_color=STATUS_COLORS[status])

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
                    self.tiles["Trophies now"].configure(text=f"{int(own.group(1)):,}")
                text = self.activity.read(line)
                if text:
                    batch.append(f"{time.strftime('%H:%M:%S')}  {text}")
        except queue.Empty:
            pass
        if batch:
            self._log_lines(batch)
        self.after(200, self._pump)

    def _tick(self):
        if self.started_at and self.proc is not None:
            secs = int(time.time() - self.started_at)
            self.tiles["Running for"].configure(text=f"{secs // 3600}:{secs // 60 % 60:02d}:{secs % 60:02d}")
            if secs % 5 == 0:
                for name, value in run_stats(self.started_at, self.settings["storage"]).items():
                    if name in self.tiles:
                        self.tiles[name].configure(text=value)
        self.after(1000, self._tick)

    def _log_line(self, line):
        self._log_lines([f"{time.strftime('%H:%M:%S')}  {line}"])

    def _log_lines(self, lines):
        at_bottom = self.log.yview()[1] > 0.98
        self.log.configure(state="normal")
        self.log.insert("end", "\n".join(lines) + "\n")
        extra = int(self.log.index("end-1c").split(".")[0]) - MAX_LOG_LINES
        if extra > 0:
            self.log.delete("1.0", f"{extra + 1}.0")
        self.log.configure(state="disabled")
        if at_bottom:
            self.log.see("end")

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
        super().__init__(app)
        self.app = app
        s = app.settings
        self.title("Advanced settings")
        self.resizable(False, False)
        self.transient(app)
        self.grid_columnconfigure(1, weight=1)
        pad = {"padx": (20, 10), "pady": 6, "sticky": "w"}

        ctk.CTkLabel(self, text="LDPlayer folder").grid(row=0, column=0, **pad)
        self.ld_dir = ctk.CTkEntry(self, width=300)
        self.ld_dir.insert(0, s["ldplayer_dir"])
        self.ld_dir.grid(row=0, column=1, sticky="ew", pady=(18, 6))
        ctk.CTkButton(self, text="Browse", width=80, command=self._browse, fg_color=TILE, hover_color=CARD,
                      text_color=("black", "white")).grid(row=0, column=2, padx=(6, 20), pady=(18, 6))
        ctk.CTkLabel(self, text="The folder that contains ldconsole.exe.", text_color=MUTED).grid(
            row=1, column=1, columnspan=2, sticky="w")

        ctk.CTkLabel(self, text="Instance number").grid(row=2, column=0, **pad)
        self.ld_index = ctk.CTkEntry(self, width=90)
        self.ld_index.insert(0, str(s["ld_index"]))
        self.ld_index.grid(row=2, column=1, sticky="w")
        ctk.CTkLabel(self, text="ADB port").grid(row=3, column=0, **pad)
        self.port = ctk.CTkEntry(self, width=90)
        self.port.insert(0, str(s["port"]))
        self.port.grid(row=3, column=1, sticky="w")
        ctk.CTkLabel(self, text="Instance 0 uses port 5555, instance 1 uses 5557, and so on.",
                     text_color=MUTED).grid(row=4, column=1, columnspan=2, sticky="w")

        buttons = ctk.CTkFrame(self, fg_color="transparent")
        buttons.grid(row=6, column=0, columnspan=3, sticky="e", padx=20, pady=(14, 18))
        ctk.CTkButton(buttons, text="Cancel", width=100, fg_color=TILE, hover_color=CARD,
                      text_color=("black", "white"), command=self.destroy).pack(side="left", padx=(0, 8))
        ctk.CTkButton(buttons, text="Save", width=100, fg_color=ACCENT, hover_color=ACCENT_HOVER,
                      command=self._save).pack(side="left")
        self.after(100, self._focus)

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
