"""Finds treasures and their light beams in a full match frame (treasure mode).

The model (models/treasure.xml + .bin, a YOLO-pose network converted to OpenVINO) is optional: without it
or without the openvino package, treasure mode only walks the path. Scores and training: HANDOVER.md 5b."""
import os
import time

import cv2
import numpy as np

from paths import LOCK_DIR, ROOT

MODEL = os.path.join(ROOT, "models", "treasure.xml")
CACHE = os.path.join(LOCK_DIR, "model_cache")   # compiled GPU kernels: later starts are quicker
IN_W, IN_H = 960, 544
CONF = 0.4          # 188 of 263 spots with ~40 false ones on the held-out bases (0.3: 197 with 60)
IOU = 0.7
TREASURE, SPARK, BEAM = 0, 1, 2
HUD = ((0, 0, 400, 140), (1210, 0, 1600, 200))  # portraits and boost cards: false alarms sit on them
GEM_MODEL = os.path.join(ROOT, "models", "gem.npz")     # weights of a linear classifier on gem_features()
GEM, GEM_SURE = 0.8, 0.98  # below GEM_SURE it can be a pearl half behind a button or an effect: "gem?"
MERGE = 60          # px: a treasure and the foot of its beam are one spot


def gem_features(crop):
    """Numbers that tell gems (pale pink-violet, pointed) from pearls (deep violet balls), runes and the rest: the colors
    of a 5x5 grid and the edges."""
    grid = cv2.resize(crop, (5, 5), interpolation=cv2.INTER_AREA).astype(np.float32)
    total = grid.sum(2, keepdims=True) + 30
    gray = cv2.cvtColor(cv2.resize(crop, (32, 32), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY).astype(np.float32)
    dx, dy = cv2.Sobel(gray, cv2.CV_32F, 1, 0), cv2.Sobel(gray, cv2.CV_32F, 0, 1)
    turn = ((np.arctan2(dy, dx) % np.pi) / np.pi * 8).astype(int) % 8      # direction of the edge, 8 steps
    cell = np.arange(32) // 8
    edges = np.bincount(((cell[:, None] * 4 + cell) * 8 + turn).ravel(), np.hypot(dx, dy).ravel(), 128).reshape(16, 8)
    edges /= np.linalg.norm(edges, axis=1, keepdims=True) + 100
    return np.concatenate([(grid / total).ravel() * 3, total.ravel() / 400, edges.ravel()]).astype(np.float32)


class TreasureDetector:
    def __init__(self, compiled, device):
        self._net, self.device = compiled, device
        self._gem = np.load(GEM_MODEL) if os.path.exists(GEM_MODEL) else None
        self.broken = False     # set after a failure in a match: not used again in this run

    @classmethod
    def load(cls):
        """A ready detector on the GPU, else on the CPU, or None (says why)."""
        if not os.path.exists(MODEL):
            print("[TREASURE] no treasure model (models/treasure.xml): walking the path only")
            return None
        try:
            import openvino as ov
        except ImportError:
            print("[TREASURE] openvino is not installed: walking the path only")
            return None
        core = ov.Core()
        core.set_property({"CACHE_DIR": CACHE})
        for device in ("GPU", "CPU"):
            if not any(d.startswith(device) for d in core.available_devices):
                continue
            try:
                det = cls(core.compile_model(MODEL, device), device)
                blank = np.zeros((900, 1600, 3), np.uint8)
                det.spots(blank)        # the first run is slow
                t0 = time.perf_counter()
                det.spots(blank)
                print(f"[TREASURE] treasure model ready on {device}, "
                      f"{(time.perf_counter() - t0) * 1000:.0f} ms per frame")
                return det
            except Exception as e:
                print(f"[TREASURE] treasure model failed on {device}: {e}")
        return None

    def detect(self, frame, conf=CONF):
        """[(class, score, (x1, y1, x2, y2), (foot_x, foot_y))] in frame pixels, best first."""
        h, w = frame.shape[:2]
        scale = min(IN_W / w, IN_H / h)
        nw, nh = round(w * scale), round(h * scale)
        px, py = (IN_W - nw) // 2, (IN_H - nh) // 2
        img = np.full((IN_H, IN_W, 3), 114, np.uint8)
        img[py:py + nh, px:px + nw] = cv2.resize(frame, (nw, nh), interpolation=cv2.INTER_LINEAR)
        blob = np.ascontiguousarray(img[:, :, ::-1].transpose(2, 0, 1)[None], dtype=np.float32) / 255
        out = self._net(blob)[0][0].T       # rows: cx cy w h, 3 class scores, top x y v, foot x y v
        cls, score = out[:, 4:7].argmax(1), out[:, 4:7].max(1)
        keep = score >= conf
        out, cls, score = out[keep], cls[keep], score[keep]
        found = []
        for c in np.unique(cls):
            i = np.flatnonzero(cls == c)
            boxes = np.column_stack([out[i, 0] - out[i, 2] / 2, out[i, 1] - out[i, 3] / 2, out[i, 2], out[i, 3]])
            for j in np.asarray(cv2.dnn.NMSBoxes(boxes.tolist(), score[i].tolist(), conf, IOU)).flatten():
                x, y, bw, bh = boxes[j]
                box = tuple(float(v) for v in ((x - px) / scale, (y - py) / scale,
                                               (x + bw - px) / scale, (y + bh - py) / scale))
                foot = (float((out[i[j], 10] - px) / scale), float((out[i[j], 11] - py) / scale))
                found.append((int(c), float(score[i[j]]), box, foot))
        return sorted(found, key=lambda d: -d[1])

    def kind(self, crop):
        """Returns "gem", "gem?" (believe it when a second frame says so too) or "other"."""
        if self._gem is None:
            return "other"
        p = 1 / (1 + np.exp(-(gem_features(crop) @ self._gem["w"] + self._gem["b"])))
        return "gem" if p >= GEM_SURE else "gem?" if p >= GEM else "other"

    def spots(self, frame, conf=CONF):
        """[(x, y, score, kind)]: places to walk to, i.e. treasures and beam feet, merged. Kind: see kind(), or
        None for a beam whose treasure can't be seen."""
        out = []
        for c, s, (x1, y1, x2, y2), foot in self.detect(frame, conf):
            if c == SPARK:
                continue
            x, y = ((x1 + x2) / 2, (y1 + y2) / 2) if c == TREASURE else foot
            kind = None
            crop = frame[max(0, int(y1)):int(y2), max(0, int(x1)):int(x2)]
            if c == TREASURE and min(crop.shape[:2]) >= 10:
                kind = self.kind(crop)
            if any(x1 <= x <= x2 and y1 <= y <= y2 for x1, y1, x2, y2 in HUD):
                continue
            same = next((i for i, o in enumerate(out) if np.hypot(x - o[0], y - o[1]) <= MERGE), None)
            if same is None:
                out.append((x, y, s, kind))
            elif kind and not out[same][3]:         # the beam was the clearer one: keep what the treasure tells
                out[same] = (*out[same][:3], kind)
        return out
