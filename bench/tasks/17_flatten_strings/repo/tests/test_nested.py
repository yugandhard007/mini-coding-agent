from nested import flatten


def test_strings_are_atoms():
    assert flatten(["ab", ["c", ["d"]]]) == ["ab", "c", "d"]
