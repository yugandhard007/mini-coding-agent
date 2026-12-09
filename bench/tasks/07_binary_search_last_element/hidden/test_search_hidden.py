from search import index_of


def test_all_positions():
    data = list(range(0, 40, 3))
    for i, x in enumerate(data):
        assert index_of(data, x) == i


def test_missing():
    assert index_of([1, 3, 5], 4) == -1
    assert index_of([], 1) == -1
