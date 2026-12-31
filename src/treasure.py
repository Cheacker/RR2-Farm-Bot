"""Treasure mode: favorite bases, the king's path follower, and the Hidden Treasures
read-out. Used by RR2Bot when started with --mode treasure.

Goal (user, 2026-11-26): destroy as many towers as possible; reaching the castle
counts as success, dying at the castle is normal (the treasure set has no resistance).
"""
import json
import math
import os
import time

import cv2
import numpy as np

from paths import ROOT as ROOT_DIR
BASES_DIR = os.path.join(ROOT_DIR, "treasure_bases")   # local, gitignored (name crops)
BASES_JSON = os.path.join(BASES_DIR, "bases.json")

# Favorite Players list rows (1600x900). The row is found by its yellow swords button.
# Page size -> where a row has its trophies and name: x1, dy1, x2, dy2 around the swords' centre y.
# Since 2026-12-31 the game shrinks the whole Favorites page by 3 % about a second after it opens.
FAV_LAYOUTS = {1.0: ((1245, -25, 1350, 25), (630, -38, 1100, 8)),
               0.97: ((1258, -24, 1358, 24), (612, -37, 1068, 8))}
FAV_NAME_SIZE = (470, 46)       # names are compared at the size of the full page
NAME_MATCH = 0.85                           # name-crop similarity to call two rows the same base


def _gray(img):
    return cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)


class TreasureBases:
    """Favorite bases recognised by an image of their name (OCR can't read many of the
    names, e.g. Vietnamese or the italic list font). Persists attack history and the
    bases where the king died on the path twice in a row (those are never attacked again)."""

    def __init__(self):
        os.makedirs(BASES_DIR, exist_ok=True)
        self.meta = {}
        if os.path.exists(BASES_JSON):
            try:
                with open(BASES_JSON, encoding="utf-8") as f:
                    self.meta = json.load(f)
            except (OSError, ValueError) as e:
                print(f"[TREASURE] bases.json unreadable, starting fresh: {e}")
        self.crops = {}
        for bid in self.meta:
            img = cv2.imread(os.path.join(BASES_DIR, f"{bid}.png"), cv2.IMREAD_GRAYSCALE)
            if img is not None:
                self.crops[bid] = img

    def _save(self):
        tmp = BASES_JSON + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.meta, f, indent=1)
        os.replace(tmp, BASES_JSON)

    def identify(self, name_crop_bgr):
        """Base id for this name crop, registering a new base if unknown."""
        g = _gray(name_crop_bgr)
        best, best_id = 0.0, None
        for bid, ref in self.crops.items():
            # the stored crop is matched inside the new one shrunk by a few px, so a
            # row that sits a pixel or two off still matches
            inner = ref[4:-4, 6:-6]
            if inner.shape[0] > g.shape[0] or inner.shape[1] > g.shape[1]:
                continue
            v = cv2.minMaxLoc(cv2.matchTemplate(g, inner, cv2.TM_CCOEFF_NORMED))[1]
            if v > best:
                best, best_id = v, bid
        if best_id is not None and best >= NAME_MATCH:
            return best_id
        bid = f"b{len(self.meta) + 1:03d}"
        while bid in self.meta:
            bid += "x"
        cv2.imwrite(os.path.join(BASES_DIR, f"{bid}.png"), g)
        self.crops[bid] = g
        self.meta[bid] = {"first_seen": time.strftime("%Y-%m-%d %H:%M:%S"), "attacks": 0,
                          "last_attack": 0, "banned": False, "trophies": None}
        self._save()
        return bid

    def note_trophies(self, bid, trophies):
        if trophies and self.meta[bid].get("trophies") != trophies:
            self.meta[bid]["trophies"] = trophies
            self._save()

    def attacked(self, bid):
        m = self.meta[bid]
        m["attacks"] = m.get("attacks", 0) + 1
        m["last_attack"] = time.time()
        self._save()

    def ban(self, bid, reason):
        self.meta[bid]["banned"] = True
        self.meta[bid]["ban_reason"] = reason
        self._save()

    def note_path_death(self, bid, reason, limit=2):
        """Count a death on the path (before the castle); ban the base at `limit` in a row. Returns True if banned."""
        m = self.meta[bid]
        m["path_deaths"] = m.get("path_deaths", 0) + 1
        if m["path_deaths"] >= limit:
            self.ban(bid, reason)
            return True
        self._save()
        return False

    def note_castle(self, bid):
        """He got through: the deaths before it no longer count."""
        if self.meta.get(bid, {}).pop("path_deaths", 0):
            self._save()

    def seen_active(self, bid):
        self.meta[bid]["seen_active"] = time.time()   # in memory; saved with the next write

    def recently_active(self, bid, window=30 * 60):
        return time.time() - self.meta.get(bid, {}).get("seen_active", 0) < window

    def mark_busy(self, bid, seconds=15 * 60):
        """Owner is online ('Take me back' while loading): skip the base for a while."""
        self.meta[bid]["busy_until"] = time.time() + seconds
        self._save()

    def available(self, bid):
        m = self.meta.get(bid, {})
        return not m.get("banned") and m.get("busy_until", 0) < time.time()

    def banned(self, bid):
        return self.meta.get(bid, {}).get("banned", False)

    def last_attack(self, bid):
        return self.meta.get(bid, {}).get("last_attack", 0)


