"""
Build a crop dataset from the treasure labels (tools/treasure_label.py).

For every reviewed frame:
  - each beam line (key 4) -> crops of the beam's body at points along its visible part, in
    dataset/treasure/beam_body/; the line itself (top, foot, foot state) goes to lines.csv for the
    beam-geometry work
  - each other mark -> a crop in dataset/treasure/<class>/ (plus small shifted copies); a box mark is
    cropped as a square 30 % larger than its longer side, a point mark at --size; all crops are
    scaled to --size x --size
dataset/treasure/index.csv: file, class, match, frame, x, y, side (crop side in frame px), occ (partly hidden).
  - hard negatives: beam suggestions the labeler dismissed, and the brightest glow spots of the
    world area that are not near a mark
  - random negatives from the world area, away from every mark
The folder is rebuilt from scratch on every run.

Usage:
  uv run python tools/treasure_dataset.py
  uv run python tools/treasure_dataset.py --size 96 --neg 4 --hard 3
"""
import argparse
import csv
import glob
import json
import os
import shutil
import sys

import cv2
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from treasure_vision import crop, glow, world_mask  # noqa: E402

FRAMES_DIR = os.path.join(ROOT, "logs", "treasure_frames")
OUT_DIR = os.path.join(ROOT, "dataset", "treasure")
SHIFTS = [(0, 0), (-1, 0), (1, 0), (0, -1), (0, 1)]   # in units of 1/12 of the crop side
MARGIN = 1.3              # a box is cropped as a square 30 % larger than its longer side


def mark_side(m, size):
    """Crop side in frame px: box marks by their size, point marks the default size."""
    return max(int(max(m["w"], m["h"]) * MARGIN), 32) if "w" in m else size


LINE_POINTS = (0.2, 0.4, 0.6, 0.8)    # where along a beam line its body is cropped (0 = top, 1 = foot)


def dist2(m, x, y):
    """Squared distance to a mark's point, or to the nearest point of a line mark."""
    if "x1" not in m:
        return (m["x"] - x) ** 2 + (m["y"] - y) ** 2
    ax, ay, bx, by = m["x1"], m["y1"], m["x2"], m["y2"]
    L2 = (bx - ax) ** 2 + (by - ay) ** 2 or 1
    t = min(1.0, max(0.0, ((x - ax) * (bx - ax) + (y - ay) * (by - ay)) / L2))
    return (ax + t * (bx - ax) - x) ** 2 + (ay + t * (by - ay) - y) ** 2


def far_from(x, y, marks, dist):
    """True if (x, y) is far from every mark, including the whole length of beam lines."""
    return all(dist2(m, x, y) > (dist + max(m.get("w", 0), m.get("h", 0)) / 2) ** 2 for m in marks)


def scaled_crop(frame, x, y, side, size):
    c = crop(frame, x, y, side)
    return c if side == size else cv2.resize(c, (size, size), interpolation=cv2.INTER_AREA)


def hard_points(frame, marks, n, dist):
    """Brightest glow peaks in the world area, at least `dist` from marks and each other."""
    g = cv2.GaussianBlur(glow(frame), (0, 0), 6) * world_mask(*frame.shape[:2])
    pts = []
    for _ in range(n * 4):
        _, v, _, (x, y) = cv2.minMaxLoc(g)
        if v <= 5:
            break
        cv2.circle(g, (x, y), dist, 0, -1)
        if far_from(x, y, marks, dist):
            pts.append((x, y))
            if len(pts) == n:
                break
    return pts


def random_points(frame, marks, n, dist, rng):
    ys, xs = np.nonzero(world_mask(*frame.shape[:2]))
    pts = []
    for _ in range(n * 20):
        k = rng.integers(len(xs))
        x, y = int(xs[k]), int(ys[k])
        if far_from(x, y, marks, dist):
            pts.append((x, y))
            if len(pts) == n:
                break
    return pts


