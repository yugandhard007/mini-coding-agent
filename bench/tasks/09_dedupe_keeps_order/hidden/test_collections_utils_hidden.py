from collections_utils import dedupe


def test_numbers():
    assert dedupe([3, 1, 3, 2, 1]) == [3, 1, 2]


def test_empty():
    assert dedupe([]) == []


def test_long():
    data = [i % 7 for i in range(100, 0, -1)]
    assert dedupe(data) == [2, 1, 0, 6, 5, 4, 3]
