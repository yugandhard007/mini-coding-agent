from search import index_of


def test_last():
    assert index_of([1, 3, 5, 7], 7) == 3


def test_single():
    assert index_of([4], 4) == 0
