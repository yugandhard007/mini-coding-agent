import re
import unicodedata


def slugify(title):
    title = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode()
    title = title.lower()
    return re.sub(r"[^a-z0-9]+", "-", title).strip("-")
