import re


def slugify(title):
    title = title.lower()
    return re.sub(r"[^a-z0-9]", "-", title)
