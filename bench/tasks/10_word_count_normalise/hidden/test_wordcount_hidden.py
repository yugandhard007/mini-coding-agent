from wordcount import word_counts


def test_apostrophe():
    assert word_counts("Don't stop, don't!") == {"don't": 2, "stop": 1}


def test_empty():
    assert word_counts("  ...  ") == {}
