from datetime import date
from calendar_utils import date_range


def test_same_day():
    assert date_range(date(2024, 1, 1), date(2024, 1, 1)) == [date(2024, 1, 1)]


def test_reversed_is_empty():
    assert date_range(date(2024, 1, 2), date(2024, 1, 1)) == []