def main():
    ap = argparse.ArgumentParser(description="Crop dataset from treasure labels.")
    ap.add_argument("--size", type=int, default=96, help="crop size in px (default 96)")
    ap.add_argument("--neg", type=int, default=4, help="random negatives per frame")
    ap.add_argument("--hard", type=int, default=3, help="glow-peak negatives per frame")
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args()
    rng = np.random.default_rng(args.seed)

    if os.path.isdir(OUT_DIR):
        shutil.rmtree(OUT_DIR)
    os.makedirs(OUT_DIR)
    rows = []
    lines = []
    counts = {}
    n_frames = 0

    def put(frame, cls, match, fname, x, y, side, tag, occ=""):
        d = os.path.join(OUT_DIR, cls)
        os.makedirs(d, exist_ok=True)
        name = f"{match}_{os.path.splitext(fname)[0]}_{tag}.png"
        cv2.imwrite(os.path.join(d, name), scaled_crop(frame, x, y, side, args.size))
        rows.append([f"{cls}/{name}", cls, match, fname, x, y, side, occ])
        counts[cls] = counts.get(cls, 0) + 1

    def neg_side():
        # negatives at the same spread of scales as the boxes, so size alone gives nothing away
        return int(rng.integers(args.size * 2 // 3, args.size * 2 + 1))

    for lp in sorted(glob.glob(os.path.join(FRAMES_DIR, "*", "labels.json"))):
        match_dir = os.path.dirname(lp)
        match = os.path.basename(match_dir)
        with open(lp, encoding="utf-8") as f:
            labels = json.load(f)
        frames = labels.get("frames", {})
        rejected = labels.get("rejected", {})
        skipped = set(labels.get("skipped", []))          # treasure hidden: neither positive nor negative
        for fname, marks in sorted(frames.items()):
            if fname in skipped:
                continue
            frame = cv2.imread(os.path.join(match_dir, fname))
            if frame is None:
                continue
            n_frames += 1
            world = world_mask(*frame.shape[:2])
            for j, m in enumerate(marks):
                if m["cls"] == "line":
                    lines.append([match, fname, m["x1"], m["y1"], m["x2"], m["y2"], m.get("foot", "visible")])
                    for t in LINE_POINTS:
                        x = int(m["x1"] + t * (m["x2"] - m["x1"]))
                        y = int(m["y1"] + t * (m["y2"] - m["y1"]))
                        if 0 <= x < world.shape[1] and 0 <= y < world.shape[0] and world[y, x]:
                            put(frame, "beam_body", match, fname, x, y, args.size, f"m{j}t{int(t * 10)}")
                    continue
                if not world[min(max(m["y"], 0), world.shape[0] - 1), min(max(m["x"], 0), world.shape[1] - 1)]:
                    counts["(under HUD, left out)"] = counts.get("(under HUD, left out)", 0) + 1
                    continue                   # crop would be mostly HUD; the bot ignores the HUD anyway
                side = mark_side(m, args.size)
                step = max(side // 12, 2)
                for s, (dx, dy) in enumerate(SHIFTS):
                    put(frame, m["cls"], match, fname, m["x"] + dx * step, m["y"] + dy * step, side, f"m{j}s{s}",
                        m.get("occ", ""))
            for j, r in enumerate(rejected.get(fname, [])):    # suggestions the labeler dismissed
                put(frame, "neg_hard", match, fname, r["x"], r["y"], args.size, f"x{j}")
            for j, (x, y) in enumerate(hard_points(frame, marks, args.hard, args.size)):
                put(frame, "neg_hard", match, fname, x, y, neg_side(), f"h{j}")
            for j, (x, y) in enumerate(random_points(frame, marks, args.neg, args.size, rng)):
                put(frame, "neg", match, fname, x, y, neg_side(), f"r{j}")

    with open(os.path.join(OUT_DIR, "index.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["file", "class", "match", "frame", "x", "y", "side", "occ"])
        w.writerows(rows)
    with open(os.path.join(OUT_DIR, "lines.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["match", "frame", "x1", "y1", "x2", "y2", "foot"])
        w.writerows(lines)
    print(f"{n_frames} reviewed frames -> {len(rows)} crops, {len(lines)} beam lines in "
          f"{os.path.relpath(OUT_DIR, ROOT)}")
    for cls, n in sorted(counts.items()):
        print(f"  {cls:10s} {n}")
    if n_frames == 0:
        print("No labels yet: run tools/treasure_label.py first.")


if __name__ == "__main__":
    main()
