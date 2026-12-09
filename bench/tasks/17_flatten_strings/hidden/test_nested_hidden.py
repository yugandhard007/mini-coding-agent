from nested import flatten


def test_single_item_lists():
    assert flatten([[1], [[2]], 3]) == [1, 2, 3]


def test_tuples_and_bytes():
    assert flatten([(1, 2), b"xy", [[]]]) == [1, 2, b"xy"]


def test_generators():
    assert flatten([range(3)]) == [0, 1, 2]
