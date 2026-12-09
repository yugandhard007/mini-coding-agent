from collections.abc import Iterable


def flatten(items):
    out = []
    for item in items:
        if isinstance(item, Iterable) and len(item) > 1:
            out.extend(flatten(item))
        else:
            out.append(item)
    return out
