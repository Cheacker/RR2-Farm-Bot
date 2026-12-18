"""
Page through the frames you have reviewed, 16 at a time (4x4), with their marks drawn in.

Shows marked and unmarked frames alike, so a beam you stepped past without marking stands out.
Matches are ordered by when you last labeled them; it opens at the last page (your most recent work). Skipped frames (x) get a red border.

Usage:
  uv run python tools/treasure_grid.py
  uv run python tools/treasure_grid.py --match 20261129_000210_b001
  uv run python tools/treasure_grid.py --unmarked      # only frames saved with no marks

Keys:   d / right arrow / space = next page    a / left arrow = previous page    q / Esc = quit
Mouse:  click a frame = open it in treasure_label.py (fix it there, quit with q, the grid reloads)
"""
import argparse
import glob
import json
import os
import subprocess
import sys

import cv2
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FRAMES_DIR = os.path.join(ROOT, "logs", "treasure_frames")
COLORS = {"treasure": (0, 255, 0), "beam": (0, 200, 255), "spark": (255, 0, 255), "line": (255, 255, 0)}
ARROWS = {2424832: ord("a"), 65361: ord("a"), 2555904: ord("d"), 65363: ord("d")}
COLS = ROWS = 4
BAR = 26
WIN = "treasure grid"


def reviewed(match_filter, unmarked_only):
    """[(match_dir, frame name, marks, skipped)]; the match labeled most recently comes last."""
    out = []
    for lp in sorted(glob.glob(os.path.join(FRAMES_DIR, "*", "labels.json")), key=os.path.getmtime):
        match_dir = os.path.dirname(lp)
        if match_filter and os.path.basename(match_dir) != match_filter:
            continue
        with open(lp, encoding="utf-8") as f:
            labels = json.load(f)
        skipped = set(labels.get("skipped", []))
        for fname, marks in sorted(labels.get("frames", {}).items()):
            if unmarked_only and (marks or fname in skipped):
                continue
            out.append((match_dir, fname, marks, fname in skipped))
    return out


def tile(item, tw, th):
    match_dir, fname, marks, skipped = item
    img = cv2.imread(os.path.join(match_dir, fname))
    if img is None:
        img = np.zeros((900, 1600, 3), np.uint8)
    for m in marks:
        c = COLORS.get(m["cls"], (255, 255, 255))
        if m["cls"] == "line":
            cv2.line(img, (m["x1"], m["y1"]), (m["x2"], m["y2"]), c, 6)
            cv2.circle(img, (m["x2"], m["y2"]), 18, c, -1)
        elif "w" in m:
            cv2.rectangle(img, (m["x"] - m["w"] // 2, m["y"] - m["h"] // 2),
                          (m["x"] + m["w"] // 2, m["y"] + m["h"] // 2), c, 6)
        else:
            cv2.circle(img, (m["x"], m["y"]), 40, c, 6)
    if skipped:
        cv2.rectangle(img, (0, 0), (img.shape[1] - 1, img.shape[0] - 1), (0, 0, 255), 24)
    img = cv2.resize(img, (tw, th), interpolation=cv2.INTER_AREA)
    bar = np.zeros((BAR, tw, 3), np.uint8)
    n_t = sum(m["cls"] == "treasure" for m in marks)
    n_b = sum(m["cls"] == "beam" for m in marks)
    n_s = sum(m["cls"] == "spark" for m in marks)
    n_l = sum(m["cls"] == "line" for m in marks)
    tag = "SKIPPED" if skipped else (f"T{n_t} B{n_b} S{n_s} L{n_l}" if marks else "no marks")
    cv2.putText(bar, f"{os.path.basename(match_dir)[-13:]} {fname[:6]}  {tag}", (4, 18), 0, 0.5,
                (0, 0, 255) if skipped else (255, 255, 255), 1)
    return np.vstack([img, bar])


def page_image(items, page, tw, th):
    chunk = items[page * COLS * ROWS:(page + 1) * COLS * ROWS]
    blank = np.zeros((th + BAR, tw, 3), np.uint8)
    tiles = [tile(it, tw, th) for it in chunk] + [blank] * (COLS * ROWS - len(chunk))
    rows = [np.hstack(tiles[r * COLS:(r + 1) * COLS]) for r in range(ROWS)]
    return np.vstack(rows)


def main():
    ap = argparse.ArgumentParser(description="Review labeled frames 16 at a time.")
    ap.add_argument("--match", help="only this match folder")
    ap.add_argument("--unmarked", action="store_true", help="only frames saved with no marks")
    ap.add_argument("--width", type=int, default=1500, help="window width in px (default 1500)")
    args = ap.parse_args()
    tw = args.width // COLS
    th = tw * 9 // 16
    items = reviewed(args.match, args.unmarked)
    if not items:
        print("No reviewed frames found.")
        return
    pages = (len(items) - 1) // (COLS * ROWS) + 1
    state = {"page": pages - 1, "click": None}

    def on_mouse(event, x, y, flags, param):
        if event == cv2.EVENT_LBUTTONDOWN:
            state["click"] = (x // tw, y // (th + BAR))

    cv2.namedWindow(WIN, cv2.WINDOW_AUTOSIZE)
    cv2.setMouseCallback(WIN, on_mouse)
    dirty = True
    while True:
        if dirty:
            p = state["page"]
            cv2.imshow(WIN, page_image(items, p, tw, th))
            cv2.setWindowTitle(WIN, f"{WIN}  page {p + 1}/{pages}  ({len(items)} frames)  "
                                    f"a/d = page, click = open in labeler, q = quit")
            dirty = False
        k = cv2.waitKeyEx(50)
        if cv2.getWindowProperty(WIN, cv2.WND_PROP_VISIBLE) < 1:
            break
        if state["click"]:
            c, r = state["click"]
            state["click"] = None
            i = state["page"] * COLS * ROWS + r * COLS + c
            if c < COLS and r < ROWS and i < len(items):
                match_dir, fname = items[i][0], items[i][1]
                subprocess.run([sys.executable, os.path.join(ROOT, "tools", "treasure_label.py"),
                                "--match", os.path.basename(match_dir), "--frame", fname])
                items = reviewed(args.match, args.unmarked) or items
                pages = (len(items) - 1) // (COLS * ROWS) + 1
                state["page"] = min(state["page"], pages - 1)
                dirty = True
            continue
        if k == -1:
            continue
        k = ARROWS.get(k, k & 0xFF)
        k = ord(chr(k).lower()) if 65 <= k <= 90 else k
        if k in (ord("q"), 27):
            break
        if k in (ord("d"), ord(" ")) and state["page"] < pages - 1:
            state["page"] += 1
            dirty = True
        elif k == ord("a") and state["page"] > 0:
            state["page"] -= 1
            dirty = True
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
