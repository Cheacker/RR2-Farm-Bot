"""Gold and pearl averages for the control panel. Readings come from OCR and can glitch."""
import statistics

STORAGE_MARGIN = 1_000_000     # the gold limit stays this far below the storage size


def without_glitches(values):
    """Positions of readings that fit their neighbours (OCR drops or adds a digit now and then)."""
    keep = []
    for i, v in enumerate(values):
        near = statistics.median(values[max(0, i - 2):i + 3])
        if len(values) < 3 or near / 2 <= v <= near * 2:
            keep.append(i)
    return keep


def _rate(runs):
    runs = [r for r in runs if len(r) > 1]
    seconds = sum(r[-1][0] - r[0][0] for r in runs)
    if seconds < 60:
        return None
    return sum(r[-1][1] - r[0][1] for r in runs) / seconds * 3600


def per_hour(samples):
    """Average gain per hour from [(unix time, value), ...], or None with too little data."""
    return _rate([[samples[i] for i in without_glitches([v for _, v in samples])]])


def gold_per_hour(samples, storage):
    """Like per_hour, but only over the time gold could grow: the average stays put from the moment the
    storage is full until gold is spent."""
    runs, full = [[]], False
    for i in without_glitches([v for _, v in samples]):
        t, gold = samples[i]
        if full and gold < storage - STORAGE_MARGIN:
            full = False
            runs.append([])
        if not full:
            runs[-1].append((t, gold))
            full = gold >= storage * 0.98
    return _rate(runs)
