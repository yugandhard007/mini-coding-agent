import re
from collections import Counter


def word_counts(text):
    words = re.findall(r"[a-z0-9]+(?:'[a-z0-9]+)*", text.lower())
    return dict(Counter(words))
