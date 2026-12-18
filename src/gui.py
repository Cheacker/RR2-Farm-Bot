"""Control panel: pick what to farm, set the limits, press Start. Runs supervisor.py underneath."""
import csv
import json
import os
import queue
import statistics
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

APP_NAME = "RR2 Farm Bot"
SETTINGS_PATH = os.path.join(ROOT, "settings.json")
MATCHES_CSV = os.path.join(LOG_DIR, "matches.csv")
LOCKS = (os.path.join(LOCK_DIR, "supervisor.lock"), os.path.join(LOCK_DIR, "bot.lock"))
MAX_LOG_LINES = 1500
HIDDEN_LOG_PREFIXES = ("Tapped:",)

MODES = {
    "Trophies": {
        "arg": "farm",
        "about": "Attacks opponents from the ranked list, then opens the reward chests. Uses gear set 3.",
        "limit_label": "Opponents up to",
    },
    "Pearls": {
        "arg": "treasure",
        "about": "Attacks your Favorite Players' bases and walks the king along the path to pick up "
                 "hidden treasures. Uses gear set 2. Experimental.",
        "limit_label": "Favorite bases up to",
    },
}
GOLD_CHOICES = ["250,000", "500,000", "1,000,000", "2,000,000", "5,000,000", "10,000,000", "20,000,000",
                "32,000,000"]
DEFAULTS = {"mode": "Trophies", "trophy_filter": 600, "treasure_max": 2000, "gold": 1_000_000,
            "ldplayer_dir": "", "ld_index": 0, "port": 5555, "drop_trophies": False}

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
    if n >= 1_000_000:
        return f"{n / 1_000_000:.2f}M"
    return f"{n:,}"


def detect_ldplayer_dir():
    exe = find_ldconsole()
    return os.path.dirname(exe) if exe else ""


def bot_running_elsewhere():
    return any(instance_lock.is_held(p) for p in LOCKS)


