"""Gold/pearl maths shared by the bot and the control panel. Readings come from OCR and can glitch."""
import statistics
from collections import deque

FULL_MATCHES = 15         # matches without real growth before the storage counts as full
FULL_GROWTH = 1_000_000


class StorageWatch:
    """Tells when the gold storage is full although gold never reaches the player's limit:
    in the last FULL_MATCHES matches gold did not climb FULL_GROWTH above where it was.
    Ends when gold moves FULL_GROWTH away from that level (storage upgraded, gold spent)."""

    def __init__(self):
        self._raw = deque(maxlen=3)
        self._gold = deque(maxlen=FULL_MATCHES + 1)
        self.level = None          # gold level the storage looks full at, None = not full

    @property
    def full(self):
        return self.level is not None

    def add(self, gold):
        """One reading per match. Returns True when `full` changed."""
        self._raw.append(gold)
        gold = statistics.median_low(self._raw)     # one misread digit can't decide anything
        self._gold.append(gold)
        was = self.full
        if self.full:
            if abs(gold - self.level) >= FULL_GROWTH:
                self.level = None
                self._gold.clear()
        elif len(self._gold) == self._gold.maxlen:
            top = max(self._gold)
            if top - self._gold[0] < FULL_GROWTH and top - gold < FULL_GROWTH:
                self.level = top
        return self.full != was


def without_glitches(values):
    """Positions of readings that fit their neighbours (OCR drops or adds a digit now and then)."""
    keep = []
    for i, v in enumerate(values):
        near = statistics.median(values[max(0, i - 2):i + 3])
        if len(values) < 3 or near / 2 <= v <= near * 2:
            keep.append(i)
    return keep


def per_hour(samples):
    """Average gain per hour from [(unix time, value), ...], or None with too little data."""
    samples = [samples[i] for i in without_glitches([v for _, v in samples])]
    if len(samples) < 2 or samples[-1][0] - samples[0][0] < 60:
        return None
    return (samples[-1][1] - samples[0][1]) / (samples[-1][0] - samples[0][0]) * 3600


def gold_per_hour(samples):
    """Like per_hour, but only over the time gold could grow: the average stays put while the storage is full."""
    samples = [samples[i] for i in without_glitches([v for _, v in samples])]
    watch, runs, current = StorageWatch(), [], []
    for t, gold in samples:
        was_full = watch.full
        watch.add(gold)
        if not watch.full:
            current.append((t, gold))
        elif not was_full:
            filled = next((i for i, (_, g) in enumerate(current) if g >= watch.level * 0.98), len(current) - 1)
            runs.append(current[:filled + 1])
            current = []
    runs = [r for r in (*runs, current) if len(r) > 1]
    seconds = sum(r[-1][0] - r[0][0] for r in runs)
    if seconds < 60:
        return None
    return sum(r[-1][1] - r[0][1] for r in runs) / seconds * 3600
