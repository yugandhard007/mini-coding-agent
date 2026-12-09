from itertools import zip_longest


def _parts(v):
    return [int(p) for p in v.strip().split(".")]


def compare(a, b):
    """Return -1, 0 or 1."""
    for x, y in zip_longest(_parts(a), _parts(b), fillvalue=0):
        if x != y:
            return -1 if x < y else 1
    return 0


def is_newer(a, b):
    return compare(a, b) > 0
