from collections.abc import Iterable


def flatten(items):
    out = []
    for item in items:
        if isinstance(item, Iterable) and not isinstance(item, (str, bytes, bytearray)):
            out.extend(flatten(item))
        else:
            out.append(item)
    return out
