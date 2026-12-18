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


def per_hour(samples):
    """Average gain per hour from [(unix time, value), ...], or None with too little data."""
    good = [samples[i] for i in without_glitches([v for _, v in samples])]
    if len(good) < 2 or good[-1][0] - good[0][0] < 60:
        return None
    return (good[-1][1] - good[0][1]) / (good[-1][0] - good[0][0]) * 3600


def gold_per_hour(samples, storage):
    """Like per_hour, but the average stays put from the moment the storage was full once."""
    full = next((i for i, (_, gold) in enumerate(samples) if gold == storage), len(samples))
    return per_hour(samples[:full + 1])
