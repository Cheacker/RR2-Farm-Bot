"""Gold and pearls the bot earned, for the control panel."""

STORAGE_MARGIN = 1_000_000     # the gold limit stays this far below the storage size
# Changes from one match to the next that count as the bot's doing. Attacks cost gold (up to ~400k seen) and matches
# bring up to ~1.5M. Outside these limits: the player spent some, melted a pro item (pearls), or a misread number.
GOLD_STEP = (-1_000_000, 3_000_000)
PEARL_STEP = (0, 2_000)


def earned(samples, step):
    """(amount the bot earned, per hour or None) from [(unix time, value), ...], one reading per match."""
    if not samples:
        return None, None
    values = [v for _, v in samples]
    total, last = 0, values[0]
    for value, after in zip(values[1:], values[2:] + [None]):
        if step[0] <= value - last <= step[1]:
            total += value - last
        elif after is not None and step[0] <= after - last <= step[1]:
            continue        # misread: the next number fits the one before it again
        last = value        # otherwise it doesn't count, go on from here
    total = max(0, total)
    seconds = samples[-1][0] - samples[0][0]
    return total, total / seconds * 3600 if seconds >= 60 else None


def gold_earned(samples, storage):
    """Both numbers stay put from the moment the storage was full once."""
    full = next((i for i, (_, gold) in enumerate(samples) if gold == storage), len(samples))
    return earned(samples[:full + 1], GOLD_STEP)
