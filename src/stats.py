"""Gold and pearls the bot earned, for the control panel."""

STORAGE_MARGIN = 1_000_000     # the gold limit stays this far below the storage size


def earned(samples):
    """(last reading minus the first, never below 0; the same per hour or None) from [(unix time, value), ...]."""
    if not samples:
        return None, None
    total = max(0, samples[-1][1] - samples[0][1])
    seconds = samples[-1][0] - samples[0][0]
    return total, total / seconds * 3600 if seconds >= 60 else None


def gold_earned(samples, storage):
    """Both numbers stay put from the moment the storage was full once."""
    full = next((i for i, (_, gold) in enumerate(samples) if gold == storage), len(samples))
    return earned(samples[:full + 1])
