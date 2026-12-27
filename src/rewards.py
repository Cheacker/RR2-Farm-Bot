"""Reads the "Hidden Treasures" list of the result screen: which treasures a match brought, and how much of each.

The panel shows three rows and scrolls itself to the end; the rows further up are found by dragging it down again
(RR2Bot._read_treasures). Kinds: gems, pearls, pet food, tokens and four sorts of runes, told apart by their icon."""
import re

import cv2
import numpy as np

PANEL = (832, 385, 1300, 678)       # x1, y1, x2, y2 of the scrolling list
ICON = (850, 922)                   # x of the icon
NAME, AMOUNT = (922, 1238), (1236, 1290)    # x of the name / of a "+1"
WIDE = (1060, 1290)                 # x of the amount in a row without a name: "+131"
ROW_H = (74, 90)                    # height of a row that shows completely
KINDS = {"gem": "Gems", "pearl": "Pearls", "food": "Pet food", "rune_hero": "Hero rune", "rune_troop": "Troop rune",
         "rune_tower": "Tower rune", "rune_spell": "Spell rune"}
OTHER = "Token"
SAME_ICON = 0.6
PURPLE, PINK = 0.32, 0.12          # share of the icon in that color: a pearl, a gem


def find_rows(screen):
    """(y1, y2) of every complete row, top to bottom."""
    x1, y1, x2, y2 = PANEL
    strip = screen[y1:y2, x1 + 4:x1 + 12].astype(int).mean(1)
    dark = (strip[:, 2] < 158) & (strip[:, 2] > 120) & (strip[:, 1] < 40)
    rows, start = [], None
    for i, d in enumerate(np.append(dark, False)):
        if d and start is None:
            start = i
        elif not d and start is not None:
            if ROW_H[0] <= i - start <= ROW_H[1]:
                rows.append((y1 + start, y1 + i))
            start = None
    return rows


def kind_of(vision, screen, y1, y2):
    icon = screen[y1:y2, ICON[0]:ICON[1]]
    hsv = cv2.cvtColor(icon, cv2.COLOR_BGR2HSV)
    if (cv2.inRange(hsv, (122, 90, 60), (155, 255, 255)) > 0).mean() > PURPLE:
        return "pearl"      # gems and pearls turn while they are shown: one picture doesn't fit
    if (cv2.inRange(hsv, (163, 90, 170), (176, 255, 255)) > 0).mean() > PINK:
        return "gem"
    best = max(KINDS, key=lambda k: _score(vision, icon, k))
    return best if _score(vision, icon, best) >= SAME_ICON else "token"


def _score(vision, icon, kind):
    t = vision.templates.get(f"treasure_{kind}")
    return -1 if t is None else float(cv2.matchTemplate(icon, t, cv2.TM_CCOEFF_NORMED).max())


def read_row(vision, screen, y1, y2):
    """{"kind", "name", "amount"} of one row."""
    kind = kind_of(vision, screen, y1, y2)
    y1, y2 = y1 + 12, y2 - 12
    if not kind.startswith("rune"):
        return {"kind": kind, "name": KINDS.get(kind, OTHER), "amount": amount_of(vision, screen, WIDE[0], y1, WIDE[1], y2)}
    name = re.sub(r"[^a-z0-9:()' -]", "", vision.read_region_text(screen, NAME[0], y1, NAME[1], y2)).strip(" -:'")
    name = re.sub(r"\s*\(?level\s*(\d)\)?.*", r" (level \1)", name)
    amount = amount_of(vision, screen, AMOUNT[0], y1, AMOUNT[1], y2)
    return {"kind": kind, "name": name.capitalize() or KINDS[kind], "amount": amount}


def amount_of(vision, screen, x1, y1, x2, y2):
    """The number of a "+12". The plus is cut off first: OCR takes it for a 4."""
    white = (screen[y1:y2, x1:x2].min(2) > 170).astype(np.uint8)
    n, _, st, _ = cv2.connectedComponentsWithStats(white)
    signs = sorted((st[i] for i in range(1, n) if st[i][cv2.CC_STAT_AREA] >= 25), key=lambda s: s[0])
    if len(signs) < 2:
        return 1
    return vision.read_region_number(screen, x1 + int(signs[1][0]) - 4, y1, x2 + 8, y2) or 1


def merge(upper, lower):
    """Rows of two views of the list (dragged down in between), as one list. Rows are compared as pictures."""
    for n in range(min(len(upper), len(lower)), 0, -1):
        if all(same(a, b) for a, b in zip(upper[-n:], lower[:n])):
            return upper + lower[n:]
    return upper + lower


def same(a, b):
    h = min(len(a), len(b)) - 6
    return float(cv2.matchTemplate(a, b[3:3 + h, 4:-4], cv2.TM_CCOEFF_NORMED).max()) > 0.9
