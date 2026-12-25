"""Finds the way out of a video ad: every ad network draws its own close (X) and skip (>|)
icon, so the shapes are drawn here and searched in several sizes in the screen corners."""
import cv2
import numpy as np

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


def find_exit(screen):
    """Best close/skip icon in the top corners as (kind, x, y, score), or None."""
    gray = cv2.cvtColor(screen, cv2.COLOR_BGR2GRAY)
    w = gray.shape[1]
    best = None
    for ox in (0, w - CORNER_W):
        area = gray[:CORNER_H, ox:ox + CORNER_W]
        for kind, icon in ICONS:
            res = cv2.matchTemplate(area, icon, cv2.TM_CCOEFF_NORMED)
            lo, hi, lo_at, hi_at = cv2.minMaxLoc(res)
            # an X can be dark on a light circle too
            score, at = (-lo, lo_at) if kind == "close" and -lo > hi else (hi, hi_at)
            if score >= THRESHOLD and np.isfinite(score) and (best is None or score > best[3]):
                half = icon.shape[0] // 2
                best = (kind, ox + at[0] + half, at[1] + half, round(float(score), 2))
    return best
