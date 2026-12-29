"""What treasure mode brought in: logs/treasures.csv (a row per match) and logs/treasure_items.csv (a row per reward).
The bot writes them and decides from them when the drops have run dry; the control panel shows them."""
import csv
import os
import time
from datetime import datetime

from paths import LOG_DIR

MATCHES = os.path.join(LOG_DIR, "treasures.csv")
ITEMS = os.path.join(LOG_DIR, "treasure_items.csv")
MATCH_COLUMNS = ["time", "base", "trophies", "outcome", "king_x_max", "match_s", "treasures", "dropped", "collected"]
ITEM_COLUMNS = ["time", "base", "kind", "name", "amount"]
DAILY_LIMIT = 80        # the game's limit since March 2024
# Drops fade out after 60-65 collected treasures a day: 10 matches in a row dropped 29-58 before, 11-15 after
# (27-29 December 2026).
DRY_MATCHES, DRY_DROPS = 10, 15     # this few treasures dropped in the last matches: the day is finished
DAY = 24 * 3600


def day_start(now=None):
    """Start of the game's day. It changes between 20:12 and 00:11 UTC; midnight UTC is assumed."""
    now = time.time() if now is None else now
    return now - now % DAY


def _seconds(text):
    return datetime.strptime(text, "%Y-%m-%d %H:%M:%S").timestamp()


def _append(path, columns, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    new = not os.path.exists(path)
    if not new:
        _add_columns(path, columns)
    with open(path, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if new:
            w.writerow(columns)
        w.writerows(rows)


def _add_columns(path, columns):
    """Files of older versions: the new columns are added, empty."""
    with open(path, newline="", encoding="utf-8") as f:
        rows = list(csv.reader(f))
    if rows and len(rows[0]) >= len(columns):
        return
    tmp = path + ".tmp"
    with open(tmp, "w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows([columns] + [r + [""] * (len(columns) - len(r)) for r in rows[1:]])
    os.replace(tmp, path)


def write_match(base, trophies, outcome, king_x, seconds, items, dropped, collected):
    """items: the rewards of the match (rewards.read_row), None if the list could not be read."""
    now = time.strftime("%Y-%m-%d %H:%M:%S")
    text = "?" if items is None else " | ".join(f"{i['name']} +{i['amount']}" for i in items)
    _append(MATCHES, MATCH_COLUMNS, [[now, base, trophies, outcome, king_x, f"{seconds:.0f}", text, dropped, collected]])
    if items:
        _append(ITEMS, ITEM_COLUMNS, [[now, base, i["kind"], i["name"], i["amount"]] for i in items])


def _read(path, since):
    rows = []
    try:
        with open(path, encoding="utf-8", newline="") as f:
            for row in csv.DictReader(f):
                try:
                    row["t"] = _seconds(row["time"])
                except (KeyError, TypeError, ValueError):
                    continue
                if row["t"] >= since:
                    rows.append(row)
    except OSError:
        pass
    return rows


def _int(text):
    return int(text) if text and text.isdigit() else 0


def matches(since):
    """[{"t", "seconds", "dropped", "collected"}] of the matches since then."""
    return [{"t": r["t"], "seconds": _int(r.get("match_s")), "dropped": _int(r.get("dropped")),
             "collected": _int(r.get("collected"))} for r in _read(MATCHES, since) if r.get("dropped")]


def items(since):
    """[{"kind", "name", "amount", "times"}] of the rewards since then, the same ones added up, gems first."""
    out = {}
    for r in _read(ITEMS, since):
        i = out.setdefault((r["kind"], r["name"]), {"kind": r["kind"], "name": r["name"], "amount": 0, "times": 0})
        i["amount"] += _int(r["amount"])
        i["times"] += 1
    order = ["gem", "token", "food", "pearl", "rune_hero", "rune_troop", "rune_tower", "rune_spell"]
    return sorted(out.values(), key=lambda i: (order.index(i["kind"]) if i["kind"] in order else 9, -i["amount"], i["name"]))


def ran_dry(now=None):
    """True when today's last matches dropped next to nothing."""
    last = matches(day_start(now))[-DRY_MATCHES:]
    return len(last) == DRY_MATCHES and sum(m["dropped"] for m in last) <= DRY_DROPS
