from listing import paginate


def test_first_page():
    assert paginate(list(range(25)), 1, 10) == list(range(10))


def test_last_page_partial():
    assert paginate(list(range(25)), 3, 10) == [20, 21, 22, 23, 24]
