"""Finds the way out of a video ad: every ad network draws its own close (X) and skip (>|)
icon, so the shapes are drawn here and searched in several sizes in the screen corners.
AdExit decides what to do next: tap the icon, tap a written button, or press back."""
import math
import re

import cv2
import numpy as np
import pytesseract

import vision  # noqa: F401  (points pytesseract at the bundled Tesseract)

CORNER_W, CORNER_H = 230, 130     # icons sit within this distance of a top corner
THRESHOLD = 0.80


def _icon(kind, size):
    """White icon on black, `size` px high, with a margin."""
    s = size * 4
    pad = s // 4
    img = np.zeros((s + 2 * pad, s + 2 * pad), np.uint8)
    a, b = pad, pad + s
    if kind == "close":
        t = max(s // 7, 1)
        cv2.line(img, (a, a), (b, b), 255, t, cv2.LINE_AA)
        cv2.line(img, (a, b), (b, a), 255, t, cv2.LINE_AA)
    else:
        w = int(s * 0.65)
        cv2.fillPoly(img, [np.array([(a, a), (a, b), (a + w, (a + b) // 2)])], 255, cv2.LINE_AA)
        cv2.rectangle(img, (a + int(s * 0.85), a), (b, b), 255, -1)
    side = size + 2 * (size // 4)
    return cv2.resize(img, (side, side), interpolation=cv2.INTER_AREA)


ICONS = [(kind, _icon(kind, size)) for kind in ("close", "skip")
         for size in (12, 14, 16, 18, 21, 24, 28, 32, 37)]


def find_exit(screen, bottom=False, ignore=()):
    """Best close/skip icon in the top corners (bottom=True: in all four) as
    (kind, x, y, score), or None. `ignore`: (kind, x, y) spots that did nothing."""
    gray = cv2.cvtColor(screen, cv2.COLOR_BGR2GRAY)
    h, w = gray.shape
    best = None
    for oy in (0, h - CORNER_H) if bottom else (0,):
        for ox in (0, w - CORNER_W):
            area = gray[oy:oy + CORNER_H, ox:ox + CORNER_W]
            for kind, icon in ICONS:
                res = cv2.matchTemplate(area, icon, cv2.TM_CCOEFF_NORMED)
                lo, hi, lo_at, hi_at = cv2.minMaxLoc(res)
                # an X can be dark on a light circle too
                score, at = (-lo, lo_at) if kind == "close" and -lo > hi else (hi, hi_at)
                if score >= THRESHOLD and np.isfinite(score) and (best is None or score > best[3]):
                    half = icon.shape[0] // 2
                    x, y = ox + at[0] + half, oy + at[1] + half
                    if not _near(ignore, kind, x, y):
                        best = (kind, x, y, round(float(score), 2))
    return best


def _near(spots, kind, x, y):
    return any(k == kind and math.dist((x, y), (sx, sy)) < 25 for k, sx, sy in spots)


# Whole lines only: "skip" in the middle of a sentence is not a button.
EXIT_TEXT = re.compile(r"(skip|close)( (ad|ads|video))?|no,? thanks")
STORE_TEXT = re.compile(r"\b(install|download|play now|get it on|google play)\b")


def read_buttons(screen):
    """OCR the ad: ((text, x, y) of a written skip/close button or None, True if an
    install button is visible). Takes 2-3 seconds."""
    gray = cv2.cvtColor(screen, cv2.COLOR_BGR2GRAY)
    white = cv2.threshold(gray, 225, 255, cv2.THRESH_BINARY_INV)[1]   # white text on a busy picture
    found, store = None, False
    for img in (gray, white):
        d = pytesseract.image_to_data(img, config="--psm 11 --oem 3", output_type=pytesseract.Output.DICT)
        lines = {}
        for i, word in enumerate(d["text"]):
            if word.strip() and float(d["conf"][i]) >= 50:
                lines.setdefault((d["block_num"][i], d["par_num"][i], d["line_num"][i]), []).append(i)
        for ids in lines.values():
            text = " ".join(d["text"][i] for i in ids).lower().strip(" .:>|»x×")
            store = store or bool(STORE_TEXT.search(text))
            if found is None and EXIT_TEXT.fullmatch(text):
                x1, y1 = min(d["left"][i] for i in ids), min(d["top"][i] for i in ids)
                x2 = max(d["left"][i] + d["width"][i] for i in ids)
                y2 = max(d["top"][i] + d["height"][i] for i in ids)
                found = (text, (x1 + x2) // 2, (y1 + y2) // 2)
    return found, store


class AdExit:
    """What to do with an ad that is on screen. next() returns ("tap", x, y, why),
    ("back", why) or None. An install button is never tapped."""

    BOTTOM_AFTER = 45     # s: icons are nearly always at the top, look below only later
    OCR_EVERY = 5         # s between two text readings
    BACK_INSTALL = 30     # s: from here on back is pressed on an end card (install button)
    BACK_ANY = 60         # s: ... and on any ad without a way out
    BACK_EVERY = 8
    TRIES, REST = 3, 20   # a spot tapped 3 times without effect is left alone for 20 s

    def __init__(self):
        self.taps = []                          # (waited, kind, x, y)
        self.last_ocr = self.last_back = -999

    def _dead(self, waited):
        recent = [(k, x, y) for t, k, x, y in self.taps if waited - t < self.REST]
        return [s for s in recent if sum(_near([s], *r) for r in recent) >= self.TRIES]

    def _tap(self, waited, kind, x, y, why):
        self.taps.append((waited, kind, x, y))
        return "tap", x, y, why

    def next(self, screen, waited):
        dead = self._dead(waited)
        icon = find_exit(screen, bottom=waited >= self.BOTTOM_AFTER, ignore=dead)
        if icon:
            kind, x, y, score = icon
            return self._tap(waited, kind, x, y, f"{kind} icon, score {score}")
        if waited - self.last_ocr < self.OCR_EVERY:
            return None
        self.last_ocr = waited
        text, store = read_buttons(screen)
        if text and not _near(dead, "text", *text[1:]):
            return self._tap(waited, "text", text[1], text[2], f"'{text[0]}' button")
        if (waited >= (self.BACK_INSTALL if store else self.BACK_ANY)
                and waited - self.last_back >= self.BACK_EVERY):
            self.last_back = waited
            return "back", "install button and no close icon" if store else "no way out found"
        return None
