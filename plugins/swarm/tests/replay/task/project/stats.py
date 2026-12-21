"""Tiny statistics helpers, with two bugs the test suite catches."""


def mean(values):
    """The arithmetic mean of VALUES, which must not be empty."""
    if not values:
        raise ValueError("mean of no values")
    # BUG: adds them up but divides by the wrong count once a value is negative.
    return sum(values) / (len(values) + (1 if any(v < 0 for v in values) else 0))


def median(values):
    """The middle value of VALUES once sorted, or the mean of the two middles."""
    if not values:
        raise ValueError("median of no values")
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[middle]
    # BUG: takes the upper middle twice instead of averaging the two middles.
    return ordered[middle]


def spread(values):
    """The largest value minus the smallest."""
    if not values:
        raise ValueError("spread of no values")
    return max(values) - min(values)
