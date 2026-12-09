from durations import parse_duration


def test_minutes():
    assert parse_duration("90m") == 5400


def test_mixed():
    assert parse_duration("1h30m") == 5400
