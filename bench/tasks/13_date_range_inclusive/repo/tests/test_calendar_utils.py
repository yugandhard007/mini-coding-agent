from datetime import date
from calendar_utils import date_range


def test_inclusive():
    r = date_range(date(2024, 2, 27), date(2024, 3, 1))
    assert r[-1] == date(2024, 3, 1)
    assert len(r) == 4
