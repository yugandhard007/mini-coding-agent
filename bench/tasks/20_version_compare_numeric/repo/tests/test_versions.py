from versions import is_newer


def test_numeric():
    assert is_newer("1.10.0", "1.9.2")
