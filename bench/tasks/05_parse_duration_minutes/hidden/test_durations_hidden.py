import pytest
from durations import parse_duration


def test_seconds_and_hours():
    assert parse_duration("45s") == 45
    assert parse_duration("2h") == 7200
    assert parse_duration("1h1m1s") == 3661


def test_garbage():
    with pytest.raises(ValueError):
        parse_duration("ten minutes")