class Walk:
    """Where the king went between two moments, from the finger commands: a finger held down makes him walk on
    in that direction, a tap makes him walk to the tapped point and stop there (measured 2026-12-25)."""

    SPEED = 330             # px/s on screen

    def __init__(self):
        self.cmds = []      # (time, unit x, unit y, distance or None for a held finger)

    def command(self, t, dx, dy, tap):
        d = math.hypot(dx, dy)
        self.cmds = self.cmds[-7:] + [(t, dx / d if d else 0, dy / d if d else 0, d if tap else None)]

    def stop(self, t):
        self.cmds = self.cmds[-7:] + [(t, 0, 0, 0)]

    def moved(self, t1, t2, pace=1.0):
        """(dx, dy) walked from t1 to t2 at `pace` times the usual speed."""
        x = y = 0
        for i, (t, ux, uy, d) in enumerate(self.cmds):
            end = self.cmds[i + 1][0] if i + 1 < len(self.cmds) else t2
            a, b = max(t1, t), min(t2, end)
            if b <= a:
                continue
            a, b = self.SPEED * pace * (a - t), self.SPEED * pace * (b - t)
            if d is not None:
                a, b = min(a, d), min(b, d)
            x += ux * (b - a)
            y += uy * (b - a)
        return x, y


class TreasureSeeker:
    """Decides which detected spot (treasure or beam foot) the king walks to, and for how long.

    The king stays at the same place on screen and the world moves under him, against his walk
    (Walk). That is how a spot is found again in the next frame, and where it is assumed to be while units
    or spells hide it. One seen in 2 of the last 3 frames, or once very clearly, is real. A detour
    ends the moment he gets there (reached): he walks on at once, and if the next frames still show the spot he
    turns to it again. It also ends when the spot is lost or doesn't get closer in time.
    gems_only: he stays there until LOOKS frames in a row don't show the gem (PathFollower.step), and a known gem is
    followed whatever it is taken for while something covers it."""

    KING = (800, 420)       # his feet
    NEAR = 130              # px: he is on it; vanishing here means it was picked up
    SURE = 0.8              # score of a spot that needs no second look
    MAX_START = 750         # px: spots further away are not worth leaving the path for
    TOP_PACE = 3.0          # fastest move of the world, in usual speeds
    SLACK = 110             # px: how far a spot may be off its expected line, plus 35% of the way
    MISSES = 5              # frames without a detection before a spot is dropped
    SWITCH = 150            # px: a spot this much nearer than the current one is taken first
    MAX_TIME = 6.0          # s for one detour
    STUCK_TIME = 1.7        # s without getting STUCK_PX closer: something is in the way
    STUCK_PX = 40
    VISITS = 3              # times he walks over one spot before it is left alone
    LOOKS = 3               # gems_only: frames without the gem before he leaves its place
    SHORT = 250             # px: seen again this far away after "reached", he was kept from it
    COOLDOWN = 3.0          # s without a new detour after a failed one; doubles with each further failure in a
    MAX_COOLDOWN = 12.0     # row: a treasure on the next lane of a winding path can only be reached along the path

    def __init__(self, gems_only=False):
        self.gems_only = gems_only      # spots of any kind come in, but only a gem starts a detour
        self.tracks, self.target, self.last_t, self.wait_until = [], None, None, 0
        self.pace = 1.0     # his real speed lately, in usual speeds: 0 = blocked
        self.fails = 0      # failed detours in a row
        self.log = []       # finished detours: how each one ended (written to result.json)

    def _dist(self, tr):
        return math.dist((tr["x"], tr["y"]), self.KING)

    def _follow(self, spots, now, walk):
        """Finds the known spots again after the king's walk since the last frame."""
        last, self.last_t = self.last_t, now
        ex, ey = walk.moved(last, now) if last is not None else (0, 0)
        way = math.hypot(ex, ey)
        pairs = []
        for i, tr in enumerate(self.tracks):
            tr["wx"], tr["wy"] = tr["wx"] + ex, tr["wy"] + ey
            wx, wy = tr["wx"], tr["wy"]
            way = math.hypot(wx, wy)
            for j, s in enumerate(spots):
                if self.gems_only and not tr["gem"] and s[3] not in ("gem", "gem?"):
                    continue
                dx, dy = s[0] - tr["sx"], s[1] - tr["sy"]
                f = min(self.TOP_PACE, max(0, -(dx * wx + dy * wy) / way ** 2)) if way > 1 else 0
                off = math.hypot(dx + f * wx, dy + f * wy)
                weak = self.gems_only and s[3] not in ("gem", "gem?")
                if off <= self.SLACK + (0 if weak else 0.35 * f * way):
                    pairs.append((off + 1000 * weak, i, j, f))      # a gem that is seen as one comes first
        used_t, used_s, paces = set(), set(), []
        way = math.hypot(ex, ey)
        for off, i, j, f in sorted(pairs):
            if i in used_t or j in used_s:
                continue
            used_t.add(i)
            used_s.add(j)
            tr = self.tracks[i]
            if not tr["miss"] and way > 60:
                paces.append(f)
            tr["x"], tr["y"], tr["miss"] = spots[j][0], spots[j][1], 0
            tr["sx"], tr["sy"], tr["wx"], tr["wy"] = tr["x"], tr["y"], 0, 0
            tr["sure"] = tr["sure"] or spots[j][2] >= self.SURE
            tr["gem"] = tr["gem"] or spots[j][3:4] == ("gem",)
        if paces:
            self.pace = sorted(paces)[len(paces) // 2]
        elif way > 60:
            self.pace += (1 - self.pace) * 0.5      # nothing measured: slowly back to the usual speed
        for i, tr in enumerate(self.tracks):
            if i not in used_t:
                tr["x"] -= ex * self.pace
                tr["y"] -= ey * self.pace
        for i, tr in enumerate(self.tracks):
            tr["seen"] = (tr["seen"] + [i in used_t])[-3:]
            tr["miss"] += i not in used_t
        self.tracks = [tr for tr in self.tracks if tr["miss"] < self.MISSES or tr is self.target]
        self.tracks += [{"x": s[0], "y": s[1], "sx": s[0], "sy": s[1], "wx": 0, "wy": 0,
                         "seen": [True], "miss": 0, "done": False, "visits": 0, "claim": False,
                         "sure": s[2] >= self.SURE, "gem": s[3:4] == ("gem",)}
                        for j, s in enumerate(spots) if j not in used_s
                        and (not self.gems_only or s[3] in ("gem", "gem?"))]

    def _end(self, how, now):
        tr, self.target = self.target, None
        tr["done"] = True
        if tr["miss"] and how != "reached":
            self.tracks.remove(tr)
        if how in ("picked up", "out of sight"):
            self.fails = 0
        elif how != "reached":
            self.wait_until = now + min(self.MAX_COOLDOWN, self.COOLDOWN * 2 ** self.fails)
            self.fails += 1
        self.log.append({"end": how, "from": tr["start_d"], "to": round(self._dist(tr)),
                         "seconds": round(now - tr["start_t"], 1)})
        print(f"[TREASURE] detour over: {how} ({tr['start_d']} -> {self._dist(tr):.0f} px, {now - tr['start_t']:.1f} s)")

    def reached(self, now):
        """He stands on the target now. No waiting for the proof: the next frames show if it is still there."""
        tr = self.target
        tr["visits"] += 1
        self._end("reached", now)
        tr["done"], tr["claim"] = tr["visits"] >= self.VISITS, True

    def _check_claims(self, now):
        """Spots he should have stood on: gone = picked up, still far away = something kept him from it."""
        for tr in [tr for tr in self.tracks if tr["claim"]]:
            if tr["miss"] >= 2:
                tr["claim"], self.fails = False, 0
            elif not tr["miss"]:
                tr["claim"] = False
                if self._dist(tr) > self.SHORT:
                    self.wait_until = now + min(self.MAX_COOLDOWN, self.COOLDOWN * 2 ** self.fails)
                    self.fails += 1
                    print(f"[TREASURE] not reached after all: {self._dist(tr):.0f} px away")

    def update(self, spots, now, walk):
        """New detections [(x, y, score)] of a frame taken at `now` in, the spot to walk to out: (x, y) or None."""
        self._follow(spots, now, walk)
        self._check_claims(now)
        tr = self.target
        if tr:
            d = self._dist(tr)
            if tr["miss"] >= (self.LOOKS if self.gems_only else 2) and d <= self.NEAR:
                self._end("out of sight" if self.gems_only else "picked up", now)     # the bar shows if it is still there
            elif tr["miss"] >= self.MISSES:
                self._end("lost", now)
            elif now - tr["start_t"] > self.MAX_TIME:
                self._end("too long", now)
            elif not tr["miss"] and d < tr["best_d"] - self.STUCK_PX:
                tr["best_d"], tr["best_t"] = d, now
            elif now - tr["best_t"] > self.STUCK_TIME and not (self.gems_only and tr["miss"]):
                self._end("stuck", now)
        if self.target or now >= self.wait_until:
            # gems_only: a gem in view is worth more than the place where the last one should be
            lost = self.gems_only and self.target and self.target["miss"]
            limit = self._dist(self.target) - self.SWITCH if self.target and not lost else self.MAX_START
            ready = [tr for tr in self.tracks if not tr["done"] and not tr["miss"]
                     and (tr["sure"] or sum(tr["seen"]) >= 2)
                     and tr is not self.target and self._dist(tr) <= limit]
            if ready:
                self.target = tr = min(ready, key=self._dist)   # the one left for a nearer one stays known
                d = self._dist(tr)
                tr.update(start_d=round(d), start_t=now, best_d=d, best_t=now)
                print(f"[TREASURE] detour to ({tr['x']:.0f}, {tr['y']:.0f}), {d:.0f} px away")
        return (self.target["x"], self.target["y"]) if self.target else None


class TreasureMap:
    """The yellow dots of the top progress bar: one per treasure still lying on the path, exact and never hidden
    except under the king's own icon. Tells which treasures he left behind (user, 2026-12-26)."""

    BAR = (430, 22, 1165, 46)
    SAME = 10               # px: a dot keeps its place; half covered it seems to shift a little
    HIDDEN = 20             # px: this near, the king's icon covers a dot
    GATE = 450              # nothing drops left of here: what looks like a dot there is none
    GONE = 3                # frames without the dot before it counts as picked up
    BEHIND = 25             # px he must be past a dot before he turns back for it
    BEYOND = (5, 20)        # px he walks past it on the first / second way back
    REACHED = 40            # px: a spot he reached this near on the bar is the one he went back for
    MAX_BACK = 15           # s for one way back
    TRIES = 2               # times he goes back for one treasure
    MATCH_S, END_S = 160, 25    # match length; what the gate needs at the end
    PACE = 9                # bar px/s, slower than usual (13) to be safe
    SCALE, OFF = 25, 12     # px on screen per bar px; px on the bar: a gem's dot is this near to where it should be
    SEEN_AT = 400           # px: gems further away may lie on another lane of the path, their dot is anywhere

    def __init__(self, gems_only=False):
        self.gems_only = gems_only          # goes back only for the dots known to be gems
        self.dots, self.goal, self.goal_t, self.log = [], None, 0, []
        self.dropped = self.picked = 0      # treasures of this match

    @classmethod
    def read(cls, screen):
        """x of every yellow dot on the bar."""
        x1, y1, x2, y2 = cls.BAR
        hsv = cv2.cvtColor(screen[y1:y2, x1:x2], cv2.COLOR_BGR2HSV)
        n, _, st, mid = cv2.connectedComponentsWithStats(cv2.inRange(hsv, (24, 140, 200), (34, 255, 255)))
        return [float(mid[i][0]) + x1 for i in range(1, n)
                if st[i][cv2.CC_STAT_AREA] >= 70 and st[i][cv2.CC_STAT_HEIGHT] >= 12]

    def update(self, xs, king):
        if not xs and sum(d["seen"] >= 2 for d in self.dots) >= 2:
            return      # all of them at once: the bar is gone (end of the match), nothing was picked up
        xs, pairs = list(xs), sorted((abs(x - d["x"]), i, x) for i, d in enumerate(self.dots) for x in xs)
        found = {}
        for off, i, x in pairs:     # each dot takes the nearest one of its own: two treasures can lie close together
            if off <= self.SAME and i not in found and x in xs:
                found[i] = x
                xs.remove(x)
        for i, d in enumerate(self.dots):
            if i in found:
                d["x"] = found[i]       # half covered at first, it shifts by up to 12 px as it comes free
                d["seen"], d["miss"] = d["seen"] + 1, 0
                self.dropped += d["seen"] == 2
            elif king is not None and abs(king - d["x"]) > self.HIDDEN:     # no king = the bar is unreadable
                d["miss"] += 1
        self.picked += sum(d["miss"] >= self.GONE and d["seen"] >= 2 for d in self.dots)
        self.dots = [d for d in self.dots if d["miss"] < self.GONE]
        self.dots += [{"x": x, "seen": 1, "miss": 0, "tries": 0} for x in xs if x > self.GATE]

    def note_gem(self, king, dist):
        """A gem lies `dist` px from the king on screen: remember which dot it is."""
        if king is None or dist > self.SEEN_AT:
            return
        near = min(self.dots, key=lambda d: abs(d["x"] - king), default=None)
        if near and abs(near["x"] - king) <= dist / self.SCALE + self.OFF:
            near["gem"] = True

    def collected(self):
        """Treasures picked up so far; at the end of a match also the ones that had just vanished from the bar."""
        return self.picked + sum(d["seen"] >= 2 and d["miss"] > 0 for d in self.dots)

    def _time_for(self, x, king, elapsed):
        way = max(0, king - x) + PathFollower.END_X - x
        return elapsed + way / self.PACE + self.END_S < self.MATCH_S

    def _end(self, how, elapsed):
        g, self.goal = self.goal, None
        self.log.append({"dot": round(g["x"]), "end": how, "seconds": round(elapsed - self.goal_t, 1)})
        print(f"[TREASURE] going back for the treasure at x={g['x']:.0f} is over: {how}")

    def reached(self, king, elapsed):
        """He walked over a treasure: the way back ends here if it was for this one."""
        if self.goal and king is not None and abs(king - self.goal["x"]) <= self.REACHED:
            self._end("reached", elapsed)

    def back(self, king, elapsed):
        """True while he should walk back along the path."""
        if king is None:
            return self.goal is not None
        g = self.goal
        if g:
            how = ("picked up" if g not in self.dots else "passed" if king <= g["x"] - self.BEYOND[g["tries"] - 1]
                   else "no time" if not self._time_for(g["x"], king, elapsed)
                   else "too long" if elapsed - self.goal_t > self.MAX_BACK else None)
            if how:
                self._end(how, elapsed)
        if not self.goal:
            left = [d for d in self.dots if d["seen"] >= 2 and not d["miss"] and d["tries"] < self.TRIES
                    and (d.get("gem") or not self.gems_only)
                    and king > d["x"] + self.BEHIND and self._time_for(d["x"], king, elapsed)]
            if left:
                self.goal, self.goal_t = max(left, key=lambda d: d["x"]), elapsed
                self.goal["tries"] += 1
                print(f"[TREASURE] treasure left behind at x={self.goal['x']:.0f} (king {king}): going back")
        return self.goal is not None


def king_health(screen):
    """How full the bar over the king's head is (0-1; the golden shield counts as full), None if it is covered."""
    hsv = cv2.cvtColor(screen[313:317, 767:831], cv2.COLOR_BGR2HSV)
    full = (cv2.inRange(hsv, (65, 151, 121), (79, 255, 255)) | cv2.inRange(hsv, (18, 96, 121), (29, 199, 234))) > 0
    lost = hsv[..., 2] < 12
    if full.mean() <= 0.03 or full.mean() + lost.mean() <= 0.85:
        return None
    return float(full.mean())


class PathFollower:
    """Walks the king along the path with one finger held down.

    Feedback: the king's icon on the top progress bar moves right as he advances.
    Keep the heading while it advances, otherwise try the nearest untried heading
    (±45°, ±90°, ..., reversing last). Every card is cast before the first step. At the castle the finger is lifted and only
    spells are cast. Troops/spells/archers are spammed by key all match.
    gems_only: he walks to gems alone, back only for a gem he left behind, and leans away from the other treasures in his way, because every
    treasure he touches counts for the daily limit.
    With a TreasureDetector he leaves the path for treasures (TreasureSeeker) and goes on afterwards, and
    turns back for the ones he left behind (TreasureMap)."""

    CENTER, RADIUS = (800, 380), 230      # the king is roughly at screen centre
    SAFE = (550, 150, 1050, 600)          # finger targets: away from every button
    ANGLES = list(range(0, 360, 45))
    END_X = 1120                          # icon x at the castle
    CASTLE_X = 1060                       # once there he counts as there down to this x: no more searching
    OPENING_WAIT = 2.0                    # s between the opening spells and the first step
    STEP_EVERY = 1.25                     # s: more often, and a walking king looks stalled
    REACH = (350, 150, 1170, 600)         # finger area of a detour: no button inside
    ON_IT, TAP = 25, 0.08                 # px, s: see _go()
    LAST = 230                            # px: from here he gets there before the next frame is acted on
    CLEAR, AHEAD, LEAN = 170, 420, 70     # px, px, degrees (at most): gems_only, see _around()
    FORGET = 3                            # frames a treasure to avoid is remembered without being seen
    HURT = 0.8                            # health below this: heal now, he can lose half of it in one second

    def __init__(self, touch, vision, detector=None, gems_only=False):
        self.t, self.v = touch, vision
        self.heading, self.tried, self.last_x, self.n = 90, [], None, 0
        self.max_x = None
        self.last_seen_x = None
        self.at_castle = False
        self.detector = detector if detector and not detector.broken else None
        self.last_step = 0
        self.no_icon = 0        # frames in a row without the king's icon on the top bar
        self.gems_only = gems_only and self.detector is not None
        self.seeker = TreasureSeeker(self.gems_only)
        self.others = []        # gems_only: the treasures to walk around: tracks of self.avoid
        self.avoid = TreasureSeeker()   # only follows them from frame to frame, never picks a target
        self.leaning = 0        # steps in a row in which he walked around one
        self.walk = Walk()
        self.map = TreasureMap(self.gems_only)
        self.way = 1            # 1 = to the castle, -1 = back for a treasure
        self.reached = False    # was at the castle once: the match can end at any moment
        self.start_t = None
        self.settle = 0         # steps after a turn or detour in which the icon still shows the old walk

    def _hold(self, x, y):
        kx, ky = TreasureSeeker.KING
        self.walk.command(time.time(), x - kx, y - ky, tap=False)
        self.t.move(x, y)

    def _go(self, spot, frame_t):
        """One step of a detour: a tap on the spot, so that he stops there however fast he is (330 px/s
        usually, up to 950). The picture is ~0.5 s old, so the spot is first moved by what he walked since.
        True when he is there."""
        now = time.time()
        mx, my = self.walk.moved(frame_t, now, self.seeker.pace)
        x, y = spot[0] - mx, spot[1] - my
        d = math.dist((x, y), TreasureSeeker.KING)
        ax, ay = self._aim((x, y))
        if self.t.is_down:
            self.t.up()
        elif d < self.ON_IT:
            return True     # his last tap ends there
        self.walk.command(now, ax - TreasureSeeker.KING[0], ay - TreasureSeeker.KING[1], tap=True)
        self.t.down(ax, ay)
        time.sleep(self.TAP)
        self.t.up()
        if d > self.LAST or self.seeker.pace < 0.5 or (ax, ay) != (int(x), int(y)):    # far, blocked or out of reach
            return False
        time.sleep(max(0, d / Walk.SPEED - self.TAP))
        return True

    def _aim(self, spot):
        """The finger position for a spot: on it, or on the edge of REACH in its direction."""
        cx, cy = TreasureSeeker.KING
        dx, dy = spot[0] - cx, spot[1] - cy
        x1, y1, x2, y2 = self.REACH
        k = 1.0
        if dx:
            k = min(k, ((x2 if dx > 0 else x1) - cx) / dx)
        if dy:
            k = min(k, ((y2 if dy > 0 else y1) - cy) / dy)
        return int(cx + k * dx), int(cy + k * dy)

    def _target(self, a):
        r = math.radians(a)
        if self.gems_only:
            r = self._around(r)
        x = self.CENTER[0] + self.RADIUS * math.cos(r)
        y = self.CENTER[1] - self.RADIUS * math.sin(r)
        x1, y1, x2, y2 = self.SAFE
        return int(min(x2, max(x1, x))), int(min(y2, max(y1, y)))

    def _around(self, r):
        """Heading r (radians), turned away from the nearest treasure in the way, as far as it takes to pass it
        CLEAR px away. He keeps to the side he chose first."""
        kx, ky = TreasureSeeker.KING
        ux, uy = math.cos(r), -math.sin(r)
        near = None
        for tr in self.others:
            x, y = tr["x"] - kx, tr["y"] - ky
            mx, my = self.walk.moved(self.avoid.last_t, time.time(), self.avoid.pace)   # since the picture was taken
            x, y = x - mx, y - my
            ahead, side = x * ux + y * uy, x * uy - y * ux      # side > 0: on his left
            if 0 < ahead <= self.AHEAD and abs(side) < self.CLEAR and (near is None or ahead < near[0]):
                near = ahead, side, tr
        if near is None:
            return r
        ahead, side, tr = near
        sign = tr.setdefault("lean", -1 if side > 0 else 1)
        turn = math.asin(min(1, self.CLEAR / math.hypot(ahead, side))) + sign * math.atan2(side, ahead)
        return r + sign * min(math.radians(self.LEAN), max(0, turn))

    def _note_others(self, spots, frame_t):
        """gems_only: follows every treasure that is not known to be a gem, also one of which only the beam shows.
        A "gem?" starts no new track, but one that was something else before stays one to avoid. A gem the seeker
        still follows is none to avoid, even if a spell covers it now."""
        gems = [(tr["x"], tr["y"]) for tr in self.seeker.tracks if tr["gem"] and tr["miss"] < self.FORGET]
        self.avoid._follow([s for s in spots if s[3] not in ("gem", "gem?") and s[:2] not in gems], frame_t, self.walk)
        self.avoid.tracks = [tr for tr in self.avoid.tracks if tr["miss"] < self.FORGET
                             and all(math.dist((tr["x"], tr["y"]), g) > self.CLEAR for g in gems)]
        self.others = self.avoid.tracks

    @staticmethod
    def _adiff(a, b):
        d = abs(a - b) % 360
        return min(d, 360 - d)

    def king_x(self, screen):
        pos = self.v.find_template(screen, "icon_king_progress", threshold=0.65)
        return pos[0] if pos else None

    def start(self):
        # spells first: walking off at once left the treasures by the gate outside the blast
        self.start_t = time.time()
        self.t.keys("1235q67w")
        time.sleep(self.OPENING_WAIT)
        self._hold(*self._target(self.heading))

    def stop(self):
        if self.t.is_down:
            self.t.up()
        self.walk.stop(time.time())

    def step(self, screen, frame_t=None):
        """Called for every captured frame (~0.6 s apart): detours react to each one, the walk
        along the path only every STEP_EVERY seconds."""
        now = time.time()
        x = self.last_seen_x = self.king_x(screen)
        self.no_icon = self.no_icon + 1 if x is None else 0
        if self.reached and self.no_icon >= 2:
            self.stop()     # victory: the top bar is gone. Any key or touch now would skip the result screen
            return
        health = king_health(screen)
        if health is not None and health < self.HURT:
            self.t.keys("5")
        due = now - self.last_step >= self.STEP_EVERY
        if due:
            self.last_step = now
            self.n += 1
            self.t.keys("1")
            if self.n % 2 == 0:
                self.t.keys("1235q")
            if self.n % 3 == 0:
                self.t.keys("67w")
        if self.detector:
            self.map.update(self.map.read(screen), x)
            way = -1 if self.map.back(x, now - (self.start_t or now)) else 1
            if way != self.way:     # turn round
                self.way, self.heading, self.tried, self.last_x = way, (self.heading + 180) % 360, [], None
                self.settle = 1
                self.at_castle, due, self.last_step = False, True, now
            was = self.seeker.target
            try:
                spots = self.detector.spots(screen)
            except Exception as e:      # e.g. the GPU driver was reset: finish the run on the path
                print(f"[TREASURE] treasure model failed, walking the path only: {e}")
                self.detector.broken = True
                self.detector, spots = None, []
            if self.gems_only:
                before = bool(self.others)
                for s in spots:
                    if s[3] == "gem":
                        self.map.note_gem(x, math.dist(s[:2], TreasureSeeker.KING))
                # score 0: a "gem?" needs a second sighting; the others only carry on a known gem
                spots = [s if s[3] == "gem" else (*s[:2], 0, s[3]) for s in spots]
            spot = self.seeker.update(spots, frame_t or now, self.walk)
            if self.gems_only:
                self._note_others(spots, frame_t or now)
            if spot:
                there = self._go(spot, frame_t or now)
                self.last_x, self.tried, self.settle = None, [], 1      # progress starts anew afterwards
                if not there or self.gems_only:     # gems_only: he stays until the pictures show it is gone
                    return
                now = time.time()
                self.seeker.reached(now)
                self.map.reached(x, now - (self.start_t or now))
                if self.way < 0 and not self.map.goal:
                    self.way, self.heading = 1, (self.heading + 180) % 360
                self.last_step = now
                if self.at_castle:
                    return
                self._hold(*self._target(self.heading))     # on along the path without a stop
                return
            if self.gems_only and not due and not self.at_castle and self.t.is_down and (self.others or before):
                self._hold(*self._target(self.heading))     # round the ones in the way, then straight on again
            if was is not None:                         # detour just ended: back to the path at once
                due, self.last_step = True, now
        if not due:
            return
        if x is not None:
            self.max_x = x if self.max_x is None else max(self.max_x, x)
        if self.way > 0 and x is not None and x >= (self.CASTLE_X if self.at_castle else self.END_X):
            if not self.at_castle:
                print(f"[KING] king at the castle (icon x={x}) -> finger up, spells only")
            self.at_castle = self.reached = True
            self.stop()
            self.t.keys("567")
            self.last_x = x
            return
        if self.settle:
            self.settle -= 1
            self._hold(*self._target(self.heading))
            return
        if x is None or self.last_x is None:
            self.last_x = x if x is not None else self.last_x
            self._hold(*self._target(self.heading))
            return
        dx = (x - self.last_x) * self.way       # progress in the direction he should go
        r = math.radians(self.heading)
        self.leaning = self.leaning + 1 if self.gems_only and self._around(r) != r else 0
        if dx >= 3 or 0 < self.leaning <= 2:    # walking around a treasure is slow: no other heading at once
            self.tried = []
        else:
            self.tried.append(self.heading)
            cand = [a for a in sorted(self.ANGLES, key=lambda a: self._adiff(a, self.heading))
                    if a not in self.tried]
            old = self.heading
            back = (old + 180) % 360
            if dx <= -15 and back in cand:      # he walked back along the path: turn round
                cand = [back]
            self.heading = cand[0] if cand else 90 if self.way > 0 else 270
            if not cand:
                self.tried = []
            print(f"[KING] king stalled at x={x} ({dx:+d}), heading {old} -> {self.heading}")
        self.last_x = x
        self._hold(*self._target(self.heading))


class FrameRecorder:
    """Saves every in-match frame of treasure mode as JPEG (training data for the
    treasure detector): logs/treasure_frames/<match>/<seconds>_<kingx>.jpg.
    Stops saving when the folder passes MAX_BYTES so a long run can't fill the disk."""

    MAX_BYTES = 8 * 1024 ** 3
    EVERY = 1.2         # s between two saved frames: closer ones are nearly the same picture

    def __init__(self, root):
        self.root = root
        self.dir = None
        self.t0 = 0
        self.full = False
        self._size = None
        self._last = 0

    def _used(self):
        if self._size is None:
            self._size = 0
            for d, _, files in os.walk(self.root):
                self._size += sum(os.path.getsize(os.path.join(d, f)) for f in files)
        return self._size

    def start(self, tag):
        self.t0 = time.time()
        if not self.root:       # not asked for (--save-frames)
            return
        self.dir = os.path.join(self.root, f"{time.strftime('%Y%m%d_%H%M%S')}_{tag}")
        if self._used() >= self.MAX_BYTES:
            if not self.full:
                print(f"[TREASURE] frame folder over {self.MAX_BYTES // 1024 ** 3} GB - not saving frames")
            self.full = True
            self.dir = None
            return
        os.makedirs(self.dir, exist_ok=True)

    def save(self, frame, king_x=None):
        if self.dir is None or frame is None or time.time() - self._last < self.EVERY:
            return
        self._last = time.time()
        name = f"{time.time() - self.t0:06.1f}_{king_x if king_x is not None else 'na'}.jpg"
        ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 90])
        if ok:
            with open(os.path.join(self.dir, name), "wb") as f:
                f.write(buf.tobytes())
            self._size += len(buf)

    def finish(self, treasures, outcome, detours=(), tmap=None):
        """Ground truth for the match: what the result screen said was collected."""
        if self.dir is None:
            return
        with open(os.path.join(self.dir, "result.json"), "w", encoding="utf-8") as f:
            json.dump({"outcome": outcome, "hidden_treasures": treasures, "detours": list(detours),
                       "went_back": tmap.log if tmap else [],
                       "left_behind": [round(d["x"]) for d in tmap.dots if d["seen"] >= 2] if tmap else []}, f, indent=1)
        self.dir = None
