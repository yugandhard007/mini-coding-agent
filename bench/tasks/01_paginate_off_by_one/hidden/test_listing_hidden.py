import pytest
from listing import paginate, page_count


def test_beyond_last_page_is_empty():
    assert paginate(list(range(5)), 2, 5) == []


def test_invalid_page():
    with pytest.raises(ValueError):
        paginate([1, 2], 0)


def test_page_count():
    assert page_count(25, 10) == 3 and page_count(0, 10) == 0
