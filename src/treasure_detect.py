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
MERGE = 60          # px: a treasure and the foot of its beam are one spot


class TreasureDetector:
    def __init__(self, compiled, device):
        self._net, self.device = compiled, device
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

    def spots(self, frame, conf=CONF):
        """[(x, y, score)]: places to walk to, i.e. treasures and beam feet, merged."""
        out = []
        for c, s, (x1, y1, x2, y2), foot in self.detect(frame, conf):
            if c == SPARK:
                continue
            x, y = ((x1 + x2) / 2, (y1 + y2) / 2) if c == TREASURE else foot
            if any(x1 <= x <= x2 and y1 <= y <= y2 for x1, y1, x2, y2 in HUD):
                continue
            if all(np.hypot(x - a, y - b) > MERGE for a, b, _ in out):
                out.append((x, y, s))
        return out