def run_stats(since):
    """(matches, gold, pearls) from logs/matches.csv rows written after `since`.
    Gold/pearls are OCR reads that can glitch: the median of the last 3 rows."""
    rows = []
    try:
        with open(MATCHES_CSV, encoding="utf-8", newline="") as f:
            for row in csv.DictReader(f):
                try:
                    t = datetime.strptime(row["time"], "%Y-%m-%d %H:%M:%S").timestamp()
                except (KeyError, ValueError):
                    continue
                if t >= since:
                    rows.append(row)
    except OSError:
        return 0, None, None

    def recent(col):
        vals = [parse_int(r.get(col, "")) for r in rows[-3:]]
        vals = [v for v in vals if v is not None]
        return int(statistics.median(vals)) if vals else None

    return len(rows), recent("gold"), recent("pearls")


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

        self._section(card, "WHAT TO FARM")
        self.mode = ctk.CTkSegmentedButton(card, values=list(MODES), command=self._on_mode, height=40,
                                           font=ctk.CTkFont(size=15, weight="bold"),
                                           selected_color=ACCENT, selected_hover_color=ACCENT_HOVER)
        self.mode.set(self.settings["mode"])
        self.mode.pack(fill="x", padx=20)
        self.mode_about = ctk.CTkLabel(card, text="", wraplength=350, justify="left", text_color=MUTED)
        self.mode_about.pack(anchor="w", padx=20, pady=(8, 0))

        self.limit_title = ctk.CTkLabel(card, text="", font=ctk.CTkFont(size=13, weight="bold"),
                                        text_color=MUTED)
        self.limit_title.pack(anchor="w", padx=20, pady=(18, 0))
        self.limit_value = ctk.CTkLabel(card, text="", font=ctk.CTkFont(size=22, weight="bold"))
        self.limit_value.pack(anchor="w", padx=20)
        self.limit = ctk.CTkSlider(card, from_=400, to=4000, number_of_steps=36, command=self._on_limit,
                                   progress_color=ACCENT, button_color=ACCENT, button_hover_color=ACCENT_HOVER)
        self.limit.pack(fill="x", padx=20, pady=(4, 0))

        self._section(card, "MELT ITEMS WHEN GOLD IS ABOVE")
        self.gold = ctk.CTkComboBox(card, values=GOLD_CHOICES, height=36, font=ctk.CTkFont(size=15),
                                    button_color=ACCENT, button_hover_color=ACCENT_HOVER)
        self.gold.set(f"{self.settings['gold']:,}")
        self.gold.pack(fill="x", padx=20)
        ctk.CTkLabel(card, text="Below this the bot sells reward items for gold instead.",
                     text_color=MUTED).pack(anchor="w", padx=20, pady=(4, 0))

        self.adv_btn = ctk.CTkButton(card, text="⚙  Advanced settings", fg_color="transparent", hover_color=TILE,
                                     text_color=MUTED, anchor="w", command=self._open_advanced)
        self.adv_btn.pack(fill="x", padx=12, pady=(14, 0))

        self.start_btn = ctk.CTkButton(card, text="Start", height=56, corner_radius=12,
                                       font=ctk.CTkFont(size=20, weight="bold"),
                                       fg_color=GREEN, hover_color=GREEN_HOVER, command=self._start_stop)
        self.start_btn.pack(side="bottom", fill="x", padx=20, pady=20)

    def _open_advanced(self):
        AdvancedDialog(self)

    def _build_status(self):
        card = ctk.CTkFrame(self, fg_color=CARD, corner_radius=14)
        card.grid(row=1, column=1, sticky="nsew", padx=(12, 24), pady=(8, 24))
        card.grid_columnconfigure((0, 1, 2, 3), weight=1, uniform="tile")
        card.grid_rowconfigure(4, weight=1)

        self.tiles = {}
        for i, name in enumerate(("Running for", "Matches", "Gold", "Pearls")):
            tile = ctk.CTkFrame(card, fg_color=TILE, corner_radius=10)
            tile.grid(row=0, column=i, sticky="ew", padx=(20 if i == 0 else 6, 20 if i == 3 else 6), pady=(20, 0))
            ctk.CTkLabel(tile, text=name, text_color=MUTED, font=ctk.CTkFont(size=12)).pack(anchor="w", padx=14,
                                                                                            pady=(10, 0))
            value = ctk.CTkLabel(tile, text="–", font=ctk.CTkFont(size=22, weight="bold"))
            value.pack(anchor="w", padx=14, pady=(0, 10))
            self.tiles[name] = value

        ctk.CTkLabel(card, text="BEFORE YOU START", font=ctk.CTkFont(size=13, weight="bold"),
                     text_color=MUTED).grid(row=1, column=0, columnspan=4, sticky="w", padx=20, pady=(18, 4))
        self.checks = ctk.CTkLabel(card, text="", justify="left", anchor="w", font=ctk.CTkFont(size=13))
        self.checks.grid(row=2, column=0, columnspan=4, sticky="ew", padx=24)

        bar = ctk.CTkFrame(card, fg_color="transparent")
        bar.grid(row=3, column=0, columnspan=4, sticky="ew", padx=20, pady=(18, 6))
        ctk.CTkLabel(bar, text="ACTIVITY", font=ctk.CTkFont(size=13, weight="bold"), text_color=MUTED).pack(side="left")
        ctk.CTkButton(bar, text="Open logs folder", width=130, height=28, fg_color=TILE, hover_color=CARD,
                      text_color=("black", "white"), command=self._open_logs).pack(side="right")

        self.log = ctk.CTkTextbox(card, font=ctk.CTkFont(family="Consolas", size=12), wrap="word",
                                  fg_color=("gray97", "gray12"), corner_radius=10)
        self.log.grid(row=4, column=0, columnspan=4, sticky="nsew", padx=20, pady=(0, 20))
        self.log.configure(state="disabled")
        self._log_line("Ready. Open LDPlayer with Royal Revolt 2 installed, choose what to farm and press Start.")

    # ── settings ──────────────────────────────────────────────────────────────
    def _on_mode(self, mode):
        self.settings["mode"] = mode
        info = MODES[mode]
        self.mode_about.configure(text=info["about"])
        self.limit_title.configure(text=info["limit_label"].upper())
        self.limit.set(self._limit_setting())
        self._on_limit(self.limit.get())
        self._refresh_checks()

    def _limit_key(self):
        return "trophy_filter" if self.settings["mode"] == "Trophies" else "treasure_max"

    def _limit_setting(self):
        return self.settings[self._limit_key()]

    def _on_limit(self, value):
        value = int(round(value / 100) * 100)
        self.settings[self._limit_key()] = value
        self.limit_value.configure(text=f"{value:,} trophies")

    def _refresh_checks(self):
        ld = self.settings["ldplayer_dir"]
        ld_ok = os.path.exists(os.path.join(ld, "ldconsole.exe")) and os.path.exists(os.path.join(ld, "adb.exe"))
        ocr_ok = find_tesseract() is not None
        gear = "3" if self.settings["mode"] == "Trophies" else "2"
        lines = [
            f"{'✓' if ld_ok else '✗'}  LDPlayer {'found' if ld_ok else 'not found: set its folder in Advanced settings'}",
            f"{'✓' if ocr_ok else '✗'}  Tesseract OCR {'found' if ocr_ok else 'not found: see the README'}",
            "•  In the game: boosted Archer in troop slot 1",
            f"•  In the game: gear set {gear} is the set to attack with",
        ]
        if self.settings["mode"] == "Pearls":
            lines.append("•  In the game: bases added to Favorite Players")
        self.checks.configure(text="\n".join(lines))
        return ld_ok, ocr_ok

    def _collect(self):
        """Reads the form into self.settings. Returns an error message or None."""
        gold = parse_int(self.gold.get())
        if gold is None or not 100_000 <= gold <= 32_000_000:
            return "Gold limit must be between 100,000 and 32,000,000."
        self.gold.set(f"{gold:,}")
        self.settings["gold"] = gold
        return None

    def _bot_args(self):
        s = self.settings
        args = ["--mode", MODES[s["mode"]]["arg"], "--gold", str(s["gold"]),
                "--port", str(s["port"]), "--ld-index", str(s["ld_index"]),
                "--ldconsole", os.path.join(s["ldplayer_dir"], "ldconsole.exe")]
        if s["mode"] == "Trophies":
            args += ["--trophy-filter", str(s["trophy_filter"])]
            if s["drop_trophies"]:
                args += ["--drop-trophies", "drop_yes"]
        else:
            args += ["--treasure-max-trophies", str(s["treasure_max"])]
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
            messagebox.showerror(APP_NAME, "Tesseract OCR was not found.\n\nInstall it as the README says, "
                                           "then start again.")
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
        self._log_line(f"Starting: {self.settings['mode']} mode.")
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
        if was_stopping:
            self._log_line("Stopped.")
        else:
            self._log_line(f"The bot stopped on its own (exit code {code}). See the lines above.")

    def _lock_form(self, running):
        state = "disabled" if running else "normal"
        for w in (self.mode, self.limit, self.gold, self.adv_btn):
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
                if line and not line.startswith(HIDDEN_LOG_PREFIXES):
                    batch.append(line)
                    if self.status == "Starting" and "bot started" in line:
                        self._set_status("Running")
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
                matches, gold, pearls = run_stats(self.started_at)
                self.tiles["Matches"].configure(text=str(matches))
                self.tiles["Gold"].configure(text=short_number(gold))
                self.tiles["Pearls"].configure(text=short_number(pearls))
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

        self.drop = ctk.CTkSwitch(self, text="Lose trophies on purpose (Trophies mode)", progress_color=ACCENT)
        if s["drop_trophies"]:
            self.drop.select()
        self.drop.grid(row=5, column=0, columnspan=3, sticky="w", padx=20, pady=(14, 6))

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
        self.app.settings.update(ldplayer_dir=self.ld_dir.get().strip(), ld_index=index, port=port,
                                 drop_trophies=bool(self.drop.get()))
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
