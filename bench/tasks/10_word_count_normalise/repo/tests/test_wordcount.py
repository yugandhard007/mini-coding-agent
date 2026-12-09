from wordcount import word_counts


def test_case_and_punctuation():
    assert word_counts("The cat. the CAT!") == {"the": 2, "cat": 2}
