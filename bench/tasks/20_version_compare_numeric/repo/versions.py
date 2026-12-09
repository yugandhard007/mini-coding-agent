def compare(a, b):
    """Return -1, 0 or 1."""
    return (a > b) - (a < b)


def is_newer(a, b):
    return compare(a, b) > 0
